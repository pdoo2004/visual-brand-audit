import { REVIEW_AT } from "../../lib/results";
import { bucketStart } from "../../lib/summary";

const CHART_HEIGHT_PX = 128;

/**
 * Column chart of overall scores: one column per score range, taller = more images.
 * Ranges that start below the flag line are drawn red, the rest blue. The numbers are real
 * text, so the chart reads the same without colour or sight.
 */
export default function ScoreHistogram({ distribution }: { distribution: { bucket: string; count: number }[] }) {
  const max = Math.max(1, ...distribution.map((b) => b.count));

  return (
    <figure>
      <ul className="flex items-end gap-3 border-b border-line pt-2">
        {distribution.map((b) => {
          const start = bucketStart(b.bucket);
          const below = start !== null && start < REVIEW_AT;
          const label = b.bucket.replace("-", "–");
          const height = b.count === 0 ? 0 : Math.max(4, Math.round((b.count / max) * CHART_HEIGHT_PX));
          return (
            <li key={b.bucket} className="flex flex-1 flex-col items-center justify-end gap-1">
              <span className="sr-only">
                {label}: {b.count} {b.count === 1 ? "image" : "images"}
              </span>
              <span aria-hidden="true" className="text-sm font-medium tabular-nums">
                {b.count}
              </span>
              <div
                aria-hidden="true"
                className={`w-full rounded-t-control ${below ? "bg-status-fail" : "bg-brand-500"}`}
                style={{ height: `${height}px` }}
              />
            </li>
          );
        })}
      </ul>
      <ul aria-hidden="true" className="mt-1 flex gap-3 text-xs text-text-muted">
        {distribution.map((b) => (
          <li key={b.bucket} className="flex-1 text-center tabular-nums">
            {b.bucket.replace("-", "–")}
          </li>
        ))}
      </ul>
      <figcaption className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-text-muted">
        <span className="flex items-center gap-1">
          <span aria-hidden="true" className="inline-block h-2 w-2 rounded-full bg-status-fail" />
          Below {REVIEW_AT}
        </span>
        <span className="flex items-center gap-1">
          <span aria-hidden="true" className="inline-block h-2 w-2 rounded-full bg-brand-500" />
          {REVIEW_AT} and above
        </span>
      </figcaption>
    </figure>
  );
}