import type { ReactNode } from "react";
import type { Item, ItemDetailsInput } from "../api/types";
import { parseMoney } from "../lib/format";

/** Form state: everything is a string so inputs stay controlled; converted on save. */
export interface DetailsDraft {
  purchase_price: string;
  purchase_date: string;
  vendor: string;
  manufacturer: string;
  model: string;
  serial: string;
  warranty_expires: string;
  insured: boolean;
}

export const emptyDetails = (): DetailsDraft => ({
  purchase_price: "",
  purchase_date: "",
  vendor: "",
  manufacturer: "",
  model: "",
  serial: "",
  warranty_expires: "",
  insured: false,
});

export function draftFromItem(i: Item): DetailsDraft {
  return {
    purchase_price: i.purchase_price === null ? "" : i.purchase_price.toFixed(2),
    purchase_date: i.purchase_date ?? "",
    vendor: i.vendor,
    manufacturer: i.manufacturer,
    model: i.model,
    serial: i.serial,
    warranty_expires: i.warranty_expires ?? "",
    insured: i.insured,
  };
}

/** Returns the API payload, or an error message when the price can't be read. */
export function draftToInput(d: DetailsDraft): { input: ItemDetailsInput; error: string | null } {
  const price = parseMoney(d.purchase_price);
  const error = d.purchase_price.trim() && price === null ? "Price must be a number like 12.50" : null;
  return {
    error,
    input: {
      purchase_price: price,
      purchase_date: d.purchase_date || null,
      vendor: d.vendor.trim(),
      manufacturer: d.manufacturer.trim(),
      model: d.model.trim(),
      serial: d.serial.trim(),
      warranty_expires: d.warranty_expires || null,
      insured: d.insured,
    },
  };
}

export function filledCount(d: DetailsDraft): number {
  return [d.purchase_price, d.purchase_date, d.vendor, d.manufacturer, d.model, d.serial, d.warranty_expires].filter(
    (v) => v.trim(),
  ).length + (d.insured ? 1 : 0);
}

export function DetailsFields({
  value,
  onChange,
  currency,
  open,
  children,
  extraFilled = 0,
}: {
  value: DetailsDraft;
  onChange: (next: DetailsDraft) => void;
  currency: string;
  open?: boolean;
  /** Extra inputs (custom fields) shown at the end of the section. */
  children?: ReactNode;
  extraFilled?: number;
}) {
  const set = <K extends keyof DetailsDraft>(k: K, v: DetailsDraft[K]) => onChange({ ...value, [k]: v });
  const filled = filledCount(value) + extraFilled;
  const priceError = value.purchase_price.trim() && parseMoney(value.purchase_price) === null;
  return (
    <details className="more" open={open || filled > 0}>
      <summary>
        More details <span className="muted small">— value, warranty, serial{filled ? ` · ${filled} filled` : ""}</span>
      </summary>
      <div className="stack">
        <h3>Purchase</h3>
        <div className="grid2">
          <label className="field">
            Price each ({currency})
            <input
              className="input"
              inputMode="decimal"
              placeholder="0.00"
              value={value.purchase_price}
              aria-invalid={!!priceError}
              onChange={(e) => set("purchase_price", e.target.value)}
            />
            {priceError && <span className="error small">Use a number like 12.50</span>}
          </label>
          <label className="field">
            Purchase date
            <input className="input" type="date" value={value.purchase_date} onChange={(e) => set("purchase_date", e.target.value)} />
          </label>
        </div>
        <label className="field">
          Bought from
          <input className="input" maxLength={120} placeholder="e.g. Home Depot" value={value.vendor} onChange={(e) => set("vendor", e.target.value)} />
        </label>

        <h3>Warranty</h3>
        <div className="grid2">
          <label className="field">
            Warranty ends
            <input className="input" type="date" value={value.warranty_expires} onChange={(e) => set("warranty_expires", e.target.value)} />
          </label>
          <label className="field" style={{ alignContent: "end" }}>
            <span className="row nowrap" style={{ minHeight: 44 }}>
              <input type="checkbox" checked={value.insured} onChange={(e) => set("insured", e.target.checked)} style={{ width: 20, height: 20 }} />
              Insured
            </span>
          </label>
        </div>

        <h3>Identification</h3>
        <div className="grid2">
          <label className="field">
            Manufacturer
            <input className="input" maxLength={120} value={value.manufacturer} onChange={(e) => set("manufacturer", e.target.value)} />
          </label>
          <label className="field">
            Model
            <input className="input" maxLength={120} value={value.model} onChange={(e) => set("model", e.target.value)} />
          </label>
        </div>
        <label className="field">
          Serial number
          <input className="input mono" maxLength={120} value={value.serial} onChange={(e) => set("serial", e.target.value)} />
        </label>
        {children}
      </div>
    </details>
  );
}
