// usage: node record.mjs --walk <walk.json> --side before|after --base <url> --out <dir>
//        [--label <text>] [--dry] [--executable-path <exe>] [--headed]
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs, readJson, writeJson, stepKeys, forSide, launchChromium, SIDES } from './lib.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ACTIONS = ['goto', 'reload', 'click', 'dblclick', 'fill', 'type', 'select', 'check', 'uncheck', 'press', 'hover', 'scroll', 'waitFor', 'wait', 'upload', 'none'];
const NEEDS_TARGET = ['click', 'dblclick', 'fill', 'type', 'select', 'check', 'uncheck', 'hover', 'waitFor', 'upload'];
const KINDS = ['visible', 'hidden', 'text', 'value', 'count', 'url'];
const OPS = ['equals', 'contains', 'matches', 'atLeast', 'atMost'];
const DEFAULT_VIEWPORT = { width: 1920, height: 1400 };

class Abort extends Error {}

const args = parseArgs(process.argv.slice(2), ['dry', 'headed']);
const usage = 'usage: node record.mjs --walk <walk.json> --side before|after --base <url> --out <dir> [--label <text>] [--dry] [--executable-path <exe>] [--headed]';
if (!args.walk || !SIDES.includes(args.side) || !args.base || !args.out) { console.error(usage); process.exit(2); }

const walkFile = path.resolve(args.walk);
const walk = readJson(walkFile);
const side = args.side;
const DRY = !!args.dry;
const problems = validateWalk(walk);
if (problems.length) { console.error(`walk ${walkFile} is invalid:\n  ${problems.join('\n  ')}`); process.exit(2); }

const outDir = path.resolve(args.out);
fs.rmSync(outDir, { recursive: true, force: true });
fs.mkdirSync(outDir, { recursive: true });
const logLines = [];
const log = m => { const l = `${new Date().toISOString().slice(11, 23)} ${m}`; logLines.push(l); console.log(l); };

const viewport = walk.viewport ?? DEFAULT_VIEWPORT;
const timeout = walk.timeoutMs ?? 30000;
const expectTimeout = walk.expectTimeoutMs ?? 5000;
const defaultHold = walk.holdMs ?? 1200;
const keys = stepKeys(walk.steps);
const checks = [];
const stepsOut = [];
let error = null;
let currentDialog = 'dismiss';

function validateWalk(w) {
  const p = [];
  if (!w.id || !/^[A-Za-z0-9._-]+$/.test(w.id)) p.push('id: required, letters, digits, . _ - only');
  if (!w.title) p.push('title: required');
  if (!Array.isArray(w.steps) || !w.steps.length) p.push('steps: required, non-empty');
  const all = [...(w.setup ?? []).map((s, i) => [`setup[${i}]`, s]), ...(w.steps ?? []).map((s, i) => [`steps[${i}]`, s])];
  for (const [where, s] of all) {
    if (!s.caption) p.push(`${where}: caption required`);
    for (const sd of [undefined, ...SIDES]) {
      const r = sd ? forSide(s, sd) : s;
      if (!ACTIONS.includes(r.action)) p.push(`${where}${sd ? ` (${sd})` : ''}: action "${r.action}" not one of ${ACTIONS.join(', ')}`);
      if (NEEDS_TARGET.includes(r.action) && !r.target) p.push(`${where}${sd ? ` (${sd})` : ''}: action ${r.action} needs target`);
      if (sd) break;
    }
    if (s.only && !SIDES.includes(s.only)) p.push(`${where}: only must be before or after`);
    for (const [ci, c] of (s.expect ?? []).entries()) {
      const kinds = KINDS.filter(k => k in c);
      if (kinds.length !== 1) p.push(`${where}.expect[${ci}]: exactly one of ${KINDS.join(', ')}`);
      const k = kinds[0];
      const ops = OPS.filter(o => o in forSide(c, 'before') || o in forSide(c, 'after'));
      if (['text', 'value', 'url', 'count'].includes(k) && !ops.length) p.push(`${where}.expect[${ci}]: ${k} needs one of ${OPS.join(', ')}`);
    }
  }
  return p;
}

const sec = t0 => +((Date.now() - t0) / 1000).toFixed(3);
const norm = v => typeof v === 'string' ? v.replace(/\s+/g, ' ').trim() : v;

