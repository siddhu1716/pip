import { test, expect } from "@playwright/test";

test("an opted-in morning recap runs once per local day and stops when disabled", async ({
  page,
}) => {
  await page.clock.install({ time: new Date("2026-12-03T07:55:00Z") });
  await page.addInitScript(() => {
    Object.assign(window, {
      __TAURI_INTERNALS__: {
        async invoke(command: string, args: Record<string, string> = {}) {
          if (command === "session_state")
            return { available: true, enabled: [], rows: [], notices: [] };
          if (command === "gmail_connected" || command === "cloud_connected")
            return false;
          if (command === "phone_brief") {
            const calls = JSON.parse(
              localStorage.getItem("fixture-days") ?? "[]",
            );
            localStorage.setItem(
              "fixture-days",
              JSON.stringify([...calls, args.day]),
            );
            return ["Training notes"];
          }
          if (command === "gmail_brief") return null;
          return [];
        },
      },
    });
  });
  await page.goto("/");
  await page.getByText("Set up Pip", { exact: true }).click();
  await page.getByRole("button", { name: "Skip check" }).click();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByLabel("Show a daily briefing")).not.toBeChecked();
  await page.getByLabel("Show a daily briefing").check();
  await expect(page.getByLabel("Briefing time")).toHaveValue("08:00");
  expect(
    await page.evaluate(() => localStorage.getItem("fixture-days")),
  ).toBeNull();
  await page.clock.fastForward(6 * 60 * 1000);
  await expect(
    page.getByRole("region", { name: "Today's briefing" }),
  ).toContainText("Training notes");
  expect(await page.evaluate(() => localStorage.getItem("fixture-days"))).toBe(
    '["2026-12-02"]',
  );
  await page.reload();
  await page.getByText("Set up Pip", { exact: true }).click();
  await page.getByRole("button", { name: "Skip check" }).click();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByLabel("Show a daily briefing").uncheck();
  await page.clock.fastForward(24 * 60 * 60 * 1000);
  expect(await page.evaluate(() => localStorage.getItem("fixture-days"))).toBe(
    '["2026-12-02"]',
  );
});
