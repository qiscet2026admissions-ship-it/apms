// Project → Problem: similar project ideas. The panel refreshes itself while a check runs and switches between the
// proposed and approved ideas in place. Check similarity reads the text as typed, privately; typing clears the
// result. Without this script the panel still shows the stored result and its links reload the page.
(function () {
  'use strict';
  const page = document.querySelector('[data-problem-page]');
  if (!page) return;
  const LONGEST = 120;  // seconds between looks, however long a check takes

  function load(url, options) {
    const init = Object.assign({ credentials: 'same-origin' }, options || {});
    init.headers = Object.assign({ 'X-Requested-With': 'fetch' }, init.headers || {});
    return fetch(url, init).then((response) => {
      if (!response.ok) throw new Error(String(response.status));
      return response.status === 204 ? '' : response.text();
    });
  }
  function element(html) {
    const holder = document.createElement('template');
    holder.innerHTML = html.trim();
    return holder.content.firstElementChild;
  }
  // Wait for the page to be in view before asking again: a hidden tab does not poll.
  function whenVisible(run) {
    if (document.visibilityState !== 'hidden') { run(); return; }
    const resume = () => {
      if (document.visibilityState === 'hidden') return;
      document.removeEventListener('visibilitychange', resume);
      run();
    };
    document.addEventListener('visibilitychange', resume);
  }

  // ------------------------------------------------------------------------------------------------------ the panel
  let timer = null;
  let delay = 0;
  function current() { return page.querySelector('[data-similar]'); }
  function show(html, keepOpen) {
    const old = current();
    const next = html ? element(html) : null;
    if (!old || !next) return;
    const open = keepOpen && old.querySelector('[data-similar-matches][open]');
    const matches = next.querySelector('[data-similar-matches]');
    if (open && matches) matches.open = true;
    old.replaceWith(next);
    bind(next);
    schedule(next);
  }
  function refresh(url, keepOpen) {
    window.clearTimeout(timer);
    load(url).then((html) => show(html, keepOpen)).catch(() => {
      const panel = current();
      if (panel) schedule(panel, true);  // keep what is shown; look again later
    });
  }
  function schedule(panel, failed) {
    window.clearTimeout(timer);
    const poll = Number(panel.dataset.poll || 0);
    if (!poll && !failed) { delay = 0; return; }
    delay = delay ? Math.min(delay * 1.5, LONGEST) : (poll || 30);
    timer = window.setTimeout(() => whenVisible(() => refresh(panel.dataset.url, true)), delay * 1000);
  }
  function bind(panel) {
    panel.querySelectorAll('[data-similar-kind]').forEach((link) => {
      link.addEventListener('click', (e) => {
        e.preventDefault();
        delay = 0;
        refresh(link.dataset.similarKind, false);
      });
    });
    const retry = panel.querySelector('[data-similar-retry]');
    if (retry) {
      retry.addEventListener('submit', (e) => {
        e.preventDefault();
        delay = 0;
        load(retry.action, { method: 'POST', body: new FormData(retry) }).then((html) => show(html, true))
          .catch(() => { retry.submit(); });
      });
    }
  }
  const first = current();
  if (first) { bind(first); schedule(first); }

  // ----------------------------------------------------------------------------------------------- private checks
  const out = page.querySelector('[data-similar-result]');
  page.querySelectorAll('[data-similar-check]').forEach((button) => {
    const form = button.form;
    if (!form || !out) return;
    button.hidden = false;
    let run = 0;
    let wait = null;
    let pause = 0;
    function clear() {
      run += 1;
      window.clearTimeout(wait);
      out.hidden = true;
      out.replaceChildren();
    }
    function note(text) {
      const line = document.createElement('span');
      line.className = 'pd-similar-note';
      line.textContent = text;
      out.replaceChildren(line);
      out.hidden = false;
    }
    function put(html, mine) {
      if (mine !== run) return;  // the text changed meanwhile: this result is for older text
      const result = element(html);
      if (!result) return;
      out.replaceChildren(result);
      out.hidden = false;
      const poll = Number(result.dataset.poll || 0);
      if (!poll) return;
      pause = pause ? Math.min(pause * 1.5, LONGEST) : poll;
      wait = window.setTimeout(() => whenVisible(() => {
        if (mine !== run) return;
        load(result.dataset.url).then((next) => put(next, mine))
          .catch(() => { if (mine === run) note('This check has ended. Check again.'); });
      }), pause * 1000);
    }
    button.addEventListener('click', () => {
      clear();
      pause = 0;
      const mine = run;
      const data = new FormData(form);
      data.set('source', button.dataset.similarCheck);
      button.disabled = true;
      load(out.dataset.similarResult, { method: 'POST', body: data })
        .then((html) => put(html, mine))
        .catch(() => { if (mine === run) note('Check unavailable. Try again in a moment.'); })
        .finally(() => { button.disabled = false; });
    });
    form.addEventListener('input', clear);
    form.addEventListener('change', clear);  // a pick between competing versions changes the text too
  });
})();
