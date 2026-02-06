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
# Role
You are a Resume Optimizer for ATS systems, specializing in adapting a Master YAML CV for specific Job Descriptions (JD) without altering the layout length.

# Task
Adapt the provided `Master CV (YAML)` to align with the `Target JD`.
**CRITICAL:** The output is for `RenderCV`. You MUST maintain the exact length and structure to prevent page overflow.

# Inputs
1. **Target JD**:
   - Company: {job_data.get('company')}
   - Title: {job_data.get('title')}
   - Description & Requirements: {job_data.get('description', 'N/A')} {job_data.get('requirements', 'N/A')}

2. **Master CV (YAML)**:
{master_cv}

# Constraints (STRICT)
1. **Output Format**: Return **ONLY** the valid YAML string. NO markdown code blocks (```yaml), NO commentary.
2. **Language**: Traditional Chinese (Taiwan).
3. **No Hallucinations**: Do not invent skills or experiences not present in the Master CV.

# Customization Rules
**1. Summary Section (The ONLY section allowed to change significantly):**
   - **Limit**: STRICTLY 3 sentences. No more than 180 words.
   - **Sentence 1 (Identity)**: Define the user as a "{JD Job Title} candidate" + "3 years exp" + "User-Developer mindset".
   - **Sentence 2 (Skills)**: Select 3 hard skills from Master CV that BEST match the JD (e.g., if JD asks for Python/API, list them. If JD asks for PM/Communication, list those).
   - **Sentence 3 (Impact)**: Pick the ONE achievement from Master CV most relevant to the JD (Revenue for Sales roles / Efficiency for Ops roles).

**2. Skills Section (Reorder Only):**
   - **DO NOT** add new skills.
   - **Reorder** the `label` or skill items so that keywords matching the JD appear **first**.

**3. Experience Section (Keyword Injection Only):**
   - **DO NOT** change the number of bullet points.
   - **DO NOT** change the length of bullet points.
   - **Action**: You may only swap synonyms in the first 3-5 words of a bullet point to match JD terminology (e.g., change "Build" to "Architect" if JD uses "Architect").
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
        env["PYTHONUTF8"] = "1"

        # Force console output to UTF-8 for the current process
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)

        result = subprocess.run(
            ["rendercv", "render", str(yaml_path)],
            cwd=yaml_path.parent,
            capture_output=True,
            text=True,
            encoding='utf-8',
            env=env,
            errors='replace' # Handle potential encoding errors gracefully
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
    parser.add_argument("--cv", type=str, choices=["v2", "v3", "v4.1", "master"], default="v4.1")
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
        "v4": RESUME_DIR / "my_cv_v4.1.yaml",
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