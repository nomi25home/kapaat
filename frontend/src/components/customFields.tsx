import type { CustomValue, FieldDef } from "../api/types";

/** Form state for custom fields: field id → raw input (strings for text inputs, booleans for yes/no). */
export type CustomDraft = Record<string, string | boolean>;

export function draftFromValues(values: Record<string, CustomValue>): CustomDraft {
  const out: CustomDraft = {};
  for (const [k, v] of Object.entries(values)) out[k] = typeof v === "boolean" ? v : String(v);
  return out;
}

/**
 * Payload for the API. On create, empty fields are left out. On edit, fields that had a value
 * and are now empty are sent as null so the server clears them.
 */
export function draftToPayload(draft: CustomDraft, previous: Record<string, CustomValue> = {}): Record<string, CustomValue | null> {
  const out: Record<string, CustomValue | null> = {};
  const keys = new Set([...Object.keys(draft), ...Object.keys(previous)]);
  for (const k of keys) {
    const v = draft[k];
    const empty = v === undefined || v === "" || v === false;
    if (empty) {
      if (k in previous) out[k] = null;
    } else {
      out[k] = typeof v === "string" ? v.trim() : v;
    }
  }
  return out;
}

export function filledCustom(draft: CustomDraft): number {
  return Object.values(draft).filter((v) => v !== "" && v !== false).length;
}

export function formatCustom(field: FieldDef, value: CustomValue): string {
  if (field.type === "yes_no") return value ? "Yes" : "No";
  if (field.type === "date" && typeof value === "string") {
    const [y, m, d] = value.split("-").map(Number);
    return new Date(y, m - 1, d).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  }
  return String(value);
}

export function CustomFieldInputs({
  fields,
  value,
  onChange,
}: {
  fields: FieldDef[];
  value: CustomDraft;
  onChange: (next: CustomDraft) => void;
}) {
  // Archived fields stay visible (read-only) only when this item already has a value for them.
  const shown = fields.filter((f) => !f.archived || (value[String(f.id)] !== undefined && value[String(f.id)] !== ""));
  if (!shown.length) return null;
  const set = (id: number, v: string | boolean) => onChange({ ...value, [String(id)]: v });
  return (
    <>
      <h3>Your fields</h3>
      {shown.map((f) => {
        const v = value[String(f.id)];
        const common = { disabled: f.archived, "aria-describedby": f.archived ? `archived-${f.id}` : undefined };
        if (f.type === "yes_no") {
          return (
            <label key={f.id} className="field">
              <span className="row nowrap" style={{ minHeight: 44 }}>
                <input type="checkbox" checked={v === true} onChange={(e) => set(f.id, e.target.checked)} style={{ width: 20, height: 20 }} {...common} />
                {f.name}
              </span>
            </label>
          );
        }
        const type = f.type === "number" ? "text" : f.type === "date" ? "date" : f.type === "link" ? "url" : "text";
        return (
          <label key={f.id} className="field">
            {f.name}
            <input
              className="input"
              type={type}
              inputMode={f.type === "number" ? "decimal" : undefined}
              placeholder={f.type === "link" ? "https://…" : undefined}
              maxLength={500}
              value={typeof v === "string" ? v : ""}
              onChange={(e) => set(f.id, e.target.value)}
              {...common}
            />
            {f.archived && <span id={`archived-${f.id}`} className="muted small">Archived field — clear it or ask an admin to restore it</span>}
          </label>
        );
      })}
    </>
  );
}
