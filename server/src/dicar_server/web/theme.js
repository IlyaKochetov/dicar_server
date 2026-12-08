(() => {
  const storageKey = "dicar-theme";
  const systemDark = matchMedia("(prefers-color-scheme: dark)");
  let preference = "system";
  try {
    const saved = localStorage.getItem(storageKey);
    if (saved === "light" || saved === "dark") preference = saved;
  } catch { /* The system setting works without browser storage. */ }

  function applyTheme() {
    const theme = preference === "system" ? (systemDark.matches ? "dark" : "light") : preference;
    document.documentElement.dataset.bsTheme = theme;
    for (const meta of document.querySelectorAll("meta[data-theme-color]")) {
      meta.media = meta.dataset.themeColor === theme ? "all" : "not all";
    }
    for (const select of document.querySelectorAll("[data-theme-select]")) {
      select.value = preference;
    }
  }

  applyTheme();
  document.addEventListener("DOMContentLoaded", applyTheme);
  systemDark.addEventListener("change", applyTheme);
  document.addEventListener("change", (event) => {
    if (!event.target.matches("[data-theme-select]")) return;
    preference = event.target.value;
    applyTheme();
    try { localStorage.setItem(storageKey, preference); }
    catch { /* The selected theme still applies for this session. */ }
  });
})();
