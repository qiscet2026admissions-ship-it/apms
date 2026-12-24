// Opens a document over the page: PDF pages (Office files arrive as PDF), images, text or the names inside a ZIP.
// PDF.js is loaded with the first PDF. The browser's Back button closes the viewer, as people expect on a phone.
(function () {
  var dialog = document.getElementById('file-viewer');
  if (!dialog || typeof dialog.showModal !== 'function') return;
  var STEPS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4];  // 100% fits the page to the viewer's width
  var MAX_PIXELS = 16e6;  // phones refuse larger canvases
  var title = document.getElementById('file-viewer-title');
  var body = document.getElementById('file-viewer-body');
  var bar = document.getElementById('file-viewer-bar');
  var pagesBox = document.getElementById('file-viewer-pages');
  var pageLabel = document.getElementById('file-viewer-page');
  var scaleLabel = document.getElementById('file-viewer-scale');
  var closer = document.getElementById('file-viewer-close');
  var download = document.getElementById('file-viewer-download');
  var pdfjs = null, current = null;

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function say(message) {
    var line = el('p', 'file-viewer-message', message);
    line.setAttribute('role', 'status');
    bar.hidden = true;
    body.replaceChildren(line);
  }

  function open(link) {
    current = { zoom: 2, resize: null, stop: [], scroll: window.scrollY, from: link };
    title.firstElementChild.textContent = link.dataset.fileTitle;
    title.lastElementChild.textContent = link.dataset.fileVersion ? ' · ' + link.dataset.fileVersion : '';
    download.href = link.dataset.fileDownload;
    say('Opening…');
    dialog.showModal();
    closer.focus();
    history.pushState({ fileViewer: true }, '');
    ask(current, link.dataset.fileView);
  }

  // Close, Esc and the browser's own closing can come together: go back once, or the page itself is left.
  function leave() {
    if (!current || current.leaving) return;
    current.leaving = true;
    history.back();
  }

  // Every way out ends here.
  function shut() {
    if (!current) return;
    var last = current;
    current = null;
    last.stop.forEach(function (stop) { stop(); });
    if (dialog.open) dialog.close();
    body.replaceChildren();
    window.scrollTo({ top: last.scroll, behavior: 'instant' });
    last.from.focus({ preventScroll: true });
  }

  function ask(view, address) {
    fetch(address, { headers: { Accept: 'application/json' }, credentials: 'same-origin' }).then(function (response) {
      if (response.redirected) return { state: 'failed', message: 'You are signed out. Reload the page and sign in.' };
      if (response.status === 403) return { state: 'failed', message: 'You can no longer open this file.' };
      if (!response.ok) throw new Error('Preview answered ' + response.status);
      return response.json();
    }).then(function (found) {
      if (view !== current) return;
      if (found.state === 'preparing') {
        if (!view.waiting) say('Preparing preview…');
        view.waiting = true;
        var timer = setTimeout(function () { ask(view, address); }, 1000);
        view.stop.push(function () { clearTimeout(timer); });
      } else if (found.state === 'failed') {
        say(found.message);
      } else {
        return { pdf: showPdf, image: showImage, text: showText, zip: showZip }[found.kind](view, found);
      }
    }).catch(function (error) {
      console.error(error);
      if (view === current) say('The preview could not be opened. Download the file instead.');
    });
  }

  function showText(view, found) {
    var parts = [];
    if (found.cut) parts.push(el('p', 'file-viewer-note', 'Only the first 1 MB is shown.'));
    parts.push(el('pre', 'file-viewer-text', found.text));
    body.replaceChildren.apply(body, parts);
  }

  function size(bytes) {
    if (bytes < 1024) return bytes + ' B';
    var units = ['KB', 'MB', 'GB'], value = bytes / 1024, unit = 0;
    while (value >= 1024 && unit < 2) { value /= 1024; unit += 1; }
    return (value < 10 ? value.toFixed(1) : Math.round(value)) + ' ' + units[unit];
  }

  function showZip(view, found) {
    var box = el('div', 'file-viewer-zip');
    var count = found.total === 1 ? '1 file' : found.total + ' files';
    if (found.total > found.entries.length) count += ', the first ' + found.entries.length + ' shown';
    box.appendChild(el('p', 'file-viewer-note', count));
    var list = el('ul');
    found.entries.forEach(function (entry) {
      var row = el('li');
      row.appendChild(el('span', '', entry.name));
      row.appendChild(el('span', 'file-viewer-size', size(entry.size)));
      list.appendChild(row);
    });
    box.appendChild(list);
    body.replaceChildren(box);
  }

  function showBar(view, paged) {
    bar.hidden = false;
    pagesBox.hidden = !paged;
    scale(view);
    var width = body.clientWidth;
    var watch = new ResizeObserver(function () {  // a turned phone or a resized window
      if (Math.abs(body.clientWidth - width) < 2) return;
      width = body.clientWidth;
      view.resize();
    });
    watch.observe(body);
    view.stop.push(function () { watch.disconnect(); });
  }

  function scale(view) {
    scaleLabel.textContent = Math.round(STEPS[view.zoom] * 100) + '%';
    bar.querySelector('[data-zoom="-1"]').disabled = view.zoom === 0;
    bar.querySelector('[data-zoom="1"]').disabled = view.zoom === STEPS.length - 1;
  }

  function room() {
    var style = getComputedStyle(body);
    return body.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
  }

  function showImage(view, found) {
    var image = el('img', 'file-viewer-image');
    image.alt = view.from.dataset.fileTitle;
    image.addEventListener('error', function () {
      if (view === current) say('The preview could not be opened. Download the file instead.');
    });
    image.addEventListener('load', function () {
      if (view !== current) return;
      view.resize = function () { image.style.width = Math.min(image.naturalWidth, room()) * STEPS[view.zoom] + 'px'; };
      showBar(view, false);
      view.resize();
    });
    image.src = found.url;
    body.replaceChildren(image);
  }

  function load() {
    if (!pdfjs) {
      pdfjs = import(dialog.dataset.pdfjsMain).then(function (library) {
        library.GlobalWorkerOptions.workerSrc = dialog.dataset.pdfjsWorker;
        return library;
      });
      pdfjs.catch(function () { pdfjs = null; });  // a lost connection: the next opening tries again
    }
    return pdfjs;
  }

  function showPdf(view, found) {
    var base = new URL(dialog.dataset.pdfjs, location.href).href;
    return load().then(function (library) {
      if (view !== current) return;
      var task = library.getDocument({
        url: found.url, cMapUrl: base + 'cmaps/', cMapPacked: true, standardFontDataUrl: base + 'standard_fonts/',
        wasmUrl: base + 'wasm/', iccUrl: base + 'iccs/', enableXfa: false, disableAutoFetch: true
      });
      view.stop.push(function () { task.destroy(); });
      return task.promise.then(function (pdf) {
        return pdf.getPage(1).then(function (first) {
          if (view === current) pages(view, library, pdf, first.getViewport({ scale: 1 }));
        });
      }, function (error) {
        if (view !== current) return;
        if (error.name === 'PasswordException') say("This file can't be previewed. It may be damaged or password-protected.");
        else if (error.name === 'InvalidPDFException') say("This file can't be previewed. It may be damaged or password-protected.");
        else throw error;
      });
    });
  }

  // Each page has its place from the start, at the first page's size until its own is known. Only pages near the
  // screen are drawn, and those left far behind are dropped, so a long report stays light on a phone.
  function pages(view, library, pdf, firstSize) {
    var sheets = [], number = 1, column = el('div', 'file-viewer-column');
    for (var n = 1; n <= pdf.numPages; n += 1) {
      var box = el('div', 'file-viewer-page');
      box.dataset.number = n;
      sheets.push({ number: n, box: box, width: firstSize.width, height: firstSize.height, near: false, turn: 0, task: null });
      column.appendChild(box);
    }
    body.replaceChildren(column);

    function fit(sheet) { return room() / sheet.width * STEPS[view.zoom]; }

    function place(sheet) {
      var by = fit(sheet);
      sheet.box.style.width = Math.floor(sheet.width * by) + 'px';
      sheet.box.style.height = Math.floor(sheet.height * by) + 'px';
      sheet.box.style.setProperty('--total-scale-factor', by);
    }

    function drop(sheet) {
      sheet.turn += 1;  // work begun for an earlier size is thrown away
      if (sheet.task) sheet.task.cancel();
      sheet.task = null;
      sheet.box.replaceChildren();
    }

    function draw(sheet) {
      drop(sheet);
      var turn = sheet.turn;
      function stale() { return view !== current || turn !== sheet.turn; }
      pdf.getPage(sheet.number).then(function (page) {
        if (stale()) return;
        var own = page.getViewport({ scale: 1 });
        sheet.width = own.width;
        sheet.height = own.height;
        place(sheet);
        var viewport = page.getViewport({ scale: fit(sheet) });
        var ratio = Math.min(window.devicePixelRatio || 1, Math.sqrt(MAX_PIXELS / (viewport.width * viewport.height)));
        var canvas = el('canvas');
        canvas.width = Math.floor(viewport.width * ratio);
        canvas.height = Math.floor(viewport.height * ratio);
        canvas.setAttribute('aria-hidden', 'true');
        var words = el('div', 'textLayer');
        sheet.box.replaceChildren(canvas, words);
        sheet.task = page.render({ canvas: canvas, viewport: viewport, transform: [ratio, 0, 0, ratio, 0, 0] });
        return sheet.task.promise.then(function () {
          if (stale()) return;
          return new library.TextLayer({ textContentSource: page.streamTextContent(), container: words, viewport: viewport }).render();
        });
      }).catch(function (error) {
        if (stale() || error.name === 'RenderingCancelledException') return;
        console.error(error);
        sheet.box.replaceChildren(el('p', 'file-viewer-message', 'This page could not be shown.'));
      });
    }

    function mark() {
      var middle = body.getBoundingClientRect().top + body.clientHeight / 2;
      number = sheets.length;
      for (var i = 0; i < sheets.length; i += 1) {
        if (sheets[i].box.getBoundingClientRect().bottom > middle) { number = i + 1; break; }
      }
      if (body.scrollTop === 0) number = 1;
      else if (body.scrollTop + body.clientHeight >= body.scrollHeight - 2) number = sheets.length;
      pageLabel.textContent = 'Page ' + number + ' of ' + sheets.length;
      bar.querySelector('[data-page="-1"]').disabled = number === 1;
      bar.querySelector('[data-page="1"]').disabled = number === sheets.length;
    }

    view.turn = function (by) {
      var target = sheets[number - 1 + by];
      if (target) body.scrollTop += target.box.getBoundingClientRect().top - body.getBoundingClientRect().top - 8;
      mark();
    };
    view.resize = function () {
      var height = body.scrollHeight, top = body.scrollTop;
      sheets.forEach(place);
      body.scrollTop = top * body.scrollHeight / height;  // stay on the same lines
      sheets.forEach(function (sheet) { if (sheet.near) draw(sheet); });
      mark();
    };

    showBar(view, true);
    sheets.forEach(place);
    var near = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        var sheet = sheets[entry.target.dataset.number - 1];
        if (sheet.near === entry.isIntersecting) return;
        sheet.near = entry.isIntersecting;
        if (sheet.near) draw(sheet); else drop(sheet);
      });
    }, { root: body, rootMargin: '100% 0px' });
    sheets.forEach(function (sheet) { near.observe(sheet.box); });
    body.addEventListener('scroll', mark, { passive: true });
    view.stop.push(function () { near.disconnect(); body.removeEventListener('scroll', mark); });
    body.scrollTop = 0;
    mark();
  }

  document.addEventListener('click', function (e) {
    var link = e.target.closest('[data-file-view]');
    if (!link || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    open(link);
  });
  closer.addEventListener('click', leave);
  dialog.addEventListener('cancel', function (e) { e.preventDefault(); leave(); });  // Esc
  dialog.addEventListener('close', leave);  // the browser may close it on Esc whatever we say
  window.addEventListener('popstate', shut);
  bar.addEventListener('click', function (e) {
    var button = e.target.closest('button');
    if (!button || !current) return;
    if (button.dataset.page) current.turn(Number(button.dataset.page));
    if (button.dataset.zoom) {
      current.zoom = Math.max(0, Math.min(STEPS.length - 1, current.zoom + Number(button.dataset.zoom)));
      scale(current);
      current.resize();
    }
  });
})();
