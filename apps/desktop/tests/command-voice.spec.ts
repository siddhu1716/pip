import { expect, test } from "@playwright/test";

test.use({
  launchOptions: {
    args: [
      "--use-fake-device-for-media-stream",
      "--use-fake-ui-for-media-stream",
    ],
  },
  permissions: ["microphone"],
});

test("a stalled capture device never announces readiness and releases its track", async ({
  page,
}) => {
  await page.addInitScript(() => {
    // Attach a real AudioNode which never delivers a PCM buffer to the Desk.
    Object.defineProperty(window, "AudioWorkletNode", {
      value: class extends GainNode {
        constructor(context: BaseAudioContext) {
          super(context);
        }
        readonly port = new MessageChannel().port1;
      },
    });
    const getMedia = navigator.mediaDevices.getUserMedia.bind(
      navigator.mediaDevices,
    );
    navigator.mediaDevices.getUserMedia = async (opts) => {
      const stream = await getMedia(opts);
      (window as unknown as { fixtureTrack: MediaStreamTrack }).fixtureTrack =
        stream.getAudioTracks()[0];
      return stream;
    };
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
      invoke: async (cmd: string) =>
        cmd === "session_state"
          ? { available: true, enabled: [], rows: [], notices: [] }
          : [],
    };
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Commands and sessions" }).click();
  await page.getByRole("button", { name: "Talk", exact: true }).click();
  await expect(page.getByText("Opening microphone…")).toBeVisible();
  await expect(
    page.getByText(
      "Microphone audio didn’t start. Try again or type your command.",
    ),
  ).toBeVisible({ timeout: 10000 });
  await expect(
    page.getByRole("button", { name: "Finish speaking" }),
  ).toHaveCount(0);
  expect(
    await page.evaluate(
      () =>
        (window as unknown as { fixtureTrack: MediaStreamTrack }).fixtureTrack
          .readyState,
    ),
  ).toBe("ended");
});

test("push-to-talk submits a bounded PCM recording once and cancellation releases the mic", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const getMedia = navigator.mediaDevices.getUserMedia.bind(
      navigator.mediaDevices,
    );
    navigator.mediaDevices.getUserMedia = async (options) => {
      const stream = await getMedia(options);
      (window as unknown as { pipTrack: MediaStreamTrack }).pipTrack =
        stream.getAudioTracks()[0];
      return stream;
    };
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
      async invoke(command: string, args: Uint8Array | { name?: string }) {
        if (command === "session_state")
          return {
            available: true,
            whisper_available: true,
            enabled: [],
            rows: [],
            notices: [],
          };
        if (command === "prepare_command_speech") {
          sessionStorage.setItem("prepared", "true");
          return;
        }
        if (command === "transcribe_command" && args instanceof Uint8Array) {
          const pcm = new DataView(
            args.buffer,
            args.byteOffset,
            args.byteLength,
          );
          sessionStorage.setItem(
            "pcm",
            JSON.stringify({
              bytes: args.length,
              hz: pcm.getUint32(24, true),
              frames: pcm.getUint32(40, true) / 2,
              track: (window as unknown as { pipTrack: MediaStreamTrack })
                .pipTrack.readyState,
            }),
          );
          return "Open VS Code";
        }
        if (command === "launch_app" && "name" in args) {
          const launches = JSON.parse(
            sessionStorage.getItem("launches") ?? "[]",
          );
          sessionStorage.setItem(
            "launches",
            JSON.stringify([...launches, args.name]),
          );
          sessionStorage.setItem("launched", args.name ?? "");
          return "Opening VS Code.";
        }
        return [];
      },
    };
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Commands and sessions" }).click();
  const talk = page.getByRole("button", { name: "Talk", exact: true });
  await page.getByRole("textbox", { name: "Ask Pip" }).fill("open calculator");
  await talk.click();
  await expect(page.getByText("Listening…", { exact: true })).toBeVisible();
  await page
    .getByRole("button", { name: "Cancel", exact: true })
    .evaluate((el) => (el as HTMLButtonElement).click());
  await expect
    .poll(() =>
      page.evaluate(
        () =>
          (window as unknown as { pipTrack: MediaStreamTrack }).pipTrack
            .readyState,
      ),
    )
    .toBe("ended");
  expect(await page.evaluate(() => sessionStorage.getItem("pcm"))).toBeNull();
  expect(
    await page.evaluate(() => sessionStorage.getItem("launches")),
  ).toBeNull();
  expect(await page.evaluate(() => sessionStorage.getItem("prepared"))).toBe(
    "true",
  );
  await talk.click();
  await expect(page.getByText("Listening…", { exact: true })).toBeVisible();
  // Let the fake input device deliver multiple worklet blocks before stopping.
  await page.waitForTimeout(250);
  // Accessibility and WebView clients can activate the control directly.
  // Finishing speech must never submit the unrelated text in the same form.
  await page
    .getByRole("button", { name: "Finish speaking" })
    .evaluate((el) => (el as HTMLButtonElement).click());
  await expect(
    page.getByText("Opening VS Code.", { exact: true }),
  ).toBeVisible();
  const result = await page.evaluate(() => ({
    ...JSON.parse(sessionStorage.getItem("pcm") ?? "{}"),
    app: sessionStorage.getItem("launched"),
  }));
  expect(result).toMatchObject({ hz: 16000, track: "ended", app: "vs code" });
  expect(result.frames).toBeGreaterThan(0);
  expect(result.frames).toBeLessThanOrEqual(480000);
  expect(result.bytes).toBe(result.frames * 2 + 44);
  expect(
    await page.evaluate(() => JSON.parse(sessionStorage.getItem("launches")!)),
  ).toEqual(["vs code"]);
});

test("a conversation releases its microphone during playback and ends after a silent follow-up", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const tracks: MediaStreamTrack[] = [];
    const contexts: AudioContext[] = [];
    let recording: ArrayBuffer;
    const trace: string[] = [];
    Object.assign(window, { conversationTrace: trace });
    navigator.mediaDevices.getUserMedia = async () => {
      const context = new AudioContext();
      contexts.push(context);
      const out = context.createMediaStreamDestination();
      const tone = context.createOscillator();
      const gain = context.createGain();
      gain.gain.value = tracks.length ? 0 : 0.25;
      tone.connect(gain).connect(out);
      tone.start();
      tracks.push(out.stream.getAudioTracks()[0]);
      trace.push("listen");
      await context.resume();
      return out.stream;
    };
    Object.assign(window, {
      __TAURI_INTERNALS__: {
        async invoke(cmd: string, args: Uint8Array) {
          if (cmd === "session_state")
            return { available: true, enabled: [], rows: [], notices: [] };
          if (cmd === "transcribe_command") {
            trace.push("transcribe:" + tracks.at(-1)?.readyState);
            recording = args.slice().buffer;
            return "Open VS Code";
          }
          if (cmd === "launch_app") {
            trace.push("launch");
            return "Opening VS Code.";
          }
          if (cmd === "synthesize_reply") {
            trace.push("speak:" + tracks.at(-1)?.readyState);
            return recording;
          }
          return [];
        },
      },
    });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Commands and sessions" }).click();
  await page.getByRole("button", { name: "Start conversation" }).click();
  await page.getByRole("button", { name: "Finish speaking" }).click();
  await expect(page.getByText("Listening for a follow-up…")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Talk", exact: true }),
  ).toBeVisible({ timeout: 10000 });
  expect(
    await page.evaluate(
      () =>
        (window as unknown as { conversationTrace: string[] })
          .conversationTrace,
    ),
  ).toEqual(["listen", "transcribe:ended", "launch", "speak:ended", "listen"]);
});
