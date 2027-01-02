// Lists of text rows that grow: the next row ([data-row]) appears as the last one is typed, Enter goes to the next row,
// Backspace takes an emptied new row away, and a pasted list becomes one row for each line.
(function () {
  'use strict';
  const BULLET = /^\s*(?:[-*•]|\d{1,2}[.)])\s+/;
  document.querySelectorAll('[data-rows]').forEach((list) => {
    const rows = () => [...list.querySelectorAll('[data-row]')];
    const text = (row) => row.querySelector('textarea');
    function grow() {
      const last = rows().pop();
      if (!last || !text(last).value.trim()) return;
      const row = last.cloneNode(true);
      row.querySelectorAll('[name]').forEach((input) => {
        input.name = input.name.replace(/\d+/, (n) => Number(n) + 1);
        if (input.type === 'checkbox') input.checked = false;
      });
      const section = row.querySelector('select');
      if (section) section.value = last.querySelector('select').value;
      text(row).value = text(row).defaultValue = '';
      if (list.dataset.morePlaceholder) text(row).placeholder = list.dataset.morePlaceholder;
      last.after(row);
    }
    grow();
    list.addEventListener('input', grow);
    list.addEventListener('keydown', (e) => {
      const row = e.target.matches('textarea') && !e.isComposing && e.target.closest('li');
      if (!row || e.ctrlKey || e.metaKey) return;
      const boxes = [...list.querySelectorAll('li textarea')];
      const at = boxes.indexOf(e.target);
      if (e.key === 'Enter') {
        e.preventDefault();
        if (boxes[at + 1]) boxes[at + 1].focus();
      } else if (e.key === 'Backspace' && !e.target.value && boxes[at + 1] && row.matches('[data-row]')) {
        e.preventDefault();
        row.remove();
        (boxes[at - 1] || boxes[at + 1]).focus();
      }
    });
    list.addEventListener('paste', (e) => {
      const lines = e.clipboardData.getData('text/plain').split(/\r?\n/).map((line) => line.replace(BULLET, '').trim()).filter(Boolean);
      if (!e.target.closest('[data-row]') || lines.length < 2) return;
      e.preventDefault();
      e.target.setRangeText(lines.shift(), e.target.selectionStart, e.target.selectionEnd, 'end');
      lines.forEach((line) => {
        grow();
        text(rows().pop()).value = line;
      });
      e.target.dispatchEvent(new Event('input', { bubbles: true }));  // the page has something typed in it now
      text(rows().at(-2)).focus();
    });
  });
})();
