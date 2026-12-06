import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { errorMessage } from "./library";

function localDay(date: Date) {
  return [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0"),
  ].join("-");
}

export async function readBriefing(includeMail: boolean, now = new Date()) {
  const today = new Date(now);
  today.setHours(0, 0, 0, 0);
  const yesterday = new Date(today);
  yesterday.setDate(yesterday.getDate() - 1);
  const day = localDay(yesterday);

  const [phone, email] = await Promise.allSettled([
    invoke<string[]>("phone_brief", { day }),
    includeMail
      ? invoke<string[] | null>("gmail_brief", {
          start: yesterday.getTime() / 1000,
          end: today.getTime() / 1000,
        })
      : Promise.resolve(null),
  ]);
  const parts = [
    phone.status === "rejected"
      ? "Could not read yesterday’s phone saves."
      : phone.value.length
        ? "From yesterday’s phone saves: " + phone.value.join(". ") + "."
        : "There are no phone saves from yesterday in this Pip inbox.",
  ];
  if (email.status === "rejected")
    parts.push(
      errorMessage(email.reason, "Could not check the connected inbox."),
    );
  else if (email.value)
    parts.push(
      email.value.length
        ? "From Gmail: " + email.value.join(". ") + "."
        : "No inbox messages from yesterday.",
    );
  return parts.join(" ");
}

const timeKey = "pip-morning-briefing-time",
  deliveredKey = "pip-morning-briefing-delivered";
function validTime(time: string | null) {
  return time !== null && /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(time);
}

export function useMorningBriefing() {
  const [time, setTime] = useState(() => {
    const saved = localStorage.getItem(timeKey);
    return validTime(saved) ? saved : null;
  });
  const [brief, setBrief] = useState("");
  const generation = useRef(0);
  function dismiss() {
    generation.current++;
    setBrief("");
  }
  function schedule(next: string | null) {
    if (next !== null && !validTime(next)) return;
    dismiss();
    if (next === null) localStorage.removeItem(timeKey);
    else localStorage.setItem(timeKey, next);
    setTime(next);
  }
  useEffect(() => {
    if (!time) return;
    let cancelled = false,
      loading = false,
      timer: number | undefined;
    const [hour, minute] = time.split(":").map(Number);
    async function tick() {
      if (cancelled || loading) return;
      clearTimeout(timer);
      const now = new Date(),
        day = localDay(now);
      const due = new Date(now);
      due.setHours(hour, minute, 0, 0);
      if (now >= due && localStorage.getItem(deliveredKey) !== day) {
        loading = true;
        const version = generation.current;
        const deliver = async () => {
          if (
            cancelled ||
            version !== generation.current ||
            localStorage.getItem(timeKey) !== time ||
            localStorage.getItem(deliveredKey) === day
          )
            return;
          const text = await readBriefing(true, now);
          if (
            cancelled ||
            version !== generation.current ||
            localDay(new Date()) !== day ||
            localStorage.getItem(timeKey) !== time
          )
            return;
          localStorage.setItem(deliveredKey, day);
          setBrief(text);
          void invoke("reminder_attention").catch(() => {});
        };
        try {
          if (navigator.locks)
            await navigator.locks.request("pip-morning-briefing", deliver);
          else await deliver();
        } catch {
          if (!cancelled && version === generation.current)
            setBrief(
              "Couldn’t prepare the scheduled briefing. Ask Pip for your morning briefing to try again.",
            );
        } finally {
          loading = false;
        }
      }
      if (cancelled) return;
      const next = new Date();
      next.setHours(hour, minute, 0, 0);
      if (next.getTime() <= Date.now()) next.setDate(next.getDate() + 1);
      timer = window.setTimeout(
        () => void tick(),
        Math.max(1, next.getTime() - Date.now()),
      );
    }
    const wake = () => {
      if (!document.hidden) void tick();
    };
    void tick();
    window.addEventListener("focus", wake);
    document.addEventListener("visibilitychange", wake);
    return () => {
      cancelled = true;
      clearTimeout(timer);
      window.removeEventListener("focus", wake);
      document.removeEventListener("visibilitychange", wake);
    };
  }, [time]);
  return { time, schedule, brief, dismiss };
}
