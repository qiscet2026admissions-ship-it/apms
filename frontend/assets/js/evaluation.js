// Evaluation form — rubric scoring rules BR-155..BR-174 (whole numbers, 0..max, AB handling, totals).
(function () {
  'use strict';

  // Reviews 1 and 2 use one common rubric for Mentor and Reviewer (BR-154).
  // Total (out of 30) = SUM(M1 Individual) × 0.4 + SUM(M2 Group) × 0.6.
  // Each evaluator's review score = (Total / 30) × their scale: Mentor 4, Reviewer 6 (10 marks per review).
  var COMMON = {
    individual: { code: 'M1', label: 'Individual Evaluation', weight: 0.4, criteria: [
      { id: 'i1', name: 'Operational Knowledge', max: 5 },
      { id: 'i2', name: 'System Monitoring & Analysis', max: 10 },
      { id: 'i3', name: 'Individual Contribution', max: 10 },
      { id: 'i4', name: 'Presentation', max: 5 }
    ] },
    group: { code: 'M2', label: 'Group Evaluation', weight: 0.6, criteria: [
      { id: 'g1', name: 'Operational Performance', max: 5 },
      { id: 'g2', name: 'Performance Monitoring & Evaluation', max: 10 },
      { id: 'g3', name: 'Deployment Documentation', max: 10 },
      { id: 'g4', name: 'Presentation', max: 5 }
    ] }
  };
  var RUBRICS = {
    mentor: { individual: COMMON.individual, group: COMMON.group,
      contribution: { label: 'Review 2 Score', max: 4 },
      sample: { g1: 4, g2: 9, g3: 8, '22CS041:i1': 5, '22CS041:i2': 9, '22CS041:i3': 9, '22CS041:i4': 4, '22CS008:i1': 4 } },
    reviewer: { individual: COMMON.individual, group: COMMON.group,
      contribution: { label: 'Review 2 Score', max: 6 },
      sample: { g1: 4, g2: 8, '22CS041:i1': 5, '22CS041:i2': 8, '22CS041:i3': 9, '22CS041:i4': 4, '22CS008:i1': 4 } }
  };
  var R = RUBRICS.mentor, GROUP = R.group.criteria, INDIV = R.individual.criteria;

  var STUDENTS = [
    { roll: '22CS041', name: 'Priya N' }, { roll: '22CS008', name: 'Arjun K' },
    { roll: '22CS033', name: 'Meera T' }, { roll: '22CS047', name: 'Rohan D' },
    { roll: '22CS052', name: 'Sneha P' }
  ];

  var $ = function (id) { return document.getElementById(id); };
  var locked = false;

  // Each score input names its criterion (and student) and points at its own error message.
  function scoreInput(key, max, label) {
    var fb = 'fb-' + key.replace(':', '-');
    return '<input type="text" inputmode="numeric" class="form-control form-control-sm score-input ms-auto" data-key="' + key + '" data-max="' + max +
      '" aria-label="' + label + ', out of ' + max + '" aria-describedby="' + fb + '">' +
      '<div class="invalid-feedback text-end" id="' + fb + '"></div>';
  }

  function sumMax(list) { return list.reduce(function (a, c) { return a + c.max; }, 0); }
  function pct(w) { return Math.round(w * 100) + '%'; }
  function fmt(n) { return String(Math.round(n * 100) / 100); }
  var weighted = function () { return R.individual.weight !== 1 || R.group.weight !== 1; };
  var TOTAL_MAX;

  function build() {
    if (APM.role() === 'reviewer') {
      $('eval-kind').textContent = 'Reviewer';
      R = RUBRICS.reviewer; GROUP = R.group.criteria; INDIV = R.individual.criteria;
    }
    TOTAL_MAX = sumMax(INDIV) * R.individual.weight + sumMax(GROUP) * R.group.weight;
    var w = weighted();
    $('group-title').innerHTML = (w ? R.group.code + ' — ' : '') + R.group.label +
      (w ? ' <span class="badge bg-secondary-lt ms-1">' + pct(R.group.weight) + '</span>' : '') +
      ' <span class="text-secondary small fw-normal ms-1">· applies to every student</span>';
    $('indiv-title').innerHTML = (w ? R.individual.code + ' — ' : '') + R.individual.label +
      (w ? ' <span class="badge bg-secondary-lt ms-1">' + pct(R.individual.weight) + '</span>' : '');
    $('group-label').textContent = (w ? R.group.code : 'Group') + ' total';
    $('formula').innerHTML = w
      ? 'Total (' + fmt(TOTAL_MAX) + ') = ' + R.individual.code + ' × ' + R.individual.weight + ' + ' + R.group.code + ' × ' + R.group.weight +
        (R.contribution && R.contribution.max !== TOTAL_MAX ? ' &nbsp;·&nbsp; ' + R.contribution.label + ' (' + R.contribution.max + ') = (Total / ' + fmt(TOTAL_MAX) + ') × ' + R.contribution.max
          : R.contribution ? ' &nbsp;·&nbsp; ' + R.contribution.label + ' = Total' : '')
      : 'Total = Group total + Individual total';

    $('group-table').querySelector('tbody').innerHTML = GROUP.map(function (c) {
      // Phones drop the Max column; the maximum moves under the criterion name.
      return '<tr><td class="text-wrap">' + c.name + '<div class="small text-secondary d-sm-none">Max ' + c.max + '</div></td>' +
        '<td class="text-end d-none d-sm-table-cell">' + c.max + '</td><td>' + scoreInput(c.id, c.max, c.name) + '</td></tr>';
    }).join('');
    $('group-max').textContent = sumMax(GROUP);

    // Criterion headers wrap over two lines so all four score columns fit
    // beside the student column; on phones each student becomes one block
    // (table-stack) and every cell is labelled with its criterion.
    var totalHead = (weighted() ? R.individual.code : 'Total') + ' (' + sumMax(INDIV) + ')';
    $('indiv-table').querySelector('thead').innerHTML = '<tr><th>Student / attendance</th>' +
      INDIV.map(function (c) { return '<th class="text-end text-wrap w-1">' + c.name + '<br>(' + c.max + ')</th>'; }).join('') +
      '<th class="text-end w-1">' + totalHead + '</th></tr>';
    $('indiv-table').querySelector('tbody').innerHTML = STUDENTS.map(function (s) {
      return '<tr data-roll="' + s.roll + '"><td class="d-block d-sm-table-cell"><div class="fw-medium">' + s.name + ' <span class="small text-secondary fw-normal">' + s.roll + '</span></div>' +
        '<div class="btn-group btn-group-sm d-flex d-sm-inline-flex mt-1" role="group" aria-label="Attendance, ' + s.name + '">' +
        '<input type="radio" class="btn-check" name="att-' + s.roll + '" id="p-' + s.roll + '" value="P" checked><label class="btn" for="p-' + s.roll + '">Present</label>' +
        '<input type="radio" class="btn-check" name="att-' + s.roll + '" id="ab-' + s.roll + '" value="AB"><label class="btn" for="ab-' + s.roll + '">AB</label>' +
        '</div></td>' +
        INDIV.map(function (c) { return '<td data-label="' + c.name + ' (' + c.max + ')">' + scoreInput(s.roll + ':' + c.id, c.max, c.name + ', ' + s.name) + '</td>'; }).join('') +
        '<td class="text-end fw-bold" data-label="' + totalHead + '"><span class="ms-auto" id="isum-' + s.roll + '"></span></td></tr>';
    }).join('');

    // Sample draft values so the form is not empty.
    var sample = R.sample;
    Object.keys(sample).forEach(function (k) {
      var el = document.querySelector('[data-key="' + k + '"]');
      if (el) el.value = sample[k];
    });
  }

  function validate(el) {
    var v = el.value.trim(), max = +el.getAttribute('data-max');
    var msg = '';
    if (v !== '' && !/^\d+$/.test(v)) msg = 'Whole numbers only (no decimals or negatives).';
    else if (v !== '' && +v > max) msg = 'Maximum is ' + max + '.';
    setInvalid(el, msg);
    return !msg;
  }

  function setInvalid(el, msg) {
    el.classList.toggle('is-invalid', !!msg);
    if (msg) el.setAttribute('aria-invalid', 'true'); else el.removeAttribute('aria-invalid');
    var fb = el.nextElementSibling;
    if (fb) fb.textContent = msg;
  }

  function val(key) {
    var el = document.querySelector('[data-key="' + key + '"]');
    return el && /^\d+$/.test(el.value.trim()) && +el.value <= +el.getAttribute('data-max') ? +el.value : null;
  }

  function isAbsent(roll) { return document.getElementById('ab-' + roll).checked; }

  function recalc() {
    var g = GROUP.reduce(function (a, c) { return a + (val(c.id) || 0); }, 0);
    var w = weighted();
    $('group-total').textContent = g;
    $('totals').innerHTML = STUDENTS.map(function (s) {
      var ab = isAbsent(s.roll);
      var ind = ab ? 0 : INDIV.reduce(function (a, c) { return a + (val(s.roll + ':' + c.id) || 0); }, 0);
      $('isum-' + s.roll).textContent = ab ? 'AB' : ind;
      // AB is not zero (BR-169): an absent student's total is the weighted group part only.
      var total = ind * R.individual.weight + g * R.group.weight;
      var max = ab ? sumMax(GROUP) * R.group.weight : TOTAL_MAX;
      var detail = w ? '<div class="small text-secondary">' + R.individual.code + ' ' + (ab ? 'AB' : ind + '/' + sumMax(INDIV)) +
        ' · ' + R.group.code + ' ' + g + '/' + sumMax(GROUP) + ' · Total ' + fmt(total) + '/' + fmt(max) + '</div>' : '';
      var main = R.contribution
        ? fmt(total * R.contribution.max / TOTAL_MAX) + ' <span class="text-secondary fw-normal">/ ' + R.contribution.max + '</span>'
        : fmt(total) + ' <span class="text-secondary fw-normal">/ ' + fmt(max) + (ab ? ' (group only)' : '') + '</span>';
      return '<div class="list-group-item py-2"><div class="d-flex justify-content-between align-items-center">' +
        '<span>' + s.name + (ab ? ' <span class="status">AB</span>' : '') + '</span><strong>' + main + '</strong></div>' + detail + '</div>';
    }).join('');
    $('totals-title').textContent = R.contribution ? R.contribution.label + ' by student' : 'Student totals';
    APM.styleStatuses($('totals'));
  }

  function applyAttendance() {
    STUDENTS.forEach(function (s) {
      var ab = isAbsent(s.roll);
      var row = document.querySelector('tr[data-roll="' + s.roll + '"]');
      row.classList.toggle('absent', ab);
      row.querySelectorAll('.score-input').forEach(function (el) {
        el.disabled = ab || locked;
        if (ab) { el.value = ''; el.placeholder = 'AB'; setInvalid(el, ''); }
        else el.placeholder = '';
      });
    });
  }

  var saveTimer;
  function autosave() {
    $('autosave').innerHTML = '<span class="text-secondary"><i aria-hidden="true" class="ti ti-loader me-1"></i>Saving…</span>';
    clearTimeout(saveTimer);
    saveTimer = setTimeout(function () { $('autosave').innerHTML = '<i aria-hidden="true" class="ti ti-check me-1"></i>Draft saved'; }, 600);
  }

  function isEmpty(key) {
    return document.querySelector('[data-key="' + key + '"]').value.trim() === '';
  }

  function missing() {
    var n = 0;
    GROUP.forEach(function (c) { if (isEmpty(c.id)) n++; });
    STUDENTS.forEach(function (s) {
      if (isAbsent(s.roll)) return;
      INDIV.forEach(function (c) { if (isEmpty(s.roll + ':' + c.id)) n++; });
    });
    return n;
  }

  function showAlert(kind, msg) {
    $('eval-alerts').innerHTML = '<div class="alert alert-' + kind + '"' + (kind === 'danger' ? ' role="alert"' : '') + '>' + msg + '</div>';
  }

  document.addEventListener('DOMContentLoaded', function () {
    build();
    applyAttendance();
    recalc();

    document.addEventListener('input', function (e) {
      if (e.target.classList.contains('score-input')) { validate(e.target); recalc(); autosave(); }
      if (e.target.id === 'remarks') autosave();
    });
    document.addEventListener('change', function (e) {
      if (e.target.classList.contains('btn-check')) { applyAttendance(); recalc(); autosave(); }
    });

    $('submit-eval').addEventListener('click', function () {
      var invalid = Array.prototype.filter.call(document.querySelectorAll('.score-input'), function (el) { return !validate(el); });
      var m = missing();
      if (invalid.length || m) {
        showAlert('danger', '<i aria-hidden="true" class="ti ti-alert-circle me-1"></i>' +
          (m ? m + ' required mark' + (m > 1 ? 's are' : ' is') + ' missing. ' : '') +
          (invalid.length ? invalid.length + ' mark(s) are invalid.' : ''));
        document.querySelectorAll('.score-input').forEach(function (el) {
          if (!el.disabled && el.value.trim() === '') setInvalid(el, 'Required.');
        });
        return;
      }
      // Tabler's bundle exposes Bootstrap as window.tabler.
      (window.bootstrap || window.tabler).Modal.getOrCreateInstance($('confirm-submit')).show();
    });

    $('confirm-submit-btn').addEventListener('click', function () {
      locked = true;
      document.querySelectorAll('.score-input, .btn-check, #remarks').forEach(function (el) { el.disabled = true; });
      $('submit-eval').remove();
      $('autosave').innerHTML = '<i aria-hidden="true" class="ti ti-lock me-1"></i>Submitted and locked';
      $('eval-status').textContent = 'Submitted';
      APM.styleStatuses();
      showAlert('success', 'Evaluation submitted. It is now locked; ask the Head of Projects to reopen it if a mark needs changing.');
    });

    // The Submit button is gone once locked, so focus lands on the confirmation instead.
    $('confirm-submit').addEventListener('hidden.bs.modal', function () {
      var msg = locked && $('eval-alerts').firstChild;
      if (msg) { msg.tabIndex = -1; msg.focus(); }
    });
  });
})();
