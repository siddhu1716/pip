/** A Codex usage window, as Pip Desk reads it from the local Codex runtime. */
export type Limit = { label: string; used_percent: number; resets_at: number; window_minutes: number };

/** Windows that haven't reset yet. One that has reset since Pip asked is old news. */
export function currentLimits(limits: Limit[] | undefined, now = Date.now()) {
  return (limits ?? []).filter((limit) => !limit.resets_at || limit.resets_at * 1000 > now);
}

const clock = () => new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });

/** "at 2:20 PM" today, "Thursday at 9:00 AM" this week, otherwise the date. */
export function resetWhen(seconds: number, now = Date.now()) {
  const when = new Date(seconds * 1000);
  const today = new Date(now);
  const time = clock().format(when);
  if (when.toDateString() === today.toDateString()) return "at " + time;
  const days = (when.getTime() - today.getTime()) / 86400000;
  const day = new Intl.DateTimeFormat(undefined, days < 6 ? { weekday: "long" } : { month: "short", day: "numeric" }).format(when);
  return day + " at " + time;
}

export function describeLimit(limit: Limit, now = Date.now()) {
  const used = `Codex ${limit.label} limit: ${Math.round(limit.used_percent)}% used`;
  return limit.resets_at ? `${used} · resets ${resetWhen(limit.resets_at, now)}` : used;
}

/** A sentence for the morning update, only for windows that are nearly used up. */
export function limitsWorthMentioning(limits: Limit[] | undefined, now = Date.now()) {
  return currentLimits(limits, now)
    .filter((limit) => limit.used_percent >= 80)
    .map((limit) => {
      const used = `Codex’s ${limit.label} limit is ${Math.round(limit.used_percent)}% used`;
      return limit.resets_at ? `${used} and resets ${resetWhen(limit.resets_at, now)}.` : used + ".";
    });
}
