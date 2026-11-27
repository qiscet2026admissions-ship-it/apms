/* Assistant panel (decision D-08): ask, show answers, thumbs up/down. */
(function () {
  const panel = document.getElementById('assistant');
  if (!panel) return;
  const log = panel.querySelector('[data-assistant-log]');
  const empty = panel.querySelector('[data-assistant-empty]');
  const form = panel.querySelector('[data-assistant-form]');
  const box = form.querySelector('textarea');
  const send = form.querySelector('button');
  const remaining = panel.querySelector('[data-assistant-remaining]');
  const examples = panel.querySelectorAll('[data-assistant-example]');
  const newChat = panel.querySelector('[data-assistant-new]');
  const loadStatus = panel.querySelector('[data-assistant-load-status]');
  const loadMessage = panel.querySelector('[data-assistant-load-message]');
  const retry = panel.querySelector('[data-assistant-retry]');
  let conversation = null, loaded = false, loading = false, busy = false, allowance = null;

  function syncControls() {
    send.disabled = busy || loading || !loaded || allowance === 0;
    examples.forEach(button => { button.disabled = send.disabled; });
    log.querySelectorAll('[data-assistant-followup]').forEach(button => { button.disabled = send.disabled; });
    newChat.disabled = busy || loading;
    box.disabled = loading;
    log.setAttribute('aria-busy', String(busy || loading));
  }

  function post(url, data) {
    const body = new URLSearchParams(data);
    return fetch(url, { method: 'POST', body, headers: { 'X-CSRFToken': panel.dataset.csrf }, credentials: 'same-origin' })
      .then(r => r.json().then(json => ({ ok: r.ok, json })));
  }
  function setRemaining(n) {
    if (typeof n === 'number') {
      allowance = n;
      remaining.textContent = n + ' question' + (n === 1 ? '' : 's') + ' left today';
      syncControls();
    }
  }
  function bubble(role, html, text) {
    if (role === 'user') clearSuggestions();
    empty.hidden = true;
    const div = document.createElement('div');
    div.className = 'assistant-msg assistant-' + role;
    if (text !== undefined) div.textContent = text;
    else {
      const content = document.createElement('div');
      content.className = 'assistant-answer-body';
      content.innerHTML = html;
      div.appendChild(content);
    }
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
    return div;
  }
  function addAnswer(m) {
    clearSuggestions();
    const div = bubble('assistant', m.html);
    if (m.failed) { div.classList.add('assistant-failed'); return; }
    const bar = document.createElement('div');
    bar.className = 'assistant-feedback';
    [['1', 'ti-thumb-up', 'Helpful'], ['-1', 'ti-thumb-down', 'Not helpful']].forEach(([value, icon, label]) => {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'btn btn-ghost-secondary btn-icon btn-sm'; b.title = label; b.setAttribute('aria-label', label);
      b.innerHTML = '<i class="ti ' + icon + '"></i>';
      if (String(m.feedback) === value) b.classList.add('active');
      b.addEventListener('click', () => {
        const next = b.classList.contains('active') ? '0' : value;
        bar.querySelectorAll('button').forEach(button => { button.disabled = true; });
        post(panel.dataset.feedbackUrl.replace('/0/', '/' + m.id + '/'), { value: next }).then(({ ok }) => {
          if (!ok) throw new Error('Feedback unavailable');
          bar.querySelectorAll('button').forEach(x => x.classList.remove('active'));
          if (next !== '0') b.classList.add('active');
        }).catch(() => { b.title = 'Could not save feedback. Try again.'; })
          .finally(() => { bar.querySelectorAll('button').forEach(button => { button.disabled = false; }); });
      });
      bar.appendChild(b);
    });
    div.appendChild(bar);
    addSuggestions(div, m.suggestions);
    log.scrollTop = log.scrollHeight;
  }
  function clearSuggestions() {
    log.querySelectorAll('.assistant-suggestions').forEach(group => group.remove());
  }
  function addSuggestions(answer, questions) {
    if (!Array.isArray(questions)) return;
    const choices = [...new Set(questions.filter(question => typeof question === 'string' && question.trim()))].slice(0, 3);
    if (!choices.length) return;
    const group = document.createElement('div');
    group.className = 'assistant-suggestions';
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', 'Suggested follow-up questions');
    const heading = document.createElement('p');
    heading.className = 'assistant-suggestions-title';
    heading.textContent = 'Explore next';
    group.appendChild(heading);
    choices.forEach(question => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'assistant-suggestion';
      button.setAttribute('data-assistant-followup', '');
      button.disabled = busy || loading || !loaded || allowance === 0;
      const text = document.createElement('span');
      text.textContent = question;
      const icon = document.createElement('i');
      icon.className = 'ti ti-arrow-up-right';
      icon.setAttribute('aria-hidden', 'true');
      button.append(text, icon);
      button.addEventListener('click', () => ask(question));
      group.appendChild(button);
    });
    answer.appendChild(group);
  }
  function reset() {
    if (busy || loading) return;
    conversation = null;
    loaded = true;
    log.querySelectorAll('.assistant-msg').forEach(e => e.remove());
    empty.hidden = false;
    loadStatus.hidden = true;
    syncControls();
    box.focus();
  }
  async function load() {
    if (loaded || loading || busy) return;
    loading = true;
    loadStatus.hidden = false;
    retry.hidden = true;
    loadMessage.textContent = 'Loading conversation…';
    syncControls();
    try {
      const response = await fetch(panel.dataset.conversationUrl, { credentials: 'same-origin', cache: 'no-store' });
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw new Error('Unavailable');
      const data = await response.json();
      if (!Array.isArray(data.messages)) throw new Error('Invalid conversation');
      conversation = data.conversation;
      data.messages.forEach(m => m.role === 'user' ? bubble('user', null, m.text) : addAnswer(m));
      setRemaining(data.remaining);
      loaded = true;
      loadStatus.hidden = true;
    } catch (_) {
      loadMessage.textContent = 'Could not load your chat. Retry or start a new one.';
      retry.hidden = false;
    } finally {
      loading = false;
      syncControls();
      if (loaded && panel.classList.contains('show')) box.focus();
    }
  }
  function ask(text) {
    if (busy || loading || !loaded || allowance === 0 || !text.trim()) return;
    busy = true; syncControls(); box.value = '';
    bubble('user', null, text);
    const waiting = bubble('assistant', '<span class="assistant-typing"><span></span><span></span><span></span></span>');
    waiting.setAttribute('aria-label', 'Looking it up');
    post(panel.dataset.askUrl, { text, conversation: conversation || '' })
      .then(({ ok, json }) => {
        waiting.remove();
        if (!ok) {
          bubble('assistant', null, json.error || 'Something went wrong.').classList.add('assistant-failed');
          if (!box.value.trim()) box.value = text;
        }
        else { conversation = json.conversation; addAnswer(json.answer); }
        setRemaining(json.remaining);
      })
      .catch(() => {
        waiting.remove();
        bubble('assistant', null, 'The question could not be sent. Check the connection.').classList.add('assistant-failed');
        if (!box.value.trim()) box.value = text;
      })
      .finally(() => { busy = false; syncControls(); box.focus(); });
  }

  panel.addEventListener('show.bs.offcanvas', load);
  panel.addEventListener('shown.bs.offcanvas', () => box.focus());
  form.addEventListener('submit', e => { e.preventDefault(); ask(box.value); });
  box.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(box.value); } });
  examples.forEach(b => b.addEventListener('click', () => ask(b.textContent)));
  newChat.addEventListener('click', reset);
  retry.addEventListener('click', load);
  syncControls();
})();
