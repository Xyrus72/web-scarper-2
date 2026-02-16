import os
import json
import asyncio
from datetime import datetime
from pathlib import Path
from flask import Flask, render_template, request, jsonify, send_file, session
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
import uuid

from crawl4ai import (
    AsyncWebCrawler,
    BrowserConfig,
    CrawlerRunConfig,
    CacheMode,
    LLMExtractionStrategy,
    JsonCssExtractionStrategy,
)

load_dotenv()

app = Flask(__name__)
app.secret_key = os.urandom(24)
app.config['UPLOAD_FOLDER'] = 'downloads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max

# Ensure downloads directory exists
Path(app.config['UPLOAD_FOLDER']).mkdir(exist_ok=True)


def get_browser_config(headless=True):
    """Returns browser configuration."""
    return BrowserConfig(
        browser_type="chromium",
        headless=headless,
        verbose=False,
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    )


async def scrape_with_llm(url, css_selector=None, schema=None, instruction=None):
    """Scrape using LLM extraction strategy."""
    try:
        api_key = os.getenv("GROQ_API_KEY") or os.getenv("OPENAI_API_KEY")
        # Use working Groq models - try multiple in order
        groq_models = [
            "groq/llama-3.3-70b-versatile",  # Latest 70B model
            "groq/llama-3.1-8b-instant",     # Fast 8B model
            "groq/mixtral-8x7b-32768",       # Alternative model
        ]
        provider = groq_models[0]  # Start with first model
        
        if os.getenv("OPENAI_API_KEY"):
            provider = "openai/gpt-4o-mini"
        
        if not api_key:
            return None, "No API key found. Please set GROQ_API_KEY or OPENAI_API_KEY in .env file"
        
        # Default instruction if not provided - keep it short to reduce tokens
        if not instruction:
            instruction = "Extract products: name, price, image, description. Return JSON array."
        
        # Try multiple models if Groq is being used
        if provider.startswith("groq/"):
            last_error = None
            for model in groq_models:
                try:
                    llm_strategy = LLMExtractionStrategy(
                        provider=model,
                        api_token=api_key,
                        schema=schema,
                        extraction_type="schema" if schema else "block",
                        instruction=instruction,
                        input_format="markdown",
                        chunk_token_threshold=3000,  # Smaller chunks to avoid rate limits
                        apply_chunking=True,  # Enable chunking for large pages
                        overlap_rate=0.1,
                        verbose=False,
                    )
                    
                    browser_config = get_browser_config()
                    config = CrawlerRunConfig(
                        cache_mode=CacheMode.BYPASS,
                        extraction_strategy=llm_strategy,
                        css_selector=css_selector,
                    )
                    
                    async with AsyncWebCrawler(config=browser_config) as crawler:
                        try:
                            result = await crawler.arun(url=url, config=config)
                            # If we get here, model worked - break out of loop
                            if result and result.success:
                                break
                            else:
                                # Result failed but not exception - try next model
                                last_error = getattr(result, 'error_message', None) or "Unknown error"
                                continue
                        except Exception as e:
                            error_str = str(e)
                            last_error = error_str
                            # If model is decommissioned, try next model
                            if "decommissioned" in error_str.lower() or "model_decommissioned" in error_str:
                                continue  # Try next model
                            # Other errors - try next model too
                            continue
                except Exception as e:
                    last_error = str(e)
                    continue
            else:
                # All models failed - try CSS fallback or return partial data
                if css_selector:
                    # Try CSS extraction as fallback
                    selectors = {
                        "name": css_selector + " h2, " + css_selector + " .title, " + css_selector + " .name, " + css_selector + " h3",
                        "price": css_selector + " .price, " + css_selector + " [class*='price'], " + css_selector + " [class*='cost']",
                        "image": css_selector + " img",
                    }
                    css_result, css_error = await scrape_with_css(url, selectors)
                    if css_result:
                        return css_result, None
                
                # If rate limit, return helpful message
                if last_error and ("rate_limit" in last_error.lower() or "tokens per minute" in last_error.lower()):
                    return None, "Page too large. Try adding a CSS selector to target specific product area (e.g., '.product-item')"
                
                return None, f"All models failed. Last error: {last_error[:200] if last_error else 'Unknown error'}"
            
            # Process result after successful model
            if not result:
                return None, "Failed to get result from crawler"
            
            if not result.success:
                error_msg = getattr(result, 'error_message', None) or "Failed to scrape website"
                return None, f"Scraping failed: {error_msg}"
            
            if not result.extracted_content:
                return None, "No content extracted from the page"
        else:
            # OpenAI or other provider - use directly
            llm_strategy = LLMExtractionStrategy(
                provider=provider,
                api_token=api_key,
                schema=schema,
                extraction_type="schema" if schema else "block",
                instruction=instruction,
                input_format="markdown",
                verbose=False,
            )
            
            browser_config = get_browser_config()
            config = CrawlerRunConfig(
                cache_mode=CacheMode.BYPASS,
                extraction_strategy=llm_strategy,
                css_selector=css_selector,
            )
            
            async with AsyncWebCrawler(config=browser_config) as crawler:
                result = await crawler.arun(url=url, config=config)
            
            if not result:
                return None, "Failed to get result from crawler"
            
            if not result.success:
                error_msg = getattr(result, 'error_message', None) or "Failed to scrape website"
                # Check for model errors in error message
                if "decommissioned" in error_msg.lower() or "model_decommissioned" in error_msg:
                    return None, f"Model error: The selected model has been decommissioned. Please update the model in code. Error: {error_msg[:300]}"
                return None, f"Scraping failed: {error_msg}"
            
            if not result.extracted_content:
                return None, "No content extracted from the page"
            
            try:
                content = str(result.extracted_content).strip()
                if not content:
                    return None, "Extracted content is empty"
                
                data = json.loads(content)
                # Ensure it's a list
                if isinstance(data, dict):
                    data = [data]
                elif not isinstance(data, list):
                    data = [data] if data else []
                
                return data if data else None, None
            except json.JSONDecodeError as e:
                content_preview = content[:200] if 'content' in locals() else str(result.extracted_content)[:200]
                return None, f"Failed to parse JSON: {str(e)}. Content: {content_preview}"
            except Exception as e:
                return None, f"Error processing content: {str(e)}"
                
    except Exception as e:
        return None, f"Scraping error: {str(e)}"


