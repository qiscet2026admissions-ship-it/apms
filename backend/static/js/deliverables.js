(function () {
  function csrf(root) {
    var input = root.querySelector("[name=csrfmiddlewaretoken]");
    return input ? input.value : "";
  }

  // The save line: "Saving…", "Saved ✓" or the reason a save failed. data-state colours it.
  function status(root, text, state) {
    var node = root.querySelector("[data-save-status]");
    if (!node) return;
    node.textContent = text;
    node.dataset.state = state || "";
  }

  function keyFor(el) {
    if (!el.dataset.requestKey) el.dataset.requestKey = crypto.randomUUID();
    return el.dataset.requestKey;
  }

  var LABELS = { saved: "Saved", fixed: "Corrected" };
  var KIND_ICONS = { FILE: "ti-file-text", URL: "ti-link", EITHER: "ti-paperclip" };
  var READY = { accepted: true, fixed: true, saved: true, submitted: true };

  var work = document.querySelector("[data-deliverable-work]");
  if (work) {
    var pending = 0;
    work.addEventListener("change", function (event) {
      var item = event.target.closest("[data-requirement]");
      if (!item || !event.target.matches("input[type=file]")) return;
      var chosen = item.querySelector("[data-chosen]");
      if (chosen && event.target.files && event.target.files.length) chosen.textContent = event.target.files[0].name + " · saving…";
      saveItem(item, event.target);
    });
    work.addEventListener("focusout", function (event) {
      if (!event.target.matches("[data-url], [data-note]")) return;
      var item = event.target.closest("[data-requirement]");
      if (item) saveItem(item, event.target);
    });
    // A file dragged over a drop area lights it up; the file input underneath takes the drop.
    ["dragenter", "dragover"].forEach(function (type) {
      work.addEventListener(type, function (event) {
        var drop = event.target.closest && event.target.closest("[data-drop]");
        if (drop) drop.classList.toggle("is-over", true);
      });
    });
    ["dragleave", "drop"].forEach(function (type) {
      work.addEventListener(type, function (event) {
        var drop = event.target.closest && event.target.closest("[data-drop]");
        if (drop) drop.classList.toggle("is-over", false);
      });
    });
    work.addEventListener("submit", function (event) {
      var form = event.target;
      if (form.matches("[data-item-form]")) {
        event.preventDefault();
        saveItem(form.closest("[data-requirement]"), form);
      }
      if (form.matches("[data-submit-form]")) {
        var failed = work.querySelector("[data-save-failed]");
        if (failed) {
          event.preventDefault();
          status(work, failed.dataset.saveFailed || "Retry", "error");
          return;
        }
        if (pending > 0) {
          event.preventDefault();
          status(work, "Saving…", "saving");
          var wait = setInterval(function () {
            if (pending === 0) {
              clearInterval(wait);
              var blocked = work.querySelector("[data-save-failed]");
              if (blocked) {
                status(work, blocked.dataset.saveFailed || "Retry", "error");
                return;
              }
              form.requestSubmit();
            }
          }, 200);
        }
      }
    });
    var primary = work.querySelector("[data-primary]");
    if (primary) {
      primary.addEventListener("click", function (event) {
        var action = primary.dataset.action;
        if (action === "submit" || action === "resubmit") {
          if (primary.type === "button") {
            var submitForm = work.querySelector("[data-submit-form]");
            if (submitForm) {
              event.preventDefault();
              submitForm.requestSubmit();
            }
          }
          return;
        }
        if (primary.type !== "button") return;
        // Upload, Add link and Fix take the Batch to the item that needs them, ready to choose a file or type a link.
        var focus = document.getElementById("deliverable-focus");
        if (!focus) return;
        var target = null;
        if (action === "link") target = focus.querySelector("[data-url]");
        else if (action !== "view") target = focus.querySelector("input[type=file]") || focus.querySelector("[data-url]");
        focus.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
        if (target) target.focus({ preventScroll: true });
      });
    }

    function reducedMotion() {
      return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    }

    // After a file or link saves, the row, its tile and the required-items meter say so without a reload.
    function markSaved(item, source, fileName, url) {
      var state = item.dataset.status === "correction" || item.dataset.status === "fixed" ? "fixed" : "saved";
      item.dataset.status = state;
      var text = item.querySelector("[data-status-text]");
      if (text) text.textContent = LABELS[state];
      var icon = item.querySelector("[data-item-icon]");
      if (icon) icon.className = "ti " + (KIND_ICONS[item.dataset.kind] || "ti-file-text");
      var name = item.querySelector("[data-file-name]");
      var chosen = item.querySelector("[data-chosen]");
      if (name && (fileName || url)) {
        name.textContent = fileName || url;
        if (url) name.href = url;
        else if (name.removeAttribute) name.removeAttribute("href");
        var meta = name.parentNode && name.parentNode.querySelector ? name.parentNode.querySelector(".ms-file-meta") : null;
        if (meta) meta.textContent = "Saved just now";
        if (chosen) chosen.textContent = "";
      } else if (chosen && fileName) {
        chosen.textContent = fileName + " saved";
      }
      var meter = work.querySelector("[data-meter]");
      if (!meter) return;
      var part = meter.querySelector('[data-meter-for="' + item.dataset.requirement + '"]');
      if (part) part.dataset.status = state;
      var parts = meter.querySelectorAll("[data-meter-for]");
      var ready = 0;
      parts.forEach(function (one) { if (READY[one.dataset.status]) ready += 1; });
      var label = meter.querySelector("[data-meter-label]");
      if (label && meter.dataset.meterText) label.textContent = ready + meter.dataset.meterText;
    }

    function saveItem(item, source) {
      if (!item) return;
      var data = new FormData();
      data.append("progress", work.dataset.progress);
      data.append("requirement", item.dataset.requirement);
      data.append("revision", item.dataset.revision || "0");
      data.append("request_key", keyFor(item));
      var note = item.querySelector("[data-note]");
      if (note) data.append("note", note.value);
      var link = item.querySelector("[data-url]");
      var file = item.querySelector("input[type=file]");
      var fileName = "";
      var url = "";
      if (file && source && source.type === "file") {
        if (!file.files.length) {
          status(work, "Choose " + (item.querySelector("h3") ? item.querySelector("h3").textContent : "the file") + " again", "error");
          return;
        }
        data.append("file", file.files[0]);
        fileName = file.files[0].name || "";
      } else if (link && link.value.trim()) {
        url = link.value.trim();
        data.append("url", url);
      }
      pending += 1;
      status(work, "Saving…", "saving");
      fetch(work.dataset.saveUrl, {
        method: "POST",
        headers: { "X-CSRFToken": csrf(work), "X-Autosave": "1" },
        body: data
      }).then(function (response) {
        return response.json().then(function (body) {
          if (!response.ok || body.ok === false) throw body;
          return body;
        });
      }).then(function (body) {
        delete item.dataset.saveFailed;
        item.dataset.requestKey = "";
        if (body.revision) item.dataset.revision = body.revision;
        var revision = item.querySelector("[name=revision]");
        if (revision && body.revision) revision.value = body.revision;
        if (body.draft_revision) {
          work.dataset.draftRevision = body.draft_revision;
          var expected = work.querySelector("[data-expected-revision]");
          if (expected) expected.value = body.draft_revision;
        }
        var button = work.querySelector("[data-primary]");
        if (button && body.primary_label) {
          button.textContent = body.primary_label;
          button.dataset.action = body.primary_action || "";
        }
        if (!body.conflict && (fileName || url)) markSaved(item, source, fileName, url);
        status(work, body.conflict ? "Choose which edit to keep" : "Saved ✓", body.conflict ? "error" : "saved");
        if (body.conflict) window.location.reload();
      }).catch(function (body) {
        var message = (body && body.error) || "Retry";
        item.dataset.saveFailed = message;
        var chosen = item.querySelector("[data-chosen]");
        if (chosen) chosen.textContent = "";
        status(work, message, "error");
      }).finally(function () {
        pending -= 1;
      });
    }
  }

  var review = document.querySelector("[data-review]");
  if (!review) return;
  var wide = window.matchMedia ? window.matchMedia("(min-width: 992px)") : null;

  // One document at a time: the tab, its panel and its decision are selected together.
  function selectDoc(id, options) {
    var shown = null;
    review.querySelectorAll("[data-doc-panel]").forEach(function (panel) {
      panel.hidden = panel.dataset.docPanel !== id;
      if (!panel.hidden) shown = panel;
    });
    review.querySelectorAll('[role="tab"][data-doc]').forEach(function (tab) {
      var on = tab.dataset.doc === id;
      tab.setAttribute("aria-selected", on ? "true" : "false");
      tab.tabIndex = on ? 0 : -1;
      if (on && options && options.focusTab) tab.focus();
    });
    review.querySelectorAll("[data-decide-for]").forEach(function (row) {
      row.classList.toggle("is-active", row.dataset.decideFor === id);
    });
    if (shown && options && options.reveal && wide && !wide.matches) {
      shown.scrollIntoView({ block: "start", behavior: "smooth" });
    }
  }

  review.addEventListener("click", function (event) {
    var trigger = event.target.closest("[data-doc]");
    if (!trigger) return;
    selectDoc(trigger.dataset.doc, { reveal: trigger.getAttribute("role") !== "tab" });
  });
  review.addEventListener("keydown", function (event) {
    var tab = event.target.closest('[role="tab"][data-doc]');
    if (!tab) return;
    var tabs = Array.prototype.slice.call(review.querySelectorAll('[role="tab"][data-doc]'));
    var index = tabs.indexOf(tab);
    var next = null;
    if (event.key === "ArrowRight") next = tabs[(index + 1) % tabs.length];
    else if (event.key === "ArrowLeft") next = tabs[(index - 1 + tabs.length) % tabs.length];
    else if (event.key === "Home") next = tabs[0];
    else if (event.key === "End") next = tabs[tabs.length - 1];
    if (!next) return;
    event.preventDefault();
    selectDoc(next.dataset.doc, { focusTab: true });
  });
  // Working on a decision shows its document.
  review.addEventListener("focusin", function (event) {
    var row = event.target.closest("[data-decide-for]");
    if (row && !row.classList.contains("is-active")) selectDoc(row.dataset.decideFor);
  });
  review.addEventListener("change", function (event) {
    if (event.target.matches("[data-outcome]") && event.target.value === "CORRECTION") {
      var row = event.target.closest("[data-outcome-row]");
      var feedback = row && row.querySelector("[data-feedback]");
      if (feedback && !feedback.value.trim()) feedback.focus();
    }
    refreshActions();
    savePrivate(event);
  });
  review.addEventListener("input", function (event) {
    if (event.target.matches("[data-feedback]")) refreshActions();
  });
  review.addEventListener("focusout", function (event) {
    if (event.target.matches("[data-feedback]")) savePrivate(event);
  });

  function outcomeOf(row) {
    var checked = row.querySelector("[data-outcome]:checked");
    return checked ? checked.value : "";
  }

  function savePrivate(event) {
    var row = event.target.closest("[data-outcome-row]");
    if (!row) return;
    var data = new FormData();
    data.append("requirement", row.dataset.requirement);
    data.append("outcome", outcomeOf(row));
    data.append("feedback", (row.querySelector("[data-feedback]") || {}).value || "");
    data.append("request_key", keyFor(row));
    status(review, "Saving…", "saving");
    fetch(review.dataset.saveUrl, {
      method: "POST",
      headers: { "X-CSRFToken": csrf(review), "X-Autosave": "1" },
      body: data
    }).then(function (response) {
      return response.json().then(function (body) {
        if (!response.ok || body.ok === false) throw body;
        row.dataset.requestKey = "";
        status(review, "Saved ✓", "saved");
        refreshActions();
      });
    }).catch(function (body) {
      status(review, (body && body.error) || "Retry", "error");
    });
  }

  function hint(icon, text, tone) {
    var node = review.querySelector("[data-decision-hint]");
    if (!node) return;
    node.textContent = "";
    var mark = document.createElement("i");
    mark.className = "ti " + icon;
    mark.setAttribute("aria-hidden", "true");
    node.appendChild(mark);
    node.appendChild(document.createTextNode(text));
    node.dataset.tone = tone || "";
  }

  function refreshActions() {
    var rows = review.querySelectorAll("[data-outcome-row]");
    var undecided = 0;
    var corrections = 0;
    var missingFeedback = null;
    rows.forEach(function (row) {
      var outcome = outcomeOf(row);
      var feedback = ((row.querySelector("[data-feedback]") || {}).value || "").trim();
      var dot = review.querySelector('[data-dot="' + row.dataset.requirement + '"]');
      if (dot) dot.dataset.state = outcome;
      var lacking = outcome === "CORRECTION" && !feedback;
      row.classList.toggle("needs-feedback", lacking);
      row.classList.toggle("shows-feedback", outcome === "CORRECTION" || !!feedback);
      if (!outcome) undecided += 1;
      if (outcome === "CORRECTION") corrections += 1;
      if (lacking && !missingFeedback) missingFeedback = row.dataset.name || "this item";
    });
    // Nothing left to decide (every item was accepted before): the server's buttons stand.
    if (!rows.length) return;
    var approve = !undecided && !corrections;
    var returning = corrections > 0 && !missingFeedback;
    var approveButton = review.querySelector("[data-approve]");
    var returnButton = review.querySelector("[data-return]");
    if (approveButton) approveButton.disabled = !approve;
    if (returnButton) returnButton.disabled = !returning;
    if (missingFeedback) hint("ti-message-2", "Say what to change in " + missingFeedback + " to return it.", "bad");
    else if (returning) hint("ti-arrow-back-up", corrections + (corrections === 1 ? " correction" : " corrections") + " ready. Return & Next sends your feedback to the Batch.", "bad");
    else if (approve) hint("ti-circle-check", "Every item is accepted. Approve & Next tells the Batch.", "ok");
    else hint("ti-list-check", undecided + " of " + rows.length + (rows.length === 1 ? " item" : " items") + " still to mark: accept or ask for a correction.", "");
  }

  refreshActions();
})();
