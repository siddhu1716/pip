import { writeFile } from "node:fs/promises";
import { withDesk } from "./windows_webview.mjs";

const [port, destination] = process.argv.slice(2);

// Run against the packaged foreground Desk and the same form a user submits.
async function measure() {
  const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
  const field = document.getElementById("pip-command");
  if (!field || !field.form || document.hidden) throw Error("Command form is unavailable");
  const panel = field.closest(".commands-panel");
  const status = panel.querySelector("p[role=status]");
  const invoke = (command) => window.__TAURI_INTERNALS__.invoke(command);
  const commitValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
  const cached = [], attention = [], all = [];
  async function submit(query, feedback, count) {
    commitValue.call(field, query);
    field.dispatchEvent(new Event("input", {bubbles:true}));
    await frame();
    const start = performance.now();
    field.form.requestSubmit();
    while (status.textContent !== feedback || panel.querySelectorAll("article.result").length !== count) {
      if (performance.now() - start > 5000) throw Error("Timed out rendering " + query);
      await frame();
    }
    // Allow the compositor to present the frame following the DOM update.
    await frame();
    await frame();
    return performance.now() - start;
  }
  // Wait for automatic discovery of the larger store after restart.
  const until = performance.now() + 60000;
  while ((await invoke("session_state")).rows.length !== 200) {
    if (performance.now() > until) throw Error("The index did not contain the 200 fixtures");
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  for (let i = 0; i < 25; i++) {
    for (let j = 0; j < 2; j++) {
      const start = performance.now();
      const view = await invoke("session_state");
      if (view.rows.length !== 200) throw Error("Incomplete snapshot during measurement");
      cached.push(performance.now() - start);
    }
    all.push(await submit("show my sessions", "200 matching sessions.", 200));
    attention.push(await submit("which sessions need me?", "Shared fix · Needs your input", 1));
  }
  const describe = values => {
    values.sort((a,b)=>a-b);
    return { n:values.length, median_ms:values[Math.floor(values.length/2)],
      p95_ms:values[Math.ceil(values.length*.95)-1] };
  };
  return { sessions:200, cached_snapshot:describe(cached), show_all:describe(all),
    needs_input:describe(attention), method:"Installed command form submit to rendered matching rows and two animation frames" };
}
const data = await withDesk(port, async read => {
  const packet = await read("Runtime.evaluate", {
    expression:`(${measure.toString()})()`, awaitPromise:true, returnByValue:true,
  });
  if (packet.exceptionDetails) throw Error(packet.exceptionDetails.exception?.description ?? "Measurement failed");
  return packet.result.value;
});
await writeFile(destination, JSON.stringify(data, null, 2));
console.log("Installed coding-session measurements", data);
if ([data.cached_snapshot, data.show_all, data.needs_input].some(sample => sample.p95_ms >= 500)) {
  throw Error("Installed session-list p95 reached 500 ms");
}