async def scrape_with_css(url, css_selectors):
    """Scrape using CSS selectors."""
    try:
        browser_config = get_browser_config()
        
        # Convert single selector to dict format
        if isinstance(css_selectors, str):
            css_selectors = {"data": css_selectors}
        
        if not css_selectors:
            return None, "CSS selectors are required"
        
        css_strategy = JsonCssExtractionStrategy(css_selectors)
        
        config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            extraction_strategy=css_strategy,
            wait_for="networkidle",  # Wait for page to load
            delay_before_return_html=2.0,  # Wait 2 seconds for dynamic content
        )
        
        async with AsyncWebCrawler(config=browser_config) as crawler:
            result = await crawler.arun(url=url, config=config)
            
            if not result:
                return None, "Failed to get result from crawler"
            
            if not result.success:
                error_msg = getattr(result, 'error_message', None) or "Failed to scrape website"
                return None, f"Scraping failed: {error_msg}"
            
            if not result.extracted_content:
                return None, "No content extracted. Check your CSS selectors."
            
            try:
                content = str(result.extracted_content).strip()
                if not content:
                    return None, "Extracted content is empty"
                
                data = json.loads(content)
                if isinstance(data, dict):
                    data = [data]
                elif not isinstance(data, list):
                    data = [data] if data else []
                
                return data if data else None, None
            except json.JSONDecodeError as e:
                content_preview = content[:200] if 'content' in locals() else str(result.extracted_content)[:200]
                return None, f"Failed to parse JSON: {str(e)}. Content: {content_preview}"
            except Exception as e:
                return None, f"Error processing content: {str(e)}"
                
    except Exception as e:
        return None, f"CSS scraping error: {str(e)}"


