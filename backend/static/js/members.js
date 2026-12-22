/* Add and Remove on the Section page. Without this script the same links open the full pages. */
(() => {
  const add = document.getElementById("add-dialog");
  const remove = document.getElementById("remove-dialog");
  if (!add || !remove) return;
  const search = add.querySelector("#add-search");
  const rows = [...add.querySelectorAll(".add-list > li")];
  const none = add.querySelector(".add-none");
  let batch = "";
  let page = "";

  const elsewhere = (roll) => `${page}&roll=${encodeURIComponent(roll)}#find-student`;

  function filter() {
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    rows.forEach((row) => {
      row.hidden = row.dataset.in === batch || !words.every((word) => row.dataset.find.includes(word));
      shown += !row.hidden;
    });
    none.hidden = shown > 0;
    none.querySelector("a").hidden = !words.length;
    none.querySelector("a").href = elsewhere(search.value.trim());
  }

  document.addEventListener("click", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey) return;
    const link = event.target.closest("a[data-add], a[data-remove]");
    if (!link) return;
    event.preventDefault();
    const dialog = link.dataset.add ? add : remove;
    dialog.querySelector("[data-batch-no]").textContent = link.dataset.batch;
    if (link.dataset.add) {
      batch = link.dataset.add;
      page = link.href;
      add.querySelector("form").action = link.dataset.action;
      add.querySelectorAll("[data-move]").forEach((a) => { a.href = `${a.dataset.move}&to=${batch}`; });
      add.querySelectorAll("[data-roll]").forEach((a) => { a.href = elsewhere(a.dataset.roll); });
      search.value = "";
      filter();
    } else {
      remove.querySelector("form").action = link.href;
      remove.querySelector("[name=student]").value = link.dataset.remove;
      remove.querySelector("[data-name]").textContent = link.dataset.name;
      remove.querySelector("#remove-reason").value = "";
    }
    dialog.showModal();
    if (dialog === add) search.focus();
  });

  search.addEventListener("input", filter);
  // Enter adds the only match; with several it must not pick one for the Mentor.
  search.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    const matches = rows.filter((row) => !row.hidden);
    if (matches.length === 1) matches[0].querySelector("a, button")?.click();
  });
  remove.querySelector("#remove-reason").addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();  // the form's first button is Detained
    remove.querySelector("[value=OTHER]").click();
  });
  [add, remove].forEach((dialog) => {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog || event.target.closest("[data-close]")) dialog.close();
    });
  });
})();
