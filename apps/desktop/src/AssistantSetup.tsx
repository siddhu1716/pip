import { useEffect, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { errorMessage } from "./library";
import { useMorningBriefing } from "./briefing";

type Device = {
  system: string;
  architecture: string;
  memory_gib: number | null;
  local_model_ready: boolean;
  sample_ms: number | null;
};

export function AssistantSetup({
  cloudDefault,
  changeDefault,
}: {
  cloudDefault: boolean;
  changeDefault: (value: boolean) => void;
}) {
  const [open, setOpen] = useState(false),
    [step, setStep] = useState(1);
  const [device, setDevice] = useState<Device | null>(null),
    [connected, setConnected] = useState<boolean | null>(null);
  const [key, setKey] = useState(""),
    [status, setStatus] = useState(""),
    [busy, setBusy] = useState(false);
  const [mail, setMail] = useState(false);
  const morning = useMorningBriefing();
  useEffect(() => {
    if (!open || step !== 3) return;
    let active = true;
    invoke<boolean>("gmail_connected")
      .then((value) => {
        if (active) setMail(value === true);
      })
      .catch((e) => {
        if (active)
          setStatus(errorMessage(e, "Could not check your email connection."));
      });
    return () => {
      active = false;
    };
  }, [open, step]);
  useEffect(() => {
    if (!open) return;
    let active = true;
    invoke<boolean>("cloud_connected")
      .then((value) => {
        if (active) setConnected(value === true);
      })
      .catch((e) => {
        if (active)
          setStatus(
            errorMessage(e, "Couldn’t access the system credential store."),
          );
      });
    return () => {
      active = false;
    };
  }, [open]);
  async function act(action: () => Promise<void>) {
    setBusy(true);
    setStatus("");
    try {
      await action();
    } catch (e) {
      setStatus(errorMessage(e, "Try again."));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      {morning.brief && (
        <section className="confirmation" aria-label="Today's briefing">
          <h2>Your morning briefing</h2>
          <p>{morning.brief}</p>
          <button type="button" onClick={morning.dismiss}>
            Dismiss briefing
          </button>
        </section>
      )}
      <details
        className="assistant-setup"
        onToggle={(e) => {
          const expanded = e.currentTarget.open;
          setOpen(expanded);
          if (!expanded) setKey("");
        }}
      >
        <summary>Set up Pip</summary>
        {open && (
          <section aria-label="Assistant setup">
            <p>Step {step} of 3</p>
            {step === 1 && (
              <>
                <h2>Your computer</h2>
                <p>
                  Check the installed memory and time a short, fixed question on
                  your local model. This check stays on your computer.
                </p>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    void act(async () => {
                      setDevice(await invoke<Device>("check_device"));
                      setStep(2);
                    })
                  }
                >
                  {busy ? "Checking…" : "Check this computer"}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setStep(2)}
                >
                  Skip check
                </button>
              </>
            )}
            {step === 2 && (
              <>
                <h2>Where should Pip answer?</h2>
                {device && (
                  <p>
                    {device.system} · {device.architecture}
                    {device.memory_gib
                      ? " · " + device.memory_gib + " GiB RAM"
                      : ""}
                    .{" "}
                    {device.sample_ms != null
                      ? "A short local reply took " +
                        (device.sample_ms / 1000).toFixed(1) +
                        " seconds. " +
                        (device.sample_ms <= 2000
                          ? "We suggest using local answers on this computer."
                          : "Try your own cloud key if you prefer a quicker conversation.")
                      : device.local_model_ready
                        ? "Pip found your local model, but the short reply check did not finish successfully."
                        : "Start your local model for offline answers, or connect your own key below."}
                  </p>
                )}
                <p>
                  App launches, dictation and session lookups run locally. With
                  Pip Cloud, OpenAI receives the text of your question and bills
                  your API account.
                </p>
                {connected ? (
                  <>
                    <label>
                      <input
                        type="checkbox"
                        checked={cloudDefault}
                        onChange={(e) => changeDefault(e.target.checked)}
                      />{" "}
                      Use my key for general questions
                    </label>
                    <p>
                      For a single question, say “Ask cloud” followed by the
                      question.
                    </p>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        void act(async () => {
                          await invoke("forget_cloud_key");
                          setConnected(false);
                          changeDefault(false);
                          setStatus("Key removed.");
                        })
                      }
                    >
                      Disconnect my key
                    </button>
                  </>
                ) : (
                  <>
                    <label htmlFor="cloud-personal-key">OpenAI API key</label>
                    <input
                      id="cloud-personal-key"
                      type="password"
                      autoComplete="off"
                      spellCheck={false}
                      value={key}
                      onChange={(e) => setKey(e.target.value)}
                    />
                    <button
                      type="button"
                      disabled={busy || !key.trim()}
                      onClick={() =>
                        void act(async () => {
                          await invoke("save_cloud_key", { key: key.trim() });
                          setKey("");
                          setConnected(true);
                          setStatus(
                            "Key saved in your system credential store.",
                          );
                        })
                      }
                    >
                      Connect my key
                    </button>
                  </>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setKey("");
                    setStep(3);
                  }}
                >
                  Continue
                </button>
              </>
            )}
            {step === 3 && (
              <>
                <h2>Try your first conversation</h2>
                <p>
                  Choose Talk to Pip and allow microphone access when prompted.
                  Say “open VS Code.” After Pip replies, you have five seconds
                  to speak again.
                </p>
                <p>
                  If you send things to your paired phone inbox, try “What did I
                  send you yesterday?”
                </p>
                <h3>Morning briefing</h3>
                <label>
                  <input
                    type="checkbox"
                    checked={morning.time !== null}
                    onChange={(e) =>
                      morning.schedule(e.target.checked ? "08:00" : null)
                    }
                  />{" "}
                  Show a daily briefing
                </label>
                {morning.time && (
                  <label>
                    Briefing time{" "}
                    <input
                      type="time"
                      value={morning.time}
                      onChange={(e) => morning.schedule(e.target.value)}
                    />
                  </label>
                )}
                <p>
                  At your chosen time, Pip shows yesterday’s phone saves and
                  subjects from connected Gmail while the Desk is running. If
                  you open Pip later, it catches up once that day.
                </p>
                <p>
                  Connect Gmail to include yesterday’s inbox subjects when you
                  ask for a briefing. Google asks for read-only access.
                  Developer builds may ask for a Google Desktop OAuth client
                  file first.
                </p>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    void act(async () => {
                      if (mail) {
                        await invoke("forget_gmail");
                        setMail(false);
                        morning.dismiss();
                        setStatus(
                          "Email access removed from Pip. You can also revoke Pip in your Google account.",
                        );
                      } else {
                        const granted = await invoke<boolean>("connect_gmail");
                        setMail(granted);
                        setStatus(
                          granted
                            ? "Gmail connected."
                            : "Connection cancelled.",
                        );
                      }
                    })
                  }
                >
                  {busy
                    ? "Checking connection…"
                    : mail
                      ? "Disconnect Gmail"
                      : "Connect Gmail"}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={(e) => {
                    e.currentTarget.closest("details")!.open = false;
                    setStep(1);
                  }}
                >
                  Finish setup
                </button>
              </>
            )}
            {step > 1 && (
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setKey("");
                  setStatus("");
                  setStep(step - 1);
                }}
              >
                Back
              </button>
            )}
            {status && <p role="status">{status}</p>}
          </section>
        )}
      </details>
    </>
  );
}
