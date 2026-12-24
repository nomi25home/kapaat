import type { VisionPreset, VisionSettings } from "../api/types";

/** The AI-from-photo settings form. `api_key` is only what the admin typed: the saved key never reaches the browser. */
export interface VisionDraft {
  provider: string;
  base_url: string;
  model: string;
  api_key: string;
  clear_key: boolean;
  enabled: boolean;
}

export function draftFrom(s: VisionSettings): VisionDraft {
  return { provider: s.provider, base_url: s.base_url, model: s.model, api_key: "", clear_key: false, enabled: s.enabled };
}

/** Choosing a preset fills in its base URL and default model; "Custom" clears them for manual entry. */
export function applyPreset(draft: VisionDraft, id: string, presets: VisionPreset[]): VisionDraft {
  const p = presets.find((x) => x.id === id);
  if (!p) return draft;
  return { ...draft, provider: id, base_url: p.base_url, model: p.model };
}

function origin(url: string): string {
  try {
    const u = new URL(url.trim());
    return `${u.protocol}//${u.host.toLowerCase()}`;
  } catch {
    return url.trim();
  }
}

/** Whether the saved key will still be used for this draft (the server drops it when the address changes). */
export function keepsSavedKey(draft: VisionDraft, saved: VisionSettings): boolean {
  return saved.key_set && !draft.clear_key && origin(draft.base_url) === origin(saved.base_url);
}

export function keyPlaceholder(draft: VisionDraft, saved: VisionSettings, preset?: VisionPreset): string {
  if (keepsSavedKey(draft, saved)) return `Key set${saved.key_hint ? ` (${saved.key_hint})` : ""} — leave blank to keep`;
  if (preset?.key_required) return "Required";
  if (preset?.local) return "Optional for local models";
  return "Optional";
}

/** Whether there's enough to ask the server for its model list. */
export function canListModels(draft: VisionDraft, saved: VisionSettings, preset?: VisionPreset): boolean {
  if (!/^https?:\/\/\S+/.test(draft.base_url.trim())) return false;
  return !preset?.key_required || !!draft.api_key.trim() || keepsSavedKey(draft, saved);
}

/** Whether photos stay on the user's own network: a local preset, or a loopback / LAN / bare-name address. */
export function isLocal(draft: VisionDraft, preset?: VisionPreset): boolean {
  if (preset?.local) return true;
  let host = "";
  try {
    host = new URL(draft.base_url.trim()).hostname.toLowerCase().replace(/^\[|\]$/g, "");
  } catch {
    return false;
  }
  if (!host) return false;
  if (["localhost", "0.0.0.0", "::1", "host.docker.internal"].includes(host)) return true;
  if (/\.(local|lan|home|internal)$/.test(host)) return true;
  if (/^(127|10)\.\d+\.\d+\.\d+$/.test(host) || /^192\.168\.\d+\.\d+$/.test(host)) return true;
  if (/^172\.(1[6-9]|2\d|3[01])\.\d+\.\d+$/.test(host)) return true;
  if (/^f[cd][0-9a-f]{2}:/.test(host)) return true;
  return !host.includes(".") && !host.includes(":"); // a bare name like "ollama": another container
}

/** Who receives the photos: the preset's name, or the host of a custom address. */
export function providerName(draft: VisionDraft, preset?: VisionPreset): string {
  if (preset && preset.id !== "custom") return preset.label;
  try {
    return new URL(draft.base_url.trim()).hostname || "this provider";
  } catch {
    return "this provider";
  }
}
