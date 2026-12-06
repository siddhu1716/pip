import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { capture } from "./capture";

// A 1×1 PNG, enough for the renderer to hand over a picture's bytes.
const PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==";

test.beforeEach(async ({ page }) => {
  // The native suites check the actual file picker, SQLite profile and original bytes.
  // This fixture checks only what the shared renderer asks the native commands to do.
  await page.addInitScript(() => {
    const host = window as unknown as Record<string, unknown>;
    type Row = { captureId: number; id: string; filename: string; origin: string; project: string; reason: string; createdAt: number };
    const read = (): Row[] => JSON.parse(sessionStorage.getItem("fixture.library") ?? "[]");
    const write = (rows: Row[]) => sessionStorage.setItem("fixture.library", JSON.stringify(rows));
    host.__TAURI_INTERNALS__ = {
      async invoke(command: string, args: Record<string, unknown> | Uint8Array = {}, options?: { headers?: Record<string, string> }) {
        const rows = read();
        if (sessionStorage.getItem("fixture.fail") === command) {
          sessionStorage.removeItem("fixture.fail");
          throw "The library is busy. Try again.";
        }
        const add = (filename: string, origin: string) => {
          const item = { captureId: rows.length + 1, id: "capture-" + (rows.length + 1), filename, origin, project: "", reason: "",
            createdAt: 1796256000 + rows.length };
          write([...rows, item]);
          return item;
        };
        if (command === "search_legacy_items" || command === "search_phone_items") return [];
        if (command === "circle_shortcut") return { label: "Ctrl Alt Space", registered: true };
        if (command === "pick_screenshot") {
          if (sessionStorage.getItem("fixture.cancel")) return null;
          return { token: "chosen-file", filename: "hinge.png" };
        }
        if (command === "save_screenshot") {
          const { token, project, reason } = args as Record<string, string>;
          if (token !== "chosen-file" || project !== "" || reason !== "") throw new Error("Unexpected save " + JSON.stringify(args));
          return add("hinge.png", "Desktop file picker");
        }
        if (command === "save_image_bytes") {
          if (!(args instanceof Uint8Array) || args.length !== 70) throw new Error("Expected the picture's bytes.");
          const headers = options?.headers ?? {};
          return add(decodeURIComponent(headers["x-pip-filename"]),
            headers["x-pip-origin"] === "drop" ? "Dropped file" : "Pasted image");
        }
        if (command === "annotate_screenshot") {
          const { captureId, project, reason } = args as { captureId: number; project: string; reason: string };
          const next = rows.map(row => row.captureId === captureId ? { ...row, project, reason } : row);
          write(next);
          return next.find(row => row.captureId === captureId);
        }
        if (command === "search_screenshots") {
          const host = window as unknown as { searches?: number };
          host.searches = (host.searches ?? 0) + 1;
          // The native command answers over IPC, a few milliseconds later.
          if (sessionStorage.getItem("fixture.slow")) await new Promise(resolve => setTimeout(resolve, 60));
          const query = (args as { query: string }).query.toLowerCase();
          return rows.filter(item => [item.filename, item.project, item.reason].join("\n").toLowerCase().includes(query)).reverse();
        }
        if (command === "open_screenshot") {
          sessionStorage.setItem("fixture.opened", (args as { id: string }).id);
          return;
        }
        throw new Error("Unexpected command " + command);
      },
    };
  });
});

async function hand(page: Page, kind: "paste" | "drop", name: string, target = "document") {
  await page.evaluate(([kind, name, encoded, target]) => {
    const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
    const data = new DataTransfer();
    data.items.add(new File([bytes], name, { type: "image/png" }));
    const at = target === "document" ? document : document.querySelector(target)!;
    if (kind === "paste") at.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
    else {
      document.dispatchEvent(new DragEvent("dragover", { dataTransfer: data, bubbles: true, cancelable: true }));
      document.dispatchEvent(new DragEvent("drop", { dataTransfer: data, bubbles: true, cancelable: true }));
    }
  }, [kind, name, PNG, target]);
}

