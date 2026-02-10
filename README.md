# Job Hunter AI：精準求職自動化引擎

這是一個端到端的自動化求職管線，利用 Playwright 進行市場職缺探索、自定義評分引擎進行價值過濾，並結合 Gemini API 進行智慧化履歷客製與市場策略分析。

## 目標痛點 (Targeted Problem)
求職通常是一場耗費大量心力的「數字遊戲」。手動在多個平台搜尋、從海量資訊中篩選高價值職位，以及為每個職缺手動修改履歷，往往會導致申請疲勞並錯失良機。本工具將整個求職生命週期自動化 —— 從市場發現到個人化履歷遞交 —— 讓求職者能將精力集中在面試表現，而非繁瑣的搜尋過程。

## 系統架構 (Solution Architecture)
本系統採用模組化、多階段的管線設計，確保高效能與資料持久化。

```mermaid
graph TD
    A[CakeResume / Web 平台] -->|Playwright 爬蟲| B(原始職缺資料)
    B -->|過濾與評分| C{SQLite 資料庫}
    C -->|高價值職缺篩選| D[深度掃描爬蟲]
    D -->|詳細 JD 與需求| C
    C -->|客製化引擎| E[Gemini API]
    E -->|優化後的 YAML 履歷| F[RenderCV / LaTeX]
    F -->|PDF 生成| G((最終客製化履歷))
    C -->|策略分析| H[市場報告生成器]
    H -->|缺口分析| I[職涯策略報告]
```

### 資料流說明：
1.  **市場研究 (Market Study)**：使用 **Playwright** 與 **BeautifulSoup** 進行無頭瀏覽器職缺抓取。
2.  **智慧篩選 (Intelligent Filtering)**：權重評分引擎根據企業聲譽（如：**twstock** 上市櫃公司、外商關鍵字）、薪資範圍與技術棧評估職缺價值。
3.  **深度掃描 (Deep Scan)**：針對高價值職位自動提取細度的職責描述與技能需求。
4.  **AI 客製化 (AI Tailoring)**：透過 **LLM** 將求職者的經驗精準對接職缺關鍵字與需求。
5.  **自動化渲染 (Automated Rendering)**：將 AI 生成的 YAML 資料無縫轉換為符合業界標準的 LaTeX PDF 履歷。

## 技術棧 (Tech Stack)
- **核心**: Python 3.10+, SQLite
- **自動化**: Playwright, BeautifulSoup4, LXML
- **人工智慧/大型語言模型**: Google Gemini API (透過 `google-genai`)
- **資料科學**: Pandas, NumPy
- **文件工程**: RenderCV, Jinja2, LaTeX

## 核心特點 (Key Features)
- **加權評分引擎**：根據自定義標準（外商背景、上市企業、薪資門檻）自動識別「高價值」職缺。
- **資料擴展性**：自動抓取與處理，實現快速的人才市場覆蓋。
- **ATS 優化履歷**：動態關鍵字插入與總結優化，大幅提升被招募人員看見的機率。
- **策略性缺口分析**：基於即時職缺資料，自動產出技能缺口報告與市場趨勢分析。
- **資料持久層**：所有職缺資料與分析結果均儲存於 SQLite，便於歷史追蹤與去重。

## 環境建置與使用

### 前置需求
- Python 3.10 或更高版本
- [Playwright](https://playwright.dev/)
- [RenderCV](https://github.com/sinaatalay/rendercv)

### 安裝步驟
1.  **複製儲存庫**:
    ```bash
    git clone https://github.com/fsastone/Job_Hunter
    cd job_hunter
    ```
2.  **設定環境**:
    ```bash
    python -m venv .venv
    source .venv/bin/activate  # Windows: .\.venv\Scripts\activate
    pip install -r requirements.txt
    ```
3.  **組態設定**:
    在根目錄建立 `.env` 檔案：
    ```env
    GEMINI_API_KEY=your_google_gemini_api_key_here
    ```

### 執行管線
請依序執行以下腳本，或根據需求選擇特定階段：

1.  **市場初探**
    - **位置**：`python workflow/1_run_market_study.py`
    - **說明**：自動抓取 CakeResume 上的職缺清單。預設抓取特定關鍵字（如："TPM"）的前 4 頁資料並儲存為原始 JSON。

2.  **資料過濾與同步**
    - **位置**：`python workflow/2_run_filter.py`
    - **說明**：資料同步與加權評分。將 JSON 匯入 SQLite，執行自動清理過期職缺，並根據企業規模、外商關鍵字與薪資進行價值評分。

3.  **深度掃描**
    - **位置**：`python workflow/3_run_deep_scan.py`
    - **說明**：針對評分最高且尚未掃描的職缺，深入抓取詳細的 JD 與任職要求。
    - **參數**：
        - `--limit [數字]`：限制本次抓取的數量（預設 3 筆），避免觸發反爬蟲機制。
        - `--reset_ids [ID1,ID2]`：強制重置指定職缺 ID 的掃描狀態。
        - `--reset_high_value`：重置所有高價值職缺的狀態以重新抓取細節。

4.  **AI 履歷客製化**
    - **位置**：`python workflow/4_run_resume_tailor.py`
    - **說明**：調用 Gemini 2.5 Flash（可自訂），根據最高分職缺的 JD 自動優化履歷內容並輸出為 YAML。使用者可手動修改 YAML 後進行批次渲染。
    - **參數**：
        - `--cv [v2/v3/v4.2/master]`：指定使用的 Master CV 版本（預設 v4.2）。
        - `--job_id [資料庫職缺ID]"`：手動指定要客製化的職缺並生成 YAML 檔案。
        - `--render [YAML路徑]`：手動渲染指定的 YAML 檔案為 PDF。
        - `--render-all`：渲染 `output/customized` 目錄下所有的 YAML 檔案為 PDF。

5.  **市場洞察分析**
    - **位置**：`python workflow/5_run_report.py`
    - **說明**：彙整所有已掃描的高價值職缺，由 AI 生成包含「技能缺口分析」、「關鍵字建議」與「面試策略」的繁體中文報告。
    - **參數**：
        - `--cv [版本]`：指定對比的個人履歷版本。
        - `--test`：測試模式，僅分析前 5 筆資料。
        - `--limit [數字]`：限制分析的職缺數量。

## 專案結構
```text
Job_Hunter/
├── backend/
│   ├── core/           # 資料庫與配置邏輯
│   ├── logic/          # 核心業務邏輯
│   │   ├── analyzer/   # 職缺評分與分析
│   │   ├── parser/     # HTML 解析與資料清洗
│   │   ├── resume/     # 履歷客製化與渲染邏輯
│   │   └── scraper/    # 各平台爬蟲實現
│   └── data/           # 職缺資料庫與 JSON 封存
├── workflow/           # 順序執行管線腳本 (1-5)
├── output/             # 生成結果
│   ├── customized/     # AI 生成的客製化 YAML 履歷 (待手動調整)
│   ├── resumes/        # 最終渲染的 PDF 履歷
│   └── reports/        # 市場分析報告
└── requirements.txt    # 專案依賴項目
```

---
*免責聲明：本工具僅供個人效率提升與職涯發展使用。請確保遵守所抓取平台的服務條款。*
