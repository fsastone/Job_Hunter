import json
import sys
import os
from pathlib import Path

# 取得 backend 資料夾的絕對路徑並加入 sys.path
backend_dir = Path(__file__).parent.parent.absolute()
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from database import init_db, upsert_job, get_db_connection
from config import DATA_DIR

def sync_json_to_db():
    """將 Stage 1 爬到的 JSON 檔案同步到 SQLite"""
    init_db()
    all_json_files = list(DATA_DIR.glob("cakeresume_raw_*.json"))
    
    count = 0
    for json_file in all_json_files:
        kw_tag = json_file.stem.replace("cakeresume_raw_", "").replace("_", " ")
        with open(json_file, "r", encoding="utf-8") as f:
            jobs = json.load(f)
            for job in jobs:
                job['category_tag'] = kw_tag
                upsert_job(job)
                count += 1
    print(f"[Filter] 已同步 {count} 筆職缺至資料庫。")

def apply_high_value_filter(min_annual_salary=1000000):
    """
    篩選邏輯：
    1. 月薪換算為年薪 (假設 13 個月)
    2. 排除關鍵字 (Junior, 實習, Intern)
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # 重置標記
    cursor.execute("UPDATE jobs SET is_high_value = 0")
    
    # 這裡實作簡單的過濾邏輯
    # 注意：SQLite 沒有強大的字串處理，複雜邏輯我們會拉到 Python 做
    cursor.execute("SELECT id, title, min_salary, salary_type FROM jobs")
    rows = cursor.fetchall()
    
    high_value_ids = []
    exclude_keywords = ['junior', '實習', 'intern', '工讀', 'trainee']
    
    for row in rows:
        is_high = False
        title_lower = row['title'].lower()
        
        # 1. 排除關鍵字
        if any(kw in title_lower for kw in exclude_keywords):
            continue
            
        # 2. 薪資換算 (簡單粗暴版)
        annual_salary = 0
        ms = row['min_salary'] if row['min_salary'] else 0
        
        if row['salary_type'] == 'monthly':
            annual_salary = ms * 13
        elif row['salary_type'] == 'yearly':
            annual_salary = ms
            
        if annual_salary >= min_annual_salary:
            is_high = True
            
        if is_high:
            high_value_ids.append(row['id'])
            
    # 批次更新
    if high_value_ids:
        cursor.execute(f"UPDATE jobs SET is_high_value = 1 WHERE id IN ({','.join(map(str, high_value_ids))})")
    
    conn.commit()
    conn.close()
    print(f"[Filter] 篩選完成，共標記 {len(high_value_ids)} 筆高價值職缺。")

def get_target_urls():
    """獲取需要進行深度爬取的 URL 列表"""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT url FROM jobs WHERE is_high_value = 1 AND is_detailed_scraped = 0")
    urls = [row['url'] for row in cursor.fetchall()]
    conn.close()
    return urls

if __name__ == "__main__":
    sync_json_to_db()
    apply_high_value_filter()
    targets = get_target_urls()
    print(f"[Filter] 待爬取詳細頁面數量: {len(targets)}")
