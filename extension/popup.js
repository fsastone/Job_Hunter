const API_BASE = "http://127.0.0.1:8765";

const $ = (id) => document.getElementById(id);

let extractedMeta = { url: "", source: "edge_extension", requirements: "" };
let latestStudioUrl = API_BASE;

function showError(msg) {
  const box = $("errorBox");
  if (!msg) {
    box.classList.add("hidden");
    box.textContent = "";
    return;
  }
  box.textContent = msg;
  box.classList.remove("hidden");
}

async function checkServerHealth() {
  try {
    const res = await fetch(`${API_BASE}/api/health`, { method: "GET" });
    if (res.ok) {
      $("statusDot").className = "dot ok";
      $("statusText").textContent = "Studio 已連線";
      return true;
    }
  } catch (_) {}
  $("statusDot").className = "dot err";
  $("statusText").textContent = "Studio 未啟動";
  showError("無法連線至本機 Resume Studio（127.0.0.1:8765）。請先執行：python workflow/studio.py");
  return false;
}

async function extractFromActiveTab() {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !tab.id) {
      showError("找不到作用中的分頁。");
      return;
    }
    if (!/^https?:\/\//i.test(tab.url || "")) {
      showError("請在 104、LinkedIn、Cake 或一般職缺網頁開啟此插件。");
      return;
    }

    const results = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      files: ["extractor.js"],
    });

    const data = results && results[0] && results[0].result;
    if (!data) {
      showError("無法擷取此頁面內容，你仍可手動貼上 JD。");
      return;
    }

    extractedMeta = {
      url: data.url || tab.url,
      source: data.source || "edge_extension",
      requirements: data.requirements || "",
    };

    $("inpCompany").value = data.company || "";
    $("inpTitle").value = data.title || "";
    $("inpLocation").value = data.location || "";
    $("inpSalary").value = data.salary_raw || "";

    const combinedDesc = [data.description, data.requirements].filter(Boolean).join("\n\n---\n\n");
    $("inpDesc").value = combinedDesc;
    $("jdChars").textContent = `${combinedDesc.length} 字`;
  } catch (err) {
    showError(`擷取頁面時發生錯誤：${err.message}`);
  }
}

function renderKeywords(container, items, cls) {
  container.innerHTML = "";
  if (!items || items.length === 0) {
    container.innerHTML = `<span class="muted">無</span>`;
    return;
  }
  items.forEach((kw) => {
    const span = document.createElement("span");
    span.className = cls;
    span.textContent = kw;
    container.appendChild(span);
  });
}

async function submitCapture(runAnalysis) {
  showError("");
  const title = $("inpTitle").value.trim();
  const company = $("inpCompany").value.trim();
  const description = $("inpDesc").value.trim();

  if (!title) {
    showError("請填寫職缺名稱。");
    return;
  }

  $("btnAnalyze").disabled = true;
  $("btnQuickOpen").disabled = true;
  $("btnAnalyze").textContent = runAnalysis ? "⏳ AI 分析中..." : "⏳ 儲存中...";

  try {
    const res = await fetch(`${API_BASE}/api/jobs/capture`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: extractedMeta.url || `manual://${Date.now()}`,
        title,
        company: company || "未命名公司",
        location: $("inpLocation").value.trim(),
        salary_raw: $("inpSalary").value.trim(),
        description,
        requirements: "",
        source: extractedMeta.source,
        run_analysis: runAnalysis,
        use_ai: true,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "傳送失敗");

    latestStudioUrl = data.studio_url || API_BASE;

    if (!runAnalysis) {
      chrome.tabs.create({ url: latestStudioUrl });
      return;
    }

    const a = data.analysis || {};
    $("resPreset").textContent = `推薦角色：${a.recommended_preset_name || a.recommended_preset_id || "CMPM"}`;
    $("resScore").textContent = `適配度 ${a.match_score ?? "--"}%`;
    $("resReason").textContent = a.reason || "";
    renderKeywords($("resMatched"), a.matched_keywords, "kw-hit");
    renderKeywords($("resMissing"), a.missing_keywords, "kw-miss");
    $("resCover").value = a.cover_letter_104 || "";
    $("resultCard").classList.remove("hidden");
  } catch (err) {
    showError(`操作失敗：${err.message}`);
  } finally {
    $("btnAnalyze").disabled = false;
    $("btnQuickOpen").disabled = false;
    $("btnAnalyze").textContent = "🔍 擷取並 AI 分析";
  }
}

$("inpDesc").addEventListener("input", (e) => {
  $("jdChars").textContent = `${e.target.value.length} 字`;
});

$("btnAnalyze").addEventListener("click", () => submitCapture(true));
$("btnQuickOpen").addEventListener("click", () => submitCapture(false));

$("btnCopyCover").addEventListener("click", async () => {
  const txt = $("resCover").value.trim();
  if (!txt) return;
  await navigator.clipboard.writeText(txt);
  const orig = $("btnCopyCover").textContent;
  $("btnCopyCover").textContent = "✅ 已複製";
  setTimeout(() => ($("btnCopyCover").textContent = orig), 1500);
});

$("btnOpenStudio").addEventListener("click", () => {
  chrome.tabs.create({ url: latestStudioUrl });
});

(async () => {
  await checkServerHealth();
  await extractFromActiveTab();
})();
