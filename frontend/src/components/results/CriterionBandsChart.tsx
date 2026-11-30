import { SourceTag } from "../ui";
import { criterionName } from "../../lib/results";
import type { CriterionBands } from "../../lib/summary";

const SEGMENTS = [
  { key: "fail", label: "Fail", bar: "bg-status-fail", text: "text-status-fail" },
  { key: "review", label: "Needs review", bar: "bg-status-review", text: "text-status-review" },
  { key: "pass", label: "Pass", bar: "bg-status-pass", text: "text-status-pass" },
] as const;

/** One stacked bar per criterion: how many images failed it, need review, or passed it. */
export default function CriterionBandsChart({ rows }: { rows: CriterionBands[] }) {
  if (rows.length === 0) return <p className="mt-3 text-sm text-text-muted">No criterion scores yet.</p>;

  return (
    <div className="mt-3 flex flex-col gap-4">
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-text-muted">
        {SEGMENTS.map((s) => (
          <li key={s.key} className="flex items-center gap-1">
            <span aria-hidden="true" className={`inline-block h-2 w-2 rounded-full ${s.bar}`} />
            {s.label}
          </li>
        ))}
      </ul>
      <ul className="flex flex-col gap-3">
        {rows.map((row) => (
          <li key={row.criterionId} className="flex flex-col gap-1 text-sm">
            <span className="flex items-center gap-2">
              {criterionName(row.criterionId)}
              <SourceTag source={row.source === "cv" ? "measured" : "ai"} />
            </span>
            <div aria-hidden="true" className="flex h-3 w-full overflow-hidden rounded-full bg-surface-muted">
              {SEGMENTS.map((s) =>
                row[s.key] > 0 ? (
                  <div key={s.key} className={s.bar} style={{ width: `${(row[s.key] / row.total) * 100}%` }} />
                ) : null,
              )}
            </div>
            <span className="text-xs text-text-muted">
              {SEGMENTS.filter((s) => row[s.key] > 0)
                .map((s) => `${row[s.key]} ${s.label}`)
                .join(" · ")}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}