// Open the clicked row's own link. A stretched link can cover other rows when the browser positions it outside the row.
(function () {
  document.querySelectorAll('[data-project-link]').forEach(function (link) {
    var row = link.closest('tr');
    row.classList.add('cursor-pointer');
    row.addEventListener('click', function (event) {
      if (event.defaultPrevented || event.target.closest('a, button, input, select, textarea, label')) return;
      if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || !window.getSelection().isCollapsed) return;
      link.click();
    });
  });
})();
