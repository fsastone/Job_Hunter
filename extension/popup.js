const API_BASE = "http://127.0.0.1:8765";
const $ = (id) => document.getElementById(id);

let extractedMeta = { url: "", source: "edge_extension" };
let serverOnline = false;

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

function showInfo(msg) {
  const box = $("infoBanner");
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
      serverOnline = true;
      return true;
    }
    if (res.status === 404) {
      $("statusDot").className = "dot err";
      $("statusText").textContent = "需重啟 Studio";
      showError("偵測到舊版 Resume Studio 行程，請先 Ctrl+C 停止並重啟：python workflow/studio.py");
      return false;
    }
  } catch (_) {}
  $("statusDot").className = "dot err";
  $("statusText").textContent = "Studio 未啟動";
  showError("無法連線至本機 Resume Studio（127.0.0.1:8765）。請先執行：python workflow/studio.py");
  return false;
}

function buildPayload() {
  return {
    url: extractedMeta.url || `manual://${Date.now()}`,
    title: $("inpTitle").value.trim(),
    company: $("inpCompany").value.trim() || "未命名公司",
    location: $("inpLocation").value.trim(),
    salary_raw: $("inpSalary").value.trim(),
    description: $("inpDesc").value.trim(),
    requirements: "",
    source: extractedMeta.source,
  };
}

function renderLocalScore(a) {
  if (!a) return;
  const score = a.match_score ?? 0;
  const scoreEl = $("resScore");
  scoreEl.textContent = `${score} 分`;
  scoreEl.className = `badge-score ${score >= 75 ? "high" : score >= 50 ? "mid" : "low"}`;

  $("resReason").textContent = a.reason || "";

  // Unified color-coded tags (gold=百萬年薪, purple=企業, green=核心, blue=次要, red=紅旗)
  const tagEl = $("resUnifiedTags");
  tagEl.innerHTML = "";
  const tags = a.scored_tags || [];
  if (tags.length === 0) {
    tagEl.innerHTML = `<span class="muted">無命中加減分標籤</span>`;
  } else {
    tags.forEach((t) => {
      const s = document.createElement("span");
      s.className = `kw-${t.color || "blue"}`;
      s.textContent = t.label;
      tagEl.appendChild(s);
    });
  }

  $("scoreCard").classList.remove("hidden");
}

async function runInstantLocalScore() {
  if (!serverOnline) return;
  const payload = buildPayload();
  if (!payload.title && !payload.description) return;
  try {
    const res = await fetch(`${API_BASE}/api/jobs/score`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      const data = await res.json();
      renderLocalScore(data.analysis);
    }
  } catch (_) {}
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
    };

    $("inpCompany").value = data.company || "";
    $("inpTitle").value = data.title || "";
    $("inpLocation").value = data.location || "";
    $("inpSalary").value = data.salary_raw || "";

    const combinedDesc = [data.description, data.requirements].filter(Boolean).join("\n\n---\n\n");
    $("inpDesc").value = combinedDesc;
    $("jdChars").textContent = `${combinedDesc.length} 字`;

    // Only auto-score on actual single job detail pages
    if (data.is_job_page) {
      showInfo("");
      await runInstantLocalScore();
    } else {
      $("scoreCard").classList.add("hidden");
      showInfo("ℹ️ 目前頁面非單一職缺詳情頁（如公司列表或一般網頁），已略過自動評分。");
    }
  } catch (err) {
    showError(`擷取頁面時發生錯誤：${err.message}`);
  }
}

async function saveAndOpenStudio() {
  showError("");
  const payload = buildPayload();
  if (!payload.title) {
    showError("請填寫職缺名稱。");
    return;
  }

  $("btnSaveAndOpen").disabled = true;

  try {
    const res = await fetch(`${API_BASE}/api/jobs/capture`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "存檔失敗");

    renderLocalScore(data.analysis);
    chrome.tabs.create({ url: data.studio_url || API_BASE });
  } catch (err) {
    showError(`操作失敗：${err.message}`);
  } finally {
    $("btnSaveAndOpen").disabled = false;
  }
}

$("inpDesc").addEventListener("input", (e) => {
  $("jdChars").textContent = `${e.target.value.length} 字`;
});

$("btnSaveAndOpen").addEventListener("click", saveAndOpenStudio);

(async () => {
  await checkServerHealth();
  await extractFromActiveTab();
})();
