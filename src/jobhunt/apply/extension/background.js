// jobhunt form filler: the part that runs in the background.
//
// It knows which tabs are showing which job (you open them from the queue's
// page), asks the server what goes in each form, and records what you
// decide. It never submits anything.

const PORTS = Array.from({length: 20}, (_, i) => 8766 + i);

async function load() {
  const got = await chrome.storage.session.get("jh");
  return got.jh || {port: null, tabs: {}, done: {}};
}

async function save(s) {
  await chrome.storage.session.set({jh: s});
}

// Every change to the saved state goes through here, one at a time, on a
// fresh copy. Before, a handler read the state, waited on the server, and
// wrote back its old copy, wiping out a tab that was opened meanwhile: the
// second job opened from the queue page showed no panel.
let chain = Promise.resolve();
function update(fn) {
  const run = chain.then(async () => {
    const s = await load();
    const out = await fn(s);
    await save(s);
    return out;
  });
  chain = run.catch(() => {});
  return run;
}

function setPort(port) {
  return update(s => { s.port = port; });
}

async function ping(port) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 800);
  try {
    const r = await fetch(`http://127.0.0.1:${port}/api/ping`, {signal: ctrl.signal});
    if (!r.ok) return false;
    const j = await r.json();
    return j.app === "jobhunt";
  } catch (e) {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

// jobhunt queue picks the first free port from 8766; look where it is.
async function findServer() {
  const known = (await load()).port;
  if (known && await ping(known)) return known;
  for (const p of PORTS) {
    if (await ping(p)) {
      await setPort(p);
      return p;
    }
  }
  await setPort(null);
  return null;
}

async function api(path, options) {
  const port = await findServer();
  if (!port) throw new Error("Can't reach jobhunt. Start the queue (jobhunt queue), then try again.");
  const r = await fetch(`http://127.0.0.1:${port}${path}`, options);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.error || `jobhunt answered ${r.status}`);
  return body;
}

function post(path, data) {
  return api(path, {method: "POST", headers: {"Content-Type": "application/json"},
                    body: JSON.stringify(data)});
}

function say(tabId, text, title) {
  chrome.tabs.sendMessage(tabId, {type: "say", text, title}, {frameId: 0}).catch(() => {});
}

// Is this tab the queue's own page? Its own server must answer as
// jobhunt. That server is then the one used: an older queue still
// running on another port must not make the page you are on look foreign.
async function isQueuePage(url) {
  if (!url) return false;
  const u = new URL(url);
  if (!(u.hostname === "127.0.0.1" || u.hostname === "localhost")) return false;
  const port = Number(u.port) || 80;
  if (!(await ping(port))) return false;
  if ((await load()).port !== port) await setPort(port);
  return true;
}

// "Open application form" on the queue page: the job's form in a new
// tab, which from then on belongs to that job. The address comes from the
// server's queue, never from the page.
async function openJob(queueTab, uid) {
  const data = await api("/api/queue");
  const j = data.jobs.find(x => x.uid === uid);
  if (!j) throw new Error("That job is no longer in the queue. Reload the page.");
  if (!j.url) throw new Error("This job has no link to an application form.");
  const tab = await chrome.tabs.create({url: j.url, active: true, openerTabId: queueTab});
  await update(s => {
    s.tabs[tab.id] = {main: tab.id, queueTab, filled: {}, todo: {},
                      job: {uid: j.uid, title: j.title, company: j.company, url: j.url}};
  });
  return {tab: tab.id};
}

async function mark(tabId, status) {
  const entry = (await load()).tabs[tabId];
  if (!entry || !entry.job) return;
  await post("/api/status", {uid: entry.job.uid, status});
  await update(s => { s.done[entry.job.uid] = status; });
  // the queue page moves on to the next job, with Undo for a minute.
  if (entry.queueTab != null) {
    chrome.tabs.sendMessage(entry.queueTab, {type: "marked", uid: entry.job.uid, status,
                                             title: entry.job.title}, {frameId: 0}).catch(() => {});
  }
}

