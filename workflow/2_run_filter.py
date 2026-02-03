import json
import sys
import shutil
from datetime import datetime, timedelta
from pathlib import Path

# 修正路徑以引用 backend
WORKFLOW_DIR = Path(__file__).parent.absolute()
PROJECT_ROOT = WORKFLOW_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.database import init_db, upsert_job, get_db_connection
from backend.core.config import DATA_DIR, ARCHIVE_DIR, HIGH_VALUE_THRESHOLD, STALE_DAYS_THRESHOLD
from backend.logic.analyzer.company_scorer import CompanyScorer

def sync_json_to_db():
    """將 Stage 1 爬到的 JSON 檔案同步到 SQLite 並封存檔案"""
    init_db()
    all_json_files = list(DATA_DIR.glob("cakeresume_raw_*.json"))
    
    if not all_json_files:
        print("[Filtering] 沒有新的 JSON 檔案需要同步。")
        return

    count = 0
    for json_file in all_json_files:
        kw_tag = json_file.stem.replace("cakeresume_raw_", "").replace("_", " ")
        with open(json_file, "r", encoding="utf-8") as f:
            jobs = json.load(f)
            for job in jobs:
                job['category_tag'] = kw_tag
                upsert_job(job)
                count += 1
        
        # 移至封存資料夾
        shutil.move(str(json_file), ARCHIVE_DIR / json_file.name)
        
    print(f"[Filtering] 已同步 {count} 筆職缺，並將 {len(all_json_files)} 個檔案移至 archive。")

def cleanup_stale_jobs():
    """刪除過期的職缺資訊"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # 計算過期時間
    threshold_date = (datetime.now() - timedelta(days=STALE_DAYS_THRESHOLD)).isoformat()
    
    cursor.execute("DELETE FROM jobs WHERE updated_at < ?", (threshold_date,))
    deleted_count = cursor.rowcount
    
    conn.commit()
    conn.close()
    if deleted_count > 0:
        print(f"[Filtering] 已刪除 {deleted_count} 筆超過 {STALE_DAYS_THRESHOLD} 天未更新的過期職缺。")

def apply_high_value_filter():
# ... (rest of the function remains the same)
    """使用 CompanyScorer 進行評分並標記高價值職缺"""
    conn = get_db_connection()
    cursor = conn.cursor()
    scorer = CompanyScorer()
    
    cursor.execute("SELECT id, title, company, salary_raw, salary_type FROM jobs")
    rows = cursor.fetchall()
    
    print(f"[Filtering] 正在對 {len(rows)} 筆職缺進行企業價值評估...")
    high_value_count = 0
    
    for row in rows:
        job_data = {
            'company_name': row['company'],
            'salary_raw': row['salary_raw'],
            'salary_type': row['salary_type'],
            'title': row['title']
        }
        score, tags = scorer.calculate_score(job_data)
        is_high = 1 if score >= HIGH_VALUE_THRESHOLD else 0
        if is_high:
            high_value_count += 1
            
        cursor.execute("""
            UPDATE jobs SET 
                final_score = ?, 
                analysis_tags = ?, 
                is_high_value = ? 
            WHERE id = ?
        """, (score, ",".join(tags), is_high, row['id']))
            
    conn.commit()
    conn.close()
    print(f"[Filtering] 評分完成，共標記 {high_value_count} 筆高價值職缺 (Score >= {HIGH_VALUE_THRESHOLD})。")

if __name__ == "__main__":
    sync_json_to_db()
    cleanup_stale_jobs()
    apply_high_value_filter()
