import { useEffect, useMemo, useRef, useState, type ChangeEvent, type KeyboardEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Card, Button } from "../components/ui";
import {
  configurationFilename,
  configurationOptionLabel,
  exportConfiguration,
  redistributeCriterionWeights,
  getConfiguration,
  listConfigurations,
  RECOMMENDED_TONES,
  uploadConfiguration,
  validateConfiguration,
  type BrandConfiguration,
  type ConfigurationFiles,
} from "../lib/configuration";
import {
  getPersonalConfig,
  isPersonalConfigId,
  listPersonalConfigs,
  savePersonalConfig,
  type PersonalConfigRecord,
} from "../lib/personalConfigs";

const inputStyle = "rounded-control border border-line bg-surface px-3 py-2 text-sm";
const numberInputStyle = `${inputStyle} appearance-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none`;

function preventNumberStepping(event: KeyboardEvent<HTMLInputElement>) {
  if (event.key === "ArrowUp" || event.key === "ArrowDown") event.preventDefault();
}
/** Shown in the editor. Locked / internal fields stay in JSON but are not editable here. */
const HIDDEN_PARAM_KEYS = new Set([
  "threshold_status",
  "fit_score_min",
  "fit_score_max",
  "score_mapping",
  "random_seed",
  "intentional_motion_policy",
]);

const fieldLabels: Readonly<Partial<Record<string, string>>> = {
  near_black_max: "Count as too dark below",
  near_white_min: "Count as too bright above",
  mean_luminance_min: "Minimum average brightness",
  mean_luminance_max: "Maximum average brightness",
  near_black_fraction_max: "Max share of very dark pixels",
  near_white_fraction_max: "Max share of very bright pixels",
  luminance_std_min: "Minimum contrast (spread)",
  luminance_std_max: "Maximum contrast (spread)",
  p5_p95_range_min: "Minimum light-to-dark range",
  p5_p95_range_max: "Maximum light-to-dark range",
  n_clusters: "Colors sampled from each photo",
  palette_distance_max: "Max distance from brand palette",
  edge_margin_fraction: "Edge “touching” zone",
  center_distance_max: "How centered the subject can be",
  nearest_thirds_distance_max: "How close to a rule-of-thirds point",
  edge_margin_min: "Minimum margin from the frame edge",
  min_region_pixels: "Minimum subject size to measure",
  subject_laplacian_variance_min: "Minimum subject sharpness",
  detail_emphasis_index_min: "How much sharper the subject vs background",
  target_tone: "Target tone words",
};

const parameterDescriptions: Readonly<Partial<Record<string, string>>> = {
  near_black_max: "Pixels darker than this (0–255) count as crushed blacks.",
  near_white_min: "Pixels brighter than this (0–255) count as blown highlights.",
  mean_luminance_min: "Raise this to fail dim / underexposed photos.",
  mean_luminance_max: "Lower this to fail overly bright / washed-out photos.",
  near_black_fraction_max: "Share of the image allowed to be nearly black (0–1).",
  near_white_fraction_max: "Share of the image allowed to be nearly white (0–1).",
  luminance_std_min: "Raise this to fail flat, foggy, low-contrast photos.",
  luminance_std_max: "Lower this to fail harsh, high-contrast photos.",
  p5_p95_range_min: "Raise this to require a wider jump from dark to bright areas.",
  p5_p95_range_max: "Lower this to reject extreme light/dark swings.",
  n_clusters: "How many dominant colors to pull from each photo (not your brand swatches). More = finer breakdown.",
  palette_distance_max: "How far a photo color may sit from the nearest brand swatch and still pass. Lower = stricter.",
  edge_margin_fraction: "How close to the border counts as “touching the edge” (0–1 of frame size).",
  center_distance_max: "Lower = subject must sit nearer the middle of the frame.",
  nearest_thirds_distance_max: "Lower = subject must sit nearer a rule-of-thirds intersection.",
  edge_margin_min: "Lower values allow tighter crops; higher values require more breathing room.",
  min_region_pixels: "Ignore tiny detected regions smaller than this many pixels.",
  subject_laplacian_variance_min: "Raise this to require a sharper subject.",
  detail_emphasis_index_min: "Raise this so the subject must stand out more than the background.",
  target_tone: `Any comma-separated tone words. Suggestions: ${RECOMMENDED_TONES.join(", ")}.`,
};

function fieldName(value: string): string {
  return fieldLabels[value] ?? value.replaceAll("_", " ");
}

