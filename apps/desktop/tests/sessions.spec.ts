import { expect, test } from "@playwright/test";
import { capture } from "./capture";

test("ask which sessions need input and open the matching session", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const waiting = {
      source: "claude",
      id: "s1",
      title: "Build",
      project: "C:/work/Pip",
      status: "needsInput",
      at: 1728000000,
    };
    const done = {
      ...waiting,
      source: "codex",
      id: "s2",
      project: "C:/work/Other",
      status: "turnFinished",
    };
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
      async invoke(cmd: string, args: Record<string, string> = {}) {
        if (cmd === "session_state" || cmd === "refresh_sessions")
          return {
            enabled: ["claude", "codex"],
            rows: [waiting, done],
            notices: [],
            available: true,
          };
        if (cmd === "reopen_session") {
          sessionStorage.setItem("reopened", args.id);
          return "Opening session.";
        }
        return [];
      },
    };
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Assistant options" }).click();
  await page
    .getByRole("textbox", { name: "Ask Pip" })
    .fill("Which of my coding sessions need me?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByText("C:/work/Pip", { exact: true })).toBeVisible();
  await expect(page.getByText("C:/work/Other", { exact: true })).toHaveCount(0);
  await capture(page, "coding-sessions.png");
  const field = page.getByRole("textbox", { name: "Ask Pip" });
  const ask = page.getByRole("button", { name: "Ask", exact: true });
  for (const question of [
    "Do any of my coding agents need a decision?",
    "Which developer agents have a question for me?",
    "Does an assistant need me to choose between alternatives?",
    "Doesn't assistant need me to choose between alternatives?",
    "Are any Claude sessions waiting for my approval?",
  ]) {
    await field.fill("show my sessions");
    await ask.click();
    await expect(page.getByText("C:/work/Other", { exact: true })).toBeVisible();
    await field.fill(question);
    await ask.click();
    await expect(page.getByText("Build · Needs your input")).toBeVisible();
    await expect(page.getByText("C:/work/Other", { exact: true })).toHaveCount(0);
  }
  await field.fill("Did Codex ask me to confirm anything?");
  await ask.click();
  await expect(page.getByText("No matching recorded sessions.")).toBeVisible();
  await field.fill("Which Copilot CLI sessions need my input?");
  await ask.click();
  await expect(page.getByText("Enable Copilot CLI to see its sessions.")).toBeVisible();
  for (const unrelated of [
    "Why do agents sometimes need permission?",
    "Does my doctor need me to choose between alternatives?",
    "Don't approve Claude's request for me",
    "Approve Claude's request for me",
  ]) {
    await field.fill(unrelated);
    await ask.click();
    await expect(page.getByText("Try “open VS Code” or “which sessions need me?”")).toBeVisible();
  }
  expect(await page.evaluate(() => sessionStorage.getItem("reopened"))).toBeNull();
  await field.fill("Which of my coding sessions need me?");
  await ask.click();
  await page.getByRole("button", { name: "Open session", exact: true }).click();
  await expect
    .poll(() => page.evaluate(() => sessionStorage.getItem("reopened")))
    .toBe("s1");
});

test("keep the named coding providers when a status question uses the optional model", async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem("pip-session-router", "on");
    const sources = ["codex", "claude", "copilot", "vsCode"];
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
      async invoke(cmd: string, args: Record<string, string> = {}) {
        if (cmd === "classify_session_question" && args.question === "Earlier question") {
          return new Promise(resolve => {
            document.addEventListener("finish-test-classification", () => resolve("sessions"), {once: true});
          });
        }
        if (cmd === "classify_session_question") return "attention";
        if (cmd === "session_state" || cmd === "refresh_sessions")
          return {
            enabled: sources, available: true, notices: [],
            rows: [...sources.map((source) => ({
              source, id: source, title: source + " task", project: source,
              status: "needsInput", at: 1728000000,
            })), {
              source: "copilot", id: "shared", title: "Shared task", project: "Pip",
              status: "needsInput", at: 1728000000, also_seen_in: "vsCode",
            }],
          };
        if (cmd === "reopen_session") {
          sessionStorage.setItem("reopened", args.source + "/" + args.id);
          return "Opening session.";
        }
        return [];
      },
    };
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Assistant options" }).click();
  const rows = page.locator("article.result");
  await expect(rows).toHaveCount(0);
  await page.getByRole("textbox", {name:"Ask Pip"}).fill("show my sessions");
  await page.getByRole("button", {name:"Ask",exact:true}).click();
  await expect(rows).toHaveCount(5);
  for (const [phrase, titles] of [
    ["I'd like to hear from Claude and Codex", ["claude task", "codex task"]],
    ["I'd like to hear from Copilot in VS Code", ["vsCode task", "Shared task"]],
    ["I'd like to hear from Copilot CLI", ["copilot task", "Shared task"]],
    ["I'd like to hear from Copilot", ["copilot task", "vsCode task", "Shared task"]],
  ] as const) {
    await page.getByRole("textbox", { name: "Ask Pip" }).fill(phrase);
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(rows).toHaveCount(titles.length);
    for (const title of titles) await expect(rows.getByText(title, { exact: true })).toBeVisible();
    if (phrase.endsWith("in VS Code") || phrase.endsWith("CLI")) {
      await rows.filter({hasText: "Shared task"}).getByRole("button", {name: "Open session", exact: true}).click();
      const owner = phrase.endsWith("CLI") ? "copilot" : "vsCode";
      await expect.poll(() => page.evaluate(() => sessionStorage.getItem("reopened"))).toBe(owner + "/shared");
    }
  }
  const field = page.getByRole("textbox", { name: "Ask Pip" });
  const ask = page.getByRole("button", { name: "Ask", exact: true });
  await field.fill("Earlier question");
  await ask.click();
  await field.fill("Which Codex sessions need me?");
  await ask.click();
  await expect(page.getByText("codex task · Needs your input")).toBeVisible();
  await page.evaluate(async () => {
    document.dispatchEvent(new Event("finish-test-classification"));
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  });
  await expect(rows).toHaveCount(1);
  await expect(page.getByText("codex task · Needs your input")).toBeVisible();
});
