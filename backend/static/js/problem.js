// Project → Problem. The shared draft saves itself a moment after each change (one request at a time, never losing
// what was typed meanwhile), the outline follows the writing, objectives can be written one per field, fields grow
// with their text, and the bar stays above a phone's keyboard. Without this script the page still works: Save draft
// posts the whole form.
(function () {
  'use strict';
  const page = document.querySelector('[data-problem-page]');
  if (!page) return;
  page.classList.add('pd-js');
  const wide = window.matchMedia('(min-width: 992px)');
  const viewport = window.visualViewport;
  const bar = page.querySelector('.pd-bar');

  // ---------------------------------------------------------------------------------------------------- text rules
  // The same rules as apps/projects/problem.py: normalize, clean, objective_items and objectives_text.
  const MARKER = /^\s*(?:\d{1,3}[.)]|[-*•])\s+/;
  function normalize(text) {
    return String(text || '').replace(/\r\n?/g, '\n').split('\n').map((line) => line.replace(/\s+$/, '')).join('\n').trim();
  }
  function clean(key, text) {
    const plain = normalize(text);
    return key === 'title' ? plain.split(/\s+/).filter(Boolean).join(' ') : plain;
  }
  function objectiveItems(text) {
    const lines = String(text || '').split('\n');
    const first = lines.find((line) => line.trim()) || '';
    if (!MARKER.test(first)) return String(text || '').trim() ? [String(text).trim()] : [];
    const items = [];
    lines.forEach((line) => {
      if (!line.trim()) return;
      const found = line.match(MARKER);
      if (found) items.push(line.slice(found[0].length).trim());
      else items[items.length - 1] += '\n' + line.trim();
    });
    return items;
  }
  function objectivesText(items) {
    const kept = items.map(normalize).filter(Boolean);
    if (kept.length <= 1) return kept[0] || '';
    return kept.map((item, i) => (i + 1) + '. ' + item.replace(/\n/g, '\n   ')).join('\n');
  }

  // ------------------------------------------------------------------------------------------- fields that grow
  function grow(field) {
    if (!field || field.hidden || !field.getClientRects().length) return;  // folded away: sized when shown
    const y = window.scrollY;
    field.style.height = 'auto';
    const style = getComputedStyle(field);
    const border = parseFloat(style.borderTopWidth) + parseFloat(style.borderBottomWidth);
    field.style.height = (field.scrollHeight + border) + 'px';
    if (window.scrollY !== y) window.scrollTo(0, y);
  }
  page.addEventListener('input', (e) => {
    const field = e.target;
    if (!field.matches || !field.matches('textarea.pd-input')) return;
    if (field.classList.contains('pd-input-title') && /[\r\n]/.test(field.value)) {
      const at = field.selectionStart;
      field.value = field.value.replace(/[\r\n]+/g, ' ');
      field.setSelectionRange(at, at);
    }
    grow(field);
  });
  page.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && e.target.matches && e.target.matches('.pd-input-title')) e.preventDefault();
  });
  page.addEventListener('toggle', (e) => {  // a folded section opened: size its field now that it shows
    if (e.target.open) e.target.querySelectorAll('textarea.pd-input').forEach(grow);
  }, true);
  function growAll() { page.querySelectorAll('textarea.pd-input').forEach(grow); }

  // ----------------------------------------------------------------------------------------------------- outline
  const outline = page.querySelector('[data-outline]');
  const STORE = 'apms.problem.outline';
  function stored() { try { return localStorage.getItem(STORE); } catch (err) { return null; } }
  function syncOutline() { page.classList.toggle('is-outline-closed', !!outline && wide.matches && !outline.open); }
  let settingOutline = false;
  function placeOutline() {
    if (!outline) return;
    settingOutline = true;
    outline.open = wide.matches && stored() !== 'closed';  // beside the text on wide screens; folded on phones
    settingOutline = false;
    syncOutline();
  }
  if (outline) {
    placeOutline();
    outline.addEventListener('toggle', () => {
      if (!settingOutline && wide.matches) {
        try { localStorage.setItem(STORE, outline.open ? 'open' : 'closed'); } catch (err) { /* private mode */ }
      }
      syncOutline();
      growAll();  // the text column changed width
    });
    wide.addEventListener('change', placeOutline);
  }

  // A link to a section moves the cursor into its field, opening a folded section on the way; a link to the
  // history or the profile opens it.
  function focusField(id) {
    const field = document.getElementById(id);
    if (!field || !field.matches('textarea, input, select')) return false;
    const fold = field.closest('details');
    if (fold && !fold.open) fold.open = true;
    if (document.activeElement !== field) {
      field.focus({ preventScroll: true });
      if (field.tagName === 'TEXTAREA') field.setSelectionRange(field.value.length, field.value.length);  // go on writing
    }
    field.scrollIntoView({ block: 'center' });
    return true;
  }
  function openTarget(id) {
    const target = document.getElementById(id);
    if (target && target.tagName === 'DETAILS') target.open = true;
  }
  page.addEventListener('click', (e) => {
    const link = e.target.closest('a[data-focus], a[data-opens]');
    if (!link) return;
    if (link.dataset.opens) { openTarget(link.dataset.opens); return; }  // the browser then scrolls to it
    if (focusField(link.dataset.focus)) {
      e.preventDefault();
      if (outline && !wide.matches && outline.contains(link)) outline.open = false;
    }
  });
  function followHash() {
    const id = decodeURIComponent(location.hash.slice(1));
    if (!id) return;
    if (!focusField(id)) openTarget(id);
    const target = document.getElementById(id);
    if (target && target.tagName === 'DETAILS') target.scrollIntoView({ block: 'start' });
  }
  window.addEventListener('hashchange', followHash);

  // ------------------------------------------------------------------------------------------ keyboard and bar
  // On phones the keyboard covers the bottom of the page: lift the bar above it, fold the bar's buttons while
  // typing, and keep the field being written in view.
  function revealActive() {
    const field = document.activeElement;
    const typing = !!field && page.contains(field) && field.matches('textarea, input:not([type=hidden]):not([type=radio])');
    const offset = viewport ? viewport.offsetTop : 0;
    const bottom = offset + (viewport ? viewport.height : window.innerHeight);
    const inset = typing && viewport && viewport.scale === 1 ? Math.max(0, window.innerHeight - bottom) : 0;
    page.style.setProperty('--pd-keyboard', inset + 'px');
    if (bar) bar.classList.toggle('is-typing', inset > 0);
    if (!typing || !bar) return;
    const rect = field.getBoundingClientRect();
    const available = Math.min(bottom, bar.getBoundingClientRect().top) - 8;
    if (rect.height > available - offset) return;  // a long text: the browser keeps the cursor in view
    if (rect.bottom > available) window.scrollBy(0, rect.bottom - available);
    else if (rect.top < offset + 8) window.scrollBy(0, rect.top - offset - 8);
  }
  if (viewport) viewport.addEventListener('resize', revealActive);
  page.addEventListener('focusin', () => window.setTimeout(revealActive, 50));
  page.addEventListener('focusout', () => window.setTimeout(revealActive, 50));

  // ---------------------------------------------------------------------------------------------- the objectives
  // One field per objective. The stored text stays what problem.py reads: one objective is plain text (so a
  // free-form paragraph is kept exactly as written) and several become a numbered list.
  function objectivesEditor(source) {
    const id = source.id;
    const list = document.createElement('ol');
    list.className = 'pd-objectives';
    const add = document.createElement('button');
    add.type = 'button';
    add.className = 'btn btn-sm pd-add-objective';
    add.innerHTML = '<i class="ti ti-plus" aria-hidden="true"></i>Add objective';

    function write() {
      source.value = objectivesText([...list.querySelectorAll('textarea')].map((area) => area.value));
      source.dispatchEvent(new Event('input', { bubbles: true }));
    }
    function renumber() {
      const rows = [...list.children];
      list.classList.toggle('is-single', rows.length === 1);
      rows.forEach((row, i) => {
        const area = row.querySelector('textarea');
        area.id = i === 0 ? id : id + '-' + (i + 1);
        if (rows.length === 1) area.removeAttribute('aria-label');
        else area.setAttribute('aria-label', 'Objective ' + (i + 1));
        const remove = row.querySelector('.pd-objective-remove');
        remove.hidden = rows.length === 1;
        remove.querySelector('.visually-hidden').textContent = 'Remove objective ' + (i + 1);
      });
    }
    function row(text) {
      const item = document.createElement('li');
      item.className = 'pd-objective';
      const area = document.createElement('textarea');
      area.className = 'form-control pd-input';
      area.rows = 1;
      area.value = text;
      const hint = source.getAttribute('aria-describedby');
      if (hint) area.setAttribute('aria-describedby', hint);
      area.addEventListener('input', write);
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'btn btn-ghost-secondary pd-objective-remove';
      remove.innerHTML = '<i class="ti ti-x" aria-hidden="true"></i><span class="visually-hidden"></span>';
      remove.addEventListener('click', () => {
        const next = item.previousElementSibling || item.nextElementSibling;
        item.remove();
        renumber();
        write();
        if (next) next.querySelector('textarea').focus();
      });
      item.append(area, remove);
      return item;
    }
    const items = objectiveItems(source.value);
    (items.length ? items : ['']).forEach((text) => list.append(row(text)));
    add.addEventListener('click', () => {
      const item = row('');
      list.append(item);
      renumber();
      item.querySelector('textarea').focus();
    });
    source.id = id + '-text';
    source.hidden = true;
    source.after(list, add);
    renumber();
  }

  // ---------------------------------------------------------------------------------------------- the draft
  const form = page.querySelector('[data-problem-draft]');
  if (form) draft(form);
  growAll();
  followHash();
  window.addEventListener('resize', () => window.requestAnimationFrame(growAll));

  function draft(form) {
    const statusLine = page.querySelector('[data-save-status]');
    const revision = form.querySelector('[data-draft-revision]');
    const token = form.querySelector('[name=csrfmiddlewaretoken]').value;
    const fields = {};
    const saved = {};
    form.querySelectorAll('[data-section-input]').forEach((field) => {
      const key = field.dataset.sectionInput;
      fields[key] = field;
      // Text shown again after a refusal is not saved yet: it counts as a change.
      saved[key] = field.hasAttribute('data-unsaved') ? null : clean(key, field.value);
    });
    const objectives = form.querySelector('[data-objectives]');
    if (objectives) objectivesEditor(objectives);

    let timer = null;
    let inflight = null;
    let failed = false;
    let stale = false;
    let reloadTo = '';
    let leaving = false;

    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'btn btn-sm';
    retry.textContent = 'Retry';
    retry.hidden = true;
    retry.addEventListener('click', () => flush());
    if (statusLine) statusLine.after(retry);

    const notice = document.createElement('span');
    notice.className = 'pd-bar-note';
    notice.hidden = true;
    notice.append('A teammate also changed the draft. ');
    const reload = document.createElement('button');
    reload.type = 'button';
    reload.className = 'btn btn-sm';
    reload.textContent = 'Show their changes';
    reload.addEventListener('click', () => flush({ all: true }).then((ok) => {
      if (ok) { leaving = true; location.reload(); }
    }));
    notice.append(reload);
    if (retry.parentNode) retry.after(notice);

    function status(text, state) {
      if (!statusLine) return;
      statusLine.textContent = text;
      if (state) statusLine.dataset.state = state;
      else delete statusLine.dataset.state;
    }
    function changed() { return Object.keys(fields).filter((key) => clean(key, fields[key].value) !== saved[key]); }

    // How far the draft is: the outline's marks, its count and the line in the bar naming what is missing.
    function progress() {
      const missing = [];
      Object.keys(fields).forEach((key) => {
        const done = !!clean(key, fields[key].value);
        const link = page.querySelector('[data-outline-item="' + key + '"]');
        if (link) {
          link.classList.toggle('is-done', done);
          const state = link.querySelector('[data-outline-state]');
          const required = fields[key].getAttribute('aria-required') === 'true';
          if (state) state.textContent = done ? ', written' : required ? ', required' : ', optional';
        }
        if (!done && fields[key].getAttribute('aria-required') === 'true') missing.push(key);
      });
      const required = form.querySelectorAll('[data-section-input][aria-required=true]').length;
      const head = (required - missing.length) + ' of ' + required + ' required';
      page.querySelectorAll('[data-outline-head], [data-outline-summary]').forEach((el) => { el.textContent = head; });
      const note = page.querySelector('[data-missing]');
      if (note) {
        note.hidden = !missing.length;
        note.textContent = '';
        if (missing.length) {
          note.append('Add the ');
          missing.forEach((key, i) => {
            if (i) note.append(i === missing.length - 1 ? ' and ' : ', ');
            const link = document.createElement('a');
            link.href = '#pd-' + key;
            link.dataset.focus = 'pd-' + key;
            link.textContent = fields[key].dataset.short.toLowerCase();
            note.append(link);
          });
          note.append(' to send it');
        } else {
          delete note.dataset.tone;
        }
      }
      return missing;
    }

    function schedule() {
      window.clearTimeout(timer);
      timer = window.setTimeout(flush, 1200);
    }

    // Send the sections changed since the last save. Resolves true once everything typed so far is saved; with
    // `all`, text typed while a save was on its way is sent too before it resolves.
    function flush(options) {
      window.clearTimeout(timer);
      timer = null;
      if (inflight) return inflight.then(() => flush(options));
      const keys = changed();
      if (!keys.length) {
        if (failed) { failed = false; retry.hidden = true; status('', ''); }
        return Promise.resolve(true);
      }
      const data = new FormData();
      data.append('csrfmiddlewaretoken', token);
      data.append('draft_revision', revision.value);
      const sent = {};
      keys.forEach((key) => {
        sent[key] = fields[key].value;
        data.append(key, sent[key]);
        const base = form.querySelector('[data-rev="' + key + '"]');
        data.append('rev-' + key, base ? base.value : '0');
      });
      status('Saving…', 'saving');
      retry.hidden = true;
      inflight = fetch(form.dataset.saveUrl, {
        method: 'POST',
        headers: { 'X-CSRFToken': token, 'X-Autosave': '1' },
        body: data,
        credentials: 'same-origin',
        keepalive: !!(options && options.keepalive),
      }).then((response) => {
        if (response.redirected) throw { error: 'Signed out. Sign in again in another tab, then retry.' };
        return response.json().catch(() => ({ ok: false })).then((body) => {
          if (!response.ok || body.ok === false) throw body;
          return body;
        });
      }).then((body) => {
        failed = false;
        keys.forEach((key) => { saved[key] = clean(key, sent[key]); });
        Object.keys(body.revisions || {}).forEach((key) => {
          const base = form.querySelector('[data-rev="' + key + '"]');
          if (base) base.value = body.revisions[key];
          const by = page.querySelector('[data-by="' + key + '"]');
          if (by) by.textContent = 'You · today, ' + body.saved_at;
        });
        // A teammate saved in between: this page keeps its own view of the draft, so sending it is refused
        // until it reloads and shows their text too.
        if (body.stale) stale = true;
        if (!stale) revision.value = body.draft_revision;
        notice.hidden = !stale;
        if (body.conflicts && body.conflicts.length) {
          reloadTo = 'pd-' + body.conflicts[0] + '-section';
          status('A teammate changed this section too: choose one', 'error');
        } else {
          status('Draft saved', 'saved');
        }
        return true;
      }).catch((body) => {
        failed = true;
        const offline = navigator.onLine === false;
        status((body && body.error) || (offline ? 'Not saved: you are offline' : 'Not saved'), 'error');
        retry.hidden = false;
        return false;
      }).finally(() => {
        inflight = null;
      }).then((ok) => {
        if (reloadTo && !changed().length) {  // show both texts of the section, once nothing else is waiting
          leaving = true;
          location.hash = reloadTo;
          location.reload();
        }
        if (ok && changed().length && options && options.all) return flush(options);
        return ok && !changed().length;
      });
      return inflight;
    }

    form.addEventListener('input', (e) => {
      if (!e.target.matches('[data-section-input]')) return;
      progress();
      if (!failed) status('', '');
      schedule();
    });
    window.addEventListener('online', () => { if (failed) flush(); });
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'hidden' && !leaving && changed().length) flush({ keepalive: true });
    });

    // Sending, previewing or saving posts the whole draft. Save what is typed first, so the form carries the new
    // revisions (a stale one would look like a teammate's edit) and the server sees no section as changed twice.
    let sending = false;
    form.addEventListener('submit', (e) => {
      const button = e.submitter;
      if (sending) { e.preventDefault(); return; }
      if (button && button.hasAttribute('data-send')) {
        const missing = progress();
        if (missing.length) {
          e.preventDefault();
          const note = page.querySelector('[data-missing]');
          if (note) note.dataset.tone = 'bad';
          focusField('pd-' + missing[0]);
          return;
        }
      }
      if (inflight || changed().length) {
        e.preventDefault();
        flush({ all: true }).then((ok) => { if (ok) form.requestSubmit(button); });
        return;
      }
      window.clearTimeout(timer);
      sending = leaving = true;
    });
    // Other forms (resolve, restore, the profile, signing out) leave the page: save the draft first, and ask
    // before leaving if that fails.
    let passing = null;
    document.addEventListener('submit', (e) => {
      if (e.target === form || e.defaultPrevented || sending) return;
      if (passing === e.target || (!changed().length && !inflight)) { passing = null; leaving = true; return; }
      e.preventDefault();
      const other = e.target;
      const button = e.submitter;
      flush({ all: true }).then((ok) => {
        if (!ok && !window.confirm('Your latest changes to the draft are not saved. Continue anyway?')) return;
        passing = other;
        other.requestSubmit(button);
      });
    });
    window.addEventListener('pageshow', (e) => { if (e.persisted) sending = leaving = false; });
    window.addEventListener('beforeunload', (e) => {
      if (leaving || (!changed().length && !inflight)) return;
      if (!inflight) flush({ keepalive: true });
      e.preventDefault();
      e.returnValue = '';
    });

    progress();
    if (changed().length) schedule();  // text shown again after a refusal
  }
})();