async function act(page, s, walkDir) {
  const loc = s.target ? page.locator(s.target) : null;
  const v = s.value;
  switch (s.action) {
    case 'goto': await page.goto(String(v ?? s.target), { waitUntil: s.waitUntil ?? 'load' }); break;
    case 'reload': await page.reload({ waitUntil: s.waitUntil ?? 'load' }); break;
    case 'click': await loc.click(); break;
    case 'dblclick': await loc.dblclick(); break;
    case 'fill': await loc.fill(String(v ?? '')); break;
    case 'type': await loc.click(); await loc.pressSequentially(String(v ?? ''), { delay: s.delayMs ?? 60 }); break;
    case 'select': await loc.selectOption(typeof v === 'string' ? await pickOption(loc, v) : v); break;
    case 'check': await loc.check(); break;
    case 'uncheck': await loc.uncheck(); break;
    case 'press': if (loc) await loc.press(String(v)); else await page.keyboard.press(String(v)); break;
    case 'hover': await loc.hover(); break;
    case 'scroll':
      if (loc) await loc.scrollIntoViewIfNeeded();
      else { await page.mouse.move(viewport.width / 2, viewport.height / 2); await page.mouse.wheel(0, Number(v ?? 600)); }
      break;
    case 'waitFor': await loc.waitFor({ state: v ?? 'visible' }); break;
    case 'wait': await page.waitForTimeout(Number(v ?? 1000)); break;
    case 'upload': await loc.setInputFiles([].concat(v).map(f => path.resolve(walkDir, f))); break;
    case 'none': break;
  }
  if (s.settle) await page.waitForLoadState(s.settle);
}

async function pickOption(loc, v) {
  const labels = await loc.locator('option').allInnerTexts();
  return labels.map(norm).includes(norm(v)) ? { label: v } : { value: v };
}

async function actual(page, kind, target) {
  if (kind === 'url') return page.url();
  const loc = page.locator(target);
  const n = await loc.count();
  if (kind === 'count') return n;
  if (kind === 'visible') return n > 0 && await loc.first().isVisible();
  if (kind === 'hidden') return n === 0 || !(await loc.first().isVisible());
  if (n === 0) return null;
  if (kind === 'text') return norm(await loc.first().innerText({ timeout: 2000 }));
  if (kind === 'value') return await loc.first().inputValue({ timeout: 2000 });
}

function compare(kind, c, a) {
  if (kind === 'visible' || kind === 'hidden') return a === true;
  if (a === null || a === undefined) return false;
  if ('equals' in c) return kind === 'count' ? a === Number(c.equals) : norm(String(a)) === norm(String(c.equals));
  if ('contains' in c) return String(a).includes(String(c.contains));
  if ('matches' in c) return new RegExp(c.matches).test(String(a));
  if ('atLeast' in c) return Number(a) >= Number(c.atLeast);
  if ('atMost' in c) return Number(a) <= Number(c.atMost);
  return false;
}

async function runChecks(page, list, stepIndex, caption) {
  for (const raw of list ?? []) {
    const c = forSide(raw, side);
    const over = raw[side] ?? {};
    const overKind = KINDS.find(k => k in over);
    if (overKind) for (const k of [...KINDS, ...OPS]) if (!(k in over)) delete c[k];
    const kind = KINDS.find(k => k in c);
    const target = kind === 'url' ? null : c[kind];
    const op = OPS.find(o => o in c) ?? kind;
    const expected = op === kind ? true : c[op];
    const deadline = Date.now() + (c.timeoutMs ?? expectTimeout);
    let a, ok = false;
    for (;;) {
      try { a = await actual(page, kind, target); ok = compare(kind, c, a); } catch (e) { a = `error: ${e.message.split('\n')[0]}`; ok = false; }
      if (ok || Date.now() > deadline) break;
      await page.waitForTimeout(200);
    }
    const res = { step: stepIndex, caption, label: c.label ?? `${kind}${target ? ` ${target}` : ''}`, kind, target, op, expected, actual: a, ok };
    checks.push(res);
    log(`  CHECK ${res.label} ${op} ${JSON.stringify(expected)}: ${JSON.stringify(a)} ${ok ? 'OK' : 'DEVIATION'}`);
    if (!ok) throw new Abort(`step ${stepIndex + 1} "${caption}": ${res.label} ${op} ${JSON.stringify(expected)}, actual ${JSON.stringify(a)}`);
  }
}

function watch(page) {
  page.on('dialog', async d => {
    log(`  JS DIALOG ${d.type()}: ${JSON.stringify(d.message())} -> ${currentDialog}`);
    if (currentDialog === 'accept') await d.accept(); else await d.dismiss();
  });
  page.on('pageerror', e => log(`  PAGE ERROR ${e.message.split('\n')[0]}`));
}

const walkDir = path.dirname(walkFile);
let browser, info;
try {
  ({ browser, info } = await launchChromium(HERE, { executablePath: args['executable-path'], headed: args.headed, log }));
} catch (e) {
  console.error(e.message);
  process.exit(3);
}
log(`walk ${walk.id} side ${side} base ${args.base}${DRY ? ' (dry)' : ''}`);
const ctxOpts = { viewport, baseURL: args.base, locale: walk.locale, timezoneId: walk.timezoneId, ignoreHTTPSErrors: true, deviceScaleFactor: 1 };

