import sys
import asyncio
from pathlib import Path

# 修正路徑以引用 backend
WORKFLOW_DIR = Path(__file__).parent.absolute()
PROJECT_ROOT = WORKFLOW_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.database import get_db_connection, update_job_details
from backend.logic.scraper.cakeresume_scraper import JobDetailScraper

def get_target_urls(limit=3):
# ... (keep existing get_target_urls)
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT url FROM jobs 
        WHERE is_high_value = 1 AND is_detailed_scraped = 0 
        ORDER BY final_score DESC 
        LIMIT ?
    """, (limit,))
    urls = [row['url'] for row in cursor.fetchall()]
    conn.close()
    return urls

async def main():
    urls = get_target_urls(limit=3)
    if not urls:
        print("[DeepScan] 沒有待爬取的職缺。")
        return

    print(f"[DeepScan] 準備爬取 {len(urls)} 筆詳細資料...")
    scraper = JobDetailScraper()
    
    for url in urls:
        print(f"[DeepScan] 正在抓取: {url}")
        details = await scraper.scrape_detail(url)
        if details:
            update_job_details(url, details)
            print(f"  - 成功更新詳細資訊")
        await asyncio.sleep(2)

    # JobDetailScraper might not have close() method, let's check
    if hasattr(scraper, 'close'):
        await scraper.close()

if __name__ == "__main__":
    asyncio.run(main())
