# Job Hunter AI：精準求職與履歷客製化工作台

這是一個以 **「瀏覽器即時擷取 ＋ 本機視覺化履歷工作台 ＋ 受限式 AI 比對輔助」** 為核心的個人求職效率系統。透過 Microsoft Edge／Chrome 插件繞過反爬蟲並即時以 0 Token 完成職缺評分，再於本機 **Resume Studio** 拖曳微調履歷、自動收斂至剛好 1 頁 PDF、輸出 104 純文字並管理每一筆投遞快照。

![Job Hunter Resume Studio 介面預覽](docs/studio_preview.png)

## 解決的核心痛點
- **反爬蟲與高 Token 成本**：改以瀏覽器插件直接讀取當前職缺頁 DOM，搭配本地加權關鍵字與企業評分引擎，瀏覽百筆職缺花費 **0 Token**；僅對真正想投遞的職缺執行單次 AI 分析。
- **LLM 改寫易浮誇／造假**：將 AI 定位為「並排比對顧問」而非自由改寫作家，以單一履歷母庫為基礎，提供可逐項審閱、局部微調與一鍵套用的修改與淡化建議。
- **PDF 排版反覆超頁**：內建基於 `PyMuPDF` ＋ `RenderCV` 的**單頁自動收斂引擎**，自動量測頁數、垂直填滿率與孤行，迭代微調間距與字體直到剛好 1 頁且留白均衡。
- **104 純文字與中英版本混亂**：提供無 Markdown 的 104 分段一鍵複製、不可變 ID 綁定的中英文切換與三欄式 AI 風格翻譯，並自動歸檔不可變投遞快照。

## 系統架構與資料流

```mermaid
flowchart LR
    A["Edge / Chrome 插件<br/>(104 / LinkedIn / Cake / Yourator)"] -->|"0 Token 即時評分與擷取"| B["FastAPI 本機後端<br/>+ SQLite 職缺庫"]
    B --> C["Resume Studio<br/>拖曳編輯 / 雙語切換 / 設定"]
    C -->|"單次呼叫 (選配)"| D["Gemini API<br/>Before/After 比對 + 104 自薦信"]
    C -->|"自動收斂 1 頁"| E["RenderCV + PyMuPDF<br/>PDF / 104 純文字 / 投遞快照"]
```

## 核心功能

### 1. Microsoft Edge／Chrome 職缺擷取插件（`extension/`）
- 支援 **104 人力銀行、LinkedIn、Cake、Yourator** 單一職缺詳情頁（公司列表與一般網頁會自動略過評分）。
- **0 Token 本地雙維評分**：結合 `CompanyScorer`（上市櫃、外商、薪資推估、黑名單）與可自訂的關鍵字／名企白名單，以統一彩色標籤即時呈現年薪破百、企業標籤、核心／次要關鍵字與紅旗警示。
- 一鍵 **「存檔並進入 Studio」**，將職缺寫入本機 SQLite 並直接開啟對應編輯畫面。

### 2. Resume Studio 視覺化履歷工作台（`workflow/studio.py`）
- **母庫繼承 ＋ 角色局部覆寫（Copy-on-Write）**：支援「📚 編輯母庫（共用基準）」與一般角色模式分離；在母庫修改共用資料會自動同步所有未自訂子角色，而在單一角色中微調文字或版面按「儲存」只會保存該角色專屬覆寫（附一鍵「還原母庫」），絕不汙染母庫。並支援懸停選單設為預設／刪除角色、重名覆蓋防護與靜默草稿暫存。
- **單頁自動收斂引擎**：右側即時預覽 RenderCV 編譯之 PDF，顯示頁數、填滿率、文字覆蓋率與**孤行提醒**；點擊「收斂 1 頁」自動分階段微調間距與字體（附美感護欄下限）。
- **104 純文字自動輸出**：右側提供 `PDF` / `104 純文字` / `YAML` 三分頁，自動剝除所有 Markdown 語法並支援逐區塊一鍵複製。
- **中英文雙語母庫與三欄式 AI 風格翻譯**：頂部支援 `中文 / EN` 高層級切換，以不可變 ID 維持中英角色配對（網頁任意改名不中斷配對）；`EN` 模式提供三欄式「AI 翻譯」視窗，可自由挑選參考的英文履歷範本、自動略過無差異項目、保留前次翻譯紀錄，並支援逐項微調與個別一鍵套用。
- **並排比對式 AI 建議與 104 自薦信**：選定目標職缺與履歷角色後單次呼叫 Gemini，於比對視窗呈現 **摘要修改對照、工作經歷順序建議、關鍵條目微調對照、淡化／隱藏建議、缺口關鍵字與建議補充區塊、以及 104 自我推薦信**，所有項目皆可單獨一鍵套用。
- **已存職缺、投遞紀錄與 7 天自動清洗**：整合於頂部「已存職缺」三分頁（進行中／已封存／投遞紀錄）；投遞紀錄可直接點擊開啟專案內保留之 PDF，並可於「設定」指定外部履歷輸出資料夾方便自行改名投遞。超過 7 天未製作履歷的職缺將於啟動時自動清理，曾製作過履歷者自動封存保留。
- **統一設定中心（「設定」）**：於網頁直接切換 AI 模型、微調 Prompt 規則（`ai_prompt_template.md`）、指定外部履歷輸出資料夾與編輯關鍵字評分權重。

