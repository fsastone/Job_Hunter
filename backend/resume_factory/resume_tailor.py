import os
import sys
import subprocess
import shutil
import argparse
import re
from pathlib import Path
from google import genai
from dotenv import load_dotenv

# 設定路徑與環境
CURRENT_DIR = Path(__file__).parent.absolute()
BACKEND_DIR = CURRENT_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.append(str(BACKEND_DIR))

load_dotenv(BACKEND_DIR.parent / ".env")

# 核心工作目錄：backend/resume_factory
RESUME_DIR = CURRENT_DIR
# 最終存放目錄：D:/Dev/Job_Hunter/output/resumes
OUTPUT_BASE = BACKEND_DIR.parent / "output" / "resumes"

class ResumeTailor:
    def __init__(self, api_key=None, master_cv_path=None):
        self.master_cv_path = Path(master_cv_path) if master_cv_path else None
        self.model_id = 'gemini-2.5-flash'
        if api_key:
            self.client = genai.Client(api_key=api_key)
        else:
            self.client = None
        OUTPUT_BASE.mkdir(parents=True, exist_ok=True)

    def _sanitize_filename(self, text, max_len=20):
        """極簡化檔名：移除括號、特殊字元並限制長度"""
        text = re.sub(r'\(.*\)', '', text)
        clean_text = re.sub(r'[^\w\u4e00-\u9fff]', '_', text)
        clean_text = re.sub(r'_+', '_', clean_text).strip('_')
        if len(clean_text) > max_len:
            clean_text = clean_text[:max_len]
        return clean_text

    def _prepare_prompt(self, master_cv, job_data):
        return f"""
你是一位專業的獵頭與履歷專家。請幫我針對下方的「目標職缺」客製化我的「Master CV (YAML格式)」。

### 目標職缺資訊：
公司：{job_data.get('company', 'Unknown')}
職稱：{job_data.get('title', 'Unknown')}
描述：{job_data.get('description', 'N/A')}
需求：{job_data.get('requirements', 'N/A')}

### 我的 Master CV (YAML)：
{master_cv}

### 修改指令：
1. 僅修改 'summary' 與 'experience' 中的 'highlights' 區塊。
2. 在 'summary' 中，強調我的背景如何解決該職缺的痛點。
3. 在 'experience' 的 'highlights' 中，調整用詞以包含職缺描述中的關鍵字。
4. **長度限制**：請保持內容精簡，目標是讓最終生成的 PDF 只有 1 頁。
5. **絕對不要編造事實**，僅調整強調的重點與敘述方式。
6. **重要：嚴禁修改任何 YAML 的 Key 名稱** (例如 'label' 絕對不能改成 'name')。
7. **重要：絕對不要在 YAML 內容中使用任何 Markdown 格式 (如 **粗體**)**。
8. **輸出規範**：僅回傳修改後的完整 YAML 內容。不要包含 Markdown 的代碼區塊標籤。
"""

    def run_rendercv(self, yaml_path):
        """執行 RenderCV 並將產出的 PDF 移至 output 資料夾"""
        yaml_path = Path(yaml_path).absolute()
        file_prefix = yaml_path.stem
        print(f"[Render] 正在處理: {file_prefix}...")
        
        # RenderCV 預設會在 YAML 同級目錄下產生 rendercv_output
        render_out = yaml_path.parent / "rendercv_output"
        if render_out.exists():
            shutil.rmtree(render_out)
        
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"

        result = subprocess.run(
            ["rendercv", "render", str(yaml_path)],
            cwd=yaml_path.parent,
            capture_output=True,
            text=True,
            encoding='utf-8',
            env=env
        )
        
        if result.returncode != 0:
            print(f"[Error] RenderCV 失敗!\nSTDOUT: {result.stdout}\nSTDERR: {result.stderr}")
            return False

        # 搜尋產出的 PDF
        generated_pdfs = list(render_out.glob("**/*.pdf"))
        
        if generated_pdfs:
            target_pdf = max(generated_pdfs, key=os.path.getmtime)
            final_pdf_path = OUTPUT_BASE / f"{file_prefix}.pdf"
            shutil.copy2(str(target_pdf), str(final_pdf_path))
            print(f"[Success] PDF 已生成/更新: {final_pdf_path}")
            
            # 清理產出的雜物資料夾
            if render_out.exists():
                shutil.rmtree(render_out)
            return True
        else:
            print(f"[Error] 找不到產出的 PDF 檔案。")
            if render_out.exists():
                print("[Debug] 產出目錄內容:")
                for f in render_out.glob("**/*"):
                    print(f"  - {f.relative_to(render_out)}")
            return False

    def tailor(self, job_data, cv_version):
        if not self.master_cv_path or not self.client:
            print("[Error] 缺少 Master CV 或 API Key，無法執行 AI 客製化。")
            return

        with open(self.master_cv_path, 'r', encoding='utf-8') as f:
            master_cv_content = f.read()

        print(f"[AI] 正在為 {job_data.get('company')} 生成客製化內容...")
        prompt = self._prepare_prompt(master_cv_content, job_data)
        
        try:
            response = self.client.models.generate_content(model=self.model_id, contents=prompt)
            tailored_yaml = response.text.strip()
            if tailored_yaml.startswith("```"):
                lines = tailored_yaml.split("\n")
                if lines[0].startswith("```"): lines = lines[1:]
                if lines[-1].startswith("```"): lines = lines[:-1]
                tailored_yaml = "\n".join(lines)
            tailored_yaml = tailored_yaml.replace("**", "")
        except Exception as e:
            print(f"[Error] AI 生成失敗: {e}")
            return

        # 極簡化命名
        company_clean = self._sanitize_filename(job_data.get('company', 'Target'))
        title_clean = self._sanitize_filename(job_data.get('title', 'Job'))
        file_prefix = f"CV_{company_clean}_{title_clean}_{cv_version}"
        
        # 直接把 YAML 產在最終 output 資料夾，方便使用者修改
        final_yaml_path = OUTPUT_BASE / f"{file_prefix}.yaml"
        with open(final_yaml_path, 'w', encoding='utf-8') as f:
            f.write(tailored_yaml)
        
        print(f"[Info] 已生成客製化 YAML: {final_yaml_path}")
        # 渲染此 YAML
        self.run_rendercv(final_yaml_path)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="客製化履歷工具")
    parser.add_argument("--cv", type=str, choices=["v2", "v3", "master"], default="v2")
    parser.add_argument("--job_id", type=int, help="指定職缺 ID")
    parser.add_argument("--render", type=str, help="手動重新渲染指定的 YAML 檔案 (不使用 AI)")
    
    args = parser.parse_args()

    if args.render:
        tailor = ResumeTailor()
        tailor.run_rendercv(args.render)
        sys.exit(0)

    resume_map = {
        "v2": RESUME_DIR / "my_cv_v2.yaml",
        "v3": RESUME_DIR / "my_cv_v3_TPM.yaml",
        "master": RESUME_DIR / "my_cv.yaml"
    }
    selected_resume = resume_map[args.cv]
    api_key = os.getenv("GEMINI_API_KEY")

    from database import get_db_connection
    conn = get_db_connection()
    cursor = conn.cursor()
    if args.job_id:
        cursor.execute("SELECT company, title, description, requirements FROM jobs WHERE id = ?", (args.job_id,))
    else:
        cursor.execute("SELECT company, title, description, requirements FROM jobs WHERE is_detailed_scraped = 1 ORDER BY updated_at DESC LIMIT 1")
    
    job_row = cursor.fetchone()
    conn.close()

    if job_row:
        tailor = ResumeTailor(api_key, selected_resume)
        job_data = {
            "company": job_row["company"],
            "title": job_row["title"],
            "description": job_row["description"],
            "requirements": job_row["requirements"]
        }
        tailor.tailor(job_data, args.cv)
    else:
        print("找不到職缺。")