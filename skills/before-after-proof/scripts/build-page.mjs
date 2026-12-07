// usage: node build-page.mjs <out root> [--title <text>]
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs, readJson, exists, stepKeys, walkTexts } from './lib.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const args = parseArgs(process.argv.slice(2));
const root = args._[0] && path.resolve(args._[0]);
if (!root || !exists(path.join(root, 'run-summary.json'))) {
  console.error('usage: node build-page.mjs <out root containing run-summary.json> [--title <text>]');
  process.exit(2);
}
const summary = readJson(path.join(root, 'run-summary.json'));
const rel = p => path.relative(root, p).split(path.sep).join('/');
const readIf = f => { try { return exists(f) ? readJson(f) : null; } catch { return null; } };

const manifest = summary.manifest ? readIf(summary.manifest) : null;
const manifestPkgs = new Map((manifest?.packages ?? []).map(p => [p.id, p]));
const entries = new Map();
for (const p of manifest?.packages ?? []) for (const w of p.walks ?? []) {
  const spec = typeof w === 'string' ? { walk: w } : w;
  const cur = readIf(path.resolve(path.dirname(summary.manifest), spec.walk));
  if (cur?.id) entries.set(`${p.id}/${cur.id}`, { spec, cur });
}

function currentTexts(key, recorded) {
  const e = entries.get(key);
  if (e) return walkTexts(e.spec, e.cur);
  const file = recorded?.file ? readIf(recorded.file) : null;
  const kept = Object.fromEntries((recorded?.overrides ?? []).map(k => [k, recorded[k]]));
  return walkTexts(kept, file ?? recorded);
}

function sideData(dir) {
  const steps = readIf(path.join(dir, 'steps.json'));
  if (!steps) return null;
  const checks = readIf(path.join(dir, 'checks.json'));
  return {
    label: steps.label,
    reusedFrom: steps.reusedFrom ? rel(steps.reusedFrom) : null,
    base: steps.base,
    dry: steps.dry,
    playwright: steps.playwright ? `${steps.playwright.playwright} / chromium ${steps.playwright.browser}` : null,
    ok: checks?.ok ?? false,
    error: checks?.error ?? null,
    passed: checks?.passed ?? 0,
    total: checks?.total ?? 0,
    checks: (checks?.checks ?? []).map(c => ({
      ok: c.ok,
      text: `${c.step >= 0 ? `${c.step + 1}.` : 'setup'} ${c.label}${c.op === c.kind ? '' : ` ${c.op} ${JSON.stringify(c.expected)}`}${c.ok ? '' : ` -> ${JSON.stringify(c.actual)}`}`,
    })),
    steps: steps.steps.map(s => ({ key: s.key, caption: s.caption, skipped: s.skipped ?? null, shot: s.shot ? rel(path.join(dir, s.shot)) : null })),
  };
}

const walks = summary.walks.map(w => {
  const dir = path.join(root, w.pkg, w.walk);
  const before = w.afterOnly ? null : sideData(path.join(dir, 'before'));
  const after = sideData(path.join(dir, 'after'));
  const walkInfo = readIf(path.join(dir, 'after', 'steps.json'))?.walk ?? readIf(path.join(dir, 'before', 'steps.json'))?.walk ?? { id: w.walk, title: w.walk, description: '' };
  const timeline = w.render?.timeline ? readIf(path.join(root, w.render.timeline)) : null;
  const keys = timeline ? timeline.steps.map(s => s.key) : stepKeys(walkInfo.steps ?? []);
  const captions = Object.fromEntries((walkInfo.steps ?? []).map(s => [s.key, s.caption]));
  const find = (side, k) => side?.steps.find(s => s.key === k) ?? null;
  const texts = currentTexts(`${w.pkg}/${w.walk}`, walkInfo);
  return {
    pkg: w.pkg,
    id: w.walk,
    title: walkInfo.title ?? w.walk,
    description: walkInfo.description ?? '',
    goal: texts.goal,
    changes: Array.isArray(texts.changes) ? texts.changes : [],
    afterOnly: !!w.afterOnly,
    video: w.render?.code === 0 ? w.render.video : null,
    renderNote: w.render?.code === 0 ? null : w.render?.error ?? w.render?.skipped ?? 'not rendered',
    before, after,
    pairs: keys.map((k, i) => ({
      key: k,
      caption: captions[k] ?? timeline?.steps[i]?.caption ?? k,
      t: timeline?.steps[i]?.t ?? null,
      fast: !!(timeline?.steps[i]?.before?.fast || timeline?.steps[i]?.after?.fast),
      before: find(before, k),
      after: find(after, k),
    })),
  };
});

const data = {
  title: args.title ?? summary.title ?? 'Before and after',
  finishedAt: summary.finishedAt,
  dry: summary.dry,
  storageKey: `before-after-proof:${root}`,
  packages: summary.packages.filter(p => walks.some(w => w.pkg === p.id)).map(p => {
    const ws = walks.filter(w => w.pkg === p.id);
    const labels = s => [...new Set(ws.map(w => w[s]?.label).filter(Boolean))].join(', ') || p[s]?.label || '-';
    const goal = manifestPkgs.get(p.id)?.goal ?? p.goal ?? '';
    return { ...p, goal, before: { ...p.before, label: labels('before') }, after: { ...p.after, label: labels('after') }, walks: ws };
  }),
};

const template = fs.readFileSync(path.join(HERE, 'review-page.template.html'), 'utf8');
const json = JSON.stringify(data).replace(/</g, '\\u003c');
const html = template.replace('{{TITLE}}', data.title.replace(/[&<>"]/g, c => `&#${c.charCodeAt(0)};`)).replace('/*DATA*/null', () => json);
fs.writeFileSync(path.join(root, 'index.html'), html);
console.log(`page ${path.join(root, 'index.html')} (${walks.length} walks in ${data.packages.length} packages)`);
