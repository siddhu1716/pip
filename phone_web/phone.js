const el = id => document.getElementById(id);
let focus = false;
let pendingFocus = null;
let currentDevice = null;
let session = new AbortController();
const notice = msg => el("notice").textContent = msg;
function cancelRequests() {
  session.abort();
  session = new AbortController();
}
function paired(yes) {
  el("desk").hidden = !yes;
  el("pair").hidden = yes;
  el("connection").textContent = yes ? "Paired with your laptop" : "Connect to your laptop";
  if (!yes) {
    cancelRequests();
    currentDevice = null;
    focus = false;
    pendingFocus = null;
    el("save-form").reset();
    el("search-form").reset();
    el("result").textContent = "";
    el("project").textContent = "Current project";
    el("next").textContent = "";
    el("focus").textContent = "Start focus";
    el("approvals").replaceChildren();
    notice("");
  }
}
async function api(path, body = {}, extra = {}) {
  const {signal} = session;
  const binary = body instanceof File;
  const headers = {"Content-Type": binary ? body.type : "application/json", ...extra};
  const response = await fetch("/v1/" + path, {method:"POST", headers, body: binary ? body : JSON.stringify(body), signal});
  const value = await response.json();
  if (signal.aborted) throw new DOMException("Pairing changed.", "AbortError");
  if (!response.ok) {
    if (response.status === 401 && path !== "pair") paired(false);
    throw Error(value.error || "Pip could not complete this action.");
  }
  return value;
}
function act(node, event, run) {
  node.addEventListener(event, async e => {
    e.preventDefault();
    const button = e.submitter || (node.tagName === "BUTTON" ? node : null);
    if (button) button.disabled = true;
    try {notice(""); await run();}
    catch (err) {if (err.name !== "AbortError") notice(err.message || "Your laptop is unavailable.");}
    finally {if (button) button.disabled = false;}
  });
}
async function refresh() {
  const state = await api("state");
  if (currentDevice && currentDevice !== state.device_id) paired(false);
  currentDevice = state.device_id;
  paired(true); focus = state.focus;
  el("project").textContent = state.project || "Current project";
  el("next").textContent = state.next || "Save a checkpoint on your laptop.";
  el("focus").textContent = focus ? "Finish focus" : "Start focus";
  const {requests} = await api("approvals");
  const list = el("approvals"); list.replaceChildren();
  if (!requests.length) list.textContent = "No pending requests.";
  for (const request of requests) {
    const row = document.createElement("div"); row.className = "approval";
    const label = document.createElement("span");
    label.textContent = request.label + (request.active ? " wants to start focus." : " wants to finish focus.");
    row.append(label);
    for (const allow of [true,false]) {
      const b = document.createElement("button"); b.textContent = allow ? "Approve" : "Decline";
      act(b,"click",async () => {await api("review",{id:request.id,allow}); await refresh();});
      row.append(b);
    }
    list.append(row);
  }
}
const entered = new URLSearchParams(location.hash.slice(1));
if (entered.has("code")) {el("pair-form").elements.code.value = entered.get("code");history.replaceState(null,"",location.pathname);}
act(el("pair-form"),"submit",async () => {
  const form = el("pair-form");
  cancelRequests();
  await api("pair",{code:form.elements.code.value.trim(),delivery:"cookie"});
  form.reset(); await refresh();
});
act(el("save-form"),"submit",async () => {
  const form=el("save-form"),file=form.elements.file.files[0],text=form.elements.text.value.trim(),reason=form.elements.reason.value.trim();
  if (file && text) throw Error("Save the photo and the text as separate items.");
  if (file) {
    if (file.size>16*1024*1024) throw Error("Choose a photo under 16 MiB.");
    const b64=btoa(Array.from(new TextEncoder().encode(reason),b=>String.fromCharCode(b)).join(""));
    await api("image",file,{"X-Pip-Note":b64});
  } else {if (!text) throw Error("Add a link, note or photo.");await api("save",{text,reason});}
  form.reset();notice("Saved on your laptop.");
});
act(el("search-form"),"submit",async () => {el("result").textContent=(await api("search",{query:el("search-form").elements.query.value})).result;});
act(el("focus"),"click",async () => {
  const {signal} = session;
  if (!pendingFocus) pendingFocus={request_id:crypto.randomUUID(),active:!focus};
  const wanted=pendingFocus.active;
  await api("focus",pendingFocus);pendingFocus=null;
  for (let i=0;i<6;i++) {
    if (signal.aborted) return;
    await refresh();
    if (focus===wanted) break;
    await new Promise(resolve=>setTimeout(resolve,200));
  }
  if (!signal.aborted) notice(focus===wanted ? (focus ? "Focus started." : "Focus finished.") : "Focus request received.");
});
act(el("refresh"),"click",refresh);
act(el("forget"),"click",async () => {await api("unpair");paired(false);});
paired(false);
function checkConnection() {
  refresh().catch(e=>{
    if (e.name === "AbortError" || (!el("pair").hidden && e.message === "Please pair this device.")) return;
    notice(e.message);
  });
}
checkConnection();
window.addEventListener("pagehide", e => {
  if (e.persisted && currentDevice) {
    cancelRequests();
    el("desk").hidden = true;
    el("connection").textContent = "Checking pairing…";
  }
});
window.addEventListener("pageshow", e => {if (e.persisted) checkConnection();});
document.addEventListener("visibilitychange", () => {if (!document.hidden && currentDevice) checkConnection();});
if("serviceWorker" in navigator)navigator.serviceWorker.register("/sw.js").catch(()=>{});
setInterval(()=>{if (!document.hidden && currentDevice) checkConnection();},15000);
