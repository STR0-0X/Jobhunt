const $ = id => document.getElementById(id);
const ask = msg => new Promise(r => chrome.runtime.sendMessage(msg, r));

async function activeTab() {
  return (await chrome.tabs.query({active: true, currentWindow: true}))[0];
}

async function refresh() {
  const s = await ask({type: "popup-state"});
  if (!s || s.error || !s.connected) {
    $("status").textContent = "Can't reach jobhunt.\nStart the queue (jobhunt queue), then open this again.";
    return;
  }
  const lines = ["Connected to jobhunt."];
  if (s.here) lines.push(`This tab: ${s.here.title} — ${s.here.company}`);
  else if (s.current) lines.push(`Submit page is on: ${s.current.title} — ${s.current.company}`);
  else lines.push("Open the queue page to start.");
  $("status").textContent = lines.join("\n");
  $("here").disabled = !s.current || !!s.here;
}

$("here").onclick = async () => {
  const tab = await activeTab();
  const r = await ask({type: "fill-here", tabId: tab.id});
  $("status").textContent = r && r.error ? r.error : `Filling this page as: ${r.job.title} — ${r.job.company}`;
};
refresh();
