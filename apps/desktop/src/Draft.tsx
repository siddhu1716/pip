import { useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { errorMessage } from "./library";
export type Draft = {
  provider: "whatsapp" | "codex" | "claude" | "clipboard";
  recipient: string;
  text: string;
};
export function draftRequest(input: string): Draft | null {
  const text = input.trim();
  const wa =
    text.match(
      /^(?:tell|message|text)\s+(.+?)\s+(?:on|via)\s+whatsapp[, :]+(.+)$/is,
    ) ?? text.match(/^whatsapp\s+([^,:]+)[,:]\s*(.+)$/is);
  if (wa)
    return {
      provider: "whatsapp",
      recipient: wa[1].trim(),
      text: wa[2].trim(),
    };
  const ask = text.match(
    /^(?:ask|tell)\s+(codex|claude(?: code)?)[,:\s]+(.+)$/is,
  );
  if (ask)
    return {
      provider: ask[1].toLowerCase().startsWith("claude") ? "claude" : "codex",
      recipient: "",
      text: ask[2],
    };
  const literal = text.match(/^(?:dictate|type)\s+(.+)$/is);
  return literal
    ? { provider: "clipboard", recipient: "", text: literal[1] }
    : null;
}
export function contacts(): Record<string, string> {
  try {
    const saved = JSON.parse(
      localStorage.getItem("pip-whatsapp-contacts") ?? "{}",
    );
    return Object.assign(
      Object.create(null),
      Object.fromEntries(
        Object.entries(saved).filter(
          ([, v]) => typeof v === "string" && /^\+?[1-9]\d{6,14}$/.test(v),
        ),
      ),
    );
  } catch {
    return Object.create(null);
  }
}
export function rememberContact(name: string, number: string) {
  localStorage.setItem(
    "pip-whatsapp-contacts",
    JSON.stringify({ ...contacts(), [name.toLocaleLowerCase()]: number }),
  );
}
export function DraftReview({
  draft,
  close,
}: {
  draft: Draft;
  close: () => void;
}) {
  const key = draft.recipient.toLocaleLowerCase(),
    stored = contacts();
  const [body, setBody] = useState(draft.text),
    [number, setNumber] = useState(
      stored[key] ?? (/^\+?\d{7,15}$/.test(key) ? key : ""),
    );
  const [remember, setRemember] = useState(false),
    [busy, setBusy] = useState(false),
    [message, setMessage] = useState("");
  const wa = draft.provider === "whatsapp",
    app = wa
      ? "WhatsApp"
      : draft.provider === "codex"
        ? "Codex"
        : "Claude Code";
  async function open() {
    setBusy(true);
    try {
      if (wa) {
        const digits = number.replace(/[ ()-]/g, "");
        await invoke("open_whatsapp_draft", { number: digits, text: body });
        if (remember && key) rememberContact(key, digits);
      } else
        await invoke("open_prompt_draft", {
          provider: draft.provider,
          text: body,
        });
      setMessage(
        "Draft handed to " + app + ". Review it there before sending.",
      );
    } catch (e) {
      setMessage(
        errorMessage(
          e,
          "Could not open the destination. You can still copy the draft.",
        ),
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="capture-card" aria-label="Review draft">
      <h2>
        {wa
          ? "Message to " + draft.recipient
          : draft.provider === "clipboard"
            ? "Dictation"
            : "New " + app + " prompt"}
      </h2>
      <label>
        Message draft
        <textarea
          value={body}
          maxLength={3000}
          onChange={(e) => setBody(e.target.value)}
        />
      </label>
      {wa && (
        <>
          <label>
            WhatsApp number
            <input
              type="tel"
              value={number}
              placeholder="+ country code and number"
              onChange={(e) => setNumber(e.target.value)}
            />
          </label>
          <label>
            <input
              type="checkbox"
              checked={remember}
              onChange={(e) => setRemember(e.target.checked)}
            />{" "}
            Remember this number for {draft.recipient} on this device
          </label>
          {stored[key] && (
            <button
              onClick={() => {
                const map = contacts();
                delete map[key];
                localStorage.setItem(
                  "pip-whatsapp-contacts",
                  JSON.stringify(map),
                );
                setNumber("");
              }}
            >
              Forget number
            </button>
          )}
          <p>Opening the draft shares this number and text with WhatsApp.</p>
        </>
      )}
      {draft.provider !== "clipboard" && (
        <button
          disabled={busy || !body.trim() || (wa && !number.trim())}
          onClick={() => void open()}
        >
          {wa ? "Open WhatsApp draft" : "Open " + app + " draft"}
        </button>
      )}
      <button
        disabled={!body.trim()}
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(body);
            setMessage("Draft copied.");
          } catch {
            setMessage("Select the draft and copy it.");
          }
        }}
      >
        Copy text
      </button>
      <button onClick={close}>Close draft</button>
      <p role="status">{message}</p>
    </section>
  );
}
