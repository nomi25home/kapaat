import { useState } from "react";
import { del, post, uploadMany } from "../api/client";
import { useAttachments, useInvalidate } from "../api/hooks";
import type { Attachment } from "../api/types";
import { Icon } from "./Icon";
import { Sheet, errorText, fmtDate, useToast } from "./ui";

export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function Attachments({ itemId, editable }: { itemId: number; editable: boolean }) {
  const { data = [] } = useAttachments(itemId);
  const invalidate = useInvalidate();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [viewing, setViewing] = useState<Attachment | null>(null);
  const [deleting, setDeleting] = useState<Attachment | null>(null);
  const photos = data.filter((a) => a.kind === "photo");
  const docs = data.filter((a) => a.kind === "document");

  const add = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true);
    try {
      const added = await uploadMany<Attachment[]>(`/api/items/${itemId}/attachments`, [...files]);
      await invalidate();
      toast(`Added ${added.length} file${added.length === 1 ? "" : "s"}`);
    } catch (e) {
      toast(errorText(e), "err");
    } finally {
      setBusy(false);
    }
  };

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try {
      await fn();
      await invalidate();
      toast(ok);
      setViewing(null);
      setDeleting(null);
    } catch (e) {
      toast(errorText(e), "err");
    }
  };

  if (!data.length && !editable) return null;

  return (
    <>
      <div className="row spread">
        <h3>Photos &amp; documents{data.length ? ` · ${data.length}` : ""}</h3>
        {editable && (
          <label className={`btn sm ${busy ? "disabled" : ""}`} style={{ cursor: "pointer" }} aria-disabled={busy}>
            <Icon name="plus" size={16} /> {busy ? "Uploading…" : "Add"}
            <input type="file" accept="image/*,application/pdf" multiple hidden disabled={busy} onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
          </label>
        )}
      </div>
      <section className="card pad stack">
        {!data.length && <div className="muted small">Add more photos, or PDFs such as the manual, receipt or warranty card.</div>}
        {photos.length > 0 && (
          <div className="thumbs">
            {photos.map((p) => (
              <button key={p.id} className="thumb-btn" onClick={() => setViewing(p)} aria-label={`View ${p.original_name}${p.is_cover ? " (cover)" : ""}`}>
                <img src={p.url} alt="" loading="lazy" />
                {p.is_cover && <span className="badge ok cover">Cover</span>}
              </button>
            ))}
          </div>
        )}
        {docs.length > 0 && (
          <div className="list">
            {docs.map((d) => (
              <div key={d.id} className="row nowrap doc">
                <Icon name="file" size={18} />
                <a className="grow ellipsis" href={d.url} download={d.original_name}>
                  {d.original_name}
                </a>
                <span className="muted small">{fileSize(d.size)}</span>
                {editable && (
                  <button className="iconbtn" aria-label={`Delete ${d.original_name}`} onClick={() => setDeleting(d)}>
                    <Icon name="trash" size={18} />
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {viewing && (
        <Sheet title={viewing.original_name} onClose={() => setViewing(null)}>
          <img className="photo" src={viewing.url} alt={viewing.original_name} style={{ maxHeight: "60dvh", objectFit: "contain" }} />
          <div className="muted small">Added {fmtDate(viewing.created_at)} · {fileSize(viewing.size)}</div>
          {editable && (
            <div className="grid2">
              <button className="btn" disabled={viewing.is_cover} onClick={() => act(() => post(`/api/attachments/${viewing.id}/cover`), "Cover photo set")}>
                {viewing.is_cover ? "This is the cover" : "Make cover photo"}
              </button>
              <button className="btn danger" onClick={() => setDeleting(viewing)}>
                <Icon name="trash" size={18} /> Delete
              </button>
            </div>
          )}
        </Sheet>
      )}
      {deleting && (
        <Sheet title={`Delete ${deleting.kind === "photo" ? "photo" : "document"}?`} onClose={() => setDeleting(null)}>
          <p className="small" style={{ margin: 0 }}>
            <b>{deleting.original_name}</b> will be deleted for good.
            {deleting.is_cover && " The next photo becomes the cover."}
          </p>
          <button className="btn danger" onClick={() => act(() => del(`/api/attachments/${deleting.id}`), "Deleted")}>
            Delete
          </button>
        </Sheet>
      )}
    </>
  );
}
