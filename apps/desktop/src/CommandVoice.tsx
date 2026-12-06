import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import {DeskIcon} from "./DeskIcon";

type Recording = {
  stream: MediaStream;
  context?: AudioContext;
  node?: AudioWorkletNode;
  chunks: Float32Array[];
  timer?: number;
  finish?: (flushed: boolean) => void;
};

function wave(chunks: Float32Array[], rate: number) {
  const size = chunks.reduce((n, c) => n + c.length, 0);
  const input = new Float32Array(size);
  let offset = 0;
  for (const c of chunks) {
    input.set(c, offset);
    offset += c.length;
  }
  const count = Math.min(480000, Math.floor((size * 16000) / rate));
  const bytes = new Uint8Array(44 + count * 2),
    view = new DataView(bytes.buffer);
  const label = (at: number, s: string) =>
    bytes.set(new TextEncoder().encode(s), at);
  label(0, "RIFF");
  view.setUint32(4, bytes.length - 8, true);
  label(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, 16000, true);
  view.setUint32(28, 32000, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  label(36, "data");
  view.setUint32(40, count * 2, true);
  for (let i = 0; i < count; i++) {
    const first = Math.floor((i * rate) / 16000),
      last = Math.max(first + 1, Math.floor(((i + 1) * rate) / 16000));
    let sum = 0;
    for (let j = first; j < last; j++) sum += input[j];
    view.setInt16(
      44 + 2 * i,
      Math.max(-1, Math.min(1, sum / (last - first))) * 32767,
      true,
    );
  }
  return bytes;
}
export function CommandVoice({
  submit,
  message,
  whisper,
  language,
  converse,
  stopReply,
  startConversation,
  primary,
}: {
  submit: (words: string) => Promise<void>;
  message: (words: string) => void;
  whisper: boolean;
  language: string;
  converse: boolean;
  stopReply: () => void;
  startConversation: () => void;
  primary: boolean;
}) {
  const [phase, setPhase] = useState<
    "ready" | "starting" | "listening" | "thinking" | "reply" | "followup"
  >("ready");
  const serial = useRef(0);
  const latest = useRef({
    submit,
    message,
    whisper,
    language,
    converse,
    stopReply,
  });
  latest.current = { submit, message, whisper, language, converse, stopReply };
  const recording = useRef<Recording | null>(null);
  function release() {
    const active = recording.current;
    recording.current = null;
    if (active) {
      clearTimeout(active.timer);
      active.finish?.(false);
      if (active.node) {
        active.node.port.onmessage = null;
        active.node.port.close();
        active.node.disconnect();
      }
      active.stream.getTracks().forEach((t) => t.stop());
      if (active.context) void active.context.close();
    }
    return active;
  }
  function cancel() {
    serial.current++;
    release();
    latest.current.stopReply();
    setPhase("ready");
  }
  useEffect(() => {
    function escape(e: KeyboardEvent) {
      if (e.key === "Escape") cancel();
    }
    function hidden() {
      if (document.hidden) cancel();
    }
    window.addEventListener("keydown", escape);
    document.addEventListener("visibilitychange", hidden);
    return () => {
      serial.current++;
      release();
      window.removeEventListener("keydown", escape);
      document.removeEventListener("visibilitychange", hidden);
    };
  }, []);
  const wasConversing = useRef(converse);
  useEffect(() => {
    if (wasConversing.current && !converse) cancel();
    wasConversing.current = converse;
  }, [converse]);
  async function finish() {
    const active = recording.current;
    if (!active?.node || !active.context || active.finish) return;
    const token = serial.current;
    setPhase("thinking");
    try {
      clearTimeout(active.timer);
      const flushed = new Promise<boolean>((resolve) => {
        active.finish = resolve;
        active.timer = window.setTimeout(() => resolve(false), 1000);
      });
      active.node.port.postMessage("finish");
      active.stream.getTracks().forEach((track) => track.stop());
      if (!(await flushed)) throw "Audio capture stopped. Try speaking again.";
      if (token !== serial.current) return;
      const rate = active.context.sampleRate;
      release();
      const words = await invoke<string>(
        "transcribe_command",
        wave(active.chunks, rate),
        {
          headers: {
            "x-pip-recognizer": latest.current.whisper ? "whisper" : "system",
            "x-pip-language": latest.current.language,
          },
        },
      );
      if (token !== serial.current) return;
      if (
        /^(?:(?:hey )?pip[, ]+)?(?:stop|done|i['’]?m done|i am done|that['’]?s all|end conversation|terminar|he terminado|बस|बंद करो)[.!?]*$/i.test(
          words.trim(),
        )
      ) {
        cancel();
        message("Conversation ended.");
        return;
      }
      setPhase("reply");
      await latest.current.submit(words);
      if (
        token === serial.current &&
        latest.current.converse &&
        !document.hidden
      ) {
        void start(true);
      }
    } catch (e) {
      if (token === serial.current) {
        cancel();
        message(
          typeof e === "string"
            ? e
            : "Speech was unavailable. Type a command or try again.",
        );
      }
    } finally {
      if (token === serial.current) {
        release();
        setPhase("ready");
      }
    }
  }
  async function start(followup = false) {
    if (document.hidden) return;
    const token = ++serial.current;
    setPhase("starting");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1 },
        video: false,
      });
      if (token !== serial.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      const active: Recording = { stream, chunks: [] };
      recording.current = active;
      // Overlap model verification and startup with speaking. Transcription
      // still reports a missing or damaged pack when the user finishes.
      if (latest.current.whisper)
        void invoke("prepare_command_speech").catch(() => {});
      const context = new AudioContext();
      active.context = context;
      active.timer = window.setTimeout(() => {
        if (token === serial.current) {
          cancel();
          message(
            "Microphone audio didn’t start. Try again or type your command.",
          );
        }
      }, 6000);
      await context.audioWorklet.addModule("/command-microphone.js");
      if (token !== serial.current) return;
      const node = new AudioWorkletNode(context, "command-microphone", {
        numberOfOutputs: 0,
      });
      active.node = node;

      let spoken = false,
        voiceMs = 0,
        quietMs = 0;
      node.port.onmessage = ({ data }) => {
        if (data === "finished") active.finish?.(true);
        else if (data instanceof Float32Array && data.length > 0) {
          if (!active.chunks.length) {
            // A resumed AudioContext can precede the first usable device buffer.
            clearTimeout(active.timer);
            active.timer = window.setTimeout(() => void finish(), 30000);
            if (followup) {
              clearTimeout(active.timer);
              active.timer = window.setTimeout(() => {
                if (token === serial.current) cancel();
              }, 5000);
            }
            setPhase(followup ? "followup" : "listening");
          }
          active.chunks.push(data);
          if (latest.current.converse && !active.finish) {
            const duration = (data.length / context.sampleRate) * 1000;
            let power = 0;
            for (const sample of data) power += sample * sample;
            const loud = power / data.length > 0.00012;
            voiceMs = loud ? voiceMs + duration : 0;
            if (!spoken && voiceMs >= 80) {
              spoken = true;
              setPhase("listening");
              if (followup) {
                clearTimeout(active.timer);
                active.timer = window.setTimeout(() => void finish(), 30000);
              }
            }
            quietMs = loud ? 0 : quietMs + duration;
            if (spoken && quietMs >= 850) void finish();
          }
        }
      };
      context.createMediaStreamSource(stream).connect(node);
      await context.resume();
    } catch {
      if (token === serial.current) {
        cancel();
        message(
          "Microphone unavailable. Check microphone access in system settings or type your command.",
        );
      }
    }
  }
  return (
    <>
      {phase === "ready" ? (
        <>
          <button
            type="button"
            className={primary?"choose-button talk-primary":"choose-button"}
            onClick={() => {
              if (primary) startConversation();
              void start();
            }}
          >
            {primary && <DeskIcon name="voice" />}{primary ? "Talk to Pip" : "Talk"}
          </button>
          {!primary && !converse && (
            <button
              type="button"
              className="choose-button"
              onClick={() => {
                startConversation();
                void start();
              }}
            >
              Start conversation
            </button>
          )}
        </>
      ) : (
        <>
          <span role="status">
            {phase === "starting"
              ? "Opening microphone…"
              : phase === "listening"
                ? "Listening…"
                : phase === "reply"
                  ? "Replying…"
                  : phase === "followup"
                    ? ""
                    : "Recognizing locally…"}
          </span>
          {phase === "followup" && (
            <span role="status">Listening for a follow-up…</span>
          )}
          {phase === "listening" && (
            <button
              type="button"
              className="choose-button"
              onClick={() => void finish()}
            >
              Finish speaking
            </button>
          )}
          <button type="button" className="choose-button" onClick={cancel}>
            {converse ? "Stop" : "Cancel"}
          </button>
        </>
      )}
    </>
  );
}
