// The Workspace's card and writing boxes. Forms marked [data-work-form] are sent without leaving the page and the
// server's copy of the card replaces the old one. Pasted and dragged files join the box they were meant for; a section
// ([data-work-drop]) gets them as an event. Typed text is kept in this browser until it is added, so a lost connection
// loses nothing. Without this script every form works.
(function () {
  'use strict';
  if (!document.querySelector('[data-work]')) return;

  const spoken = document.createElement('div');  // what happened, for screen readers
  spoken.className = 'visually-hidden';
  spoken.setAttribute('aria-live', 'polite');
  document.body.append(spoken);

  const storage = {
    get(key) { try { return localStorage.getItem(key) || ''; } catch (err) { return ''; } },
    set(key, text) { try { if (text) localStorage.setItem(key, text); else localStorage.removeItem(key); } catch (err) { /* private mode */ } },
  };
  const keyOf = (box) => box.closest('[data-work]').dataset.workStore + ':' + box.dataset.workBox;
  const textOf = (box) => box.querySelector('textarea');
  const filesOf = (box) => box.querySelector('input[type=file]');
  const say = (form, text, state) => {
    const line = form.querySelector('[data-work-state]');
    if (line) { line.textContent = text; line.dataset.state = state || ''; }
    else if (state === 'error') window.alert(text);
  };

  // ------------------------------------------------------------------------------------------------ files in a box
  function show(box) {
    const list = box.querySelector('[data-picked]');
    const files = [...filesOf(box).files];
    list.querySelectorAll('img').forEach((img) => URL.revokeObjectURL(img.src));
    list.replaceChildren(...files.map((file, at) => {
      const row = document.createElement('li');
      if (/^image\/(png|jpeg|webp|gif)$/.test(file.type)) {
        const img = document.createElement('img');
        img.src = URL.createObjectURL(file);
        img.alt = '';
        row.append(img);
      }
      const name = document.createElement('span');
      name.textContent = file.name;
      const drop = document.createElement('button');
      drop.type = 'button';
      drop.setAttribute('aria-label', 'Remove ' + file.name);
      drop.innerHTML = '<i class="ti ti-x" aria-hidden="true"></i>';
      drop.addEventListener('click', () => {
        put(box, files.filter((_, n) => n !== at));
        filesOf(box).focus();
      });
      row.append(name, drop);
      return row;
    }));
    list.hidden = !files.length;
  }
  function put(box, files) {
    const kept = new DataTransfer();
    files.forEach((file) => kept.items.add(file));
    filesOf(box).files = kept.files;
    box.picked = files;
    show(box);
  }
  const add = (box, files) => {
    if (box.matches('[data-work-drop]')) box.dispatchEvent(new CustomEvent('work:files', { detail: files }));
    else put(box, [...(box.picked || []), ...files]);
  };
  const boxAt = (e) => (e.target.closest ? e.target.closest('[data-work-box], [data-work-drop]') : null);

  // A screenshot arrives as "image.png"; the time tells two of them apart.
  function named(file) {
    if (file.name !== 'image.png') return file;
    const now = new Date();
    const two = (n) => String(n).padStart(2, '0');
    const at = [now.getHours(), now.getMinutes(), now.getSeconds()].map(two).join('.');
    return new File([file], 'Screenshot ' + at + '.png', { type: file.type });
  }

  document.addEventListener('change', (e) => {
    const box = e.target.matches('.wk-box input[type=file]') && e.target.closest('[data-work-box]');
    if (box) add(box, [...e.target.files]);
  });
  document.addEventListener('paste', (e) => {
    const box = boxAt(e);
    if (!box || !filesOf(box) || !e.clipboardData.files.length) return;
    if ([...e.clipboardData.types].includes('text/plain')) return;  // cells or a paragraph also come as a picture
    e.preventDefault();
    add(box, [...e.clipboardData.files].map(named));
  });
  const over = (e) => {
    const box = boxAt(e);
    return box && filesOf(box) && e.dataTransfer && [...e.dataTransfer.types].includes('Files') ? box : null;
  };
  document.addEventListener('dragover', (e) => {
    const box = over(e);
    if (box) { e.preventDefault(); box.classList.add('is-over'); }
  });
  document.addEventListener('dragleave', (e) => {
    const box = boxAt(e);
    if (box && !box.contains(e.relatedTarget)) box.classList.remove('is-over');
  });
  document.addEventListener('drop', (e) => {
    const box = over(e);
    if (!box) return;
    e.preventDefault();
    box.classList.remove('is-over');
    add(box, [...e.dataTransfer.files]);
  });

  // ------------------------------------------------------------------------------------------------ kept text
  document.addEventListener('input', (e) => {
    const box = e.target.matches('[data-work-box] textarea') && e.target.closest('[data-work-box]');
    if (!box) return;
    storage.set(keyOf(box), e.target.value === e.target.defaultValue ? '' : e.target.value);
    const line = box.querySelector('[data-work-state]');
    if (line && line.dataset.state === 'error') say(box, '');
  });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || !(e.ctrlKey || e.metaKey)) return;
    const box = e.target.closest && e.target.closest('[data-work-box]');
    const main = box && box.querySelector('.btn-primary');
    if (main) { e.preventDefault(); box.requestSubmit(main); }
  });
  function start(root) {
    root.classList.add('wk-js');
    const header = root.querySelector('.ws-task-head');
    const nav = document.querySelector('.ws-documents [aria-current] .ws-doc-tasks');
    if (header && nav) {
      const count = Number(header.dataset.count);
      nav.textContent = count === 1 ? '1 open task' : count + ' open tasks';
      nav.hidden = !count;
    }
    root.querySelectorAll('[data-work-box]').forEach((box) => {
      const kept = storage.get(keyOf(box));
      if (!kept || textOf(box).value !== textOf(box).defaultValue) return;
      textOf(box).value = kept;
      const fold = box.closest('details');
      if (fold) fold.open = true;
    });
    if (window.foldLongText) window.foldLongText(root);
  }

  // ------------------------------------------------------------------------------------------------ sending
  const boxesIn = (root) => [...root.querySelectorAll('[data-work-box]')];
  const isBusy = (root) => boxesIn(root).some((box) => (box.picked || []).length)
    || [...root.querySelectorAll('[name=text], [name^="feedback-"]')].some((field) => field.value !== field.defaultValue)
    || !!root.querySelector('[name^="revise-"]:checked, [name=source] option:checked:not([value=""])')
    || !!root.querySelector('[data-sending]') || (root.contains(document.activeElement) && document.activeElement.matches('textarea, input, select'));

  // Put the server's copy in place. Folds stay as they were; chosen files and what went wrong stay with their box.
  function swap(root, html) {
    const holder = document.createElement('template');
    holder.innerHTML = html.trim();
    const fresh = holder.content.firstElementChild;
    const open = [...root.querySelectorAll('details[data-keep][open]')].map((fold) => fold.dataset.keep);
    const chosen = root.querySelector('select[name=section]');
    root.replaceWith(fresh);
    fresh.querySelectorAll('details[data-keep]').forEach((fold) => {
      if (open.includes(fold.dataset.keep)) fold.open = true;
    });
    start(fresh);
    boxesIn(root).forEach((box) => {
      const same = boxesIn(fresh).find((other) => other.dataset.workBox === box.dataset.workBox);
      const line = box.querySelector('[data-work-state]');
      if (same && (box.picked || []).length) put(same, box.picked);
      const source = box.querySelector('[name=source]');
      const nextSource = same && same.querySelector('[name=source]');
      if (source && nextSource) nextSource.value = source.value;
      if (same && line && line.dataset.state === 'error') say(same, line.textContent, 'error');
    });
    root.querySelectorAll('[name^="feedback-"]').forEach(field => {
      const next = fresh.querySelector('[name="' + field.name + '"]');
      if (next) next.value = field.value;
    });
    root.querySelectorAll('[name^="revise-"]:checked').forEach(part => {
      const next = fresh.querySelector('[name="' + part.name + '"][value="' + part.value + '"]');
      if (next) next.checked = true;
    });
    const select = fresh.querySelector('select[name=section]');
    if (select && chosen) select.value = chosen.value;
    return fresh;
  }

  // One request at a time, so two ticks in a row do not meet on the server. The card is put in place after the last of
  // them: that copy has everything, and no form is taken away while it is being sent.
  let queue = Promise.resolve();
  function send(form, button) {
    const root = form.closest('[data-work]');
    const waiting = () => root.querySelector('[data-sending]');
    const box = form.matches('[data-work-box]') ? form : null;
    const data = new FormData(form);
    const token = /(?:^|; )csrftoken=([^;]+)/.exec(document.cookie);  // signing in again in another tab changes it
    if (token) data.set('csrfmiddlewaretoken', token[1]);
    if (button && button.name) data.append(button.name, button.value);
    const files = (box && box.picked) || [];
    const total = files.reduce((sum, file) => sum + file.size, 0);
    form.dataset.sending = '1';
    if (button) button.disabled = true;
    say(form, '');
    const request = new XMLHttpRequest();  // fetch cannot say how much of a file has gone
    request.open('POST', form.getAttribute('action'));  // form.action is the button of that name
    request.setRequestHeader('X-Work', '1');
    if (total > 500000) {
      request.upload.onprogress = (e) => { if (e.lengthComputable) say(form, 'Sending ' + Math.round(e.loaded / e.total * 100) + '%'); };
    }
    const failed = (message) => {
      delete form.dataset.sending;
      if (button) button.disabled = false;
      say(form, message, 'error');
      if (root.held && !waiting()) swap(root, root.held).focus({ preventScroll: true });  // what was sent before this
    };
    request.onerror = () => failed(navigator.onLine === false ? 'Not sent: you are offline.' : 'Not sent. Try again.');
    request.onload = () => {
      let body = null;
      try { body = JSON.parse(request.responseText); } catch (err) { /* a page came back, not an answer */ }
      if (!body) {
        failed(request.status === 413 ? 'The files are too large to send.' : request.status === 200 ? 'Signed out. Sign in again in another tab, then send this.' : 'Not sent. Reload the page and try again.');
      } else if (!body.ok) {
        failed(body.error);
      } else {
        const fold = form.closest('details[data-keep]');
        delete form.dataset.sending;
        if (box && textOf(box).value === data.get('text')) {  // sent: it is empty again and folds away
          storage.set(keyOf(box), '');
          box.reset();
          if (fold) fold.open = false;
        }  // or more was typed meanwhile, which stays, as do files that were added
        if (files.length) put(box, box.picked.filter((file) => !files.includes(file)));
        root.held = body.html;
        if (waiting()) return;
        const above = root.getBoundingClientRect().top < 0;
        const fresh = swap(root, body.html);
        const next = box ? '[data-work-box="' + box.dataset.workBox + '"] textarea' : fold ? '[data-keep="' + fold.dataset.keep + '"] [name=text]' : '';
        const field = next && fresh.querySelector(next);
        (field && field.checkVisibility() ? field : fresh).focus({ preventScroll: true });
        if (above && fresh.matches('.is-read')) fresh.scrollIntoView();  // a long Batch is one line now: the next one is below it
        spoken.textContent = box ? 'Added' : 'Saved';
        window.setTimeout(() => { spoken.textContent = ''; }, 2000);
      }
    };
    queue = queue.then(() => new Promise((done) => { request.onloadend = done; request.send(data); }));
  }
  document.addEventListener('submit', (e) => {
    const form = e.target;
    if (!form.matches('[data-work-form]')) return;
    e.preventDefault();
    const button = e.submitter;
    if (form.dataset.sending) return;
    if (button && button.dataset.ask && !window.confirm(button.dataset.ask)) return;
    send(form, button);
  });

  // ------------------------------------------------------------------------------------------------ coming back
  function renew(away) {
    const all = document.querySelector('[data-work-page]');  // every Batch at once: loaded anew after five minutes
    if (all && away > 300000 && ![...all.querySelectorAll('[data-work]')].some(isBusy)) window.location.reload();
    document.querySelectorAll('[data-work-url]').forEach((root) => {
      if (isBusy(root)) return;
      fetch(root.dataset.workUrl, { headers: { 'X-Work': '1' }, credentials: 'same-origin' })
        .then((response) => (response.ok && !response.redirected ? response.json() : null))
        .then((body) => { if (body && root.isConnected && !isBusy(root)) swap(root, body.html); })
        .catch(() => { /* offline: the card stays as it is */ });
    });
  }
  let left = 0;
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') left = Date.now();
    else if (Date.now() - left >= 3000) renew(Date.now() - left);
  });
  window.addEventListener('beforeunload', (e) => {
    // Text is kept; files are not, and a browser cannot keep them.
    if ([...document.querySelectorAll('[data-work-box]')].some((box) => (box.picked || []).length)) { e.preventDefault(); e.returnValue = ''; }
  });
  document.querySelectorAll('[data-work]').forEach(start);
  const [load] = performance.getEntriesByType('navigation');
  if (load && load.type === 'back_forward') renew(Infinity);  // Back shows a page as it was loaded first
})();