test("add a screenshot in one step, note why later, reload, search and open its original", async ({ page }) => {
  const remoteRequests: string[] = [];
  page.on("request", request => {
    if (!request.url().startsWith("http://127.0.0.1:4173/") && !request.url().startsWith("data:")) {
      remoteRequests.push(request.url());
    }
  });
  await page.goto("/");
  await expect(page.getByText("No screenshots saved yet")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Project", exact: true })).toHaveCount(0);
  await capture(page, "desk-empty.png");
  await page.getByRole("button", { name: "Add a screenshot" }).click();
  await expect(page.getByRole("region", { name: "Save or ask" }).getByRole("status")).toHaveText("Saved hinge.png.");
  const result = page.getByRole("article").filter({ hasText: "hinge.png" });
  await result.getByRole("button", { name: "Add a note" }).click();
  await expect(result.getByRole("textbox", { name: "Why I saved this" })).toBeFocused();
  await result.getByRole("textbox", { name: "Why I saved this" }).fill("Remember the brass retaining hinge");
  await result.getByRole("textbox", { name: "Project", exact: true }).fill("Desk lamp");
  await result.getByRole("button", { name: "Save note" }).click();
  await expect(page.getByText("Remember the brass retaining hinge", { exact: true })).toBeVisible();

  await page.reload();
  const search = page.getByRole("searchbox", { name: "Search saved screenshots" });
  await search.fill("not present");
  await expect(page.getByText("No matching screenshots")).toBeVisible();
  await search.fill("retaining hinge");
  const found = page.getByRole("article").filter({ hasText: "Remember the brass retaining hinge" });
  await expect(found.getByText("hinge.png", { exact: true })).toBeVisible();
  await expect(found.getByText("Desk lamp", { exact: true })).toBeVisible();
  await expect(found.getByText("Desktop file picker", { exact: true })).toBeVisible();
  await expect(found.getByText("Matched reason")).toBeVisible();
  await expect(found.getByRole("button", { name: "Edit note" })).toBeVisible();
  await capture(page, "desk-search.png");
  await found.getByRole("button", { name: "Open original" }).click();
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem("fixture.opened"))).toBe("capture-1");
  expect(remoteRequests).toEqual([]);
});

test("a screenshot saved without a project or note is found by its file name", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Add a screenshot" }).click();
  await expect(page.getByRole("region", { name: "Save or ask" }).getByRole("status")).toHaveText("Saved hinge.png.");
  await page.getByRole("searchbox", { name: "Search saved screenshots" }).fill("hinge");
  const result = page.getByRole("article").filter({ hasText: "hinge.png" });
  await expect(result.getByRole("heading", { name: "hinge.png" })).toBeVisible();
  await expect(result.locator(".project-tag")).toHaveCount(0);
  await expect(result.getByText("Matched filename")).toBeVisible();
});

test("paste or drop a picture to save it at once, while pasting into a field stays text", async ({ page }) => {
  await page.goto("/");
  const status = page.getByRole("region", { name: "Save or ask" }).getByRole("status");
  await hand(page, "paste", "Screenshot 2026-12-07 101500.png");
  await expect(status).toHaveText("Saved Screenshot 2026-12-07 101500.png.");
  await expect(page.getByRole("article").filter({ hasText: "Pasted image" })).toBeVisible();
  await hand(page, "drop", "hinge sketch.png");
  await expect(status).toHaveText("Saved hinge sketch.png.");
  await expect(page.getByRole("article").filter({ hasText: "Dropped file" })).toBeVisible();
  await hand(page, "paste", "ignored.png", "input[type=search]");
  await expect(page.getByRole("article")).toHaveCount(2);
});

