// Batch rosters (Form Batches board, Edit Batch, project page): a student's Move panel drops down under
// its button. One panel is open at a time; a click elsewhere closes it, and Esc closes it and returns
// focus to its button. The reason is asked for, and required, only when the chosen Batch has another Mentor.
(function () {
  function openPanels() { return document.querySelectorAll('.member-move[open]'); }
  document.querySelectorAll('.member-move').forEach(function (panel) {
    var reason = panel.querySelector('[data-reason]');
    if (!reason) return;
    var destination = panel.querySelector('[name=destination]');
    function update() {
      var needed = destination.selectedOptions[0].hasAttribute('data-needs-reason');
      reason.hidden = !needed;
      reason.querySelector('input').required = needed;
    }
    destination.addEventListener('change', update);
    update();
  });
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
