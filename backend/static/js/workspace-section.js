// A section of the Workspace. Each box saves by itself a moment after typing, so several members can write at once; a
// box that someone else saved in between keeps both texts until the Batch chooses (BR-359). Text that is not saved yet
// stays in this browser. Without this script the form has a Save button. Whoever comes back to the page, from another
// tab or with the browser's Back, gets the section anew.
(function () {
  'use strict';
  const WAIT = 1200;
  const form = document.querySelector('[data-section-form]');
  const fold = (root) => { if (window.foldLongText) window.foldLongText(root); };
  let left = 0;
  const [load] = performance.getEntriesByType('navigation');
  const onReturn = (job) => {
    if (load && load.type === 'back_forward') job();  // Back shows a page as it was loaded first
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'hidden') left = Date.now();
      else if (Date.now() - left >= 3000) job();
    });
  };

  if (!form) {
    if (!document.querySelector('[data-section-view]')) return;
    onReturn(() => fetch(window.location.href, { credentials: 'same-origin' })
      .then((response) => (response.ok && !response.redirected ? response.text() : ''))
      .then((html) => {
        const [old, came] = [document, new DOMParser().parseFromString(html, 'text/html')].map((page) => page.querySelector('[data-section-view]'));
        if (!came || old.dataset.shown === came.innerHTML) return;
        const fresh = document.importNode(came, true);
        fresh.dataset.shown = came.innerHTML;
        old.replaceWith(fresh);
        fold(fresh);
      })
      .catch(() => { /* offline: the page stays as it is */ }));
    return;
  }

  form.classList.add('wk-js');
  const clean = (text) => text.replace(/\r\n/g, '\n').trim();
  const token = () => (/(?:^|; )csrftoken=([^;]+)/.exec(document.cookie) || [])[1] || form.querySelector('[name=csrfmiddlewaretoken]').value;
  const kept = {
    get(key) { try { return JSON.parse(localStorage.getItem(form.dataset.store + key)); } catch (err) { return null; } },
    set(key, value) {
      try {
        if (value) localStorage.setItem(form.dataset.store + key, JSON.stringify(value));
        else localStorage.removeItem(form.dataset.store + key);
      } catch (err) { /* private mode */ }
    },
  };
  const grows = window.CSS && CSS.supports('field-sizing', 'content');
  function grow(field) {
    if (grows) return;
    field.style.height = 'auto';
    field.style.height = field.scrollHeight + 2 + 'px';
  }

  // ------------------------------------------------------------------------------------------------ the boxes
  const boxes = {};
  form.querySelectorAll('[data-box]').forEach((root) => {
    const field = root.querySelector('textarea');
    const box = {
      field,
      line: root.querySelector('[data-box-state]'),
      beside: root.querySelector('[data-beside]'),
      saved: clean(field.defaultValue),  // the text and the revision this page and the server agree on
      revision: root.querySelector('[name^="rev-"]').value,
    };
    const typed = kept.get(root.dataset.box);
    if (typed && clean(typed.text) !== box.saved) {
      field.value = typed.text;
      box.revision = typed.revision;
    } else if (typed) {
      kept.set(root.dataset.box, null);
    }
    boxes[root.dataset.box] = box;
    grow(field);
  });
  const dirty = () => Object.keys(boxes).filter((key) => clean(boxes[key].field.value) !== boxes[key].saved);

  function tell(key, text, state) {
    const line = boxes[key].line;
    line.textContent = text;
    line.dataset.state = state || '';
    if (state !== 'error') return;
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'wk-act';
    retry.textContent = 'Retry';
    retry.addEventListener('click', () => autosave());
    line.append(' ', retry);
  }
  function note(text, state) {  // about the files
    const line = form.querySelector('[data-work-state]');
    line.textContent = text;
    line.dataset.state = state || '';
  }

  // Put the server's section in the page. A box with text that is still being typed is left as it is, with the
  // revision that text was typed over.
  function take(body, sent = {}) {
    const saved = body.saved || {};
    Object.entries(body.boxes).forEach(([key, now]) => {
      const box = boxes[key];
      if (!box) return;
      if (key in sent) {
        box.saved = clean(sent[key]);
        box.revision = key in saved ? saved[key] : now.revision;
      }
      if (clean(box.field.value) === box.saved) {
        if (clean(now.text) !== box.saved) {
          const at = [box.field.selectionStart, box.field.selectionEnd];
          box.field.value = now.text;
          if (box.field === document.activeElement) box.field.setSelectionRange(...at);
          grow(box.field);
        }
        box.saved = clean(now.text);
        box.revision = now.revision;
        kept.set(key, null);
        tell(key, (key in sent ? 'Saved · ' : '') + now.by);
      } else {
        kept.set(key, { text: box.field.value, revision: box.revision });
      }
      if (box.shown !== now.beside) {
        box.beside.innerHTML = box.shown = now.beside;
        fold(box.beside);
      }
    });
    const files = form.querySelector('[data-section-files]');
    if (files.dataset.shown !== body.files) {
      files.innerHTML = files.dataset.shown = body.files;
    }
    const answered = document.querySelector('[data-answered]');
    if (answered && body.answered) answered.textContent = body.answered;
    return saved;
  }

  // ------------------------------------------------------------------------------------------------ sending
  const offline = () => new Error(navigator.onLine === false ? 'Not saved: you are offline.' : 'Not saved.');
  function answer(status, redirected, text) {
    let body = null;
    try { body = JSON.parse(text); } catch (err) { /* a page came back, not an answer */ }
    if (body && body.ok) return body;
    throw new Error(body ? body.error : redirected ? 'Signed out. Sign in again in another tab, then retry.' : status === 413 ? 'The files are too large to send.' : 'Not saved.');
  }
  function ask(data, keepalive = false) {
    const options = { credentials: 'same-origin', headers: { 'X-CSRFToken': token() }, keepalive };
    if (data) Object.assign(options, { method: 'POST', body: data });
    return fetch(form.dataset.saveUrl, options).then(
      (response) => response.text().then((text) => answer(response.status, response.redirected, text)),
      () => { throw offline(); },
    );
  }
  let queue = Promise.resolve();
  function next(job) {  // one request at a time, so that each save starts from the revision of the one before
    const run = queue.then(job);
    queue = run.catch(() => { /* whoever asked for it says what went wrong */ });
    return run;
  }

  let timer = 0;
  function save(leaving) {
    window.clearTimeout(timer);
    const keys = dirty();
    if (!keys.length) return Promise.resolve({});
    const data = new FormData();
    const sent = {};
    keys.forEach((key) => {
      sent[key] = boxes[key].field.value;
      data.append('text-' + key, sent[key]);
      data.append('rev-' + key, boxes[key].revision);
      tell(key, 'Saving…');
    });
    const short = new Blob(Object.values(sent)).size < 60000;  // what a browser still sends for a page that is gone
    return ask(data, !!leaving && short).then((body) => take(body, sent), (problem) => {
      keys.forEach((key) => tell(key, problem.message, 'error'));
      throw problem;
    });
  }
  const autosave = (leaving) => next(() => save(leaving)).catch(() => { /* each box says what went wrong */ });

  form.addEventListener('input', (e) => {
    const root = e.target.closest('[data-box]');
    if (!root) return;
    const box = boxes[root.dataset.box];
    grow(box.field);
    kept.set(root.dataset.box, clean(box.field.value) === box.saved ? null : { text: box.field.value, revision: box.revision });
    window.clearTimeout(timer);
    timer = window.setTimeout(() => autosave(), WAIT);
  });
  form.addEventListener('focusout', () => { if (dirty().length) autosave(); });
  form.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); autosave(); }
  });
  window.addEventListener('online', () => autosave());
  if (dirty().length) autosave();

  // Choosing between two texts, and taking a file out. What is typed goes first.
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const button = e.submitter;
    const what = button ? button.name : '';
    if (!what) { autosave(); return; }
    if (button.dataset.ask && !window.confirm(button.dataset.ask)) return;
    const key = what === 'choose' ? button.closest('[data-box]').dataset.box : '';
    next(() => save().then((saved) => {
      const data = new FormData();
      const seen = button.value.split(':');  // compared with this revision; one's own save just now moved it on
      data.append(what, key && key in saved ? [seen[0], seen[1], saved[key]].join(':') : button.value);
      return ask(data);
    }).then((body) => take(body))).then(() => {
      note('');
      (key ? boxes[key].field : form.querySelector('input[type=file]')).focus({ preventScroll: true });
    }, (problem) => {
      if (key) refresh().then(() => tell(key, problem.message, 'changed'));
      else note(problem.message, 'error');
    });
  });

  // ------------------------------------------------------------------------------------------------ files
  function upload(files) {
    const data = new FormData();
    files.forEach((file) => data.append('files', file));
    next(() => new Promise((done, fail) => {
      const request = new XMLHttpRequest();  // fetch cannot say how much of a file has gone
      request.open('POST', form.dataset.saveUrl);
      request.setRequestHeader('X-CSRFToken', token());
      request.upload.onprogress = (e) => { if (e.lengthComputable) note('Sending ' + Math.round(e.loaded / e.total * 100) + '%'); };
      request.onerror = () => fail(offline());
      request.onload = () => {
        try { done(answer(request.status, !request.responseURL.endsWith(form.dataset.saveUrl), request.responseText)); } catch (problem) { fail(problem); }
      };
      request.send(data);
    })).then((body) => { take(body); note('Saved'); }, (problem) => note(problem.message, 'error'));
  }
  form.addEventListener('work:files', (e) => upload(e.detail));  // dropped or pasted: workspace.js
  form.querySelector('input[type=file]').addEventListener('change', (e) => {
    if (e.target.files.length) upload([...e.target.files]);
    e.target.value = '';
  });

  // ------------------------------------------------------------------------------------------------ leaving, coming back
  const refresh = () => next(() => ask().then((body) => {
    if (Object.keys(body.boxes).join() === Object.keys(boxes).join()) take(body);
    else if (!dirty().length) window.location.reload();  // the questions have changed
  })).catch(() => { /* offline: the page stays as it is */ });
  onReturn(() => refresh().then(() => { if (dirty().length) autosave(); }));
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden' && dirty().length) autosave(true);
  });
  document.addEventListener('click', (e) => {  // a link saves first, so that leaving needs no question
    const link = e.target.closest('a[href]');
    if (!link || link.target || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey || !dirty().length) return;
    if (link.origin !== window.location.origin || link.href.split('#')[0] === window.location.href.split('#')[0]) return;
    e.preventDefault();
    const go = () => { window.location.href = link.href; };
    next(() => save()).then(go, go);
  });
  window.addEventListener('beforeunload', (e) => {
    if (!dirty().length) return;
    autosave(true);
    e.preventDefault();
    e.returnValue = '';
  });
})();
