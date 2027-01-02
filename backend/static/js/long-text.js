// Folds text that is longer than a dozen lines and adds "Show more". Without JavaScript the whole text shows. A page that
// puts new text in place calls foldLongText on it; text inside a closed fold waits until that is opened.
(function () {
  var made = 0;
  window.foldLongText = function (root) {
    root.querySelectorAll('[data-long-text]:not([data-measured])').forEach(function (text) {
      if (!text.offsetParent) return;
      text.dataset.measured = '';
      text.classList.add('is-folded');
      if (text.scrollHeight <= text.clientHeight + 48) {  // a line or two over is not worth a button
        text.classList.remove('is-folded');
        return;
      }
      text.id = text.id || 'long-text-' + made++;
      var button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn btn-link px-0 ov-more';
      button.setAttribute('aria-controls', text.id);
      function label() {
        var folded = text.classList.contains('is-folded');
        button.textContent = folded ? 'Show more' : 'Show less';
        button.setAttribute('aria-expanded', String(!folded));
      }
      button.addEventListener('click', function () { text.classList.toggle('is-folded'); label(); });
      label();
      text.after(button);
    });
  };
  window.foldLongText(document);
  document.addEventListener('toggle', function (e) { if (e.target.open) window.foldLongText(e.target); }, true);
})();
