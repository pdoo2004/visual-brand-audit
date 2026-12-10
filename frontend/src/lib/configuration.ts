/** Types, validation, and export for a local, non-persistent rubric draft. */
import { z } from "zod";
import { request } from "../api/client";

const criterionSchema = z.object({
  criterion_id: z.string().min(1),
  name: z.string().min(1),
  definition: z.string(),
  evaluation_evidence: z.string(),
  method: z.enum(["cv", "vlm"]),
  weight: z.number().finite().min(0).max(1).nullable(),
  settings: z.record(z.string(), z.unknown()),
  params: z.record(z.string(), z.unknown()),
  required_measurements: z.array(z.string()),
  implementation_id: z.string().optional(),
}).passthrough();

export const configurationSchema = z.object({
  schema_version: z.literal("1.1.0"),
  rubric_id: z.string().min(1),
  name: z.string().min(1),
  flag_threshold: z.number().finite().min(0).max(100).nullable(),
  brand_palette: z.array(z.string()).min(1),
  criteria: z.array(criterionSchema).min(1),
  metadata: z.record(z.string(), z.unknown()),
}).passthrough();

export type BrandConfiguration = z.infer<typeof configurationSchema>;
export type BrandCriterion = BrandConfiguration["criteria"][number];

const configurationFilesSchema = z.object({
  active: z.string(),
  files: z.array(z.string()),
  names: z.record(z.string(), z.string()),
  analyzer: z.enum(["pipeline", "placeholder"]),
});

export type ConfigurationFiles = z.infer<typeof configurationFilesSchema>;

const savedConfigurationSchema = z.object({ filename: z.string() });

export function configurationOptionLabel(files: ConfigurationFiles, filename: string): string {
  const name = files.names[filename];
  return name ? `${name} (${filename})` : filename;
}

export function listConfigurations(signal?: AbortSignal): Promise<ConfigurationFiles> {
  return request("/configuration/files", configurationFilesSchema, { signal });
}

export function getConfiguration(filename: string | null, signal?: AbortSignal): Promise<BrandConfiguration> {
  const query = filename === null ? "" : `?${new URLSearchParams({ filename })}`;
  return request(`/configuration${query}`, configurationSchema, { signal });
}

const hexColor = /^#[0-9a-fA-F]{6}$/;

/** Suggested defaults; any comma-separated tone words are allowed. */
export const RECOMMENDED_TONES = [
  "authentic",
  "aesthetic",
  "carefree",
  "bright",
  "boho",
  "natural",
  "genuine",
  "family",
  "premium",
  "minimalist",
  "lifestyle",
  "casual",
  "candid",
] as const;

/** Detect mistakes without removing any unknown configuration fields. */
export function validateConfiguration(config: BrandConfiguration): string[] {
  const errors: string[] = [];
  const parsed = configurationSchema.safeParse(config);
  if (!parsed.success) {
    errors.push(...parsed.error.issues.map((issue) => `${issue.path.join(".")}: ${issue.message}`));
    return errors;
  }

  const palette = config.brand_palette.map((value) => value.toUpperCase());
  if (palette.some((value) => !hexColor.test(value))) {
    errors.push("Brand colors must use the #RRGGBB format.");
  }
  if (new Set(palette).size !== palette.length) {
    errors.push("Brand palette cannot contain duplicate colors.");
  }

  const ids = config.criteria.map((criterion) => criterion.criterion_id);
  if (new Set(ids).size !== ids.length) errors.push("Criterion IDs must be unique.");

  const weights = config.criteria.map((criterion) => criterion.weight);
  if (weights.some((weight) => weight === null)) {
    errors.push("Every criterion must have a weight for this editor.");
  } else {
    const total = weights.reduce<number>((sum, weight) => sum + (weight ?? 0), 0);
    if (Math.abs(total - 1) > 0.0001) {
      errors.push(`Criterion weights must total 100%. Current total: ${Number((total * 100).toFixed(4))}%.`);
    }
  }

  for (const criterion of config.criteria) {
    for (const [, values] of [
      ["settings", criterion.settings],
      ["params", criterion.params],
    ] as const) {
      for (const [key, value] of Object.entries(values)) {
        if (typeof value !== "number") continue;
        if (!Number.isFinite(value)) {
          errors.push(`${criterion.name}: ${key} must be a finite number.`);
        }
        if ((key.endsWith("_fraction") || key.endsWith("_fraction_max") || key.endsWith("_fraction_min")) && (value < 0 || value > 1)) {
          errors.push(`${criterion.name}: ${key} must be between 0 and 1.`);
        }
        if ((key === "n_clusters" || key === "min_region_pixels") && (!Number.isInteger(value) || value < 1)) {
          errors.push(`${criterion.name}: ${key} must be a positive integer.`);
        }
        if (key === "random_seed" && (!Number.isInteger(value) || value < 0)) {
          errors.push(`${criterion.name}: random_seed must be a nonnegative integer.`);
        }
        if ((key.includes("luminance") || key.includes("near_black") || key.includes("near_white") || key.includes("p5_p95_range")) && !key.includes("fraction") && (value < 0 || value > 255)) {
          errors.push(`${criterion.name}: ${key} must be within 0–255.`);
        }
        if (key.endsWith("_min")) {
          const max = values[`${key.slice(0, -4)}_max`];
          if (typeof max === "number" && value > max) {
            errors.push(`${criterion.name}: ${key} cannot exceed its matching maximum.`);
          }
        }
      }
    }
    if (criterion.criterion_id === "tone_approachability") {
      const tone = criterion.settings.target_tone;
      if (typeof tone !== "string" || !tone.trim()) {
        errors.push("Target tone cannot be blank.");
      } else {
        const parts = tone.split(",").map((part) => part.trim());
        if (!parts.some(Boolean) || parts.some((part) => part === "")) {
          errors.push("Target tone must list at least one word with no empty comma gaps.");
        }
      }
    }
  }
  return errors;
}

