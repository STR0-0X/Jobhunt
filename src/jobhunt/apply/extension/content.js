// jobhunt form filler: the part that runs in the page.
//
// Does nothing on a page that is not one of your queue's jobs. On a job's
// page it refuses the cookie banner and shows a small panel. Only when you
// click "Fill this page" does it find the form's fields, ask jobhunt what
// goes in each one, fill them and outline in red what is left for you. It
// notices the site's own thank-you page. It never presses Submit.
//
// On the queue's own page it does one thing: "Open application form"
// opens the form in a tab the extension knows belongs to that job.

(() => {
  if (window.__jobhuntFiller) return;
  window.__jobhuntFiller = true;

  const TOP = window.top === window;
  const TAG = Math.random().toString(36).slice(2, 7);
  let job = null;
  let armed = false;          // something was filled here: a thank-you page counts
  let busy = false;
  let n = 0;
  let filledAt = 0;           // when you last clicked Fill
  const attached = new Set(); // "cv", "letter": put in once on this page, never again

  const DONE_RE = /thank(?:s| you) for (?:applying|your application)|application (?:has been |was )?(?:successfully )?(?:submitted|received|sent)|we(?:'|’)ve received your application|your application is (?:in|complete)|grazie per (?:la tua candidatura|aver)|vielen dank für ihre bewerbung/i;
  const CLOSED_RE = /no longer (?:accepting|available|open)|(?:job|position|posting) (?:is |has been )?(?:closed|filled|expired|not found)|page (?:you(?:'|’)re looking for|not found)|this job (?:does not|doesn't) exist/i;

  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const send = msg => new Promise(resolve => {
    try {
      chrome.runtime.sendMessage(msg, r => resolve(chrome.runtime.lastError ? {error: chrome.runtime.lastError.message} : r));
    } catch (e) {
      resolve({error: String(e)});
    }
  });
  const text = el => (el && (el.innerText || el.textContent) || "").replace(/\s+/g, " ").trim();
  const shown = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);

  // ------------------------------------------------------------ the fields

  // The field's own label: one tied to it, not one found nearby.
  function ownLabel(el) {
    if (el.labels && el.labels.length) return text(el.labels[0]);
    const by = el.getAttribute("aria-labelledby");
    if (by) {
      const t = by.split(/\s+/).map(i => text(document.getElementById(i))).join(" ").trim();
      if (t) return t;
    }
    if (el.getAttribute("aria-label")) return el.getAttribute("aria-label");
    const wrap = el.closest("label");
    return wrap ? text(wrap) : "";
  }

  // The words in the nearest box that holds this field and no other one:
  // "Address" in a <div> above the input, where the site used no <label>.
  function ownBoxText(el) {
    let node = el.parentElement;
    for (let up = 0; up < 4 && node && node !== document.body; up++, node = node.parentElement) {
      if (node.querySelectorAll("input:not([type=hidden]), textarea, select").length > 1) break;
      const mine = el.tagName === "INPUT" ? "" : text(el);   // a dropdown's own options
      const t = (mine ? text(node).replace(mine, "") : text(node)).trim();
      if (t.length > 150) break;
      if (t) return t;
    }
    return "";
  }

  function labelOf(el) {
    const own = ownLabel(el);
    if (own) return own;
    // Before a label found further up, and long before the placeholder:
    // an address box whose placeholder said "Enter a location" got the
    // city and country instead of the street.
    const box = ownBoxText(el);
    if (box) return box;
    let node = el;
    for (let up = 0; up < 4 && node; up++) {
      node = node.parentElement;
      if (!node) break;
      const lab = node.querySelector('label, legend, [class*="label" i], [class*="question" i]');
      if (lab && !lab.contains(el) && text(lab)) return text(lab);
    }
    return el.getAttribute("placeholder") || "";
  }

  // An upload box rarely has a real label: its words ("Upload a photo",
  // "Attach your resume") sit in the box around it. The nearest box that
  // holds this upload and no other one.
  function boxText(el) {
    let node = el.parentElement;
    for (let up = 0; up < 6 && node && node !== document.body; up++, node = node.parentElement) {
      if (node.querySelectorAll('input[type="file"]').length > 1) break;
      const t = text(node);
      if (t.length > 300) break;
      if (t) return t;
    }
    return "";
  }

  function collect() {
    const out = [];
    for (const el of document.querySelectorAll("input, textarea, select")) {
      if (el.hasAttribute("data-jh")) continue;                 // seen already
      const type = (el.getAttribute("type") || el.tagName).toLowerCase();
      if (["hidden", "submit", "button", "image", "reset", "search", "password"].includes(type)) continue;
      if (!(type === "file" || shown(el)) || el.disabled || el.readOnly) continue;
      if (type === "file" && el.hasAttribute("webkitdirectory")) continue;   // a folder picker
      const key = `${TAG}-${n++}`;
      el.setAttribute("data-jh", key);
      // An upload box: the words inside it before a label found nearby,
      // which can belong to the next box ("Resume" for the photo box).
      const label = type === "file" ? (ownLabel(el) || boxText(el) || labelOf(el)) : labelOf(el);
      // A dropdown still on its first option ("Select...") has not been answered.
      const value = el.tagName === "SELECT" ? (el.selectedIndex > 0 ? el.value : "")
        : type === "file" ? (el.files && el.files.length ? "x" : "")
        : (type === "checkbox" || type === "radio") ? (el.checked ? "x" : "")
        : (el.value || "");
      out.push({
        key, tag: el.tagName.toLowerCase(), type, name: el.name || "", id: el.id || "", label, value,
        accept: el.getAttribute("accept") || "",
        placeholder: el.getAttribute("placeholder") || "",
        role: el.getAttribute("role") || "",
        context: type === "file" ? boxText(el) : "",
        combobox: el.getAttribute("role") === "combobox" || !!el.getAttribute("aria-autocomplete"),
        required: !!(el.required || el.getAttribute("aria-required") === "true" || /\*\s*$/.test(label)),
        options: el.tagName === "SELECT" ? [...el.options].map(o => o.text.trim()) : [],
      });
    }
    // Dropdowns a site builds itself (HiBob's "Country of residence"): a
    // button that opens a list. Only ones with a label tied to them, so a
    // site's own menus are never touched.
    for (const el of document.querySelectorAll(
        '[aria-haspopup]:not(input):not(textarea):not(select), [role="combobox"]:not(input)')) {
      if (el.hasAttribute("data-jh") || !shown(el) || el.getAttribute("aria-disabled") === "true") continue;
      let label = ownLabel(el);
      // HiBob's currency list beside the salary box has no label of its own.
      if (!label) {
        let node = el.parentElement;
        for (let up = 0; up < 3 && node && !label; up++, node = node.parentElement) {
          const box = [...node.querySelectorAll("input")].find(i => i !== el && shown(i));
          if (box && /salary|compensation|\bpay\b/i.test(labelOf(box))) label = "Salary currency";
        }
      }
      if (!label || label === text(el)) continue;
      const key = `${TAG}-${n++}`;
      el.setAttribute("data-jh", key);
      const shownNow = text(el);
      out.push({
        key, tag: "dropdown", type: "dropdown", name: "", id: el.id || "", label, role: "",
        value: /^(?:select|choose|please (?:select|choose)|--)/i.test(shownNow) ? "" : shownNow,
        required: !!(el.getAttribute("aria-required") === "true" ||
                     el.closest('[required], .required, [aria-required="true"]') || /\*\s*$/.test(label)),
        combobox: false, options: [], accept: "", placeholder: "", context: "",
      });
    }
    return out;
  }

  const byKey = key => document.querySelector(`[data-jh="${key}"]`);
  const outline = (el, ok) => {
    const box = el.type === "file" ? (el.closest("div") || el) : el;
    box.style.outline = ok ? "2px solid #2e9d4f" : "3px solid #d33";
  };

  // ------------------------------------------------------------ typing

  function setValue(el, value) {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
    setter.call(el, value);    // the way the page's own framework sees a change
  }

  function fire(el, type, init) {
    const Ev = type.startsWith("key") ? KeyboardEvent : type === "input" ? InputEvent : Event;
    el.dispatchEvent(new Ev(type, Object.assign({bubbles: true, cancelable: true}, init || {})));
  }

  function press(el) {
    for (const t of ["pointerdown", "mousedown", "pointerup", "mouseup", "click"]) {
      const Ev = t.startsWith("pointer") ? PointerEvent : MouseEvent;
      el.dispatchEvent(new Ev(t, {bubbles: true, cancelable: true, view: window}));
    }
  }

  // Letters and digits only: a phone box that writes "000-111" for
  // "000 111" still holds what was typed.
  const bare = s => (s || "").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");

  // Short answers go in one key at a time: many dropdowns and location
  // boxes only search when keys are pressed. Long text goes in at once.
  // After every key the box must still hold what was typed so far. Some
  // sites rewrite the box on every key (one kept each keystroke as a new
  // entry: "Rome, Italy, T, Tr, Tri..."). There typing stops at once and
  // the box is left red for you: false.
  async function type(el, value) {
    el.focus();
    fire(el, "focus");
    if (value.length > 60) {
      setValue(el, value);
      fire(el, "input", {inputType: "insertFromPaste"});
      fire(el, "change");
      return bare(el.value) === bare(value);
    }
    setValue(el, "");
    fire(el, "input", {inputType: "deleteContent"});
    let sofar = "";
    for (const ch of value) {
      sofar += ch;
      fire(el, "keydown", {key: ch});
      fire(el, "keypress", {key: ch});
      setValue(el, sofar);
      fire(el, "input", {inputType: "insertText", data: ch});
      fire(el, "keyup", {key: ch});
      await sleep(25);
      if (!bare(el.value).startsWith(bare(sofar))) return false;
    }
    fire(el, "change");
    return true;
  }

  // A typeahead wants one of its own suggestions picked; of several
  // "Northport"s, the one whose text has your country in it.
  // Your standing answers (Dec 2026): "Prefer not to say" in whatever words
  // the list uses, a years range that holds your years, or one of several
  // wordings ("Italian" or "Italy"). What to type into a search box for each.
  const DECLINE_RE = /prefer not|decline|do(?:n'?t|n’t| not) wish|rather not|not to (?:say|disclose|answer|identify)|choose not/i;
  function yearsFit(t, y) {
    const s = (t || "").toLowerCase().replace(/,/g, ".");
    let m = s.match(/(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)/);
    if (m) return y >= +m[1] && y <= +m[2];
    m = s.match(/(?:less than|under|fewer than|below|<)\s*(\d+(?:\.\d+)?)/);
    if (m) return y < +m[1];
    m = s.match(/(\d+(?:\.\d+)?)\s*\+|(?:more than|over|at least|above)\s*(\d+(?:\.\d+)?)/);
    if (m) return y >= +(m[1] || m[2]);
    m = s.match(/\b(\d+(?:\.\d+)?)\b/);
    return !!m && +m[1] === Math.floor(y);
  }
  function standingFits(item, t) {
    if (item.decline) return DECLINE_RE.test(t);
    if (item.years != null) return yearsFit(t, item.years);
    if (item.alts) return item.alts.some(a => bare(a) && bare(t).includes(bare(a)));
    return null;
  }
  const standing = item => item.decline || item.years != null || !!item.alts;
  function tries(item) {
    if (item.decline) return ["Prefer not", "Decline", "wish", "Rather not", "not to"];
    // "2" finds no "1-3 years"; "year" lists them all.
    if (item.years != null) return [String(Math.floor(item.years)), "year", "yr", ""];
    if (item.alts) return item.alts;
    return [item.typed || item.value];
  }

  async function pick(item, wait) {
    // Letters and digits only, so "Via Roma 74" matches "Via Roma, 74".
    const yes = new RegExp("^\\s*" + item.value + "\\b", "i");
    const want = {test: t => standing(item) ? standingFits(item, t)
      : item.yesno ? yes.test(t) : bare(t).includes(bare(item.typed))};
    const deadline = Date.now() + (wait || 3000);
    let matches = [];
    while (Date.now() < deadline) {
      matches = [...document.querySelectorAll('[role="option"]')].filter(o => shown(o) && want.test(text(o)));
      if (matches.length) break;
      await sleep(150);
    }
    if (!matches.length) return false;
    const exact = matches.find(o => text(o).toLowerCase() === String(item.value).toLowerCase());
    let choice = exact;
    for (const hint of item.hints || []) {
      if (choice) break;
      choice = matches.find(o => text(o).toLowerCase().includes(hint.toLowerCase()));
    }
    press(choice || matches[0]);
    await sleep(60);
    return true;
  }

  // A dropdown the site built itself: open it, type into its search box
  // if it has one, and click the option that says your answer. Nothing
  // fits: the list is closed again and the box left red.
  const OPTIONS = '[role="option"], [role="treeitem"], [role="menuitemradio"], [role="menuitem"]';
  async function choose(el, item) {
    el.scrollIntoView({block: "center"});
    press(el);
    const open = () => [...document.querySelectorAll(OPTIONS)].filter(o => shown(o) && !el.contains(o));
    const yes = new RegExp("^\\s*" + item.value + "\\b", "i");
    const fits = o => standing(item) ? standingFits(item, text(o))
      : item.yesno ? yes.test(text(o)) : bare(text(o)) === bare(item.value);
    const near = o => !item.yesno && !standing(item) && bare(text(o)).startsWith(bare(item.value));
    // "A2" in "Foundational (A2)": only for answers from facts.md's own lists.
    const inside = o => item.loose && bare(item.value).length >= 2 && bare(text(o)).includes(bare(item.value));
    const find = () => { const all = open(); return all.find(fits) || all.find(near) || all.find(inside); };
    let end = Date.now() + 3000;
    while (!open().length && Date.now() < end) await sleep(100);
    let opt = find();
    if (!opt && open().length) {
      const act = document.activeElement;
      const search = act && act.tagName === "INPUT" && act !== el && !act.hasAttribute("data-jh") ? act
        : [...document.querySelectorAll('input[type="search"]')].find(i => shown(i) && !i.hasAttribute("data-jh"));
      if (search) {
        for (const w of tries(item)) {
          await type(search, w);
          end = Date.now() + 900;
          while (!(opt = find()) && Date.now() < end) await sleep(100);
          if (opt) break;
        }
      }
    }
    if (!opt) {
      for (const t of [document.activeElement, document.body]) {
        if (t) t.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
      }
      return false;
    }
    press(opt);
    await sleep(200);
    return bare(text(el)).includes(bare(text(opt)));
  }

  // A box that turns each entry into a tag (HiBob's Skills): type one,
  // press Enter, and the box must be empty again before the next.
  async function tags(el, values) {
    let added = 0;
    for (const v of values) {
      el.focus();
      if (!(await type(el, v))) break;
      for (const t of ["keydown", "keypress", "keyup"]) {
        el.dispatchEvent(new KeyboardEvent(t, {key: "Enter", code: "Enter", keyCode: 13, which: 13,
                                               bubbles: true, cancelable: true}));
      }
      await sleep(200);
      if (el.value) { el.blur(); fire(el, "blur"); await sleep(200); }
      if (el.value) {
        setValue(el, "");
        fire(el, "input", {inputType: "deleteContent"});
        break;
      }
      added++;
    }
    return added > 0;
  }

  async function attach(el, kind) {
    const f = await send({type: "file", kind});
    if (!f || f.error) return false;
    const bytes = Uint8Array.from(atob(f.data), c => c.charCodeAt(0));
    const dt = new DataTransfer();
    dt.items.add(new File([bytes], f.name, {type: f.type}));
    el.files = dt.files;
    fire(el, "input");
    fire(el, "change");
    return true;
  }

  async function doOne(item) {
    const el = byKey(item.key);
    if (!el) return null;
    if (item.action === "todo") {
      outline(el, false);
      return false;
    }
    try {
      if (item.action === "file") {
        const ok = await attach(el, item.kind);
        outline(el, ok);
        return ok;
      }
      if (item.action === "check") {
        if (!el.checked) press(el);
        if (!el.checked) el.click();
        outline(el, el.checked);
        return el.checked;
      }
      if (item.action === "tags") {
        const ok = await tags(el, item.values || []);
        outline(el, ok);
        return ok;
      }
      if (item.action === "choose") {
        let ok = await choose(el, item);
        // No option says your answer: the one that declines to say (race, Dec 2026).
        if (!ok && item.fallback === "decline") ok = await choose(el, {...item, alts: null, decline: true});
        outline(el, ok);
        return ok;
      }
      if (item.action === "select") {
        const opt = [...el.options].find(o => o.text.trim() === item.option);
        if (!opt) return null;
        el.value = opt.value;
        fire(el, "input");
        fire(el, "change");
        outline(el, true);
        return true;
      }
      if (item.action === "text") {
        el.scrollIntoView({block: "center"});
        if (item.combobox && standing(item)) {
          // The list's own wording is unknown: try the usual first words.
          const attempt = async it => {
            for (const w of tries(it)) {
              if (!(await type(el, w))) return false;
              if (await pick(it, 900)) return true;
            }
            return false;
          };
          let ok = await attempt(item);
          if (!ok && item.fallback === "decline") ok = await attempt({...item, alts: null, decline: true});
          outline(el, ok);
          return ok;
        }
        let ok = await type(el, item.combobox ? item.typed : item.value);
        if (ok && item.combobox) ok = await pick(item);
        else el.blur();
        if (ok && !item.combobox) ok = bare(el.value) === bare(item.value);
        outline(el, ok);
        return ok;
      }
    } catch (e) {
      outline(el, false);
      return false;
    }
    return null;
  }

  // Upload boxes with no file box in them, only a button ("Add file") that
  // opens the site's own upload window (HiBob). The button is pressed and
  // the CV put into the window's file box; you finishes it with the
  // window's own button. Never where the box already has a file box.
  const UPLOAD_BTN = /^(?:\+\s*)?(?:add|upload|attach|choose|select|browse)(?: (?:a |your )?(?:file|files|document|resume|cv|cover letter))?$/i;
  function buttonBox(b) {
    let node = b.parentElement;
    for (let up = 0; up < 5 && node && node !== document.body; up++, node = node.parentElement) {
      const btns = [...node.querySelectorAll('button, [role="button"]')].filter(x => UPLOAD_BTN.test(text(x)));
      if (btns.length > 1 || node.querySelector('input[type="file"]')) return "";
      const t = text(node);
      if (t.length > 300) return "";
      if (t && t !== text(b)) return t;
    }
    return "";
  }

  async function uploadButtons(done) {
    const notes = [], todo = [];
    let filled = 0;
    for (const b of document.querySelectorAll('button, [role="button"]')) {
      if (b.hasAttribute("data-jh-up") || !shown(b) || !UPLOAD_BTN.test(text(b))) continue;
      const words = buttonBox(b);
      const kind = /cover|motivation/i.test(words) ? "letter"
        : /resume|résumé|\bcv\b|curriculum|lebenslauf/i.test(words) ? "cv" : null;
      if (!kind || done.has(kind) || /\.(?:pdf|docx?)\b/i.test(words)) continue;
      b.setAttribute("data-jh-up", "1");
      const before = new Set(document.querySelectorAll('input[type="file"]'));
      b.click();
      let inp = null;
      const end = Date.now() + 3000;
      while (!inp && Date.now() < end) {
        await sleep(150);
        inp = [...document.querySelectorAll('input[type="file"]')]
          .find(i => !before.has(i) && !i.hasAttribute("webkitdirectory"));
      }
      for (const i of document.querySelectorAll('input[type="file"]')) {
        if (!before.has(i)) i.setAttribute("data-jh", `${TAG}-up`);
      }
      const ok = !!inp && await attach(inp, kind);
      outline(b, ok);
      if (ok) {
        filled++;
        done.add(kind);
        notes.push(`Your ${kind === "cv" ? "CV" : "cover letter"} is in the upload window: click its Done or Upload button to finish.`);
      } else {
        todo.push(kind === "cv" ? "Resume upload" : "Cover letter upload");
      }
    }
    return {filled, todo, notes};
  }

  // Sections with an Add button and a small form per entry (HiBob's
  // Languages, Education, Experience). One entry from facts.md per Add,
  // then the form's own Save. Sections facts.md has nothing for are left
  // alone, outlined red where the form requires them.
  const isAdd = b => /^\+?\s*add$/i.test(text(b));
  function sectionOf(b) {
    let node = b.parentElement;
    for (let up = 0; up < 4 && node && node !== document.body; up++, node = node.parentElement) {
      if ([...node.querySelectorAll("button")].filter(isAdd).length > 1) return null;
      const words = text(node).replace(/\badd$/i, "").trim();
      if (words) {
        return {words, required: /\*\s*$/.test(words) || !!node.querySelector(".required, [required]")};
      }
    }
    return null;
  }

  const saveButton = () => [...document.querySelectorAll("button")]
    .find(x => shown(x) && /^save$/i.test(text(x)) && !x.closest("#jobhunt-panel"));

  async function addSections() {
    let filled = 0;
    const todo = [];
    for (const b of document.querySelectorAll("button")) {
      if (b.hasAttribute("data-jh-add") || !shown(b) || !isAdd(b)) continue;
      const sec = sectionOf(b);
      if (!sec) continue;
      b.setAttribute("data-jh-add", "1");
      const r = await send({type: "entries", section: sec.words, required: sec.required});
      if (!r || r.error || !r.count) {
        if (sec.required) { outline(b, false); todo.push(sec.words.replace(/\*$/, "")); }
        continue;
      }
      for (let i = 0; i < r.count; i++) {
        let end = Date.now() + 3000;
        while (b.disabled && Date.now() < end) await sleep(150);
        b.click();
        end = Date.now() + 3000;
        while (!saveButton() && Date.now() < end) await sleep(150);
        const save = saveButton();
        if (!save) { outline(b, false); todo.push(sec.words); break; }
        const fields = collect();
        const plan = await send({type: "plan", fields, entry: {section: sec.words, index: i}});
        let bad = !plan || plan.error;
        for (const item of (bad ? [] : plan.plans)) {
          const ok = await doOne(item);
          if (ok === false && item.action !== "skip") bad = true;
        }
        save.click();
        end = Date.now() + 3000;
        while (saveButton() && Date.now() < end) await sleep(150);
        if (bad || saveButton()) {
          todo.push(`${sec.words.replace(/\*$/, "")} (entry ${i + 1})`);
          break;                     // its form stays open for you
        }
        filled++;
      }
      outline(b, !todo.some(t => t.startsWith(sec.words.replace(/\*$/, ""))));
    }
    return {filled, todo};
  }

  // ------------------------------------------------------------ one pass

  async function fillAll() {
    if (busy || !job) return;
    busy = true;
    filledAt = filledAt || Date.now();
    try {
      const fields = collect();
      if (!fields.length) {
        const up = await uploadButtons(attached);
        if (up.filled || up.todo.length) {
          armed = true;
          await send({type: "report", filled: up.filled, todo: up.todo, notes: up.notes});
        }
        return;
      }
      const plan = await send({type: "plan", fields});
      if (!plan || plan.error) {
        say(plan && plan.error ? plan.error : "jobhunt did not answer. Is the queue (jobhunt queue) running?");
        return;
      }
      let filled = 0;
      const todo = [];
      const labels = Object.fromEntries(fields.map(f => [f.key, f.label || f.name || f.type]));
      const done = attached;
      for (const item of plan.plans) {
        const ok = await doOne(item);
        if (ok === true) filled++;
        else if (ok === false && (item.action !== "skip")) todo.push(labels[item.key]);
        if (ok === true && item.action === "file") done.add(item.kind);
      }
      const up = await uploadButtons(done);
      filled += up.filled;
      todo.push(...up.todo);
      const secs = await addSections();
      filled += secs.filled;
      todo.push(...secs.todo);
      if (filled) armed = true;
      await send({type: "report", filled, todo, notes: up.notes});
    } finally {
      busy = false;
    }
  }

  // Forms that appear after a click (an "Apply" button on the same page).
  // Only after you clicked Fill, and for two minutes from then.
  let watching = false;
  function watchForNewFields() {
    if (watching) return;
    watching = true;
    let timer = null;
    new MutationObserver(() => {
      if (!filledAt || Date.now() - filledAt > 120000) return;
      clearTimeout(timer);
      timer = setTimeout(() => {
        const fresh = [...document.querySelectorAll("input, textarea, select")]
          .some(el => !el.hasAttribute("data-jh") && shown(el) && el.type !== "hidden");
        if (fresh) fillAll();
      }, 800);
    }).observe(document.documentElement, {childList: true, subtree: true});
  }

  // The site's own thank-you page: its words, and the form gone (or the
  // address moved on). Words alone are not enough: a posting can say
  // "thanks for applying" above the very form it asks you to fill.
  function watchForThanks() {
    const startUrl = location.href;
    let told = false;
    setInterval(() => {
      if (told || !armed) return;
      const formLeft = !!document.querySelector("[data-jh]");
      const moved = location.href !== startUrl && /confirm|thank|success|submitted/i.test(location.href);
      if (DONE_RE.test(text(document.body)) && (!formLeft || moved)) {
        told = true;
        filledAt = 0;            // sent: nothing more is filled on this page
        send({type: "submitted"});
      }
    }, 1500);
  }

  // ------------------------------------------------------------ the panel

  let panel = null;
  function drawPanel() {
    if (!TOP || panel) return;
    const host = document.createElement("div");
    host.id = "jobhunt-panel";
    host.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:2147483647";
    const root = host.attachShadow({mode: "open"});
    root.innerHTML = `<style>
      .p{font:14px/1.4 system-ui,sans-serif;background:#fff;color:#222;border:1px solid #bbb;
         border-radius:10px;box-shadow:0 4px 18px rgba(0,0,0,.25);padding:12px 14px;width:300px}
      .head{display:flex;align-items:flex-start;gap:8px;cursor:move;user-select:none}
      .t{font-weight:600;margin-bottom:4px;flex:1} .m{margin:6px 0 10px;white-space:pre-line}
      button{font:13px system-ui;margin:3px 4px 0 0;padding:6px 9px;border-radius:6px;
             border:1px solid #999;background:#f4f4f4;cursor:pointer}
      button.go{background:#2e9d4f;color:#fff;border-color:#2e9d4f}
      button.hide{margin:0;padding:0 8px;line-height:20px;font-size:16px}
      .pill{font:13px system-ui;margin:0;padding:5px 10px;border-radius:14px;border:1px solid #2e9d4f;
            background:#fff;color:#2e9d4f;box-shadow:0 2px 8px rgba(0,0,0,.25);cursor:move;display:none}
      .hidden .p{display:none} .hidden .pill{display:inline-block}</style>
      <div class="w"><div class="p"><div class="head"><div class="t"></div>
        <button class="hide" title="Hide (drag the title to move it)">&ndash;</button></div>
      <div class="m">When the application form is on screen, click Fill this page.</div>
      <button class="go" data-a="fill">Fill this page</button>
      <button data-a="done">I submitted it</button><br>
      <button data-a="drop">Not applying</button>
      <button data-a="closed">Posting closed</button></div>
      <button class="pill" title="Show the jobhunt panel (drag to move it)">jobhunt</button></div>`;
    root.querySelector(".t").textContent = `${job.title} — ${job.company}`.slice(0, 90);
    root.querySelectorAll("button[data-a]").forEach(b => b.onclick = () => {
      if (b.dataset.a === "fill") say("Filling…");
      send({type: "action", action: b.dataset.a});
    });
    // Hide it to a small tab, and drag either of them anywhere: it must
    // never sit on top of the site's own Submit button.
    const wrap = root.querySelector(".w");
    let moved = false;
    root.querySelector(".hide").onclick = () => wrap.classList.add("hidden");
    root.querySelector(".pill").onclick = () => { if (!moved) wrap.classList.remove("hidden"); };
    const drag = handle => handle.addEventListener("pointerdown", ev => {
      if (ev.button !== 0 || ev.target.closest("button.hide")) return;
      const r = host.getBoundingClientRect();
      const dx = ev.clientX - r.left, dy = ev.clientY - r.top, x0 = ev.clientX, y0 = ev.clientY;
      moved = false;
      const move = e => {
        if (!moved && Math.abs(e.clientX - x0) + Math.abs(e.clientY - y0) < 5) return;
        moved = true;
        const x = Math.min(Math.max(0, e.clientX - dx), window.innerWidth - 40);
        const y = Math.min(Math.max(0, e.clientY - dy), window.innerHeight - 30);
        host.style.left = x + "px"; host.style.top = y + "px";
        host.style.right = "auto"; host.style.bottom = "auto";
      };
      const up = () => {
        window.removeEventListener("pointermove", move, true);
        window.removeEventListener("pointerup", up, true);
      };
      window.addEventListener("pointermove", move, true);
      window.addEventListener("pointerup", up, true);
    });
    drag(root.querySelector(".head"));
    drag(root.querySelector(".pill"));
    document.documentElement.appendChild(host);
    panel = root;
    // Pages built with React or Remix (Greenhouse's new job boards) rebuild
    // the whole page right after it loads and throw out anything they did
    // not make: the panel showed for a second and was gone. It goes back.
    const keep = () => { if (!host.isConnected) document.documentElement.appendChild(host); };
    new MutationObserver(keep).observe(document.documentElement, {childList: true});
    setInterval(keep, 1000);
  }

  function say(msg, title) {
    if (!TOP) return;
    if (!panel) drawPanel();
    if (!panel) return;
    panel.querySelector(".m").textContent = msg;
    if (title) panel.querySelector(".t").textContent = title;
  }

  // ------------------------------------------------------------ cookies

  // "Reject all", "Only necessary", "Decline" - never "Accept". A button
  // counts only inside something that is about cookies, so "Decline to
  // self-identify" on a form is never pressed. No refuse button: left alone.
  function refuseCookies() {
    const NO = /^(?:reject|decline|deny|refuse|disagree)(?: (?:all|optional|non-essential|additional|all non-essential|unnecessary))?(?: cookies)?$|^(?:only|use only|accept only|allow only|continue with only) (?:the )?(?:strictly )?(?:necessary|essential|required|functional)(?: cookies)?$|^(?:strictly )?(?:necessary|essential|required) (?:cookies )?only$|^continue without (?:accepting|agreeing)$|^(?:i do not|i don't|do not) (?:accept|agree)$|^rifiut(?:a|o)(?: tutt[io])?$|^(?:solo|accetta solo)(?: i)? (?:cookie )?(?:necessari|tecnici|essenziali)$|^(?:alle )?ablehnen$|^nur (?:notwendige|erforderliche|essenzielle)(?: cookies)?(?: (?:akzeptieren|zulassen|erlauben))?$|^(?:tout )?refuser(?: tout)?$|^continuer sans accepter$|^rechazar(?: todo| todas| todas las cookies)?$/i;
    const KNOWN = ["#onetrust-reject-all-handler", "#CybotCookiebotDialogBodyButtonDecline",
      "#didomi-notice-disagree-button", '[data-testid="uc-deny-all-button"]', ".osano-cm-denyAll",
      ".cky-btn-reject", ".cmplz-deny", ".iubenda-cs-reject-btn", ".cm-btn-decline",
      "#truste-consent-required", '.qc-cmp2-summary-buttons button[mode="secondary"]'];
    const ABOUT = /cookie|consent|gdpr|privacy|cmp|onetrust|didomi|usercentrics|cybot|osano|cky|cmplz|iubenda|klaro|truste|termly|qc-cmp/i;
    const words = el => (el.innerText || el.textContent || el.value || el.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim();
    const tagOf = node => [node.id, typeof node.className === "string" ? node.className : "",
      node.getAttribute("aria-label") || "", node.getAttribute("data-testid") || ""].join(" ");
    const aboutCookies = el => {
      let node = el;
      for (let up = 0; up < 8 && node; up++) {
        if (node.nodeType === 1) {
          if (node === document.body || node === document.documentElement) return false;
          if (ABOUT.test(tagOf(node))) return true;
          const t = node.innerText || node.textContent || "";
          if (up >= 1 && t.length < 1500 && /\bcookies?\b/i.test(t)) return true;
        }
        node = node.parentNode || node.host;
      }
      return false;
    };
    const roots = () => {
      const out = [document];
      for (let i = 0; i < out.length; i++)
        for (const el of out[i].querySelectorAll("*")) if (el.shadowRoot && el.id !== "jobhunt-panel") out.push(el.shadowRoot);
      return out;
    };
    let done = false;
    const tryOnce = () => {
      if (done || !document.body) return;
      for (const root of roots()) {
        for (const sel of KNOWN) {
          const el = root.querySelector(sel);
          if (el && shown(el)) { el.click(); done = true; return; }
        }
        for (const el of root.querySelectorAll('button, a, [role="button"], input[type="button"], input[type="submit"]')) {
          const t = words(el);
          if (t.length > 45 || !NO.test(t) || !shown(el)) continue;
          const form = el.closest && el.closest("form");
          if (form && !ABOUT.test(tagOf(form))) continue;
          if (!aboutCookies(el)) continue;
          el.click(); done = true; return;
        }
      }
    };
    const t0 = Date.now();
    const tick = () => { try { tryOnce(); } catch (e) {} if (!done && Date.now() - t0 < 20000) setTimeout(tick, 600); };
    tick();
  }

  // ------------------------------------------------------------ start

  function begin() {
    refuseCookies();
    if (TOP) {
      drawPanel();
      if (CLOSED_RE.test(text(document.body)) && !document.querySelector("input[type=email]")) {
        say("This posting looks closed.\nClick 'Posting closed' to take it out of the queue, or 'Not now' to keep it.");
        return;
      }
    }
    watchForThanks();
  }

  async function fillClicked() {
    await fillAll();
    watchForNewFields();
    if (TOP && !document.querySelector("[data-jh]")) {
      say("No application form on this page yet. Click the site's Apply button, then Fill this page again.");
    }
  }

  // ------------------------------------------------------------ the queue page

  // Only the queue's own page has this link with a job on it, and the
  // extension checks the page's address against the server it found.
  const openLink = () => document.querySelector("a#jh-open[data-jh-uid]");
  const local = /^(127\.0\.0\.1|localhost)$/.test(location.hostname);

  function queuePage() {
    document.documentElement.dataset.jhExtension = "1";   // the page's link asks us now
    window.addEventListener("message", ev => {
      if (ev.source !== window || !ev.data || ev.data.jobhunt !== "open") return;
      send({type: "open-job", uid: ev.data.uid}).then(r => {
        if (r && r.error) alert("jobhunt extension: " + r.error);
      });
    });
  }

  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (msg.type === "fill") {
      if (!job && msg.job) {
        job = msg.job;
        begin();
      }
      if (job) fillClicked();
    } else if (msg.type === "say") {
      say(msg.text, msg.title);
    } else if (msg.type === "current-job" && TOP) {
      const a = openLink();
      reply({uid: a ? a.dataset.jhUid : null});
    } else if (msg.type === "marked" && TOP && openLink()) {
      // Same as the page's own buttons: it offers Undo for a minute.
      try {
        sessionStorage.setItem("jh_last", JSON.stringify(
          {uid: msg.uid, status: msg.status, t: Date.now(), title: msg.title || ""}));
      } catch (e) {}
      location.reload();
    }
  });

  if (TOP && local && openLink()) {
    queuePage();
    return;
  }

  // A tab opened from the queue page can load before the extension has
  // written down which job it is: ask once more a moment later.
  const ask = () => send({type: "whoami"}).then(r => {
    if (r && r.job && !job) {
      job = r.job;
      if (r.armed) armed = true;   // the page after Submit: its thank-you counts
      begin();
    }
    return !!(r && r.job);
  });
  (async () => {
    if (await ask() || !TOP) return;      // a frame inside the page asks once
    for (const wait of [800, 1500, 3000]) {
      await sleep(wait);
      if (job || await ask()) return;
    }
  })();
})();