async def scrape_products(url, css_selector=None):
    """Extract products: name, price, image, type from e-commerce sites."""
    try:
        # FIRST: Try CSS extraction - more reliable for e-commerce and avoids rate limits
        # Try common e-commerce selectors if no CSS selector provided
        common_selectors = [
            ".product-item", ".product-card", ".product", ".item", 
            ".product-list-item", ".food-item", "[class*='product']",
            ".grid-item", ".card", ".product-wrapper", ".woocommerce-loop-product",
            ".product-tile", ".product-box", ".product-container"
        ]
        
        selectors_to_try = []
        if css_selector:
            selectors_to_try.append(css_selector)
        else:
            # Try common e-commerce selectors automatically
            selectors_to_try = common_selectors
        
        for selector in selectors_to_try:
            try:
                css_selectors_dict = {
                    "name": selector + " h2, " + selector + " h3, " + selector + " .title, " + selector + " .name, " + selector + " [class*='name'], " + selector + " [class*='title'], " + selector + " a",
                    "price": selector + " .price, " + selector + " [class*='price'], " + selector + " [class*='cost'], " + selector + " [data-price], " + selector + " .amount, " + selector + " [class*='amount']",
                    "image": selector + " img, " + selector + " [class*='image'] img, " + selector + " [class*='img'] img, " + selector + " picture img",
                    "type": selector + " .category, " + selector + " [class*='category'], " + selector + " .tag, " + selector + " [class*='type'], " + selector + " [class*='brand']",
                }
                
                css_result, css_error = await scrape_with_css(url, css_selectors_dict)
                if css_result and len(css_result) > 0:
                    # Clean and format CSS results
                    products = []
                    for item in css_result:
                        if isinstance(item, dict):
                            # Only extract: name, price, image, type
                            product = {
                                "name": str(item.get("name", "")).strip(),
                                "price": str(item.get("price", "")).strip(),
                                "image": str(item.get("image", "")).strip(),
                                "type": str(item.get("type", "")).strip(),
                            }
                            # Only add if has at least name or price
                            if product["name"] or product["price"]:
                                products.append(product)
                    
                    if products:
                        return products[:300], None  # Limit to 300 products
            except Exception as e:
                continue  # Try next selector
        
        # SECOND: If CSS failed, try LLM extraction
        api_key = os.getenv("GROQ_API_KEY") or os.getenv("OPENAI_API_KEY")
        if not api_key:
            return [], "No products found. Try adding a CSS selector (e.g., '.product-item') or set GROQ_API_KEY."
        
        # Use working Groq models - try multiple in order
        groq_models = [
            "groq/llama-3.1-8b-instant",     # Fast 8B model (lower token limit)
        ]
        provider = groq_models[0]
        
        if os.getenv("OPENAI_API_KEY"):
            provider = "openai/gpt-4o-mini"
        
        instruction = """Extract products: name, price, image (URL), type. Return JSON array only. Max 300 items."""
        
        # Try multiple models if Groq is being used
        if provider.startswith("groq/"):
            last_error = None
            result = None
            for model in groq_models:
                try:
                    llm_strategy = LLMExtractionStrategy(
                        provider=model,
                        api_token=api_key,
                        extraction_type="block",
                        instruction=instruction,
                        input_format="markdown",
                        chunk_token_threshold=2000,  # Very small chunks to avoid rate limits
                        apply_chunking=True,  # Enable chunking for large pages
                        overlap_rate=0.05,  # Minimal overlap
                        verbose=False,
                    )
                    
                    browser_config = get_browser_config()
                    config = CrawlerRunConfig(
                        cache_mode=CacheMode.BYPASS,
                        extraction_strategy=llm_strategy,
                        css_selector=css_selector,
                        wait_for="networkidle",  # Wait for page to load
                        delay_before_return_html=2.0,  # Wait 2 seconds for dynamic content
                    )
                    
                    async with AsyncWebCrawler(config=browser_config) as crawler:
                        try:
                            result = await crawler.arun(url=url, config=config)
                            # If we get here, model worked - break out of loop
                            if result and result.success:
                                break
                            else:
                                # Result failed but not exception - try next model
                                last_error = getattr(result, 'error_message', None) or "Unknown error"
                                continue
                        except Exception as e:
                            error_str = str(e)
                            last_error = error_str
                            # If rate limit exceeded, try to get partial results
                            if "rate_limit" in error_str.lower() or "tokens per minute" in error_str.lower():
                                # Try with smaller chunk size
                                try:
                                    llm_strategy.chunk_token_threshold = 2000
                                    result = await crawler.arun(url=url, config=config)
                                    if result and result.success:
                                        break
                                except:
                                    pass
                            # If model is decommissioned, try next model
                            if "decommissioned" in error_str.lower() or "model_decommissioned" in error_str:
                                continue  # Try next model
                            # Other errors - try next model too
                            continue
                except Exception as e:
                    last_error = str(e)
                    continue
            else:
                # All models failed - try CSS extraction if not already tried
                if css_selector:
                    selectors = {
                        "name": css_selector + " h2, " + css_selector + " h3, " + css_selector + " .title, " + css_selector + " .name",
                        "price": css_selector + " .price, " + css_selector + " [class*='price']",
                        "image": css_selector + " img",
                        "type": css_selector + " .category, " + css_selector + " [class*='category']",
                    }
                    css_result, css_error = await scrape_with_css(url, selectors)
                    if css_result:
                        products = []
                        for item in css_result:
                            if isinstance(item, dict):
                                # Only extract: name, price, image, type
                                product = {
                                    "name": str(item.get("name", "")).strip(),
                                    "price": str(item.get("price", "")).strip(),
                                    "image": str(item.get("image", "")).strip(),
                                    "type": str(item.get("type", "")).strip(),
                                }
                                if product["name"] or product["price"]:
                                    products.append(product)
                        if products:
                            return products[:300], None
                
                # Return empty array with helpful message
                if last_error and ("rate_limit" in last_error.lower() or "tokens per minute" in last_error.lower()):
                    return [], "Page too large. Add CSS selector (e.g., '.product-item') to target products."
                
                return [], f"Extraction failed. Add CSS selector to target products."
            
            # Process result after successful model
            if not result:
                return None, "Failed to get result from crawler"
            
            if not result.success:
                error_msg = getattr(result, 'error_message', None) or "Failed to scrape website"
                return None, f"Scraping failed: {error_msg}"
            
            if not result.extracted_content:
                return None, "No content extracted. The page might be empty or blocked."
        else:
            # OpenAI or other provider - use directly
            llm_strategy = LLMExtractionStrategy(
                provider=provider,
                api_token=api_key,
                extraction_type="block",
                instruction=instruction,
                input_format="markdown",
                verbose=False,
            )
            
            browser_config = get_browser_config()
            config = CrawlerRunConfig(
                cache_mode=CacheMode.BYPASS,
                extraction_strategy=llm_strategy,
                css_selector=css_selector,
            )
            
            async with AsyncWebCrawler(config=browser_config) as crawler:
                result = await crawler.arun(url=url, config=config)
            
            if not result:
                return None, "Failed to get result from crawler"
            
            if not result.success:
                error_msg = getattr(result, 'error_message', None) or "Failed to scrape website"
                return None, f"Scraping failed: {error_msg}"
            
            if not result.extracted_content:
                return None, "No content extracted. The page might be empty or blocked."
        
        # Process result (common for both Groq and OpenAI)
        try:
            # Safely get and clean content
            content = str(result.extracted_content).strip()
            if not content:
                return None, "Extracted content is empty"
            
            # Remove markdown code blocks if present
            if content.startswith("```"):
                parts = content.split("```")
                if len(parts) > 1:
                    content = parts[1]
                    if content.startswith("json"):
                        content = content[4:]
            content = content.strip()
            
            if not content:
                return None, "Content is empty after cleaning"
            
            # Try to parse as JSON
            data = json.loads(content)
            
            # Normalize data structure
            if isinstance(data, dict):
                # If single object, check if it has products array
                if "products" in data:
                    data = data["products"]
                else:
                    data = [data]
            elif not isinstance(data, list):
                data = [data] if data else []
            
            # Ensure all items are dicts and extract only: name, price, image, type
            products = []
            for item in data:
                if isinstance(item, dict):
                    # Extract only: name, price, image, type - nothing else
                    product = {
                        "name": str(item.get("name", item.get("title", item.get("product_name", "")))).strip(),
                        "price": str(item.get("price", item.get("cost", item.get("amount", "")))).strip(),
                        "image": str(item.get("image", item.get("image_url", item.get("img", item.get("photo", ""))))).strip(),
                        "type": str(item.get("type", item.get("category", item.get("product_type", "")))).strip(),
                    }
                    # Only add if has at least name or price
                    if product["name"] or product["price"]:
                        products.append(product)
            
            # Return up to 300 products, even if partial
            return products[:300] if products else [], None
            
        except json.JSONDecodeError as e:
            # If JSON parsing fails, return error with content preview
            content_preview = content[:500] if 'content' in locals() and content else "No content available"
            return None, f"Failed to parse JSON response. Error: {str(e)}. Content preview: {content_preview}"
        except Exception as e:
            return None, f"Error processing extracted content: {str(e)}"
        else:
            # No API key - use CSS selector method
            if css_selector:
                selectors = {
                    "name": css_selector + " h2, " + css_selector + " h3, " + css_selector + " .title, " + css_selector + " .name",
                    "price": css_selector + " .price, " + css_selector + " [class*='price']",
                    "image": css_selector + " img",
                    "type": css_selector + " .category, " + css_selector + " [class*='category']",
                }
                css_result, css_error = await scrape_with_css(url, selectors)
                if css_result:
                    products = []
                    for item in css_result:
                        if isinstance(item, dict):
                            # Only extract: name, price, image, type
                            product = {
                                "name": str(item.get("name", "")).strip(),
                                "price": str(item.get("price", "")).strip(),
                                "image": str(item.get("image", "")).strip(),
                                "type": str(item.get("type", "")).strip(),
                            }
                            if product["name"] or product["price"]:
                                products.append(product)
                    return products[:300] if products else [], None
            else:
                return [], "No API key and no CSS selector. Add CSS selector (e.g., '.product-item') to extract products."
                
    except Exception as e:
        return None, str(e)


