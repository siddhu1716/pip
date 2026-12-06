import { expect, test } from "@playwright/test";
import { capture } from "./capture";

test("find a phone share and reopen the received deck by its ID", async ({page}) => {
  await page.addInitScript(() => {
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
      async invoke(command: string, args: Record<string,string> = {}) {
        if (command === "search_phone_items") return args.query === "gradient" ? [{
          importId: 0, id: "sample-deck", kind: "Presentation", source: "", title: "Lecture 2.pptx",
          note: "", project: "AIML", ocr: "Gradient descent", analysis: "", added: "", visited: "",
          origins: [{origin:"Telegram",recordedAt:""}],
        }] : [];
        if (command === "open_phone_item") { sessionStorage.setItem("phone-opened", args.id); return; }
        return [];
      },
    };
  });
  await page.goto("/");
  await page.getByRole("button", {name:"Phone", exact:true}).click();
  await page.getByRole("searchbox", {name:"Search phone shares"}).fill("gradient");
  await expect(page.getByText("Lecture 2.pptx")).toBeVisible();
  await expect(page.getByText("Telegram", {exact:true})).toBeVisible();
  await page.getByRole("button", {name:"Open original"}).click();
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem("phone-opened"))).toBe("sample-deck");
  await capture(page, "desk-phone-inbox.png");
});