// Straight on to the next job, in the same tab: the queue page moves
// with it in the background (the "marked" message) and stays where it is.
// Tabs the last job's site opened close. At the end of the queue the
// panel says so and the queue page comes to the front.
async function nextJob(tabId) {
  const entry = (await load()).tabs[tabId];
  if (!entry) return;
  const data = await api("/api/queue");
  const st = await load();
  const j = data.jobs.find(x => x.uid !== entry.job.uid && !st.done[x.uid] &&
                               !Object.values(st.tabs).some(t => t.job && t.job.uid === x.uid));
  // Tabs the last job's site opened (its Apply page) close either way.
  await update(s => {
    for (const [id, t] of Object.entries(s.tabs)) {
      if (t.main === entry.main && Number(id) !== tabId) {
        delete s.tabs[id];
        chrome.tabs.remove(Number(id)).catch(() => {});
      }
    }
  });
  if (!j || !j.url) {
    say(tabId, "That was the last job in the queue. Run jobhunt draft for more, or save more jobs on the dashboard.",
        "Queue finished");
    if (entry.queueTab != null) chrome.tabs.update(entry.queueTab, {active: true}).catch(() => {});
    return;
  }
  await update(s => {
    s.tabs[tabId] = {main: tabId, queueTab: entry.queueTab, filled: {}, todo: {},
                     job: {uid: j.uid, title: j.title, company: j.company, url: j.url}};
  });
  await chrome.tabs.update(tabId, {url: j.url, active: true});
}

// The job the queue page is showing right now (for the popup).
async function currentJob() {
  const port = await findServer();
  if (!port) return null;
  const tabs = await chrome.tabs.query({});
  for (const t of tabs) {
    if (!(await isQueuePage(t.url))) continue;
    const r = await chrome.tabs.sendMessage(t.id, {type: "current-job"}, {frameId: 0}).catch(() => null);
    if (!r || !r.uid) continue;
    const data = await api("/api/queue");
    const j = data.jobs.find(x => x.uid === r.uid);
    if (j) return {queueTab: t.id, job: {uid: j.uid, title: j.title, company: j.company, url: j.url}};
  }
  return null;
}

function summary(entry) {
  const filled = Object.values(entry.filled || {}).reduce((a, b) => a + b, 0);
  const todo = [].concat(...Object.values(entry.todo || {}));
  const lines = [`Filled ${filled} field${filled === 1 ? "" : "s"}.`];
  if (todo.length) {
    lines.push(`${todo.length} left for you (red): ` +
               todo.slice(0, 4).map(t => t.slice(0, 30)).join(", ") + (todo.length > 4 ? "…" : ""));
  }
  for (const n of [].concat(...Object.values(entry.notes || {}))) lines.push(n);
  if (entry.noCv) lines.push("No CV found: put CV.pdf in the jobhunt folder.");
  if (entry.noDraft) lines.push("No drafted letter for this job yet (run jobhunt draft).");
  lines.push("Check it, then click the site's Submit button.");
  return lines.join("\n");
}

chrome.tabs.onCreated.addListener(tab => update(s => {
  // An Apply button that opens the form in a new tab: same job. Only a tab
  // opened by the page: a new tab of your own (Ctrl+T, chrome://newtab)
  // opened next to a job's tab is yours, and the panel must not follow you
  // to other sites. A link's new tab has no address yet at this point.
  if (/^(?:chrome|brave|edge|about|chrome-search|chrome-extension):/i.test(tab.pendingUrl || tab.url || "")) return;
  const opener = tab.openerTabId != null ? s.tabs[tab.openerTabId] : null;
  if (opener && opener.job && !s.tabs[tab.id]) {
    s.tabs[tab.id] = {main: opener.main, queueTab: opener.queueTab, job: opener.job,
                      filled: {}, todo: {}};
  }
}));

