// Every data table (one with a header row) gets an S.No column. Numbering runs on across tbody groups and, on a
// paginated list, starts from the page's first row (the pager's [data-page-start]). Group rows (one cell spanning
// the row) widen by one and take no number. Tables that already number or rank their rows, or carry
// data-no-sno, are left alone.
(function () {
  var skip = /^(#|s\.?\s?no\.?|sl\.?\s?no\.?|rank)$/i;
  document.querySelectorAll('table').forEach(function (table) {
    var head = table.tHead;
    if (!head || !head.rows.length || table.hasAttribute('data-no-sno')) return;
    var first = head.rows[0].cells[0];
    if (!first || skip.test(first.textContent.trim())) return;
    var th = document.createElement('th');
    th.scope = 'col';
    th.className = 'sno w-1';
    th.textContent = 'S.No';
    if (head.rows.length > 1) th.rowSpan = head.rows.length;
    head.rows[0].insertBefore(th, first);
    var holder = table.closest('.card') || table.parentElement;
    var pager = holder && holder.querySelector('[data-page-start]');
    var n = pager ? parseInt(pager.getAttribute('data-page-start'), 10) || 1 : 1;
    Array.prototype.forEach.call(table.tBodies, function (body) {
      Array.prototype.forEach.call(body.rows, function (row) {
        var cells = row.cells;
        if (!cells.length) return;
        if (cells.length === 1 && cells[0].colSpan > 1) { cells[0].colSpan += 1; return; }
        var td = document.createElement('td');
        td.className = 'sno';
        td.setAttribute('data-label', 'S.No');
        td.textContent = n++;
        row.insertBefore(td, cells[0]);
      });
    });
    if (table.tFoot) Array.prototype.forEach.call(table.tFoot.rows, function (row) {
      if (row.cells[0]) row.cells[0].colSpan += 1;
    });
  });
})();
