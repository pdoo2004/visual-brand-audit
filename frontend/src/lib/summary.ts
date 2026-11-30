import type { ImageResult, JobResults } from "../api";
import { criterionStatus, hasScores, isScored } from "./results";
export interface BatchStats {
  total: number;
  /** Images with a score (scored or partial), as reported by the backend. */
  scored: number;
  flagged: number;
  /** Filtered out before analysis, or failed during it. */
  skipped: number;
  /** Average overall score, or null when no image has real criterion results yet. */
  average: number | null;
  /** Count per score bucket, in the order the backend sends them (e.g. "0-20" ... "80-100"). */
  distribution: { bucket: string; count: number }[];
  criteria: CriterionAverage[];
  /** False while the backend only has stub scores (no criterion results). */
  hasRealScores: boolean;
}

export interface CriterionAverage {
  criterionId: string;
  source: "cv" | "vlm";
  /** Mean score across images where the criterion could be evaluated. */
  average: number;
  /** How many images that mean is based on. */
  count: number;
}

/** Average score of each criterion across all scored images; unavailable criteria are left out. */
export function criterionAverages(images: ImageResult[]): CriterionAverage[] {
  const totals = new Map<string, { source: "cv" | "vlm"; sum: number; count: number }>();
  for (const image of images) {
    if (!isScored(image)) continue;
    for (const c of image.criteria) {
      if (c.availability !== "ok" || c.score === null) continue;
      const entry = totals.get(c.criterion_id) ?? { source: c.source, sum: 0, count: 0 };
      entry.sum += c.score;
      entry.count += 1;
      totals.set(c.criterion_id, entry);
    }
  }
  return [...totals.entries()].map(([criterionId, t]) => ({
    criterionId,
    source: t.source,
    average: t.sum / t.count,
    count: t.count,
  }));
}

/** Everything the summary panel shows. Counts and the average come from the backend's summary. */
export function batchStats(results: JobResults): BatchStats {
  const { images, summary } = results;
  const hasRealScores = images.some(hasScores);
  return {
    total: images.length,
    scored: summary.images_scored,
    flagged: summary.flagged_count,
    skipped: images.filter((i) => i.status === "filtered_out" || i.status === "failed").length,
    average: hasRealScores ? summary.mean_overall : null,
    distribution: summary.score_distribution,
    criteria: criterionAverages(images),
    hasRealScores,
  };
}


// ---- 6.5: score charts and flagged-image highlighting -------------------------------------

/** How many scored images fell in each result band for one criterion. */
export interface CriterionBands {
  criterionId: string;
  source: "cv" | "vlm";
  fail: number;
  review: number;
  pass: number;
  total: number;
}

/** For each criterion, how many images failed it, need review, or passed it. */
export function criterionBands(images: ImageResult[]): CriterionBands[] {
  const rows = new Map<string, CriterionBands>();
  for (const image of images) {
    if (!isScored(image)) continue;
    for (const c of image.criteria) {
      const row = rows.get(c.criterion_id) ?? {
        criterionId: c.criterion_id,
        source: c.source,
        fail: 0,
        review: 0,
        pass: 0,
        total: 0,
      };
      row[criterionStatus(c)] += 1;
      row.total += 1;
      rows.set(c.criterion_id, row);
    }
  }
  return [...rows.values()];
}

/** The lower edge of a bucket label such as "40-60" (null if the label is not in that form). */
export function bucketStart(bucket: string): number | null {
  const start = Number.parseInt(bucket, 10);
  return Number.isNaN(start) ? null : start;
}

export type FlagFilter = "all" | "flagged" | "not-flagged";
export type ImageSort = "original" | "lowest" | "highest";

/** An image the rubric marked below standard. Only images with real scores can be flagged. */
export function isFlagged(image: ImageResult): boolean {
  return hasScores(image) && image.flagged;
}

/** Apply the grid's filter and sort. Images without a score always sort last. */
export function filterAndSort(images: ImageResult[], filter: FlagFilter, sort: ImageSort): ImageResult[] {
  const kept = images.filter((image) => {
    if (filter === "flagged") return isFlagged(image);
    if (filter === "not-flagged") return !isFlagged(image);
    return true;
  });
  if (sort === "original") return kept;
  const sign = sort === "lowest" ? 1 : -1;
  return [...kept].sort((a, b) => {
    const aScore = hasScores(a) ? (a.overall_score ?? null) : null;
    const bScore = hasScores(b) ? (b.overall_score ?? null) : null;
    if (aScore === null && bScore === null) return 0;
    if (aScore === null) return 1;
    if (bScore === null) return -1;
    return sign * (aScore - bScore);
  });
}