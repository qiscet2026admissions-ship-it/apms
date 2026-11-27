// A select marked [data-auto-submit] submits its form when a choice is picked with the mouse or touch, or with Enter.
// Arrow keys only move the choice, so keyboard users can step through the options without a page load each time
// (WCAG 3.2.2); the form's [data-auto-submit-button] shows while a keyed choice waits. Without JavaScript the
// button is always there.
(function () {
  document.querySelectorAll('select[data-auto-submit]').forEach(function (s) {
    var saved = s.value, keyed = false;
    var button = s.form.querySelector('[data-auto-submit-button]');
    function waiting() { if (button) button.hidden = s.value === saved; }
    function go() { if (s.value !== saved) s.form.submit(); }  // submit() skips the submit event, so unsaved.js still asks
    s.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); go(); } else if (e.key !== 'Tab' && e.key !== 'Shift') keyed = true;
    });
    s.addEventListener('pointerdown', function () { keyed = false; });
    s.addEventListener('change', function () { if (keyed) waiting(); else go(); });
    waiting();
  });
})();
