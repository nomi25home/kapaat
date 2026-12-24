export type Role = "admin" | "member";

export interface User {
  id: number;
  email: string;
  name: string;
  role: Role;
  active: boolean;
  created_at: string;
  last_login_at: string | null;
  wants_warranty: boolean;
  notify_overdue: boolean;
}

export interface Features {
  oidc: boolean;
  oidc_name: string;
  passkeys: boolean;
  currency: string;
  warranty_days: number;
  version: string;
  vision: boolean;
  vision_local: boolean;
}

export interface Me {
  user: User;
  csrf: string;
  features: Features;
}

export interface Location {
  room_id: number | null;
  room: string | null;
  zone_id: number | null;
  zone: string | null;
}

export interface Zone {
  id: number;
  room_id: number;
  name: string;
  bin_count: number;
}

export interface Room {
  id: number;
  name: string;
  notes: string;
  zones: Zone[];
}

export type Status = "active" | "retired";

export interface Bin {
  id: number;
  code: string;
  name: string;
  color: string;
  notes: string;
  photo: string | null;
  status: Status;
  created_at: string;
  retired_at: string | null;
  retire_reason: string;
  location: Location;
  item_count: number;
}

export interface Tag {
  id: number;
  name: string;
  color: string;
  item_count?: number;
}

export interface Checkout {
  id: number;
  item_id: number;
  user: string | null;
  out_at: string;
  due_at: string | null;
  in_at: string | null;
  note: string;
}

export interface Item {
  id: number;
  name: string;
  category: string;
  qty: number;
  notes: string;
  photo: string | null;
  status: Status;
  created_at: string;
  updated_at: string;
  retired_at: string | null;
  retire_reason: string;
  bin: { id: number; code: string; name: string; color: string } | null;
  location: Location;
  tags: Tag[];
  checkout: Checkout | null;
  purchase_price: number | null;
  purchase_date: string | null;
  vendor: string;
  manufacturer: string;
  model: string;
  serial: string;
  warranty_expires: string | null;
  insured: boolean;
  sold_price: number | null;
  sold_to: string;
  value: number | null;
  custom_fields: Record<string, CustomValue>;
}

export type CustomValue = string | number | boolean;
export type FieldType = "text" | "number" | "date" | "yes_no" | "link";

export interface FieldDef {
  id: number;
  name: string;
  type: FieldType;
  position: number;
  archived: boolean;
}

export interface Attachment {
  id: number;
  item_id: number;
  kind: "photo" | "document";
  original_name: string;
  mime: string;
  size: number;
  created_at: string;
  is_cover: boolean;
  url: string;
}

/** Optional value/warranty fields as sent to the API; prices are strings to avoid float rounding. */
export interface ItemDetailsInput {
  purchase_price: string | null;
  purchase_date: string | null;
  vendor: string;
  manufacturer: string;
  model: string;
  serial: string;
  warranty_expires: string | null;
  insured: boolean;
}

export interface ValueStats {
  currency: string;
  total: number;
  items: number;
  priced_items: number;
  unpriced_items: number;
  insured_total: number;
}

export interface HistoryEvent {
  id: number;
  at: string;
  user: string | null;
  entity: string;
  entity_id: number;
  action: string;
  payload: Record<string, unknown>;
}

export interface LabelPreset {
  id: string;
  name: string;
  description: string;
  label_w: number;
  label_h: number;
  per_page: number;
  page: [number, number];
  crop_marks: boolean;
}

export interface ApiToken {
  id: number;
  name: string;
  scope: "read" | "write";
  created_at: string;
  last_used_at: string | null;
  token?: string;
}

export interface WebhookStatus {
  url: string;
  enabled: boolean;
  secret: string;
  pending: number;
  last_error: string;
  failed: { id: number; event: string; at: string; error: string }[];
}

export interface ReminderSettings {
  enabled: boolean;
  warranty_days: number;
  hour: number;
  tz: string;
  last_run?: string;
  last_result?: { emails: number; webhook_events: number; warranty: number; overdue: number; skipped: boolean };
}

export interface VisionPreset {
  id: string;
  label: string;
  base_url: string;
  model: string;
  key_required: boolean;
  local: boolean;
}

export interface VisionSettings {
  provider: string;
  base_url: string;
  model: string;
  enabled: boolean;
  active: boolean;
  source: "settings" | "env" | "none";
  key_set: boolean;
  key_hint: string;
  key_unreadable: boolean;
  local: boolean;
  presets: VisionPreset[];
}

export interface VisionDetection {
  name: string;
  category: string;
  notes: string;
  tags: string[];
  manufacturer: string;
  model: string;
}

export type VisionTestResult =
  | { ok: true; result: VisionDetection; elapsed_ms: number; model: string }
  | { ok: false; status: number | null; message: string; hint: string; elapsed_ms: number; model: string };
