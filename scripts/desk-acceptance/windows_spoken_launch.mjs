import {readFile, writeFile} from "node:fs/promises";
import {withDesk} from "./windows_webview.mjs";

const [port, fixture, destination, feedback = "Opening VS Code."] = process.argv.slice(2);
async function speak(encoded, expected) {
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
  async function button(label) {
    for (let i=0;i<160;i++) {
      const result = [...document.querySelectorAll(".commands-panel button")].find(b=>b.textContent.trim() === label);
      if (result && !result.disabled) return result;
      await delay(25);
    }
    throw Error("Unavailable command control: " + label);
  }
  const pcm = Uint8Array.from(atob(encoded), c=>c.charCodeAt(0));
  const context = new AudioContext();
  const buffer = await context.decodeAudioData(pcm.buffer);
  const source = context.createBufferSource();
  source.buffer = buffer;
  const mic = context.createMediaStreamDestination();
  source.connect(mic);
  const originalMedia = navigator.mediaDevices.getUserMedia;
  const trace = {};
  try {
    navigator.mediaDevices.getUserMedia = async () => mic.stream;
    await context.resume();
    (await button("Talk")).click();
    const finish = await button("Finish speaking");
    await new Promise(resolve => { source.onended = resolve; source.start(); });
    trace.end_ms = Date.now();
    const status = document.querySelector(".commands-panel p[role=status]");
    await new Promise((resolve,reject) => {
      const reporter = new MutationObserver(() => {
        if (status.textContent !== expected) return;
        trace.ack_ms = Date.now();
        clearTimeout(timeout);
        reporter.disconnect();
        resolve();
      });
      const timeout = setTimeout(() => {
        reporter.disconnect();
        reject(Error("Transcript: " + document.getElementById("pip-command").value + "; Desk: " + status.textContent));
      }, 15000);
      reporter.observe(status,{childList:true, characterData:true, subtree:true});
      finish.click();
    });
    trace.heard = document.getElementById("pip-command").value;
    trace.end_to_dispatch_ack_ms = trace.ack_ms - trace.end_ms;
    return trace;
  } finally {
    navigator.mediaDevices.getUserMedia = originalMedia;
    mic.stream.getTracks().forEach(t=>t.stop());
    await context.close();
  }
}
const encoded = (await readFile(fixture)).toString("base64");
const trace = await withDesk(port, async read => {
  const result = await read("Runtime.evaluate", {expression:`(${speak.toString()})(${JSON.stringify(encoded)},${JSON.stringify(feedback)})`,
    awaitPromise:true, returnByValue:true, userGesture:true});
  if (result.exceptionDetails) throw Error(result.exceptionDetails.exception?.description ?? "Speech check failed");
  return result.result.value;
});
await writeFile(destination, JSON.stringify(trace));
