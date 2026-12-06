import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { capture } from "./capture";

async function desk(page: Page) {
  await page.addInitScript(() => Object.assign(window, {
    __TAURI_INTERNALS__: {
      transformCallback: () => 1,
      async invoke(command: string) {
        if (command === "session_state") return { available: true, enabled: [], rows: [], notices: [] };
        if (command === "circle_shortcut") return { label: "Ctrl Alt Space", registered: true };
        if (command === "memory_plugins") return { learnkitFound: false, learnkitEnabled: false, learnkitLocation: null };
        if (command === "latest_legacy_import") return null;
        return [];
      },
    },
  }));
  await page.goto("/");
}

// The character beside the view's title, and the small one beside the name.
const shown = (page: Page) => ({ hero: page.locator(".hero .avatar"), brand: page.locator(".brand .avatar") });

async function showsOnly(page: Page, look: string) {
  for (const place of Object.values(shown(page))) {
    await expect(place).toHaveCount(1);
    await expect(place).toBeVisible();
    await expect(place).toHaveAttribute("data-look", look);
  }
}

test("Pip is the default look, and the look chosen in Settings stays after a restart", async ({ page }) => {
  await desk(page);
  await showsOnly(page, "pip");

  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const looks = page.getByRole("group", { name: "Choose your Pip" });
  await expect(looks.getByRole("button")).toHaveCount(3);
  const [pip, sprout, robot] = ["Pip", "Sprout", "Robot"].map(name => looks.getByRole("button", { name, exact: true }));
  await expect(pip).toHaveAttribute("aria-pressed", "true");
  await expect(sprout).toHaveAttribute("aria-pressed", "false");
  await expect(robot).toHaveAttribute("aria-pressed", "false");

  await robot.click();
  await expect(robot).toHaveAttribute("aria-pressed", "true");
  await expect(pip).toHaveAttribute("aria-pressed", "false");
  await showsOnly(page, "robot");
  await capture(page, "desk-choose-look.png");

  await page.reload();
  await expect(page.getByRole("heading", { name: "My Pip" })).toBeVisible();
  await showsOnly(page, "robot");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(robot).toHaveAttribute("aria-pressed", "true");
  await expect(pip).toHaveAttribute("aria-pressed", "false");
  await expect(sprout).toHaveAttribute("aria-pressed", "false");

  // The keyboard chooses too.
  await sprout.focus();
  await page.keyboard.press("Space");
  await expect(sprout).toHaveAttribute("aria-pressed", "true");
  await expect(robot).toHaveAttribute("aria-pressed", "false");
  await showsOnly(page, "sprout");
  await capture(page, "desk-look-sprout.png");
});

for (const scheme of ["light", "dark"] as const) {
  test(`Home greets on a card like the website in ${scheme} mode`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await desk(page);
    const hero = page.locator(".hero");
    const [background, card, heading] = await hero.evaluate(element => {
      const probe = document.createElement("i");
      probe.style.color = "var(--pip-card)";
      element.append(probe);
      const colors = [getComputedStyle(element).backgroundColor, getComputedStyle(probe).color];
      probe.remove();
      return [...colors, getComputedStyle(element.querySelector("h1")!).fontFamily];
    });
    expect(background).toBe(card);
    expect(heading).toContain("DM Serif Text");
    await showsOnly(page, "pip");
  });
}

for (const { width, scheme } of [
  { width: 390, scheme: "light" }, { width: 1280, scheme: "light" },
  { width: 390, scheme: "dark" }, { width: 1280, scheme: "dark" },
] as const) {
  test(`Choose your Pip fits at ${width}px in ${scheme} mode`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.emulateMedia({ colorScheme: scheme });
    await desk(page);
    await page.getByRole("button", { name: "Settings", exact: true }).click();
    const looks = page.getByRole("group", { name: "Choose your Pip" });
    await looks.getByRole("button", { name: "Robot", exact: true }).click();
    for (const button of await looks.getByRole("button").all()) {
      const box = (await button.boundingBox())!;
      expect(box.height).toBeGreaterThanOrEqual(44);
      expect(box.x + box.width).toBeLessThanOrEqual(width);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await capture(page, `desk-settings-look-${width}-${scheme}.png`);
  });
}

test("the circle overlay shows the chosen look, and follows a new choice", async ({ page }) => {
  await page.addInitScript(() => {
    if (!sessionStorage.getItem("chosen")) {
      localStorage.setItem("pip-look", "robot");
      sessionStorage.setItem("chosen", "yes");
    }
    Object.assign(window, {
      __TAURI_INTERNALS__: {
        metadata: { currentWindow: { label: "circle" } },
        transformCallback: () => 1,
        async invoke(command: string) {
          if (command === "circle_frame") return { image: "data:image/gif;base64,R0lGODlhAQABAAAAACw=", width: 1, height: 1,
            mode: "ask", shortcut: "Ctrl Alt Space", windows: [] };
          return null;
        },
      },
    });
  });
  await page.goto("/");
  const bar = page.getByRole("toolbar", { name: "Circle to ask" });
  await expect(bar.locator(".avatar")).toHaveCount(1);
  await expect(bar.locator(".avatar")).toHaveAttribute("data-look", "robot");
  // Settings in the Desk window changes the same stored choice.
  await page.evaluate(() => {
    localStorage.setItem("pip-look", "sprout");
    window.dispatchEvent(new StorageEvent("storage", { key: "pip-look", newValue: "sprout" }));
  });
  await expect(bar.locator(".avatar")).toHaveAttribute("data-look", "sprout");
});
