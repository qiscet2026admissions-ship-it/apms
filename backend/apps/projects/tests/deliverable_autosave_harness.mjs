import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const scriptPath = join(dirname(fileURLToPath(import.meta.url)), "../../../static/js/deliverables.js");
const source = readFileSync(scriptPath, "utf8");

class El {
  constructor(tag, attrs = {}) {
    this.tag = tag;
    this.attrs = { ...attrs };
    this.children = [];
    this.parent = null;
    this.listeners = {};
    this.textContent = "";
    this.value = attrs.value || "";
    this.files = [];
    this.type = attrs.type || (tag === "button" ? "submit" : "");
    this.classList = { toggle() {} };
    this._dataset = {};
    for (const [key, value] of Object.entries(attrs)) {
      if (key.startsWith("data-")) {
        const camel = key.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
        this._dataset[camel] = value;
      }
    }
  }

  get dataset() {
    const el = this;
    return new Proxy(this._dataset, {
      get(target, key) {
        return target[key];
      },
      set(target, key, value) {
        target[key] = String(value);
        el.attrs[el.attrName(key)] = String(value);
        return true;
      },
      deleteProperty(target, key) {
        delete target[key];
        delete el.attrs[el.attrName(key)];
        return true;
      },
    });
  }

  attrName(key) {
    return "data-" + String(key).replace(/[A-Z]/g, (letter) => "-" + letter.toLowerCase());
  }

  append(child) {
    child.parent = this;
    this.children.push(child);
    return child;
  }

  addEventListener(type, fn) {
    (this.listeners[type] ||= []).push(fn);
  }

  dispatchEvent(event) {
    event.target = event.target || this;
    let node = this;
    while (node) {
      event.currentTarget = node;
      for (const fn of node.listeners[event.type] || []) fn(event);
      node = node.parent;
    }
    return !event.defaultPrevented;
  }

  matches(selector) {
    if (selector === "input[type=file]") return this.tag === "input" && this.type === "file";
    if (!selector.startsWith("[") || !selector.endsWith("]")) return false;
    const body = selector.slice(1, -1);
    if (!body.includes("=")) return Object.prototype.hasOwnProperty.call(this.attrs, body);
    const name = body.slice(0, body.indexOf("="));
    const expected = body.slice(name.length + 1).replace(/^"|"$/g, "");
    if (name === "type") return this.type === expected;
    return this.attrs[name] === expected;
  }

  closest(selector) {
    let node = this;
    while (node) {
      if (node.matches && node.matches(selector)) return node;
      node = node.parent;
    }
    return null;
  }

  querySelectorAll(selector) {
    const found = [];
    const walk = (node) => {
      if (node.matches && node.matches(selector)) found.push(node);
      for (const child of node.children || []) walk(child);
    };
    for (const child of this.children) walk(child);
    return found;
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
}

function event(type) {
  return {
    type,
    defaultPrevented: false,
    preventDefault() {
      this.defaultPrevented = true;
    },
  };
}

function boot() {
  const counts = { requestSubmit: 0, submit: 0, nativeSubmit: 0 };
  let pendingFetch = null;
  const root = new El("div");
  const work = root.append(
    new El("section", { "data-deliverable-work": "", "data-progress": "1", "data-save-url": "/save" }),
  );
  const status = work.append(new El("span", { "data-save-status": "" }));
  const item = work.append(new El("article", { "data-requirement": "9", "data-revision": "0" }));
  item.append(new El("h3")).textContent = "Design diagram";
  const file = item.append(new El("input", { type: "file" }));
  file.files = [{ name: "diagram.pdf" }];
  const form = work.append(new El("form", { "data-submit-form": "" }));
  form.append(new El("input", { name: "csrfmiddlewaretoken", value: "token" }));
  form.append(new El("input", { "data-expected-revision": "", name: "expected_revision" }));
  form.append(new El("button", { type: "submit", "data-submit-proxy": "" }));
  const button = work.append(new El("button", { type: "button", "data-primary": "", "data-action": "upload" }));
  button.textContent = "Upload";
  form.requestSubmit = () => {
    counts.requestSubmit += 1;
    const submitted = event("submit");
    submitted.target = form;
    form.dispatchEvent(submitted);
    if (!submitted.defaultPrevented) counts.nativeSubmit += 1;
  };
  form.submit = () => {
    counts.submit += 1;
  };
  const document = {
    querySelector: (selector) => root.querySelector(selector),
    getElementById: () => null,
  };
  const context = {
    document,
    window: { location: { reload() {} } },
    FormData: class {
      append() {}
    },
    fetch: () =>
      new Promise((resolve) => {
        pendingFetch = resolve;
      }),
    crypto,
    setInterval,
    clearInterval,
    console,
  };
  vm.runInNewContext(source, context);
  return {
    counts,
    status,
    button,
    file,
    async respond(ok, body) {
      const resolve = pendingFetch;
      pendingFetch = null;
      resolve({ ok, json: async () => body });
      await new Promise((done) => setTimeout(done, 0));
    },
  };
}

function click(button) {
  const clicked = event("click");
  clicked.target = button;
  button.dispatchEvent(clicked);
}

function change(file) {
  const changed = event("change");
  changed.target = file;
  file.dispatchEvent(changed);
}

const saved = boot();
change(saved.file);
await saved.respond(true, { ok: true, primary_label: "Submit for Approval", primary_action: "submit", revision: 2 });
if (saved.button.textContent !== "Submit for Approval" || saved.button.dataset.action !== "submit") {
  throw new Error("autosave did not retarget the primary button");
}
click(saved.button);
if (saved.counts.submit !== 0 || saved.counts.nativeSubmit !== 1) {
  throw new Error("submit after autosave did not post the form: " + JSON.stringify(saved.counts));
}

const failed = boot();
change(failed.file);
await failed.respond(true, { ok: true, primary_label: "Submit for Approval", primary_action: "submit" });
change(failed.file);
click(failed.button);
await failed.respond(false, { ok: false, error: "Design diagram accepts png." });
await new Promise((resolve) => setTimeout(resolve, 250));
if (failed.status.textContent !== "Design diagram accepts png.") {
  throw new Error("failed save hid the validation message: " + failed.status.textContent);
}
if (failed.counts.nativeSubmit !== 0 || failed.counts.submit !== 0) {
  throw new Error("failed save still submitted: " + JSON.stringify(failed.counts));
}

console.log("ok");
