import { expect, test } from "@playwright/test";

for (const route of ["local", "cloud"]) {
  test(
    route +
      " speaks while the provider is still answering and discards late speech after Stop",
    async ({ page }) => {
      await page.addInitScript((route: string) => {
        const trace: string[] = [];
        let track: MediaStreamTrack;
        let samples: ArrayBuffer;
        navigator.mediaDevices.getUserMedia = async () => {
          const context = new AudioContext();
          const out = context.createMediaStreamDestination();
          const tone = context.createOscillator();
          tone.connect(out);
          tone.start();
          await context.resume();
          track = out.stream.getAudioTracks()[0];
          trace.push("listen");
          return out.stream;
        };
        const originalStart = AudioBufferSourceNode.prototype.start;
        AudioBufferSourceNode.prototype.start = function (...args) {
          trace.push("play:" + track.readyState);
          originalStart.apply(this, args);
        };
        Object.assign(window, {
          trace,
          __TAURI_INTERNALS__: {
            transformCallback: () => 1,
            async invoke(
              cmd: string,
              args: {
                text: string;
                onDelta?: { onmessage: (s: string) => void };
              } & Uint8Array,
            ) {
              if (cmd === "session_state")
                return {
                  available: true,
                  local_chat: true,
                  enabled: [],
                  rows: [],
                  notices: [],
                };
              if (cmd === "transcribe_command") {
                samples = args.slice().buffer;
                return route === "cloud"
                  ? "ask cloud why leaves are green"
                  : "why are leaves green";
              }
              if (
                cmd ===
                (route === "cloud" ? "answer_cloud_question" : "answer_locally")
              ) {
                args.onDelta?.onmessage("They contain ");
                args.onDelta?.onmessage("chlorophyll. ");
                args.onDelta?.onmessage("This pigment is green. ");
                return new Promise<string>((resolve) => {
                  Object.assign(window, {
                    finishAnswer: () => {
                      args.onDelta?.onmessage("It absorbs light.");
                      resolve(
                        "They contain chlorophyll. This pigment is green. It absorbs light.",
                      );
                    },
                  });
                });
              }
              if (cmd === "synthesize_reply") {
                trace.push(args.text);
                if (args.text === "This pigment is green.") {
                  return new Promise<ArrayBuffer>((resolve) => {
                    Object.assign(window, {
                      finishSynthesis: () => resolve(samples.slice(0)),
                    });
                  });
                }
                return samples.slice(0);
              }
              return [];
            },
          },
        });
      }, route);
      await page.goto("/");
      await page.getByRole("button", { name: "Talk to Pip" }).click();
      await page.getByRole("button", { name: "Finish speaking" }).click();
      const trace = () =>
        page.evaluate(() => (window as unknown as { trace: string[] }).trace);
      const beforeStop = [
        "listen",
        "They contain chlorophyll.",
        "play:ended",
        "This pigment is green.",
      ];
      await expect.poll(trace).toEqual(beforeStop);
      await page.getByRole("button", { name: "Stop", exact: true }).click();
      await page.evaluate(() => {
        const fixture = window as unknown as {
          finishAnswer: () => void;
          finishSynthesis: () => void;
        };
        fixture.finishSynthesis();
        fixture.finishAnswer();
      });
      await expect(
        page.getByRole("button", { name: "Talk to Pip" }),
      ).toBeVisible();
      await page.waitForTimeout(200);
      expect(await trace()).toEqual(beforeStop);
      await expect(page.getByText(/It absorbs light/)).toHaveCount(0);
    },
  );
}

test("the Mac voice finishes sentences in order when the final IPC result arrives before its last delta", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const heard: string[] = [];
    const localVoice = { localService: true, lang: "en-US" };
    Object.defineProperty(window, "SpeechSynthesisUtterance", {
      value: class {
        constructor(public text: string) {}
      },
    });
    Object.defineProperty(window, "speechSynthesis", {
      value: {
        getVoices: () => [localVoice],
        speak(u: SpeechSynthesisUtterance) {
          heard.push(u.text);
          Object.assign(window, {
            endPhrase: () => u.onend?.call(u, {} as SpeechSynthesisEvent),
          });
        },
        cancel() {},
      },
    });
    Object.assign(window, {
      heard,
      __TAURI_INTERNALS__: {
        transformCallback: () => 1,
        async invoke(
          cmd: string,
          args: {
            question: string;
            onDelta: { onmessage: (s: string) => void };
          },
        ) {
          if (cmd === "session_state")
            return {
              mac_voice: true,
              local_chat: true,
              enabled: [],
              rows: [],
              notices: [],
            };
          if (cmd === "answer_locally") {
            if (args.question === "show code") return "~~~js\nalert(42);\n~~~";
            args.onDelta.onmessage("  The **value** is 3.");
            args.onDelta.onmessage("14. \n~~~js\nconsole.log(3.14);\n");
            return "The **value** is 3.14. \n~~~js\nconsole.log(3.14);\n~~~\nRead the [example](https://example.org).";
          }
          return [];
        },
      },
    });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Assistant options" }).click();
  await page.getByLabel("Read replies aloud with a local voice").check();
  const ask = page.getByRole("textbox", { name: "Ask Pip" });
  await ask.fill("what is pi");
  await ask.press("Enter");
  const written = page.getByText(/The \*\*value\*\* is 3\.14.*console\.log/s);
  await expect(written).toBeVisible();
  await expect(written).toHaveCSS("white-space", "pre-wrap");
  const heard = () =>
    page.evaluate(() => (window as unknown as { heard: string[] }).heard);
  await expect.poll(heard).toEqual(["The value is 3.14."]);
  await page.evaluate(() =>
    (window as unknown as { endPhrase: () => void }).endPhrase(),
  );
  await expect.poll(heard).toEqual(["The value is 3.14.", "Read the example."]);
  await ask.fill("show code");
  await ask.press("Enter");
  await expect
    .poll(heard)
    .toEqual([
      "The value is 3.14.",
      "Read the example.",
      "The answer is in the Desk.",
    ]);
});
