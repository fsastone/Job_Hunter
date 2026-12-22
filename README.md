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
    - **位置**：`python workflow/1_list.py`
    - **說明**：自動抓取 CakeResume 上的職缺清單。預設抓取特定關鍵字（如："TPM"）的前 4 頁資料並儲存為原始 JSON。

2.  **資料過濾與同步**
    - **位置**：`python workflow/2_filter.py`
    - **說明**：資料同步與加權評分。將 JSON 匯入 SQLite，執行自動清理過期職缺，並根據企業規模、外商關鍵字與薪資進行價值評分。

3.  **深度掃描**
    - **位置**：`python workflow/3_deep.py`
    - **說明**：針對評分最高且尚未掃描的職缺，深入抓取詳細的 JD 與任職要求。
    - **參數**：
        - `--limit [數字]`：限制本次抓取的數量（預設 0 代表抓取所有符合條件的職缺），避免觸發反爬蟲機制。
        - `--reset_ids [ID1,ID2]`：強制重置指定職缺 ID 的掃描狀態。
        - `--reset_high_value`：重置所有高價值職缺的狀態以重新抓取細節。

4.  **AI 履歷客製化**
    - **位置**：`python workflow/4_tailor.py`
    - **說明**：調用 Gemini 2.5 Flash（可自訂），根據最高分職缺的 JD 自動優化履歷內容並輸出為 YAML。使用者可手動修改 YAML 後進行批次渲染。
    - **參數**：
        - `--cv [v2/v3/v4.2/master]`：指定使用的 Master CV 版本（預設 v4.2）。
        - `--job_id [資料庫職缺ID]"`：手動指定要客製化的職缺並生成 YAML 檔案。
        - `--render [YAML路徑]`：手動渲染指定的 YAML 檔案為 PDF。
        - `--render-all`：渲染 `output/customized` 目錄下所有的 YAML 檔案為 PDF。

5.  **Resume Studio 視覺化履歷工作台 ＋ 單頁自動收斂引擎**
    - **啟動工作台**：`python workflow/studio.py`（預設開啟 `http://127.0.0.1:8765`，啟動時會自動執行 7 天 SQLite 職缺清洗）
    - **說明**：
        - **雙語分庫與不可變 ID 配對**：透過中文母庫（`master_bank.yaml`）與英文母庫（`master_bank_en.yaml`）分離管理，頂部提供「中文 / EN」高層級切換；角色預設可於網頁自由重新命名而不影響中英配對，未建立對應英文版時自動 Fallback 至預設英文模板並保留配對 ID。
        - **拖曳編輯與即時預覽**：左側支援模組與列點拖曳排序、開關勾選、行內微調與版面參數滑桿；右側提供 **PDF 即時預覽**、**104 無 Markdown 純文字（分段一鍵複製）**與 **Raw YAML** 三分頁切換，搭配孤行提醒與**一鍵自動收斂 1 頁**。
        - **已存職缺與投遞紀錄（含 7 天自動清洗）**：頂部提供 **「📋 已存職缺」**（內含 **進行中／已封存／投遞紀錄** 三分頁，支援網頁直接編輯、封存、刪除與一鍵載入對應）；超過 7 天未製作履歷的職缺會自動刪除，曾製作過履歷者自動標記封存保留。
        - **統一設定中心（AI 模型／Prompt／關鍵字評分）**：透過頂部 **「⚙️ 設定」** 切換 Gemini 分析模型、微調 `ai_prompt_template.md` Prompt 規則，並編輯 `scoring_keywords.yaml`（目標名企白名單、核心詞、次要詞、紅旗扣分詞與企業／百萬年薪權重），結合 `CompanyScorer` 實現 0 Token 即時評分。
        - **並排比對式 AI 建議與 104 自薦信**：選定好要投遞的角色預設後，在目標職缺列點擊 **「✨ AI 分析建議」**（已有舊紀錄會先詢問是否覆蓋），單次呼叫即可在比對視窗中逐項審閱並一鍵套用 **摘要修改、工作經歷順序、單條經歷微調**，並查看「缺口關鍵字與建議補充區塊」及複製 **104 自我推薦信**。
        - **成對投遞快照與派生角色**：匯出投遞快照時會將同天同公司職稱的中英文 YAML、PDF 與 `resume_104.txt` 歸檔至同一個 `output/applications/` 資料夾並寫入 SQLite `applications` 表；匯出視窗可選配「同時另存為新角色預設／配對英文角色」。
    - **獨立 CLI 自動收斂引擎**：
        - `python backend/logic/resume/auto_fit.py backend/logic/resume/my_cv_v4.7_CMPM.yaml --out-pdf output/autofit.pdf`
        - 透過 PyMuPDF 量測頁數、垂直填滿率、覆蓋率與孤行，並分階段微調間距與字體（附美感護欄下限）自動收斂為 1 頁。

6.  **Microsoft Edge（／Chrome）職缺擷取插件**
    - **位置**：`extension/`（Manifest V3，無需打包、免上架商店）
    - **安裝方式（Microsoft Edge）**：
        1. 在 Edge 網址列輸入 `edge://extensions` 並開啟右側的 **「開發人員模式」**。
        2. 點選 **「載入解壓縮」**，選擇本專案下的 `extension` 資料夾即可完成安裝。
    - **使用流程**：
        1. 啟動本機 Resume Studio（`python workflow/studio.py`）。
        2. 在 Edge 瀏覽 **104、LinkedIn、Cake 或 Yourator** 單一職缺詳情頁時，點選工具列上的「Job Hunter Edge 助手」圖示（非職缺頁會自動略過評分）。
        3. 插件會自動擷取公司、職稱與完整 JD，並於 **0.1 秒內完成 0 Token 本地評分**（以統一彩色標籤顯示年薪破百、上市櫃／外商／目標名企、核心與次要關鍵字、紅旗警示）。
        4. 覺得適合時點選 **「🚀 存檔並進入 Studio」**，進到 Studio 確認角色後再點擊 **「✨ AI 分析建議」**。

## 專案結構
```text
Job_Hunter/
├── backend/
│   ├── api/            # Resume Studio FastAPI 後端 (studio_server.py)
│   ├── core/           # 資料庫與配置邏輯 (jobs + applications 表)
│   ├── logic/          # 核心業務邏輯
│   │   ├── analyzer/   # 職缺評分與分析
│   │   ├── parser/     # HTML 解析與資料清洗
│   │   ├── resume/     # 履歷母庫 (master_bank*.yaml)、自動收斂引擎 (auto_fit.py) 與 JD 分析 (job_analyzer.py)
│   │   └── scraper/    # 各平台爬蟲實現
│   └── data/           # 職缺資料庫與 JSON 封存
├── extension/          # Microsoft Edge / Chrome Manifest V3 職缺擷取插件
├── frontend/           # Resume Studio 拖曳編輯與即時預覽前端 (index.html)
├── workflow/           # 管線腳本 (1-4) 與 studio.py 啟動器
├── output/             # 生成結果
│   ├── applications/   # 不可變投遞快照 (依日期/公司/職稱歸檔 YAML + PDF)
│   ├── customized/     # AI 生成的客製化 YAML 履歷 (待手動調整)
│   ├── resumes/        # 最終渲染的 PDF 履歷
│   └── reports/        # 市場分析報告
└── requirements.txt    # 專案依賴項目
```

---
*免責聲明：本工具僅供個人效率提升與職涯發展使用。請確保遵守所抓取平台的服務條款。*
