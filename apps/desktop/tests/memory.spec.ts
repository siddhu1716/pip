import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { capture } from "./capture";

type Call = [string, Record<string, unknown>];

async function desk(page: Page) {
  await page.addInitScript(() => {
    const calls: Call[] = [];
    Object.assign(window, {
      calls,
      __TAURI_INTERNALS__: {
        transformCallback: () => 1,
        async invoke(command: string, args: Record<string, unknown> = {}) {
          calls.push([command, args]);
          const found = sessionStorage.getItem("installed") === "yes";
          const enabled = sessionStorage.getItem("enabled") === "yes";
          const plugins = () => ({ learnkitFound: found, learnkitEnabled: enabled && found,
            learnkitLocation: found ? "C:\\Users\\me\\.local\\bin\\learnkit.exe" : null });
          if (command === "memory_plugins") return plugins();
          if (command === "set_learnkit") {
            sessionStorage.setItem("enabled", args.enabled ? "yes" : "no");
            return { ...plugins(), learnkitEnabled: Boolean(args.enabled) };
          }
          if (command === "learned_routines")
            return [{ trigger: "start work", steps: ["launch_app", "open_focus"], uses: 3 }];
          if (command === "session_state") return { available: false, enabled: [], rows: [], notices: [] };
          if (command === "launch_app") return "Opening VS Code.";
          if (command === "circle_shortcut") return { label: "Ctrl Alt Space", registered: true };
          if (command === "learn_routine" || command === "latest_legacy_import") return null;
          return [];
        },
      },
    });
  });
  await page.goto("/");
}

const calls = (page: Page) => page.evaluate(() => (window as unknown as { calls: Call[] }).calls);

test("LearnKit stays off until it is installed and turned on, then lists learned routines", async ({ page }) => {
  await desk(page);
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const memory = page.getByRole("region", { name: "Memory" });
  await expect(memory.getByText("Pip library")).toBeVisible();
  await expect(memory.getByText("Supermemory")).toBeVisible();
  const toggle = memory.getByRole("checkbox", { name: "LearnKit routines" });
  await expect(toggle).toBeDisabled();
  await expect(memory.getByText('pipx install "learnkit-ai[coding-agents]"')).toBeVisible();
  expect((await calls(page)).map(([command]) => command)).not.toContain("learned_routines");

  await page.evaluate(() => sessionStorage.setItem("installed", "yes"));
  await memory.getByRole("button", { name: "Check again" }).click();
  await expect(toggle).toBeEnabled();
  await expect(toggle).not.toBeChecked();
  await toggle.check();
  await expect(toggle).toBeChecked();
  expect((await calls(page)).filter(([command]) => command === "set_learnkit")).toEqual([["set_learnkit", { enabled: true }]]);
  const routines = memory.getByRole("list", { name: "Learned routines" });
  await expect(routines).toContainText("start work Launch app → Open focus");
  await expect(routines).toContainText("used 3×");
  await capture(page, "desk-memory.png");
  await toggle.uncheck();
  await expect(routines).toHaveCount(0);
});

test("a request reports its steps for LearnKit without message text", async ({ page }) => {
  await desk(page);
  await page.getByRole("button", { name: "Assistant options" }).click();
  await page.getByLabel("Ask Pip").fill("Open VS Code");
  await page.getByLabel("Ask Pip").press("Enter");
  await expect(page.getByText("Opening VS Code.")).toBeVisible();
  await expect.poll(async () => (await calls(page)).filter(([command]) => command === "learn_routine")).toEqual([[
    "learn_routine",
    { task: "Open VS Code", steps: [{ tool: "launch_app", args: { name: "vs code" }, ok: true, result: "Opening VS Code." }], reply: "" },
  ]]);
});
