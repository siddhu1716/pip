import { expect, test } from "@playwright/test";
import { capture } from "./capture";

test.beforeEach(async ({ page }) => {
  // The native suites check the actual file picker, SQLite profile and original bytes.
  // This fixture checks only what the shared renderer asks the native commands to do.
  await page.addInitScript(() => {
    const host = window as unknown as Record<string, unknown>;
    host.__TAURI_INTERNALS__ = {
      async invoke(command: string, args: Record<string, string> = {}) {
        const rows = JSON.parse(sessionStorage.getItem("fixture.library") ?? "[]");
        if (sessionStorage.getItem("fixture.fail") === command) {
          sessionStorage.removeItem("fixture.fail");
          throw "The library is busy. Try again.";
        }
        if (command === "search_legacy_items") return [];
        if (command === "pick_screenshot") {
          if (sessionStorage.getItem("fixture.cancel")) return null;
          return { token: "chosen-file", filename: "hinge.png" };
        }
        if (command === "save_screenshot") {
          if (args.token !== "chosen-file") throw new Error("Choose the screenshot again.");
          const item = { captureId: 1, id: "capture-1", filename: "hinge.png", origin: "Desktop file picker",
            project: args.project, reason: args.reason, createdAt: 1796256000 };
          sessionStorage.setItem("fixture.library", JSON.stringify([item]));
          return item;
        }
        if (command === "search_screenshots") {
          return rows.filter((item: { filename: string; project: string; reason: string }) =>
            [item.filename, item.project, item.reason].join("\n").toLowerCase().includes(args.query.toLowerCase()));
        }
        if (command === "open_screenshot") {
          sessionStorage.setItem("fixture.opened", args.id);
          return;
        }
        throw new Error("Unexpected command " + command);
      },
    };
  });
});

test("save a chosen screenshot with intent, reload, search and open its original", async ({ page }) => {
  const remoteRequests: string[] = [];
  page.on("request", request => {
    if (!request.url().startsWith("http://127.0.0.1:4173/") && !request.url().startsWith("data:")) {
      remoteRequests.push(request.url());
    }
  });
  await page.goto("/");
  await expect(page.getByText("No screenshots saved yet")).toBeVisible();
  await capture(page, "desk-empty.png");
  await page.getByRole("button", { name: "Choose screenshot" }).click();
  await expect(page.getByText("hinge.png", { exact: true })).toBeVisible();
  await page.getByRole("textbox", { name: "Project", exact: true }).fill("Desk lamp");
  await page.getByRole("textbox", { name: "Why I saved this" }).fill("Remember the brass retaining hinge");
  await page.getByRole("button", { name: "Save screenshot" }).click();
  await expect(page.getByText("Remember the brass retaining hinge", { exact: true })).toBeVisible();

  await page.reload();
  const search = page.getByRole("searchbox", { name: "Search saved screenshots" });
  await search.fill("not present");
  await expect(page.getByText("No matching screenshots")).toBeVisible();
  await search.fill("retaining hinge");
  const result = page.getByRole("article").filter({ hasText: "Remember the brass retaining hinge" });
  await expect(result.getByText("hinge.png", { exact: true })).toBeVisible();
  await expect(result.getByText("Desk lamp", { exact: true })).toBeVisible();
  await expect(result.getByText("Desktop file picker", { exact: true })).toBeVisible();
  await expect(result.getByText("Matched reason")).toBeVisible();
  await capture(page, "desk-search.png");
  await result.getByRole("button", { name: "Open original" }).click();
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem("fixture.opened"))).toBe("capture-1");
  expect(remoteRequests).toEqual([]);
});

test("save a screenshot without a project or note, then find it by its file name", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Choose screenshot" }).click();
  const form = page.getByRole("region", { name: "Save a screenshot" });
  await expect(form.getByRole("textbox", { name: "Project", exact: true })).not.toHaveAttribute("required");
  await form.getByRole("button", { name: "Save screenshot" }).click();
  await expect(form.getByRole("status")).toHaveText("Saved hinge.png.");
  await page.getByRole("searchbox", { name: "Search saved screenshots" }).fill("hinge");
  const result = page.getByRole("article").filter({ hasText: "hinge.png" });
  await expect(result.getByRole("heading", { name: "hinge.png" })).toBeVisible();
  await expect(result.locator(".project-tag")).toHaveCount(0);
  await expect(result.getByText("Matched filename")).toBeVisible();
});

test("cancel, failed writes and failed searches have recoverable states", async ({ page }) => {
  await page.goto("/");
  const save = page.getByRole("button", { name: "Save screenshot" });
  await expect(save).toBeDisabled();
  await page.getByRole("button", { name: "Choose screenshot" }).click();
  const project = page.getByRole("textbox", { name: "Project", exact: true });
  await expect(project).toBeFocused();
  await project.fill("Desk lamp");
  await page.getByRole("textbox", { name: "Why I saved this" }).fill("Use this finish");
  await page.evaluate(() => sessionStorage.setItem("fixture.cancel", "yes"));
  await page.getByRole("button", { name: "Change screenshot" }).click();
  await expect(page.getByText("hinge.png", { exact: true })).toBeVisible();
  await page.evaluate(() => sessionStorage.setItem("fixture.fail", "save_screenshot"));
  await save.click();
  await expect(page.getByRole("alert")).toHaveText("The library is busy. Try again.");
  await expect(project).toHaveValue("Desk lamp");
  await save.click();
  await expect(page.getByRole("article").getByText("Use this finish")).toBeVisible();
  await page.evaluate(() => sessionStorage.setItem("fixture.fail", "search_screenshots"));
  await page.getByRole("searchbox").fill("finish");
  await expect(page.getByRole("alert")).toHaveText("The library is busy. Try again.");
  await page.getByRole("button", { name: "Try again" }).click();
  const original = page.getByRole("button", { name: "Open original" });
  await page.evaluate(() => sessionStorage.setItem("fixture.fail", "open_screenshot"));
  await original.click();
  await expect(page.getByRole("article").getByRole("alert")).toBeVisible();
  await original.click();
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem("fixture.opened"))).toBe("capture-1");
});

test("the form and library remain reachable on a narrow viewport", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto("/");
  await expect(page.getByText("No screenshots saved yet")).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Assistant options" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByText("Set up Pip", { exact: true })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Circle to ask" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Save a window" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Choose screenshot" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("textbox", { name: "Project", exact: true })).toBeFocused();
  await expect(page.getByRole("searchbox")).toBeVisible();
  const tabs = page.getByRole("navigation").getByRole("button");
  for (const tab of await tabs.all()) {
    const box = await tab.boundingBox();
    expect(box).not.toBeNull();
    expect(box!.x).toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width).toBeLessThanOrEqual(360);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
