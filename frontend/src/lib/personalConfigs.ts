import {
  configurationSchema,
  validateConfiguration,
  type BrandConfiguration,
} from "./configuration";

const STORAGE_KEY = "brandlens.personalConfigs.v1";

export type PersonalConfigRecord = {
  id: string;
  label: string;
  updatedAt: string;
  configuration: BrandConfiguration;
};

type PersonalStore = {
  items: Record<string, PersonalConfigRecord>;
};

export function isPersonalConfigId(id: string | null | undefined): boolean {
  return typeof id === "string" && id.startsWith("personal:");
}

function readStore(): PersonalStore {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { items: {} };
    const parsed = JSON.parse(raw) as PersonalStore;
    if (!parsed || typeof parsed !== "object" || typeof parsed.items !== "object" || !parsed.items) {
      return { items: {} };
    }
    return parsed;
  } catch {
    return { items: {} };
  }
}

function writeStore(store: PersonalStore): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
}

export function listPersonalConfigs(): PersonalConfigRecord[] {
  return Object.values(readStore().items).sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
}

export function getPersonalConfig(id: string): PersonalConfigRecord | null {
  return readStore().items[id] ?? null;
}

export function savePersonalConfig(
  configuration: BrandConfiguration,
  label: string,
  existingId?: string | null,
): PersonalConfigRecord {
  const errors = validateConfiguration(configuration);
  if (errors.length) throw new Error(errors.join("\n"));
  const parsed = configurationSchema.parse(configuration);
  const store = readStore();
  const id = existingId && isPersonalConfigId(existingId)
    ? existingId
    : `personal:${crypto.randomUUID()}`;
  const record: PersonalConfigRecord = {
    id,
    label: label.trim() || parsed.name || "My brand standards",
    updatedAt: new Date().toISOString(),
    configuration: parsed,
  };
  store.items[id] = record;
  writeStore(store);
  return record;
}

export function deletePersonalConfig(id: string): void {
  const store = readStore();
  delete store.items[id];
  writeStore(store);
}
