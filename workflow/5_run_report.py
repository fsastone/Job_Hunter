import os
import sys
import argparse
from pathlib import Path
from google import genai
from dotenv import load_dotenv

# 修正路徑以引用 backend
WORKFLOW_DIR = Path(__file__).parent.absolute()
PROJECT_ROOT = WORKFLOW_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.database import get_db_connection

load_dotenv(PROJECT_ROOT / ".env")

def get_high_value_data(limit=None):
    """從資料庫提取已深度掃描的高價值職缺資料"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    query = """
        SELECT title, category_tag, description, requirements 
        FROM jobs 
        WHERE is_high_value = 1 AND is_detailed_scraped = 1
        ORDER BY final_score DESC
    """
    if limit:
        query += f" LIMIT {limit}"
        
    cursor.execute(query)
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def generate_report(job_data_list):
    """呼叫 Gemini 進行市場需求分析"""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("[Error] 找不到 GEMINI_API_KEY")
        return

    client = genai.Client(api_key=api_key)
    
    # 組合資料文本
    context_parts = []
    for i, job in enumerate(job_data_list):
        part = f"--- Job #{i+1} ---\nTitle: {job['title']}\nCategory: {job['category_tag']}\n"
        part += f"Requirements: {job['requirements']}\nDescription: {job['description']}\n"
        context_parts.append(part)
    
    full_context = "\n".join(context_parts)

    prompt = f"""
# Role
你是一位資深的技術招募專家與市場數據分析師。

# Task
請根據提供的多份職缺描述 (JD)，分析該產業目前的趨勢，並產出一份「市場情報與轉型建議報告」。

# Requirements
分析並歸納出以下項目：
1. **核心程式語言排行榜**：最常被提及的程式語言與工具。
2. **必備硬技能 (Hard Skills)**：如 API 開發、硬體串接、特定雲端平台等。
3. **軟技能與特質 (Soft Skills)**：如利害關係人管理、從 0 到 1 的能力等。
4. **高頻關鍵字**：最常出現在需求中的專業術語 (適合放入履歷以通過 ATS)。
5. **轉型建議**：針對想進入此領域的「業務專案經理 (BPM)」，應如何補強技術包裝或學習方向。

# Input Data
{full_context}

# Output Format
請使用 Markdown 格式輸出。
"""

    print(f"[AI] 正在分析 {len(job_data_list)} 筆職缺資料並生成報告...")
    try:
        # 使用 gemini-2.0-flash 進行高效分析
        response = client.models.generate_content(
            model='gemini-2.0-flash', 
            contents=prompt
        )
        return response.text
    except Exception as e:
        return f"AI 分析失敗: {str(e)}"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成市場分析報告")
    parser.add_argument("--test", action="store_true", help="測試模式：僅分析前 5 筆職缺")
    parser.add_argument("--limit", type=int, help="限制分析的職缺數量")
    args = parser.parse_args()

    # 決定採樣數量
    fetch_limit = args.limit if args.limit else (5 if args.test else None)
    
    jobs = get_high_value_data(limit=fetch_limit)
    
    if not jobs:
        print("[Report] 資料庫中沒有已完成深度掃描的高價值職缺。")
        sys.exit(0)

    report_content = generate_report(jobs)
    
    # 輸出並儲存
    output_path = PROJECT_ROOT / "output" / "market_analysis_report.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(report_content)
    
    print("-" * 30)
    print(report_content)
    print("-" * 30)
    print(f"[Success] 報告已生成並儲存至: {output_path}")
