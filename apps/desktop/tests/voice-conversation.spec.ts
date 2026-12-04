import { expect, test } from "@playwright/test";

const scenarios = [
  {
    name: "address and dictate a WhatsApp draft",
    turns: [
      "Open WhatsApp",
      "Text to Priya",
      "Open VS Code after lunch.",
      "I’m done.",
    ],
    replies: [
      "Opening WhatsApp.",
      "What would you like to say to Priya?",
      "I handed your draft for Priya to WhatsApp. Review it there.",
      "Conversation ended.",
    ],
    actions: [
      "whatsapp",
      { number: "+15550100001", text: "" },
      { number: "+15550100001", text: "Open VS Code after lunch." },
    ],
  },
  {
    name: "hear two waiting projects and reopen the second",
    turns: ["Which sessions need me?", "Open the second one", "I’m done."],
    replies: [
      "2 matching sessions. 1. Codex, Build, Alpha, Needs your input. 2. Claude Code, Build, Beta, Needs your input. Say open the first or second one.",
      "Opened the chosen session.",
      "Conversation ended.",
    ],
    actions: [{ source: "claude", id: "b" }],
  },
];
for (const scenario of scenarios)
  test("voice alone can " + scenario.name, async ({ page }) => {
    test.setTimeout(75000);
    await page.addInitScript((turns: string[]) => {
      const actions: unknown[] = [];
      let bytes: ArrayBuffer;
      let track: MediaStreamTrack;
      localStorage.setItem(
        "pip-whatsapp-contacts",
        JSON.stringify({ priya: "+15550100001" }),
      );
      Object.assign(window, { actions });
      navigator.mediaDevices.getUserMedia = async () => {
        const context = new AudioContext();
        const out = context.createMediaStreamDestination(),
          oscillator = context.createOscillator();
        oscillator.connect(out);
        oscillator.start();
        track = out.stream.getAudioTracks()[0];
        await context.resume();
        oscillator.stop(context.currentTime + 1.4);
        return out.stream;
      };
      Object.assign(window, {
        __TAURI_INTERNALS__: {
          async invoke(cmd: string, args: Record<string, string> & Uint8Array) {
            if (cmd === "session_state" || cmd === "refresh_sessions")
              return {
                available: true,
                enabled: ["codex", "claude"],
                notices: [],
                rows: [
                  {
                    source: "codex",
                    id: "a",
                    title: "Build",
                    project: "C:/work/Alpha",
                    status: "needsInput",
                    at: 1,
                  },
                  {
                    source: "claude",
                    id: "b",
                    title: "Build",
                    project: "C:/work/Beta",
                    status: "needsInput",
                    at: 1,
                  },
                ],
              };
            if (cmd === "reopen_session") {
              actions.push(args);
              return "Opened the chosen session.";
            }
            if (cmd === "transcribe_command") {
              bytes = args.slice().buffer;
              return turns.shift();
            }
            if (cmd === "launch_app") {
              actions.push(args.name);
              return "Opening WhatsApp.";
            }
            if (cmd === "open_whatsapp_chat") {
              actions.push(args);
              return;
            }
            if (cmd === "synthesize_reply") {
              const parts: string[] = JSON.parse(
                sessionStorage.getItem("speechParts") ?? "[]",
              );
              sessionStorage.setItem(
                "speechParts",
                JSON.stringify([...parts, args.text]),
              );
              if (track.readyState !== "ended")
                throw Error("Microphone active during playback");
              return bytes.slice(0);
            }
            return [];
          },
        },
      });
    }, scenario.turns);
    await page.goto("/");
    await page.getByRole("button", { name: "Talk to Pip" }).click();
    for (const reply of scenario.replies) {
      await expect(page.getByText(reply, { exact: true })).toBeVisible({
        timeout: 20000,
      });
    }
    expect(
      await page.evaluate(
        () => (window as unknown as { actions: unknown[] }).actions,
      ),
    ).toEqual(scenario.actions);
    if (scenario.turns[0] === "Which sessions need me?") {
      const parts: string[] = await page.evaluate(() =>
        JSON.parse(sessionStorage.getItem("speechParts")!),
      );
      expect(parts[0]).toContain("Alpha, Needs your input");
      expect(parts[0]).not.toContain("Beta");
      expect(parts.slice(1).join(" ")).toContain("Beta, Needs your input");
    }
  });
