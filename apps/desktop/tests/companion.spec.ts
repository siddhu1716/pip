import { expect, test } from "@playwright/test";
import { capture } from "./capture";

test("a WhatsApp request stays editable until the owner opens the draft", async ({
  page,
}) => {
  await page.addInitScript(() => {
    (window as any).__TAURI_INTERNALS__ = {
      invoke: async (cmd: string, args: any) => {
        if (cmd === "session_state")
          return { available: true, enabled: [], rows: [], notices: [] };
        if (cmd === "open_whatsapp_draft")
          sessionStorage.setItem("draft", JSON.stringify(args));
        return [];
      },
    };
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Commands and sessions" }).click();
  await page
    .getByRole("textbox", { name: "Ask Pip" })
    .fill("Tell Maya on WhatsApp I’ll be ten minutes late");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(
    page.getByRole("textbox", { name: "Message draft" }),
  ).toHaveValue("I’ll be ten minutes late");
  expect(await page.evaluate(() => sessionStorage.getItem("draft"))).toBeNull();
  await page.getByLabel("WhatsApp number").fill("+15550100123");
  await capture(page, "review-whatsapp.png");
  await page.getByRole("button", { name: "Open WhatsApp draft" }).click();
  await expect
    .poll(() =>
      page.evaluate(
        () => JSON.parse(sessionStorage.getItem("draft") ?? "{}").text,
      ),
    )
    .toBe("I’ll be ten minutes late");
});

test("overdue reminders surface after restart and open the saved day", async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.assign(window, {
      __TAURI_INTERNALS__: {
        invoke: async (cmd: string) => {
          if (cmd === "day_items")
            return [
              {
                id: "demo",
                kind: "reminder",
                title: "Call Maya",
                due: 1,
                done: false,
              },
            ];
          if (cmd === "reminder_attention")
            sessionStorage.setItem("attention", "yes");
          return [];
        },
      },
    });
  });
  await page.goto("/");
  await page
    .getByRole("button", { name: "View reminder", exact: true })
    .click();
  await expect(page.getByRole("heading", { name: "Call Maya" })).toBeVisible();
  await capture(page, "my-day.png");
  await expect
    .poll(() => page.evaluate(() => sessionStorage.getItem("attention")))
    .toBe("yes");
});
