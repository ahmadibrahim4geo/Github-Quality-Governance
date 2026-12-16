(function () {
  const STORAGE_KEY = "gqg_docs_lang";
  const btn = document.getElementById("lang-toggle");
  const html = document.documentElement;
  const nodes = document.querySelectorAll("[data-ar][data-en]");

  function applyLang(lang) {
    if (!btn || nodes.length === 0) return;
    html.lang = lang;
    html.dir = lang === "ar" ? "rtl" : "ltr";
    btn.textContent = lang === "ar" ? "English" : "\u0627\u0644\u0639\u0631\u0628\u064a\u0629";
    btn.setAttribute("lang", lang === "ar" ? "en" : "ar");
    btn.setAttribute("aria-label", btn.textContent);
    const title = document.querySelector("title[data-ar][data-en]");
    if (title) document.title = title.getAttribute("data-" + lang);
    nodes.forEach(function (el) {
      el.textContent = el.getAttribute("data-" + lang);
    });
    document.querySelectorAll("[data-href-ar][data-href-en]").forEach(function (link) {
      const targetHref = link.getAttribute("data-href-" + lang);
      if (targetHref) link.setAttribute("href", targetHref);
    });
    try {
      window.localStorage.setItem(STORAGE_KEY, lang);
    } catch (_err) {
      /* ignore storage restrictions */
    }
  }

  if (btn && nodes.length > 0) {
    let current = html.lang === "en" ? "en" : "ar";
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved === "ar" || saved === "en") {
        current = saved;
      }
    } catch (_err) {
      /* ignore */
    }
    applyLang(current);
    btn.addEventListener("click", function () {
      current = html.lang === "ar" ? "en" : "ar";
      applyLang(current);
    });
  }

  document.querySelectorAll("[data-set-lang]").forEach(function (langLink) {
    langLink.addEventListener("click", function () {
      const chosen = langLink.getAttribute("data-set-lang");
      if (chosen === "ar" || chosen === "en") {
        try {
          window.localStorage.setItem(STORAGE_KEY, chosen);
        } catch (_err) {
          /* ignore storage restrictions */
        }
      }
    });
  });

  document.querySelectorAll("[data-copy-target]").forEach(function (copyBtn) {
    let feedbackTimer;
    copyBtn.addEventListener("click", function () {
      const id = copyBtn.getAttribute("data-copy-target");
      const target = id ? document.getElementById(id) : null;
      if (!target) return;
      const feedback = function (copied) {
        clearTimeout(feedbackTimer);
        const arabic = html.lang === "ar";
        copyBtn.textContent = copied
          ? (arabic ? "\u062a\u0645 \u0627\u0644\u0646\u0633\u062e" : "Copied")
          : (arabic ? "\u062a\u0639\u0630\u0651\u0631 \u0627\u0644\u0646\u0633\u062e" : "Copy unavailable");
        feedbackTimer = setTimeout(function () {
          copyBtn.textContent = copyBtn.getAttribute("data-" + html.lang);
        }, 1400);
      };
      if (!navigator.clipboard) {
        feedback(false);
        return;
      }
      navigator.clipboard.writeText(target.textContent || "").then(() => feedback(true), () => feedback(false));
    });
  });
})();
