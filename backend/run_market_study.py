import asyncio
import time
import json
import pandas as pd
import sys
import os
from pathlib import Path

# 確保能找到 scraper 與 config 模組
sys.path.append(str(Path(__file__).parent))
from scraper.cakeresume_scraper import CakeResumeScraper
from config import DATA_DIR

async def run_market_study():
    keywords = [
        "Technical Product Manager", 
        "AI Engineer", 
        "Solution Architect", 
        "Python Backend", 
        "Data Analyst"
    ]
    
    scraper = CakeResumeScraper(headless=True)
    
    # 使用來自 config 的統一資料夾
    data_dir = DATA_DIR

    print(f"=== [市場研究] 啟動 - 預計處理 {len(keywords)} 個職缺類別 ===")
    
    for i, kw in enumerate(keywords):
        print(f"\n({i+1}/{len(keywords)}) 正在爬取: {kw} ...")
        
        try:
            # 抓取 5 頁，每頁 10 筆，預計抓取 50 筆
            results = await scraper.scrape_jobs(kw, pages=5)
            print(f"  > 完成！抓取到 {len(results)} 筆職缺。")
            
            if i < len(keywords) - 1:
                cool_down = 60
                print(f"  > [防護] 冷卻中，請等候 {cool_down} 秒避免被封鎖...")
                await asyncio.sleep(cool_down)
                
        except Exception as e:
            print(f"  > [錯誤] 關鍵字 '{kw}' 處理失敗: {e}")

    print("\n=== [資料整合] 正在產出最終報表 ===")
    all_json_files = list(data_dir.glob("cakeresume_raw_*.json"))
    
    combined_dfs = []
    for json_file in all_json_files:
        try:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                if data:
                    df = pd.DataFrame(data)
                    kw_tag = json_file.stem.replace("cakeresume_raw_", "").replace("_", " ")
                    df["category_tag"] = kw_tag
                    combined_dfs.append(df)
        except Exception as e:
            print(f"讀取 {json_file.name} 時出錯: {e}")

    if combined_dfs:
        master_df = pd.concat(combined_dfs, ignore_index=True)
        # 欄位重新排版
        cols = ["category_tag", "title", "company", "salary_raw", "min_salary", "max_salary", "location", "link", "update_info"]
        # 只保留現有的欄位，避免報錯
        cols = [c for c in cols if c in master_df.columns]
        master_df = master_df[cols]
        
        output_csv = data_dir / "market_study_master.csv"
        # utf-8-sig 讓 Excel 開啟時自動辨識為 UTF-8
        master_df.to_csv(output_csv, index=False, encoding="utf-8-sig")
        print(f"\n[完成] 報表已儲存至: {output_csv}")
        print(f"總計抓取職缺數: {len(master_df)}")
    else:
        print("\n[警告] 未能抓取到任何有效資料。")

if __name__ == "__main__":
    asyncio.run(run_market_study())
