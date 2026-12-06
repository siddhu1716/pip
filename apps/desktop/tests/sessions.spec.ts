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

test.describe("Codex usage", () => {
  test.use({ timezoneId: "UTC", locale: "en-US" });

  // Monday 7 December 2026, 10:00 UTC.
  const now = Date.parse("2026-12-07T10:00:00Z");
  const at = (iso: string) => Date.parse(iso) / 1000;
  const limits = [
    { label: "5-hour", used_percent: 82.4, resets_at: at("2026-12-07T14:20:00Z"), window_minutes: 300 },
    { label: "Weekly", used_percent: 31, resets_at: at("2026-12-10T09:00:00Z"), window_minutes: 10080 },
    // A window that has already reset is old news.
    { label: "2-day", used_percent: 99, resets_at: at("2026-12-06T10:00:00Z"), window_minutes: 2880 },
  ];

  test("the session list says how much Codex use is left and when it resets", async ({ page }) => {
    await page.clock.setFixedTime(now);
    await page.addInitScript((limits) => {
      const row = { source: "codex", id: "s2", title: "Add retry", project: "C:/work/pip-link", status: "turnFinished", at: 1796637600 };
      (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
        async invoke(cmd: string) {
          if (cmd === "session_state" || cmd === "refresh_sessions")
            return { enabled: ["codex"], rows: [row], notices: [], available: true, limits };
          return [];
        },
      };
    }, limits);
    await page.goto("/");
    await page.getByRole("button", { name: "Assistant options" }).click();
    await page.getByRole("textbox", { name: "Ask Pip" }).fill("show my sessions");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    const usage = page.getByRole("region", { name: "Codex usage" });
    await expect(usage).toContainText(/Codex 5-hour limit: 82% used · resets at 2:20\sPM/);
    await expect(usage).toContainText(/Codex Weekly limit: 31% used · resets Thursday at 9:00\sAM/);
    await expect(usage).not.toContainText("2-day");
  });

  test("the morning update mentions a Codex limit only when it is nearly used up", async ({ page }) => {
    await page.clock.setFixedTime(now);
    await page.addInitScript((limits) => {
      (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
        async invoke(cmd: string) {
          if (cmd === "session_state" || cmd === "refresh_sessions")
            return { enabled: ["codex"], rows: [], notices: [], available: true, local_chat: true, limits };
          if (cmd === "phone_brief") return [];
          if (cmd === "gmail_brief") return null;
          if (cmd === "cloud_connected" || cmd === "gmail_connected") return false;
          return [];
        },
      };
    }, limits);
    await page.goto("/");
    await page.getByRole("button", { name: "Assistant options" }).click();
    const field = page.getByRole("textbox", { name: "Ask Pip" });
    await field.fill("give me my morning briefing");
    await field.press("Enter");
    const brief = page.locator(".commands-panel .feedback").first();
    await expect(brief).toContainText(/Codex’s 5-hour limit is 82% used and resets at 2:20\sPM\./);
    await expect(brief).not.toContainText("Weekly");
  });
});
test("answer Claude Code permission prompts from a paired phone", async ({ page }) => {
  await page.addInitScript(() => {
    let state = { enabled: ["claude"], hooks: [] as string[], approvals: false, rows: [], notices: [], available: true };
    const calls: unknown[] = [];
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
      async invoke(cmd: string, args: Record<string, unknown> = {}) {
        if (cmd === "session_state" || cmd === "refresh_sessions") return state;
        if (cmd === "enable_phone_approvals") {
          calls.push(args);
          sessionStorage.setItem("approval-calls", JSON.stringify(calls));
          // Pip turns on Claude Code's live status with approvals. Its events withdraw stale requests.
          state = { ...state, approvals: args.enabled === true, hooks: args.enabled ? ["claude"] : state.hooks };
          return state;
        }
        return [];
      },
    };
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Assistant options" }).click();
  await page.getByText("Live provider events").click();
  const phone = page.getByRole("checkbox", { name: "Answer permission prompts from my phone" });
  await expect(phone).not.toBeChecked();
  await expect(page.getByText(/asks your paired phone first.*90 seconds/)).toBeVisible();
  await phone.check();
  await expect(phone).toBeChecked();
  const live = page.locator("details", { hasText: "Live provider events" }).getByRole("checkbox", { name: "Claude Code" });
  await expect(live).toBeChecked();
  await phone.uncheck();
  await expect(phone).not.toBeChecked();
  await expect(live).toBeChecked();
  expect(await page.evaluate(() => JSON.parse(sessionStorage.getItem("approval-calls") ?? "[]"))).toEqual([
    { enabled: true },
    { enabled: false },
  ]);
});