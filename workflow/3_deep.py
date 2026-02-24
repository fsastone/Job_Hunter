import sys
import asyncio
import argparse
import random
from pathlib import Path

# 修正路徑以引用 backend
WORKFLOW_DIR = Path(__file__).parent.absolute()
PROJECT_ROOT = WORKFLOW_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.database import get_db_connection, update_job_details
from backend.logic.scraper.cakeresume_scraper import JobDetailScraper

def get_target_jobs(limit=3):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    query = "SELECT id, url, company, title FROM jobs WHERE is_high_value = 1 AND is_detailed_scraped = 0 ORDER BY final_score DESC"
    params = []
    
    if limit > 0:
        query += " LIMIT ?"
        params.append(limit)
        
    cursor.execute(query, params)
    jobs = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jobs

def reset_job_status(ids):
    """將指定的 ID 重置為未掃描狀態，以便重新抓取"""
    conn = get_db_connection()
    cursor = conn.cursor()
    placeholders = ','.join(['?'] * len(ids))
    cursor.execute(f"UPDATE jobs SET is_detailed_scraped = 0 WHERE id IN ({placeholders})", ids)
    conn.commit()
    print(f"[Deep_Scan] 已將 ID {ids} 重置為待掃描狀態。")
    conn.close()

async def main():
    parser = argparse.ArgumentParser(description="深度掃描職缺詳情")
    parser.add_argument("--limit", type=int, default=0, help="本次抓取的數量限制 (0 或負數代表不限制)")
    parser.add_argument("--reset_ids", type=str, help="強制重置指定的 ID (逗號分隔)，例如: 7,13,14")
    parser.add_argument("--reset_high_value", action="store_true", help="重置所有高價值職缺的掃描狀態以進行重新抓取")
    args = parser.parse_args()

    if args.reset_ids:
        ids_to_reset = [int(i.strip()) for i in args.reset_ids.split(',')]
        reset_job_status(ids_to_reset)
    
    if args.reset_high_value:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE jobs SET is_detailed_scraped = 0 WHERE is_high_value = 1")
        conn.commit()
        print(f"[Deep_Scan] 已將所有高價值職缺重置為待掃描狀態。")
        conn.close()

    jobs = get_target_jobs(limit=args.limit)
    if not jobs:
        print("[Deep_Scan] 沒有待爬取的職缺。")
        return

    print(f"[Deep_Scan] 準備爬取 {len(jobs)} 筆詳細資料...")
    scraper = JobDetailScraper()
    
    for job in jobs:
        job_id = job['id']
        company = job['company']
        title = job['title']
        url = job['url']

        print(f"[Deep_Scan] 正在抓取: ID {job_id} | {company}")
        try:
            details = await scraper.scrape_detail(url)
            if details:
                if details.get("is_closed"):
                    # 職缺已關閉，更新資料庫標記
                    conn = get_db_connection()
                    cursor = conn.cursor()
                    cursor.execute("UPDATE jobs SET is_high_value = 0, is_detailed_scraped = 1 WHERE id = ?", (job_id,))
                    conn.commit()
                    conn.close()
                    print(f"[Deep_Scan] 職缺已失效: ID {job_id} | 已從高價值列表移除")
                else:
                    update_job_details(url, details, job_id=job_id)
                    print(f"[Deep_Scan] 抓取成功: ID {job_id} | {title[:30]}...")
            else:
                print(f"[Deep_Scan] 抓取失敗: ID {job_id} | 內容為空")
        except Exception as e:
            print(f"[Deep_Scan] 抓取失敗: ID {job_id} | {str(e)}")
            
        # 隨機休眠 2-4 秒，避免頻繁請求
        delay = random.uniform(2, 4)
        await asyncio.sleep(delay)

    if hasattr(scraper, 'close'):
        await scraper.close()

if __name__ == "__main__":
    asyncio.run(main())