export function redistributeCriterionWeights(
  config: BrandConfiguration,
  selectedIds: ReadonlySet<string>,
  { equal = false }: { equal?: boolean } = {},
): BrandConfiguration {
  const included = config.criteria.filter(({ criterion_id }) => selectedIds.has(criterion_id));
  const total = included.reduce((sum, criterion) => sum + (criterion.weight ?? 0), 0);
  const weights = new Map(included.map((criterion) => [
    criterion.criterion_id,
    equal || total === 0
      ? 1 / included.length
      : (criterion.weight ?? 0) / total,
  ]));

  return {
    ...config,
    criteria: config.criteria.map((criterion) => ({
      ...criterion,
      weight: weights.get(criterion.criterion_id) ?? criterion.weight,
    })),
    metadata: { ...config.metadata, weights_status: "configured_in_editor" },
  };
}

function configurationSlug(name: string): string {
  return name.toLowerCase().normalize("NFKD")
    .replace(/[^a-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "")
    .slice(0, 48) || "custom";
}

/** The backend determines the actual saved filename; browser downloads get a random suffix. */
export function configurationFilename(name: string): string {
  const suffix = Array.from(crypto.getRandomValues(new Uint8Array(6)),
    (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `brand_standards_${configurationSlug(name)}_${suffix}.json`;
}

export async function saveConfiguration(
  config: BrandConfiguration,
  filename: string,
): Promise<string> {
  const errors = validateConfiguration(config);
  if (errors.length) throw new Error(errors.join("\n"));
  return writeConfiguration(config, filename);
}

/** Upload a downloaded JSON rubric into the server config catalog. */
export async function uploadConfiguration(file: File): Promise<{ filename: string; name: string }> {
  const contents = await file.text();
  let configuration: unknown;
  try {
    configuration = JSON.parse(contents);
  } catch {
    throw new Error("The file contains invalid JSON.");
  }

  const parsed = configurationSchema.safeParse(configuration);
  if (!parsed.success) throw new Error(z.prettifyError(parsed.error));

  const label = file.name.replace(/^brand_standards_/i, "").replace(/\.json$/i, "");
  const filename = await writeConfiguration(parsed.data, label);
  return { filename, name: parsed.data.name };
}

async function writeConfiguration(config: BrandConfiguration, label: string): Promise<string> {
  const saved = await request("/configuration/saved", savedConfigurationSchema, {
    method: "POST",
    json: { filename: configurationSlug(label), configuration: config },
  });
  return saved.filename;
}

export function exportConfiguration(config: BrandConfiguration, filename: string): void {
  const errors = validateConfiguration(config);
  if (errors.length) throw new Error(errors.join("\n"));
  const blob = new Blob([JSON.stringify(config, null, 2) + "\n"], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}