chrome.tabs.onRemoved.addListener(tabId => update(s => { delete s.tabs[tabId]; }));

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  const tabId = sender.tab ? sender.tab.id : msg.tabId;
  const frameId = sender.frameId || 0;
  (async () => {
    const s = await load();
    const entry = s.tabs[tabId];
    switch (msg.type) {
      case "whoami":
        // armed: something was filled in this tab already, so the site's
        // own confirmation page after Submit (a new page) counts.
        return {job: entry ? entry.job : null, armed: !!(entry && entry.filledOnce)};
      case "plan": {
        if (!entry) return {error: "not a job tab"};
        const r = await post("/api/plan", {uid: entry.job.uid, fields: msg.fields, entry: msg.entry || null});
        await update(st => {
          const e = st.tabs[tabId];
          if (e) { e.noCv = !r.cv; e.noDraft = !r.drafted; }
        });
        return r;
      }
      case "entries": {
        if (!entry) return {error: "not a job tab"};
        return await post("/api/entries", {uid: entry.job.uid, section: msg.section, required: !!msg.required});
      }
      case "file": {
        if (!entry) return {error: "not a job tab"};
        return await api(`/api/file?uid=${encodeURIComponent(entry.job.uid)}&kind=${msg.kind}`);
      }
      case "report": {
        const e = await update(st => {
          const x = st.tabs[tabId];
          if (!x) return null;
          x.filled[frameId] = msg.filled;
          if (msg.filled > 0) x.filledOnce = true;
          x.todo[frameId] = msg.todo;
          x.notes = x.notes || {};
          x.notes[frameId] = msg.notes || [];
          return x;
        });
        if (e && (Object.values(e.filled).some(n => n > 0) || msg.todo.length)) say(tabId, summary(e));
        return {};
      }
      case "submitted": {
        if (!entry || s.done[entry.job.uid]) return {};
        await mark(tabId, "applied");
        say(tabId, "Submitted - marked as applied. Opening the next job…");
        setTimeout(() => nextJob(tabId).catch(e => say(tabId, String(e.message || e))), 1500);
        return {};
      }
      case "action": {
        if (!entry) return {};
        if (msg.action === "fill") {
          chrome.tabs.sendMessage(tabId, {type: "fill"}).catch(() => {});   // every frame
          return {};
        }
        const status = {done: "applied", drop: "skipped", closed: "expired"}[msg.action];
        if (!status) return {};
        if (!s.done[entry.job.uid]) await mark(tabId, status);
        await nextJob(tabId);
        return {};
      }
      // ---- the queue page
      case "open-job": {
        if (!sender.tab || !(await isQueuePage(sender.tab.url))) return {error: "not the queue page"};
        return await openJob(sender.tab.id, msg.uid);
      }
      // ---- the popup
      case "popup-state": {
        const port = await findServer();
        const active = (await chrome.tabs.query({active: true, currentWindow: true}))[0];
        const here = active && s.tabs[active.id];
        const cur = port ? await currentJob() : null;
        return {connected: !!port, port, here: here ? here.job : null, current: cur ? cur.job : null};
      }
      case "fill-here": {
        // Any page, as the job on the queue page: for a form you
        // reached some other way.
        const cur = await currentJob();
        if (!cur) throw new Error("Open the queue page first: this tab gets the job it is showing.");
        await update(st => {
          st.tabs[msg.tabId] = {main: msg.tabId, queueTab: cur.queueTab, job: cur.job, filled: {}, todo: {}};
        });
        chrome.tabs.sendMessage(msg.tabId, {type: "fill", job: cur.job}).catch(() => {});
        return {job: cur.job};
      }
    }
    return {};
  })().then(reply, e => reply({error: String(e.message || e)}));
  return true;
});

// For the tests.
self.jobhunt = {load};
