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
  const originalStart = AudioBufferSourceNode.prototype.start;
  let analyser;
  const form = document.getElementById("pip-command").form;
  let typedSubmissions = 0;
  const onSubmit = () => { typedSubmissions++; };
  const trace = {};
  try {
    form.addEventListener("submit", onSubmit);
    const option = text => [...document.querySelectorAll(".commands-panel label")]
      .find(label => label.textContent.trim() === text)?.querySelector("input");
    const follow = option("Listen for five seconds after a spoken reply");
    const aloud = option("Read replies aloud with a local voice");
    if (!follow || !aloud) throw Error("Voice preferences unavailable");
    if (follow.checked) follow.click();
    if (!aloud.checked) aloud.click();
    navigator.mediaDevices.getUserMedia = async () => mic.stream;
    AudioBufferSourceNode.prototype.start = function (...args) {
      if (this !== source && !analyser) {
        analyser = this.context.createAnalyser();
        analyser.fftSize = 4096;
        this.connect(analyser);
      }
      return originalStart.apply(this, args);
    };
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
    if (typedSubmissions) throw Error("Voice controls submitted the text field during a spoken request");
    trace.end_to_dispatch_ack_ms = trace.ack_ms - trace.end_ms;
    // SAPI fixtures include variable trailing silence. Track both the end
    // of the file and the last audible sample so slower voices compare fairly.
    const channel = buffer.getChannelData(0);
    let lastVoiced = channel.length - 1;
    while (lastVoiced >= 0 && Math.abs(channel[lastVoiced]) < 10 ** (-50 / 20)) lastVoiced--;
    if (lastVoiced < 0) throw Error("Synthetic speech fixture was silent");
    trace.fixture_tail_ms = Math.round(1000 * (channel.length - 1 - lastVoiced) / buffer.sampleRate);
    trace.estimated_speech_end_to_ack_ms = trace.end_to_dispatch_ack_ms + trace.fixture_tail_ms;
    const rendered = new Float32Array(4096);
    const deadline = performance.now() + 12000;
    while (performance.now() < deadline) {
      analyser?.getFloatTimeDomainData(rendered);
      if (rendered.some(sample => Math.abs(sample) > 10 ** (-50 / 20))) {
        trace.speech_end_to_rendered_reply_ms = Date.now() - trace.end_ms + trace.fixture_tail_ms;
        break;
      }
      await delay(10);
    }
    if (trace.speech_end_to_rendered_reply_ms === undefined)
      throw Error("No voiced sample rendered for the spoken reply");
    return trace;
  } finally {
    form.removeEventListener("submit", onSubmit);
    navigator.mediaDevices.getUserMedia = originalMedia;
    AudioBufferSourceNode.prototype.start = originalStart;
    analyser?.disconnect();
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
