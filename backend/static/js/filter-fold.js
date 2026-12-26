// Filters fold away behind one "Filters" button (as on shopping sites): <details data-filter-fold> wraps a GET form.
// The summary shows how many filters are on and one chip per chosen value; a chip's × clears that filter and
// reloads. Without script the <details> still opens and closes by itself.
// data-filter-fold="phone" stands open in a row on a wide screen, where the page hides the button, and folds on a phone.
(function () {
  var phone = matchMedia('(max-width: 767.98px)');
  document.querySelectorAll('details[data-filter-fold=phone]').forEach(function (fold) {
    function fit() { fold.open = !phone.matches; }
    fit();
    phone.addEventListener('change', fit);
  });
  document.querySelectorAll('details[data-filter-fold]').forEach(function (fold) {
    var form = fold.querySelector('form') || fold.closest('form'), chips = fold.querySelector('[data-filter-chips]'), count = fold.querySelector('[data-filter-count]');
    if (!form || !chips) return;
    var on = 0;
    fold.querySelectorAll('select, input[type=search], input[type=number], input[type=text]').forEach(function (field) {
      if (!field.name || field.value === '') return;
      var label = form.querySelector('label[for="' + field.id + '"]');
      var name = label ? label.textContent.trim() : (field.getAttribute('aria-label') || field.name);
      var text = field.tagName === 'SELECT' ? field.options[field.selectedIndex].text : field.value;
      var removable = field.tagName !== 'SELECT' || field.querySelector('option[value=""]');
      var chip = document.createElement('span');
      chip.className = 'filter-chip';
      chip.textContent = name + ': ' + text;
      if (!removable) chip.classList.add('is-fixed');
      if (removable) {
        on += 1;
        var x = document.createElement('button');
        x.type = 'button';
        x.className = 'filter-chip-x';
        x.setAttribute('aria-label', 'Remove filter ' + name);
        x.textContent = '×';
        x.addEventListener('click', function (e) {
          e.preventDefault(); e.stopPropagation();
          field.value = '';
          form.submit();
        });
        chip.appendChild(x);
      }
      chips.appendChild(chip);
    });
    if (count) count.textContent = on ? String(on) : '';
  });
})();
