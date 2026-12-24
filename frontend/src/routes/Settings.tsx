import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { del, get, patch, post, put } from "../api/client";
import type { ApiToken, FieldDef, FieldType, ReminderSettings, User, VisionSettings, VisionTestResult, WebhookStatus } from "../api/types";
import { passkeysSupported, registerPasskey } from "../api/webauthn";
import { useFields } from "../api/hooks";
import { useSession } from "../App";
import { Icon } from "../components/Icon";
import { Sheet, TopBar, errorText, fmtDate, useToast } from "../components/ui";
import { ValueLine } from "../components/value";
import { applyPreset, canListModels, draftFrom, isLocal, keepsSavedKey, keyPlaceholder, providerName, type VisionDraft } from "../lib/vision";

export function SettingsPage() {
  const { user, features } = useSession();
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();

  const logout = async () => {
    await post("/api/auth/logout").catch(() => undefined);
    // The service worker keeps inventory for offline reading; don't leave it behind on a shared device.
    await globalThis.caches?.delete("kapaat-api").catch(() => undefined);
    qc.clear();
    nav("/login", { replace: true });
  };

  return (
    <>
      <TopBar title="More" />
      <main className="page">
        <section className="card list">
          <Link className="li" to="/labels"><Icon name="label" /> <span className="grow">Print labels</span></Link>
          <a className="li" href="/api/export/items.csv"><Icon name="download" /> <span className="grow">Export items (CSV)</span></a>
          <a className="li" href="/api/export/items.csv?columns=insurance"><Icon name="download" /> <span className="grow">Insurance list (CSV)<div className="muted small">Make, model, serial, price and location of every item</div></span></a>
        </section>

        <ValueLine card />
        <Profile user={user} />
        {features.passkeys && <Passkeys />}
        <Tokens />
        {user.role === "admin" && <Users me={user} />}
        {user.role === "admin" && <CustomFields />}
        {user.role === "admin" && <Reminders />}
        {user.role === "admin" && <AiFromPhoto />}
        {user.role === "admin" && <Webhook />}

        <button className="btn" onClick={() => logout().catch((e) => toast(errorText(e), "err"))}>
          <Icon name="logout" size={18} /> Sign out
        </button>
        <p className="muted small" style={{ textAlign: "center", margin: 0 }}>Kapaat {features.version || "2"} · <a href="/api/docs">API docs</a></p>
      </main>
    </>
  );
}

function Section({ title, children, action, id }: { title: string; children: ReactNode; action?: ReactNode; id?: string }) {
  return (
    <>
      <div className="row spread" id={id}>
        <h3>{title}</h3>
        {action}
      </div>
      <section className="card pad stack">{children}</section>
    </>
  );
}

function Profile({ user }: { user: User }) {
  const [name, setName] = useState(user.name);
  const qc = useQueryClient();
  const toast = useToast();
  return (
    <Section title="You">
      <div className="muted small">{user.email} · {user.role}</div>
      <div className="row nowrap">
        <input className="input" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} aria-label="Display name" />
        <button
          className="btn"
          disabled={name === user.name}
          onClick={() =>
            patch("/api/me", { name })
              .then(() => qc.invalidateQueries({ queryKey: ["me"] }))
              .then(() => toast("Saved"))
              .catch((e) => toast(errorText(e), "err"))
          }
        >
          Save
        </button>
      </div>
      <div className="stack" style={{ gap: 6 }}>
        <div className="muted small">Reminder emails</div>
        <Toggle
          label="Things I've checked out that are overdue"
          checked={user.notify_overdue}
          onChange={(v) => savePref({ notify_overdue: v })}
        />
        <Toggle
          label="Warranties ending soon or just ended"
          checked={user.wants_warranty}
          onChange={(v) => savePref({ notify_warranty: v })}
        />
        {user.role === "admin" && <div className="muted small">As an admin, overdue reminders also cover everyone's check-outs.</div>}
      </div>
    </Section>
  );

  function savePref(body: { notify_overdue?: boolean; notify_warranty?: boolean }) {
    patch("/api/me", body)
      .then(() => qc.invalidateQueries({ queryKey: ["me"] }))
      .then(() => toast("Saved"))
      .catch((e) => toast(errorText(e), "err"));
  }
}

