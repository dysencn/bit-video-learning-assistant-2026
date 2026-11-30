(() => {
  const key = "zhixue-theme";
  const system = window.matchMedia("(prefers-color-scheme: dark)");
  const root = document.documentElement;
  const isTheme = value => value === "light" || value === "dark";
  let preference;
  try {
    const saved = localStorage.getItem(key);
    if (isTheme(saved)) preference = saved;
  } catch {
    // A storage-restricted window still supports an in-memory toggle.
  }

  function applyTheme() {
    const theme = preference || (system.matches ? "dark" : "light");
    if (root.dataset.theme === theme) return;
    root.dataset.theme = theme;
    for (const button of document.querySelectorAll("[data-theme-toggle]")) {
      button.setAttribute("aria-pressed", String(theme === "dark"));
      button.title = theme === "dark" ? "切换为浅色模式" : "切换为深色模式";
    }
    document.dispatchEvent(new Event("themechange"));
  }

  applyTheme();
  document.addEventListener("click", event => {
    if (!(event.target instanceof Element) || !event.target.closest("[data-theme-toggle]")) return;
    preference = root.dataset.theme === "dark" ? "light" : "dark";
    try {
      localStorage.setItem(key, preference);
    } catch {
      // The current choice remains available while this page is open.
    }
    applyTheme();
  });
  system.addEventListener("change", applyTheme);
  window.addEventListener("storage", event => {
    if (event.key !== key && event.key !== null) return;
    preference = isTheme(event.newValue) ? event.newValue : undefined;
    applyTheme();
  });
})();
