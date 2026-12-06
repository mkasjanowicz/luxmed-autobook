/* Loaded synchronously in <head> so the first paint already uses the right theme.
   Stores only the appearance preference; nothing personal. */
(function () {
  "use strict";
  var KEY = "autobook.theme";
  var COLORS = { light: "#f5f7fa", dark: "#0b1221" };
  var root = document.documentElement;
  var preference = "system";
  try {
    preference = localStorage.getItem(KEY) || "system";
  } catch (error) {
    preference = "system";
  }
  if (preference !== "light" && preference !== "dark") preference = "system";
  var dark = preference === "dark" || (preference === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  var theme = dark ? "dark" : "light";
  root.setAttribute("data-theme", theme);
  root.setAttribute("data-theme-preference", preference);
  var standalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
  if (standalone) root.classList.add("is-standalone");
  var metas = document.querySelectorAll('meta[name="theme-color"]');
  for (var index = 0; index < metas.length; index += 1) {
    metas[index].setAttribute("content", COLORS[theme]);
    metas[index].removeAttribute("media");
  }
})();
