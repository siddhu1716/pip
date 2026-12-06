import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { capture } from "./capture";

// A still "display" with one window, Notes — Draft, at x 500–900 and y 60–360 of 1000×600.
const DISPLAY = "data:image/svg+xml," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="600">
<defs><linearGradient id="g" x2="1" y2="1"><stop offset="0" stop-color="#244a6b"/><stop offset="1" stop-color="#6b8fb0"/></linearGradient></defs>
<rect width="1000" height="600" fill="url(#g)"/>
<rect x="60" y="110" width="380" height="250" rx="10" fill="#f4f4f4"/><rect x="60" y="110" width="380" height="34" rx="10" fill="#d9d9d9"/>
<text x="76" y="133" font-family="Segoe UI" font-size="14">Browser — Hinge suppliers</text>
<rect x="500" y="60" width="400" height="300" rx="10" fill="#fffef9"/><rect x="500" y="60" width="400" height="34" rx="10" fill="#e6ebe1"/>
<text x="516" y="83" font-family="Segoe UI" font-size="14">Notes — Draft</text>
<text x="530" y="160" font-family="Segoe UI" font-size="22">Brass retaining hinge, 4 mm</text>
<text x="530" y="200" font-family="Segoe UI" font-size="16" fill="#555">Order two for the desk lamp</text></svg>`);

type Call = [string, Record<string, unknown>];

async function overlay(page: Page) {
  await page.setViewportSize({ width: 1000, height: 600 });
  await page.addInitScript(image => {
    const calls: Call[] = [];
    Object.assign(window, {
      calls,
      __TAURI_INTERNALS__: {
        metadata: { currentWindow: { label: "circle" } },
        transformCallback: () => 1,
        async invoke(command: string, args: Record<string, unknown> = {}) {
          const { onDelta, ...rest } = args as { onDelta?: { onmessage: (text: string) => void } };
          calls.push([command, rest]);
          if (command === "circle_frame") return { image, width: 1000, height: 600, mode: "ask", shortcut: "Ctrl Alt Space",
            windows: [{ title: "Notes — Draft", x: 0.5, y: 0.1, width: 0.4, height: 0.5 },
                      { title: "Browser — Hinge suppliers", x: 0.06, y: 0.1833, width: 0.38, height: 0.4167 }] };
          if (command === "read_circle") return "Brass retaining hinge, 4 mm";
          if (command === "ask_circle") {
            onDelta?.onmessage("A 4 mm brass ");
            return "A 4 mm brass hinge that holds the lamp arm.";
          }
          if (command === "save_circle_window") return { filename: "Notes — Draft.png" };
          return null;
        },
      },
    });
  }, DISPLAY);
  await page.goto("/");
  await expect.poll(() => commands(page)).toContain("reveal_circle");
}

const calls = (page: Page) => page.evaluate(() => (window as unknown as { calls: Call[] }).calls);
const commands = async (page: Page) => (await calls(page)).map(([command]) => command);

async function circle(page: Page, points: [number, number][]) {
  await page.mouse.move(...points[0]);
  await page.mouse.down();
  for (const point of points.slice(1)) await page.mouse.move(...point, { steps: 4 });
  await page.mouse.up();
}

test("circle a part to read and ask about it, then save the whole window", async ({ page }) => {
  await overlay(page);
  await expect(page.getByRole("toolbar", { name: "Circle to ask" })).toContainText("Circle anything to ask");
  await circle(page, [[520, 130], [700, 120], [880, 150], [860, 220], [640, 230], [520, 190]]);
  const card = page.getByRole("region", { name: "Ask about this" });
  await expect(card.getByText("Brass retaining hinge, 4 mm")).toBeVisible();
  const question = card.getByRole("textbox", { name: "Ask about this" });
  await expect(question).toBeFocused();
  await question.fill("What is it for?");
  await card.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(card.getByText("A 4 mm brass hinge that holds the lamp arm.")).toBeVisible();
  await capture(page, "circle-ask.png");

  const asked = (await calls(page)).find(([command]) => command === "ask_circle")![1] as
    { part: { x: number; y: number; width: number; height: number }; question: string; seen: string };
  expect(asked.question).toBe("What is it for?");
  expect(asked.seen).toBe("Brass retaining hinge, 4 mm");
  expect(asked.part.x).toBeCloseTo(0.52, 2);
  expect(asked.part.y).toBeCloseTo(0.2, 2);
  expect(asked.part.width).toBeCloseTo(0.36, 2);
  expect(asked.part.height).toBeCloseTo(0.1833, 2);
  expect(await commands(page)).not.toContain("save_circle_window");

  await card.getByRole("button", { name: "Save window" }).click();
  await expect(page.getByRole("status")).toHaveText("Saved Notes — Draft.png to Pip ✓");
  const saved = (await calls(page)).filter(([command]) => command === "save_circle_window");
  // Only the window's place in the list crosses to the Desk, never the circled part.
  expect(saved).toEqual([["save_circle_window", { window: 0 }]]);
  await expect.poll(() => commands(page)).toContain("close_circle");
});

test("hover and click a window to save it, or close with Escape", async ({ page }) => {
  await overlay(page);
  await page.mouse.move(250, 250);
  await expect(page.getByText("Click to save · Browser — Hinge suppliers")).toBeVisible();
  await capture(page, "circle-window.png");
  await page.mouse.click(250, 250);
  await expect.poll(async () => (await calls(page)).filter(([command]) => command === "save_circle_window"))
    .toEqual([["save_circle_window", { window: 1 }]]);
  await expect(page.getByRole("status")).toContainText("to Pip ✓");

  await page.reload();
  await expect.poll(() => commands(page)).toContain("reveal_circle");
  await page.getByRole("button", { name: "Save whole screen" }).focus();
  await page.keyboard.press("Escape");
  await expect.poll(() => commands(page)).toContain("close_circle");
  expect(await commands(page)).not.toContain("save_circle_window");
});

test("a click beside an open card puts it away without saving", async ({ page }) => {
  await overlay(page);
  await circle(page, [[520, 130], [880, 150], [860, 230], [520, 190]]);
  await expect(page.getByRole("region", { name: "Ask about this" })).toBeVisible();
  await page.mouse.click(960, 560);
  await expect(page.getByRole("region", { name: "Ask about this" })).toHaveCount(0);
  expect(await commands(page)).not.toContain("save_circle_window");
});
