// A select marked [data-auto-submit] submits its form when a choice is picked with the mouse or touch, or with Enter.
// Arrow keys only move the choice, so keyboard users can step through the options without a page load each time
// (WCAG 3.2.2); the form's [data-auto-submit-button] shows while a keyed choice waits. Without JavaScript the
// button is always there. A checkbox marked [data-auto-submit] works the same way: a click or tap submits at once,
// Space only ticks it and shows the button, Enter submits.
(function () {
  function waiting(form) {
    var button = form.querySelector('[data-auto-submit-button]');
    if (!button) return;
    button.hidden = ![].some.call(form.querySelectorAll('[data-auto-submit]'), function (field) {
      return field.type === 'checkbox' ? field.checked !== field.defaultChecked : field.value !== field.getAttribute('data-saved');
    });
  }
  document.querySelectorAll('select[data-auto-submit]').forEach(function (s) {
    var keyed = false;
    s.setAttribute('data-saved', s.value);
    function go() { if (s.value !== s.getAttribute('data-saved')) s.form.submit(); }  // submit() skips the submit event, so unsaved.js still asks
    s.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); go(); } else if (e.key !== 'Tab' && e.key !== 'Shift') keyed = true;
    });
    s.addEventListener('pointerdown', function () { keyed = false; });
    s.addEventListener('change', function () { if (keyed) waiting(s.form); else go(); });
    waiting(s.form);
  });
  document.querySelectorAll('input[type=checkbox][data-auto-submit]').forEach(function (box) {
    var keyed = false;
    box.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); box.form.submit(); } else if (e.key !== 'Tab' && e.key !== 'Shift') keyed = true;
    });
    (box.closest('label') || box).addEventListener('pointerdown', function () { keyed = false; });
    box.addEventListener('change', function () { if (keyed) waiting(box.form); else box.form.submit(); });
    waiting(box.form);
  });
})();
