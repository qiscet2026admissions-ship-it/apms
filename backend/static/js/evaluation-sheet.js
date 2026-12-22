(function () {
  const evidence = document.getElementById('eval-evidence');
  const evidencePanel = evidence.querySelector('.eval-evidence-panel');
  const pin = evidence.querySelector('[data-pin-evidence]');
  const pinKey = evidence.dataset.pinKey;

  function pinEvidence(pinned) {
    pin.setAttribute('aria-pressed', String(pinned));
    try {
      if (pinned) sessionStorage.setItem(pinKey, '1');
      else sessionStorage.removeItem(pinKey);
    } catch (error) {
      // The panel can still be opened when browser storage is unavailable.
    }
  }

  try {
    if (sessionStorage.getItem(pinKey) === '1') {
      evidence.open = true;
      pin.setAttribute('aria-pressed', 'true');
    }
  } catch (error) {
    // Storage is only needed to keep the panel open on the next page.
  }
  pin.hidden = false;
  pin.addEventListener('click', () => pinEvidence(pin.getAttribute('aria-pressed') !== 'true'));

  const remarks = [...evidence.querySelectorAll('.eval-remark')].map(remark => ({
    remark, text: remark.querySelector('.eval-remark-text'), toggle: remark.querySelector('details'),
  }));
  function fitRemarks() {
    if (!evidence.open) return;
    remarks.forEach(({remark, text, toggle}) => {
      remark.classList.toggle('is-clamped', !toggle.open);
      toggle.hidden = text.scrollHeight <= text.clientHeight + 1 && !toggle.open;
    });
  }
  remarks.forEach(({toggle}) => toggle.addEventListener('toggle', fitRemarks));
  evidence.addEventListener('toggle', () => {
    if (!evidence.open && pin.getAttribute('aria-pressed') === 'true') pinEvidence(false);
    fitRemarks();
  });
  window.addEventListener('resize', fitRemarks);
  fitRemarks();

  document.addEventListener('click', event => {
    const photo = event.target.closest('.photo-remove');
    if (photo) {
      event.preventDefault();
      document.getElementById(photo.dataset.form).requestSubmit();
    }
    const evidenceLink = event.target.closest('[data-open-files]');
    if (evidenceLink) {
      const section = document.getElementById(evidenceLink.hash.slice(1));
      if (!section) return;
      event.preventDefault();
      section.open = true;
      section.querySelector('summary').focus({preventScroll: true});
      if (evidencePanel.scrollHeight > evidencePanel.clientHeight) {
        evidencePanel.scrollTop += section.getBoundingClientRect().top - evidencePanel.getBoundingClientRect().top;
      } else {
        section.scrollIntoView({block: 'nearest'});
      }
    }
  });

  const form = document.getElementById('eval-form');
  if (form.dataset.autosave !== '1') return;

  const fields = [...form.querySelectorAll('.score-input')];
  const weights = new Map([...form.querySelectorAll('[data-mark-weight]')].map(section => [
    section.dataset.section, BigInt(section.dataset.markWeight),
  ]));
  const headings = new Map([...form.querySelectorAll('[data-criterion-heading]')].map(heading => [
    heading.dataset.criterionHeading, heading,
  ]));
  const absence = [...form.querySelectorAll('.eval-ab input')];
  const studentRows = [...form.querySelectorAll('[data-row]')];
  const rowStatuses = [...form.querySelectorAll('[data-student-status]')].map(status => ({
    member: status.dataset.studentStatus,
    outstanding: status.querySelector('[data-row-outstanding]'),
    result: status.querySelector('[data-row-result]'),
    score: status.querySelector('[data-score]'),
  }));
  const meta = JSON.parse(document.getElementById('scoring').textContent);
  const precision = 10 ** meta.places;
  const numerator = BigInt(meta.scale_hundredths) * BigInt(precision);
  const denominator = BigInt(meta.weighted_max) * 100n;
  const bar = form.querySelector('.eval-completion');
  const remaining = bar.querySelector('[data-remaining]');
  const check = bar.querySelector('[data-check-marks]');
  const nextBlank = bar.querySelector('[data-next-blank]');
  const submit = bar.querySelector('[data-eval-submit]');
  const saveState = document.getElementById('autosave-state');
  const saveError = document.getElementById('autosave-error');
  const retry = bar.querySelector('[data-retry-save]');
  let blanks, invalid, lastMark, activeHeading;

  function markCount(count) {
    return `${count} mark${count === 1 ? '' : 's'}`;
  }

  function refreshMarks() {
    const registered = new Map();
    const absent = new Set(absence.filter(box => box.checked).map(box => box.dataset.member));
    blanks = [];
    invalid = [];
    for (const field of fields) {
      const {member, max, section} = field.dataset;
      const value = field.value.trim();
      const bad = field.value !== '' && (!/^\d+$/.test(value) || Number(value) > Number(max));
      field.classList.toggle('is-invalid', !field.disabled && bad);
      if (!field.disabled && bad) field.setAttribute('aria-invalid', 'true');
      else field.removeAttribute('aria-invalid');
      if (absent.has(member)) continue;

      if (!registered.has(member)) registered.set(member, {missing: 0, invalid: 0, total: 0n});
      const tally = registered.get(member);
      if (bad) {
        tally.invalid++;
        if (!field.disabled) invalid.push(field);
      } else if (value === '') {
        tally.missing++;
        if (!field.disabled) blanks.push(field);
      } else {
        tally.total += BigInt(Number(value)) * weights.get(section);
      }
    }
    const group = registered.get('g');
    for (const {member, outstanding, result, score} of rowStatuses) {
      const own = registered.get(member);
      let message = '';
      if (own?.invalid || group?.invalid) message = 'Check mark';
      else if (own?.missing) message = `${markCount(own.missing)} left`;
      else if (group?.missing) message = 'Waiting for group marks';
      else {
        const total = (own?.total ?? 0n) + (group?.total ?? 0n);
        // The rubric stores weights and scales to two places. Round the ratio half-up as the server does.
        const rounded = denominator ? (2n * total * numerator + denominator) / (2n * denominator) : 0n;
        score.textContent = String(Number(rounded) / precision);
      }
      outstanding.textContent = message;
      outstanding.classList.toggle('text-danger', message === 'Check mark');
      outstanding.hidden = !message;
      result.hidden = Boolean(message);
    }
    const summary = blanks.length ? `${markCount(blanks.length)} left` : invalid.length ? '' : 'Every mark entered';
    if (remaining.textContent !== summary) remaining.textContent = summary;
    check.textContent = `Check ${markCount(invalid.length)}`;
    check.hidden = !invalid.length;
    nextBlank.hidden = !blanks.length;
    submit.hidden = Boolean(blanks.length || invalid.length);
  }

  const viewport = window.visualViewport;
  function revealActiveField() {
    const field = document.activeElement;
    const typing = form.contains(field) && field.matches('.score-input, #remarks');
    const offset = viewport?.offsetTop ?? 0;
    const bottom = offset + (viewport?.height ?? window.innerHeight);
    const inset = typing && viewport?.scale === 1 ? Math.max(0, window.innerHeight - bottom) : 0;
    form.style.setProperty('--eval-keyboard-inset', `${inset}px`);
    if (!typing) return;
    const rect = field.getBoundingClientRect();
    const available = Math.min(bottom, bar.getBoundingClientRect().top) - 8;
    if (rect.bottom > available) window.scrollBy(0, rect.bottom - available);
    else if (rect.top < offset + 8) window.scrollBy(0, rect.top - offset - 8);
  }

  if (window.ResizeObserver) {
    new ResizeObserver(() => {
      form.style.setProperty('--eval-completion-height', `${bar.offsetHeight}px`);
      revealActiveField();
    }).observe(bar);
  }
  viewport?.addEventListener('resize', revealActiveField);

  function focusMark(field) {
    if (!field) return;
    field.focus({preventScroll: true});
    field.scrollIntoView({block: 'nearest', inline: 'nearest'});
    field.select();
  }

  function highlight(heading) {
    activeHeading?.classList.remove('is-active');
    heading?.classList.add('is-active');
    activeHeading = heading;
  }

  form.addEventListener('focusin', event => {
    const field = event.target;
    if (field.matches('.score-input')) {
      lastMark = field;
      highlight(headings.get(field.dataset.criterion));
    }
    window.requestAnimationFrame(revealActiveField);
  });
  form.addEventListener('focusout', () => {
    highlight(null);
    window.requestAnimationFrame(revealActiveField);
  });
  form.addEventListener('keydown', event => {
    const field = event.target;
    if (!field.matches('.score-input') || event.isComposing) return;
    const index = fields.indexOf(field);
    if (event.key === 'Enter') {
      event.preventDefault();
      focusMark(fields.slice(index + 1).find(mark => !mark.disabled));
    } else if (field.dataset.member !== 'g' && !event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey) {
      let candidates;
      if (event.key === 'ArrowDown') candidates = fields.slice(index + 1);
      else if (event.key === 'ArrowUp') candidates = fields.slice(0, index).reverse();
      if (!candidates) return;
      event.preventDefault();
      focusMark(candidates.find(mark => !mark.disabled && mark.dataset.criterion === field.dataset.criterion));
    }
  });
  function nextMatch(matches) {
    const from = fields.indexOf(lastMark);
    focusMark(matches.find(field => fields.indexOf(field) > from) ?? matches[0]);
  }
  check.addEventListener('click', () => nextMatch(invalid));
  nextBlank.addEventListener('click', () => nextMatch(blanks));

  let revision = 0;
  let saved = 0;
  let saving = 0;
  let inFlight, timer;
  let submitting = false;

  function saveStatus(label, problem = '') {
    if (saveState.textContent !== label) saveState.textContent = label;
    saveState.classList.toggle('text-danger', label === 'Not saved');
    saveState.classList.toggle('text-success', label === 'Draft saved');
    if (saveError.textContent !== problem) saveError.textContent = problem;
    saveError.hidden = !problem;
    retry.hidden = label !== 'Not saved' || Boolean(invalid.length);
  }

  function save() {
    if (submitting || inFlight || revision === saved || invalid.length) return inFlight;
    const snapshot = saving = revision;
    const data = new FormData(form);
    data.set('action', 'save');
    saveStatus('Saving…');
    inFlight = fetch(location.pathname, {method: 'POST', body: data, headers: {'X-Autosave': '1'}, keepalive: true})
      .then(async response => {
        if (response.redirected && /\/login\//.test(response.url)) {
          throw new Error('Your session ended. Sign in again in a new tab and retry.');
        }
        if (!(response.headers.get('Content-Type') || '').includes('json')) throw new Error('Try saving again.');
        const result = await response.json();
        if (!response.ok || !result.ok) throw new Error(result.error || 'Try saving again.');
        saved = snapshot;
        const initial = document.querySelector('[data-eval-not-started]');
        if (initial) {
          initial.hidden = true;
          document.querySelector('[data-eval-in-progress]').hidden = false;
        }
        if (revision === saved) saveStatus('Draft saved');
      })
      .catch(error => {
        if (revision === snapshot) {
          saveStatus('Not saved', error instanceof TypeError ? 'Check your connection and retry.' : error.message);
        }
      })
      .finally(() => {
        inFlight = null;
        // Finish snapshots in order within the sheet, even when typing continues during a save.
        if (revision !== snapshot && !timer) save();
      });
    return inFlight;
  }

  function queueSave() {
    revision++;
    clearTimeout(timer);
    timer = null;
    if (invalid.length) {
      saveStatus('Not saved', 'Correct the highlighted marks to save this draft.');
      return;
    }
    saveStatus('Saving…');
    timer = setTimeout(() => {
      timer = null;
      save();
    }, 800);
  }

  retry.addEventListener('click', save);
  form.addEventListener('input', event => {
    if (event.target.matches('.score-input')) refreshMarks();
    if (event.target.matches('.score-input, #remarks')) queueSave();
  });
  form.addEventListener('change', event => {
    const box = event.target;
    if (!box.matches('.eval-ab input')) return;
    const {member} = box.dataset;
    const ab = box.checked;
    absence.filter(control => control.dataset.member === member).forEach(control => { control.checked = ab; });
    for (const row of studentRows.filter(row => row.dataset.row === member)) {
      row.classList.toggle('absent', ab);
      for (const field of row.querySelectorAll('.score-input')) {
        field.disabled = ab;
        // Keep typed marks in this page while AB is checked. Disabled fields stay out of the POST.
        if (ab) {
          field.dataset.held = field.value;
          field.value = '';
        } else if (field.dataset.held !== undefined) {
          field.value = field.dataset.held;
          delete field.dataset.held;
        }
      }
    }
    refreshMarks();
    queueSave();
  });

  form.addEventListener('submit', event => {
    if (invalid.length || blanks.length) {
      event.preventDefault();
      focusMark(invalid[0] ?? blanks[0]);
      return;
    }
    if (!window.confirm('Submit this evaluation? It will be locked.')) {
      event.preventDefault();
      return;
    }
    submitting = true;
    clearTimeout(timer);
  });

  // A Batch change flushes the last edit and waits for any older request to finish.
  let changingBatch = false;
  async function followBatch(event, destination) {
    if (revision === saved || invalid.length) return;
    event.preventDefault();
    if (changingBatch) return;
    changingBatch = true;
    const wanted = revision;
    clearTimeout(timer);
    timer = null;
    const alreadySaving = saving === wanted && inFlight;
    await inFlight;
    if (!alreadySaving && wanted === revision && wanted !== saved) await save();
    if (revision === saved) window.location.assign(destination);
    changingBatch = false;
  }
  const navigation = document.querySelector('.eval-nav');
  navigation?.addEventListener('batch-jump', event => followBatch(event, event.detail));
  navigation?.addEventListener('click', event => {
    const link = event.target.closest('a');
    if (link && !event.ctrlKey && !event.altKey && !event.metaKey && !event.shiftKey) followBatch(event, link.href);
  });

  // A keepalive request can finish a debounced edit during ordinary navigation. Warn when it cannot safely do so.
  window.addEventListener('beforeunload', event => {
    if (!submitting && revision !== saved && (invalid.length || !retry.hidden || (inFlight && saving !== revision))) {
      event.preventDefault();
      event.returnValue = '';
    }
  });
  window.addEventListener('pagehide', () => {
    clearTimeout(timer);
    timer = null;
    save();
  });
  refreshMarks();
})();
