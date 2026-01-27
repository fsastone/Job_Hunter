import asyncio
import sys
import random
from pathlib import Path

sys.path.append(str(Path(__file__).parent))
from scraper.cakeresume_scraper import JobDetailScraper
from analyzer.filter import get_target_urls
from database import update_job_details

async def main(max_scans=5):
    """
    max_scans: 本次執行最多爬取的職缺數量，預設為 5 以策安全。
    """
    targets = get_target_urls()
    print(f"[Deep Scan] 發現 {len(targets)} 個高價值職缺待爬取。")
    
    if not targets:
        return

    # 限制本次執行的數量
    to_scan = targets[:max_scans]
    print(f"[Deep Scan] 本次將處理前 {len(to_scan)} 個職缺...")

    scraper = JobDetailScraper(headless=True)
    
    for url in to_scan:
        try:
            details = await scraper.scrape_detail(url)
            update_job_details(url, details)
            print(f"  > [Success] 已更新: {url}")
            
            # 每個職缺之間隨機休眠 10-20 秒，極致防護
            delay = random.uniform(10, 20)
            print(f"  > [Wait] 為了防爬蟲，休眠 {delay:.2f} 秒...")
            await asyncio.sleep(delay)
            
        except Exception as e:
            print(f"  > [Error] 處理 {url} 失敗: {e}")

if __name__ == "__main__":
    # 您可以手動調整這個數字
    SCAN_LIMIT = 3
    asyncio.run(main(max_scans=SCAN_LIMIT))
