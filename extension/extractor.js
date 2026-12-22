/**
 * On-demand DOM Extractor injected into the active tab via chrome.scripting.executeScript.
 * Supports: 104.com.tw, LinkedIn, Cake (cake.me / cakeresume.com), Yourator, and generic career pages.
 */
(() => {
  const url = window.location.href;
  const host = window.location.hostname.toLowerCase();

  const pickText = (selectors) => {
    for (const sel of selectors) {
      const el = document.querySelector(sel);
      if (el && el.innerText && el.innerText.trim()) {
        return el.innerText.trim();
      }
    }
    return "";
  };

  const cleanText = (s) => (s || "").replace(/\n{3,}/g, "\n\n").replace(/[ \t]{2,}/g, " ").trim();

  let source = "web_generic";
  let is_job_page = false;
  let title = "";
  let company = "";
  let location = "";
  let salary_raw = "";
  let description = "";
  let requirements = "";

  // -------------------------------------------------------------------------
  // 1. 104 人力銀行 (僅單一職缺詳情頁 /job/xxx 才判定為職缺頁)
  // -------------------------------------------------------------------------
  if (host.includes("104.com.tw")) {
    source = "104_edge_extension";
    is_job_page = /\/job\/[a-zA-Z0-9]+/i.test(window.location.pathname);
    title = pickText([
      "h1[title]",
      ".job-header__title h1",
      "h1.text-truncate",
      "h1",
    ]);
    // Remove trailing badge text if any
    title = title.split("\n")[0].trim();

    company = pickText([
      ".job-header__title a[data-gtm-head='公司名稱']",
      "a[data-gtm-head='公司名稱']",
      ".job-header__title a[href*='/company/']",
      "a[href*='/company/']",
    ]);

    salary_raw = pickText([
      ".job-description-table .text-primary",
      ".job-description__content .text-primary",
    ]);

    location = pickText([
      ".job-address span",
      "[data-gtm-content='工作地點']",
    ]);

    description = pickText([
      ".job-description__content",
      ".job-description-table",
    ]);

    requirements = pickText([
      ".job-requirement-table",
      ".job-requirement",
    ]);

    // Fallback to main container if 104 updated class names
    if (is_job_page && !description) {
      const mainEl = document.querySelector("main") || document.body;
      description = cleanText(mainEl.innerText).slice(0, 5000);
    }
  }
  // -------------------------------------------------------------------------
  // 2. LinkedIn Jobs (僅單一職缺詳情頁 /jobs/view/ 或含 currentJobId=)
  // -------------------------------------------------------------------------
  else if (host.includes("linkedin.com")) {
    source = "linkedin_edge_extension";
    is_job_page = /\/jobs\/view\//i.test(window.location.pathname) || /currentJobId=/i.test(window.location.search);
    title = pickText([
      ".job-details-jobs-unified-top-card__job-title h1",
      ".job-details-jobs-unified-top-card__job-title",
      ".top-card-layout__title",
      "h1",
    ]);
    company = pickText([
      ".job-details-jobs-unified-top-card__company-name a",
      ".job-details-jobs-unified-top-card__company-name",
      ".topcard__org-name-link",
    ]);
    location = pickText([
      ".job-details-jobs-unified-top-card__primary-description-container .tvm__text",
      ".topcard__flavor--bullet",
    ]);
    description = pickText([
      ".jobs-description__content",
      ".jobs-box__html-content",
      ".show-more-less-html__markup",
      "#job-details",
    ]);
  }
  // -------------------------------------------------------------------------
  // 3. Cake (cake.me / cakeresume.com)
  // -------------------------------------------------------------------------
  else if (host.includes("cake.me") || host.includes("cakeresume.com")) {
    source = "cake_edge_extension";
    is_job_page = /\/companies\/[^/]+\/jobs\/[^/]+/i.test(window.location.pathname);
    title = pickText(["h1", "[class*='JobDescriptionLeftColumn_title']"]);
    company = pickText(["a[href*='/companies/']", "[class*='companyName']"]);
    description = is_job_page ? (pickText(["main", "article"]) || document.body.innerText) : "";
  }
  // -------------------------------------------------------------------------
  // 4. Yourator
  // -------------------------------------------------------------------------
  else if (host.includes("yourator.co")) {
    source = "yourator_edge_extension";
    is_job_page = /\/companies\/[^/]+\/jobs\/\d+/i.test(window.location.pathname);
    title = pickText(["h1.basic-info__title", "h1"]);
    company = pickText([".basic-info__company a", "a[href*='/companies/']"]);
    description = is_job_page ? (pickText([".job__content", "main"]) || document.body.innerText) : "";
  }
  // -------------------------------------------------------------------------
  // 5. Generic Non-Job Page (不自動顯示分數)
  // -------------------------------------------------------------------------
  else {
    is_job_page = false;
    title = pickText(["h1"]) || document.title || "";
    const ogSite = document.querySelector("meta[property='og:site_name']");
    company = (ogSite && ogSite.content) || host.replace(/^www\./, "");
  }

  return {
    url,
    source,
    is_job_page,
    title: cleanText(title).slice(0, 160),
    company: cleanText(company).slice(0, 120),
    location: cleanText(location).slice(0, 100),
    salary_raw: cleanText(salary_raw).slice(0, 80),
    description: cleanText(description).slice(0, 5500),
    requirements: cleanText(requirements).slice(0, 2500),
  };
})();
