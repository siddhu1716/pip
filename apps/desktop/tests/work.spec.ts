import { test, expect } from "@playwright/test";

test("resume, focus through restart, and confirm before rolling back an import", async ({ page }) => {
  await page.addInitScript(() => {
    let stored = JSON.parse(sessionStorage.getItem("work") ?? '{"checkpoints":[],"resumed":null,"focus":null}');
    const legacy = { id: 4, saves: 1, checkpoints: 1, backupName: "legacy-4" };
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
      async invoke(cmd: string, args: Record<string, string | number> = {}) {
        if (cmd === "search_screenshots") return [];
        if (cmd === "work_state") return stored;
        if (cmd === "save_checkpoint") {
          const row = { id: args.requestId, project: args.project, nextStep: args.nextStep, createdAt: 1 };
          stored = { checkpoints: [row], resumed: row, focus: null };
        } else if (cmd === "resume_checkpoint") {
          stored.resumed = stored.checkpoints.find((c: { id: string }) => c.id === args.id);
        } else if (cmd === "start_focus") {
          const now = Math.floor(Date.now() / 1000);
          stored.focus = { id: args.requestId, checkpoint: stored.resumed, startedAt: now, deadline: now + 1500, endedAt: null };
        } else if (cmd === "finish_focus") {
          stored.focus.endedAt = stored.focus.startedAt + 5;
        } else if (cmd === "latest_legacy_import") {
          return sessionStorage.getItem("imported") ? legacy : null;
        } else if (cmd === "import_legacy_profile") {
          sessionStorage.setItem("imported", "yes");
          return legacy;
        } else if (cmd === "search_legacy_items") {
          if (!sessionStorage.getItem("imported") || !"socket diagram".includes(String(args.query))) return [];
          return [{id:"n", kind:"Note", title:"Socket diagram", source:"A note about the socket", project:"Lamp",
            note:"", ocr:"", analysis:"", added:"",visited:"", origins:[{origin:"Phone",recordedAt:""}]}];
        } else if (cmd === "rollback_legacy_import") {
          sessionStorage.removeItem("imported");
          return;
        } else throw new Error("Unknown command " + cmd);
        sessionStorage.setItem("work", JSON.stringify(stored));
        return stored;
      },
    };
  });
  await page.goto("/");
  await page.getByRole("button",{name:"Project work",exact:true}).click();
  await page.getByLabel("Checkpoint project").fill("Desk lamp");
  await page.getByLabel("Next step", {exact:true}).fill("Measure the brass hinge");
  await page.getByRole("button",{name:"Save checkpoint"}).click();
  await expect(page.getByText("Measure the brass hinge", {exact:true}).first()).toBeVisible();
  await page.getByRole("button",{name:"Start focus",exact:true}).click();
  await expect(page.getByText("Focus active", {exact:true})).toBeVisible();
  await page.reload();
  await page.getByRole("button",{name:"Project work",exact:true}).click();
  await expect(page.getByText("Focus active", {exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Finish focus"}).click();
  await expect(page.getByText("Focus finished early")).toBeVisible();
  await page.getByRole("button",{name:"Profile import"}).click();
  await page.getByRole("button",{name:"Choose old Pip folder"}).click();
  await expect.poll(()=>page.evaluate(()=>sessionStorage.getItem("imported"))).toBe(null);
  await page.getByRole("button",{name:"Confirm import"}).click();
  await expect(page.getByText("Profile imported.")).toBeVisible();
  await page.getByRole("searchbox",{name:"Search imported saves"}).fill("socket");
  await expect(page.getByText("A note about the socket")).toBeVisible();
  await page.getByRole("button",{name:"Undo import"}).click();
  await page.getByRole("button",{name:"Cancel",exact:true}).click();
  await expect(page.getByText("A note about the socket")).toBeVisible();
  await page.getByRole("button",{name:"Undo import"}).click();
  await page.getByRole("button",{name:"Confirm rollback"}).click();
  await expect(page.getByText("Import rolled back.")).toBeVisible();
  await expect(page.getByText("No imported saves found")).toBeVisible();
});
