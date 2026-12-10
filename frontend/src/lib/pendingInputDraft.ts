import type { FileProblem } from "./validation";

/**
 * Survives InputPage ↔ ConfigurationPage navigation in the same tab.
 * File objects cannot go in sessionStorage, so this stays in-memory only.
 */
export type PendingInputDraft = {
  files: File[];
  rejected: FileProblem[];
  selectedCriterionIds: string[];
  inputMode: "upload" | "url";
  websiteUrl: string;
  maxPages: number;
};

let draft: PendingInputDraft | null = null;

export function getPendingInputDraft(): PendingInputDraft | null {
  return draft;
}

export function setPendingInputDraft(next: PendingInputDraft): void {
  draft = next;
}

export function clearPendingInputDraft(): void {
  draft = null;
}
