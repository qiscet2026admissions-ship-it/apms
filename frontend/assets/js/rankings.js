// Rankings — dense ranking with tie-breaks (BR-236..BR-247). Sample data only.
(function () {
  'use strict';

  // Deterministic pseudo-random so the sample is stable between reloads.
  var seed = 643;
  function rnd() { seed = (seed * 9301 + 49297) % 233280; return seed / 233280; }

  var FIRST = ['Priya', 'Arjun', 'Meera', 'Rohan', 'Sneha', 'Rahul', 'Farhan', 'Tarun', 'Uma', 'Aditi', 'Chirag', 'Gauri',
    'Harish', 'Jaya', 'Lavanya', 'Nikhil', 'Pooja', 'Sana', 'Varun', 'Karthik', 'Deepa', 'Ishaan', 'Manoj', 'Bhavana'];
  var MENTORS = { I: ['Dr. R. Pillai', 'Dr. M. Das'], II: ['Dr. B. Menon', 'Dr. A. Kumar'], III: ['Dr. K. Iyer', 'Dr. L. Rao'] };
  var PROBLEMS = ['Smart Irrigation', 'Energy Dashboard', 'Bus Tracker', 'Seat Booking', 'Face Attendance', 'Canteen Pre-Order',
    'Crop Disease AI', 'Exam Planner', 'Hostel Tracker', 'Parking Finder', 'Lab Inventory', 'Alumni Portal'];

  var students = [], batches = [], idx = 0;
  ['I', 'II', 'III'].forEach(function (sec, si) {
    for (var b = 1; b <= 4; b++) {
      var size = 3 + Math.floor(rnd() * 3);
      var trl = 2 + Math.floor(rnd() * 6), ms = 2 + Math.floor(rnd() * 5);
      var batch = { no: b, section: sec, problem: PROBLEMS[(si * 4 + b - 1) % PROBLEMS.length], mentor: MENTORS[sec][b % 2], trl: trl, ms: ms, members: [] };
      // One Section II batch has an unresolved Milestone/TRL issue: zero TRL and Milestone contribution (BR-208).
      batch.unresolved = sec === 'II' && b === 3;
      for (var m = 0; m < size; m++) {
        var g1 = 14 + Math.floor(rnd() * 11), g2 = 14 + Math.floor(rnd() * 11);
        var s = {
          roll: '22CS' + String(++idx * 3).padStart(3, '0'), name: FIRST[idx % FIRST.length] + ' ' + String.fromCharCode(65 + (idx * 7) % 26),
          batch: batch, section: sec,
          group: { r1: g1, r2: g2 },
          indiv: { r1: 8 + Math.floor(rnd() * 8), r2: 8 + Math.floor(rnd() * 8) }
        };
        batch.members.push(s); students.push(s);
      }
      batches.push(batch);
    }
  });

  // The signed-in student: Priya N (22CS041), Section II, Batch 4 — Smart Irrigation,
  // mentor Dr. A. Kumar, TRL 5, M4. With this seed, Review 1 = 36 / 40 (8.96 / 10)
  // puts her at rank 7 and Batch 4 · Sec II 3rd among Batches.
  var own = batches.filter(function (b) { return b.section === 'II' && b.no === 4; })[0];
  batches.forEach(function (b) { if (b.problem === 'Smart Irrigation') b.problem = own.problem; });
  own.problem = 'Smart Irrigation'; own.mentor = 'Dr. A. Kumar';
  own.trl = 5; own.ms = 4;
  var me = own.members[0];
  me.roll = '22CS041'; me.name = 'Priya N';
  me.group = { r1: 21, r2: 20 }; me.indiv = { r1: 15, r2: 13 };

  function reviewScore(s, r) { return (s.group[r] + s.indiv[r]) / 40 * 100; }
  function score(s, stage) {
    if (stage !== 'final') return { total: Math.round(reviewScore(s, stage)), indiv: s.indiv[stage], group: s.group[stage] };
    var rev = (reviewScore(s, 'r1') + reviewScore(s, 'r2')) / 2;
    var trl = s.batch.unresolved ? 0 : (s.batch.trl - 1) / 8 * 100;
    var ms = s.batch.unresolved ? 0 : s.batch.ms / 8 * 100;
    return { total: Math.round(rev * 0.6 + trl * 0.2 + ms * 0.2), indiv: s.indiv.r1 + s.indiv.r2, group: s.group.r1 + s.group.r2 };
  }

  // Dense rank: same rounded score + same tie-break value → same rank.
  function denseRank(rows) {
    rows.sort(function (a, b) { return b.score - a.score || b.tie - a.tie; });
    var rank = 0, prev = null;
    rows.forEach(function (r) {
      if (!prev || prev.score !== r.score || prev.tie !== r.tie) rank++;
      r.rank = rank; prev = r;
    });
    return rows;
  }

  function studentRows(stage) {
    return denseRank(students.map(function (s) {
      var sc = score(s, stage);
      return { s: s, score: sc.total, tie: sc.indiv };
    }));
  }
  function batchRows(stage) {
    return denseRank(batches.map(function (b) {
      var tot = 0, grp = 0;
      b.members.forEach(function (s) { var sc = score(s, stage); tot += sc.total; grp += sc.group; });
      return { b: b, score: Math.round(tot / b.members.length), tie: grp / b.members.length };
    }));
  }

  var $ = function (id) { return document.getElementById(id); };
  function checked(name) { return document.querySelector('input[name="' + name + '"]:checked').value; }

  function trlBar(n, unresolved) {
    var h = '<div class="trl-bar' + (unresolved ? ' trl-unresolved' : '') + '" style="width:6rem" role="img" aria-label="TRL ' + n + ' of 9">';
    for (var i = 1; i <= 9; i++) h += '<span class="' + (!unresolved && i <= n ? 'on' : '') + '"></span>';
    return h + '</div>';
  }

  // Ranks 1–3 carry a medal next to the number (the number stays as text).
  var MEDALS = { 1: 'ti-trophy text-yellow', 2: 'ti-medal text-secondary', 3: 'ti-medal text-orange' };
  function rankCell(rank) {
    return '<td class="fw-bold text-nowrap">' + (MEDALS[rank] ? '<i class="ti ' + MEDALS[rank] + ' me-1" aria-hidden="true"></i>' : '') + rank + '</td>';
  }
  // Detail columns give way on narrow screens; Rank, name and Score always show.
  var MD = ' class="d-none d-md-table-cell"', MD_END = ' class="d-none d-md-table-cell text-end"', XL = ' class="d-none d-xl-table-cell"';

  function render() {
    var type = checked('rk-type'), stage = checked('rk-stage');
    var sec = $('rk-section').value, q = $('rk-search').value.trim().toLowerCase();
    var rows = type === 'student' ? studentRows(stage) : batchRows(stage);
    var stageName = { r1: 'Review 1', r2: 'Review 2', final: 'Final' }[stage];
    var isStudent = window.APM && APM.role() === 'student';

    var visible = rows.filter(function (r) {
      var section = r.s ? r.s.section : r.b.section;
      if (sec && section !== sec) return false;
      if (!q) return true;
      var hay = r.s ? (r.s.roll + ' ' + r.s.name + ' batch ' + r.s.batch.no) : ('batch ' + r.b.no + ' ' + r.b.problem);
      return hay.toLowerCase().indexOf(q) !== -1;
    });

    function trlCell(b) { return '<td' + MD + '>' + (b.unresolved ? '<span class="status">Unresolved</span>' : trlBar(b.trl)) + '</td>'; }
    function msCell(b) { return '<td' + MD + '>' + (b.unresolved ? '—' : 'M' + b.ms + ' / 8') + '</td>'; }

    var thead, body, cols;
    if (type === 'student') {
      cols = 8;
      thead = '<tr><th class="w-1">Rank</th><th>Student</th><th' + XL + '>Mentor</th><th' + MD_END + '>Review 1</th><th' + MD_END + '>Review 2</th><th' + MD + '>TRL</th><th' + MD + '>Milestone</th><th class="text-end">Score</th></tr>';
      body = visible.map(function (r) {
        // The signed-in student's own row (22CS041) is highlighted.
        var s = r.s, mine = isStudent && s.roll === '22CS041';
        return '<tr' + (mine ? ' class="table-active" aria-current="true"' : '') + '>' + rankCell(r.rank) +
          '<td><div>' + s.name + (mine ? ' <span class="badge bg-blue-lt">You</span>' : '') + '</div><div class="small text-secondary">' + s.roll + ' · Batch ' + s.batch.no + ' · Sec ' + s.section + '</div></td>' +
          '<td' + XL + '>' + s.batch.mentor + '</td>' +
          '<td' + MD_END + '>' + score(s, 'r1').total + '</td><td' + MD_END + '>' + score(s, 'r2').total + '</td>' +
          trlCell(s.batch) + msCell(s.batch) +
          '<td class="text-end fw-bold">' + r.score + '</td></tr>';
      }).join('');
    } else {
      cols = 7;
      thead = '<tr><th class="w-1">Rank</th><th>Batch</th><th' + XL + '>Mentor</th><th' + MD_END + '>Students</th><th' + MD + '>TRL</th><th' + MD + '>Milestone</th><th class="text-end">Score</th></tr>';
      body = visible.map(function (r) {
        var b = r.b;
        return '<tr>' + rankCell(r.rank) +
          '<td><div>Batch ' + b.no + ' · Sec ' + b.section + '</div><div class="small text-secondary">' + b.problem + '</div></td>' +
          '<td' + XL + '>' + b.mentor + '</td><td' + MD_END + '>' + b.members.length + '</td>' +
          trlCell(b) + msCell(b) +
          '<td class="text-end fw-bold">' + r.score + '</td></tr>';
      }).join('');
    }
    $('rk-table').querySelector('thead').innerHTML = thead;
    $('rk-table').querySelector('tbody').innerHTML = body || '<tr><td colspan="' + cols + '" class="text-center text-secondary py-4">No matching records</td></tr>';
    $('rk-title').textContent = (type === 'student' ? 'Student' : 'Batch') + ' ranking · ' + stageName;
    var noun = type === 'student' ? 'students' : 'Batches';
    var total = (type === 'student' ? students.length : batches.length) + (type === 'student' ? 50 : 12);
    $('rk-count').textContent = visible.length + ' shown · ' + rows.length + ' of ' + total + ' ' + noun +
      ' ranked (CSE I, II, III released; ECE pending).';
    APM.styleStatuses($('rk-table'));
  }

  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('input[name="rk-type"], input[name="rk-stage"], #rk-section').forEach(function (el) { el.addEventListener('change', render); });
    $('rk-search').addEventListener('input', render);
    render();
  });
})();
