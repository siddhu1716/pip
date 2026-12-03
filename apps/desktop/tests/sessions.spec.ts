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
  await page.getByRole("button", { name: "Commands and sessions" }).click();
  await page
    .getByRole("textbox", { name: "Ask Pip" })
    .fill("Which of my coding sessions need me?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByText("C:/work/Pip", { exact: true })).toBeVisible();
  await expect(page.getByText("C:/work/Other", { exact: true })).toHaveCount(0);
  await capture(page, "coding-sessions.png");
  await page.getByRole("button", { name: "Open session", exact: true }).click();
  await expect
    .poll(() => page.evaluate(() => sessionStorage.getItem("reopened")))
    .toBe("s1");
});
