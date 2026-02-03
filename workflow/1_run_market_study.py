import sys
import os
from pathlib import Path

# 修正路徑以引用 backend
WORKFLOW_DIR = Path(__file__).parent.absolute()
PROJECT_ROOT = WORKFLOW_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import asyncio
from backend.logic.scraper.cakeresume_scraper import CakeResumeScraper

async def main():
    scraper = CakeResumeScraper()
    # 這裡可以根據需要調整關鍵字
    keywords = ["Project Manager"]
    #keywords = ["Technical Product Manager", "AI Product Manager", "Project Manager", "Architect", "Fintech"]
    for kw in keywords:
        print(f"[List_Scan] 正在抓取關鍵字: {kw}")
        await scraper.scrape_jobs(kw, pages=1) # 預設抓 1 頁測試

if __name__ == "__main__":
    asyncio.run(main())
