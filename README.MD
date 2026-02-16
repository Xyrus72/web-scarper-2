# Web Scraper - Extract Data to CSV & JSON

A powerful web scraping tool with a beautiful web interface that allows you to extract data from any website and download it as CSV or JSON files.

## Features

- 🌐 **Simple Scraping**: Extract text content from any webpage
- 🎯 **CSS Selector Extraction**: Target specific elements using CSS selectors
- 🤖 **AI-Powered Extraction**: Use LLM to intelligently extract structured data
- 📥 **Multiple Formats**: Download data as CSV or JSON
- 🎨 **Beautiful UI**: Modern, responsive web interface
- ⚡ **Fast & Efficient**: Built on Crawl4AI

## Installation

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Set up environment variables (optional, for AI-powered extraction):
Create a `.env` file:
```
GROQ_API_KEY=your_groq_api_key_here
# OR
OPENAI_API_KEY=your_openai_api_key_here
```

## Usage

### Start the Web Server

```bash
python app.py
```

The web interface will be available at `http://localhost:5000`

### Using the Web Interface

1. **Enter URL**: Paste the website URL you want to scrape
2. **Choose Method**:
   - **Simple**: Extract text content (no API key needed)
   - **CSS Selector**: Extract specific elements using CSS selectors
   - **AI-Powered**: Use AI to intelligently extract structured data (requires API key)
3. **Configure Options**: Add CSS selectors if needed
4. **Click "Start Scraping"**: Wait for the scraping to complete
5. **Download**: Click the download buttons to get CSV or JSON files

### API Usage

You can also use the API directly:

```bash
curl -X POST http://localhost:5000/api/scrape \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com",
    "method": "simple"
  }'
```

## Scraping Methods

### 1. Simple Method
Extracts basic text content from the webpage.

```json
{
  "url": "https://example.com",
  "method": "simple"
}
```

### 2. CSS Selector Method
Extract specific elements using CSS selectors.

```json
{
  "url": "https://example.com",
  "method": "css",
  "css_selectors": "{\"title\": \"h1\", \"price\": \".price\", \"description\": \".desc\"}"
}
```

### 3. AI-Powered Method
Use AI to intelligently extract structured data. Requires API key.

```json
{
  "url": "https://example.com",
  "method": "llm",
  "css_selector": ".product-item"
}
```

## File Structure

```
.
├── app.py                 # Flask web application
├── main.py               # Original CLI scraper
├── config.py            # Configuration
├── requirements.txt     # Python dependencies
├── templates/
│   └── index.html      # Web interface
├── utils/
│   ├── scraper_utils.py
│   └── data_utils.py
├── models/
│   └── venue.py
└── downloads/          # Generated CSV/JSON files (auto-created)
```

## Troubleshooting

### No data extracted
- Check if the URL is accessible
- Try a different scraping method
- For CSS selector method, verify your selectors are correct
- For AI method, ensure your API key is set correctly

### API key issues
- Make sure `.env` file exists in the project root
- Verify your API key is valid
- Check that the key name matches (GROQ_API_KEY or OPENAI_API_KEY)

### Port already in use
Change the port by setting the PORT environment variable:
```bash
set PORT=5001
python app.py
```

## Notes

- Downloaded files are stored in the `downloads/` directory
- Files older than 1 hour are automatically cleaned up
- The scraper respects robots.txt and rate limits
- For best results with AI extraction, provide clear CSS selectors to narrow down the content

## License

MIT
