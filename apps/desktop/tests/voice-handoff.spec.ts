import { expect, test } from "@playwright/test";
import { nextWhatsAppTurn } from "../src/whatsappVoice";

test("address a remembered person by voice before dictating literal text", () => {
  const contacts = {
    "priya shah": "+15550100001",
    "priya rao": "+15550100002",
  };
  const choice = nextWhatsAppTurn(
    { step: "recipient" },
    "text to Priya",
    contacts,
  )!;
  expect(choice.open).toBeUndefined();
  expect(choice.reply).toContain("priya shah");
  const chat = nextWhatsAppTurn(choice.state!, "Priya Rao", contacts)!;
  expect(chat.open).toEqual({ number: "+15550100002", text: "" });
  const draft = nextWhatsAppTurn(
    chat.state!,
    "Open VS Code after lunch.",
    contacts,
  )!;
  expect(draft.open).toEqual({
    number: "+15550100002",
    text: "Open VS Code after lunch.",
  });
  expect(draft.state).toBeNull();
});

test("an unknown person's number is read back before opening anything", () => {
  const who = nextWhatsAppTurn({ step: "recipient" }, "text to Priya", {})!;
  expect(who.open).toBeUndefined();
  const check = nextWhatsAppTurn(
    who.state!,
    "plus one five five five zero one zero zero zero zero one",
    {},
  )!;
  expect(check.open).toBeUndefined();
  expect(nextWhatsAppTurn(check.state!, "no", {})!.open).toBeUndefined();
  const accept = nextWhatsAppTurn(check.state!, "yes", {})!;
  expect(accept.open).toEqual({ number: "+15550100001", text: "" });
  expect(nextWhatsAppTurn(accept.state!, "cancel", {})!.open).toBeUndefined();
});

test("Talk to Pip is accessible on each view without a commands destination", async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.assign(window, {
      __TAURI_INTERNALS__: {
        invoke: async (cmd: string) =>
          cmd === "session_state"
            ? { available: true, enabled: [], rows: [], notices: [] }
            : [],
      },
    });
  });
  await page.goto("/");
  await expect(
    page.getByRole("navigation").getByText("Commands and sessions"),
  ).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: "Ask Pip" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Talk to Pip" })).toBeVisible();
  await page.getByRole("button", { name: "My day", exact: true }).click();
  await expect(page.getByRole("button", { name: "Talk to Pip" })).toBeVisible();
});
