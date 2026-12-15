// Batch rosters (Form Batches board, Edit Batch, project page): a student's Move panel drops down under
// its button. One panel is open at a time; a click elsewhere closes it, and Esc closes it and returns
// focus to its button.
(function () {
  function openPanels() { return document.querySelectorAll('.member-move[open]'); }
  document.addEventListener('click', function (e) {
    openPanels().forEach(function (panel) { if (!panel.contains(e.target)) panel.open = false; });
  });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    openPanels().forEach(function (panel) {
      panel.open = false;
      panel.querySelector('summary').focus();
    });
  });
})();
