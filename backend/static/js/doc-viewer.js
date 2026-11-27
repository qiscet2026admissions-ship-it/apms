// "View" on an evaluation document opens it over the page (PDF, image or text), so marks stay where they are.
// On phones, and without <dialog> support, the link simply opens the file in a new tab.
(function () {
  var dialog = document.getElementById('doc-viewer');
  if (!dialog || typeof dialog.showModal !== 'function') return;
  var body = document.getElementById('doc-viewer-body');
  var closer = document.getElementById('doc-viewer-close');
  var wide = window.matchMedia('(min-width: 768px)');
  var reclaimed = false;
  function close() { dialog.close(); }
  function refocus() { if (dialog.open) closer.focus(); }
  closer.addEventListener('click', close);
  dialog.addEventListener('close', function () { body.innerHTML = ''; });  // stop loading and free the file
  // A loaded PDF plugin takes focus, and keys pressed inside it never reach the page (no Esc, no Tab back to
  // the buttons). Focus moving into it blurs the window: bring focus back to Close, once per opening.
  window.addEventListener('blur', function () {
    if (!dialog.open || reclaimed) return;
    reclaimed = true;
    setTimeout(refocus, 0);
  });
  document.addEventListener('click', function (e) {
    var link = e.target.closest('[data-doc-view]');
    if (!link || !wide.matches) return;
    e.preventDefault();
    var kind = link.dataset.docKind || '', title = link.dataset.docTitle || '';
    document.getElementById('doc-viewer-title').textContent = title;
    document.getElementById('doc-viewer-tab').href = link.href;
    document.getElementById('doc-viewer-download').href = link.dataset.docDownload;
    var view = document.createElement(kind.indexOf('image/') === 0 ? 'img' : 'iframe');
    if (view.tagName === 'IFRAME') view.tabIndex = -1;  // Tab cycles Open in new tab, Download and Close
    view.addEventListener('load', function () { refocus(); setTimeout(refocus, 400); });  // and again after the plugin grabs it
    view.src = link.href;
    if (view.tagName === 'IMG') view.alt = title; else view.title = title;
    body.innerHTML = '';
    body.appendChild(view);
    reclaimed = false;
    dialog.showModal();
    closer.focus();  // Esc and Tab start in the viewer, not inside the PDF
  });
})();
