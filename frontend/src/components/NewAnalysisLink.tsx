import { useState } from "react";
import { useNavigate } from "react-router-dom";

/** Explicit cleanup is best-effort; expiry handles closed tabs and failures. */
export default function NewAnalysisLink({ jobId }: { jobId: string }) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function startNewAnalysis() {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`/api/v1/jobs/${encodeURIComponent(jobId)}/files`, {
        method: "DELETE",
      });
      if (response.ok || response.status === 403) {
        navigate("/");
      } else {
        setError(response.status === 409
          ? "This job is still running. Its files are unchanged."
          : "Could not clean up the analysis files.");
      }
    } catch {
      setError("Could not clean up the analysis files.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <span className="inline-flex flex-col items-start gap-1">
      <button type="button" className="underline" disabled={busy} onClick={() => void startNewAnalysis()}>
        {busy ? "Cleaning up…" : "New analysis"}
      </button>
      {error && (
        <span role="alert" className="text-xs text-status-fail">
          {error} <button type="button" className="underline" onClick={() => navigate("/")}>Continue anyway</button>
        </span>
      )}
    </span>
  );
}
