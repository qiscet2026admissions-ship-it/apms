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

  // The Milestones tab: each checklist row saves itself. "+ Upload" is the file picker, a chosen or dropped file
  // saves at once, a link or note saves when the field is left. The server sends back the row and the status line,
  // so the page shows the new state without a reload, and Submit for Approval appears once every required item is in.
  var work = document.querySelector("[data-deliverable-work]");
  if (work) {
    var pending = 0;
    work.addEventListener("change", function (event) {
      if (!event.target.matches("input[type=file]")) return;
      var item = event.target.closest("[data-requirement]");
      var files = event.target.files;
      if (!item || !files || !files.length) return;
      rowError(item, "");
      saveItem(item, event.target);
    });
    work.addEventListener("focusout", function (event) {
      if (!event.target.matches("[data-url], [data-note]")) return;
      if (event.target.value === event.target.defaultValue) return;  // nothing new to save
      var item = event.target.closest("[data-requirement]");
      if (item) saveItem(item, event.target);
    });
    // A file dragged onto a row that takes files is that row's upload.
    function dropRow(event) {
      var item = event.target.closest && event.target.closest("[data-requirement]");
      return item && item.querySelector("input[type=file]") ? item : null;
    }
    work.addEventListener("dragover", function (event) {
      var item = dropRow(event);
      if (!item) return;
      event.preventDefault();
      item.classList.toggle("is-over", true);
    });
    work.addEventListener("dragleave", function (event) {
      var item = dropRow(event);
      if (item && !item.contains(event.relatedTarget)) item.classList.toggle("is-over", false);
    });
    work.addEventListener("drop", function (event) {
      var item = dropRow(event);
      if (!item) return;
      event.preventDefault();
      item.classList.toggle("is-over", false);
      var input = item.querySelector("input[type=file]");
      if (!event.dataTransfer || !event.dataTransfer.files.length) return;
      input.files = event.dataTransfer.files;
      input.dispatchEvent(new Event("change", { bubbles: true }));
    });
    work.addEventListener("submit", function (event) {
      var form = event.target;
      if (form.matches("[data-item-form]")) {  // Enter in a link field saves it, and so does a file "From Workspace"
        event.preventDefault();
        var picked = event.submitter && event.submitter.closest(".fw") ? event.submitter : null;
        if (picked) {
          picked.closest(".fw").querySelector("summary").focus();
          picked.closest(".fw").open = false;
        }
        saveItem(form.closest("[data-requirement]"), picked || form.querySelector("[data-url]"));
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
        if ((action === "submit" || action === "resubmit") && primary.type === "button") {
          var submitForm = work.querySelector("[data-submit-form]");
          if (submitForm) {
            event.preventDefault();
            submitForm.requestSubmit();
          }
        }
      });
    }

    // The reason a save failed, under the item it belongs to. False when the row has no place for it.
    function rowError(item, message) {
      var node = item.querySelector("[data-row-error]");
      if (!node) return false;
      node.textContent = message;
      node.hidden = !message;
      return true;
    }

    function parse(html) {
      var holder = document.createElement("template");
      holder.innerHTML = html.trim();
      return holder.content.firstElementChild;
    }

    // Swap in the server's copy of a row, part by part. A part holding the field being typed in stays as it is;
    // a focused file picker is swapped and focused again.
    function refreshRow(item, html) {
      var fresh = parse(html);
      if (!fresh) return;
      item.dataset.status = fresh.dataset.status;
      item.querySelectorAll("[data-slot]").forEach(function (old) {
        var replacement = fresh.querySelector('[data-slot="' + old.dataset.slot + '"]');
        var focused = document.activeElement;
        var holds = focused && old.contains(focused);
        var list = holds && focused.closest(".fw");
        if (!replacement || (holds && !list && focused.type !== "file")) return;
        old.replaceWith(replacement);
        if (list && replacement.querySelector(".fw summary")) replacement.querySelector(".fw summary").focus({ preventScroll: true });
        if (holds && focused.id) {
          var again = document.getElementById(focused.id);
          if (again) again.focus({ preventScroll: true });
        }
      });
    }

    function showSubmit(action, label) {
      var form = work.querySelector("[data-submit-form]");
      var button = work.querySelector("[data-primary]");
      var foot = work.querySelector("[data-submit-foot]");
      var ready = action === "submit" || action === "resubmit";
      if (form) form.hidden = !ready;
      if (foot) foot.classList.toggle("is-ready", ready);  // keeps the bar in view
      if (button && ready) {
        button.textContent = action === "resubmit" ? "Resubmit for Approval" : "Submit for Approval";
        if (button.type === "button" && label) button.textContent = label;
      }
      if (button) button.dataset.action = action || "";
    }

    function saveItem(item, source) {
      if (!item) return;
      var name = item.dataset.name || (item.querySelector("h3") ? item.querySelector("h3").textContent : "the file");
      var data = new FormData();
      data.append("progress", work.dataset.progress);
      data.append("requirement", item.dataset.requirement);
      data.append("revision", item.dataset.revision || "0");
      data.append("request_key", keyFor(item));
      var note = item.querySelector("[data-note]");
      if (note) data.append("note", note.value);
      var link = item.querySelector("[data-url]");
      var file = item.querySelector("input[type=file]");
      if (source && source.name === "workspace_file") {
        data.append("workspace_file", source.value);
      } else if (file && source && source.type === "file") {
        if (!file.files.length) {
          status(work, "Choose " + name + " again", "error");
          return;
        }
        data.append("file", file.files[0]);
      } else if (link && link.value.trim()) {
        data.append("url", link.value.trim());
      }
      pending += 1;
      item.classList.toggle("is-saving", true);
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
        rowError(item, "");
        item.dataset.requestKey = "";
        if (body.revision) item.dataset.revision = body.revision;
        var revision = item.querySelector("[name=revision]");
        if (revision && body.revision) revision.value = body.revision;
        if (note) note.defaultValue = note.value;
        if (link) link.defaultValue = link.value;
        if (body.draft_revision) {
          work.dataset.draftRevision = body.draft_revision;
          var expected = work.querySelector("[data-expected-revision]");
          if (expected) expected.value = body.draft_revision;
        }
        if (body.primary_action !== undefined) showSubmit(body.primary_action, body.primary_label);
        if (body.row_html) refreshRow(item, body.row_html);
        var line = work.querySelector("[data-status-line]");
        if (line && body.status_html) {
          var fresh = parse(body.status_html);
          if (fresh) line.replaceWith(fresh);
        }
        var step = work.querySelector("[data-step-open]");
        if (step && body.step_html) {
          var freshStep = parse(body.step_html);
          if (freshStep) step.replaceWith(freshStep);
        }
        status(work, body.conflict ? "Choose which edit to keep" : "Saved ✓", body.conflict ? "error" : "saved");
        if (body.conflict) window.location.reload();
      }).catch(function (body) {
        var message = (body && body.error) || "Not saved. Try again.";
        item.dataset.saveFailed = message;
        status(work, rowError(item, message) ? "Not saved" : message, "error");
      }).finally(function () {
        pending -= 1;
        item.classList.toggle("is-saving", false);
      });
    }
  }

  var review = document.querySelector("[data-review]");
  if (!review) return;

  // Edge's PDF viewer fits "page width" to the whole window rather than its frame, so PDFs there open at a zoom that
  // fits the frame: a US Letter page is 816px wide at 100%, and the viewer keeps a margin around it.
  (function fitPdfs() {
    var frames = review.querySelectorAll("iframe[data-pdf-fit]");
    if (!frames.length) return;
    var view = review.querySelector(".rv-panel:not([hidden]) .rv-view") || review.querySelector(".rv-doc");
    var width = view ? view.clientWidth : 0;
    var zoom = Math.max(50, Math.min(200, Math.floor(((width - 40) / 816) * 100)));
    frames.forEach(function (frame) {
      frame.setAttribute("src", frame.dataset.pdfFit + "#toolbar=0&zoom=" + zoom);
    });
  })();

  // Wide screens show one document beside the checklist: the row worked on, or the name clicked, chooses it.
  function selectDoc(id) {
    review.querySelectorAll("[data-doc-panel]").forEach(function (panel) {
      var shown = panel.dataset.docPanel === id;
      panel.hidden = !shown;
      // A hidden video would play on, so leaving its item unloads it; coming back loads it again.
      panel.querySelectorAll("iframe[data-player]").forEach(function (frame) {
        var src = shown ? frame.dataset.player : "about:blank";
        if (frame.getAttribute("src") !== src && (shown || frame.hasAttribute("src"))) frame.setAttribute("src", src);
      });
    });
    review.querySelectorAll("[data-doc-pick]").forEach(function (pick) {
      if (pick.dataset.docPick === id) pick.setAttribute("aria-current", "true");
      else pick.removeAttribute("aria-current");
    });
    review.querySelectorAll("[data-decide-for]").forEach(function (row) {
      var on = row.dataset.decideFor === id;
      row.classList.toggle("is-active", on);
      var name = row.querySelector("button.rv-item-name");
      if (!name) return;
      if (on) name.setAttribute("aria-current", "true");
      else name.removeAttribute("aria-current");
    });
  }

  function chooseRow(event) {
    var row = event.target.closest("[data-decide-for]");
    if (row && !row.classList.contains("is-active")) selectDoc(row.dataset.decideFor);
  }
  review.addEventListener("click", function (event) {
    var pick = event.target.closest("[data-doc-pick]");
    if (pick) selectDoc(pick.dataset.docPick);
    else chooseRow(event);
  });
  review.addEventListener("focusin", function (event) {
    if (!event.target.closest("[data-doc-pick]")) chooseRow(event);
  });

  // The row of report names shows each report's mark as the Mentor makes it.
  var SAID = { ACCEPTED: ", accepted", CORRECTION: ", correction required" };
  function showMark(row, outcome) {
    if (outcome) row.dataset.mark = outcome;
    else delete row.dataset.mark;
    var pick = review.querySelector('[data-doc-pick="' + row.dataset.decideFor + '"]');
    if (!pick) return;
    if (outcome) pick.dataset.mark = outcome;
    else delete pick.dataset.mark;
    var said = pick.querySelector("[data-pick-state]");
    if (said) said.textContent = SAID[outcome] || "";
  }
  review.addEventListener("change", function (event) {
    // The feedback box shows once the marks are counted, so it can take the cursor only after that.
    refreshActions();
    if (event.target.matches("[data-outcome]") && event.target.value === "CORRECTION") {
      var row = event.target.closest("[data-outcome-row]");
      var feedback = row && row.querySelector("[data-feedback]");
      if (feedback && !feedback.value.trim()) feedback.focus();
    }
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
    // Marks save quietly: the line speaks only when a save fails, and clears once one succeeds.
    fetch(review.dataset.saveUrl, {
      method: "POST",
      headers: { "X-CSRFToken": csrf(review), "X-Autosave": "1" },
      body: data
    }).then(function (response) {
      return response.json().then(function (body) {
        if (!response.ok || body.ok === false) throw body;
        row.dataset.requestKey = "";
        status(review, "", "");
        refreshActions();
      });
    }).catch(function (body) {
      status(review, (body && body.error) || "Not saved. Check the connection and mark it again.", "error");
    });
  }

  function hint(text, tone) {
    var node = review.querySelector("[data-decision-hint]");
    if (!node) return;
    node.textContent = text;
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
      var lacking = outcome === "CORRECTION" && !feedback;
      showMark(row, outcome);
      row.classList.toggle("needs-feedback", lacking);
      row.classList.toggle("shows-feedback", outcome === "CORRECTION" || !!feedback);
      if (!outcome) undecided += 1;
      if (outcome === "CORRECTION") corrections += 1;
      if (lacking && !missingFeedback) missingFeedback = row.dataset.name || "this item";
    });
    // Nothing left to decide (every item was accepted before): the server's button stands.
    if (!rows.length) return;
    var approve = !undecided && !corrections;
    var returning = corrections > 0 && !missingFeedback;
    // One way on, named for what the marks allow: approve, return, or how many items are still unmarked.
    var finish = review.querySelector("[data-finish]");
    if (finish) {
      finish.value = corrections ? "return" : "approve";
      finish.disabled = !(approve || returning);
      finish.textContent = approve ? finish.dataset.approveLabel
        : corrections ? finish.dataset.returnLabel
        : undecided + " left";
      finish.classList.toggle("btn-success", approve);
      finish.classList.toggle("btn-danger", returning);
    }
    // Words only for what holds the return back; the button says the rest.
    hint(missingFeedback ? "Say what to change in " + missingFeedback + " to return it." : "", "bad");
  }

  // Keys, named in the tooltips: A accepts the chosen item, C asks for a correction, J and K move to the next or
  // previous report, Ctrl+Enter finishes. Letters do nothing while the Mentor is typing.
  function typing(target) {
    if (target.isContentEditable || target.matches("textarea, select")) return true;
    return target.matches("input") && !target.matches("[type=radio], [type=checkbox], [type=button], [type=submit]");
  }

  function chosenId() {
    var row = review.querySelector(".rv-item.is-active[data-decide-for]");
    return row ? row.dataset.decideFor : "";
  }

  function step(by) {
    var ids = Array.prototype.map.call(review.querySelectorAll("[data-decide-for]"), function (row) {
      return row.dataset.decideFor;
    });
    if (ids.length < 2) return;
    var at = ids.indexOf(chosenId());
    var id = ids[Math.min(ids.length - 1, Math.max(0, at + by))];
    selectDoc(id);
    var row = review.querySelector('[data-decide-for="' + id + '"]');
    var fold = row && row.closest("[data-earlier]");
    if (fold) fold.open = true;
    if (row) row.scrollIntoView({ block: "nearest" });
  }

  document.addEventListener("keydown", function (event) {
    if (event.defaultPrevented || event.altKey || event.metaKey) return;
    if (event.key === "Enter" && event.ctrlKey) {
      var finish = review.querySelector("[data-finish]");
      if (finish && !finish.disabled) {
        event.preventDefault();
        finish.click();
      }
      return;
    }
    if (event.ctrlKey || event.shiftKey || typing(event.target)) return;
    var key = event.key.toLowerCase();
    if (key === "j" || key === "k") {
      event.preventDefault();
      step(key === "j" ? 1 : -1);
    } else if (key === "a" || key === "c") {
      var row = review.querySelector(".rv-item.is-active[data-outcome-row]");
      var choice = row && row.querySelector('[data-outcome][value="' + (key === "a" ? "ACCEPTED" : "CORRECTION") + '"]');
      if (!choice) return;
      event.preventDefault();
      if (!choice.checked) choice.click();
      else if (key === "c") (row.querySelector("[data-feedback]") || choice).focus();
    }
  });

  refreshActions();
})();
