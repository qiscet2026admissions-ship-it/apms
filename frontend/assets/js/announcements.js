/*
 * Announcements card for dashboards.
 *
 * Any element with [data-announcements] is filled with the announcements
 * addressed to the current role, newest first. The same notices appear in
 * full on announcements.html (keep the two in step).
 */
(function () {
  'use strict';

  var ALL = ['admin', 'head', 'mentor', 'reviewer', 'student'];

  var ANNOUNCEMENTS = [
    { id: 'ann-eval-deadline', title: 'Review 2 marks due 18 Oct', date: '10 Oct', isNew: true,
      to: 'Mentors and Reviewers', roles: ['head', 'mentor', 'reviewer'],
      body: 'Submit Review 2 marks for every assigned batch by 18 Oct, 17:00.' },
    { id: 'ann-review2', title: 'Review 2 sessions scheduled', date: '07 Oct', isNew: true,
      to: 'IV Year (all Branches)', roles: ['head', 'mentor', 'reviewer', 'student'],
      body: 'Review 2 runs 14–16 October. Upload slides and the design document before your session.' },
    { id: 'ann-lab-hours', title: 'Project lab timings extended', date: '28 Sep', isNew: false,
      to: 'All users', roles: ALL,
      body: 'Labs 3 and 4 are open until 19:00 on weekdays for project work.' }
  ];

  function item(a) {
    return '<a href="announcements.html#' + a.id + '" class="list-group-item list-group-item-action">' +
      '<div class="d-flex align-items-start justify-content-between gap-2">' +
      '<strong>' + a.title + '</strong>' +
      (a.isNew ? '<span class="badge bg-blue-lt flex-none">New</span>' : '') + '</div>' +
      '<div class="text-secondary">' + a.date + ' · To: ' + a.to + '</div>' +
      '<div class="mt-1">' + a.body + '</div></a>';
  }

  function render() {
    var role = window.APM ? window.APM.role() : 'student';
    var mine = ANNOUNCEMENTS.filter(function (a) { return a.roles.indexOf(role) !== -1; });
    document.querySelectorAll('[data-announcements]').forEach(function (el) {
      el.innerHTML = mine.length
        ? mine.map(item).join('')
        : '<div class="list-group-item text-secondary">No announcements for you yet.</div>';
    });
  }

  // Runs after app.js has built the shell and settled the role.
  document.addEventListener('DOMContentLoaded', render);
})();
