# Job Hunter - AI 驅動的自動化求職系統

這是一個利用 Python、Playwright、SQLite 與 Gemini AI 打造的自動化求職工具。

## 核心功能

- **兩階段爬蟲 (Two-Stage Scraper)**: 第一階段快速抓取搜尋列表，第二階段深度抓取高價值職缺內容。
- **企業價值評估 (Company Valuation Engine)**: 整合 `twstock` 與 `rapidfuzz` 自動識別上市櫃與外商職缺。
- **AI 履歷客製化**: 利用 Gemini API 針對高評分職缺自動改寫，並透過 RenderCV 生成專業 PDF。

## 數據邏輯流程 (Data Logic Flow)

系統採四階段運作，確保資料從原始抓取到最終產出的過程高效且具備可追蹤性：

1.  **Stage 1: 原始採集 (`workflow/1_run_market_study.py`)**
    *   **邏輯**：使用關鍵字進行廣度搜尋，捲動列表並抓取初步詮釋資料（標題、公司、薪資字串、連結）。
    *   **儲存**：產出 JSON 原始檔存放於 `backend/data/` 作為暫存緩衝。

2.  **Stage 2: 同步、評分與清理 (`workflow/2_run_filter.py`)**
    *   **同步**：讀取 `backend/data/` 中的 JSON，透過 `ON CONFLICT(url)` 邏輯 Upsert 至 SQLite 資料庫。
    *   **歸檔**：處理完畢的 JSON 會自動移至 `backend/data/archive/` 避免重複處理。
    *   **評分**：調用 `CompanyScorer` 進行模糊比對（上市櫃）與關鍵字掃描（外商），更新 `final_score` 與分析標籤。
    *   **清理**：自動刪除超過 7 天未更新的過期職缺，維持資料庫新鮮度。

3.  **Stage 3: 深度掃描 (`workflow/3_run_deep_scan.py`)**
    *   **選取**：從資料庫撈取高評分且尚未爬取詳細內容的職缺（依評分排序）。
    *   **更新**：進入職缺詳情頁抓取完整的描述與需求文字，存回資料庫並標記為 `is_detailed_scraped`。

4.  **AI 客製化生成 (`workflow/4_run_resume_tailor.py`)**
    *   **改寫**：提取資料庫中評分最高的已掃描職缺，結合 Gemini API 與 `my_cv_v4.yaml` 母片生成針對性的履歷內容。
    *   **渲染**：呼叫 RenderCV 引擎產出 PDF，檔名會包含資料庫 ID (例如 `ID76_CV_Logitech_v4.pdf`)，以便追蹤回資料庫原始紀錄。

5.  **市場情報分析 (`workflow/5_run_report.py`)**
    *   **分析**：ETL 所有高價值且已掃描的職缺內容，利用 Gemini API 進行大數據歸納。
    *   **產出**：生成 `market_analysis_report.md`，列出核心技能排行榜與針對 BPM 的轉型建議。

## 專案結構圖

所有可執行的腳本皆位於 `workflow/` 資料夾中，請依序執行：

1. **初步採集**:
   ```powershell
   python workflow/1_run_market_study.py
   ```

2. **評分與篩選**:
   ```powershell
   python workflow/2_run_filter.py
   ```

3. **深度採集**:
   ```powershell
   python workflow/3_run_deep_scan.py
   ```

4. **生成履歷**:
   ```powershell
   python workflow/4_run_resume_tailor.py --cv v4
   ```

## 配置說明

- **關鍵字與評分權重**: 於 `backend/core/config.py` 中調整 `FOREIGN_KEYWORDS`, `BLACKLIST_KEYWORDS` 與 `HIGH_VALUE_THRESHOLD`。
- **履歷母片**: 存放於 `backend/logic/resume/my_cv_v4.yaml`。
