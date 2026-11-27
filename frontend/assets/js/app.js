/*
 * Academic Project Management System — UI prototype shell.
 *
 * Each page contains only its own <div class="page-wrapper"> content.
 * This script injects the shared sidebar and header, applies
 * role-based visibility (data-roles="..."), and styles status badges.
 *
 * Roles: admin | head | mentor | reviewer | student
 * Role-specific pages set <body data-role="head">; shared pages set
 * data-role="shared" and use the role last selected in the switcher.
 */
(function () {
  'use strict';

  var CONTEXT = {
    academicYear: '2026–27',
    semester: 'Semester I',
    year: 'IV Year',
    branch: 'CSE',
    section: 'II'
  };

  var USERS = {
    admin:    { name: 'Admin Office',  roles: 'Admin',             initials: 'AO', home: 'admin-dashboard.html' },
    head:     { name: 'Dr. S. Rao',    roles: 'Head of Projects',  initials: 'SR', home: 'head-dashboard.html' },
    mentor:   { name: 'Dr. A. Kumar',  roles: 'Mentor | Reviewer', initials: 'AK', home: 'faculty-dashboard.html' },
    reviewer: { name: 'Dr. A. Kumar',  roles: 'Mentor | Reviewer', initials: 'AK', home: 'faculty-dashboard.html#reviewer' },
    student:  { name: 'Priya N',       roles: 'Student · 22CS041', initials: 'PN', home: 'student-dashboard.html' }
  };

  // Navigation per role (Interface Design Model §54).
  var NAV = {
    admin: [
      { label: 'Dashboard', icon: 'layout-dashboard', href: 'admin-dashboard.html' },
      { label: 'Users', icon: 'users', href: 'users.html' },
      { label: 'Academic Master Data', icon: 'building', href: 'master-data.html' },
      { label: 'Promote Students', icon: 'arrow-right', href: 'promotion.html' },
      { label: 'Academic Years', icon: 'calendar-event', href: 'academic-years.html' },
      { label: 'Reports', icon: 'file-report', href: 'reports.html' },
      { label: 'Audit Log', icon: 'history', href: 'audit.html' }
    ],
    head: [
      { label: 'Dashboard', icon: 'layout-dashboard', href: 'head-dashboard.html' },
      { label: 'Academic Year', icon: 'calendar-event', href: 'academic-years.html' },
      { label: 'Semester Setup', icon: 'settings', href: 'semester-setup.html' },
      { label: 'Mentors', icon: 'user-check', href: 'mentor-assignment.html' },
      { label: 'Batches', icon: 'users-group', href: 'batch-formation.html' },
      { label: 'Projects', icon: 'folders', href: 'batch.html' },
      { label: 'Reviews', icon: 'presentation', children: [
        { label: 'Reviews & Sessions', href: 'reviews.html' },
        { label: 'Rubrics', href: 'rubric-builder.html' },
        { label: 'Reviewers', href: 'reviewer-assignment.html' },
        { label: 'Results', href: 'result-release.html' }
      ] },
      { label: 'Issues', icon: 'alert-triangle', href: 'issues.html' },
      { label: 'Rankings', icon: 'trophy', href: 'rankings.html' },
      { label: 'Reports', icon: 'file-report', href: 'reports.html' },
      { label: 'Announcements', icon: 'speakerphone', href: 'announcements.html' }
    ],
    mentor: [
      { label: 'Dashboard', icon: 'layout-dashboard', href: 'faculty-dashboard.html' },
      { label: 'Form Batches', icon: 'users-group', href: 'batch-formation.html' },
      { label: 'My Batches', icon: 'folders', href: 'batch.html' },
      { label: 'Reviews', icon: 'presentation', href: 'reviews.html' },
      { label: 'Evaluations', icon: 'clipboard-check', href: 'evaluation.html' },
      { label: 'Issues', icon: 'alert-triangle', href: 'issues.html' },
      { label: 'Rankings', icon: 'trophy', href: 'rankings.html' }
    ],
    reviewer: [
      { label: 'Dashboard', icon: 'layout-dashboard', href: 'faculty-dashboard.html#reviewer' },
      { label: 'Assigned Reviews', icon: 'presentation', href: 'reviews.html' },
      { label: 'Assigned Batches', icon: 'folders', href: 'batch.html' },
      { label: 'Evaluations', icon: 'clipboard-check', href: 'evaluation.html' },
      { label: 'Issues', icon: 'alert-triangle', href: 'issues.html' },
      { label: 'Rankings', icon: 'trophy', href: 'rankings.html' }
    ],
    student: [
      { label: 'Dashboard', icon: 'layout-dashboard', href: 'student-dashboard.html' },
      { label: 'My Project', icon: 'folders', href: 'batch.html#overview' },
      { label: 'Milestones', icon: 'list-details', href: 'batch.html#milestones' },
      { label: 'Progress', icon: 'progress', href: 'batch.html#progress' },
      { label: 'Reviews', icon: 'presentation', href: 'batch.html#reviews' },
      { label: 'Results', icon: 'file-certificate', href: 'batch.html#results' },
      { label: 'Rankings', icon: 'trophy', href: 'rankings.html' },
      { label: 'Discussion', icon: 'message-circle', href: 'batch.html#discussion' },
      { label: 'Final Submission', icon: 'upload', href: 'batch.html#final' }
    ]
  };

  // Status → Tabler badge colour (Interface Design Model §8).
  // Text is always shown alongside colour.
  var STATUS_COLOURS = {
    'active': 'green', 'approved': 'green', 'completed': 'green', 'released': 'green',
    'resolved': 'green', 'submitted': 'green', 'confirmed': 'green', 'ready': 'green',
    'present': 'green', 'complete': 'green',
    'pending': 'yellow', 'draft': 'secondary', 'configuration': 'secondary',
    'resubmitted': 'blue', 'scheduled': 'blue', 'current': 'blue', 'in progress': 'blue',
    'overdue': 'red', 'unresolved': 'red', 'blocked': 'red',
    'late': 'orange', 'returned': 'orange', 'reopened': 'orange',
    'locked': 'dark', 'read only': 'dark', 'archived': 'dark',
    'cancelled': 'secondary', 'inactive': 'secondary', 'not open': 'secondary', 'detained': 'orange',
    'discontinued': 'secondary', 'passed out': 'secondary', 'ab': 'purple'
  };

  function storage(key, value) {
    try {
      if (value === undefined) return window.localStorage.getItem(key);
      window.localStorage.setItem(key, value);
    } catch (e) { /* storage unavailable — fall back to defaults */ }
    return null;
  }

  function currentRole() {
    var fixed = document.body.getAttribute('data-role');
    var params = new URLSearchParams(location.search);
    var r = params.get('as') || storage('apm.role');
    // A page may allow several roles (e.g. "mentor|reviewer"); keep the
    // stored role when it is one of them, otherwise use the first.
    if (fixed && fixed.indexOf('|') !== -1) {
      var allowed = fixed.split('|');
      r = allowed.indexOf(r) !== -1 ? r : allowed[0];
      storage('apm.role', r);
      return r;
    }
    if (fixed && fixed !== 'shared') {
      storage('apm.role', fixed);
      return fixed;
    }
    return NAV[r] ? r : 'mentor';
  }

  function currentFile() {
    var f = location.pathname.split('/').pop() || 'index.html';
    return f;
  }

  function isActive(href) {
    var parts = href.split('#');
    if (parts[0] !== currentFile()) return false;
    if (!parts[1]) return true;
    return (location.hash || '#overview') === '#' + parts[1];
  }

  function inNav(role, file) {
    return NAV[role].some(function (item) {
      return (item.children || [item]).some(function (c) { return c.href.split('#')[0] === file; });
    });
  }

  function navItem(item) {
    if (item.children) {
      var open = item.children.some(function (c) { return isActive(c.href); });
      return '<li class="nav-item dropdown' + (open ? ' active' : '') + '">' +
        '<a class="nav-link dropdown-toggle' + (open ? ' show' : '') + '" href="#" data-bs-toggle="dropdown" data-bs-auto-close="false" role="button" aria-expanded="' + open + '">' +
        '<span class="nav-link-icon d-md-none d-lg-inline-block"><i class="ti ti-' + item.icon + '"></i></span>' +
        '<span class="nav-link-title">' + item.label + '</span></a>' +
        '<div class="dropdown-menu' + (open ? ' show' : '') + '">' +
        item.children.map(function (c) {
          return '<a class="dropdown-item' + (isActive(c.href) ? ' active' : '') + '" href="' + c.href + '">' + c.label + '</a>';
        }).join('') + '</div></li>';
    }
    return '<li class="nav-item' + (isActive(item.href) ? ' active' : '') + '">' +
      '<a class="nav-link" href="' + item.href + '">' +
      '<span class="nav-link-icon d-md-none d-lg-inline-block"><i class="ti ti-' + item.icon + '"></i></span>' +
      '<span class="nav-link-title">' + item.label + '</span></a></li>';
  }

  function sidebar(role) {
    return '<aside class="navbar navbar-vertical navbar-expand-lg" data-bs-theme="dark">' +
      '<div class="container-fluid">' +
      '<button class="navbar-toggler" type="button" data-bs-toggle="collapse" data-bs-target="#sidebar-menu" aria-controls="sidebar-menu" aria-expanded="false" aria-label="Toggle navigation"><span class="navbar-toggler-icon"></span></button>' +
      '<div class="navbar-brand navbar-brand-autodark">' +
      '<a href="' + USERS[role].home + '" class="d-flex align-items-center gap-2 text-reset text-decoration-none">' +
      '<span class="avatar avatar-sm bg-primary text-white"><i class="ti ti-school"></i></span>' +
      '<span class="fs-4 fw-bold">APMS</span></a></div>' +
      '<div class="navbar-nav flex-row d-lg-none">' + notificationButton() + '</div>' +
      '<nav class="collapse navbar-collapse" id="sidebar-menu" aria-label="Main navigation">' +
      '<ul class="navbar-nav pt-lg-3">' + NAV[role].map(navItem).join('') +
      '<li class="nav-item mt-lg-auto"><a class="nav-link" href="login.html"><span class="nav-link-icon d-md-none d-lg-inline-block"><i class="ti ti-logout"></i></span><span class="nav-link-title">Logout</span></a></li>' +
      '</ul></nav></div></aside>';
  }

  function notificationButton() {
    return '<div class="nav-item"><a href="notifications.html" class="nav-link px-2 position-relative" title="Notifications" aria-label="Notifications, 3 unread">' +
      '<i class="ti ti-bell fs-2"></i><span class="badge bg-primary text-white badge-notification badge-pill" aria-hidden="true">3</span></a></div>';
  }

  // A page lists the context dimensions it is scoped by in
  // <body data-context="academicYear semester year">; dimensions the page
  // filters for itself (e.g. Section on Rankings) are left out so the header
  // and the page never disagree. Without the attribute all dimensions show.
  function contextKeys() {
    var attr = document.body.getAttribute('data-context');
    var all = ['academicYear', 'semester', 'year', 'branch', 'section', 'batch'];
    return attr === null ? all : attr.split(/\s+/).filter(Boolean);
  }

  function contextBar(role) {
    var c = CONTEXT, keys = contextKeys();
    var has = function (k) { return keys.indexOf(k) !== -1; };
    if (!keys.length) return '';
    if (role === 'head' || role === 'admin') {
      return '<form class="context-bar d-flex flex-wrap flex-xl-nowrap gap-2 align-items-center" onsubmit="return false" aria-label="Academic context">' +
        (has('academicYear') ? select('Academic year', ['2026–27', '2025–26 (Archived)'], c.academicYear) : '') +
        (has('semester') ? select('Semester', ['Semester I', 'Semester II'], c.semester) : '') +
        (has('year') ? select('Year', ['All Years', 'III Year', 'IV Year'], c.year) : '') +
        (has('branch') ? select('Branch', ['All Branches', 'CSE', 'ECE', 'MECH'], c.branch) : '') +
        (has('section') ? select('Section', ['All Sections', 'I', 'II', 'III'], c.section, 'Section ') : '') +
        '</form>';
    }
    var parts = [];
    if (has('academicYear')) parts.push(c.academicYear);
    if (has('semester')) parts.push(c.semester);
    if (has('year')) parts.push(c.year);
    if (has('branch')) parts.push(c.branch);
    if (has('section')) parts.push('Section ' + c.section);
    if (role === 'student' && has('batch')) parts.push('Batch 4');
    return '<div class="text-secondary"><i class="ti ti-calendar-event me-1"></i>' + parts.join(' <span class="mx-1" aria-hidden="true">|</span> ') + '</div>';
  }

  function select(label, options, selected, prefix) {
    return '<select class="form-select form-select-sm w-auto context-select" aria-label="' + label + '">' + options.map(function (o) {
      return '<option' + (o === selected ? ' selected' : '') + '>' + (prefix && o.indexOf('All') !== 0 ? prefix + o : o) + '</option>';
    }).join('') + '</select>';
  }

  function header(role) {
    var u = USERS[role];
    var roleOptions = [['admin', 'Admin'], ['head', 'Head'], ['mentor', 'Mentor'], ['reviewer', 'Reviewer'], ['student', 'Student']];
    return '<header class="navbar navbar-expand-md d-print-none">' +
      '<div class="container-xl">' +
      '<div class="me-auto py-1">' + contextBar(role) + '</div>' +
      '<div class="navbar-nav flex-row order-md-last align-items-center gap-1">' +
      '<div class="nav-item d-none d-md-flex me-2">' +
      '<select class="form-select form-select-sm" id="role-switcher" title="Switch role" aria-label="Preview as role">' +
      roleOptions.map(function (o) {
        return '<option value="' + o[0] + '"' + (o[0] === role ? ' selected' : '') + '>Preview: ' + o[1] + '</option>';
      }).join('') + '</select></div>' +
      '<div class="nav-item d-none d-lg-flex"><a href="announcements.html" class="nav-link px-2" title="Announcements" aria-label="Announcements, new"><i class="ti ti-speakerphone fs-2"></i><span class="badge bg-blue badge-notification badge-blink"></span></a></div>' +
      '<div class="d-none d-lg-flex">' + notificationButton() + '</div>' +
      '<div class="nav-item dropdown">' +
      '<a href="#" class="nav-link d-flex lh-1 text-reset p-0 ms-2" data-bs-toggle="dropdown" aria-label="Open user menu">' +
      '<span class="avatar avatar-sm">' + u.initials + '</span>' +
      '<div class="d-none d-xxl-block ps-2"><div>' + u.name + '</div><div class="mt-1 small text-secondary">' + u.roles + '</div></div></a>' +
      '<div class="dropdown-menu dropdown-menu-end dropdown-menu-arrow">' +
      '<a href="profile.html" class="dropdown-item"><i class="ti ti-user-circle me-2"></i>Profile</a>' +
      '<a href="change-password.html" class="dropdown-item"><i class="ti ti-key me-2"></i>Change password</a>' +
      '<div class="dropdown-divider"></div>' +
      '<a href="login.html" class="dropdown-item"><i class="ti ti-logout me-2"></i>Logout</a>' +
      '</div></div></div></div></header>';
  }

  function applyRoleVisibility(role) {
    document.querySelectorAll('[data-roles]').forEach(function (el) {
      var allowed = el.getAttribute('data-roles').split(/[\s,]+/);
      if (allowed.indexOf(role) === -1) el.remove();
    });
  }

  function styleStatuses(root) {
    (root || document).querySelectorAll('.status').forEach(function (el) {
      var key = el.textContent.trim().toLowerCase();
      var colour = STATUS_COLOURS[key] || 'secondary';
      el.className = 'status badge bg-' + colour + '-lt';
    });
  }

  // Activate the tab matching location.hash (e.g. batch.html#milestones).
  function activateHashTab() {
    if (!location.hash) return;
    var trigger = document.querySelector('[data-bs-toggle="tab"][href="' + location.hash + '"]');
    // Tabler's bundle exposes Bootstrap as window.tabler, not window.bootstrap.
    var bs = window.bootstrap || window.tabler;
    if (trigger && bs && bs.Tab) bs.Tab.getOrCreateInstance(trigger).show();
    // Tab strips scroll sideways on phones; bring the opened tab into view.
    if (trigger) trigger.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }

  // Icon-font glyphs are decorative; labels carry the meaning.
  function hideIconGlyphs() {
    document.querySelectorAll('i.ti').forEach(function (i) { i.setAttribute('aria-hidden', 'true'); });
  }

  // Tables marked .table-stack become label/value rows on phones; each cell
  // takes its label from the matching column header.
  function stackTables() {
    document.querySelectorAll('table.table-stack, table.table-stack-lg').forEach(function (table) {
      var labels = Array.prototype.map.call(table.querySelectorAll('thead th'), function (th) {
        return th.textContent.trim();
      });
      table.querySelectorAll('tbody tr').forEach(function (tr) {
        Array.prototype.forEach.call(tr.children, function (td, i) {
          if (labels[i]) td.setAttribute('data-label', labels[i]);
        });
      });
    });
  }

  function bindSwitcher() {
    var switcher = document.getElementById('role-switcher');
    if (switcher) switcher.addEventListener('change', function () {
      var r = switcher.value;
      storage('apm.role', r);
      // Same page, different tab (Mentor ↔ Reviewer): switch in place.
      var home = USERS[r].home.split('#');
      if (home[0] === currentFile() && document.querySelector('[data-bs-toggle="tab"][href="#' + (home[1] || '') + '"], [data-bs-toggle="tab"][href="#' + r + '"]')) {
        history.replaceState(null, '', '#' + (home[1] || r));
        activateHashTab();
        setRole(r);
        return;
      }
      var stay = document.body.getAttribute('data-role') === 'shared' &&
        currentFile() !== 'faculty-dashboard.html' && inNav(r, currentFile());
      location.href = stay ? currentFile() + location.hash : USERS[r].home;
    });
  }

  // Switch role in place (e.g. Mentor ↔ Reviewer tabs) and redraw the shell.
  function setRole(role) {
    if (!NAV[role]) return;
    storage('apm.role', role);
    document.documentElement.setAttribute('data-apm-role', role);
    var aside = document.querySelector('.page > aside.navbar-vertical');
    var head = document.querySelector('.page-wrapper > header.navbar');
    if (aside) aside.outerHTML = sidebar(role);
    if (head) head.outerHTML = header(role);
    hideIconGlyphs();
    bindSwitcher();
  }

  function init() {
    var role = currentRole();
    document.documentElement.setAttribute('data-apm-role', role);
    var wrapper = document.querySelector('.page-wrapper');
    if (wrapper) {
      var page = document.createElement('div');
      page.className = 'page';
      wrapper.parentNode.insertBefore(page, wrapper);
      // Tabler 1.6 hides the vertical sidebar when a horizontal navbar is a
      // direct child of .page, so the header lives inside .page-wrapper.
      page.insertAdjacentHTML('beforeend', sidebar(role));
      page.appendChild(wrapper);
      // Page content becomes the <main> landmark, after the shared header.
      var main = document.createElement('main');
      main.id = 'main-content';
      main.tabIndex = -1;
      while (wrapper.firstChild) main.appendChild(wrapper.firstChild);
      wrapper.appendChild(main);
      wrapper.insertAdjacentHTML('afterbegin', header(role));
      document.body.insertAdjacentHTML('afterbegin',
        '<a class="visually-hidden-focusable skip-link" href="#main-content">Skip to content</a>');
    }
    hideIconGlyphs();
    applyRoleVisibility(role);
    styleStatuses();
    stackTables();
    activateHashTab();
    bindSwitcher();

    window.addEventListener('hashchange', function () {
      activateHashTab();
      document.querySelectorAll('aside .nav-item').forEach(function (li) {
        var a = li.querySelector('a.nav-link');
        if (a && a.getAttribute('href')) li.classList.toggle('active', isActive(a.getAttribute('href')));
      });
    });
    document.querySelectorAll('[data-bs-toggle="tab"]').forEach(function (t) {
      t.addEventListener('shown.bs.tab', function () { history.replaceState(null, '', t.getAttribute('href')); });
    });
  }

  window.APM = { styleStatuses: styleStatuses, role: currentRole, setRole: setRole, context: CONTEXT };
  document.addEventListener('DOMContentLoaded', init);
})();
