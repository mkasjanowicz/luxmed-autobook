/* Appearance preference: system | light | dark. Stored in localStorage (not sensitive). */

const KEY = "autobook.theme";
const COLORS = { light: "#f5f7fa", dark: "#0b1221" };
const media = window.matchMedia("(prefers-color-scheme: dark)");

export function getPreference() {
  try {
    const value = localStorage.getItem(KEY);
    return value === "light" || value === "dark" ? value : "system";
  } catch {
    return "system";
  }
}

export function resolved(preference = getPreference()) {
  return preference === "dark" || (preference === "system" && media.matches) ? "dark" : "light";
}

export function apply(preference = getPreference()) {
  const theme = resolved(preference);
  const root = document.documentElement;
  root.dataset.theme = theme;
  root.dataset.themePreference = preference;
  for (const meta of document.querySelectorAll('meta[name="theme-color"]')) meta.setAttribute("content", COLORS[theme]);
}

export function setPreference(preference) {
  try {
    if (preference === "system") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, preference);
  } catch {
    /* Private mode: the choice lasts for this page only. */
  }
  apply(preference);
}

media.addEventListener("change", () => {
  if (getPreference() === "system") apply("system");
});
