/* Role-aware startup briefing. All feed text is rendered with textContent. */
(function () {
  const panel = document.getElementById('startup-updates');
  const bs = window.bootstrap || window.tabler;
  if (!panel || !bs) return;
  const compact = panel.dataset.compact === 'true';
  const modal = bs.Modal.getOrCreateInstance(panel);
  const body = panel.querySelector('[data-updates-body]');
  const timer = panel.querySelector('[data-updates-timer]');
  const progress = panel.querySelector('[data-updates-progress]');
  const keep = panel.querySelector('[data-updates-keep]');
  const triggers = document.querySelectorAll('[data-updates-open]');
  let interval = null, automatic = false, busy = false, returnFocus = null, role = null;
  const duration = 40000;
  const compactTitles = {attention: 'Tasks', events: 'Review sessions'};

  function element(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function localLink(value) {
    return typeof value === 'string' && /^\/(?!\/)/.test(value) && !value.includes('\\');
  }
  function compactContext(text) {
    return text.replace(/\b([IV]+) Year\s*·\s*([^·]+)\s*·\s*Section\s+([^·]+)/g, '$1 $2 $3').trim();
  }
  function metadata(item, group, content) {
    let parts = compactContext(item.detail || '').split(/\s*·\s*/).filter(Boolean);
    if (group.key === 'events' && /^\d{1,2}\s+[A-Za-z]{3}$/.test(parts[0] || '')) parts.shift();
    const joined = [];
    parts.forEach(part => {
      if (joined.length && (/^Batch \d+$/.test(part) || /^\d{1,2}:\d{2}\s*[AP]M$/i.test(part))) {
        joined[joined.length - 1] += ' · ' + part;
      } else joined.push(part);
    });
    parts = joined;
    if (group.key === 'events' && item.title.includes(' · ')) {
      parts.unshift(compactContext(item.title.split(' · ').slice(1).join(' · ')));
    }
    const status = parts.filter(p => /^(Overdue|Due soon|Pending|Unread)$/.test(p));
    parts = [...status, ...parts.filter(p => !status.includes(p))];
    if (!parts.length) return;
    const chips = element('div', 'updates-item-meta');
    parts.forEach(part => {
      const state = /^(Overdue|Due soon|Pending|Unread)$/.test(part);
      const chip = element('span', 'updates-meta-chip' + (state ? ' updates-meta-status' : ''), part);
      chip.title = part;
      chips.appendChild(chip);
    });
    content.appendChild(chips);
  }
  function render(data) {
    body.replaceChildren();
    const roleLabel = panel.querySelector('[data-updates-role]');
    if (roleLabel) roleLabel.textContent = data.role_label;
    let count = 0;
    data.groups.forEach(group => {
      if (!group.items.length) return;
      count += group.items.length;
      const section = element('section', 'updates-section');
      const category = {attention: ['alert-circle', 'Attention'], events: ['calendar-event', 'Events'], announcements: ['speakerphone', 'News']}[group.key] || ['bell', group.title];
      const heading = element('div', 'updates-section-heading');
      const label = (compact && compactTitles[group.key]) || group.title;
      const title = element('h3', 'updates-section-title', label);
      if (!compact) title.appendChild(element('span', 'updates-section-count', String(group.count)));
      heading.appendChild(title);
      if (group.count > group.items.length && localLink(group.link)) {
        const all = element('a', 'updates-view-all', 'All →');
        all.href = group.link;
        all.setAttribute('aria-label', 'View all ' + label.toLowerCase());
        heading.appendChild(all);
      }
      section.appendChild(heading);
      const list = element('ul', 'updates-list');
      group.items.forEach(item => {
        const severity = ['danger', 'warning', 'success', 'info'].includes(item.level) ? item.level : 'info';
        const li = element('li', 'updates-item updates-' + severity);
        const clickable = localLink(item.link);
        const row = element(clickable ? 'a' : 'div', 'updates-item-link');
        if (clickable) row.href = item.link;
        row.setAttribute('aria-label', [item.title, item.detail].filter(Boolean).join('. '));
        row.title = [item.title, item.detail].filter(Boolean).join(' · ');
        const icon = element('span', 'updates-item-icon');
        const date = group.key === 'events' && (item.detail || '').match(/^(\d{1,2})\s+([A-Za-z]{3})/);
        if (date) {
          icon.className += ' updates-calendar';
          icon.setAttribute('aria-hidden', 'true');
          icon.appendChild(element('span', 'updates-calendar-month', date[2]));
          icon.appendChild(element('strong', 'updates-calendar-day', date[1]));
        } else {
          const glyph = element('i', 'ti ti-' + category[0]);
          glyph.setAttribute('aria-hidden', 'true');
          icon.appendChild(glyph);
        }
        row.appendChild(icon);
        const content = element('div', 'updates-item-content');
        const headline = group.key === 'events' ? item.title.split(' · ')[0] : item.title;
        content.appendChild(element('span', 'updates-item-title', headline));
        metadata(item, group, content);
        row.appendChild(content);
        if (clickable) {
          const arrow = element('i', 'ti ti-chevron-right updates-arrow');
          arrow.setAttribute('aria-hidden', 'true');
          row.appendChild(arrow);
        }
        li.appendChild(row);
        list.appendChild(li);
      });
      section.appendChild(list);
      body.appendChild(section);
    });
    if (!count) {
      if (compact) {
        body.appendChild(element('p', 'text-secondary mb-0', 'No updates.'));
        return;
      }
      const empty = element('div', 'updates-empty');
      const icon = element('i', 'ti ti-circle-check');
      icon.setAttribute('aria-hidden', 'true');
      empty.appendChild(icon);
      empty.appendChild(element('h3', '', 'All caught up'));
      body.appendChild(empty);
    }
  }
  function stopTimer() {
    clearInterval(interval);
    interval = null;
  }
  function stayOpen() {
    stopTimer();
    if (compact) return;
    timer.textContent = 'Open until you close it';
    keep.hidden = true;
    progress.style.width = '100%';
    progress.parentElement.hidden = true;
  }
  async function open(isAutomatic, trigger) {
    if (busy || panel.classList.contains('show')) return;
    busy = true;
    triggers.forEach(button => { button.disabled = true; });
    try {
      const response = await fetch(panel.dataset.url, { credentials: 'same-origin', cache: 'no-store' });
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw new Error('Unavailable');
      const data = await response.json();
      if (isAutomatic && !data.auto_show) return;
      // Do not interrupt another dialog opened while the feed was loading.
      if (document.querySelector('.modal.show, .offcanvas.show')) return;
      render(data);
      role = data.role;
      automatic = isAutomatic;
      returnFocus = trigger || document.activeElement;
      if (!compact) {
        timer.textContent = isAutomatic ? 'Closes in 40s' : 'Open until you close it';
        keep.hidden = !isAutomatic;
        progress.parentElement.hidden = !isAutomatic;
        progress.style.width = '100%';
      }
      modal.show();
    } catch (_) {
      // Automatic updates never prevent using the page. Manual requests can retry.
      if (!isAutomatic) {
        const message = compact ? 'Updates unavailable.' : 'Updates could not be loaded. Close this window and try again.';
        body.replaceChildren(element('p', 'text-secondary mb-0', message));
        automatic = false;
        returnFocus = trigger;
        stayOpen();
        modal.show();
      }
    } finally {
      busy = false;
      triggers.forEach(button => { button.disabled = false; });
    }
  }
  panel.addEventListener('shown.bs.modal', () => {
    if (!automatic) return;
    const expires = Date.now() + duration;
    stopTimer();
    interval = setInterval(() => {
      const left = Math.max(0, expires - Date.now());
      timer.textContent = 'Closes in ' + Math.ceil(left / 1000) + 's';
      progress.style.width = (left / duration * 100) + '%';
      if (!left) { stopTimer(); modal.hide(); }
    }, 200);
    fetch(panel.dataset.url, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'X-CSRFToken': panel.dataset.csrf }, body: new URLSearchParams({ role }),
    }).catch(() => {});
  });
  panel.addEventListener('hide.bs.modal', stopTimer);
  panel.addEventListener('hidden.bs.modal', () => {
    if (returnFocus && returnFocus.isConnected && typeof returnFocus.focus === 'function') returnFocus.focus();
  });
  keep?.addEventListener('click', stayOpen);
  triggers.forEach(button => button.addEventListener('click', () => open(false, button)));
  if (!compact && panel.dataset.auto === 'true') open(true);
})();
