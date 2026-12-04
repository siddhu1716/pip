import { invoke } from "@tauri-apps/api/core";

export interface Checkpoint {
  id: string;
  project: string;
  nextStep: string;
  goal: string;
  state: string;
  blocker: string;
  resources: string;
  createdAt: number | null;
  supersedesId: string | null;
}
export interface Focus {
  id: string;
  checkpoint: Checkpoint;
  startedAt: number;
  deadline: number;
  endedAt: number | null;
}
export interface WorkState {
  checkpoints: Checkpoint[];
  resumed: Checkpoint | null;
  focus: Focus | null;
}
export interface ImportSummary {
  id: number;
  saves: number;
  checkpoints: number;
  backupName: string;
}
export interface LegacyItem {
  topic?: string;
  importId: number;
  id: string;
  kind: string;
  source: string;
  title: string;
  note: string;
  project: string;
  ocr: string;
  analysis: string;
  added: string;
  visited: string;
  origins: { origin: string; recordedAt: string }[];
}

export const work = {
  read: () => invoke<WorkState>("work_state"),
  save: (requestId: string, project: string, nextStep: string) =>
    invoke<WorkState>("save_checkpoint", { requestId, project, nextStep }),
  resume: (id: string) => invoke<WorkState>("resume_checkpoint", { id }),
  start: (requestId: string, checkpointId: string, minutes: number) =>
    invoke<WorkState>("start_focus", { requestId, checkpointId, minutes }),
  finish: (id: string) => invoke<WorkState>("finish_focus", { id }),
};

export const profile = {
  latest: () => invoke<ImportSummary | null>("latest_legacy_import"),
  import: () => invoke<ImportSummary | null>("import_legacy_profile"),
  rollback: (id: number) => invoke<void>("rollback_legacy_import", { id }),
  search: (query: string) => invoke<LegacyItem[]>("search_legacy_items", { query }),
  open: (importId: number, id: string) => invoke<void>("open_legacy_original", { importId, id }),
  openLink: (importId: number, id: string) => invoke<void>("open_legacy_link", { importId, id }),
};

export const phoneInbox = {
  search: (query: string) => invoke<LegacyItem[]>("search_phone_items", {query}),
  open: (id: string) => invoke<void>("open_phone_item", {id}),
};
