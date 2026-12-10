import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { errorMessage, submitUpload, submitUrl } from "../api";
import FileDropzone from "../components/FileDropzone";
import { Button, Card, Checkbox } from "../components/ui";
import { METHOD_GROUPS } from "../config/criteria";
import { configurationOptionLabel, getConfiguration, listConfigurations, type BrandConfiguration, type ConfigurationFiles } from "../lib/configuration";
import {
  getPersonalConfig,
  isPersonalConfigId,
  listPersonalConfigs,
  type PersonalConfigRecord,
} from "../lib/personalConfigs";
import {
  clearPendingInputDraft,
  getPendingInputDraft,
  setPendingInputDraft,
} from "../lib/pendingInputDraft";
import { capFiles, checkFiles, mergeFiles, validateForm, type FileProblem, type FormErrors } from "../lib/validation";

export default function InputPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [catalog, setCatalog] = useState<ConfigurationFiles | null>(null);
  const [personal, setPersonal] = useState<PersonalConfigRecord[]>([]);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const rubricFile = searchParams.get("configuration");
  const [rubric, setRubric] = useState<BrandConfiguration | null>(null);
  const [rubricError, setRubricError] = useState<string | null>(null);
  const selectedFile = rubricFile ?? catalog?.active;
  const restored = getPendingInputDraft();

  useEffect(() => {
    setPersonal(listPersonalConfigs());
    const controller = new AbortController();
    listConfigurations(controller.signal).then((files) => {
      if (!controller.signal.aborted) setCatalog(files);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setCatalogError(errorMessage(error));
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    setRubric(null);
    setRubricError(null);
    if (isPersonalConfigId(rubricFile)) {
      const record = getPersonalConfig(rubricFile!);
      if (!record) {
        setRubricError("That personal configuration was not found in this browser.");
        return;
      }
      setRubric(structuredClone(record.configuration));
      return;
    }
    const controller = new AbortController();
    getConfiguration(rubricFile, controller.signal).then((configuration) => {
      if (!controller.signal.aborted) setRubric(configuration);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setRubricError(errorMessage(error));
    });
    return () => controller.abort();
  }, [rubricFile]);

  const [files, setFiles] = useState<File[]>(() => restored?.files ?? []);
  const [inputMode, setInputMode] = useState<"upload" | "url">(() => restored?.inputMode ?? "upload");
  const [websiteUrl, setWebsiteUrl] = useState(() => restored?.websiteUrl ?? "");
  const [maxPages, setMaxPages] = useState(() => restored?.maxPages ?? 3);
  const [urlError, setUrlError] = useState<string | null>(null);
  const [rejected, setRejected] = useState<FileProblem[]>(() => restored?.rejected ?? []);
  const [selected, setSelected] = useState<Set<string>>(
    () => new Set(restored?.selectedCriterionIds ?? []),
  );
  const [errors, setErrors] = useState<FormErrors>({});
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  // Keep uploads / form choices when the user opens View / edit configuration and comes back.
  useEffect(() => {
    setPendingInputDraft({
      files,
      rejected,
      selectedCriterionIds: [...selected],
      inputMode,
      websiteUrl,
      maxPages,
    });
  }, [files, rejected, selected, inputMode, websiteUrl, maxPages]);

  function addFiles(incoming: File[]) {
    const { accepted, rejected: bad } = checkFiles(incoming);
    const { accepted: kept, rejected: overflow } = capFiles(mergeFiles(files, accepted));
    setRejected([...bad, ...overflow]);
    if (accepted.length > 0) {
      setFiles(kept);
      setErrors((e) => ({ ...e, files: undefined }));
    }
  }

  function toggleCriterion(id: string, on: boolean) {
    setSelected((current) => {
      const next = new Set(current);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
    setErrors((e) => ({ ...e, criteria: undefined }));
  }

  function changeRubric(filename: string) {
    setRubric(null);
    setRubricError(null);
    const next = new URLSearchParams(searchParams);
    if (filename === catalog?.active) next.delete("configuration");
    else next.set("configuration", filename);
    setSearchParams(next, { replace: true });
    setSelected(new Set()); // criteria belong to one rubric
    setErrors((current) => ({ ...current, criteria: undefined }));
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setSubmitError(null);
    setUrlError(null);
    setErrors({});

    if (!rubric) return;
    const criterionIds = rubric.criteria.filter((c) => selected.has(c.criterion_id)).map((c) => c.criterion_id);
    const usingPersonal = isPersonalConfigId(selectedFile);
    const rubricFilename = !usingPersonal && selectedFile && catalog?.files.includes(selectedFile)
      ? selectedFile
      : undefined;
    const personalRubric = usingPersonal ? rubric : undefined;

    if (criterionIds.length === 0) {
      setErrors({ criteria: "Select at least one criterion." });
      return;
    }

    if (inputMode === "upload") {
      const found = validateForm(files, criterionIds);
      setErrors(found);
      if (found.files || found.criteria) return;
    } else {
      try {
        const parsed = new URL(websiteUrl.trim());
        if (!["http:", "https:"].includes(parsed.protocol) || !parsed.hostname) {
          throw new Error("Invalid URL");
        }
      } catch {
        setUrlError("Enter a valid HTTP or HTTPS webpage URL.");
        return;
      }
    }

    setSubmitting(true);
    try {
      const job = inputMode === "url"
        ? await submitUrl({
            url: websiteUrl.trim(),
            rubricId: rubric.rubric_id,
            rubricFilename,
            rubric: personalRubric,
            criterionIds,
            maxPages,
          })
        : await submitUpload({
            files,
            rubricId: rubric.rubric_id,
            rubricFilename,
            rubric: personalRubric,
            criterionIds,
          });
      // Files the server refused (wrong type, too large) travel with the navigation so the
      // progress page can tell the user which ones were skipped.
      clearPendingInputDraft();
      navigate(`/jobs/${job.job_id}`, { state: job.rejected.length > 0 ? { rejected: job.rejected } : undefined });
    } catch (err) {
      setSubmitError(errorMessage(err));
      setSubmitting(false);
    }
  }

  return (
    <main className="mx-auto max-w-4xl p-6">
      <header className="mb-6">
        <h1 className="text-2xl font-semibold tracking-tight">BrandLens</h1>
        <p className="mt-1 text-sm text-text-muted">Visual brand audit for photographs</p>
      </header>
      <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-4">
        <Card className="flex flex-col gap-4">
          <h2 className="text-lg font-semibold">1. Add photographs</h2>
          <fieldset className="flex flex-wrap gap-4" disabled={submitting}>
            <legend className="sr-only">Choose image source</legend>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="radio"
                name="inputMode"
                value="upload"
                checked={inputMode === "upload"}
                onChange={() => { setInputMode("upload"); setSubmitError(null); setUrlError(null); }}
              />
              Upload images
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="radio"
                name="inputMode"
                value="url"
                checked={inputMode === "url"}
                onChange={() => { setInputMode("url"); setSubmitError(null); setErrors({}); }}
              />
              Webpage URL
            </label>
          </fieldset>

          {inputMode === "upload" ? (
            <>
              <FileDropzone
                files={files}
                onAdd={addFiles}
                onRemove={(i) => setFiles((f) => f.filter((_, idx) => idx !== i))}
                error={errors.files}
                disabled={submitting}
              />
              {rejected.length > 0 && (
                <ul role="alert" className="flex flex-col gap-1 text-sm text-status-fail">
                  {rejected.map((p, i) => (
                    <li key={`${p.fileName}-${i}`}>
                      <span className="font-medium">{p.fileName}:</span> {p.message}
                    </li>
                  ))}
                </ul>
              )}
            </>
          ) : (
            <div className="flex flex-col gap-4">
              <div className="flex flex-col gap-1">
                <label htmlFor="website-url" className="text-sm font-medium">Website URL</label>
                <input
                  id="website-url"
                  type="url"
                  placeholder="https://example.com/gallery"
                  value={websiteUrl}
                  disabled={submitting}
                  onChange={(e) => { setWebsiteUrl(e.target.value); setUrlError(null); }}
                  aria-invalid={Boolean(urlError)}
                  aria-describedby={urlError ? "url-error" : undefined}
                  className="rounded-control border border-line bg-surface px-3 py-2"
                />
                {urlError && <p id="url-error" role="alert" className="text-sm text-status-fail">{urlError}</p>}
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="max-pages" className="text-sm font-medium">Maximum pages to crawl</label>
                <select
                  id="max-pages"
                  value={maxPages}
                  disabled={submitting}
                  onChange={(e) => setMaxPages(Number(e.target.value))}
                  className="rounded-control border border-line bg-surface px-3 py-2"
                >
                  <option value={1}>1 page</option>
                  <option value={3}>3 pages</option>
                  <option value={5}>5 pages</option>
                  <option value={10}>10 pages</option>
                </select>
              </div>
              <p className="text-sm text-text-muted">
                BrandLens will discover photographs from this webpage and analyze unique supported images.
              </p>
            </div>
          )}
        </Card>

        <Card className="flex flex-col gap-4">
          <h2 className="text-lg font-semibold">2. Select brand standards</h2>
          <div className="flex flex-col gap-2 text-sm sm:flex-row sm:items-center">
            <label htmlFor="configuration-file" className="font-medium text-text-muted">Configuration</label>
            <div className="flex min-w-0 items-center gap-3">
              <select
                id="configuration-file"
                value={selectedFile ?? ""}
                disabled={submitting || (!catalog && personal.length === 0)}
                onChange={(event) => changeRubric(event.target.value)}
                className="min-w-0 max-w-sm flex-1 truncate rounded-control border border-line bg-surface px-3 py-2"
              >
                {personal.length > 0 && (
                  <optgroup label="Personal (this browser only)">
                    {personal.map((item) => (
                      <option key={item.id} value={item.id}>{item.label}</option>
                    ))}
                  </optgroup>
                )}
                {catalog && (
                  <optgroup label="Shared on this server">
                    {[catalog.active, ...catalog.files.filter((file) => file !== catalog.active)].map((file) => (
                      <option key={file} value={file}>{configurationOptionLabel(catalog, file)}</option>
                    ))}
                  </optgroup>
                )}
                {!catalog && personal.length === 0 && (
                  <option value="">{rubric?.name ?? "Loading configuration…"}</option>
                )}
              </select>
              <Link to={{ pathname: "/configuration", search: searchParams.toString() }}
                className="shrink-0 text-sm font-medium underline">
                View / edit configuration
              </Link>
            </div>
          </div>
          {rubric && (
            <dl className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
              {rubric.brand_palette.length > 0 && (
                <div className="flex items-center gap-2">
                  <dt className="text-text-muted">Brand palette</dt>
                  <dd className="flex flex-wrap gap-1">
                    {rubric.brand_palette.map((color, index) => (
                      <span key={index} role="img" aria-label={color} title={color}
                        className="h-5 w-5 rounded border border-line" style={{ backgroundColor: color }} />
                    ))}
                  </dd>
                </div>
              )}
              <div className="flex gap-2">
                <dt className="text-text-muted">Flag threshold</dt>
                <dd>{rubric.flag_threshold === null ? "Off" : `${rubric.flag_threshold} / 100`}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="text-text-muted">Criteria</dt>
                <dd>{rubric.criteria.length}</dd>
              </div>
            </dl>
          )}
          <div className="grid gap-6 sm:grid-cols-2">
            {METHOD_GROUPS.map(({ method, heading }) => {
              const group = rubric?.criteria.filter((c) => c.method === method) ?? [];
              if (group.length === 0) return null;
              return (
                <fieldset key={method} className="flex flex-col gap-2">
                  <legend className="mb-1 text-sm font-medium text-text-muted">{heading}</legend>
                  {group.map((c) => (
                    <Checkbox
                      key={c.criterion_id}
                      label={c.name}
                      checked={selected.has(c.criterion_id)}
                      disabled={submitting}
                      onChange={(e) => toggleCriterion(c.criterion_id, e.target.checked)}
                    />
                  ))}
                </fieldset>
              );
            })}
          </div>
          {errors.criteria && (
            <p role="alert" className="text-sm text-status-fail">{errors.criteria}</p>
          )}
          {(catalogError || rubricError) && <p role="alert" className="text-sm text-status-fail">{rubricError ?? catalogError}</p>}
          {!rubric && !rubricError && <p role="status" className="text-sm">Loading criteria…</p>}
        </Card>

        {catalog?.analyzer === "placeholder" && (
          <p role="status" className="rounded-card border border-line bg-status-review-bg p-4 text-sm text-status-review">
            <strong>Scoring is disabled.</strong> This server is running in placeholder mode.
            To enable scoring, set <code>BRANDLENS_ANALYZER=pipeline</code> and restart the API.
          </p>
        )}
        <div className="flex flex-col items-end gap-2">
          {submitError && <p role="alert" className="text-sm text-status-fail">{submitError}</p>}
          <Button type="submit" disabled={submitting || !rubric}>
            {submitting ? "Submitting…" : "Analyze"}
          </Button>
        </div>
      </form>
    </main>
  );
}
