import {withDesk} from "./windows_webview.mjs";

const [port, id] = process.argv.slice(2);
async function prepare(sessionId) {
  const delay = () => new Promise(resolve => setTimeout(resolve, 100));
  const tab = [...document.querySelectorAll("button")].find(b => b.textContent.includes("Commands and sessions"));
  tab.click();
  for (let i = 0; i < 100; i++) {
    const label = [...document.querySelectorAll(".source-choice")].find(el => el.textContent.trim() === "Copilot CLI");
    if (label && !label.querySelector("input").disabled) {
      if (!label.querySelector("input").checked) label.click();
      break;
    }
    await delay();
  }
  for (let i = 0; i < 350; i++) {
    const state = await window.__TAURI_INTERNALS__.invoke("session_state");
    if (state.whisper_available && state.rows.some(row => row.id === sessionId) &&
        [...document.querySelectorAll("h3")].some(el => el.textContent === "Shared fix")) return;
    await delay();
  }
  throw Error("The fresh Desk profile did not display the synthetic Copilot request and speech pack");
}
await withDesk(port, async read => {
  const result = await read("Runtime.evaluate", {
    expression: `(${prepare.toString()})(${JSON.stringify(id)})`, awaitPromise:true, returnByValue:true
  });
  if (result.exceptionDetails) throw Error(result.exceptionDetails.exception?.description ?? "Desk setup failed");
});