export default function ConfigurationPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [files, setFiles] = useState<ConfigurationFiles | null>(null);
  const [personal, setPersonal] = useState<PersonalConfigRecord[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);
  const source = searchParams.get("configuration");
  const [editing, setEditing] = useState(false);
  const [original, setOriginal] = useState<BrandConfiguration | null>(null);
  const [editDraft, setDraft] = useState<BrandConfiguration | null>(null);
  const [loadingError, setLoadingError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const noticeDialog = useRef<HTMLDialogElement>(null);
  const [selectedIds, setSelectedIds] = useState<Set<string> | null>(null);
  const [filename, setFilename] = useState("my-brand");
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState(false);
  const uploadInput = useRef<HTMLInputElement>(null);
  const writing = saving || uploading;
  const draft = editing ? editDraft : original;

  function refreshPersonal() {
    setPersonal(listPersonalConfigs());
  }

  function refreshCatalog() {
    const controller = new AbortController();
    listConfigurations(controller.signal).then((catalog) => {
      setFiles(catalog);
    }).catch((error: unknown) => {
      setFileError(error instanceof Error ? error.message : "Failed to list configuration files.");
    });
  }

  useEffect(() => {
    const dialog = noticeDialog.current;
    if (notice && dialog && !dialog.open) dialog.showModal();
  }, [notice]);

  useEffect(() => {
    refreshPersonal();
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
    setLoadingError(null);
    if (isPersonalConfigId(source)) {
      const record = getPersonalConfig(source!);
      if (!record) {
        setLoadingError("That personal configuration was not found in this browser.");
        setOriginal(null);
        setDraft(null);
        return;
      }
      setOriginal(structuredClone(record.configuration));
      setDraft(structuredClone(record.configuration));
      setSelectedIds(new Set(record.configuration.criteria.map((criterion) => criterion.criterion_id)));
      setFilename(record.label);
      return;
    }
    const controller = new AbortController();
    getConfiguration(source, controller.signal).then((config) => {
      if (controller.signal.aborted) return;
      setOriginal(config);
      setDraft(config);
      setSelectedIds(new Set(config.criteria.map((criterion) => criterion.criterion_id)));
      setFilename(config.name || "my-brand");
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

  function saveToPersonal(overwrite: boolean) {
    if (!editing || !exportDraft || errors.length > 0 || writing) return;
    const existingId = overwrite && isPersonalConfigId(source) ? source : null;
    setSaving(true);
    try {
      const record = savePersonalConfig(exportDraft, filename || exportDraft.name, existingId);
      refreshPersonal();
      setOriginal(structuredClone(exportDraft));
      setDraft(structuredClone(exportDraft));
      setFilename(record.label);
      setEditing(false);
      setSearchParams((current) => {
        const next = new URLSearchParams(current);
        next.set("configuration", record.id);
        return next;
      }, { replace: true });
      setNotice(`Saved to "${record.label}".`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Save failed.");
    } finally {
      setSaving(false);
    }
  }

  async function uploadFiles(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const selectedFiles = Array.from(input.files ?? []);
    input.value = "";
    if (writing || selectedFiles.length === 0) return;

    setUploading(true);
    const results: string[] = [];
    try {
      for (const file of selectedFiles) {
        try {
          const saved = await uploadConfiguration(file);
          results.push(`${file.name} added as ${saved.filename}.`);
        } catch (error) {
          const message = error instanceof Error ? error.message : "Upload failed.";
          results.push(`${file.name} could not be added. ${message}`);
        }
      }
      refreshCatalog();
      setNotice(results.join("\n\n"));
    } finally {
      setUploading(false);
    }
  }

  return (
    <main className="mx-auto max-w-5xl p-6">
      <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link to={{ pathname: "/", search: searchParams.toString() }} className="text-sm underline">← Back to analysis</Link>
          <p className="mt-3 text-2xl font-semibold tracking-tight">BrandLens</p>
          <h1 className="text-lg font-medium text-text-muted">Brand standards configuration</h1>
        </div>
        <div className="flex flex-wrap gap-2">
          {editing && <>
            <Button variant="secondary" disabled={!original || !changed || writing} onClick={() => {
              if (original) {
                setDraft(structuredClone(original));
                setSelectedIds(new Set(original.criteria.map((criterion) => criterion.criterion_id)));
              }
              setNotice(null);
            }}>Reset changes</Button>
            <Button disabled={!exportDraft || errors.length > 0 || writing} onClick={download}>Download JSON</Button>
            <Button
              disabled={!exportDraft || errors.length > 0 || writing}
              onClick={() => saveToPersonal(true)}
            >
              {saving ? "Saving…" : isPersonalConfigId(source) ? "Save" : "Save to this browser"}
            </Button>
            <Button
              variant="secondary"
              disabled={!exportDraft || errors.length > 0 || writing}
              onClick={() => saveToPersonal(false)}
            >
              Save as new personal copy
            </Button>
          </>}
          <input ref={uploadInput} type="file" accept=".json,application/json" multiple hidden
            onChange={(event) => void uploadFiles(event)} />
          <Button variant="secondary" disabled={!files || writing} onClick={() => uploadInput.current?.click()}>
            {uploading ? "Uploading…" : "Upload JSON"}
          </Button>
        </div>
      </div>

      <Card className="mb-5 flex flex-wrap items-end gap-4">
        <label className="flex min-w-0 flex-1 flex-col gap-1 text-sm font-medium">
          {editing ? "Base configuration" : "Configuration"}
          <select className={inputStyle} value={source ?? files?.active ?? ""}
            disabled={(!files && personal.length === 0) || writing} onChange={(event) => selectFile(event.target.value)}>
            {personal.length > 0 && (
              <optgroup label="Personal (this browser only)">
                {personal.map((item) => (
                  <option key={item.id} value={item.id}>{item.label}</option>
                ))}
              </optgroup>
            )}
            {files && (
              <optgroup label="Shared on this server">
                {[files.active, ...files.files.filter((file) => file !== files.active)].map((file) => (
                  <option key={file} value={file}>
                    {configurationOptionLabel(files, file)}{file === files.active ? " (default)" : ""}
                  </option>
                ))}
              </optgroup>
            )}
            {!files && personal.length === 0 && <option value="">Loading…</option>}
          </select>
        </label>
        <Button variant="secondary" role="switch" aria-label="Edit configuration"
          aria-checked={editing} disabled={(!draft && !editing) || writing} onClick={() => setEditing(!editing)}>
          {editing ? "Switch to view" : "Switch to edit"}
        </Button>
        {fileError && <p role="alert" className="basis-full text-sm text-status-fail">{fileError}</p>}
      </Card>
      {!draft && !loadingError && <p role="status">Loading brand configuration…</p>}
      {loadingError && <p role="alert" className="text-status-fail">{loadingError}</p>}
      {draft && (
        <fieldset aria-label="Brand configuration" disabled={!editing || writing} className="min-w-0 flex flex-col gap-5">
          {editing && <Card className="flex flex-col gap-4">
            <h2 className="text-lg font-semibold">Save options</h2>
            <p className="text-sm text-text-muted">
              Saves stay in <strong>this browser only</strong> — other people on the demo site do not see them.
              Editing a shared template and saving creates your own personal copy.
            </p>
            <label className="flex flex-col gap-1 text-sm font-medium">Personal label
              <input className={inputStyle} value={filename} onChange={(event) => setFilename(event.target.value)}
                placeholder="my-brand" />
            </label>
          </Card>}
          <Card className="flex flex-col gap-4">
            <h2 className="text-lg font-semibold">General settings</h2>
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
              Your brand colors (swatch + hex are the same value). Palette fit compares photo colors to these.
              The numbers under Color palette fit (sample count and distance) are scoring settings, not extra colors.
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
                    <summary className="cursor-pointer font-semibold">
                      {criterion.name}{" "}
                      <span className="ml-2 text-xs font-normal text-text-muted">
                        ({criterion.method === "cv" ? "measured" : "AI judged"})
                      </span>
                    </summary>
                    <div className="mt-3 flex flex-col gap-4">
                      <p className="text-sm text-text-muted">{criterion.definition}</p>
                      {criterion.criterion_id === "color_palette_fit" && (
                        <p className="text-xs text-text-muted">
                          Brand colors live in Brand palette above. Below: how many colors to sample from the photo, and how close those samples must be to a brand swatch.
                        </p>
                      )}
                      {(["settings", "params"] as const).map((section) => (
                        <div key={section} className="flex flex-col gap-2">
                          <h3 className="font-medium capitalize">
                            {section === "settings" ? "What to measure" : "Pass / fail thresholds"}
                          </h3>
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
                              Tone fit is fixed at 1–5 by the model. Customize freely with target tone words and criterion weight.
                            </p>
                          )}
                        </div>
                      ))}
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
