// Capture the compositor of this installed Desk when the hosted display is obscured.
import { writeFile } from "node:fs/promises";
import { withDesk } from "./windows_webview.mjs";

const [port, destination, expected] = process.argv.slice(2);
await withDesk(port, async read => {
  const state = await read("Runtime.evaluate", {expression: "document.body.innerText", returnByValue: true});
  if (!state.result.value?.includes(expected)) throw Error("Expected visible Desk state is missing");
  const screenshot = await read("Page.captureScreenshot", {format: "png", fromSurface: true,
    captureBeyondViewport: false});
  await writeFile(destination, Buffer.from(screenshot.data, "base64"));
});
