const el = id => document.getElementById(id);
let focus = false;
let pendingFocus = null;
let currentDevice = null;
let delivering = null;
let pendingStore;
let rejectedDraft = null;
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
    const previous = currentDevice;
    cancelRequests();
    currentDevice = null;
    rejectedDraft = null;
    focus = false;
    pendingFocus = null;
    el("save-form").reset();
    el("search-form").reset();
    el("result").textContent = "";
    el("delivery").textContent = "";
    el("discard").hidden = true;
    el("project").textContent = "Current project";
    el("next").textContent = "";
    el("focus").textContent = "Start focus";
    el("approvals").replaceChildren();
    notice("");
    if (previous) return forgetPending(previous).catch(() => {});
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
    const error = Error(value.error || "Pip could not complete this action.");
    error.status = response.status;
    throw error;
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
  flushPending().catch(() => {}); // Direct saves still work if this browser disables local storage.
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
function draftDatabase() {
  if (!pendingStore) pendingStore = new Promise((resolve, reject) => {
    const request = indexedDB.open("pip-phone-drafts", 1);
    request.onupgradeneeded = () => request.result.createObjectStore("drafts", {keyPath:"device"});
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  return pendingStore;
}
// Delete by revision so a second tab finishing an old upload cannot remove a newer draft.
async function draftOperation(device, operation, draft) {
  const database = await draftDatabase();
  return new Promise((resolve, reject) => {
    const tx = database.transaction("drafts", operation === "read" ? "readonly" : "readwrite");
    const table = tx.objectStore("drafts");
    const request = operation === "add" ? table.add(draft) : table.get(device);
    let result;
    request.onsuccess = () => {
      result = request.result;
      if (operation === "remove" && result && result.id === draft.id) table.delete(device);
    };
    tx.oncomplete = () => resolve(result);
    tx.onabort = () => reject(tx.error || Error("Could not store the pending save."));
  });
}
async function forgetPending(device) {
  const draft = await draftOperation(device, "read");
  if (draft) await draftOperation(device, "remove", draft);
}
function deliveryStatus(message, draft) {
  el("delivery").textContent = message;
  el("discard").hidden = !draft;
  el("discard").dataset.revision = draft ? draft.id : "";
}
async function upload(draft) {
  const headers = {"X-Pip-Device":draft.device};
  if (!draft.file) return api("save", {text:draft.text, reason:draft.reason}, headers);
  headers["X-Pip-Note"] = btoa(Array.from(new TextEncoder().encode(draft.reason),b=>String.fromCharCode(b)).join(""));
  return api("image", draft.file, headers);
}
async function flushPending() {
  const device = currentDevice;
  if (!device || delivering === device) return;
  delivering = device;
  try {
    const draft = await draftOperation(device, "read");
    if (!draft || device !== currentDevice) return;
    if (draft.id === rejectedDraft) return;
    deliveryStatus("Sending your pending save…", null);
    try {
      await upload(draft);
    } catch (error) {
      if (device === currentDevice && error.name !== "AbortError") {
        if (error.status >= 400 && error.status < 500 && error.status !== 429 && error.status !== 408) {
          rejectedDraft = draft.id;
          deliveryStatus("Still on this phone. " + error.message, draft);
        } else {
          deliveryStatus("Saved on this phone. Pip will retry when your laptop is reachable.", draft);
        }
      }
      return;
    }
    await draftOperation(device, "remove", draft);
    if (device === currentDevice) deliveryStatus("Saved on your laptop.", null);
  } finally {
    if (delivering === device) delivering = null;
  }
}
act(el("save-form"),"submit",async () => {
  const form=el("save-form"),file=form.elements.file.files[0],text=form.elements.text.value.trim(),reason=form.elements.reason.value.trim();
  if (file && text) throw Error("Save the photo and the text as separate items.");
  if (file && file.size > 16*1024*1024) throw Error("Choose a photo under 16 MiB.");
  if (!file && !text) throw Error("Add a link, note or photo.");
  const draft = {device:currentDevice, id:crypto.randomUUID(), file, text, reason};
  try {
    await draftOperation(draft.device, "add", draft);
  } catch (error) {
    if (error.name === "ConstraintError") throw Error("A save is pending. Send or discard it first.");
    // Browsers with storage disabled can still save directly while the laptop is online.
    await upload(draft);
    form.reset(); deliveryStatus("Saved on your laptop.", null); return;
  }
  form.reset();
  deliveryStatus("Saved on this phone for delivery.", draft);
  await flushPending();
});
act(el("discard"),"click",async () => {
  await draftOperation(currentDevice, "remove", {id:el("discard").dataset.revision});
  deliveryStatus("Pending save discarded.", null);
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
act(el("forget"),"click",async () => {
  await api("unpair");
  await paired(false);
});
paired(false);
function checkConnection() {
  refresh().catch(e=>{
    if (e.name === "AbortError" || (!el("pair").hidden && e.message === "Please pair this device.")) return;
    notice(e.message);
  });
}
checkConnection();
window.addEventListener("online", checkConnection);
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
