import type { ReactNode } from "react";
import type { CriterionResult } from "../../api";
import { SourceTag, StatusBadge } from "../ui";
import { criterionName, criterionStatus, formatScore } from "../../lib/results";

const measurementLabels: Record<string, string> = {
  mean_luminance: "Mean Luminance",
  luminance_std: "Luminance Standard Deviation",
  p5_p95_range: "5th–95th Percentile Luminance Range",
  near_black_fraction: "Near Black Fraction",
  near_white_fraction: "Near White Fraction",
  palette_distance: "Palette Distance",
  center_offset: "Center Offset",
  thirds_offset: "Rule of Thirds Offset",
  edge_margin_min: "Minimum Edge Margin",
  subject_sharpness: "Subject Sharpness",
  sharpness_ratio: "Sharpness Ratio",
};

function measurementDetails(evidence: string[]) {
  const bounds = evidence.flatMap((line) => {
    const match = /^(\w+) (\S+) (>=|<=|exceeds) [\w.]+ (\S+)$/.exec(line);
    if (!match) return [];
    const [, key, actual, operator, target] = match;
    if (!Number.isFinite(Number(actual)) || !Number.isFinite(Number(target))) return [];
    return [{ key, actual, operator: operator === "exceeds" ? "<=" : operator, target }];
  });

  return Array.from(new Set(bounds.map(({ key }) => key)), (key) => {
    const lower = bounds.find((bound) => bound.key === key && bound.operator === ">=");
    const upper = bounds.find((bound) => bound.key === key && bound.operator === "<=");
    const actual = (lower ?? upper)!.actual;
    const value = Number(actual);
    const passed = (!lower || Number(lower.target) <= value) && (!upper || value <= Number(upper.target));
    const target = lower && upper ? `${lower.target}–${upper.target}` : lower ? `≥ ${lower.target}` : `≤ ${upper?.target}`;
    const label = measurementLabels[key] ?? key.replaceAll("_", " ");
    const displayValue = key.endsWith("_fraction") ? value.toFixed(4) : actual;
    return { key, label, value: displayValue, target, passed };
  });
}

/** `children` is an optional slot below the explanation, used for the feedback controls. */
export default function CriterionRow({ criterion, children }: { criterion: CriterionResult; children?: ReactNode }) {
  const unavailable = criterion.availability !== "ok";
  const details = criterion.source === "cv" && !unavailable ? measurementDetails(criterion.evidence) : [];
  const showDetails = details.length > 0;
  const hasPositionAlternatives = details.some(({ key }) => key === "center_offset")
    && details.some(({ key }) => key === "thirds_offset");
  return (
    <li className="flex flex-col gap-2 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h3 className="font-medium">{criterionName(criterion.criterion_id)}</h3>
          {!showDetails && <SourceTag source={criterion.source === "cv" ? "measured" : "ai"} />}
        </div>
        <div className="flex items-center gap-3">
          <span className="text-sm tabular-nums">
            <span className="text-lg font-semibold">{formatScore(criterion.score)}</span>
            {criterion.score !== null && <span className="text-text-muted"> / 100</span>}
          </span>
          <StatusBadge status={criterionStatus(criterion)} />
        </div>
      </div>

      {criterion.label && <p className="text-sm text-text-muted">Tone: {criterion.label}</p>}

      {unavailable ? (
        <p className="text-sm text-status-review">
          This criterion could not be evaluated automatically and needs a human review.
        </p>
      ) : (
        !showDetails && criterion.explanation && <p className="text-sm">{criterion.explanation}</p>
      )}

      {showDetails ? (
        <details className="text-sm">
          <summary className="cursor-pointer font-medium text-text-muted">Technical details</summary>
          {hasPositionAlternatives && (
            <p className="mt-2 text-text-muted">Either position target can pass. The edge margin target applies when configured.</p>
          )}
          <dl className="mt-2 space-y-2">
            {details.map(({ key, label, value, target, passed }) => (
              <div key={key} className="flex flex-wrap items-baseline gap-x-2">
                <dt className="font-medium">{label}</dt>
                <dd className="tabular-nums">{value}</dd>
                <dd className="text-text-muted">Passing target {target}</dd>
                <dd className={passed ? "text-status-pass" : "text-status-fail"}>
                  {passed ? "OK" : "FAILED"}
                </dd>
              </div>
            ))}
          </dl>
        </details>
      ) : criterion.evidence.length > 0 && (
        <ul className="list-disc pl-5 text-sm text-text-muted">
          {criterion.evidence.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}

      {children}
    </li>
  );
}
