(() => {
  const storageKey = "filament-theme";
  const root = document.documentElement;
  const scheme = document.querySelector('meta[name="color-scheme"]');
  const system = window.matchMedia("(prefers-color-scheme: dark)");
  let choice;
  let toggle;

  try {
    const saved = localStorage.getItem(storageKey);
    if (saved === "light" || saved === "dark") choice = saved;
  } catch {
    // The system preference still works when storage is unavailable.
  }

  function applyTheme() {
    const mode = choice ?? (system.matches ? "dark" : "light");
    root.dataset.theme = mode;
    scheme.content = mode;
    if (toggle) {
      toggle.setAttribute("aria-checked", String(mode === "dark"));
      toggle.querySelector("[data-theme-label]").textContent = mode === "dark" ? "Dunkel" : "Hell";
    }
  }

  applyTheme();
  system.addEventListener("change", applyTheme);

  document.addEventListener("DOMContentLoaded", () => {
    toggle = document.getElementById("theme-toggle");
    applyTheme();
    toggle.hidden = false;
    toggle.addEventListener("click", () => {
      choice = root.dataset.theme === "dark" ? "light" : "dark";
      try {
        localStorage.setItem(storageKey, choice);
      } catch {
        // The manual mode remains usable on this page.
      }
      applyTheme();
    });
  });
})();
