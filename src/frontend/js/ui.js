// Small DOM/UI helpers (avatar fallback, timeframe strip centering).
/* v2 helpers (UI only — no trading logic) */
(function () {
  var q = function (s) { return document.querySelector(s); }, root = document.documentElement;
  // Avatar fallback (public static art only)
  document.addEventListener('error', function (e) {
    var i = e.target;
    if (i && i.tagName === 'IMG' && !i.dataset.fb) {
      i.dataset.fb = '1';
      i.src = 'data:image/svg+xml;utf8,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><rect width="48" height="48" rx="12" fill="#1f2228"/><path fill="#ee4b14" d="M24 8l8 8-8 8-8-8zM24 26l8 8-8 8-8-8z"/></svg>');
    }
  }, true);
  // Keep the selected timeframe centred in the scrollable strip
  var ctr = function () {
    var on = q('#tfs button.on'), bar = q('#tfbar');
    if (on && bar) bar.scrollLeft = on.offsetLeft - (bar.clientWidth - on.offsetWidth) / 2;
  };
  setTimeout(ctr, 400); setTimeout(ctr, 1500);
  var bar = q('#tfbar'); if (bar) bar.addEventListener('click', function () { setTimeout(ctr, 80); });
})();
