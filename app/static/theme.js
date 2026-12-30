/* Runs before the page is drawn, so there is no flash of the wrong theme.
   The saved choice wins; otherwise we follow the device's light or dark setting. */
(function () {
  var saved = null;
  try { saved = localStorage.getItem("splitsmart_theme"); } catch (error) { /* private mode */ }
  var dark = saved
    ? saved === "dark"
    : !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
})();
