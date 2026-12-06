export type WhatsAppTurn =
  | { step: "recipient" }
  | { step: "choose"; names: string[] }
  | { step: "number"; name: string }
  | { step: "confirm" | "dictate"; name: string; number: string };

type TurnResult = {
  state: WhatsAppTurn | null;
  reply: string;
  open?: { number: string; text: string };
  remember?: { name: string; number: string };
};

const digits: Record<string, string> = {
  zero: "0",
  oh: "0",
  one: "1",
  two: "2",
  three: "3",
  four: "4",
  five: "5",
  six: "6",
  seven: "7",
  eight: "8",
  nine: "9",
};

function phoneNumber(input: string) {
  const words = input
    .toLowerCase()
    .replace(/^plus\s*/, "+")
    .split(/[\s()-]+/);
  const n = words
    .map((w) =>
      w.startsWith("+")
        ? "+" + (digits[w.slice(1)] ?? w.slice(1))
        : (digits[w] ?? w),
    )
    .join("");
  return /^\+?[1-9]\d{6,14}$/.test(n) ? "+" + n.replace(/^\+/, "") : null;
}
function chat(name: string, number: string): TurnResult {
  return {
    state: { step: "dictate", name, number },
    open: { number, text: "" },
    reply: "What would you like to say to " + name + "?",
  };
}

export function nextWhatsAppTurn(
  state: WhatsAppTurn | null,
  utterance: string,
  contacts: Record<string, string>,
): TurnResult | null {
  if (!state) return null;
  const literal = utterance.trim();
  const words = literal
    .replace(/[.!?,]+$/, "")
    .toLowerCase()
    .trim();
  if (/^(cancel|never mind|nevermind|discard(?: the draft)?)$/.test(words))
    return { state: null, reply: "Cancelled." };
  if (state.step === "dictate") {
    if (!literal || literal.length > 3000)
      return { state, reply: "Please dictate a shorter message." };
    return {
      state: null,
      open: { number: state.number, text: literal },
      reply:
        "I handed your draft for " +
        state.name +
        " to WhatsApp. Review it there.",
    };
  }
  if (state.step === "number") {
    const number = phoneNumber(words);
    if (!number)
      return {
        state,
        reply: "Say the full number, including country code, or say cancel.",
      };
    return {
      state: { step: "confirm", name: state.name, number },
      reply:
        "For " +
        state.name +
        ", I heard " +
        number.slice(1).split("").join(" ") +
        ". Say yes, yes and remember, or no.",
    };
  }
  if (state.step === "confirm") {
    if (words === "no")
      return {
        state: { step: "number", name: state.name },
        reply: "Please say the number again.",
      };
    if (!["yes", "yes and remember", "yes, and remember"].includes(words))
      return {
        state,
        reply: "Say yes to open that chat, or no to correct the number.",
      };
    const result = chat(state.name, state.number);
    if (words.includes("remember"))
      result.remember = { name: state.name, number: state.number };
    return result;
  }
  const request = literal.match(
    /^(?:text|message|write to)\s+(?:to\s+)?(.+)$/i,
  );
  if (state.step === "recipient" && !request) return null;
  const name = (request?.[1] ?? literal).replace(/[.!?,]+$/, "").trim();
  if (!name || name.length > 100)
    return { state, reply: "Who should I open in WhatsApp?" };
  const target = name.toLocaleLowerCase();
  const allowed = state.step === "choose" ? state.names : Object.keys(contacts);
  const exact = allowed.find((n) => n === target);
  if (exact && Object.hasOwn(contacts, exact))
    return chat(name, contacts[exact]);
  const matches = allowed.filter((n) => n.split(/\s+/).includes(target));
  if (matches.length === 1 && contacts[matches[0]])
    return chat(matches[0], contacts[matches[0]]);
  if (matches.length > 1 || state.step === "choose") {
    const names = matches.length > 1 ? matches : allowed;
    return {
      state: { step: "choose", names },
      reply:
        "Which person? " +
        names.slice(0, 5).join(", ") +
        ". Say the full name or cancel.",
    };
  }
  return {
    state: { step: "number", name },
    reply:
      "I don’t have a number for " +
      name +
      ". What’s their number, including country code?",
  };
}