function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  // Flip immediately; the saved value from the server takes over once it arrives.
  const [on, setOn] = useState(checked);
  useEffect(() => setOn(checked), [checked]);
  return (
    <label className="row nowrap" style={{ minHeight: 40, cursor: "pointer" }}>
      <input type="checkbox" checked={on} onChange={(e) => { setOn(e.target.checked); onChange(e.target.checked); }} style={{ width: 20, height: 20, accentColor: "var(--primary)" }} />
      <span>{label}</span>
    </label>
  );
}

function Reminders() {
  const toast = useToast();
  const qc = useQueryClient();
  const { data, refetch } = useQuery({ queryKey: ["reminders"], queryFn: () => get<ReminderSettings>("/api/settings/reminders") });
  const [days, setDays] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  if (!data) return null;
  const save = (body: Partial<Pick<ReminderSettings, "enabled" | "warranty_days" | "hour">>) =>
    put<ReminderSettings>("/api/settings/reminders", body)
      .then(() => refetch())
      .then(() => qc.invalidateQueries({ queryKey: ["me"] }))
      .then(() => toast("Saved"))
      .catch((e) => toast(errorText(e), "err"));
  const runNow = async () => {
    setRunning(true);
    try {
      const r = await post<NonNullable<ReminderSettings["last_result"]>>("/api/settings/reminders/run");
      await refetch();
      toast(r.skipped ? "Another run is in progress" : r.emails || r.webhook_events ? `Sent ${r.emails} email${r.emails === 1 ? "" : "s"}` : "Nothing new to send");
    } catch (e) {
      toast(errorText(e), "err");
    } finally {
      setRunning(false);
    }
  };
  const last = data.last_result;
  return (
    <Section title="Reminders">
      <div className="muted small">
        Kapaat emails a daily digest of overdue check-outs and warranties that are ending, and sends the same reminders to the webhook. Each reminder goes out once (overdue ones again each week).
      </div>
      <Toggle label="Send reminders" checked={data.enabled} onChange={(v) => save({ enabled: v })} />
      <div className="grid2">
        <label className="field">
          Warn about warranties (days before)
          <input
            className="input"
            type="number"
            min={1}
            max={365}
            value={days ?? String(data.warranty_days)}
            onChange={(e) => setDays(e.target.value)}
            onBlur={() => {
              const n = Number(days);
              if (days !== null && n >= 1 && n <= 365 && n !== data.warranty_days) save({ warranty_days: n });
              setDays(null);
            }}
          />
        </label>
        <label className="field">
          Send at
          <select className="input" value={data.hour} onChange={(e) => save({ hour: Number(e.target.value) })}>
            {Array.from({ length: 24 }, (_, h) => (
              <option key={h} value={h}>{`${String(h).padStart(2, "0")}:00`}</option>
            ))}
          </select>
        </label>
      </div>
      <div className="muted small">
        Time zone {data.tz} (set with <code>TZ</code>).{" "}
        {data.last_run
          ? `Last run ${fmtDate(data.last_run)}${last ? `: ${last.emails} email${last.emails === 1 ? "" : "s"}, ${last.overdue} overdue, ${last.warranty} warranty` : ""}.`
          : "Hasn't run yet."}
      </div>
      <button className="btn sm" disabled={running} onClick={runNow}>
        {running ? "Sending…" : "Send reminders now"}
      </button>
    </Section>
  );
}

