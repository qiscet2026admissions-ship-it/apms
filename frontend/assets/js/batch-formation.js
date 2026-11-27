// Batch Formation board — sample data and client-side checks mirroring BR-58..BR-68.
(function () {
  'use strict';

  var NAMES = ['Aditi R', 'Arjun K', 'Bhavana S', 'Chirag M', 'Deepa V', 'Farhan A', 'Gauri P', 'Harish L',
    'Ishaan B', 'Jaya N', 'Karthik R', 'Lavanya G', 'Manoj T', 'Meera T', 'Nikhil J', 'Pooja H',
    'Priya N', 'Rahul S', 'Rohan D', 'Sana F', 'Sneha P', 'Tarun C', 'Uma K', 'Varun Y'];
  var students = NAMES.map(function (n, i) {
    return { roll: '22CS' + String(i * 2 + 3).padStart(3, '0'), name: n };
  });
  function byName(n) { return students.find(function (s) { return s.name === n; }).roll; }

  var batches = [
    { no: 1, mentor: 'Dr. B. Menon', mine: false, leader: byName('Aditi R'), members: ['Aditi R', 'Chirag M', 'Gauri P'].map(byName) },
    { no: 2, mentor: 'Dr. B. Menon', mine: false, leader: byName('Harish L'), members: ['Harish L', 'Jaya N', 'Lavanya G', 'Nikhil J'].map(byName) },
    { no: 4, mentor: 'Dr. A. Kumar', mine: true, leader: byName('Priya N'), members: ['Priya N', 'Arjun K', 'Meera T', 'Rohan D', 'Sneha P'].map(byName) },
    { no: 5, mentor: 'Dr. A. Kumar', mine: true, leader: byName('Rahul S'), members: ['Rahul S', 'Farhan A', 'Tarun C', 'Uma K'].map(byName) }
  ];
  var confirmations = { 'Dr. A. Kumar': false, 'Dr. B. Menon': true };
  var selected = [];
  var finalised = false;

  var $ = function (id) { return document.getElementById(id); };
  function student(roll) { return students.find(function (s) { return s.roll === roll; }); }
  function assigned() { return batches.reduce(function (a, b) { return a.concat(b.members); }, []); }

  function alertBox(kind, msg) {
    $('bf-alerts').innerHTML = '<div class="alert alert-' + kind + ' alert-dismissible"><div>' + msg +
      '</div><button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Close"></button></div>';
  }

  function setInvalid(el, bad) {
    el.classList.toggle('is-invalid', bad);
    if (bad) { el.setAttribute('aria-invalid', 'true'); el.setAttribute('aria-describedby', 'bf-alerts'); }
    else { el.removeAttribute('aria-invalid'); el.removeAttribute('aria-describedby'); }
  }

  function canPick() { return !finalised && APM.role() === 'mentor'; }

  // Mentors toggle students with real buttons (aria-pressed); other roles get a plain list.
  function renderAvailable() {
    var taken = assigned();
    var free = students.filter(function (s) { return taken.indexOf(s.roll) === -1; });
    var pickable = canPick();
    $('avail-count').textContent = free.length;
    $('available').innerHTML = free.map(function (s) {
      var sel = selected.indexOf(s.roll) !== -1;
      var body = '<span class="d-flex align-items-center gap-2">' +
        (pickable ? '<i class="ti ' + (sel ? 'ti-square-check text-primary' : 'ti-square') + '" aria-hidden="true"></i>' : '') +
        '<span class="text-secondary">' + s.roll + '</span><span>' + s.name + '</span></span>';
      return pickable
        ? '<button type="button" class="list-group-item list-group-item-action py-2 student-pick' + (sel ? ' selected' : '') +
          '" data-roll="' + s.roll + '" data-search="' + (s.roll + ' ' + s.name).toLowerCase() + '" aria-pressed="' + sel + '">' + body + '</button>'
        : '<div class="list-group-item py-2" data-search="' + (s.roll + ' ' + s.name).toLowerCase() + '">' + body + '</div>';
    }).join('') + '<div class="list-group-item text-secondary" id="avail-empty" hidden></div>';
    filterAvailable();
  }

  // Search only hides rows; it does not rebuild the list on each keystroke.
  function filterAvailable() {
    var q = $('student-search').value.trim().toLowerCase();
    var rows = $('available').querySelectorAll('[data-search]'), shown = 0;
    Array.prototype.forEach.call(rows, function (row) {
      var match = !q || row.getAttribute('data-search').indexOf(q) !== -1;
      row.hidden = !match;
      if (match) shown++;
    });
    var empty = $('avail-empty');
    empty.textContent = rows.length ? 'No match' : 'All students assigned';
    empty.hidden = shown > 0;
  }

  // Batches are sections of one flush list: a bold header row, then members.
  function batchCard(b, i) {
    var editable = b.mine && !finalised && APM.role() === 'mentor';
    return '<div class="list-group-item fw-bold py-2' + (i ? ' mt-2' : '') + '">Batch ' + b.no +
      '<span class="fw-normal small text-secondary"> · ' + b.members.length + ' students' + (b.mine ? '' : ' · ' + b.mentor) + '</span></div>' +
      b.members.map(function (r) {
        var s = student(r);
        return '<div class="list-group-item border-0 d-flex align-items-center gap-2 small py-1"><span class="text-secondary">' + s.roll + '</span>' + s.name +
          (r === b.leader ? ' <span class="badge bg-secondary-lt">Leader</span>' : '') +
          (editable ? '<button type="button" class="btn btn-sm btn-ghost-secondary btn-icon ms-auto my-n1 remove-member" data-batch="' + b.no + '" data-roll="' + r +
            '" aria-label="Remove ' + s.name + ' from Batch ' + b.no + '"><i class="ti ti-x" aria-hidden="true"></i></button>' : '') +
          '</div>';
      }).join('');
  }

  function renderBatches() {
    var mine = batches.filter(function (b) { return b.mine; }).sort(function (a, b) { return a.no - b.no; });
    var others = batches.filter(function (b) { return !b.mine; }).sort(function (a, b) { return a.no - b.no; });
    $('my-batches').innerHTML = mine.map(batchCard).join('') || '<div class="list-group-item text-secondary">No batches yet.</div>';
    $('other-batches').innerHTML = others.map(batchCard).join('');
  }

  function renderSummary() {
    var n = students.length, a = assigned().length;
    $('eligible-n').textContent = n;
    $('assigned-n').textContent = a;
    $('unassigned-n').textContent = n - a;
    // Red only while someone is still unassigned.
    $('unassigned-n').classList.toggle('text-danger', n - a > 0);
    $('confirmations').innerHTML = Object.keys(confirmations).map(function (m) {
      return '<li class="d-flex justify-content-between mb-1">' + m + ' <span class="status">' + (confirmations[m] ? 'Confirmed' : 'Pending') + '</span></li>';
    }).join('');
    $('formation-status').textContent = finalised ? 'Locked' : 'In Progress';
    // Confirming is only possible once every eligible student is in a Batch.
    var btn = $('confirm-formation');
    if (btn) {
      var un = n - a;
      btn.disabled = finalised || un > 0;
      $('confirm-reason').textContent = finalised ? 'Batches are final.'
        : un > 0 ? un + (un === 1 ? ' student' : ' students') + ' unassigned' : '';
    }
    APM.styleStatuses();
  }

  function renderCreateForm() {
    if (!$('selected-count')) return;
    $('selected-count').textContent = selected.length;
    $('new-leader').innerHTML = selected.length
      ? selected.map(function (r) { return '<option value="' + r + '">' + student(r).name + '</option>'; }).join('')
      : '<option value="">Select students first</option>';
    var used = batches.map(function (b) { return b.no; });
    if (!$('new-batch-no').value) {
      var next = 1; while (used.indexOf(next) !== -1) next++;
      $('new-batch-no').value = next;
    }
  }

  function render() { renderAvailable(); renderBatches(); renderSummary(); renderCreateForm(); }

  document.addEventListener('click', function (e) {
    var pick = e.target.closest('.student-pick');
    if (pick) {
      if (!canPick()) return;
      var r = pick.getAttribute('data-roll'), i = selected.indexOf(r);
      if (i === -1) selected.push(r); else selected.splice(i, 1);
      // Toggle the row in place so keyboard focus stays on it.
      var sel = i === -1;
      pick.classList.toggle('selected', sel);
      pick.setAttribute('aria-pressed', String(sel));
      pick.querySelector('.ti').className = 'ti ' + (sel ? 'ti-square-check text-primary' : 'ti-square');
      renderCreateForm();
      return;
    }
    var rm = e.target.closest('.remove-member');
    if (rm) {
      var roll = rm.getAttribute('data-roll');
      var b = batches.find(function (x) { return x.no === +rm.getAttribute('data-batch'); });
      b.members = b.members.filter(function (m) { return m !== roll; });
      if (b.leader === roll) b.leader = b.members[0];
      if (!b.members.length) batches.splice(batches.indexOf(b), 1);
      else if (b.members.length < 2) alertBox('warning', 'Batch ' + b.no + ' now has fewer than 2 students. Add members before confirming.');
      confirmations['Dr. A. Kumar'] = false;
      render();
      // The removed student is back in the Available list; keep focus there.
      $('student-search').value = '';
      filterAvailable();
      var back = $('available').querySelector('[data-roll="' + roll + '"]');
      if (back) back.focus();
    }
  });

  var create = $('create-batch');
  if (create) create.addEventListener('click', function () {
    var no = parseInt($('new-batch-no').value, 10);
    var errors = [];
    var badNo = !no || no < 1 || batches.some(function (b) { return b.no === no; });
    if (!no || no < 1) errors.push('Enter a valid Batch Number.');
    else if (badNo) errors.push('Batch Number ' + no + ' already exists in Section II.');
    if (selected.length < 2 || selected.length > 6) errors.push('Batch must contain 2–6 students (selected ' + selected.length + ').');
    setInvalid($('new-batch-no'), badNo);
    if (errors.length) { alertBox('danger', errors.join('<br>')); return; }
    batches.push({ no: no, mentor: 'Dr. A. Kumar', mine: true, leader: $('new-leader').value, members: selected.slice() });
    selected = [];
    $('new-batch-no').value = '';
    confirmations['Dr. A. Kumar'] = false;
    alertBox('success', 'Batch ' + no + ' created.');
    render();
  });

  var confirmBtn = $('confirm-formation');
  if (confirmBtn) confirmBtn.addEventListener('click', function () {
    var un = students.length - assigned().length;
    var small = batches.filter(function (b) { return b.members.length < 2 || b.members.length > 6; });
    if (un > 0) { alertBox('danger', 'Cannot confirm: ' + un + ' eligible student(s) are not assigned to a Batch.'); return; }
    if (small.length) { alertBox('danger', 'Cannot confirm: Batch ' + small.map(function (b) { return b.no; }).join(', ') + ' must have 2–6 students.'); return; }
    confirmations['Dr. A. Kumar'] = true;
    finalised = Object.keys(confirmations).every(function (m) { return confirmations[m]; });
    alertBox('success', finalised ? 'All Mentors confirmed. Section II batches are final.' : 'You have confirmed. Waiting for the other Mentors.');
    render();
  });

  $('student-search').addEventListener('input', filterAvailable);
  document.addEventListener('DOMContentLoaded', render);
})();
