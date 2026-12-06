import { expect, test } from "@playwright/test";
import { capture } from "./capture";

test.beforeEach(async ({ page }) => {
  await page.clock.setFixedTime(new Date("2026-12-03T15:10:00Z"));
  await page.addInitScript(() => {
    const legacy = { id: 4, saves: 2, checkpoints: 1, backupName: "legacy-4" };
    const fixture = {
      importId: 4, id: "n", kind: "Note", title: "Socket diagram", source: "A note about the socket",
      project: "Desk lamp", note: "Check the ceramic socket size", ocr: "", analysis: "",
      added: "", visited: "", origins: [{ origin: "Phone", recordedAt: "" }],
    };
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
      async invoke(cmd: string, args: Record<string, string | number> = {}) {
        const now = Math.floor(Date.now() / 1000);
        const stored = JSON.parse(sessionStorage.getItem("work") ?? '{"checkpoints":[],"resumed":null,"focus":null}');
        if (stored.focus && stored.focus.endedAt === null && stored.focus.deadline <= now) {
          stored.focus.endedAt = stored.focus.deadline;
        }
        if (cmd === "search_screenshots" || cmd === "search_phone_items") return [];
        if (cmd === "memory_plugins") return { learnkitFound: false, learnkitEnabled: false, learnkitLocation: null };
        if (cmd === "circle_shortcut") return { label: "Ctrl Alt Space", registered: true };
        if (cmd === "save_checkpoint") {
          const row = { id: args.requestId, project: args.project, nextStep: args.nextStep, createdAt: now };
          stored.checkpoints = [row]; stored.resumed = row;
        } else if (cmd === "resume_checkpoint") {
          stored.resumed = stored.checkpoints.find((c: { id: string }) => c.id === args.id);
        } else if (cmd === "start_focus") {
          stored.focus = {
            id: args.requestId, checkpoint: stored.resumed, startedAt: now,
            deadline: now + Number(args.minutes) * 60, endedAt: null,
          };
        } else if (cmd === "finish_focus") {
          stored.focus.endedAt = now;
        } else if (cmd === "latest_legacy_import") {
          return sessionStorage.getItem("imported") ? legacy : null;
        } else if (cmd === "import_legacy_profile") {
          if (sessionStorage.getItem("failImport")) {
            sessionStorage.removeItem("failImport");
            throw "The original hinge image is missing.";
          }
          sessionStorage.setItem("imported", "yes");
          return legacy;
        } else if (cmd === "search_legacy_items") {
          if (!sessionStorage.getItem("imported")) return [];
          const rows = [fixture, {
            ...fixture, id: "l", kind: "link", title: "Hinge specification", source: "https://example.test/hinge",
            note: "Compare the screw spacing", origins: [{ origin: "Desktop", recordedAt: "" }],
          }];
          return rows.filter(row => (row.title + " " + row.note).toLowerCase().includes(String(args.query)));
        } else if (cmd === "rollback_legacy_import") {
          sessionStorage.removeItem("imported");
          return;
        } else if (cmd === "open_legacy_link") {
          sessionStorage.setItem("opened", JSON.stringify(args));
          return;
        } else if (cmd !== "work_state") throw new Error("Unknown command " + cmd);
        sessionStorage.setItem("work", JSON.stringify(stored));
        return stored;
      },
    };
  });
});

test("typing into a view you just opened stays there, even when a frame is late", async ({ page }) => {
  // A busy machine can draw the next frame late. The view's heading takes focus only if focus hasn't moved on.
  await page.addInitScript(() => {
    window.requestAnimationFrame = callback => window.setTimeout(() => callback(performance.now()), 150);
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Focus", exact: true }).click();
  const project = page.getByLabel("Checkpoint project");
  await project.click();
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(resolve)));
  await page.keyboard.type("Desk lamp");
  await expect(project).toHaveValue("Desk lamp");
});