function AiFromPhoto() {
  const toast = useToast();
  const qc = useQueryClient();
  const { data, refetch } = useQuery({ queryKey: ["vision"], queryFn: () => get<VisionSettings>("/api/settings/vision") });
  const [draft, setDraft] = useState<VisionDraft | null>(null);
  const [models, setModels] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [test, setTest] = useState<VisionTestResult | null>(null);
  const [toggleKey, setToggleKey] = useState(0); // remounts the toggle if a save is refused
  const form = draft ?? (data ? draftFrom(data) : null);
  const preset = data?.presets.find((p) => p.id === form?.provider);
  const listable = !!(form && data && canListModels(form, data, preset));

  // Offer the endpoint's model names as suggestions. Any failure just leaves free text.
  useEffect(() => {
    if (!form || !listable) return setModels([]);
    let live = true;
    const t = setTimeout(() => {
      post<{ models: string[] }>("/api/settings/vision/models", form)
        .then((r) => live && setModels(r.models))
        .catch(() => live && setModels([]));
    }, 600);
    return () => { live = false; clearTimeout(t); };
  }, [listable, form?.provider, form?.base_url, form?.api_key, form?.clear_key]);

  // Arriving from Add Item's "Set up AI from photo" link.
  const loaded = !!data;
  useEffect(() => {
    if (loaded && window.location.hash === "#ai-from-photo") document.getElementById("ai-from-photo")?.scrollIntoView({ block: "start" });
  }, [loaded]);

  if (!data || !form) return null;
  const edit = (patch: Partial<VisionDraft>) => { setDraft({ ...form, ...patch }); setTest(null); };
  const keyKept = keepsSavedKey(form, data);
  const save = async (body: VisionDraft) => {
    setSaving(true);
    try {
      const saved = await put<VisionSettings>("/api/settings/vision", body);
      qc.setQueryData(["vision"], saved);
      setDraft(null);
      await qc.invalidateQueries({ queryKey: ["me"] });
      toast(saved.active ? "Saved — AI from photo is on" : "Saved");
    } catch (e) {
      toast(errorText(e), "err");
      setToggleKey((k) => k + 1);
      await refetch();
    } finally {
      setSaving(false);
    }
  };
  const runTest = async () => {
    setTesting(true);
    setTest(null);
    try {
      setTest(await post<VisionTestResult>("/api/settings/vision/test", form));
    } catch (e) {
      toast(errorText(e), "err");
    } finally {
      setTesting(false);
    }
  };

  return (
    <Section title="AI from photo" id="ai-from-photo">
      <div className="muted small">
        On Add Item, take a photo and a vision model fills in the name, category, notes and tags for you to check. Use a cloud provider with an API key, or a model running on your own network. Only admins can use it, since every photo is billed to this account.
      </div>
      {data.source === "env" && !draft && (
        <div className="muted small">Currently set by the <code>VISION_*</code> environment variables. Saving here takes over from them.</div>
      )}
      <Toggle key={toggleKey} label="Use AI from photo" checked={form.enabled} onChange={(v) => (draft ? edit({ enabled: v }) : save({ ...form, enabled: v }))} />
      <label className="field">
        Provider
        <select className="input" value={form.provider} onChange={(e) => edit(applyPreset(form, e.target.value, data.presets))}>
          {data.presets.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
        </select>
      </label>
      <label className="field">
        Base URL
        <input className="input" type="url" inputMode="url" autoComplete="off" spellCheck={false} placeholder="https://…/v1" value={form.base_url} onChange={(e) => edit({ base_url: e.target.value })} />
      </label>
      {form.base_url.trim() && !isLocal(form, preset) && (
        <div className="muted small">
          Photos you detect are sent to {providerName(form, preset)} to be identified. To keep them on your own network, use Ollama or LM Studio.
        </div>
      )}
      {preset?.local && (
        <div className="muted small">
          The model server must be reachable from the Kapaat server container, not just from your laptop. <code>localhost</code> there is Kapaat itself: use <code>host.docker.internal</code> for a server on the Docker host, or its LAN IP.
        </div>
      )}
      <label className="field">
        Model
        <input className="input" list="vision-models" autoComplete="off" spellCheck={false} placeholder="A vision-capable model, e.g. gpt-4o-mini" value={form.model} onChange={(e) => edit({ model: e.target.value })} />
        <datalist id="vision-models">{models.map((m) => <option key={m} value={m} />)}</datalist>
        {models.length > 0 && <span className="muted small">{models.length} models available on this server — start typing to pick one.</span>}
      </label>
      <label className="field">
        API key
        <div className="row nowrap">
          <input className="input grow" type="password" autoComplete="new-password" placeholder={keyPlaceholder(form, data, preset)} value={form.api_key} onChange={(e) => edit({ api_key: e.target.value, clear_key: false })} />
          {keyKept && <button type="button" className="btn sm ghost" onClick={() => edit({ api_key: "", clear_key: true })}>Remove key</button>}
        </div>
        {data.key_set && !keyKept && !form.api_key && <span className="muted small">The saved key will be removed when you save.</span>}
        {data.key_unreadable && !form.api_key && <span className="error small">The saved key can't be decrypted — SECRET_KEY has changed. Enter the key again.</span>}
        <span className="muted small">Stored encrypted on the server and never shown again.</span>
      </label>
      <div className="row">
        <button className="btn sm primary" disabled={saving || !draft} onClick={() => save(form)}>{saving ? "Saving…" : "Save"}</button>
        <button className="btn sm" disabled={testing || !form.base_url.trim() || !form.model.trim()} onClick={runTest}>{testing ? "Testing…" : "Test connection"}</button>
        {draft && <button className="btn sm ghost" onClick={() => { setDraft(null); setTest(null); }}>Cancel</button>}
      </div>
      {testing && <div className="muted small">Sending a sample photo to {form.model}… local models can take up to a minute.</div>}
      {test?.ok && (
        <div className="stack small" role="status">
          <strong>✓ It works — {test.model} answered in {(test.elapsed_ms / 1000).toFixed(1)} s</strong>
          <div>
            <span className="muted">Sample photo detected as</span> <strong>{test.result.name}</strong>
            {test.result.category && <span className="muted"> · {test.result.category}</span>}
          </div>
          {test.result.tags.length > 0 && <div className="row">{test.result.tags.map((t) => <span key={t} className="tag">{t}</span>)}</div>}
          {(test.result.manufacturer || test.result.model) && <div className="muted">{[test.result.manufacturer, test.result.model].filter(Boolean).join(" ")}</div>}
          {draft && <div className="muted">Save to start using it.</div>}
        </div>
      )}
      {test && !test.ok && (
        <div className="stack small" role="alert">
          <div className="error">✗ {test.status ? `HTTP ${test.status}: ` : ""}{test.message}</div>
          {test.hint && <div>{test.hint}</div>}
        </div>
      )}
      <div className="small muted">{data.active ? `On · ${data.model}` : "Off"}</div>
    </Section>
  );
}

function Passkeys() {
  const toast = useToast();
  const { data = [], refetch } = useQuery({ queryKey: ["passkeys"], queryFn: () => get<{ id: number; name: string; created_at: string }[]>("/api/auth/passkeys") });
  const add = async () => {
    try {
      await registerPasskey(navigator.platform ? `Passkey (${navigator.platform})` : "Passkey");
      await refetch();
      toast("Passkey added");
    } catch (e) {
      toast(errorText(e), "err");
    }
  };
  return (
    <Section title="Passkeys" action={passkeysSupported() && <button className="btn sm" onClick={add}><Icon name="key" size={16} /> Add</button>}>
      {data.length === 0 && <div className="muted small">Add a passkey to sign in with Face ID, Touch ID, or your device PIN instead of an email code.</div>}
      {data.map((p) => (
        <div key={p.id} className="row nowrap">
          <span className="grow">{p.name} <span className="muted small">· {fmtDate(p.created_at)}</span></span>
          <button className="iconbtn" aria-label={`Remove ${p.name}`} onClick={() => del(`/api/auth/passkeys/${p.id}`).then(() => refetch())}>
            <Icon name="trash" size={18} />
          </button>
        </div>
      ))}
    </Section>
  );
}

function Tokens() {
  const toast = useToast();
  const { data = [], refetch } = useQuery({ queryKey: ["tokens"], queryFn: () => get<ApiToken[]>("/api/tokens") });
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [scope, setScope] = useState<"read" | "write">("read");
  const [created, setCreated] = useState<string | null>(null);
  const create = async () => {
    try {
      const t = await post<ApiToken>("/api/tokens", { name, scope });
      setCreated(t.token ?? null);
      setName("");
      await refetch();
    } catch (e) {
      toast(errorText(e), "err");
    }
  };
  return (
    <Section title="API tokens" action={<button className="btn sm" onClick={() => setCreating(true)}><Icon name="plus" size={16} /> New</button>}>
      {data.length === 0 && <div className="muted small">Tokens let scripts and home-automation tools use the Kapaat API.</div>}
      {data.map((t) => (
        <div key={t.id} className="row nowrap">
          <span className="grow">{t.name} <span className="muted small">· {t.scope} · {t.last_used_at ? `used ${fmtDate(t.last_used_at)}` : "never used"}</span></span>
          <button className="iconbtn" aria-label={`Revoke ${t.name}`} onClick={() => del(`/api/tokens/${t.id}`).then(() => refetch())}>
            <Icon name="trash" size={18} />
          </button>
        </div>
      ))}
      {creating && (
        <Sheet title="New API token" onClose={() => { setCreating(false); setCreated(null); }}>
          {created ? (
            <>
              <p className="small" style={{ margin: 0 }}>Copy this token now — it won't be shown again.</p>
              <code className="input mono" style={{ overflowWrap: "anywhere", userSelect: "all" }}>{created}</code>
              <button className="btn primary" onClick={() => navigator.clipboard?.writeText(created).then(() => toast("Copied"), () => undefined)}>Copy</button>
            </>
          ) : (
            <>
              <label className="field">Name<input className="input" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder="e.g. Home Assistant" /></label>
              <div className="segmented">
                <button className={scope === "read" ? "on" : ""} onClick={() => setScope("read")}>Read only</button>
                <button className={scope === "write" ? "on" : ""} onClick={() => setScope("write")}>Read &amp; write</button>
              </div>
              <button className="btn primary" disabled={!name.trim()} onClick={create}>Create token</button>
            </>
          )}
        </Sheet>
      )}
    </Section>
  );
}

function Users({ me }: { me: User }) {
  const toast = useToast();
  const { data = [], refetch } = useQuery({ queryKey: ["users"], queryFn: () => get<User[]>("/api/users") });
  const [email, setEmail] = useState("");
  const invite = async () => {
    try {
      await post("/api/users", { email, role: "member" });
      setEmail("");
      await refetch();
      toast("Invited. They can sign in with their email now.");
    } catch (e) {
      toast(errorText(e), "err");
    }
  };
  const update = (u: User, body: Partial<User>) =>
    patch(`/api/users/${u.id}`, body).then(() => refetch(), (e) => toast(errorText(e), "err"));
  return (
    <Section title="People">
      {data.map((u) => (
        <div key={u.id} className="row nowrap">
          <Icon name="users" size={18} />
          <span className="grow ellipsis" style={{ opacity: u.active ? 1 : 0.5 }}>
            {u.name || u.email} <span className="muted small">{u.email}</span>
          </span>
          <select className="chip" value={u.role} disabled={u.id === me.id} onChange={(e) => update(u, { role: e.target.value as User["role"] })} aria-label={`Role for ${u.email}`}>
            <option value="member">Member</option>
            <option value="admin">Admin</option>
          </select>
          {u.id !== me.id && (
            <button className="btn sm ghost" onClick={() => update(u, { active: !u.active })}>{u.active ? "Disable" : "Enable"}</button>
          )}
        </div>
      ))}
      <form className="row nowrap" onSubmit={(e) => { e.preventDefault(); invite(); }}>
        <input className="input" type="email" placeholder="Invite by email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <button className="btn">Invite</button>
      </form>
    </Section>
  );
}

function Webhook() {
  const toast = useToast();
  const { data, refetch } = useQuery({ queryKey: ["webhook"], queryFn: () => get<WebhookStatus>("/api/settings/webhook") });
  const [url, setUrl] = useState<string | null>(null);
  if (!data) return null;
  const value = url ?? data.url;
  const save = (body: object) =>
    put<WebhookStatus>("/api/settings/webhook", { url: value, enabled: data.enabled, ...body })
      .then(() => refetch())
      .then(() => toast("Saved"))
      .catch((e) => toast(errorText(e), "err"));
  const action = (path: string, ok: (r: Record<string, unknown>) => string) =>
    post<Record<string, unknown>>(path)
      .then((r) => { toast(ok(r), r.ok === false ? "err" : "ok"); return refetch(); })
      .catch((e) => toast(errorText(e), "err"));
  return (
    <Section title="Google Sheets / webhook">
      <p className="muted small" style={{ margin: 0 }}>
        Kapaat can POST every change to a URL — a Google Apps Script that writes to a sheet, n8n, Home Assistant, or anything else.
        See <a href="https://github.com/nomi25home/kapaat/blob/main/docs/sheets-webhook.md" target="_blank" rel="noreferrer">the Sheets setup guide</a>.
      </p>
      <label className="field">
        URL
        <input className="input" type="url" placeholder="https://script.google.com/macros/s/…/exec?key=…" value={value} onChange={(e) => setUrl(e.target.value)} />
      </label>
      {data.secret && (
        <label className="field">
          Signing secret (X-Kapaat-Signature)
          <code className="input mono small" style={{ overflowWrap: "anywhere", userSelect: "all" }}>{data.secret}</code>
        </label>
      )}
      <div className="row">
        <button className="btn sm" onClick={() => save({})}>Save URL</button>
        <button className={`btn sm ${data.enabled ? "" : "primary"}`} disabled={!value} onClick={() => save({ enabled: !data.enabled })}>
          {data.enabled ? "Turn off" : "Turn on"}
        </button>
        <button className="btn sm" disabled={!value} onClick={() => action("/api/settings/webhook/test", (r) => (r.ok ? "Test delivered" : `Test failed: ${r.error || r.status}`))}>Send test</button>
        <button className="btn sm" disabled={!data.enabled} onClick={() => action("/api/settings/webhook/snapshot", (r) => `Queued snapshot of ${r.items} items`)}>Send full snapshot</button>
        <button className="btn sm ghost" onClick={() => save({ regenerate_secret: true })}>New secret</button>
      </div>
      <div className="small muted">
        {data.enabled ? "On" : "Off"} · {data.pending} waiting
        {data.last_error && ` · last error: ${data.last_error}`}
      </div>
      {data.failed.length > 0 && (
        <div className="stack small">
          <div className="error">{data.failed.length} event(s) gave up after repeated failures.</div>
          <button className="btn sm" onClick={() => action("/api/settings/webhook/retry", (r) => `Retrying ${r.requeued}`)}>Retry them</button>
        </div>
      )}
    </Section>
  );
}

const FIELD_TYPES: { value: FieldType; label: string }[] = [
  { value: "text", label: "Text" },
  { value: "number", label: "Number" },
  { value: "date", label: "Date" },
  { value: "yes_no", label: "Yes / no" },
  { value: "link", label: "Link" },
];

function CustomFields() {
  const toast = useToast();
  const qc = useQueryClient();
  const { data: fields = [] } = useFields();
  const [name, setName] = useState("");
  const [type, setType] = useState<FieldType>("text");
  const [renaming, setRenaming] = useState<FieldDef | null>(null);
  const [newName, setNewName] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["fields"] });
  const run = (p: Promise<unknown>, ok?: string) =>
    p.then(refresh).then(() => ok && toast(ok), (e) => toast(errorText(e), "err"));
  const active = fields.filter((f) => !f.archived);
  const archived = fields.filter((f) => f.archived);
  const move = (f: FieldDef, dir: -1 | 1) => {
    const i = active.indexOf(f);
    const other = active[i + dir];
    if (!other) return;
    run(Promise.all([patch(`/api/fields/${f.id}`, { position: other.position }), patch(`/api/fields/${other.id}`, { position: f.position })]));
  };
  return (
    <Section title="Custom fields">
      <div className="muted small">Extra details everyone can fill in on items, e.g. "Voltage" or "Manual link". They appear under More details.</div>
      {active.map((f, i) => (
        <div key={f.id} className="row nowrap">
          <span className="grow ellipsis">
            {f.name} <span className="muted small">· {FIELD_TYPES.find((t) => t.value === f.type)?.label}</span>
          </span>
          <button className="iconbtn" aria-label={`Move ${f.name} up`} disabled={i === 0} onClick={() => move(f, -1)}>↑</button>
          <button className="iconbtn" aria-label={`Move ${f.name} down`} disabled={i === active.length - 1} onClick={() => move(f, 1)}>↓</button>
          <button className="iconbtn" aria-label={`Rename ${f.name}`} onClick={() => { setRenaming(f); setNewName(f.name); }}>
            <Icon name="edit" size={18} />
          </button>
          <button className="btn sm ghost" onClick={() => run(patch(`/api/fields/${f.id}`, { archived: true }), `${f.name} archived`)}>Archive</button>
        </div>
      ))}
      {archived.length > 0 && (
        <div className="muted small">
          Archived (values kept, hidden from forms):{" "}
          {archived.map((f) => (
            <button key={f.id} className="btn sm ghost" onClick={() => run(patch(`/api/fields/${f.id}`, { archived: false }), `${f.name} restored`)}>
              {f.name} — restore
            </button>
          ))}
        </div>
      )}
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          run(post("/api/fields", { name, type }), "Field added").then(() => setName(""));
        }}
      >
        <input className="input grow" placeholder="New field name" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} required aria-label="New field name" />
        <select className="input" style={{ width: "auto" }} value={type} onChange={(e) => setType(e.target.value as FieldType)} aria-label="Field type">
          {FIELD_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
        </select>
        <button className="btn">Add</button>
      </form>
      {renaming && (
        <Sheet title={`Rename ${renaming.name}`} onClose={() => setRenaming(null)}>
          <input className="input" value={newName} maxLength={60} onChange={(e) => setNewName(e.target.value)} aria-label="Field name" autoFocus />
          <button
            className="btn primary"
            disabled={!newName.trim()}
            onClick={() => run(patch(`/api/fields/${renaming.id}`, { name: newName }), "Renamed").then(() => setRenaming(null))}
          >
            Save
          </button>
        </Sheet>
      )}
    </Section>
  );
}
