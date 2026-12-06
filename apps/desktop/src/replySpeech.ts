import { invoke } from "@tauri-apps/api/core";

// Wait for whitespace after a period so a token split inside a decimal or a
// filename does not end the sentence. CJK and Indic stops need no space.
export function takePhrase(text: string, final: boolean): string {
  const boundary = /[.!?]+["'”’)]*(?=\s)|[。！？।]+|\n/.exec(text);
  if (boundary && boundary.index < 400)
    return text.slice(0, boundary.index + boundary[0].length);
  if (text.length > 400) {
    const space = text.slice(0, 400).search(/\s+\S*$/u);
    if (space > 0) return text.slice(0, space + 1);
    // Do not cut a surrogate pair at the synthesis limit.
    return text.slice(0, /[\uD800-\uDBFF]/.test(text[399]) ? 399 : 400);
  }
  return final ? text : "";
}

// The displayed answer retains the original Markdown. Keep a cursor in that
// original text so formatting and suppressed blocks cannot shift later speech.
export class ModelNarration {
  private consumed = 0;
  private fence = "";
  private hasProse = false;

  read(answer: string, final: boolean, speech: ReplySpeech) {
    const text = answer.trimStart();
    let phrase: string;
    while ((phrase = takePhrase(text.slice(this.consumed), final))) {
      const lineStart = !this.consumed || text[this.consumed - 1] === "\n";
      this.consumed += phrase.length;
      const part = phrase.trim();
      const marker = lineStart && /^(`{3,}|~{3,})/.exec(part)?.[1];
      if (this.fence) {
        if (marker && marker.startsWith(this.fence) && marker === part)
          this.fence = "";
      } else if (marker) {
        this.fence = marker;
      } else {
        const prose = part
          .replace(/!?\[([^\]]*)\]\(https?:\/\/[^\s)]*\)/gi, "$1")
          .replace(
            /`([^`]+)`|\*\*([^*]+)\*\*|__([^_]+)__/g,
            (_, code, bold, emphasis) => code ?? bold ?? emphasis,
          )
          .replace(/^(?:#{1,6}|[-*+])\s+/u, "")
          .trim();
        if (prose) {
          this.hasProse = true;
          speech.enqueue(prose);
        }
      }
    }
    if (final && !this.hasProse) speech.enqueue("The answer is in the Desk.");
  }
}

export class ReplySpeech {
  private preparing = Promise.resolve();
  private playing = Promise.resolve();
  private stopped = false;
  private sealed = false;
  private stopSound?: () => void;
  private resolve!: () => void;
  readonly done = new Promise<void>((resolve) => {
    this.resolve = resolve;
  });
  failed = false;

  constructor(
    private context: AudioContext,
    private systemVoice: SpeechSynthesisVoice | null | undefined,
    private unavailable: () => void,
  ) {}

  private async withTimeout<T>(work: Promise<T>) {
    const timer = window.setTimeout(() => this.fail(), 45000);
    try {
      return await work;
    } finally {
      clearTimeout(timer);
    }
  }

  enqueue(text: string) {
    text = text.trim();
    if (!text || this.stopped || this.sealed) return;
    // Prepare at most one phrase ahead while its predecessor is playing.
    this.preparing = this.preparing
      .then(async () => {
        if (this.stopped) return;
        if (this.systemVoice === null) throw Error("Local voice unavailable");
        let sound: SpeechSynthesisUtterance | AudioBufferSourceNode;
        if (this.systemVoice) {
          const u = new SpeechSynthesisUtterance(text);
          u.voice = this.systemVoice;
          u.lang = this.systemVoice.lang;
          sound = u;
        } else {
          const bytes = await this.withTimeout(
            invoke<ArrayBuffer>("synthesize_reply", { text }),
          );
          if (this.stopped) return;
          const buffer = await this.withTimeout(
            this.context.decodeAudioData(bytes),
          );
          if (this.stopped) return;
          const source = this.context.createBufferSource();
          source.buffer = buffer;
          sound = source;
        }
        await this.playing;
        if (this.stopped) return;
        this.playing = this.withTimeout(this.play(sound)).catch(() =>
          this.fail(),
        );
      })
      .catch(() => this.fail());
  }

  private play(sound: SpeechSynthesisUtterance | AudioBufferSourceNode) {
    return new Promise<void>((resolve, reject) => {
      if (sound instanceof AudioBufferSourceNode) {
        sound.connect(this.context.destination);
        sound.onended = () => {
          sound.disconnect();
          resolve();
        };
        this.stopSound = () => {
          sound.stop();
          resolve();
        };
        sound.start();
      } else {
        sound.onend = () => resolve();
        sound.onerror = () => reject();
        this.stopSound = () => {
          window.speechSynthesis.cancel();
          resolve();
        };
        window.speechSynthesis.speak(sound);
      }
    });
  }

  finish() {
    this.sealed = true;
    void this.preparing
      .then(() => this.playing)
      .then(() => {
        this.stopSound = undefined;
        this.resolve();
      });
  }

  private fail() {
    if (this.stopped) return;
    this.failed = true;
    this.unavailable();
    this.stop();
  }

  stop() {
    if (this.stopped) return;
    this.stopped = true;
    this.stopSound?.();
    this.stopSound = undefined;
    this.resolve();
  }
}
