// Install Acorn 8.15.0 in .local/js-check to reproduce this lexical check.
// Acorn parses both files; changes to strings/template text are allowed, while
// executable tokens must remain identical. Two inherited rules deliberately
// remove the English-only plural suffix call after a translated file count.
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const acorn = require(path.resolve(__dirname, "../.local/js-check/node_modules/acorn"));
const [originalPath, localizedPath, dictionaryPath] = process.argv.slice(2);
const dictionary = JSON.parse(fs.readFileSync(dictionaryPath, "utf8"));
const filename = path.basename(originalPath);
let original = fs.readFileSync(originalPath, "utf8");
const localized = fs.readFileSync(localizedPath, "utf8");
const permittedSuffixes = new Set([" changed file${Wm(e.length)}", " changed file${Wm(n.length)}"]);
for (const rule of dictionary.rules) {
  if (rule.file === filename && permittedSuffixes.has(rule.source)) {
    assert.equal(rule.replacement, " 个更改的文件");
    original = original.split(rule.source).join(" changed file");
  }
}
function tokens(source) {
  const result = [];
  acorn.parse(source, {
    ecmaVersion: "latest", sourceType: "script",
    onToken(token) {
      const label = token.type.label;
      result.push([label, ["string", "template", "invalidTemplate"].includes(label) ? null : token.value]);
    },
  });
  return result;
}
const before = tokens(original);
const after = tokens(localized);
assert.deepEqual(after, before, "Executable tokens changed outside approved English plural suffixes");
console.log(`${path.basename(dictionaryPath)} ${filename}: ${before.length} tokens, only string/template text changed`);
