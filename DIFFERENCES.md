# Differences Between main.py and app.py

## Overview

Both files use the same underlying scraping technology (Crawl4AI), but serve different purposes:

- **`main.py`**: Command-line script for specific venue scraping
- **`app.py`**: Web application for general-purpose scraping with a user interface

## main.py - CLI Scraper

**Purpose**: Scrapes venue data from a specific website (configured in `config.py`)

**Features**:
- ✅ Command-line interface (run with `python main.py`)
- ✅ Scrapes multiple pages automatically (pagination)
- ✅ Specific to venue data structure (uses `Venue` model)
- ✅ Saves to CSV file (`complete_venues.csv`)
- ✅ Hardcoded URL and CSS selector from `config.py`
- ✅ Checks for "No Results Found" messages
- ✅ Deduplicates venues by name

**Use Case**: 
- When you need to scrape a specific website repeatedly
- For automated data collection tasks
- When you know exactly what website and data structure you need

**Example Usage**:
```bash
python main.py
```

## app.py - Web Scraper

**Purpose**: General-purpose web scraper with a web interface

**Features**:
- ✅ Web interface (run with `python app.py`, then visit `http://localhost:5000`)
- ✅ Works with ANY website URL (user provides it)
- ✅ Three scraping methods:
  - **Simple**: Extract text content
  - **CSS Selector**: Extract specific elements
  - **AI-Powered**: Intelligent extraction using LLM
- ✅ Downloads data as CSV or JSON
- ✅ No hardcoded URLs or selectors
- ✅ Real-time scraping status
- ✅ Beautiful web UI

**Use Case**:
- When you need to scrape different websites
- For one-off scraping tasks
- When you want a user-friendly interface
- When you need to share scraping capabilities with others

**Example Usage**:
```bash
python app.py
# Then open browser to http://localhost:5000
```

## Key Differences Summary

| Feature | main.py | app.py |
|---------|---------|--------|
| **Interface** | Command-line | Web browser |
| **URL Source** | Hardcoded in `config.py` | User input via web form |
| **Data Structure** | Fixed (Venue model) | Flexible (any structure) |
| **Output Format** | CSV only | CSV + JSON |
| **Pagination** | Yes (automatic) | No (single page) |
| **Deduplication** | Yes | No |
| **Use Case** | Specific website | Any website |

## When to Use Which?

### Use `main.py` when:
- You're scraping the same website regularly
- You need pagination support
- You want automated, scheduled scraping
- You're comfortable with command-line tools

### Use `app.py` when:
- You need to scrape different websites
- You want a user-friendly interface
- You need to share scraping with non-technical users
- You want quick, one-off scraping tasks
- You need both CSV and JSON formats

## Technical Differences

### Import Structure
Both use the same imports from `crawl4ai`, but:
- `main.py` imports utilities from `utils.scraper_utils`
- `app.py` has its own scraping functions inline

### Scraping Logic
- `main.py`: Uses `fetch_and_process_page()` with pagination loop
- `app.py`: Uses `scrape_with_llm()`, `scrape_with_css()`, or `scrape_simple()` for single pages

### Error Handling
- `main.py`: Stops on "No Results Found" or empty pages
- `app.py`: Returns errors to web interface, allows retry

## Fixed Issue: LLMConfig Import Error

**Problem**: The installed version of `crawl4ai` doesn't have `LLMConfig` class.

**Solution**: Use `provider` and `api_token` parameters directly in `LLMExtractionStrategy`:

```python
# ❌ OLD (doesn't work):
llm_strategy = LLMExtractionStrategy(
    llm_config=LLMConfig(provider="...", api_token="...")
)

# ✅ NEW (works):
llm_strategy = LLMExtractionStrategy(
    provider="groq/deepseek-r1-distill-llama-70b",
    api_token=os.getenv("GROQ_API_KEY")
)
```

Both files have been updated to use the correct API.
