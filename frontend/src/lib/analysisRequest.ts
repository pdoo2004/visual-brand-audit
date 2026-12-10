export interface UploadSubmission {
  files: File[];
  rubricId: string;
  rubricFilename?: string;
  /** Personal/one-off rubric; sent as rubric_json and preferred by the API. */
  rubric?: unknown;
  criterionIds: string[];
}

/**
 * Builds the multipart body for POST /api/v1/analyses/uploads.
 */
export function buildUploadFormData({
  files,
  rubricId,
  rubricFilename,
  rubric,
  criterionIds,
}: UploadSubmission): FormData {
  const body = new FormData();
  for (const file of files) body.append("files", file, file.name);
  body.append("rubric_id", rubricId);
  if (rubricFilename) body.append("rubric_filename", rubricFilename);
  if (rubric !== undefined) body.append("rubric_json", JSON.stringify(rubric));
  for (const id of new Set(criterionIds)) body.append("criterion_ids", id);
  return body;
}
