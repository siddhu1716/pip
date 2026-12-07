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

type Mock = {
  memory?: number;
  architecture?: string;
  supported?: boolean;
  installed?: boolean;
  running?: boolean;
  cloud?: boolean;
  cloudDefault?: boolean;
};

async function openSetup(page: import("@playwright/test").Page, mock: Mock) {
  await page.addInitScript((mock: Mock) => {
    if (mock.cloudDefault) localStorage.setItem("pip-cloud-general", "on");
    const model = {
      supported: mock.supported ?? true,
      installed: mock.installed ?? false,
      running: mock.running ?? false,
      installing: false,
      engine: "llama.cpp",
      model: "Qwen3.5-2B",
      download_mb: 1974,
    };
    Object.assign(window, {
      __TAURI_INTERNALS__: {
        transformCallback: () => 1,
        async invoke(
          cmd: string,
          args: { onProgress?: { onmessage: (p: { percent: number }) => void } } = {},
        ) {
          if (cmd === "session_state")
            return { available: true, local_chat: true, enabled: [], rows: [], notices: [] };
          if (cmd === "cloud_connected") return mock.cloud ?? false;
          if (cmd === "check_device")
            return {
              system: "windows",
              architecture: mock.architecture ?? "x86_64",
              memory_gib: mock.memory ?? 16,
              local_model_ready: model.running,
              sample_ms: null,
            };
          if (cmd === "local_model_state") return { ...model };
          if (cmd === "install_local_model") {
            args.onProgress?.onmessage({ percent: 42 });
            return new Promise((resolve) => {
              Object.assign(window, {
                finishInstall: () => {
                  args.onProgress?.onmessage({ percent: 100 });
                  Object.assign(model, { installed: true, running: true });
                  resolve({ ...model });
                },
              });
            });
          }
          return [];
        },
      },
    });
  }, mock);
  await page.goto("/");
  await page.getByText("Set up Pip", { exact: true }).click();
  await page.getByRole("button", { name: "Check this computer" }).click();
}

test("a capable PC is offered the local model, downloads it with progress and shows what answers", async ({ page }) => {
  await openSetup(page, {});
  const setup = page.getByRole("region", { name: "Assistant setup" });
  await expect(setup.getByText("This computer can run Pip’s local model.", { exact: false })).toBeVisible();
  await expect(setup.getByText("Nothing answers questions yet.", { exact: false })).toBeVisible();
  await setup.getByRole("button", { name: "Download the local model (2.0 GB)" }).click();
  const bar = setup.getByRole("progressbar", { name: "Downloading Pip’s local model" });
  await expect(bar).toHaveAttribute("value", "42");
  await expect(setup.getByText("Downloading… 42%")).toBeVisible();
  await capture(page, "local-model-download.png");
  await page.evaluate(() => (window as unknown as { finishInstall: () => void }).finishInstall());
  await expect(setup.getByText("Pip answers with Qwen3.5-2B on llama.cpp, on this computer.")).toBeVisible();
  await expect(setup.getByRole("button", { name: /Download the local model/ })).toHaveCount(0);
  await expect(bar).toHaveCount(0);
});

test("Pip suggests a cloud key where the local model would struggle or can't run", async ({ page }) => {
  await openSetup(page, { memory: 4 });
  const setup = page.getByRole("region", { name: "Assistant setup" });
  await expect(setup.getByText("This computer has 4 GiB of memory.", { exact: false })).toBeVisible();
  await expect(setup.getByText("we suggest your own OpenAI key", { exact: false })).toBeVisible();
  await page.close();
});

test("an Arm PC isn't offered the x64 model download", async ({ page }) => {
  await openSetup(page, { architecture: "aarch64", supported: false });
  const setup = page.getByRole("region", { name: "Assistant setup" });
  await expect(setup.getByText("needs a 64-bit Intel or AMD Windows PC", { exact: false })).toBeVisible();
  await expect(setup.getByRole("button", { name: /Download the local model/ })).toHaveCount(0);
});

test("the setup names the model and engine behind each kind of answer", async ({ page }) => {
  await openSetup(page, { installed: true, running: true, cloud: true, cloudDefault: true });
  const setup = page.getByRole("region", { name: "Assistant setup" });
  await expect(setup.getByText("Pip answers with Qwen3.5-2B on llama.cpp, on this computer.")).toBeVisible();
  await expect(setup.getByText("General questions go to OpenAI’s gpt-4.1-mini with your key.")).toBeVisible();
  await capture(page, "answering-with.png");
});
