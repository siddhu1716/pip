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
          return { available: true, whisper_available: true, enabled: [], rows: [], notices: [] };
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
  await talk.click();
  await expect(page.getByText("Listening…", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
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
  expect(await page.evaluate(() => sessionStorage.getItem("prepared"))).toBe("true");
  await talk.click();
  await expect(page.getByText("Listening…", { exact: true })).toBeVisible();
  // Let the fake input device deliver multiple worklet blocks before stopping.
  await page.waitForTimeout(250);
  await page.getByRole("button", { name: "Finish speaking" }).click();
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
});