test("resume a checkpoint and retain its focus deadline through restart and completion", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Focus", exact: true }).click();
  await page.getByLabel("Checkpoint project").fill("Desk lamp");
  await page.getByLabel("Next step", { exact: true }).fill("Measure the brass hinge");
  await page.getByRole("button", { name: "Save checkpoint" }).click();
  await expect(page.getByText("Measure the brass hinge", { exact: true }).first()).toBeVisible();
  await page.getByRole("button", { name: "Resume checkpoint" }).click();
  await expect(page.getByText("Checkpoint resumed.")).toBeVisible();
  await page.getByRole("button", { name: "Start focus", exact: true }).click();
  await expect(page.getByText("Focus active", { exact: true })).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Focus", exact: true }).click();
  await expect(page.getByText("Focus active", { exact: true })).toBeVisible();
  await expect(page.getByRole("timer")).toHaveText("25:00");
  await capture(page, "desk-project-work.png");
  await page.getByRole("button", { name: "Finish focus" }).click();
  await expect(page.getByText("Focus finished early")).toBeVisible();

  await page.getByLabel("Focus duration in minutes").fill("1");
  await page.getByRole("button", { name: "Start focus" }).click();
  await expect(page.getByRole("timer")).toHaveText("1:00");
  await page.clock.setFixedTime(new Date("2026-12-03T15:11:03Z"));
  await expect(page.getByText("Focus completed")).toBeVisible();
  await expect(page.getByRole("button", { name: "Start focus" })).toBeEnabled();
});

test("confirm a retry and rollback, search imported notes and explicitly open the original link", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const choose = page.getByRole("button", { name: "Choose old Pip folder" });
  const confirm = page.getByRole("button", { name: "Confirm import" });
  await choose.click();
  await expect(page.getByText(/full backup of the old database/)).toBeVisible();
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem("imported"))).toBe(null);
  await page.evaluate(() => sessionStorage.setItem("failImport", "yes"));
  await confirm.click();
  await expect(page.getByRole("alert")).toHaveText("The original hinge image is missing.");
  await expect(confirm).toHaveCount(0);
  await choose.click();
  await confirm.click();
  await expect(page.getByText("Profile imported.")).toBeVisible();
  await expect(page.getByText("legacy-4")).toBeVisible();
  const search = page.getByRole("searchbox", { name: "Search imported saves" });
  await search.fill("socket");
  await expect(page.getByText("A note about the socket")).toBeVisible();
  await expect(page.getByRole("article").getByText("Phone", { exact: true })).toBeVisible();
  await capture(page, "desk-profile-import.png");

  await search.fill("hinge");
  await page.getByRole("button", { name: "Open link" }).click();
  const args = await page.evaluate(() => JSON.parse(sessionStorage.getItem("opened")!));
  expect(args).toEqual({ importId: 4, id: "l" });
  await page.getByRole("button", { name: "Undo import" }).click();
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(page.getByText("Hinge specification")).toBeVisible();
  await page.getByRole("button", { name: "Undo import" }).click();
  await page.getByRole("button", { name: "Confirm rollback" }).click();
  await expect(page.getByText("Import rolled back.")).toBeVisible();
  await expect(page.getByText("No imported saves found")).toBeVisible();
});

test("find and open an imported save from the everyday Desk after leaving the import screen", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByRole("button", { name: "Choose old Pip folder" }).click();
  await page.getByRole("button", { name: "Confirm import" }).click();
  await expect(page.getByText("Profile imported.")).toBeVisible();
  await page.getByRole("button", { name: "Home", exact: true }).click();
  const search = page.getByRole("searchbox", { name: "Search saved screenshots" });
  await search.fill("spacing");
  const saved = page.getByRole("article").filter({ hasText: "Hinge specification" });
  await expect(saved.getByText("Compare the screw spacing")).toBeVisible();
  await expect(saved.getByText("Desktop", { exact: true })).toBeVisible();
  await expect(saved.getByText("Matched reason")).toBeVisible();
  await saved.getByRole("button", { name: "Open link" }).click();
  expect(await page.evaluate(() => JSON.parse(sessionStorage.getItem("opened")!))).toEqual({ importId: 4, id: "l" });
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByRole("button", { name: "Undo import" }).click();
  await page.getByRole("button", { name: "Confirm rollback" }).click();
  await expect(page.getByText("Import rolled back.")).toBeVisible();
  await page.getByRole("button", { name: "Home", exact: true }).click();
  await expect(search).toHaveValue("spacing");
  await expect(page.getByText("No matching screenshots")).toBeVisible();
  await expect(saved).toHaveCount(0);
});
