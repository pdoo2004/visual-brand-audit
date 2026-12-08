import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Card, Button } from "../components/ui";
import {
  configurationFilename,
  configurationOptionLabel,
  exportConfiguration,
  saveConfiguration,
  redistributeCriterionWeights,
  getConfiguration,
  listConfigurations,
  validateConfiguration,
  type BrandConfiguration,
  type ConfigurationFiles,
} from "../lib/configuration";

const inputStyle = "rounded-control border border-line bg-surface px-3 py-2 text-sm";
const numberInputStyle = `${inputStyle} appearance-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none`;

function preventNumberStepping(event: KeyboardEvent<HTMLInputElement>) {
  if (event.key === "ArrowUp" || event.key === "ArrowDown") event.preventDefault();
}
/** Shown in the editor. Locked model-contract fields stay in JSON but are not editable here. */
const HIDDEN_PARAM_KEYS = new Set([
  "threshold_status",
  // Tone VLM is trained/validated on fit 1–5; changing these only fails schema save.
  "fit_score_min",
  "fit_score_max",
  "score_mapping",
]);

const parameterDescriptions: Readonly<Partial<Record<string, string>>> = {
  near_black_max: "Highest luminance (0–255) counted as near-black.",
  near_white_min: "Lowest luminance (0–255) counted as near-white.",
  mean_luminance_min: "Minimum acceptable average image luminance (0–255).",
  mean_luminance_max: "Maximum acceptable average image luminance (0–255).",
  near_black_fraction_max: "Maximum share of pixels that can be near-black.",
  near_white_fraction_max: "Maximum share of pixels that can be near-white.",
  luminance_std_min: "Minimum acceptable spread of pixel luminance, measured as standard deviation.",
  luminance_std_max: "Maximum acceptable spread of pixel luminance, measured as standard deviation.",
  p5_p95_range_min: "Minimum gap between the 5th and 95th luminance percentiles.",
  p5_p95_range_max: "Maximum gap between the 5th and 95th luminance percentiles.",
  n_clusters: "Number of color clusters requested when extracting dominant colors.",
  random_seed: "Seed that makes pixel sampling and color clustering repeatable.",
  palette_distance_max: "Maximum average color difference from the nearest brand colors (ΔE76).",
  edge_margin_fraction: "Distance from a frame edge within which the subject counts as touching it.",
  center_distance_max: "Maximum normalized distance from the subject center to the image center.",
  nearest_thirds_distance_max: "Maximum normalized distance from the subject center to the nearest rule-of-thirds intersection.",
  edge_margin_min: "Minimum required gap between the subject and the closest frame edge.",
  min_region_pixels: "Minimum number of pixels a region needs for a sharpness measurement.",
  subject_laplacian_variance_min: "Minimum subject sharpness, measured by variance of the Laplacian.",
  detail_emphasis_index_min: "Minimum normalized difference between subject and background sharpness.",
  intentional_motion_policy: "Determines how intentional motion blur affects the sharpness result.",
  target_tone: "Brand tone words the model should judge against (comma-separated).",
};

function fieldName(value: string): string {
  return value.replaceAll("_", " ");
}

