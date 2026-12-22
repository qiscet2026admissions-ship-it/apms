// A select marked [data-batch-jump] goes to the chosen option's URL when a choice is picked with the mouse or touch,
// or with Enter. Arrow keys on the closed select only move the choice, so keyboard users can step through the options
// without a page load each time (WCAG 3.2.2). Space, F4 or Alt+Arrow open the list; the browser's list takes the Enter
// that picks from it, so a choice committed there goes straight away, like a mouse pick.
(function () {
  document.querySelectorAll('select[data-batch-jump]').forEach(function (s) {
    var here = s.value, keyed = false;
    function go() {
      if (s.value === here) return;
      // The evaluation sheet can finish saving a draft before following the chosen Batch.
      var event = new CustomEvent('batch-jump', { bubbles: true, cancelable: true, detail: s.value });
      if (s.dispatchEvent(event)) window.location.href = s.value;
      else s.value = here;
    }
    function opens(e) {
      return e.key === ' ' || e.key === 'F4' || (e.altKey && (e.key === 'ArrowDown' || e.key === 'ArrowUp'));
    }
    s.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); go(); }
      else if (opens(e)) keyed = false;
      else if (e.key !== 'Tab' && e.key !== 'Shift' && e.key !== 'Alt') keyed = true;
    });
    s.addEventListener('pointerdown', function () { keyed = false; });
    s.addEventListener('change', function () { if (!keyed) go(); });
    // Left without Enter: show the open Batch again, so the list never names a Batch that is not on screen.
    s.addEventListener('blur', function () { if (s.value !== here) s.value = here; keyed = false; });
  });
})();
