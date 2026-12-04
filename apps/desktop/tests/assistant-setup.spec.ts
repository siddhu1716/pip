import { expect, test } from "@playwright/test";
import { capture } from "./capture";

test("connect a personal key, run ordinary commands locally, ask a cloud question and disconnect", async ({
  page,
}) => {
  await page.addInitScript(() => {
    let connected = false;
    Object.assign(window, {
      __TAURI_INTERNALS__: {
        async invoke(cmd: string, args: Record<string, string> = {}) {
          if (cmd === "session_state")
            return {
              available: true,
              local_chat: true,
              enabled: [],
              rows: [],
              notices: [],
            };
          if (cmd === "cloud_connected") return connected;
          if (cmd === "check_device")
            return {
              system: "Windows",
              architecture: "x86_64",
              memory_gib: 16,
              local_model_ready: true,
              sample_ms: 1250,
            };
          if (cmd === "save_cloud_key") {
            connected = !!args.key;
            return;
          }
          if (cmd === "forget_cloud_key") {
            connected = false;
            return;
          }
          if (cmd === "answer_cloud_question") {
            sessionStorage.setItem("question", args.question);
            return "Cloud test reply.";
          }
          if (cmd === "launch_app") return "Opening VS Code.";
          return [];
        },
      },
    });
  });
  await page.goto("/");
  await page.getByText("Set up Pip", { exact: true }).click();
  await page.getByRole("button", { name: "Check this computer" }).click();
  await expect(page.getByText(/16 GiB/)).toBeVisible();
  await expect(page.getByText(/1.3 seconds/)).toBeVisible();
  await capture(page, "assistant-setup.png");
  await page.getByLabel("OpenAI API key").fill("sk-synthetic-test-only");
  await page.getByRole("button", { name: "Connect my key" }).click();
  await expect(
    page.getByRole("button", { name: "Disconnect my key" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Assistant options" }).click();
  const ask = page.getByRole("textbox", { name: "Ask Pip" });
  await ask.fill("open VS Code");
  await ask.press("Enter");
  await expect(
    page.getByText("Opening VS Code.", { exact: true }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => sessionStorage.getItem("question")),
  ).toBeNull();
  await ask.fill("ask cloud why leaves are green");
  await ask.press("Enter");
  await expect(
    page.getByText("Cloud test reply.", { exact: true }),
  ).toBeVisible();
  expect(await page.evaluate(() => sessionStorage.getItem("question"))).toBe(
    "why leaves are green",
  );
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain(
    "sk-synthetic",
  );
  await page.getByRole("button", { name: "Disconnect my key" }).click();
  await expect(page.getByLabel("OpenAI API key")).toBeVisible();
});
