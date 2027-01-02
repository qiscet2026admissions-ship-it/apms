// The lists under "From Workspace" close on a click elsewhere or with Escape.
(function () {
  'use strict';
  const open = () => document.querySelectorAll('.fw[open]');
  document.addEventListener('click', (e) => open().forEach((list) => { if (!list.contains(e.target)) list.open = false; }));
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') open().forEach((list) => { list.open = false; list.querySelector('summary').focus(); });
  });
})();
