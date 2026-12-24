// The shortlist form shows only the fields its sharing choice uses, and finds people by name instead of typed IDs.
(function () {
  var form = document.querySelector('[data-share]');
  if (!form) return;
  var chosen = form.querySelector('[data-chosen]'), found = form.querySelector('[data-found]');
  var status = form.querySelector('[data-found-status]'), find = form.querySelector('#s-find');
  var typed = form.querySelector('#s-logins'), students = form.elements.students, timer, request;

  function arrange() {
    var picked = form.querySelector('[name="sharing"]:checked');
    form.querySelectorAll('[data-for]').forEach(function (part) {
      part.hidden = !picked || part.dataset.for.split(' ').indexOf(picked.value) < 0;
    });
  }
  function add(person) {
    var kept = chosen.querySelector('[value="' + person.id + '"]');
    if (kept) {
      kept.checked = true;
    } else {
      var label = document.createElement('label'), box = document.createElement('input'), text = document.createElement('span');
      label.className = 'form-check';
      box.className = 'form-check-input'; box.type = 'checkbox'; box.name = 'person'; box.value = person.id; box.checked = true;
      text.className = 'form-check-label'; text.textContent = person.name + ' ' + person.login;
      label.append(box, text);
      chosen.append(label);
    }
    found.replaceChildren();
    status.textContent = person.name + ' added.';
    find.value = '';
    find.focus();
  }
  function search() {
    if (request) request.abort();
    found.replaceChildren();
    status.textContent = '';
    var q = find.value.trim();
    if (q.length < 2) return;
    request = new AbortController();
    var query = new URLSearchParams({ q: q });
    if (students.checked) query.set('students', '1');
    fetch(form.dataset.people + '?' + query, { signal: request.signal })
      .then(function (response) {
        if (response.redirected || !response.ok) throw new Error(response.status);
        return response.json();
      })
      .then(function (body) {
        body.people.forEach(function (person) {
          var button = document.createElement('button');
          button.type = 'button';
          button.className = 'list-group-item list-group-item-action';
          button.textContent = person.name + ' ' + person.login;
          button.addEventListener('click', function () { add(person); });
          found.append(button);
        });
        if (!body.people.length) status.textContent = 'Nobody found.';
      })
      .catch(function (error) {
        if (error.name !== 'AbortError') status.textContent = 'Search failed. Try again.';
      });
  }
  if (!typed.value) {  // IDs that could not be used stay on screen to be corrected
    form.querySelector('[data-typed]').hidden = true;
  }
  form.querySelector('[data-finder]').hidden = false;
  form.addEventListener('change', function (event) {
    if (event.target.name === 'sharing') arrange();
    if (event.target === students) search();
  });
  find.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(search, 250); });
  find.addEventListener('keydown', function (event) { if (event.key === 'Enter') event.preventDefault(); });
  arrange();
})();
