/* page-theme.js - the dashboard's light or dark before anything is drawn. theme.js itself waits for the document, which
   would show the other one for a moment. */
(function () {
  "use strict";
  var theme = window.javisTheme;
  if (!theme) return;
  var mode = theme.mode();
  var light = mode === "auto" ? theme.lightAt(new Date(), theme.schedule()) : mode === "light";
  if (light) document.documentElement.setAttribute("data-theme", "light");
})();
