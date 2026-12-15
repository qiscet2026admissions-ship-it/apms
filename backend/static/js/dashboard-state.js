/* Brings a Mentor or Head back to where they left the dashboard: open lists and scroll position.
   Kept for this browser tab only (sessionStorage); a role switch uses its own key. */
(function () {
  var root = document.querySelector("[data-dashboard-state]");
  if (!root || !window.sessionStorage) return;
  var key = "apms-dash:" + root.dataset.dashboardState;
  var saved = {};
  try { saved = JSON.parse(sessionStorage.getItem(key) || "{}"); } catch (e) { saved = {}; }
  var panels = root.querySelectorAll("details[data-keep-open][id]");
  panels.forEach(function (d) {
    if (saved.open && Object.prototype.hasOwnProperty.call(saved.open, d.id)) d.open = saved.open[d.id];
  });
  if (typeof saved.y === "number" && !location.hash) window.scrollTo(0, saved.y);
  // A task that disappeared since last time: focus the first row that is still there.
  if (saved.focus && !root.querySelector('a[href="' + CSS.escape(saved.focus) + '"]')) {
    var next = root.querySelector("[data-task-list] a");
    if (next) next.focus({ preventScroll: true });
  }
  var focus = saved.focus || "";
  root.addEventListener("click", function (e) {
    var link = e.target.closest("[data-task-list] a");
    if (link) focus = link.getAttribute("href");
  });
  function store() {
    var open = {};
    panels.forEach(function (d) { open[d.id] = d.open; });
    try { sessionStorage.setItem(key, JSON.stringify({ open: open, y: window.scrollY, focus: focus })); } catch (e) { /* storage full or off */ }
  }
  window.addEventListener("pagehide", store);
  document.addEventListener("visibilitychange", function () { if (document.visibilityState === "hidden") store(); });
})();
