import { describe, expect, it } from "vitest";
import type { VisionPreset, VisionSettings } from "../api/types";
import { applyPreset, canListModels, draftFrom, isLocal, keepsSavedKey, keyPlaceholder, providerName } from "./vision";

const presets: VisionPreset[] = [
  { id: "openai", label: "OpenAI", base_url: "https://api.openai.com/v1", model: "gpt-4o-mini", key_required: true, local: false },
  { id: "ollama", label: "Ollama", base_url: "http://host.docker.internal:11434/v1", model: "qwen2.5vl:7b", key_required: false, local: true },
  { id: "custom", label: "Custom", base_url: "", model: "", key_required: false, local: false },
];

const saved: VisionSettings = {
  provider: "openai",
  base_url: "https://api.openai.com/v1",
  model: "gpt-4o",
  enabled: true,
  active: true,
  source: "settings",
  key_set: true,
  key_hint: "…1234",
  key_unreadable: false,
  local: false,
  presets,
};

describe("applyPreset", () => {
  it("fills in the preset's base URL and model", () => {
    const d = applyPreset(draftFrom({ ...saved, provider: "custom", base_url: "", model: "" }), "ollama", presets);
    expect(d).toMatchObject({ provider: "ollama", base_url: "http://host.docker.internal:11434/v1", model: "qwen2.5vl:7b" });
  });

  it("clears both for Custom, and keeps the rest of the form", () => {
    const d = applyPreset({ ...draftFrom(saved), api_key: "typed" }, "custom", presets);
    expect(d).toMatchObject({ provider: "custom", base_url: "", model: "", api_key: "typed", enabled: true });
  });

  it("ignores an unknown preset", () => {
    const d = draftFrom(saved);
    expect(applyPreset(d, "nope", presets)).toBe(d);
  });
});

describe("the saved key", () => {
  it("is kept while the server stays the same", () => {
    expect(keepsSavedKey({ ...draftFrom(saved), base_url: "https://API.openai.com/v1/" }, saved)).toBe(true);
    expect(keyPlaceholder(draftFrom(saved), saved, presets[0])).toBe("Key set (…1234) — leave blank to keep");
  });

  it("is dropped for another server or after Remove key", () => {
    expect(keepsSavedKey({ ...draftFrom(saved), base_url: "https://openrouter.ai/api/v1" }, saved)).toBe(false);
    expect(keepsSavedKey({ ...draftFrom(saved), clear_key: true }, saved)).toBe(false);
  });

  it("shows whether a key is needed", () => {
    const none = { ...saved, key_set: false, key_hint: "" };
    expect(keyPlaceholder(draftFrom(none), none, presets[0])).toBe("Required");
    expect(keyPlaceholder(draftFrom(none), none, presets[1])).toBe("Optional for local models");
  });
});

describe("canListModels", () => {
  const none = { ...saved, key_set: false, key_hint: "" };
  it("needs a URL, and a key for cloud presets", () => {
    expect(canListModels({ ...draftFrom(none), base_url: "" }, none, presets[0])).toBe(false);
    expect(canListModels(draftFrom(none), none, presets[0])).toBe(false);
    expect(canListModels({ ...draftFrom(none), api_key: "sk-x" }, none, presets[0])).toBe(true);
    expect(canListModels(draftFrom(saved), saved, presets[0])).toBe(true);
    expect(canListModels(applyPreset(draftFrom(none), "ollama", presets), none, presets[1])).toBe(true);
  });
});

describe("isLocal", () => {
  const at = (base_url: string) => ({ ...draftFrom(saved), provider: "custom", base_url });
  it("knows when photos stay on your network", () => {
    for (const u of ["http://localhost:11434/v1", "http://192.168.1.20:1234/v1", "http://10.0.0.5/v1", "http://172.20.0.3/v1", "http://ollama:11434/v1", "http://nas.local/v1", "http://host.docker.internal:11434/v1"]) {
      expect(isLocal(at(u)), u).toBe(true);
    }
  });
  it("treats public hosts as cloud", () => {
    for (const u of ["https://api.openai.com/v1", "https://openrouter.ai/api/v1", "http://172.32.0.1/v1", "", "not a url"]) {
      expect(isLocal(at(u)), u).toBe(false);
    }
  });
  it("trusts a local preset", () => {
    expect(isLocal(applyPreset(draftFrom(saved), "ollama", presets), presets[1])).toBe(true);
  });
});

describe("providerName", () => {
  it("names the preset, the custom host, or falls back on half-typed input", () => {
    expect(providerName(draftFrom(saved), presets[0])).toBe("OpenAI");
    expect(providerName({ ...draftFrom(saved), base_url: "https://llm.example.com/v1" }, presets[2])).toBe("llm.example.com");
    expect(providerName({ ...draftFrom(saved), base_url: "http://" }, presets[2])).toBe("this provider");
  });
});
