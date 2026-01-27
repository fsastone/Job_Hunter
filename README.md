# Job Hunter - AI 驅動的自動化求職系統

這是一個利用 Python、Playwright、SQLite 與 Gemini AI 打造的自動化求職工具。它能自動爬取職缺、篩選高價值機會、並針對每個職缺客製化生成履歷 PDF。

## 核心功能 (Phase 3)

- **兩階段爬蟲 (Two-Stage Scraper)**: 
  - 第一階段：快速抓取搜尋列表並過濾。
  - 第二階段：深度抓取高價值職缺的詳細描述與需求。
- **篩選漏斗 (The Funnel)**: 自動計算年薪並排除低價值職缺，精準鎖定目標。
- **SQLite 資料庫**: 集中管理職缺狀態、爬取進度與詳細內容，支援斷點續爬。
- **手動匯入器 (Parser)**: 支援解析 SingleFile 儲存的 HTML，繞過反爬蟲驗證。
- **AI 履歷客製化**: 利用 Gemini API 針對職缺需求自動微調履歷內容，並透過 RenderCV 生成 PDF。

## 安裝與設定

1. **安裝依賴**:
   ```powershell
   pip install -r requirements.txt
   playwright install chromium
   ```

2. **環境變數**:
   在根目錄建立 `.env` 並填入：
   ```env
   GEMINI_API_KEY=your_key_here
   ```

3. **準備履歷母片**:
   將您的 RenderCV YAML 放置於 `backend/resume_factory/my_cv.yaml`。

## 執行流程

1. **初始採集與篩選**:
   ```powershell
   python backend/run_market_study.py  # 抓取列表
   python backend/analyzer/filter.py   # 同步至 DB 並標記高價值職缺
   ```

2. **深度採集詳細內容**:
   ```powershell
   python -u backend/run_deep_scan.py  # 預設限制 3 筆，逐行即時輸出
   ```

3. **生成客製化履歷**:
   ```powershell
   # 使用泛用型履歷 (v2) 針對最新掃描的職缺進行客製化
   python backend/resume_factory/resume_tailor.py --cv v2

   # 使用技術產品經理履歷 (v3) 針對特定 ID 的職缺進行客製化
   python backend/resume_factory/resume_tailor.py --cv v3 --job_id 5
   ```

## 專案結構

- `backend/data/`: 存放原始 JSON 與 Master CSV。
- `backend/scraper/`: 爬蟲核心邏輯。
- `backend/analyzer/`: 資料篩選與標記。
- `backend/resume_factory/`: AI 改寫與 PDF 生成。
- `output/resumes/`: 最終產出的客製化 PDF。