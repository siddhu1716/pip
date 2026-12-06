import { invoke } from "@tauri-apps/api/core";

export interface Selection {
  token: string;
  filename: string;
}

export interface Screenshot {
  captureId: number;
  id: string;
  filename: string;
  project: string;
  reason: string;
  origin: string;
  createdAt: number;
}

export const library = {
  pick: () => invoke<Selection | null>("pick_screenshot"),
  save: (token: string, project: string, reason: string) =>
    invoke<Screenshot>("save_screenshot", { token, project, reason }),
  // The picture crosses as raw bytes. Its name travels percent-encoded in a header.
  add: async (file: File, origin: "paste" | "drop") =>
    invoke<Screenshot>("save_image_bytes", new Uint8Array(await file.arrayBuffer()), {
      headers: { "x-pip-filename": encodeURIComponent(file.name), "x-pip-origin": origin },
    }),
  annotate: (captureId: number, project: string, reason: string) =>
    invoke<Screenshot>("annotate_screenshot", { captureId, project, reason }),
  search: (query: string) => invoke<Screenshot[]>("search_screenshots", { query }),
  open: (id: string) => invoke<void>("open_screenshot", { id }),
};

export function errorMessage(cause: unknown, fallback: string) {
  if (typeof cause === "string" && cause.trim()) return cause;
  if (cause instanceof Error && cause.message.trim()) return cause.message;
  return fallback;
}
