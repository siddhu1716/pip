// Capture the compositor of this installed Desk when the hosted display is obscured.
import { writeFile } from "node:fs/promises";
import { once } from "node:events";

const [port, destination, expected] = process.argv.slice(2);
if (!/^\d+$/.test(port) || +port < 1 || +port > 65535) throw Error("Invalid loopback port");
const origin = `http://127.0.0.1:${port}`;
const targets = await (await fetch(origin + "/json/list")).json();
const pages = targets.filter(t => t.type === "page" && t.title === "Pip Desk" &&
  ["http://tauri.localhost", "https://tauri.localhost"].includes(new URL(t.url).origin));
if (pages.length !== 1) throw Error("Expected exactly one local packaged Pip Desk page");
const endpoint = new URL(pages[0].webSocketDebuggerUrl);
if (endpoint.protocol !== "ws:" || !["127.0.0.1", "localhost"].includes(endpoint.hostname) || endpoint.port !== port)
  throw Error("Unexpected debugger endpoint");
endpoint.hostname = "127.0.0.1";
const socket = new WebSocket(endpoint);
await once(socket, "open");
let id = 0;
async function read(method, params) {
  const current = ++id;
  return new Promise((resolve, reject) => {
    function message(event) {
      const response = JSON.parse(event.data);
      if (response.id !== current) return;
      socket.removeEventListener("message", message);
      if (response.error) reject(Error(response.error.message));
      else resolve(response.result);
    }
    socket.addEventListener("message", message);
    socket.send(JSON.stringify({id: current, method, params}));
  });
}
try {
  const state = await read("Runtime.evaluate", {expression: "document.body.innerText", returnByValue: true});
  if (!state.result.value?.includes(expected)) throw Error("Expected visible Desk state is missing");
  const screenshot = await read("Page.captureScreenshot", {format: "png", fromSurface: true,
    captureBeyondViewport: false});
  await writeFile(destination, Buffer.from(screenshot.data, "base64"));
} finally {
  socket.close();
}
