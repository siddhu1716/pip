import { test, expect } from "@playwright/test";

test("yesterday’s recap distinguishes phone shares from a connected inbox and stays local", async ({
  page,
}) => {
  await page.addInitScript(() => {
    let linked = false;
    Object.assign(window, {
      __TAURI_INTERNALS__: {
        async invoke(cmd: string, args: Record<string, string | number> = {}) {
          if (cmd === "session_state")
            return {
              available: true,
              enabled: [],
              rows: [],
              notices: [],
              local_chat: true,
            };
          if (cmd === "cloud_connected") return false;
          if (cmd === "gmail_connected") return linked;
          if (cmd === "connect_gmail") {
            linked = true;
            return true;
          }
          if (cmd === "forget_gmail") {
            linked = false;
            return;
          }
          if (cmd === "phone_brief") return ["Transformer lecture"];
          if (cmd === "gmail_brief") {
            if (Math.abs(Number(args.end) - Number(args.start) - 86400) > 7200)
              throw Error("time range");
            return linked ? ["Project review"] : null;
          }
          if (cmd === "answer_cloud_question")
            throw Error("a briefing cannot use the cloud model");
          return [];
        },
      },
    });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Assistant options" }).click();
  const field = page.getByRole("textbox", { name: "Ask Pip" });
  await field.fill("give me my morning briefing");
  await field.press("Enter");
  await expect(
    page.getByText(/From yesterday’s phone saves: Transformer lecture/),
  ).toBeVisible();
  await page.getByText("Set up Pip", { exact: true }).click();
  await page.getByRole("button", { name: "Skip check" }).click();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: "Connect Gmail" }).click();
  await expect(
    page.getByRole("button", { name: "Disconnect Gmail" }),
  ).toBeVisible();
  await field.press("Enter");
  await expect(page.locator(".commands-panel .feedback").first()).toContainText(
    "From Gmail: Project review",
  );
  await field.fill("what did I send you yesterday?");
  await field.press("Enter");
  await expect(
    page.locator(".commands-panel .feedback").first(),
  ).not.toContainText("Gmail");
  await page.getByRole("button", { name: "Disconnect Gmail" }).click();
  await field.fill("give me my morning briefing");
  await field.press("Enter");
  await expect(
    page.locator(".commands-panel .feedback").first(),
  ).not.toContainText("Project review");
});
