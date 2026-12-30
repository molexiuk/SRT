import { Search, X } from "lucide-react";

interface Props {
  value: string;
  onChange: (next: string) => void;
  placeholder: string;
  statusFilter?: string;
  onStatusChange?: (next: string) => void;
  statusOptions?: { value: string; label: string }[];
  categoryFilter?: string;
  onCategoryChange?: (next: string) => void;
  categoryOptions?: string[];
}

export function SearchBar({
  value,
  onChange,
  placeholder,
  statusFilter,
  onStatusChange,
  statusOptions,
  categoryFilter,
  onCategoryChange,
  categoryOptions,
}: Props) {
  return (
    <div className="toolbar">
      <div className="search-wrap">
        <Search size={13} className="search-icon" />
        <input
          className="input input-sm search-input"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
        />
        {value && (
          <button
            type="button"
            onClick={() => onChange("")}
            aria-label="Clear search"
            style={{
              position: "absolute",
              right: 6,
              background: "transparent",
              border: "none",
              color: "var(--muted)",
              cursor: "pointer",
              display: "inline-flex",
              padding: 2,
            }}
          >
            <X size={12} />
          </button>
        )}
      </div>
      {categoryOptions && categoryOptions.length > 0 && onCategoryChange && (
        <select
          className="input input-sm"
          style={{ maxWidth: 165 }}
          value={categoryFilter ?? "ALL"}
          onChange={(e) => onCategoryChange(e.target.value)}
        >
          <option value="ALL">All categories</option>
          {categoryOptions.map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>
      )}
      {statusOptions && onStatusChange && (
        <select
          className="input input-sm"
          style={{ maxWidth: 155 }}
          value={statusFilter ?? "ALL"}
          onChange={(e) => onStatusChange(e.target.value)}
        >
          {statusOptions.map((o) => (
            <option key={o.value} value={o.value}>{o.label}</option>
          ))}
        </select>
      )}
    </div>
  );
}
