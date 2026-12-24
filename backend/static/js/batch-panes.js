/* Batches tab: opens a Batch beside the list and finds a student in it. Every panel is already on the page;
   without this script the links and the search load it. */
(() => {
  const split = document.querySelector("[data-batch-split]");
  if (!split) return;
  const links = [...split.querySelectorAll("[data-pane]")];
  const panes = [...split.querySelectorAll("[data-pane-id]")];
  const sets = [...split.querySelectorAll("[data-nav-set]")];
  const rows = [...split.querySelectorAll("[data-find], [data-student]")];
  const search = split.querySelector("[data-find-student]");
  const none = split.querySelector("[data-no-match]");
  const paneOf = (element) => element.closest("[data-pane-id]")?.dataset.paneId;
  const first = split.querySelector("[aria-current]")?.dataset.pane;

  function show(id, open) {
    panes.forEach((pane) => { pane.hidden = pane.dataset.paneId !== id; });
    links.forEach((link) => {
      if (link.dataset.pane !== id) link.removeAttribute("aria-current");
      else {
        link.setAttribute("aria-current", "true");
        link.scrollIntoView({ block: "nearest" });
      }
    });
    split.classList.toggle("is-open", open);
  }

  // The address names a panel by ?batch= or, in links from other pages, by the #id of it or of a student in it.
  function fromAddress() {
    const batch = new URLSearchParams(location.search).get("batch");
    const target = location.hash && document.getElementById(location.hash.slice(1));
    const wanted = (target && paneOf(target))
      || { new: "assign-students", "not-eligible": "not-eligible" }[batch] || `batch-${batch}`;
    const found = panes.some((pane) => pane.dataset.paneId === wanted);
    show(found ? wanted : first, found);
  }

  /* Marks the matching students, leaves only their panels in the list, and returns those panels in list order. */
  function find() {
    const needle = search.value.trim().toLowerCase();
    const matches = new Set();
    rows.forEach((row) => {
      const hit = needle !== "" && (row.dataset.find || row.dataset.student).toLowerCase().includes(needle);
      row.classList.toggle("is-found", hit);
      if (hit) matches.add(paneOf(row));
    });
    links.forEach((link) => { link.parentElement.hidden = needle !== "" && !matches.has(link.dataset.pane); });
    sets.forEach((set) => { set.hidden = needle !== "" && !set.querySelector("li:not([hidden]) > [data-pane]"); });
    none.hidden = needle === "" || matches.size > 0;
    return links.map((link) => link.dataset.pane).filter((id) => matches.has(id));
  }

  function toStudent() {  // a long list scrolls to the match
    split.querySelector("[data-pane-id]:not([hidden]) .is-found")?.scrollIntoView({ block: "nearest" });
  }

  function toPanel() {  // on a phone the list is gone now, so the reader moves to the panel
    if (search.offsetParent) return;
    panes.find((pane) => !pane.hidden).focus({ preventScroll: true });
    split.scrollIntoView({ block: "start" });
  }

  split.addEventListener("click", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey) return;
    const link = event.target.closest("[data-pane], [data-pane-list]");
    if (!link) return;
    event.preventDefault();
    history.pushState(null, "", link.href);
    if (link.dataset.pane) {
      show(link.dataset.pane, true);
      toPanel();
    } else {
      split.classList.remove("is-open");
      split.querySelector("[aria-current]")?.focus();
    }
  });
  search.addEventListener("input", () => {
    const matches = find();
    const current = split.querySelector("[aria-current]")?.dataset.pane;
    if (matches.length && !matches.includes(current)) show(matches[0], split.classList.contains("is-open"));
    toStudent();
  });
  search.form.addEventListener("submit", (event) => {
    event.preventDefault();
    const [match] = find();
    if (!match) return;
    history.pushState(null, "", links.find((link) => link.dataset.pane === match).href);
    show(match, true);
    toPanel();
    toStudent();
  });
  addEventListener("popstate", fromAddress);
  if (location.hash) fromAddress();
})();