let storageState;
if (walk.setup?.length) {
  const t = Date.now();
  const sc = await browser.newContext(ctxOpts);
  sc.setDefaultTimeout(timeout);
  const sp = await sc.newPage();
  watch(sp);
  try {
    for (const [i, raw] of walk.setup.entries()) {
      if (raw.only && raw.only !== side) continue;
      const s = forSide(raw, side);
      log(`setup ${i + 1}: ${s.caption}`);
      currentDialog = s.dialog ?? 'dismiss';
      await act(sp, s, walkDir);
      await runChecks(sp, s.expect, -1 - i, `setup: ${s.caption}`);
    }
    storageState = await sc.storageState();
  } catch (e) { error = e; log(`SETUP ${e instanceof Abort ? 'ABORT' : 'ERROR'}: ${e.message}`); }
  await sc.close();
  log(`setup done in ${Date.now() - t} ms`);
}

const videoTmp = path.join(outDir, '.video-tmp');
const context = await browser.newContext({ ...ctxOpts, storageState, recordVideo: { dir: videoTmp, size: viewport } });
context.setDefaultTimeout(timeout);
const page = await context.newPage();
const t0 = Date.now();
watch(page);

let dryStopped = false;
for (const [i, raw] of walk.steps.entries()) {
  const base = { index: i, key: keys[i], caption: raw.caption };
  if (error) { stepsOut.push({ ...base, skipped: 'aborted' }); continue; }
  if (raw.only && raw.only !== side) { stepsOut.push({ ...base, skipped: 'only' }); continue; }
  if (DRY && raw.writes && !dryStopped) { dryStopped = true; log(`DRY STOP before step ${i + 1}: ${raw.caption}`); }
  if (dryStopped) { stepsOut.push({ ...base, skipped: 'dry' }); continue; }
  const s = forSide(raw, side);
  const rec = { ...base, action: s.action, start: sec(t0), waits: [] };
  stepsOut.push(rec);
  log(`[${rec.start}s] step ${i + 1}: ${s.caption}`);
  currentDialog = s.dialog ?? 'dismiss';
  try {
    await act(page, s, walkDir);
    rec.actionEnd = sec(t0);
    await runChecks(page, s.expect, i, s.caption);
    rec.checksEnd = sec(t0);
    const waitFrom = s.action === 'type' ? rec.actionEnd : rec.start;
    if (rec.checksEnd - waitFrom > 0) rec.waits.push([waitFrom, rec.checksEnd]);
    rec.shot = `step-${String(i + 1).padStart(2, '0')}.png`;
    await page.screenshot({ path: path.join(outDir, rec.shot) });
    await page.waitForTimeout(s.holdMs ?? defaultHold);
  } catch (e) {
    error = e;
    log(`${e instanceof Abort ? 'ABORT' : 'ERROR'}: ${e.message.split('\n')[0]}`);
    rec.failed = true;
    rec.shot = `step-${String(i + 1).padStart(2, '0')}-failed.png`;
    await page.screenshot({ path: path.join(outDir, rec.shot) }).catch(() => { rec.shot = null; });
    await page.waitForTimeout(1500);
  }
  rec.end = sec(t0);
}

const closeAt = sec(t0);
const video = page.video();
await context.close();
await video.saveAs(path.join(outDir, 'video.webm'));
await video.delete();
fs.rmSync(videoTmp, { recursive: true, force: true });
await browser.close();

const failed = checks.filter(c => !c.ok);
writeJson(path.join(outDir, 'steps.json'), {
  walk: { id: walk.id, title: walk.title, description: walk.description ?? '', file: walkFile, steps: walk.steps.map((s, i) => ({ key: keys[i], caption: s.caption, only: s.only ?? null, writes: !!s.writes })) },
  side, label: args.label ?? side, base: args.base, viewport, dry: DRY, recordedAt: new Date(t0).toISOString(),
  playwright: info, video: 'video.webm', closeAt, steps: stepsOut,
});
writeJson(path.join(outDir, 'checks.json'), {
  walk: walk.id, side, label: args.label ?? side, dry: DRY, dryStoppedAt: dryStopped ? stepsOut.find(s => s.skipped === 'dry')?.index ?? null : null,
  ok: !error, error: error ? error.message.split('\n')[0] : null,
  total: checks.length, passed: checks.length - failed.length, checks,
});
fs.writeFileSync(path.join(outDir, 'run.log'), logLines.join('\n') + '\n');
log(`${error ? 'FAILED' : 'OK'}: ${checks.length - failed.length}/${checks.length} checks, ${stepsOut.filter(s => !s.skipped).length} steps, ${closeAt}s -> ${outDir}`);
process.exit(error ? 1 : 0);
