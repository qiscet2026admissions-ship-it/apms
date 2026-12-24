// "Find a person" on the Admin dashboard: results appear under the box while Admin types.
// Enter, or a page without JavaScript, sends the form to All Users instead.
(function () {
  var form = document.querySelector('[data-find]');
  if (!form) return;
  var box = form.elements.q;
  var results = document.getElementById('find-results');
  var status = document.getElementById('find-status');
  var idle = document.getElementById('find-idle');  // the sign-in bars, absent between semesters
  var timer, request;

  function show(html) {
    results.innerHTML = html;
    if (idle) idle.hidden = box.value.trim().length > 1;
  }

  // Read out by screen readers; on screen only when there is no list to look at.
  function say(text, onScreen) {
    status.textContent = text;
    status.classList.toggle('visually-hidden', !onScreen);
  }

  function find() {
    clearTimeout(timer);
    if (request) request.abort();  // a late answer never replaces a newer one
    var query = box.value.trim();
    if (query.length < 2) { show(''); say('', false); return; }
    request = new AbortController();
    fetch(form.dataset.find + '?' + new URLSearchParams({ q: query }), { signal: request.signal })
      .then(function (response) {
        if (response.redirected) { window.location.reload(); return; }  // signed out: sign in, then come back here
        if (!response.ok) throw new Error(response.status);
        return response.text().then(function (html) {
          show(html);
          var list = results.querySelector('[data-status]');
          say(list.dataset.status, !list.children.length);
        });
      })
      .catch(function (error) {
        if (error.name === 'AbortError') return;
        show('');
        say('Search failed. Press Enter to search in All Users.', true);
      });
  }

  box.addEventListener('input', function () {
    clearTimeout(timer);
    timer = setTimeout(find, 200);
    history.replaceState({ find: box.value }, '');
  });
  // Back returns to the same search, even in a browser that loads the page again and leaves the box empty.
  window.addEventListener('pageshow', function () {
    var back = performance.getEntriesByType('navigation')[0].type === 'back_forward';
    if (back && !box.value && history.state) box.value = history.state.find || '';
    if (box.value) find();
  });
})();