## 技術棧
- **後端與資料庫**：Python 3.10+, FastAPI, Uvicorn, SQLite
- **排版與自動收斂**：RenderCV (v2.6+ / Typst), PyMuPDF (`pymupdf`), PyYAML
- **AI 輔助**：Google Gemini API (`google-genai`)
- **前端與插件**：HTML5 + Tailwind CSS + SortableJS, Chromium Manifest V3 Extension（Edge / Chrome 通用）

## 快速開始

### 1. 環境建置
```bash
git clone https://github.com/fsastone/Job_Hunter
cd Job_Hunter
python -m venv .venv
.\.venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### 2. 設定 API Key（選配，僅 AI 比對與翻譯需要）
在專案根目錄建立 `.env`：
```env
GEMINI_API_KEY=your_google_gemini_api_key_here
```

### 3. 啟動 Resume Studio
- **Windows 一鍵背景啟動（推薦，免開終端機）**：直接雙擊專案根目錄的 **`Start_Resume_Studio.vbs`**，會於背景靜默啟動伺服器並自動開啟瀏覽器；關閉所有 Studio 分頁 6 秒後自動結束伺服器。
- **指令列啟動**：
```bash
python workflow/studio.py
```
啟動後自動開啟 `http://127.0.0.1:8765`（首次啟動會自動以去識別化示範檔初始化本機母庫）。

> 亦可單獨執行 CLI 自動收斂引擎測試任意 RenderCV YAML：
> ```bash
> python backend/logic/resume/auto_fit.py path/to/your_resume.yaml --out-pdf output/autofit.pdf
> ```

### 4. 安裝 Microsoft Edge（或 Chrome）職缺擷取插件
1. 在 Edge 網址列輸入 `edge://extensions`（Chrome 為 `chrome://extensions`），開啟 **「開發人員模式」**。
2. 點選 **「載入解壓縮」**，選擇本專案的 `extension` 資料夾即可完成安裝。
3. 在 104、LinkedIn、Cake 或 Yourator 職缺頁點擊工具列圖示即可即時評分並送入 Studio。

## 專案結構
```text
Job_Hunter/
├── backend/
│   ├── api/            # Resume Studio FastAPI 後端 (studio_server.py)
│   ├── core/           # SQLite 資料庫與設定 (jobs + applications 表)
│   └── logic/
│       ├── analyzer/   # 企業與薪資評分 (company_scorer.py)
│       └── resume/     # 自動收斂引擎、母庫管理、本地評分、AI 比對與 *.example.yaml 示範檔
├── docs/               # README 介面預覽圖
├── extension/          # Microsoft Edge / Chrome Manifest V3 職缺擷取插件
├── frontend/           # Resume Studio 拖曳編輯與即時預覽介面
├── workflow/           # studio.py 啟動器與開發中管線腳本
└── requirements.txt    # 專案依賴套件
```

## 開發中模組（Roadmap）
- **自動化職缺探索與初篩管線**（`workflow/1_list.py`、`2_filter.py`、`3_deep.py`）：原批次爬蟲與過濾流程正規劃全面重構與簡化 UX（包含每日配對職缺信件初篩整合），待完成後併入 Studio 工作流。

---
*免責聲明：本工具僅供個人求職效率提升與履歷管理使用，請遵守各求職平台之服務條款。*
