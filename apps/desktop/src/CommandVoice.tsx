import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";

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
}: {
  submit: (words: string) => void;
  message: (words: string) => void;
  whisper: boolean;
}) {
  const [phase, setPhase] = useState<
    "ready" | "starting" | "listening" | "thinking"
  >("ready");
  const serial = useRef(0);
  const recording = useRef<{
    context: AudioContext;
    stream: MediaStream;
    node: AudioWorkletNode;
    chunks: Float32Array[];
    timer: number;
  } | null>(null);
  function release() {
    const active = recording.current;
    recording.current = null;
    if (active) {
      clearTimeout(active.timer);
      active.node.port.onmessage = null;
      active.node.disconnect();
      active.stream.getTracks().forEach((t) => t.stop());
      void active.context.close();
    }
    return active;
  }
  function cancel() {
    serial.current++;
    release();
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
  async function finish() {
    const active = release();
    if (!active) return;
    const token = serial.current;
    setPhase("thinking");
    try {
      const words = await invoke<string>(
        "transcribe_command",
        wave(active.chunks, active.context.sampleRate),
        { headers: { "x-pip-recognizer": whisper ? "whisper" : "system" } },
      );
      if (token === serial.current) submit(words);
    } catch (e) {
      if (token === serial.current)
        message(
          typeof e === "string"
            ? e
            : "Speech was unavailable. Type a command or try again.",
        );
    } finally {
      if (token === serial.current) setPhase("ready");
    }
  }
  async function start() {
    const token = ++serial.current;
    setPhase("starting");
    let stream: MediaStream | undefined, context: AudioContext | undefined;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1 },
        video: false,
      });
      if (token !== serial.current) return;
      context = new AudioContext();
      await context.audioWorklet.addModule("/command-microphone.js");
      if (token !== serial.current) return;
      const node = new AudioWorkletNode(context, "command-microphone", {
        numberOfOutputs: 0,
      });
      const chunks: Float32Array[] = [];
      node.port.onmessage = (e) => chunks.push(e.data);
      context.createMediaStreamSource(stream).connect(node);
      await context.resume();
      if (token !== serial.current) return;
      recording.current = {
        context,
        stream,
        node,
        chunks,
        timer: window.setTimeout(() => void finish(), 30000),
      };
      context = undefined;
      stream = undefined;
      setPhase("listening");
    } catch {
      if (token === serial.current) {
        message(
          "Microphone unavailable. Check Windows microphone access or type your command.",
        );
        setPhase("ready");
      }
    } finally {
      stream?.getTracks().forEach((t) => t.stop());
      if (context) void context.close();
    }
  }
  return (
    <>
      {phase === "ready" ? (
        <button
          type="button"
          className="choose-button"
          onClick={() => void start()}
        >
          Talk
        </button>
      ) : (
        <>
          <span role="status">
            {phase === "starting"
              ? "Opening microphone…"
              : phase === "listening"
                ? "Listening…"
                : "Recognizing locally…"}
          </span>
          {phase === "listening" && (
            <button className="choose-button" onClick={() => void finish()}>
              Finish speaking
            </button>
          )}
          <button className="choose-button" onClick={cancel}>
            Cancel
          </button>
        </>
      )}
    </>
  );
}
