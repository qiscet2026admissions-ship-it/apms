// Bootstrap places navbar menus without Popper, so the user menu opens right-aligned under its toggle. With large text
// on a phone the header icons wrap, the toggle lands near the left edge and the menu would open off-screen (WCAG 1.4.10);
// narrow it to the window and slide it back inside. Normal sizes are left as they are.
(function () {
  var GUTTER = 16;
  function reset(menu) { menu.style.right = menu.style.width = ''; menu.classList.remove('is-fitted'); }
  document.addEventListener('shown.bs.dropdown', function (e) {
    var menu = e.target.closest('header .dropdown') && e.target.closest('.dropdown').querySelector('.dropdown-menu');
    if (!menu) return;
    reset(menu);
    var width = document.documentElement.clientWidth, r = menu.getBoundingClientRect();
    if (r.left >= 0 && r.right <= width) return;
    menu.classList.add('is-fitted');  // drops the 11rem minimums, lets item text wrap and hides the arrow
    menu.style.width = Math.min(r.width, width - 2 * GUTTER) + 'px';
    r = menu.getBoundingClientRect();
    var shift = r.left < GUTTER ? GUTTER - r.left : Math.min(0, width - GUTTER - r.right);
    menu.style.right = parseFloat(getComputedStyle(menu).right) - shift + 'px';
  });
  document.addEventListener('hidden.bs.dropdown', function (e) {
    var menu = e.target.closest('header .dropdown') && e.target.closest('.dropdown').querySelector('.dropdown-menu');
    if (menu) reset(menu);
  });
})();
