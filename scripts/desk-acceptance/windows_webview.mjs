// Connect only to the installed Desk on the disposable test runner.
import { once } from "node:events";

export async function withDesk(port, work) {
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
  try { return await work(read); } finally { socket.close(); }
}