test("cancel, failed saves, notes, searches and opens have recoverable states", async ({ page }) => {
  await page.goto("/");
  const add = page.getByRole("button", { name: "Add a screenshot" });
  await page.evaluate(() => sessionStorage.setItem("fixture.cancel", "yes"));
  await add.click();
  await expect(add).toBeEnabled();
  await expect(page.getByText("No screenshots saved yet")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await page.evaluate(() => { sessionStorage.removeItem("fixture.cancel"); sessionStorage.setItem("fixture.fail", "save_screenshot"); });
  await add.click();
  await expect(page.getByRole("alert")).toHaveText("The library is busy. Try again.");
  await add.click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  const result = page.getByRole("article").filter({ hasText: "hinge.png" });
  await result.getByRole("button", { name: "Add a note" }).click();
  const project = result.getByRole("textbox", { name: "Project", exact: true });
  await project.fill("Desk lamp");
  await result.getByRole("textbox", { name: "Why I saved this" }).fill("Use this finish");
  await page.evaluate(() => sessionStorage.setItem("fixture.fail", "annotate_screenshot"));
  await result.getByRole("button", { name: "Save note" }).click();
  await expect(result.getByRole("alert")).toHaveText("The library is busy. Try again.");
  await expect(project).toHaveValue("Desk lamp");
  await result.getByRole("button", { name: "Save note" }).click();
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

test("a note being written survives the Desk window regaining focus", async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem("fixture.slow", "yes"));
  await page.goto("/");
  await page.getByRole("button", { name: "Add a screenshot" }).click();
  const result = page.getByRole("article").filter({ hasText: "hinge.png" });
  await result.getByRole("button", { name: "Add a note" }).click();
  const why = result.getByRole("textbox", { name: "Why I saved this" });
  await why.fill("Copied from the supplier page");
  // Switching to another app and back refreshes the library in place.
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect.poll(() => page.evaluate(() => (window as unknown as { searches?: number }).searches ?? 0)).toBeGreaterThan(1);
  await expect(why).toHaveValue("Copied from the supplier page");
  await result.getByRole("button", { name: "Save note" }).click();
  await expect(page.getByRole("article").getByText("Copied from the supplier page")).toBeVisible();
});

test("the capture row and library remain reachable on a narrow viewport", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto("/");
  await expect(page.getByText("No screenshots saved yet")).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Assistant options" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByText("Set up Pip", { exact: true })).toBeFocused();
  for (const name of ["Circle to ask", "Save a window", "Add a screenshot"]) {
    await page.keyboard.press("Tab");
    await expect(page.getByRole("button", { name })).toBeFocused();
  }
  await page.keyboard.press("Enter");
  await expect(page.getByRole("region", { name: "Save or ask" }).getByRole("status")).toHaveText("Saved hinge.png.");
  await expect(page.getByRole("button", { name: "Add a screenshot" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("searchbox")).toBeFocused();
  const tabs = page.getByRole("navigation").getByRole("button");
  for (const tab of await tabs.all()) {
    const box = await tab.boundingBox();
    expect(box).not.toBeNull();
    expect(box!.x).toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width).toBeLessThanOrEqual(360);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("saving with the keyboard leaves focus where you move it next, even when a frame is late", async ({ page }) => {
  // A busy machine can draw the next frame late. Focus returns to the button only if nothing else has it.
  await page.addInitScript(() => {
    window.requestAnimationFrame = callback => window.setTimeout(() => callback(performance.now()), 150);
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Add a screenshot" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("region", { name: "Save or ask" }).getByRole("status")).toHaveText("Saved hinge.png.");
  await page.keyboard.press("Tab");
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(resolve)));
  await expect(page.getByRole("searchbox")).toBeFocused();
});

test("a note goes into the field you clicked, even when a frame is late", async ({ page }) => {
  await page.addInitScript(() => {
    window.requestAnimationFrame = callback => window.setTimeout(() => callback(performance.now()), 150);
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Add a screenshot" }).click();
  const result = page.getByRole("article").filter({ hasText: "hinge.png" });
  await result.getByRole("button", { name: "Add a note" }).click();
  const project = result.getByRole("textbox", { name: "Project", exact: true });
  await project.click();
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(resolve)));
  await page.keyboard.type("Desk lamp");
  await expect(project).toHaveValue("Desk lamp");
  await expect(result.getByRole("textbox", { name: "Why I saved this" })).toHaveValue("");
});
