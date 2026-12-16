import { Fragment, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { itemActions, useCategories, useFields, useHistory, useInventoryMutation, useItem } from "../api/hooks";
import type { HistoryEvent, Item } from "../api/types";
import { useCurrency } from "../App";
import { Attachments } from "../components/attachments";
import { CustomFieldInputs, draftFromValues, draftToPayload, filledCustom, formatCustom } from "../components/customFields";
import { DetailsFields, draftFromItem, draftToInput } from "../components/details";
import { formatMoney, isOverdue, parseMoney, warrantyStatus } from "../lib/format";
import { Icon } from "../components/Icon";
import { MoveSheet, TagInput } from "../components/pickers";
import { Empty, Loading, Sheet, TopBar, errorText, fmtDate, useToast, where } from "../components/ui";
import { labelUrl } from "./Labels";

const REASONS = ["Used up", "Donated", "Sold", "Thrown away", "Lost"];

export function ItemPage() {
  const id = Number(useParams().id);
  const { data: item, isLoading, error } = useItem(id);
  const history = useHistory(id);
  const [sheet, setSheet] = useState<"edit" | "move" | "checkout" | "retire" | null>(null);
  const toast = useToast();
  const act = useInventoryMutation((fn: () => Promise<unknown>) => fn());
  const currency = useCurrency();
  const { data: fields = [] } = useFields();

  if (isLoading) return <Loading />;
  if (error || !item)
    return (
      <>
        <TopBar title="Item" back />
        <main className="page">
          <Empty>That item doesn't exist.</Empty>
        </main>
      </>
    );

  const run = (fn: () => Promise<unknown>, ok: string) =>
    act.mutate(fn, { onSuccess: () => toast(ok), onError: (e) => toast(errorText(e), "err") });

  const active = item.status === "active";
  const warranty = warrantyStatus(item.warranty_expires);

  return (
    <>
      <TopBar
        back
        title={item.name}
        actions={
          active && (
            <button className="iconbtn" aria-label="Edit item" onClick={() => setSheet("edit")}>
              <Icon name="edit" />
            </button>
          )
        }
      />
      <main className="page">
        {item.photo && <img className="photo" src={`/api/photos/${item.photo}`} alt={`Photo of ${item.name}`} />}

        <section className="card pad stack">
          <div className="row">
            <span style={{ fontSize: 20, fontWeight: 700 }} className="grow">
              {item.name}
            </span>
            {item.checkout && <span className="badge out">Checked out</span>}
            {!active && <span className="badge retired">Retired</span>}
            {active && warranty && warranty.tone !== "ok" && <span className={`badge ${warranty.tone === "expired" ? "retired" : "soon"}`}>{warranty.label}</span>}
          </div>
          <dl className="kv">
            <dt>Bin</dt>
            <dd>
              {item.bin ? (
                <Link to={`/b/${encodeURIComponent(item.bin.code)}`}>
                  <span className="bincode">{item.bin.code}</span> {item.bin.name}
                </Link>
              ) : (
                <span className="muted">Not in a bin</span>
              )}
            </dd>
            <dt>Where</dt>
            <dd>{where(item.location) || <span className="muted">—</span>}</dd>
            <dt>Quantity</dt>
            <dd>{item.qty}</dd>
            {item.category && (
              <>
                <dt>Category</dt>
                <dd>{item.category}</dd>
              </>
            )}
            {item.tags.length > 0 && (
              <>
                <dt>Tags</dt>
                <dd className="row" style={{ gap: 4 }}>
                  {item.tags.map((t) => (
                    <Link key={t.id} className="tag" to={`/?q=${encodeURIComponent(t.name)}`}>
                      <span className="dot" style={{ background: t.color }} />
                      {t.name}
                    </Link>
                  ))}
                </dd>
              </>
            )}
            {item.value !== null && (
              <>
                <dt>Value</dt>
                <dd>
                  {formatMoney(item.value, currency)}
                  {item.qty !== 1 && item.purchase_price !== null && <span className="muted small"> ({formatMoney(item.purchase_price, currency)} each)</span>}
                  {item.insured && <span className="muted small"> · insured</span>}
                </dd>
              </>
            )}
            {(item.purchase_date || item.vendor) && (
              <>
                <dt>Bought</dt>
                <dd>{[item.purchase_date && fmtDate(item.purchase_date), item.vendor].filter(Boolean).join(" · ")}</dd>
              </>
            )}
            {item.warranty_expires && (
              <>
                <dt>Warranty</dt>
                <dd>until {fmtDate(item.warranty_expires)}</dd>
              </>
            )}
            {(item.manufacturer || item.model) && (
              <>
                <dt>Make</dt>
                <dd>{[item.manufacturer, item.model].filter(Boolean).join(" ")}</dd>
              </>
            )}
            {item.serial && (
              <>
                <dt>Serial</dt>
                <dd className="mono">{item.serial}</dd>
              </>
            )}
            {fields
              .filter((f) => item.custom_fields[String(f.id)] !== undefined)
              .map((f) => {
                const v = item.custom_fields[String(f.id)];
                return (
                  <Fragment key={f.id}>
                    <dt>{f.name}</dt>
                    <dd>
                      {f.type === "link" && typeof v === "string" ? (
                        <a href={v} target="_blank" rel="noreferrer noopener">{v}</a>
                      ) : (
                        formatCustom(f, v)
                      )}
                    </dd>
                  </Fragment>
                );
              })}
            {item.checkout && (
              <>
                <dt>Out with</dt>
                <dd>
                  {item.checkout.user ?? "someone"} since {fmtDate(item.checkout.out_at)}
                  {item.checkout.due_at && `, due ${fmtDate(item.checkout.due_at)}`}
                  {isOverdue(item.checkout.due_at) && <span className="badge retired" style={{ marginLeft: 6 }}>Overdue</span>}
                  {item.checkout.note && <div className="muted small">{item.checkout.note}</div>}
                </dd>
              </>
            )}
            {!active && (
              <>
                <dt>Retired</dt>
                <dd>
                  {item.retired_at && fmtDate(item.retired_at)}
                  {item.retire_reason && ` — ${item.retire_reason}`}
                  {item.sold_price !== null && ` for ${formatMoney(item.sold_price, currency)}`}
                  {item.sold_to && ` to ${item.sold_to}`}
                </dd>
              </>
            )}
          </dl>
          {item.notes && <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{item.notes}</p>}
        </section>

        {active ? (
          <div className="grid2">
            {item.checkout ? (
              <button className="btn primary" onClick={() => run(() => itemActions.checkin(item.id), "Checked in")}>
                <Icon name="in" size={18} /> Check in
              </button>
            ) : (
              <button className="btn primary" onClick={() => setSheet("checkout")}>
                <Icon name="out" size={18} /> Check out
              </button>
            )}
            <button className="btn" onClick={() => setSheet("move")}>
              <Icon name="move" size={18} /> Move
            </button>
            <a className="btn" href={labelUrl([], [item.id])} target="_blank" rel="noreferrer">
              <Icon name="label" size={18} /> Label
            </a>
            <button className="btn danger" disabled={!!item.checkout} title={item.checkout ? "Check it in first" : undefined} onClick={() => setSheet("retire")}>
              <Icon name="trash" size={18} /> Retire
            </button>
          </div>
        ) : (
          <button className="btn" onClick={() => run(() => itemActions.restore(item.id), "Restored")}>
            <Icon name="restore" size={18} /> Restore item
          </button>
        )}

        <Attachments itemId={item.id} editable={active} />

        <h3>History</h3>
        <section className="card pad timeline">
          {history.data?.map((e) => (
            <div key={e.id}>
              <time dateTime={e.at}>{fmtDate(e.at)}</time>
              <span>{describe(e)}</span>
            </div>
          ))}
        </section>
      </main>

      {sheet === "move" && <MoveSheet itemIds={[item.id]} fromBinId={item.bin?.id} onClose={() => setSheet(null)} />}
      {sheet === "edit" && <EditItemSheet item={item} onClose={() => setSheet(null)} />}
      {sheet === "checkout" && <CheckoutSheet item={item} onClose={() => setSheet(null)} />}
      {sheet === "retire" && <RetireSheet item={item} onClose={() => setSheet(null)} />}
    </>
  );
}

function describe(e: HistoryEvent): string {
  const by = e.user ? ` by ${e.user}` : "";
  const p = e.payload as Record<string, string | null>;
  switch (e.action) {
    case "created":
      return `Added${p.bin ? ` to ${p.bin}` : ""}${by}${p.source ? ` (${p.source})` : ""}`;
    case "moved":
      return `Moved ${p.from ? `from ${p.from} ` : ""}${p.to ? `to ${p.to}` : "out of its bin"}${by}${p.reason ? ` (${p.reason})` : ""}`;
    case "checked_out":
      return `Checked out${by}${p.note ? ` — ${p.note}` : ""}`;
    case "checked_in":
      return `Checked in${by}`;
    case "retired":
      return `Retired${by}${p.reason ? ` — ${p.reason}` : ""}`;
    case "restored":
      return `Restored${by}`;
    case "photo_updated":
      return `Cover photo changed${by}`;
    case "attachment_added":
      return `Added ${p.kind === "document" ? "document" : "photo"} ${p.name ?? ""}${by}`;
    case "attachment_removed":
      return `Removed ${p.kind === "document" ? "document" : "photo"} ${p.name ?? ""}${by}`;
    case "v1_history":
      return `Kapaat v1: ${p.action}${p.details ? ` — ${p.details}` : ""}${p.actor ? ` by ${p.actor}` : ""}`;
    default:
      return `Edited${by}`;
  }
}

function EditItemSheet({ item, onClose }: { item: Item; onClose: () => void }) {
  const [name, setName] = useState(item.name);
  const [qty, setQty] = useState(item.qty);
  const [category, setCategory] = useState(item.category);
  const [notes, setNotes] = useState(item.notes);
  const [tags, setTags] = useState(item.tags.map((t) => t.name));
  const [details, setDetails] = useState(() => draftFromItem(item));
  const [custom, setCustom] = useState(() => draftFromValues(item.custom_fields));
  const { data: fields = [] } = useFields();
  const { data: categories = [] } = useCategories();
  const toast = useToast();
  const currency = useCurrency();
  const save = useInventoryMutation(() =>
    itemActions.update(item.id, {
      name,
      qty,
      category,
      notes,
      tags,
      ...draftToInput(details).input,
      custom_fields: draftToPayload(custom, item.custom_fields),
    }),
  );
  return (
    <Sheet title="Edit item" onClose={onClose}>
      <label className="field">
        Name
        <input className="input" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
      </label>
      <div className="grid2">
        <label className="field">
          Quantity
          <input className="input" type="number" min={0} value={qty} onChange={(e) => setQty(Math.max(0, Number(e.target.value)))} />
        </label>
        <label className="field">
          Category
          <input className="input" list="kapaat-cat-edit" value={category} onChange={(e) => setCategory(e.target.value)} />
          <datalist id="kapaat-cat-edit">{categories.map((c) => <option key={c} value={c} />)}</datalist>
        </label>
      </div>
      <label className="field">
        Tags
        <TagInput value={tags} onChange={setTags} />
      </label>
      <label className="field">
        Notes
        <textarea className="input" value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <DetailsFields value={details} onChange={setDetails} currency={currency} extraFilled={filledCustom(custom)}>
        <CustomFieldInputs fields={fields} value={custom} onChange={setCustom} />
      </DetailsFields>
      <button
        className="btn primary"
        disabled={!name.trim() || save.isPending || !!draftToInput(details).error}
        onClick={() => save.mutate(undefined, { onSuccess: () => { toast("Saved"); onClose(); }, onError: (e) => toast(errorText(e), "err") })}
      >
        Save
      </button>
    </Sheet>
  );
}

function CheckoutSheet({ item, onClose }: { item: Item; onClose: () => void }) {
  const [due, setDue] = useState("");
  const [note, setNote] = useState("");
  const toast = useToast();
  const go = useInventoryMutation(() =>
    itemActions.checkout(item.id, { due_at: due ? new Date(`${due}T23:59:00`).toISOString() : null, note }),
  );
  return (
    <Sheet title={`Check out ${item.name}`} onClose={onClose}>
      <label className="field">
        Due back (optional)
        <input className="input" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
      </label>
      <label className="field">
        Note (optional)
        <input className="input" maxLength={300} placeholder="e.g. lent to Sam" value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      <button
        className="btn primary"
        disabled={go.isPending}
        onClick={() => go.mutate(undefined, { onSuccess: () => { toast("Checked out"); onClose(); }, onError: (e) => toast(errorText(e), "err") })}
      >
        Check out
      </button>
    </Sheet>
  );
}

function RetireSheet({ item, onClose }: { item: Item; onClose: () => void }) {
  const [selling, setSelling] = useState(false);
  const [price, setPrice] = useState("");
  const [buyer, setBuyer] = useState("");
  const toast = useToast();
  const currency = useCurrency();
  const retire = useInventoryMutation((body: { reason: string; sold_price?: string | null; sold_to?: string }) =>
    itemActions.retire(item.id, body),
  );
  const go = (body: { reason: string; sold_price?: string | null; sold_to?: string }) =>
    retire.mutate(body, {
      onSuccess: () => {
        toast(`${item.name} retired`);
        onClose();
      },
      onError: (e) => toast(errorText(e), "err"),
    });
  const priceBad = price.trim() !== "" && parseMoney(price) === null;
  return (
    <Sheet title={`Retire ${item.name}`} onClose={onClose}>
      {selling ? (
        <>
          <div className="grid2">
            <label className="field">
              Sold for ({currency})
              <input className="input" inputMode="decimal" placeholder="Optional" value={price} onChange={(e) => setPrice(e.target.value)} autoFocus />
              {priceBad && <span className="error small">Use a number like 12.50</span>}
            </label>
            <label className="field">
              Sold to
              <input className="input" maxLength={120} placeholder="Optional" value={buyer} onChange={(e) => setBuyer(e.target.value)} />
            </label>
          </div>
          <button className="btn primary" disabled={priceBad || retire.isPending} onClick={() => go({ reason: "Sold", sold_price: parseMoney(price), sold_to: buyer })}>
            Mark as sold
          </button>
          <button className="btn ghost" onClick={() => setSelling(false)}>Back</button>
        </>
      ) : (
        <>
          <p className="muted small" style={{ margin: 0 }}>It will be hidden from your inventory but kept in history.</p>
          <div className="stack">
            {REASONS.map((r) => (
              <button key={r} className="btn" disabled={retire.isPending} onClick={() => (r === "Sold" ? setSelling(true) : go({ reason: r }))}>
                {r}
              </button>
            ))}
          </div>
        </>
      )}
    </Sheet>
  );
}
