import { useState } from "react";
import NewAnalysisLink from "../components/NewAnalysisLink";
import { Link, Navigate, useParams } from "react-router-dom";
import { jobExportUrl, type ImageResult } from "../api";
import ImageGridControls from "../components/results/ImageGridControls";
import ImageThumb from "../components/results/ImageThumb";
import SummaryPanel from "../components/results/SummaryPanel";
import { Button, Card, StatusBadge } from "../components/ui";
import { useJobResults } from "../hooks/useJobResults";
import { filterAndSort, isFlagged, type FlagFilter, type ImageSort } from "../lib/summary";
import { displayName, formatScore, hasScores, imageStatus, isScored, skippedReason } from "../lib/results";

export default function DashboardPage() {
  const { jobId } = useParams();
  if (!jobId) return <Navigate to="/" replace />;
  return <ResultsView key={jobId} jobId={jobId} />;
}

function ResultsView({ jobId }: { jobId: string }) {
  const { results, failure, retry } = useJobResults(jobId);
  const [filter, setFilter] = useState<FlagFilter>("all");
  const [sort, setSort] = useState<ImageSort>("original");
  const visible = results ? filterAndSort(results.images, filter, sort) : [];

  return (
    <main className="mx-auto max-w-5xl p-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold tracking-tight text-ink">BrandLens</p>
          <h1 className="mt-1 text-2xl font-semibold">Batch results</h1>
          <p className="mt-1 text-sm text-text-muted">Job {jobId.slice(0, 8)}</p>
        </div>
        <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
          {results && results.images.length > 0 && (
            <a
              href={jobExportUrl(jobId)}
              download
              className="rounded-control border border-line bg-surface px-4 py-2 text-sm font-medium text-ink hover:bg-surface-muted"
            >
              Export CSV
            </a>
          )}
          <NewAnalysisLink
            jobId={jobId}
            className="shrink-0 whitespace-nowrap rounded-control bg-ink px-4 py-2 text-sm font-medium text-surface hover:bg-ink/90"
          />
        </div>
      </header>

      {!results && !failure && <p className="mt-6 text-sm text-text-muted">Loading results…</p>}

      {failure && (
        <Card className="mt-6 flex flex-col items-start gap-3">
          <p role="alert" className="text-sm text-status-fail">
            {failure.code === "JOB_NOT_FINISHED" ? "This analysis is still running." : failure.message}
          </p>
          {failure.code === "JOB_NOT_FINISHED" && (
            <Link to={`/jobs/${jobId}`} className="text-sm font-medium underline">
              View progress
            </Link>
          )}
          {failure.retryable && (
            <Button variant="secondary" onClick={retry}>
              Try again
            </Button>
          )}
        </Card>
      )}

      {results && (
        <>
          <SummaryPanel results={results} />

          {results.images.length === 0 ? (
            <p className="mt-6 text-sm text-text-muted">No images in this analysis.</p>
          ) : (
            <>
              <ImageGridControls
                filter={filter}
                sort={sort}
                onFilter={setFilter}
                onSort={setSort}
                flaggedCount={results.images.filter(isFlagged).length}
                shown={visible.length}
                total={results.images.length}
              />
              {visible.length === 0 ? (
                <p className="mt-4 text-sm text-text-muted">No images match this filter.</p>
              ) : (
                <ul className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  {visible.map((image) => (
                    <li key={image.image_id}>
                      <ImageCard jobId={jobId} image={image} />
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </>
      )}
    </main>
  );
}

function ImageCard({ jobId, image }: { jobId: string; image: ImageResult }) {
  const status = imageStatus(image);
  const scored = isScored(image);
  const flagged = isFlagged(image);
  const body = (
    <Card className={`flex h-full flex-col gap-3 p-0 ${flagged ? "ring-2 ring-status-fail" : ""}`}>
      <ImageThumb image={image} className="h-40 w-full rounded-t-card" />
      <div className="flex flex-col gap-2 p-4 pt-1">
        {flagged && (
          <span className="self-start rounded-full bg-status-fail-bg px-2 py-0.5 text-xs font-medium text-status-fail">
            Flagged: below standard
          </span>
        )}
        <p className="truncate font-medium" title={displayName(image.source)}>
          {displayName(image.source)}
        </p>
        {hasScores(image) ? (
          <div className="flex items-center justify-between">
            <span className="text-2xl font-semibold tabular-nums">
              {formatScore(image.overall_score)}
              <span className="text-sm font-normal text-text-muted"> / 100</span>
            </span>
            {status && <StatusBadge status={status} />}
          </div>
        ) : (
          <p className="text-sm text-text-muted">
            {scored ? "Scores are not available yet." : skippedReason(image)}
          </p>
        )}
        {hasScores(image) && <p className="text-xs text-text-muted">{image.criteria.length} criteria evaluated</p>}
        {image.feedback && (
          <p className="text-xs text-text-muted">
            Your feedback: {image.feedback.verdict === "agree" ? "Agree" : "Disagree"}
          </p>
        )}
      </div>
    </Card>
  );
  if (!scored) return body;
  return (
    <Link to={`/jobs/${jobId}/results/${image.image_id}`} className="block h-full rounded-card focus-visible:outline-2">
      {body}
    </Link>
  );
}
