// The menu strip (includes/sidebar.html). Its areas are <details>, so they open without this script too. The script
// stands a panel beside its button, lets things move to their new place instead of jumping, closes the panel again, and
// puts the pin on a chosen page at once, because loading it can take a moment.
(() => {
  const strip = document.querySelector('.menu-strip');
  if (!strip) return;
  const menu = strip.parentElement;
  const places = [...strip.children];
  const areas = [...strip.querySelectorAll('details')];
  const cells = [...strip.querySelectorAll('.menu-cell')];
  const phone = matchMedia('(max-width: 991.98px)');
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  const run = (element, frames, duration = 200) => element.animate(frames, { duration, easing: 'cubic-bezier(.2, .8, .2, 1)' });
  const openArea = () => areas.find(area => area.open);
  // On a phone More stands in for the areas behind it.
  const holds = (place, item) => place.contains(item) || (place.matches('.menu-more') && !!item.closest('.is-behind-more'));
  const buttonOf = area => places.filter(place => holds(place, area)).map(place => place.querySelector('.menu-button')).find(button => button.offsetParent);

  // The pin sits on the open area, else on the area this page belongs to.
  function light() {
    const area = openArea();
    places.forEach(place => place.classList.toggle('is-lit', area ? holds(place, area) : place.matches('.is-here')));
  }

  const land = item => run(item.querySelector('.menu-pin'), [{ scale: 1.3, opacity: 0 }, { opacity: 1, offset: .3 }, { scale: 1, opacity: 1 }]);
  const spots = () => places.map(place => {
    const button = place.querySelector('.menu-button');
    const box = button.getBoundingClientRect();
    return { button, x: box.x + box.width / 2, y: box.y + box.height / 2, lit: place.matches('.is-lit') };
  });
  // The lit button takes more room, so the others slide to where the change leaves them. Only the buttons move: a moving
  // list item would carry the panel inside it along.
  function change(apply, move = true) {
    const before = spots();
    strip.getAnimations({ subtree: true }).forEach(animation => animation.cancel());
    apply();
    light();
    if (!move || calm.matches) return;
    spots().forEach(({ button, x, y, lit }, i) => {
      const was = before[i];
      if (x !== was.x || y !== was.y) run(button, [{ translate: `${was.x - x}px ${was.y - y}px` }, { translate: '0 0' }]);
      if (lit && !was.lit) land(button);
      if (was.lit && !lit) run(button.querySelector('.menu-icon'), [{ scale: 1.35 }, { scale: 1 }]);
    });
  }

  function stand(area) {
    const panel = area.querySelector('.menu-panel');
    const top = Math.max(8, Math.min(area.getBoundingClientRect().top, innerHeight - 10 - panel.offsetHeight));
    panel.style.top = phone.matches ? '' : `${top}px`;
    return panel;
  }

  function show(area, move = true) {
    const old = openArea()?.querySelector('.menu-panel').getBoundingClientRect();
    change(() => areas.forEach(other => { other.open = other === area; }), move);
    if (!area) return;
    const panel = stand(area);
    if (!move || calm.matches) return;
    const list = panel.querySelector('.menu-pages');
    if (phone.matches) {
      if (!old) run(panel, [{ translate: '0 40px', opacity: 0 }, { translate: '0 0', opacity: 1 }]);
      return;
    }
    const box = panel.getBoundingClientRect();
    if (old) {
      const size = ({ top, width, height }) => ({ top: `${top}px`, width: `${width}px`, height: `${height}px` });
      run(panel, [size(old), size(box)]);
      run(list, [{ opacity: 0 }, { opacity: 1 }], 170);
      return;
    }
    const button = area.getBoundingClientRect();
    const middle = button.top + button.height / 2 - box.top;
    run(panel, [
      { clipPath: `inset(${Math.max(0, middle - 30)}px 100% ${Math.max(0, box.height - middle - 30)}px 0)` },
      { clipPath: 'inset(-10px -60px -70px 0)' },  // past its edges, so the shadow comes with it
    ], 210);
    run(list, [{ translate: '-14px 0', opacity: 0 }, { translate: '0 0', opacity: 1 }], 240);
  }

  function close(focus) {
    const area = openArea();
    if (!area) return;
    show(null);
    if (focus) buttonOf(area).focus();
  }

  const start = { here: places.filter(place => place.matches('.is-here')), lit: cells.filter(cell => cell.matches('.is-lit')) };
  function mark(here, lit) {
    places.forEach(place => place.classList.toggle('is-here', here(place)));
    cells.forEach(cell => cell.classList.toggle('is-lit', lit(cell)));
  }
  const unmark = () => mark(place => start.here.includes(place), cell => start.lit.includes(cell));

  document.addEventListener('click', event => {
    const summary = event.target.closest('.menu-strip summary');
    const button = event.target.closest('.menu [data-area]');
    const page = event.target.closest('.menu-strip a');
    if (summary) {
      event.preventDefault();  // opened here, so everything moves in the same frame
      const area = summary.parentElement;
      if (area.open) return close();
      show(area);
      if (!event.detail) area.querySelector('.menu-cell').focus();  // the keyboard goes on to the pages
    } else if (button) {
      const area = document.getElementById(button.dataset.area);
      show(area);
      area.querySelector('.menu-back, .menu-cell').focus();  // the button that had the focus is gone
    } else if (page) {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const chosen = page.matches('.menu-cell:not(.is-lit)');
      change(() => {
        mark(place => holds(place, page), cell => cell === page);
        if (page.matches('.menu-button')) areas.forEach(area => { area.open = false; });
      });
      if (chosen && !calm.matches) land(page);
      // The page may ask about unsaved changes, and the reader may stay.
      addEventListener('beforeunload', leaving => setTimeout(() => { if (leaving.defaultPrevented) change(unmark); }), { once: true });
    } else if (!event.target.closest('.menu-panel')) close();
  });

  document.addEventListener('keydown', event => {
    const area = openArea();
    if (!area) return;
    if (event.key === 'Escape') return close(true);
    const step = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1] }[event.key];
    if (!step || !menu.contains(document.activeElement)) return;
    event.preventDefault();
    const items = [...area.querySelectorAll('.menu-cell')];
    const at = items.indexOf(document.activeElement);
    if (at < 0) return items[0].focus();
    if (step[0]) return items[at + step[0]]?.focus();
    // Up and down: the nearest row on that side, then the nearest cell in it.
    const middle = item => { const box = item.getBoundingClientRect(); return { item, x: box.x + box.width / 2, y: box.y }; };
    const from = middle(items[at]);
    items.map(middle).filter(cell => (cell.y - from.y) * step[1] > 1)
      .sort((a, b) => Math.abs(a.y - from.y) - Math.abs(b.y - from.y) || Math.abs(a.x - from.x) - Math.abs(b.x - from.x))[0]?.item.focus();
  });

  // Tabbing on into the page closes it, and so does a click into a document shown on the page.
  menu.addEventListener('focusout', () => setTimeout(() => {
    if (document.activeElement !== document.body && !menu.contains(document.activeElement)) close();
  }));
  addEventListener('resize', () => { if (openArea()) stand(openArea()); });
  phone.addEventListener('change', () => show(null, false));

  // The Back button can bring this page back as it was left.
  addEventListener('pagehide', () => { unmark(); show(null, false); });

  // Opened while this script was still loading: the browser left the panel at the top of the screen.
  if (openArea()) show(openArea(), false);
})();
