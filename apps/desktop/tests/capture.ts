import type { Page } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";

export async function capture(page: Page, name: string) {
  const folder = process.env.PIP_DESK_EVIDENCE;
  if (!folder) return;
  await mkdir(folder, { recursive: true });
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
  // Entrance fades are finished first, so evidence shows the settled interface rather than a frame of a fade.
  await page.screenshot({ path: join(folder, name), animations: "disabled" });
}
