// Picking a Batch's students (Form Batches board and Edit Batch).
// Choosing a Leader ticks that student; ticking picks a Leader when there is none; a live line
// shows the count and Leader, and the submit button waits for min–max students (T-11).
// Ticked students also show as chips beside the button (click one to untick it), Shift-click
// ticks a run of rows, and Enter in the filter ticks the only matching student.
(function () {
  var form = document.querySelector('[data-picker]');
  if (!form) return;
  var min = +form.dataset.min, max = +form.dataset.max;
  var status = form.querySelector('[data-pick-status]');
  var submit = form.querySelector('[data-create]');
  var chips = form.querySelector('[data-pick-chips]');
  var hint = status.textContent.trim() + ' Shift-click ticks a run of students.';
  var lastBox = null;
  form.classList.add('is-enhanced');
  function rowOf(el) { return el.closest('.pick-row'); }
  function update() {
    var boxes = form.querySelectorAll('input[name="members"]');
    [].forEach.call(boxes, function (b) { rowOf(b).classList.toggle('is-picked', b.checked); });
    var ticked = [].filter.call(boxes, function (b) { return b.checked; });
    var lead = form.querySelector('input[name="leader"]:checked');
    if (lead && !document.getElementById('m' + lead.value).checked) { lead.checked = false; lead = null; }
    if (!lead && ticked.length) { lead = rowOf(ticked[0]).querySelector('input[name="leader"]'); lead.checked = true; }
    var n = ticked.length;
    status.textContent = !n ? hint : n + ' ticked · Leader: ' + rowOf(lead).dataset.name +
      (n < min ? ' · tick at least ' + min : n > max ? ' · at most ' + max + ' in a Batch' : '');
    status.classList.toggle('text-danger', n > max);
    if (chips) {
      chips.textContent = '';
      ticked.forEach(function (b) {
        var row = rowOf(b), chip = document.createElement('button');
        chip.type = 'button'; chip.className = 'pick-chip'; chip.dataset.untick = b.id;
        chip.setAttribute('aria-label', 'Untick ' + row.dataset.name);
        chip.textContent = row.dataset.name + (lead && rowOf(lead) === row ? ' · Leader' : '');
        var x = document.createElement('i'); x.className = 'ti ti-x'; x.setAttribute('aria-hidden', 'true');
        chip.appendChild(x); chips.appendChild(chip);
      });
      chips.hidden = !n;
    }
    submit.disabled = n < min || n > max;
  }
  if (chips) chips.addEventListener('click', function (e) {
    var chip = e.target.closest('[data-untick]');
    if (!chip) return;
    document.getElementById(chip.dataset.untick).checked = false;
    update();
  });
  form.addEventListener('click', function (e) {
    var box = e.target;
    if (box.name !== 'members') return;
    if (e.shiftKey && lastBox && lastBox !== box) {
      var visible = [].filter.call(form.querySelectorAll('input[name="members"]'), function (b) { return !rowOf(b).classList.contains('d-none'); });
      var a = visible.indexOf(lastBox), z = visible.indexOf(box);
      if (a > -1 && z > -1) visible.slice(Math.min(a, z), Math.max(a, z) + 1).forEach(function (b) { b.checked = box.checked; });
    }
    lastBox = box;
  });
  form.addEventListener('change', function (e) {
    if (e.target.name === 'leader') document.getElementById('m' + e.target.value).checked = true;
    update();
  });
  var number = form.querySelector('[data-number]'), numberLabel = form.querySelector('[data-number-label]');
  if (number && numberLabel) number.addEventListener('input', function () { numberLabel.textContent = number.value; });
  var filter = form.querySelector('[data-filter-students]');
  if (filter) filter.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter') return;
    e.preventDefault();  // Enter here never submits a half-picked Batch
    var shown = [].filter.call(form.querySelectorAll('[data-student]'), function (r) { return !r.classList.contains('d-none'); });
    if (shown.length !== 1 || filter.value.trim() === '') return;
    shown[0].querySelector('input[name="members"]').checked = true;
    filter.value = '';
    filter.dispatchEvent(new Event('input'));
    update();
  });
  if (filter) filter.addEventListener('input', function () {
    var q = filter.value.trim().toLowerCase(), shown = 0;
    form.querySelectorAll('[data-student]').forEach(function (row) {
      var hide = q !== '' && row.dataset.student.toLowerCase().indexOf(q) === -1;
      row.classList.toggle('d-none', hide);
      if (!hide) shown++;
    });
    var empty = form.querySelector('[data-filter-empty]');
    if (empty) { empty.querySelector('span').textContent = filter.value.trim(); empty.classList.toggle('d-none', shown > 0); }
  });
  update();
})();
