import type { ImageResult } from "../api";

/**
 * Where an image's picture comes from: the backend serves the originally uploaded file at
 * GET /api/v1/images/{id}/file. Returns null when there is nothing to show, and the UI falls
 * back to a placeholder tile.
 */
export function imageUrl(image: ImageResult): string | null {
  return `/api/v1/images/${encodeURIComponent(image.image_id)}/file`;
}