export default function ConfigurationPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [files, setFiles] = useState<ConfigurationFiles | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const source = searchParams.get("configuration");
  const [editing, setEditing] = useState(false);
  const [original, setOriginal] = useState<BrandConfiguration | null>(null);
  const [editDraft, setDraft] = useState<BrandConfiguration | null>(null);
  const [loadingError, setLoadingError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const noticeDialog = useRef<HTMLDialogElement>(null);
  const [selectedIds, setSelectedIds] = useState<Set<string> | null>(null);
  const [filename, setFilename] = useState("custom");
  const [saving, setSaving] = useState(false);
  const draft = editing ? editDraft : original;

  useEffect(() => {
    const dialog = noticeDialog.current;
    if (notice && dialog && !dialog.open) dialog.showModal();
  }, [notice]);

  useEffect(() => {
    const controller = new AbortController();
    listConfigurations(controller.signal).then((catalog) => {
      if (!controller.signal.aborted) setFiles(catalog);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) {
        setFileError(error instanceof Error ? error.message : "Failed to list configuration files.");
      }
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    getConfiguration(source, controller.signal).then((config) => {
      if (controller.signal.aborted) return;
      setOriginal(config);
      setDraft(config);
      setSelectedIds(new Set(config.criteria.map((criterion) => criterion.criterion_id)));
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) {
        setLoadingError(error instanceof Error ? error.message : "Failed to load configuration.");
      }
    });
    return () => controller.abort();
  }, [source]);

  const selected = useMemo(() => selectedIds ?? new Set<string>(), [selectedIds]);
  const exportDraft = useMemo(() => {
    if (!draft || selected.size === 0) return null;
    return {
      ...draft,
      criteria: draft.criteria.filter((criterion) => selected.has(criterion.criterion_id)),
    };
  }, [draft, selected]);
  const errors = useMemo(() => {
    if (!exportDraft) return ["Select at least one criterion."];
    return validateConfiguration(exportDraft);
  }, [exportDraft]);
  const changed = useMemo(() => Boolean(editDraft && original && (
    selected.size !== original.criteria.length || JSON.stringify(editDraft) !== JSON.stringify(original)
  )), [editDraft, original, selected]);

  function selectFile(filename: string) {
    const next = filename === files?.active ? null : filename;
    if (next === source) return;
    if (changed && !window.confirm("Switch files and discard the current draft?")) return;
    setOriginal(null);
    setDraft(null);
    setSelectedIds(null);
    setLoadingError(null);
    setNotice(null);
    setFilename("custom");
    const params = new URLSearchParams(searchParams);
    if (next === null) params.delete("configuration");
    else params.set("configuration", next);
    setSearchParams(params, { replace: true });
  }

  function toggleCriterion(id: string, included: boolean) {
    const next = new Set(selected);
    if (included) next.add(id);
    else next.delete(id);
    setSelectedIds(next);
    setDraft((current) => current && redistributeCriterionWeights(current, next, { equal: included }));
    setNotice(null);
  }

  function updateWeight(id: string, input: HTMLInputElement, displayedWeight: number | "") {
    const percentage = input.valueAsNumber;
    if (!Number.isFinite(percentage) || percentage < 0 || percentage > 100) {
      input.value = String(displayedWeight);
      return;
    }
    if (percentage === displayedWeight) return;
    const weight = percentage / 100;
    setDraft((current) => current && ({
      ...current,
      criteria: current.criteria.map((criterion) =>
        criterion.criterion_id === id ? { ...criterion, weight } : criterion),
      metadata: { ...current.metadata, weights_status: "configured_in_editor" },
    }));
    setNotice(null);
  }

  function updateCriterion(index: number, update: (criterion: BrandConfiguration["criteria"][number]) => BrandConfiguration["criteria"][number]) {
    setDraft((current) => current && ({
      ...current,
      criteria: current.criteria.map((criterion, i) => i === index ? update(criterion) : criterion),
    }));
    setNotice(null);
  }

  function updateNumber(index: number, section: "settings" | "params", key: string, raw: string) {
    const value = raw.trim() === "" ? Number.NaN : Number(raw);
    updateCriterion(index, (criterion) => ({
      ...criterion,
      [section]: { ...criterion[section], [key]: value },
    }));
  }

  function download() {
    if (!editing || !exportDraft || errors.length > 0) return;
    try {
      exportConfiguration(exportDraft, configurationFilename(filename));
      setNotice("Configuration exported. The running analysis configuration has not been changed.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Configuration export failed.");
    }
  }

  async function saveToConfig() {
    if (!editing || !exportDraft || errors.length > 0 || saving) return;
    setSaving(true);
    try {
      const saved = await saveConfiguration(exportDraft, filename);
      setFiles((current) => current && ({
        ...current,
        files: [...new Set([...current.files, saved])].sort(),
        names: { ...current.names, [saved]: exportDraft.name },
      }));
      setNotice(`Saved as config/${saved}. Select it from the Configuration file dropdown on the analysis page.`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Save failed.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <main className="mx-auto max-w-5xl p-6">
      <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link to={{ pathname: "/", search: searchParams.toString() }} className="text-sm underline">← Back to analysis</Link>
          <h1 className="mt-3 text-2xl font-semibold">Brand standards configuration</h1>
        </div>
        {editing && <div className="flex flex-wrap gap-2">
          <Button variant="secondary" disabled={!original || !changed || saving} onClick={() => {
            if (original) {
              setDraft(structuredClone(original));
              setSelectedIds(new Set(original.criteria.map((criterion) => criterion.criterion_id)));
            }
            setNotice(null);
          }}>Reset changes</Button>
          <Button disabled={!exportDraft || errors.length > 0 || saving} onClick={download}>Download JSON</Button>
          <Button disabled={!exportDraft || errors.length > 0 || saving} onClick={() => void saveToConfig()}>
            {saving ? "Saving…" : "Save as new file"}
          </Button>
        </div>}
      </div>

      <Card className="mb-5 flex flex-wrap items-end gap-4">
        <label className="flex min-w-0 flex-1 flex-col gap-1 text-sm font-medium">
          {editing ? "Base configuration file" : "Configuration file"}
          <select className={inputStyle} value={source ?? files?.active ?? ""}
            disabled={!files || saving} onChange={(event) => selectFile(event.target.value)}>
            {files ? [files.active, ...files.files.filter((file) => file !== files.active)].map((file) => (
              <option key={file} value={file}>{configurationOptionLabel(files, file)}{file === files.active ? " (active)" : ""}</option>
            )) : <option value="">Active configuration</option>}
          </select>
        </label>
        <Button variant="secondary" role="switch" aria-label="Edit configuration"
          aria-checked={editing} disabled={(!draft && !editing) || saving} onClick={() => setEditing(!editing)}>
          {editing ? "Switch to view" : "Switch to edit"}
        </Button>
        {fileError && <p role="alert" className="basis-full text-sm text-status-fail">{fileError}</p>}
      </Card>
      {!draft && !loadingError && <p role="status">Loading brand configuration…</p>}
      {loadingError && <p role="alert" className="text-status-fail">{loadingError}</p>}
      {draft && (
        <fieldset aria-label="Brand configuration" disabled={!editing || saving} className="min-w-0 flex flex-col gap-5">
          {editing && <Card className="flex flex-col gap-4">
            <h2 className="text-lg font-semibold">Export settings</h2>
            <label className="flex flex-col gap-1 text-sm font-medium">Configuration filename label
              <input className={inputStyle} value={filename} onChange={(event) => setFilename(event.target.value)}
                placeholder="my-brand" />
            </label>
            <p className="text-xs text-text-muted">Saving creates a unique file. Local server saving requires BRANDLENS_ENABLE_CONFIG_SAVE=1.</p>
          </Card>}
          <Card className="flex flex-col gap-4">
            <h2 className="text-lg font-semibold">General settings</h2>
            <p className="text-sm text-text-muted">{draft.rubric_id} · Schema {draft.schema_version}</p>
            <label className="flex flex-col gap-1 text-sm font-medium">
              Rubric name
              <span className="text-xs font-normal text-text-muted">Display name for this set of brand criteria.</span>
              <input className={inputStyle} value={draft.name} onChange={(event) => setDraft((current) => current && ({ ...current, name: event.target.value }))} />
            </label>
            <label className="flex flex-col gap-1 text-sm font-medium">
              Flag threshold (0–100)
              <span className="text-xs font-normal text-text-muted">Overall scores below this value are flagged for review.</span>
              <input type="number" min={0} max={100} step={1} className={numberInputStyle}
                onKeyDown={preventNumberStepping}
                value={draft.flag_threshold ?? ""}
                onChange={(event) => setDraft((current) => current && ({ ...current, flag_threshold: event.target.value.trim() ? Number(event.target.value) : null }))} />
              <input type="range" min={0} max={100} step={1} value={draft.flag_threshold ?? 0}
                onChange={(event) => setDraft((current) => current && ({ ...current, flag_threshold: Number(event.target.value) }))} />
            </label>
          </Card>

          <Card className="flex flex-col gap-3">
            <h2 className="text-lg font-semibold">Brand palette</h2>
            <p className="text-xs text-text-muted">
              Reference colors used to score palette fit. Click the swatch to open a color picker; the hex value updates automatically.
            </p>
            <div className="flex flex-col gap-2">
              {draft.brand_palette.map((color, index) => {
                const validHex = /^#[0-9a-fA-F]{6}$/.test(color);
                const pickerValue = validHex ? color.toLowerCase() : "#ffffff";
                return (
                  <div className="flex flex-wrap items-center gap-2" key={index}>
                    <label className="relative h-9 w-9 shrink-0 cursor-pointer overflow-hidden rounded border border-line" title="Pick a color">
                      <span className="sr-only">Pick brand color {index + 1}</span>
                      <span
                        aria-hidden="true"
                        className="pointer-events-none absolute inset-0"
                        style={{ backgroundColor: validHex ? color : "#ffffff" }}
                      />
                      <input
                        type="color"
                        className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
                        value={pickerValue}
                        disabled={!editing || saving}
                        onChange={(event) => {
                          const next = event.target.value.toUpperCase();
                          setDraft((current) => current && ({
                            ...current,
                            brand_palette: current.brand_palette.map((c, i) => (i === index ? next : c)),
                          }));
                        }}
                      />
                    </label>
                    <label className="sr-only" htmlFor={`palette-${index}`}>Brand color {index + 1} hex</label>
                    <input
                      id={`palette-${index}`}
                      className={`${inputStyle} font-mono uppercase`}
                      value={color}
                      spellCheck={false}
                      onChange={(event) => setDraft((current) => current && ({
                        ...current,
                        brand_palette: current.brand_palette.map((c, i) => (i === index ? event.target.value : c)),
                      }))}
                      onBlur={(event) => {
                        const raw = event.target.value.trim();
                        const normalized = raw.startsWith("#") ? raw : `#${raw}`;
                        if (/^#[0-9a-fA-F]{6}$/.test(normalized)) {
                          setDraft((current) => current && ({
                            ...current,
                            brand_palette: current.brand_palette.map((c, i) => (i === index ? normalized.toUpperCase() : c)),
                          }));
                        }
                      }}
                    />
                    {editing && (
                      <Button
                        variant="secondary"
                        disabled={draft.brand_palette.length === 1}
                        onClick={() => setDraft((current) => current && ({
                          ...current,
                          brand_palette: current.brand_palette.filter((_, i) => i !== index),
                        }))}
                      >
                        Remove
                      </Button>
                    )}
                  </div>
                );
              })}
            </div>
            {editing && (
              <div>
                <Button
                  variant="secondary"
                  onClick={() => setDraft((current) => current && ({
                    ...current,
                    brand_palette: [...current.brand_palette, "#FFFFFF"],
                  }))}
                >
                  Add color
                </Button>
              </div>
            )}
          </Card>

          <section className="flex flex-col gap-3" aria-label="Criteria">
            <h2 className="text-lg font-semibold">Criteria and thresholds</h2>
            {editing && draft.criteria.length < 6 && (
              <p role="status" className="rounded-control border border-line bg-surface-muted px-3 py-2 text-sm">
                <strong>Warning:</strong> This rubric contains {draft.criteria.length} of the six criteria.
                You can only include criteria that are already in the base file.
              </p>
            )}
            {editing && <p className="text-sm text-text-muted">Weights must total 100% before saving or downloading. Removing a criterion redistributes its weight proportionally. Adding a criterion gives all included criteria equal weights.</p>}
            {draft.criteria.map((criterion, index) => {
              const included = !editing || selected.has(criterion.criterion_id);
              const displayedWeight = criterion.weight === null ? "" : Number((criterion.weight * 100).toFixed(4));
              return (
                <Card key={criterion.criterion_id}>
                  <div className="mb-2 flex items-center gap-2">
                    <input type="checkbox" id={`criterion-${criterion.criterion_id}`}
                      checked={included}
                      onChange={(event) => toggleCriterion(criterion.criterion_id, event.target.checked)} />
                    <label htmlFor={`criterion-${criterion.criterion_id}`} className="text-sm font-medium">Include in exported rubric</label>
                    {included && (
                      <label className="ml-auto flex items-center gap-2 text-xs text-text-muted">
                        Weight (%)
                        <input key={displayedWeight} type="number" min={0} max={100} step="any"
                          className={`${numberInputStyle} w-28`} defaultValue={displayedWeight}
                          aria-label={`Weight percentage for ${criterion.name}`}
                          disabled={selected.size === 1}
                          onBlur={(event) => updateWeight(criterion.criterion_id, event.currentTarget, displayedWeight)}
                          onKeyDown={(event) => {
                            preventNumberStepping(event);
                            if (event.key === "Enter") event.currentTarget.blur();
                          }} />
                      </label>
                    )}
                  </div>
                  <details>
                    <summary className="cursor-pointer font-semibold">{criterion.name} <span className="ml-2 text-xs font-normal text-text-muted">({criterion.method.toUpperCase()})</span></summary>
                    <div className="mt-3 flex flex-col gap-4">
                      <p className="text-sm text-text-muted">{criterion.definition}</p>
                      <p className="text-xs text-text-muted">Criterion ID: {criterion.criterion_id}</p>
                      {(["settings", "params"] as const).map((section) => (
                        <div key={section} className="flex flex-col gap-2">
                          <h3 className="font-medium capitalize">{section === "settings" ? "Analysis settings" : "Scoring parameters"}</h3>
                          <div className="grid gap-3 sm:grid-cols-2">
                            {Object.entries(criterion[section])
                              .filter(([key]) => !HIDDEN_PARAM_KEYS.has(key))
                              .map(([key, value]) => (
                              <label key={key} className="flex flex-col gap-1 text-sm">
                                <span className="capitalize">{fieldName(key)}</span>
                                {parameterDescriptions[key] && (
                                  <span className="text-xs text-text-muted">{parameterDescriptions[key]}</span>
                                )}
                                {typeof value === "number" ? (
                                  <div className="flex flex-col gap-2">
                                    <input type="number" step="any" className={numberInputStyle}
                                      onKeyDown={preventNumberStepping}
                                      value={Number.isFinite(value) ? value : ""}
                                      onChange={(event) => updateNumber(index, section, key, event.target.value)} />
                                    {(key.includes("fraction") || key.includes("distance") || key.includes("emphasis_index")) && (
                                      <input type="range" min={0} max={key.includes("fraction") || key.includes("emphasis_index") ? 1 : 100}
                                        step={0.01} value={Number.isFinite(value) ? value : 0}
                                        onChange={(event) => updateNumber(index, section, key, event.target.value)} />
                                    )}
                                  </div>
                                ) : typeof value === "string" && key === "target_tone" ? (
                                  <textarea className={inputStyle} rows={3} value={value}
                                    onChange={(event) => updateCriterion(index, (item) => ({ ...item, settings: { ...item.settings, [key]: event.target.value } }))} />
                                ) : (
                                  <span className="rounded border border-line bg-surface-muted px-3 py-2 text-xs text-text-muted">{JSON.stringify(value) ?? "null"} (read-only)</span>
                                )}
                              </label>
                            ))}
                          </div>
                          {section === "params" && criterion.method === "vlm" && (
                            <p className="text-xs text-text-muted">
                              Tone fit is fixed at 1–5 by the model. Customize with target tone and criterion weight instead.
                            </p>
                          )}
                        </div>
                      ))}
                      <p className="text-xs text-text-muted">Required measurements: {criterion.required_measurements.join(", ")}</p>
                    </div>
                  </details>
                </Card>
              );
            })}
          </section>
          {editing && errors.length > 0 && (
            <Card className="border-status-fail" role="alert">
              <h2 className="font-medium text-status-fail">Fix these issues before exporting</h2>
              <ul className="mt-2 list-disc pl-5 text-sm text-status-fail">
                {errors.map((error, index) => <li key={index}>{error}</li>)}
              </ul>
            </Card>
          )}
        </fieldset>
      )}
      <dialog ref={noticeDialog} onClose={() => setNotice(null)}
        aria-label="Configuration status" aria-describedby="configuration-notice"
        className="m-auto w-[calc(100%_-_2rem)] max-w-md rounded-lg border border-line bg-surface p-5 text-ink shadow-lg backdrop:bg-black/50">
        <p id="configuration-notice" className="break-words text-sm">{notice}</p>
        <form method="dialog" className="mt-4 flex justify-end">
          <Button type="submit">OK</Button>
        </form>
      </dialog>
    </main>
  );
}
