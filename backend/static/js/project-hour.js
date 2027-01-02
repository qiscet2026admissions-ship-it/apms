// The Project Hour form, filled from the Batch's work. rows.js adds a row for the next to-do. Ticking a to-do or
// answering a question moves its line between the boxes at once. When the Mentor comes back to the page, work that
// arrived meanwhile joins it and what they typed stays. The server does the same for a form sent without this script.
(function () {
  'use strict';
  const NONE = 'None';
  const split = (text) => text.split('\n').filter((line) => line.trim());

  document.querySelectorAll('[data-hour-form]').forEach((form) => {
    const find = (selector) => form.querySelector(selector);
    const all = (selector) => [...form.querySelectorAll(selector)];
    const [completed, pending, issues] = ['work_completed', 'pending_work', 'issues_blockers'].map((name) => find('textarea[name=' + name + ']'));
    find('[name=moved]').value = '1';

    // ---------------------------------------------------------------------------------------------- lines in the boxes
    const write = (box, lines) => { box.value = (lines.length ? lines : [NONE]).join('\n'); };
    const take = (box, line) => {
      const lines = split(box.value);
      const at = lines.indexOf(line);
      if (at < 0) return;
      lines.splice(at, 1);
      write(box, lines);
    };
    const put = (box, line) => {  // back where it stood, or at the end
      const lines = split(box.value).filter((other) => other !== NONE);
      if (lines.includes(line)) return;
      const order = split(box.defaultValue);
      const place = order.indexOf(line);
      const next = place < 0 ? -1 : lines.findIndex((other) => order.indexOf(other) > place);
      lines.splice(next < 0 ? lines.length : next, 0, line);
      write(box, lines);
    };

    // ---------------------------------------------------------------------------------------------- open to-dos
    const ticks = new WeakMap();  // what each row's ticks have already done to the boxes
    const returns = new WeakMap();
    const state = (row) => row.querySelector('.task-actions input:checked')?.name || '';
    function attendance() {
      const count = find('[data-present-count]');
      if (!count) return;
      const present = all('[name=present]:checked').length;
      const total = all('[name=present]').length;
      count.textContent = present + ' of ' + total + ' present';
      const link = find('[data-attendance-link]');
      if (link) link.textContent = present + '/' + total + ' present';
    }
    attendance();
    function correction(row) {
      const reason = row.querySelector('[name^="feedback-"]');
      if (!reason) return;
      reason.required = state(row) === 'return';
      const parts = row.querySelectorAll('[name^="revise-"]');
      if (parts.length) parts[0].required = reason.required && ![...parts].some(part => part.checked);
    }
    function updateFeedback(row) {
      const words = row.querySelector('textarea').value.trim().replace(/\s+/g, ' ');
      const updated = row.dataset.done + ' (needs changes' + (words ? ': ' + words : '') + ')';
      const lines = split(pending.value);
      const index = lines.indexOf(returns.get(row) || row.dataset.line);
      if (index !== -1) {
        lines[index] = updated;
        write(pending, lines);
      }
      returns.set(row, updated);
    }
    function settle(row) {
      const before = ticks.get(row) || '';
      const now = state(row);
      correction(row);
      if (now === before) return;
      if (before === 'finish') take(completed, row.dataset.done);
      if (!before || before === 'return') take(pending, returns.get(row) || row.dataset.line);
      returns.delete(row);
      if (now === 'finish') put(completed, row.dataset.done);
      if (!now || now === 'return') put(pending, row.dataset.line);
      if (now === 'return') updateFeedback(row);
      ticks.set(row, now);
    }
    const openRows = () => all('[data-hour-open] [data-task]');
    function nextTask() {
      all('.hw-next [data-row]').forEach(row => {
        row.querySelector('select').required = !!row.querySelector('textarea').value.trim();
      });
      if (form.dataset.hourForm !== 'new') return;
      const tasks = all('.hw-next [data-row] textarea');
      const present = !find('[name=present]') || find('[name=present]:checked');
      const carry = openRows().some(row => !['finish', 'drop'].includes(state(row)));
      const needed = present && !carry && !find('[name=next_action]')?.value.trim();
      const hint = needed ? 'Required' : 'Optional';
      const label = find('[data-next-hint]');
      if (label.textContent !== hint) label.textContent = hint;
      // A pasted list can fill several rows. Any one of them satisfies the requirement.
      const empty = tasks.every(task => !task.value.trim());
      tasks.forEach((task, index) => { task.required = !!needed && empty && index === 0; });
    }
    nextTask();
    openRows().forEach((row) => {
      ticks.set(row, state(row));
      correction(row);
      if (state(row) === 'return') updateFeedback(row);
    });
    form.addEventListener('change', (e) => {
      if (e.target.name === 'present') { attendance(); nextTask(); }
      if (e.target.matches('[name^="revise-"]')) correction(e.target.closest('[data-task]'));
      if (!e.target.matches('.task-actions input[type=checkbox]')) return;
      const row = e.target.closest('[data-task]');
      row.querySelectorAll('.task-actions input[type=checkbox]').forEach((input) => {
        if (input !== e.target) input.checked = false;
      });
      const options = row.querySelector('.task-options');
      if (options && e.target.name !== 'drop') options.open = false;
      settle(row);
      nextTask();
    });
    form.addEventListener('invalid', (e) => {
      const report = e.target.closest('.hw-report');
      if (report) report.open = true;
    }, true);

    // ---------------------------------------------------------------------------------------------- answers
    const answers = () => all('[name^="answer-"]');
    const lineOf = (answer) => answer.closest('[data-line]').dataset.line;
    form.addEventListener('input', (e) => {
      if (e.target.matches('.hw-next textarea')) nextTask();
      if (e.target.matches('[name^="feedback-"]')) updateFeedback(e.target.closest('[data-task]'));
      if (e.target.matches('[name^="answer-"]')) (e.target.value.trim() ? take : put)(issues, lineOf(e.target));
    });

    // ---------------------------------------------------------------------------------------------- the form as a whole
    let typed = false;
    form.addEventListener('input', () => { typed = true; });
    form.addEventListener('submit', () => { typed = false; });
    window.addEventListener('beforeunload', (e) => { if (typed) { e.preventDefault(); e.returnValue = ''; } });
    form.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); form.requestSubmit(); }
    });

    // Work that came in while the page was open. Ticks and answers are taken back, the boxes follow the server's new
    // lines, and then what still applies is done again.
    function join(fresh) {
      const work = [find('[data-hour-work]'), fresh.querySelector('[data-hour-work]')];
      if (!work[1] || work[0].outerHTML === work[1].outerHTML) return;
      const active = document.activeElement;
      const at = work[0].contains(active) && active.name ? [active.name, active.selectionStart, active.selectionEnd] : null;
      const ticked = openRows().filter(state).map((row) => ({
        action: state(row), task: row.dataset.task,
        version: row.querySelector('[name^="version-"]')?.value,
        feedback: row.querySelector('textarea')?.value,
        revise: [...row.querySelectorAll('[name^="revise-"]:checked')].map(input => input.value),
      }));
      const absent = all('[name=present]:not(:checked)').map((input) => input.value);
      const written = answers().filter((answer) => answer.value.trim()).map((answer) => [answer.name, answer.value]);
      openRows().forEach((row) => {
        row.querySelectorAll('input').forEach((input) => { input.checked = false; });
        settle(row);
      });
      written.forEach(([name]) => put(issues, lineOf(find('[name="' + name + '"]'))));
      [completed, pending, issues].forEach((box) => {
        const next = fresh.querySelector('[name=' + box.name + ']').defaultValue;
        if (box.value === box.defaultValue) {
          box.value = next;
        } else {
          const was = split(box.defaultValue);
          const now = split(next);
          was.filter((line) => !now.includes(line)).forEach((line) => take(box, line));
          now.filter((line) => line !== NONE && !was.includes(line)).forEach((line) => put(box, line));
        }
        box.defaultValue = next;
      });
      const folds = all('[data-hour-fold][open]').map(fold => fold.dataset.hourFold);
      work[0].replaceWith(document.importNode(work[1], true));
      all('[data-hour-fold]').forEach(fold => {
        if (folds.includes(fold.dataset.hourFold)) fold.open = true;
      });
      if (window.foldLongText) window.foldLongText(form);
      absent.forEach((value) => {
        const input = find('[name=present][value="' + value + '"]');
        if (input) input.checked = false;
      });
      attendance();
      ticked.forEach(({action, task, version, feedback, revise}) => {
        const row = find('[data-task="' + task + '"]');
        if (!row || row.querySelector('[name^="version-"]')?.value !== version) return;
        const input = row.querySelector('[name="' + action + '"]');
        if (!input) return;
        input.checked = true;
        if (action === 'drop') input.closest('details').open = true;
        if (feedback) row.querySelector('textarea').value = feedback;
        row.querySelectorAll('[name^="revise-"]').forEach(part => { part.checked = revise.includes(part.value); });
        settle(row);
      });
      nextTask();
      written.forEach(([name, value]) => {
        const answer = find('[name="' + name + '"]');
        if (answer) { answer.value = value; take(issues, lineOf(answer)); }
      });
      const back = at && find('[name="' + at[0] + '"]');
      if (back && back.matches('textarea')) { back.focus({ preventScroll: true }); back.setSelectionRange(at[1], at[2]); }
    }
    if (form.dataset.hourForm !== 'new') return;
    let left = 0;
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'hidden') { left = Date.now(); return; }
      if (Date.now() - left < 3000) return;
      fetch(window.location.href, { credentials: 'same-origin' })
        .then((response) => (response.ok ? response.text() : ''))
        .then((html) => {
          const fresh = new DOMParser().parseFromString(html, 'text/html').querySelector('[data-hour-form="new"]');
          const batch = (one) => (one.querySelector('[name=project]') || {}).value;
          if (fresh && batch(fresh) === batch(form)) join(fresh);
        })
        .catch(() => { /* offline: the page stays as it is */ });
    });
  });
})();
