/** What the three screens hand to each other. A File cannot go in the URL, so it is kept in memory;
 *  after a page reload the confirmation screen simply asks for the file again. */
export interface IdCandidate {
  identifier: string; where: string; page: number | null; count: number; near_start: boolean;
}

export const flow: { file: File | null; candidates: IdCandidate[] } = { file: null, candidates: [] };

/** What every evaluation started from these screens sends. By the owner's decision the screens ask nothing:
 *  confirm_public is sent without a tick box (development model services may keep what they receive, so use only
 *  synthetic or public proposals with them), and structure findings do not stop the run (the run records them). */
export const RUN_SETTINGS = { confirm_public: true, acknowledge: true, proceed_anyway: true };

export const ACCEPT = ".docx,.pdf";
const MAX_BYTES = 25 * 1024 * 1024;

/** A message for a file that cannot be sent, or null when it looks fine. The server checks it again. */
export function fileProblem(file: File): string | null {
  if (!/\.(docx|pdf)$/i.test(file.name)) return "Choose a Word (.docx) or PDF file.";
  if (file.size > MAX_BYTES) return "That file is larger than 25 MB.";
  if (file.size === 0) return "That file is empty.";
  return null;
}

export const fileSize = (bytes: number) =>
  bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
