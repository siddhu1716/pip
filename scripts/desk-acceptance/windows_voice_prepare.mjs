import {setTimeout as delay} from "node:timers/promises";
import {withDesk} from "./windows_webview.mjs";

const [port, id] = process.argv.slice(2);
await withDesk(port, async read => {
  await read("Page.bringToFront", {});
  async function evaluate(fn) {
    const {result, exceptionDetails} = await read("Runtime.evaluate", {
      expression: `(${fn.toString()})(${JSON.stringify(id)})`,
      awaitPromise: true, returnByValue: true,
    });
    if (exceptionDetails) throw Error(exceptionDetails.exception?.description ?? "Desk setup failed");
    return result.value;
  }
  // Host-side polling also runs on a private Windows desktop where hidden
  // WebView timers may be throttled. Keep the same end-to-end deadline.
  async function until(what, check, milliseconds) {
    const end = performance.now() + milliseconds;
    do {
      if (await evaluate(check)) return;
      await delay(150);
    } while (performance.now() < end);
    throw Error(`The packaged Desk did not ${what}`);
  }
  await until("open its commands view", () => {
    const tab = [...document.querySelectorAll("button")].find(b => b.textContent === "Assistant options");
    if (!tab) return false;
    tab.click();
    return true;
  }, 5000);
  await until("enable the Copilot CLI control", () => {
    const label = [...document.querySelectorAll(".source-choice")].find(el => el.textContent.trim() === "Copilot CLI");
    // A checkbox inherits disabled state from its fieldset while the initial
    // IPC snapshot is pending. Its own .disabled property stays false.
    const input = label?.querySelector("input:enabled");
    if (!input) return false;
    if (!input.checked) input.click();
    return true;
  }, 10000);
  await until("index the synthetic Copilot request with the speech pack available", async sessionId => {
    const state = await window.__TAURI_INTERNALS__.invoke("session_state");
    return state.whisper_available && state.rows.some(row => row.id === sessionId);
  }, 35000);
  // The Desk displays session titles only after a request. Exercise the same
  // keyboard alternative that an owner can use to check provider discovery.
  await evaluate(() => {
    const input = document.querySelector("#pip-command");
    input.value = "show my sessions";
    input.form.requestSubmit();
  });
  await until("show the indexed conversation", () =>
    [...document.querySelectorAll("h3")].some(el => el.textContent === "Shared fix"), 10000);
});
