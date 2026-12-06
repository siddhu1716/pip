import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { capture } from "./capture";

const root = resolve("../..");
const surfaces = [
  { width: 360, scheme: "light" },
  { width: 768, scheme: "light" },
  { width: 1280, scheme: "light" },
  { width: 390, scheme: "dark" },
  { width: 1280, scheme: "dark" },
] as const;

for (const { width, scheme } of surfaces) {
  test(`Desk speech, navigation and focus at ${width}px in ${scheme} mode`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.emulateMedia({ colorScheme: scheme });
    await page.addInitScript(() => Object.assign(window, {
      __TAURI_INTERNALS__: { invoke: async (command: string) => command === "session_state"
        ? { available: true, enabled: [], rows: [], notices: [] } : [] },
    }));
    await page.goto("/");
    const talk = page.locator(".hero").getByRole("button", { name: "Talk to Pip" });
    const navigation = page.getByRole("navigation", { name: "Desk views" });
    await expect(talk).toBeVisible();
    await expect(navigation.getByRole("button")).toHaveCount(6);
    await page.keyboard.press("Tab");
    await expect(talk).toBeFocused();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    for (const button of await navigation.getByRole("button").all()) {
      const box = await button.boundingBox();
      expect(box!.height).toBeGreaterThanOrEqual(44);
      expect(box!.y + box!.height).toBeLessThanOrEqual(801);
    }
    await capture(page, `pip-desk-${width}-${scheme}.png`);
  });
}

test("dark navigation keeps its label and selection colors in sync", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "no-preference" });
  await page.addInitScript(() => Object.assign(window, {
    __TAURI_INTERNALS__: { invoke: async () => [] },
  }));
  await page.goto("/");
  const navigation = page.getByRole("navigation", { name: "Desk views" });
  const first = navigation.getByRole("button", { name: "Home" });
  const next = navigation.getByRole("button", { name: "My day" });
  const selectedColors = await first.evaluate(button => {
    const style = getComputedStyle(button);
    return [style.color, style.backgroundColor];
  });
  const colorsAfterSelection = await next.evaluate(async button => {
    button.click();
    await new Promise(requestAnimationFrame);
    const style = getComputedStyle(button);
    return [style.color, style.backgroundColor];
  });
  expect(colorsAfterSelection).toEqual(selectedColors);
});

test("iPhone uses the same palette as Android and the Desk", async () => {
  const read = (path: string) => readFile(resolve(root, path), "utf8");
  const android = async (folder: string) => Object.fromEntries(
    [...(await read(`mobile/android/app/src/main/res/${folder}/colors.xml`))
      .matchAll(/<color name="pip_(\w+)">(#[0-9a-f]{6})<\/color>/gi)]
      .map(([, token, color]) => [token, color.toLowerCase()]),
  );
  const light = await android("values");
  const dark = { ...light, ...(await android("values-night")) };
  type Entry = { appearances?: { value: string }[]; color: { components: Record<string, string> } };
  const iphone = async (name: string) => {
    const { colors } = JSON.parse(await read(`mobile/ios/Shared/Palette.xcassets/${name}.colorset/Contents.json`)) as { colors: Entry[] };
    const hex = (entry: Entry) => "#" + ["red", "green", "blue"].map(channel => {
      const value = entry.color.components[channel];
      const byte = value.startsWith("0x") ? parseInt(value, 16) : Math.round(parseFloat(value) * 255);
      return byte.toString(16).padStart(2, "0");
    }).join("");
    const universal = colors.find(entry => !entry.appearances)!;
    const night = colors.find(entry => entry.appearances?.some(look => look.value === "dark")) ?? universal;
    return [hex(universal), hex(night)];
  };
  expect(Object.keys(light).length).toBeGreaterThanOrEqual(8);
  for (const token of Object.keys(light)) {
    const name = "Pip" + token.split("_").map(part => part[0].toUpperCase() + part.slice(1)).join("");
    expect(await iphone(name), name).toEqual([light[token], dark[token]]);
  }
  // Pine text is unreadable on the dark card, so the iPhone accent switches to pear.
  expect(await iphone("PipAccent")).toEqual([light.pine, dark.pear]);
});

test("the website uses the same palette as the apps", async () => {
  const read = (path: string) => readFile(resolve(root, path), "utf8");
  const tokens = (source: string, pattern: RegExp) => Object.fromEntries(
    [...source.matchAll(pattern)].map(([, token, color]) => [token.replace(/_/g, "-"), color.toLowerCase()]),
  );
  const android = async (folder: string) =>
    tokens(await read(`mobile/android/app/src/main/res/${folder}/colors.xml`), /<color name="pip_(\w+)">(#[0-9a-f]{6})<\/color>/gi);
  const light = await android("values");
  const dark = { ...light, ...(await android("values-night")) };
  const css = await read("website/dist/style.css");
  const night = css.indexOf("@media (prefers-color-scheme: dark)");
  const site = tokens(css.slice(0, night), /--pip-([a-z-]+):\s*(#[0-9a-f]{6})/gi);
  const nightRoot = css.indexOf(":root", night);
  const siteDark = { ...site, ...tokens(css.slice(nightRoot, css.indexOf("}", nightRoot)), /--pip-([a-z-]+):\s*(#[0-9a-f]{6})/gi) };
  expect(Object.keys(site).length).toBeGreaterThanOrEqual(8);
  expect(site).toEqual(light);
  expect(siteDark).toEqual(dark);
});

for (const scheme of ["light", "dark"] as const) {
  test(`phone pairing and Android use the same ${scheme} palette`, async ({ page }) => {
    const css = await readFile(resolve(root, "phone_web/pip-theme.css"), "utf8");
    const resource = scheme === "dark" ? "values-night" : "values";
    const native = await readFile(resolve(root, `mobile/android/app/src/main/res/${resource}/colors.xml`), "utf8");
    const tokens = [...native.matchAll(/<color name="pip_(\w+)">(#[0-9a-f]{6})<\/color>/gi)];
    const scope = scheme === "dark" ? css.slice(css.indexOf("@media")) : css.split("@media")[0];
    expect(tokens.length).toBeGreaterThanOrEqual(5);
    for (const [, token, color] of tokens) {
      expect(scope.toLowerCase()).toContain(`--pip-${token.replaceAll("_", "-")}: ${color.toLowerCase()};`);
    }
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme: scheme });
    await page.route("http://pip-phone.test/**", async route => {
      const path = new URL(route.request().url()).pathname;
      if (path.startsWith("/v1/")) {
        await route.fulfill({ status: 401, contentType: "application/json", body: '{"error":"Please pair this device."}' });
        return;
      }
      const name = path === "/" ? "index.html" : path.slice(1);
      if (!["index.html", "pip-theme.css", "phone.css", "phone.js", "sprout.png", "manifest.webmanifest", "sw.js"].includes(name)) {
        await route.abort();
        return;
      }
      await route.fulfill({ path: resolve(root, "phone_web", name) });
    });
    await page.goto("http://pip-phone.test/");
    await expect(page.getByRole("heading", { name: "My Pip" })).toBeVisible();
    const button = page.getByRole("button", { name: "Pair with Pip" });
    expect((await button.boundingBox())!.height).toBeGreaterThanOrEqual(48);
    await expect(page.getByLabel("One-time code")).toBeVisible();
    await capture(page, `pip-phone-pairing-${scheme}.png`);
  });
}
