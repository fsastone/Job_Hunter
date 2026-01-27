import asyncio
import sys
import os
from pathlib import Path

# 設定路徑以便匯入 scraper
sys.path.append(os.path.join(os.getcwd(), "backend"))
from scraper.cakeresume_scraper import CakeResumeScraper

async def test_dry_run():
    print("=== [Dry Run] Starting single page test for keyword: Python ===")
    
    # Initialize scraper
    scraper = CakeResumeScraper(headless=True)
    
    keyword = "Python"
    pages = 1
    
    try:
        print(f"Scraping {pages} page(s)...")
        results = await scraper.scrape_jobs(keyword, pages=pages)
        
        if results:
            print(f"\n[Test Success]")
            print(f"Total jobs found: {len(results)}")
            print(f"First job: {results[0]['title']} @ {results[0]['company']}")
            
            # Check if file exists
            json_file = Path(f"backend/data/cakeresume_raw_{keyword}.json")
            if json_file.exists():
                print(f"JSON file created at: {json_file.absolute()}")
        else:
            print("\n[Test Failed] No data scraped.")
            
    except Exception as e:
        print(f"\n[Error] Exception occurred: {e}")

if __name__ == "__main__":
    asyncio.run(test_dry_run())
