// Translations for the panel, its messages and the gutter hover.
//
// The English text is the key. Each language is one file, l10n/<id>.json, mapping English
// text to the translation. A plural has the key "one|other" and an object value with the
// CLDR categories the language uses: {"one": "...", "few": "...", "many": "...", "other": "..."}.
// Missing keys fall back to English, so a partial translation never breaks anything.
import * as fs from "node:fs";
import * as path from "node:path";

export type Translation = string | Partial<Record<Intl.LDMLPluralRule, string>>;
export type Strings = Record<string, Translation>;

/** Languages with a translation, by VS Code language id. `english` names it for AI prompts. */
export const LANGUAGES: { id: string; name: string; english: string }[] = [
  { id: "en", name: "English", english: "English" },
  { id: "zh-cn", name: "简体中文", english: "Simplified Chinese" },
  { id: "zh-tw", name: "繁體中文", english: "Traditional Chinese" },
  { id: "ja", name: "日本語", english: "Japanese" },
  { id: "ko", name: "한국어", english: "Korean" },
  { id: "es", name: "Español", english: "Spanish" },
  { id: "pt-br", name: "Português (Brasil)", english: "Brazilian Portuguese" },
  { id: "de", name: "Deutsch", english: "German" },
  { id: "fr", name: "Français", english: "French" },
  { id: "ru", name: "Русский", english: "Russian" },
  { id: "hi", name: "हिन्दी", english: "Hindi" },
  { id: "ta", name: "தமிழ்", english: "Tamil" },
  { id: "vi", name: "Tiếng Việt", english: "Vietnamese" },
  { id: "tr", name: "Türkçe", english: "Turkish" },
  { id: "pl", name: "Polski", english: "Polish" },
  { id: "nl", name: "Nederlands", english: "Dutch" },
  { id: "it", name: "Italiano", english: "Italian" },
];

/** Pick a supported language for a setting value ("auto" or an id) and VS Code's display language. */
export function resolveLanguage(setting: string | undefined, display: string | undefined): string {
  const ids = LANGUAGES.map((l) => l.id);
  const want = (setting && setting !== "auto" ? setting : display || "en").toLowerCase();
  if (ids.includes(want)) return want;
  const base = want.split(/[-_]/)[0];
  if (base === "zh") return /tw|hk|mo|hant/.test(want) ? "zh-tw" : "zh-cn";
  if (base === "pt") return "pt-br";
  return ids.find((id) => id.split("-")[0] === base) ?? "en";
}

let current = "en";
let strings: Strings = {};
let rules = new Intl.PluralRules("en");

/** Load a language's strings from the extension folder. Unknown or broken files mean English. */
export function setLanguage(id: string, extensionPath: string): void {
  current = LANGUAGES.some((l) => l.id === id) ? id : "en";
  strings = current === "en" ? {} : readStrings(path.join(extensionPath, "l10n", `${current}.json`));
  try {
    rules = new Intl.PluralRules(current);
  } catch {
    rules = new Intl.PluralRules("en");
  }
}

export function readStrings(file: string): Strings {
  try {
    const data = JSON.parse(fs.readFileSync(file, "utf8")) as unknown;
    return data && typeof data === "object" && !Array.isArray(data) ? (data as Strings) : {};
  } catch {
    return {};
  }
}

export function language(): string {
  return current;
}

export function languageStrings(): Strings {
  return strings;
}

/** English name of the current language, for asking an AI to answer in it. */
export function languageForAI(): string | undefined {
  return current === "en" ? undefined : LANGUAGES.find((l) => l.id === current)?.english;
}

function fill(text: string, vars: Record<string, string | number> = {}): string {
  return text.replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m));
}

/** Translate plain text (no HTML) and fill {placeholders}. */
export function tr(en: string, vars?: Record<string, string | number>): string {
  const t = strings[en];
  return fill(typeof t === "string" && t ? t : en, vars);
}

/** Translate a count: tn(3, "{n} line", "{n} lines"). */
export function tn(n: number, one: string, other: string, vars: Record<string, string | number> = {}): string {
  const t = strings[`${one}|${other}`];
  const all = { n: n.toLocaleString(current), ...vars };
  if (t && typeof t === "object") {
    const pick = t[rules.select(n)] ?? t.other;
    if (pick) return fill(pick, all);
  }
  return fill(n === 1 ? one : other, all);
}
