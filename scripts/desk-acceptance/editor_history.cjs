// Runs solely in the editor acceptance test's disposable VS Code profile.
const fs = require("node:fs/promises");
const path = require("node:path");
const vscode = require("vscode");
const root = path.dirname(__dirname);
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const command = (...args) => vscode.commands.executeCommand(...args);
const file = name => vscode.Uri.file(path.join(root, name));

async function verifyActive(marker, filename) {
  const until = Date.now() + 30000;
  while (Date.now() < until) {
    await wait(400);
    await command("workbench.action.chat.export", file(filename));
    let data;
    try {
      data = JSON.parse(await fs.readFile(file(filename).fsPath, "utf8"));
    } catch (err) {
      if (err.code === "ENOENT") continue;
      throw err;
    }
    if (data.requests.some(row => row.message.text === marker &&
        row.response?.some(part => part.value === "reply " + marker))) return;
  }
  throw Error("The active conversation did not contain its original question and reply");
}

async function seed(markers) {
  const logs = path.join(root, "profile", "logs");
  const renderer = path.join(logs, (await fs.readdir(logs)).sort().at(-1), "window1", "renderer.log");
  for (const [i, marker] of markers.entries()) {
    const fixture = "import-" + i + ".json";
    await fs.writeFile(file(fixture).fsPath, JSON.stringify({
      responderUsername: "Copilot", initialLocation: "panel", requests: [{
        message: marker, timestamp: Date.now(), variableData: { variables: [] },
        response: [{ value: "reply " + marker, isTrusted: false }],
      }],
    }));
    await command("workbench.action.chat.import", { inputPath: file(fixture), target: "chatViewPane" });
    await verifyActive(marker, "imported-" + i + ".json");
    // Imports are transient in VS Code. Forking creates an editor-owned history
    // entry. Use only the URI produced by this isolated editor for its fixture.
    const log = await fs.readFile(renderer, "utf8");
    const source = [...log.matchAll(/conversationKey="(vscode-chat-session:\/\/local\/[\w-]+)"/g)].at(-1);
    if (!source) throw Error("The test editor did not report its imported session URI");
    await command("workbench.action.chat.forkConversation", vscode.Uri.parse(source[1]));
    await wait(1200);
  }
  // Release the final fork so VS Code persists its messages before shutdown.
  await command("workbench.action.chat.newLocalChat");
}

exports.activate = async () => {
  try {
    const stage = await fs.readFile(path.join(root, "stage"), "utf8");
    const markers = JSON.parse(await fs.readFile(path.join(root, "markers.json"), "utf8"));
    if (stage === "seed") await seed(markers);
    else await verifyActive(markers[Number(stage)], "reopened-" + stage + ".json");
    await fs.writeFile(path.join(root, stage + ".ok"), "");
  } catch (err) {
    await fs.writeFile(path.join(root, "error"), String(err));
  } finally {
    await command("workbench.action.quit");
  }
};