def save_to_json(data, filename):
    """Save data to JSON file."""
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    return filepath


@app.route('/')
def index():
    """Main page."""
    return render_template('index.html')


@app.route('/api/scrape', methods=['POST'])
def scrape():
    """API endpoint for scraping."""
    try:
        # Validate request
        if not request.json:
            return jsonify({'error': 'Request body is required'}), 400
        
        data = request.json
        url = data.get('url', '').strip() if data.get('url') else ''
        method = data.get('method', 'simple')  # 'llm', 'css', 'simple'
        css_selector = data.get('css_selector', '').strip() if data.get('css_selector') else None
        css_selectors = data.get('css_selectors', '') if data.get('css_selectors') else ''  # JSON string for CSS extraction
        
        if not url:
            return jsonify({'error': 'URL is required'}), 400
        
        # Generate unique session ID
        session_id = str(uuid.uuid4())
        
        # Run async scraping
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            if method == 'llm':
                result, error = loop.run_until_complete(
                    scrape_with_llm(url, css_selector, schema=None, instruction=None)
                )
            elif method == 'css':
                try:
                    selectors = json.loads(css_selectors) if css_selectors else {}
                    result, error = loop.run_until_complete(
                        scrape_with_css(url, selectors)
                    )
                except json.JSONDecodeError as e:
                    return jsonify({'error': f'Invalid CSS selectors JSON: {str(e)}'}), 400
            else:  # simple - now extracts products
                result, error = loop.run_until_complete(
                    scrape_products(url, css_selector)
                )
            
            # Only return data if we have products
            if error and not result:
                result = []
            
            if not result:
                result = []
            
            if not isinstance(result, list):
                result = [result]
            
            # Filter out empty products
            result = [p for p in result if isinstance(p, dict) and (p.get("name") or p.get("price"))]
            
            # Don't save empty files
            if not result or len(result) == 0:
                return jsonify({
                    'success': False,
                    'error': 'No products found. Try adding a CSS selector (e.g., ".product-item") to target product containers.',
                    'data': [],
                    'count': 0
                }), 200
            
            # Save JSON file only if we have data
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            json_filename = f'products_{timestamp}_{session_id[:8]}.json'
            
            json_path = save_to_json(result, json_filename)
            
            if not json_path:
                return jsonify({
                    'success': False,
                    'error': 'Failed to save JSON file',
                    'data': result,
                    'count': len(result)
                }), 500
            
            return jsonify({
                'success': True,
                'data': result,
                'count': len(result),
                'file': json_filename,
            })
            
        except Exception as e:
            return jsonify({'error': f'Scraping error: {str(e)}'}), 500
        finally:
            loop.close()
            
    except Exception as e:
        return jsonify({'error': f'Server error: {str(e)}'}), 500


@app.route('/api/download/<filename>')
def download(filename):
    """Download file endpoint."""
    try:
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], secure_filename(filename))
        if os.path.exists(filepath):
            return send_file(filepath, as_attachment=True)
        else:
            return jsonify({'error': 'File not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/cleanup', methods=['POST'])
def cleanup():
    """Clean up old files."""
    try:
        # Remove files older than 1 hour
        import time
        current_time = time.time()
        removed = 0
        
        for filename in os.listdir(app.config['UPLOAD_FOLDER']):
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            if os.path.isfile(filepath):
                file_time = os.path.getmtime(filepath)
                if current_time - file_time > 3600:  # 1 hour
                    os.remove(filepath)
                    removed += 1
        
        return jsonify({'success': True, 'removed': removed})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=True)
