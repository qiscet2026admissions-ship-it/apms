// Bookmark and follow buttons change in place. If anything goes wrong the button submits its form as usual,
// so the page that comes back says what happened.
(function () {
  function same(button) {
    return Array.prototype.filter.call(document.querySelectorAll('[data-saved-toggle]'), function (other) {
      return other.formAction === button.formAction;
    });
  }
  function draw(button, on) {
    button.value = on ? '0' : '1';
    if (button.hasAttribute('aria-pressed')) button.setAttribute('aria-pressed', on ? 'true' : 'false');
    var label = button.querySelector('[data-label]');
    if (label) label.textContent = on ? button.dataset.on : button.dataset.off;
  }
  function send(button, confirmed) {
    var data = new FormData(button.form);
    data.set('on', button.value);
    if (confirmed) data.set('confirmed', '1');
    return fetch(button.formAction, { method: 'POST', body: data, headers: { Accept: 'application/json' } })
      .then(function (response) {
        if (response.status === 409 && !confirmed) {
          return response.json().then(function (body) { return window.confirm(body.confirm) ? send(button, true) : null; });
        }
        if (response.redirected || !response.ok) throw new Error(response.status);
        return response.json().then(function (body) { same(button).forEach(function (b) { draw(b, body.on); }); });
      });
  }
  document.addEventListener('click', function (event) {
    var button = event.target.closest('[data-saved-toggle]');
    if (!button || button.dataset.plain) return;
    event.preventDefault();
    if (button.dataset.busy) return;
    button.dataset.busy = '1';
    send(button, false)
      .catch(function () { button.dataset.plain = '1'; button.click(); })
      .finally(function () { delete button.dataset.busy; });
  });
})();
