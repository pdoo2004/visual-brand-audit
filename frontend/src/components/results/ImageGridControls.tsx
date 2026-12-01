import type { FlagFilter, ImageSort } from "../../lib/summary";

const FILTERS: { value: FlagFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "flagged", label: "Flagged" },
  { value: "not-flagged", label: "Not flagged" },
];

const SORTS: { value: ImageSort; label: string }[] = [
  { value: "original", label: "Upload order" },
  { value: "lowest", label: "Lowest score first" },
  { value: "highest", label: "Highest score first" },
];

interface Props {
  filter: FlagFilter;
  sort: ImageSort;
  onFilter: (value: FlagFilter) => void;
  onSort: (value: ImageSort) => void;
  flaggedCount: number;
  shown: number;
  total: number;
}

/** Show only flagged images, and order the grid by score. */
export default function ImageGridControls({ filter, sort, onFilter, onSort, flaggedCount, shown, total }: Props) {
  return (
    <div className="mt-8 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h2 className="text-lg font-semibold">Images</h2>
        <p role="status" className="text-sm text-text-muted">
          Showing {shown} of {total}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-4">
        <div role="group" aria-label="Filter images" className="flex overflow-hidden rounded-control border border-line">
          {FILTERS.map((f) => (
            <button
              key={f.value}
              type="button"
              aria-pressed={filter === f.value}
              onClick={() => onFilter(f.value)}
              className={`px-3 py-1 text-sm ${
                filter === f.value ? "bg-ink text-surface" : "bg-surface text-ink hover:bg-surface-muted"
              }`}
            >
              {f.label}
              {f.value === "flagged" && ` (${flaggedCount})`}
            </button>
          ))}
        </div>
        <label className="flex items-center gap-2 text-sm">
          <span className="text-text-muted">Sort</span>
          <select
            value={sort}
            onChange={(e) => onSort(e.target.value as ImageSort)}
            className="rounded-control border border-line bg-surface px-2 py-1"
          >
            {SORTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
      </div>
    </div>
  );
}