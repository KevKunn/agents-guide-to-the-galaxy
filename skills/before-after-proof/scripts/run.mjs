// usage: node run.mjs <manifest.json> [--side before|after|both] [--package <id>] [--walk <id>] [--dry]
//        [--no-render] [--no-page] [--executable-path <exe>]
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs, readJson, writeJson, exists, run, limiter, validateWalk, entryTextProblems, walkTexts } from './lib.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const args = parseArgs(process.argv.slice(2), ['dry', 'no-render', 'no-page']);
const manifestFile = args._[0] && path.resolve(args._[0]);
if (!manifestFile || !exists(manifestFile)) {
  console.error('usage: node run.mjs <manifest.json> [--side before|after|both] [--package <id>] [--walk <id>] [--dry] [--no-render] [--no-page] [--executable-path <exe>]');
  process.exit(2);
}
const sideArg = args.side ?? 'both';
if (!['before', 'after', 'both'].includes(sideArg)) { console.error(`--side must be before, after or both, not ${sideArg}`); process.exit(2); }
const recordSide = s => sideArg === 'both' || sideArg === s;

const M = readJson(manifestFile);
const base = path.dirname(manifestFile);
const DRY = !!args.dry;
const outRoot = path.resolve(base, M.outRoot ?? 'out') + (DRY ? '-dry' : '');
const exePath = args['executable-path'] ?? M.executablePath;
const render = !DRY && !args['no-render'];
const recordLimit = new Map();
const recQueue = url => {
  if (!recordLimit.has(url)) recordLimit.set(url, limiter(M.recordConcurrency ?? 1));
  return recordLimit.get(url);
};
const renderQueue = limiter(M.renderConcurrency ?? 2);

const problems = [];
const jobs = [];
for (const pkg of M.packages ?? []) {
  if (!pkg.id) { problems.push('a package has no id'); continue; }
  if (pkg.goal !== undefined && (typeof pkg.goal !== 'string' || !pkg.goal.trim())) problems.push(`${pkg.id}: goal must be a non-empty string`);
  const sideCfg = s => ({ ...(M[s] ?? {}), ...(pkg[s] ?? {}) });
  for (const w of pkg.walks ?? []) {
    const spec = typeof w === 'string' ? { walk: w } : w;
    const walkFile = path.resolve(base, spec.walk);
    if (!exists(walkFile)) { problems.push(`${pkg.id}: walk file not found: ${walkFile}`); continue; }
    const walk = readJson(walkFile);
    const invalid = validateWalk(walk);
    if (invalid.length) { problems.push(`${pkg.id}: walk ${walkFile} is invalid:\n  ${invalid.join('\n  ')}`); continue; }
    const entryInvalid = entryTextProblems(spec);
    if (entryInvalid.length) { problems.push(`${pkg.id}: manifest entry for ${spec.walk} is invalid:\n  ${entryInvalid.join('\n  ')}`); continue; }
    jobs.push({
      pkg, walkFile, walk, id: walk.id, spec, texts: walkTexts(spec, walk),
      afterOnly: !!spec.afterOnly,
      dir: path.join(outRoot, pkg.id, walk.id),
      cfg: { before: sideCfg('before'), after: sideCfg('after') },
    });
  }
}
for (const j of jobs) for (const s of ['before', 'after']) {
  if (s === 'before' && (j.afterOnly || j.spec.reuseBefore)) continue;
  if (!j.cfg[s].baseUrl) problems.push(`${j.pkg.id}/${j.id}: no ${s}.baseUrl (package or manifest default)`);
}
if (problems.length) { console.error(problems.join('\n')); process.exit(2); }

const selected = jobs.filter(j => (!args.package || j.pkg.id === args.package) && (!args.walk || j.id === args.walk));
if (!selected.length) { console.error('no walk matches the filters'); process.exit(2); }

const afterDone = new Map();
const result = new Map();
const rel = p => path.relative(outRoot, p).split(path.sep).join('/');

function readSide(dir) {
  const stepsFile = path.join(dir, 'steps.json');
  if (!exists(stepsFile)) return null;
  const checks = exists(path.join(dir, 'checks.json')) ? readJson(path.join(dir, 'checks.json')) : null;
  return { ok: checks?.ok ?? false, passed: checks?.passed ?? 0, total: checks?.total ?? 0, error: checks?.error ?? null, label: readJson(stepsFile).label };
}

async function recordSideJob(j, side) {
  const dir = path.join(j.dir, side);
  if (!recordSide(side)) {
    const prev = readSide(dir);
    return prev ? { ...prev, code: prev.ok ? 0 : 1, reused: 'previous recording' } : { code: -1, notRequested: true, error: `no previous ${side} recording in ${dir}` };
  }
  const cfg = j.cfg[side];
  const a = [path.join(HERE, 'record.mjs'), '--walk', j.walkFile, '--side', side, '--base', cfg.baseUrl, '--out', dir, '--label', cfg.label ?? side];
  if (j.texts.overrides.length) a.push(`--texts=${JSON.stringify(Object.fromEntries(j.texts.overrides.map(k => [k, j.spec[k]])))}`);
  if (DRY) a.push('--dry');
  if (exePath) a.push('--executable-path', exePath);
  fs.mkdirSync(j.dir, { recursive: true });
  const r = await recQueue(cfg.baseUrl)(() => run(process.execPath, a, { logFile: path.join(j.dir, `record-${side}.log`) }));
  const got = readSide(dir);
  if (r.code >= 2 || !got) {
    const msg = r.out.trim().split('\n').slice(-6).join('\n');
    return { code: r.code, error: got?.error ?? msg };
  }
  return { ...got, code: r.code };
}

