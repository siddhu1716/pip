import { expect, test } from "@playwright/test";
import type { Locator, Page } from "@playwright/test";
import { readdir, readFile } from "node:fs/promises";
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

// Pip: the website's lime body, dark leaf, two eyes and a smile.
async function isPip(place: Locator) {
  await expect(place).toHaveCount(1);
  await expect(place).toBeVisible();
  await expect(place.locator(".av-eye")).toHaveCount(2);
  await expect(place.locator(".av-mouth")).toHaveCount(1);
  await expect(place.locator(".av-body")).toHaveCSS("fill", "rgb(169, 212, 112)");
  await expect(place.locator(".av-leaf")).toHaveCSS("fill", "rgb(47, 107, 66)");
}

const noSprout = (page: Page) => expect(page.locator('img[src*="sprout" i]')).toHaveCount(0);

for (const scheme of ["light", "dark"] as const) {
  test(`Pip greets beside the name and on Home in ${scheme} mode`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await desk(page);
    await isPip(page.locator(".brand .avatar"));
    await isPip(page.locator(".hero .avatar"));
    await expect(page.locator(".brand img, .hero img")).toHaveCount(0);
    await noSprout(page);
    await capture(page, `desk-home-pip-${scheme}.png`);
  });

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
  });
}

test("Settings offers no choice of character", async ({ page }) => {
  // A look stored by an earlier preview build is ignored.
  await page.addInitScript(() => localStorage.setItem("pip-look", "robot"));
  await desk(page);
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Settings", level: 1 })).toBeVisible();
  await expect(page.locator(".hero p")).toHaveText("Shortcuts, memory and bringing in an earlier Pip.");
  await expect(page.getByRole("heading", { name: "Circle to ask" })).toBeVisible();
  await expect(page.getByText(/choose your pip/i)).toHaveCount(0);
  for (const name of ["Pip", "Sprout", "Robot"])
    await expect(page.getByRole("button", { name, exact: true })).toHaveCount(0);
  await isPip(page.locator(".brand .avatar"));
  await isPip(page.locator(".hero .avatar"));
  await noSprout(page);
  await capture(page, "desk-settings-pip.png");
});

test("the circle overlay shows Pip", async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem("pip-look", "sprout");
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
  await expect(bar).toContainText("Circle anything to ask");
  await isPip(bar.locator(".avatar"));
  await expect(bar.locator("img")).toHaveCount(0);
  await noSprout(page);
  await capture(page, "desk-circle-pip.png");
});

test("the Desk bundle carries no Sprout art", async () => {
  // npm test builds dist first, so this is the code the app ships.
  const assets = await readdir("dist/assets");
  expect(assets.length).toBeGreaterThan(0);
  expect(assets.filter(name => /sprout/i.test(name))).toEqual([]);
});

test("the Desk app icon is Pip", async ({ page }) => {
  const svg = await readFile("../../design/pip.svg", "utf8");
  const icon = (await readFile("src-tauri/icons/128x128@2x.png")).toString("base64");
  const difference = await page.evaluate(async ({ svg, icon }) => {
    const pixels = async (source: string) => {
      const image = new Image();
      image.src = source;
      await image.decode();
      const context = new OffscreenCanvas(256, 256).getContext("2d")!;
      context.drawImage(image, 0, 0, 256, 256);
      return context.getImageData(0, 0, 256, 256).data;
    };
    const drawn = await pixels("data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg));
    const shipped = await pixels("data:image/png;base64," + icon);
    let total = 0;
    for (let i = 0; i < drawn.length; i++) total += Math.abs(drawn[i] - shipped[i]);
    return total / drawn.length;
  }, { svg, icon });
  expect(difference).toBeLessThan(8);
});
