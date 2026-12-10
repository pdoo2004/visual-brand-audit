import type { ReactNode } from "react";
import type { CriterionResult } from "../../api";
import { SourceTag, StatusBadge } from "../ui";
import { criterionName, criterionStatus, formatScore } from "../../lib/results";

const measurementLabels: Record<string, string> = {
  mean_luminance: "Average brightness",
  luminance_std: "Contrast (brightness spread)",
  p5_p95_range: "Light-to-dark range",
  near_black_fraction: "Very dark area",
  near_white_fraction: "Very bright area",
  palette_distance: "Distance from brand colors",
  center_offset: "Distance from center",
  center_distance: "Distance from center",
  thirds_offset: "Distance from rule of thirds",
  nearest_thirds_distance: "Distance from rule of thirds",
  edge_margin_min: "Margin from frame edge",
  subject_sharpness: "Subject sharpness",
  subject_laplacian_variance: "Subject sharpness",
  background_laplacian_variance: "Background sharpness",
  detail_emphasis_index: "Subject vs background detail",
  sharpness_ratio: "Sharpness ratio",
  palette_distance_max: "Palette match limit",
};

function readableEvidence(lines: string[]): string[] {
  return lines
    .map((line) => line.trim())
    .filter((line) => line.length > 0 && !/mapped by|fit_score_min|params\./i.test(line));
}

/** Prefer the model's evidence sentence; fall back to explanation without duplicating both. */
function aiReasoning(criterion: CriterionResult): string | null {
  const evidence = readableEvidence(criterion.evidence);
  if (evidence.length > 0) return evidence[0];
  const explanation = criterion.explanation?.trim();
  if (!explanation) return null;
  const stripped = explanation.replace(
    /^[\w\s]+:\s*score\s+\d+(?:\.\d+)?\/100\s*\(label:\s*[^)]+\)\.\s*Evidence:\s*/i,
    "",
  ).replace(/\.$/, "");
  return stripped || explanation;
}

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
  const reasoning = unavailable || showDetails ? null : aiReasoning(criterion);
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

      {criterion.label && <p className="text-sm text-text-muted">Matched tones: {criterion.label}</p>}

      {unavailable ? (
        <p className="text-sm text-status-review">
          This check could not finish automatically and needs a human review.
        </p>
      ) : showDetails ? (
        <details className="text-sm">
          <summary className="cursor-pointer font-medium text-text-muted">Why this score</summary>
          {hasPositionAlternatives && (
            <p className="mt-2 text-text-muted">Either position target can pass. The edge margin target applies when configured.</p>
          )}
          <dl className="mt-2 space-y-2">
            {details.map(({ key, label, value, target, passed }) => (
              <div key={key} className="flex flex-wrap items-baseline gap-x-2">
                <dt className="font-medium">{label}</dt>
                <dd className="tabular-nums">{value}</dd>
                <dd className="text-text-muted">Target {target}</dd>
                <dd className={passed ? "text-status-pass" : "text-status-fail"}>
                  {passed ? "OK" : "Needs work"}
                </dd>
              </div>
            ))}
          </dl>
        </details>
      ) : reasoning && (
        <p className="text-sm">{reasoning}</p>
      )}

      {children}
    </li>
  );
}
