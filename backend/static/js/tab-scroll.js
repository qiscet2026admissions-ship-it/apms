// Tab rows wider than the screen ([data-tab-scroll]): the active tab is scrolled into view, and the
// row fades at whichever edge still hides tabs (classes more-start / more-end), so it reads as scrollable.
(function () {
  document.querySelectorAll('[data-tab-scroll]').forEach(function (row) {
    var active = row.querySelector('.active');
    if (active) row.scrollLeft = active.offsetLeft - (row.clientWidth - active.offsetWidth) / 2;
    function edges() {
      row.classList.toggle('more-start', row.scrollLeft > 2);
      row.classList.toggle('more-end', row.scrollLeft + row.clientWidth < row.scrollWidth - 2);
    }
    row.addEventListener('scroll', edges, { passive: true });
    window.addEventListener('resize', edges);
    edges();
  });
})();
