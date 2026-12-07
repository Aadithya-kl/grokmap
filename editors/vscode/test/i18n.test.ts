import { strict as assert } from "node:assert";
import * as fs from "node:fs";
import * as path from "node:path";
import { test } from "node:test";
import { LANGUAGES, readStrings, resolveLanguage, setLanguage, tn, tr } from "../src/i18n";
import { hoverMarkdown, toSpans } from "../src/model";

// out/test/i18n.test.js -> the extension folder
const ROOT = path.join(__dirname, "..", "..");
const PH = /\{(\w+)\}/g;
const holders = (s: string) => new Set([...s.matchAll(PH)].map((m) => m[1]));

/** Every English string the panel, the extension and the hover translate. */
function englishKeys(): Set<string> {
  const keys = new Set<string>();
  const str = String.raw`"((?:[^"\\]|\\.)*)"`;
  for (const f of ["media/panel.js", "src/panel.ts", "src/extension.ts", "src/model.ts"]) {
    const s = fs.readFileSync(path.join(ROOT, f), "utf8");
    for (const m of s.matchAll(new RegExp(String.raw`\b(?:t|tr|tm)\(\s*` + str, "g"))) keys.add(JSON.parse(`"${m[1]}"`));
    for (const m of s.matchAll(new RegExp(String.raw`\btn\([^,]+,\s*` + str + String.raw`\s*,\s*` + str, "g")))
      keys.add(`${JSON.parse(`"${m[1]}"`)}|${JSON.parse(`"${m[2]}"`)}`);
    for (const block of s.matchAll(/(?:LABELS|EXPLAIN): Record<State, string> = \{([\s\S]*?)\};/g))
      for (const m of block[1].matchAll(new RegExp(":\\s*" + str, "g"))) keys.add(JSON.parse(`"${m[1]}"`));
  }
  return keys;
}

test("language follows VS Code unless the setting picks one", () => {
  assert.equal(resolveLanguage("auto", "ja"), "ja");
  assert.equal(resolveLanguage(undefined, "pt-br"), "pt-br");
  assert.equal(resolveLanguage("auto", "pt"), "pt-br");
  assert.equal(resolveLanguage("auto", "zh-hk"), "zh-tw");
  assert.equal(resolveLanguage("auto", "zh"), "zh-cn");
  assert.equal(resolveLanguage("auto", "es-419"), "es");
  assert.equal(resolveLanguage("auto", "it"), "it");
  assert.equal(resolveLanguage("auto", "sv"), "en");
  assert.equal(resolveLanguage("de", "ja"), "de");
});

test("every language translates every string, with the same placeholders and no markup", () => {
  const keys = englishKeys();
  assert.ok(keys.size > 250, `found only ${keys.size} strings`);
  for (const lang of LANGUAGES.filter((l) => l.id !== "en")) {
    const file = path.join(ROOT, "l10n", `${lang.id}.json`);
    const strings = readStrings(file);
    const missing = [...keys].filter((k) => !(k in strings));
    assert.deepEqual(missing, [], `${lang.id} is missing strings`);
    const stale = Object.keys(strings).filter((k) => !keys.has(k));
    assert.deepEqual(stale, [], `${lang.id} has strings the code no longer uses`);
    const rules = new Intl.PluralRules(lang.id);
    for (const [key, value] of Object.entries(strings)) {
      if (key.includes("|")) {
        const [one, other] = key.split("|");
        const allowed = new Set([...holders(one), ...holders(other), "n"]);
        assert.ok(value && typeof value === "object", `${lang.id}: "${key}" needs plural forms`);
        for (const cat of rules.resolvedOptions().pluralCategories.filter((c) => c !== "zero" && c !== "two")) {
          if (cat === "many" && !("many" in value) && "other" in value) continue; // falls back to other
          assert.ok(cat in value || "other" in value, `${lang.id}: "${key}" lacks "${cat}"`);
        }
        for (const form of Object.values(value)) {
          for (const h of holders(form!)) assert.ok(allowed.has(h), `${lang.id}: "${key}" has unknown {${h}}`);
          for (const h of holders(other)) if (h !== "n") assert.ok(holders(form!).has(h), `${lang.id}: "${key}" drops {${h}}`);
        }
      } else {
        assert.equal(typeof value, "string", `${lang.id}: "${key}"`);
        assert.deepEqual([...holders(value as string)].sort(), [...holders(key)].sort(), `${lang.id}: "${key}"`);
        assert.ok(!/[<>]/.test(value as string), `${lang.id}: "${key}" contains markup`);
      }
    }
  }
});

test("the manifest is translated for every language", () => {
  const en = Object.keys(JSON.parse(fs.readFileSync(path.join(ROOT, "package.nls.json"), "utf8")));
  for (const lang of LANGUAGES.filter((l) => l.id !== "en")) {
    const t = JSON.parse(fs.readFileSync(path.join(ROOT, `package.nls.${lang.id}.json`), "utf8"));
    assert.deepEqual(Object.keys(t).sort(), [...en].sort(), lang.id);
  }
});

test("translations fill placeholders and pick plural forms", () => {
  setLanguage("ru", ROOT);
  assert.equal(tn(1, "{n} line", "{n} lines"), "1 строка");
  assert.equal(tn(3, "{n} line", "{n} lines"), "3 строки");
  assert.equal(tn(5, "{n} line", "{n} lines"), "5 строк");
  assert.equal(tr("Quiz · {title}", { title: "x.py" }), "Тест · x.py");
  setLanguage("ja", ROOT);
  assert.equal(tn(1, "{n} file", "{n} files"), "1 ファイル");
  assert.equal(tr("A string nobody translated"), "A string nobody translated");
  setLanguage("en", ROOT);
  assert.equal(tn(1, "{n} line", "{n} lines"), "1 line");
  assert.equal(tn(1200, "{n} line", "{n} lines"), "1,200 lines");
});

test("a translated hover still escapes Markdown", () => {
  setLanguage("de", ROOT);
  const [span] = toSpans([{ line: 1, state: "unread", sha: "abc", agent: "claude", understood_by: [] }]);
  const md = hoverMarkdown(span, { abc: { author: "[x](https://evil.example)", date: "2026-01-01", summary: "y", agent: "claude" } }, "command:q", tr);
  assert.match(md, /Hat noch niemand geprüft/);
  assert.ok(!md.includes("[x](https://evil.example)"));
  assert.match(md, /\[Quiz mich dazu\]\(command:q\)/);
  setLanguage("en", ROOT);
});
