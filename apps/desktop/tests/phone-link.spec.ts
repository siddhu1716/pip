import { expect, test } from "@playwright/test";
import { capture } from "./capture";

test.beforeEach(async ({ page }) => {
  // Pip Desk's phone receiver, as the native commands report it.
  await page.addInitScript(() => {
    const host = window as unknown as Record<string, unknown>;
    const link = { receiving: false, address: "", phones: [] as { id: string; name: string; paired: number }[] };
    host.phonePairs = () => link.phones.push({ id: "phone-1", name: "Phone", paired: 1796256000 });
    host.__TAURI_INTERNALS__ = {
      async invoke(command: string, args: Record<string, unknown> = {}) {
        if (sessionStorage.getItem("fixture.fail") === command) {
          sessionStorage.removeItem("fixture.fail");
          throw "Pip couldn't receive on 192.168.1.20:47634. Another app may be using that port.";
        }
        if (command === "phone_link_state") return structuredClone(link);
        if (command === "set_phone_link") {
          link.receiving = Boolean(args.receiving);
          link.address = link.receiving ? "https://192.168.1.20:47634" : "";
          return structuredClone(link);
        }
        if (command === "pair_phone") {
          return { link: `pip://pair?u=https%3A%2F%2F192.168.1.20%3A47634&c=one-use-code-0123456789&f=${"a".repeat(64)}&n=Desk`,
                   expires: Math.floor(Date.now() / 1000) + 300 };
        }
        if (command === "remove_phone") {
          link.phones = link.phones.filter(phone => phone.id !== args.id);
          return structuredClone(link);
        }
        return [];
      },
    };
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Phone", exact: true }).click();
});

test("pair a phone with a one-use code, see it paired, then remove it", async ({ page }) => {
  const panel = page.getByRole("region", { name: "Send from your phone" });
  await panel.getByRole("button", { name: "Receive from phones" }).click();
  await expect(panel.getByText("Receiving on this network at https://192.168.1.20:47634. 0 of 3 phones paired.")).toBeVisible();
  await panel.getByRole("button", { name: "Pair a phone" }).click();
  const code = panel.getByRole("img", { name: "Pairing code for your phone" });
  await expect(code).toHaveAttribute("src", /^data:image\/svg\+xml/);
  await expect(panel.getByText(/expires in [45]:\d\d/)).toBeVisible();
  await capture(page, "desk-phone-pairing.png");

  await page.evaluate(() => (window as unknown as { phonePairs: () => void }).phonePairs());
  await expect(panel.getByRole("status")).toHaveText("Your phone is paired. Share a screenshot or link to Pip from it.");
  await expect(code).toHaveCount(0);
  const phones = panel.getByRole("list", { name: "Paired phones" });
  await expect(phones.getByText(/^Phone · paired /)).toBeVisible();

  await phones.getByRole("button", { name: "Remove" }).click();
  await phones.getByRole("button", { name: "Remove this phone" }).click();
  await expect(panel.getByRole("status")).toHaveText("Removed. That phone can no longer send to this laptop.");
  await expect(phones).toHaveCount(0);
  await panel.getByRole("button", { name: "Stop receiving" }).click();
  await expect(panel.getByRole("button", { name: "Receive from phones" })).toBeEnabled();
});

test("a receiver that can't start explains why and can be tried again", async ({ page }) => {
  const panel = page.getByRole("region", { name: "Send from your phone" });
  await page.evaluate(() => sessionStorage.setItem("fixture.fail", "set_phone_link"));
  await panel.getByRole("button", { name: "Receive from phones" }).click();
  await expect(panel.getByRole("alert")).toHaveText("Pip couldn't receive on 192.168.1.20:47634. Another app may be using that port.");
  await panel.getByRole("button", { name: "Receive from phones" }).click();
  await expect(panel.getByRole("button", { name: "Pair a phone" })).toBeVisible();
  await expect(panel.getByRole("alert")).toHaveCount(0);
});
