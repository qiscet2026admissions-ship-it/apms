// A student photo marked [data-photo-zoom] opens large over the page; Esc, Close or a click outside closes it.
// A student without a photo ([data-none]) opens the same view with a large silhouette and "No photo yet".
// Without JavaScript (or <dialog> support) the link opens the photo in a new tab.
(function () {
  var dialog;
  function build() {
    dialog = document.createElement('dialog');
    dialog.className = 'photo-zoom';
    dialog.setAttribute('aria-labelledby', 'photo-zoom-name');
    dialog.innerHTML = '<img alt=""><div class="photo-zoom-none" hidden><i class="ti ti-user" aria-hidden="true"></i><span>No photo yet</span></div>' +
      '<div class="photo-zoom-bar"><strong id="photo-zoom-name" class="flex-fill"></strong>' +
      '<button type="button" class="btn btn-sm btn-primary">Close</button></div>';
    dialog.querySelector('button').addEventListener('click', function () { dialog.close(); });
    dialog.addEventListener('click', function (e) { if (e.target === dialog) dialog.close(); });  // the backdrop
    document.body.appendChild(dialog);
  }
  document.addEventListener('click', function (e) {
    var link = e.target.closest('[data-photo-zoom]');
    if (!link) return;
    if (!dialog) { if (typeof document.createElement('dialog').showModal !== 'function') return; build(); }
    e.preventDefault();
    var img = dialog.querySelector('img'), none = 'none' in link.dataset;
    img.hidden = none;
    dialog.querySelector('.photo-zoom-none').hidden = !none;
    if (none) img.removeAttribute('src'); else { img.src = link.href; img.alt = link.dataset.name || ''; }
    dialog.querySelector('#photo-zoom-name').textContent = link.dataset.name || '';
    dialog.showModal();
    dialog.querySelector('button').focus();
  });
  // Links that act as buttons (a student with no photo, Remove photo) also answer Space, like a real button.
  document.addEventListener('keydown', function (e) {
    if (e.key !== ' ') return;
    var link = e.target.closest && e.target.closest('a[role="button"][data-photo-zoom], a[role="button"].photo-remove');
    if (!link) return;
    e.preventDefault();
    link.click();
  });
})();