async function reuseBefore(j) {
  const ref = j.spec.reuseBefore;
  const src = typeof ref === 'string' ? path.join(outRoot, ref, j.id, 'after') : path.resolve(base, ref.dir);
  if (typeof ref === 'string' && afterDone.has(`${ref}/${j.id}`)) await afterDone.get(`${ref}/${j.id}`);
  if (!exists(path.join(src, 'steps.json'))) return { code: -1, error: `nothing to reuse in ${src}` };
  const dst = path.join(j.dir, 'before');
  fs.rmSync(dst, { recursive: true, force: true });
  fs.mkdirSync(j.dir, { recursive: true });
  fs.cpSync(src, dst, { recursive: true });
  for (const f of ['steps.json', 'checks.json']) {
    const p = path.join(dst, f);
    if (!exists(p)) continue;
    const v = readJson(p);
    v.side = 'before';
    v.reusedFrom = src;
    if (v.walk) Object.assign(v.walk, j.texts);
    writeJson(p, v);
  }
  return { ...readSide(dst), code: readSide(dst).ok ? 0 : 1, reused: rel(src) || src };
}

async function renderJob(j) {
  const out = path.join(j.dir, `${j.id}.mp4`);
  const a = [path.join(HERE, 'postprod.mjs'), '--out', out];
  if (j.afterOnly) a.push('--single', path.join(j.dir, 'after'));
  else a.push('--before', path.join(j.dir, 'before'), '--after', path.join(j.dir, 'after'));
  const r = await renderQueue(() => run(process.execPath, a, { logFile: path.join(j.dir, 'postprod.log'), lowPriority: true }));
  return r.code === 0 ? { code: 0, video: rel(out), timeline: rel(path.join(j.dir, `${j.id}.timeline.json`)) } : { code: r.code, error: r.out.trim().split('\n').slice(-4).join('\n') };
}

const t0 = Date.now();
for (const j of selected) afterDone.set(`${j.pkg.id}/${j.id}`, recordSideJob(j, 'after'));
const tasks = selected.map(j => {
  const after = afterDone.get(`${j.pkg.id}/${j.id}`);
  const before = j.afterOnly ? Promise.resolve(null) : j.spec.reuseBefore && recordSide('before') ? reuseBefore(j) : recordSideJob(j, 'before');
  return Promise.all([before, after]).then(async ([b, a]) => {
    const renderable = [a, ...(j.afterOnly ? [] : [b])].every(s => s && s.code >= 0 && s.code <= 1);
    const vid = render && renderable ? await renderJob(j) : { code: null, skipped: !render ? 'render off' : 'a side has no recording' };
    const res = { pkg: j.pkg.id, walk: j.id, afterOnly: j.afterOnly, goal: j.texts.goal, changes: j.texts.changes, before: b, after: a, render: vid };
    result.set(`${j.pkg.id}/${j.id}`, res);
    const fmt = s => !s ? '-' : s.notRequested ? 'not recorded' : s.code < 0 || s.code > 1 ? `ERROR (${s.error})` : `${s.ok ? 'ok' : 'DEVIATION'} ${s.passed}/${s.total}${s.reused ? ' reused' : ''}`;
    console.log(`${j.pkg.id}/${j.id}  before ${fmt(b)}  after ${fmt(a)}  ${vid.code === 0 ? 'video ' + vid.video : vid.code === null ? '(' + vid.skipped + ')' : 'RENDER FAILED: ' + vid.error}`);
    return res;
  });
});
const all = await Promise.all(tasks);

const prevSummary = exists(path.join(outRoot, 'run-summary.json')) ? readJson(path.join(outRoot, 'run-summary.json')) : null;
const merged = new Map((prevSummary?.walks ?? []).map(w => [`${w.pkg}/${w.walk}`, w]));
for (const r of all) merged.set(`${r.pkg}/${r.walk}`, r);
const order = jobs.map(j => `${j.pkg.id}/${j.id}`);
writeJson(path.join(outRoot, 'run-summary.json'), {
  manifest: manifestFile,
  title: M.title ?? 'Before and after',
  finishedAt: new Date().toISOString(),
  seconds: Math.round((Date.now() - t0) / 100) / 10,
  dry: DRY,
  packages: (M.packages ?? []).map(p => ({ id: p.id, title: p.title ?? p.id, description: p.description ?? '', goal: p.goal ?? '', before: { ...(M.before ?? {}), ...(p.before ?? {}) }, after: { ...(M.after ?? {}), ...(p.after ?? {}) } })),
  walks: order.filter(k => merged.has(k)).map(k => merged.get(k)),
});
console.log(`done in ${((Date.now() - t0) / 1000).toFixed(1)} s; summary ${path.join(outRoot, 'run-summary.json')}`);

let pageFailed = false;
if (!args['no-page']) {
  const r = await run(process.execPath, [path.join(HERE, 'build-page.mjs'), outRoot], { quiet: true });
  pageFailed = r.code !== 0;
  console.log(pageFailed ? `page build failed: ${r.out.trim()}` : r.out.trim());
}

const failed = all.some(r => [r.before, r.after].some(s => s && s.code !== 0 && !s.notRequested) || (r.render.code !== null && r.render.code !== 0));
process.exit(failed || pageFailed ? 1 : 0);
