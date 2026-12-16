import { useValueStats } from "../api/hooks";
import { useCurrency } from "../App";
import { formatMoney } from "../lib/format";

/** "Value $1,234.00 · 12 of 15 items priced". Hidden when nothing here has a price. */
export function ValueLine({
  where = {},
  compact,
  card,
}: {
  where?: { room_id?: number; zone_id?: number; bin_id?: number };
  compact?: boolean;
  card?: boolean;
}) {
  const { data } = useValueStats(where);
  const currency = useCurrency();
  if (!data || data.priced_items === 0) return null;
  if (compact) return <span className="muted small">{formatMoney(data.total, currency)}</span>;
  const line = (
    <div className="value-line">
      <span className="muted small">Value</span>
      <b>{formatMoney(data.total, currency)}</b>
      <span className="muted small">
        {data.priced_items} of {data.items} item{data.items === 1 ? "" : "s"} priced
        {data.insured_total > 0 && ` · ${formatMoney(data.insured_total, currency)} insured`}
      </span>
    </div>
  );
  return card ? <section className="card pad">{line}</section> : line;
}
