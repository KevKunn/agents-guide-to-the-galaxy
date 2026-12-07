// usage: node postprod.mjs --before <run dir> --after <run dir> --out <file.mp4> [options]
//        node postprod.mjs --single <run dir> --out <file.mp4> [options]
// options: --label-before <t> --label-after <t> --title <t> --panel-width <px> --speed 8 --idle 2
//          --title-seconds 3 --end-seconds 5 --font <ttf> --keep-temp
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { parseArgs, readJson, writeJson, exists, run } from './lib.mjs';

const FPS = 25;
const HDR = 64, GAP = 16, BAR = 110;
const C = { bg: '0x161b24', panel: '0x232a36', ink: 'white', muted: '0xa9b4c4', before: '0xf0a050', after: '0x5ccf8a', ok: '0x5ccf8a', fail: '0xff7a7a', ff: '0xffd24a' };

const args = parseArgs(process.argv.slice(2), ['keep-temp']);
const single = args.single ? path.resolve(args.single) : null;
if (!args.out || (!single && !(args.before && args.after))) {
  console.error('usage: node postprod.mjs --before <run dir> --after <run dir> --out <file.mp4> | --single <run dir> --out <file.mp4>');
  process.exit(2);
}
const speed = Number(args.speed ?? 8);
const idle = Number(args.idle ?? 2);
const titleSec = Number(args['title-seconds'] ?? 3);
const endSec = Number(args['end-seconds'] ?? 5);
const out = path.resolve(args.out);

function load(dir, labelArg) {
  const steps = readJson(path.join(dir, 'steps.json'));
  const checks = exists(path.join(dir, 'checks.json')) ? readJson(path.join(dir, 'checks.json')) : null;
  return { dir, steps, checks, label: labelArg ?? steps.label ?? steps.side, video: path.join(dir, steps.video ?? 'video.webm') };
}

const singleSide = single ? readJson(path.join(single, 'steps.json')).side ?? 'after' : null;
const sides = single
  ? [{ name: singleSide, ...load(single, args[`label-${singleSide}`]) }]
  : [{ name: 'before', ...load(path.resolve(args.before), args['label-before']) }, { name: 'after', ...load(path.resolve(args.after), args['label-after']) }];

async function probeDuration(file) {
  const r = await run('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', file], { quiet: true });
  const d = parseFloat(r.out);
  if (r.code !== 0 || !isFinite(d)) throw new Error(`ffprobe failed on ${file}: ${r.out.trim()}`);
  return d;
}

function pickFont(list) { return list.find(f => f && exists(f)); }
const WINF = (process.env.WINDIR ?? 'C:/Windows') + '/Fonts/';
const fonts = {
  regular: pickFont([args.font, WINF + 'segoeui.ttf', WINF + 'arial.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/System/Library/Fonts/Supplemental/Arial.ttf']),
};
fonts.bold = pickFont([args['font-bold'], WINF + 'segoeuib.ttf', WINF + 'arialbd.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf']) ?? fonts.regular;
fonts.mono = pickFont([args['font-mono'], WINF + 'consola.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf']) ?? fonts.regular;
if (!fonts.regular) { console.error('no font found; pass --font <file.ttf>'); process.exit(2); }

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'bap-postprod-'));
fs.copyFileSync(fonts.regular, path.join(tmp, 'f-regular.ttf'));
fs.copyFileSync(fonts.bold, path.join(tmp, 'f-bold.ttf'));
fs.copyFileSync(fonts.mono, path.join(tmp, 'f-mono.ttf'));
let textN = 0;
const textFile = s => { const f = `t${textN++}.txt`; fs.writeFileSync(path.join(tmp, f), s, 'utf8'); return f; };
const dt = (text, { font = 'regular', size = 36, color = C.ink, x = '(w-text_w)/2', y = '(h-text_h)/2', extra = '' } = {}) =>
  `drawtext=fontfile=f-${font}.ttf:textfile=${textFile(text)}:expansion=none:fontsize=${size}:fontcolor=${color}:x=${x}:y=${y}${extra ? ':' + extra : ''}`;
const even = n => Math.max(2, Math.round(n / 2) * 2);
const frames = s => Math.max(1, Math.ceil(s * FPS - 1e-6));
const f3 = n => n.toFixed(3);

function mergeKeys(a, b) {
  const outKeys = [];
  let i = 0, j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) { outKeys.push(a[i++]); j++; }
    else if (j < b.length && !a.slice(i).includes(b[j])) outKeys.push(b[j++]);
    else if (i < a.length) outKeys.push(a[i++]);
    else outKeys.push(b[j++]);
  }
  return [...new Set(outKeys)];
}

function segments(rec, duration) {
  const s = rec.start, e = Math.max(Math.min(rec.end, duration), s + 1 / FPS);
  const fast = (rec.waits ?? []).filter(([a, b]) => b - a > idle)
    .map(([a, b]) => [Math.max(s, a + 0.5), Math.min(e, b - 0.5)]).filter(([a, b]) => b - a > 0.3);
  const segs = [];
  let cur = s;
  for (const [a, b] of fast) {
    if (a > cur) segs.push({ a: cur, b: a, speed: 1 });
    segs.push({ a, b, speed });
    cur = b;
  }
  if (e > cur) segs.push({ a: cur, b: e, speed: 1 });
  return segs.filter(g => (g.b - g.a) / g.speed >= 1 / FPS);
}

const MISSING = { only: 'Not in this version', dry: 'Skipped in the dry run', aborted: 'Not reached: the run stopped earlier', absent: 'Not in this version' };

for (const sd of sides) {
  sd.duration = await probeDuration(sd.video);
  sd.byKey = new Map(sd.steps.steps.map(s => [s.key, s]));
  const vw = sd.steps.viewport?.width ?? 1920, vh = sd.steps.viewport?.height ?? 1400;
  sd.aspect = vh / vw;
}
const keyOrder = single ? sides[0].steps.steps.map(s => s.key) : mergeKeys(sides[0].steps.steps.map(s => s.key), sides[1].steps.steps.map(s => s.key));
const captionOf = k => {
  for (const sd of [...sides].reverse()) { const st = sd.steps.walk.steps.find(s => s.key === k); if (st) return st.caption; }
  return k;
};

const PW = even(Number(args['panel-width'] ?? (single ? Math.min(1920, sides[0].steps.viewport?.width ?? 1920) : 1440)));
const PH = even(PW * Math.max(...sides.map(s => s.aspect)));
const W = single ? PW : PW * 2 + GAP;
const H = HDR + PH + BAR;

const timeline = [];
let T = 0;
for (const k of keyOrder) {
  const per = sides.map(sd => {
    const r = sd.byKey.get(k);
    if (!r) return { missing: 'absent' };
    if (r.skipped) return { missing: r.skipped };
    const segs = segments(r, sd.duration);
    return { rec: r, segs, dur: segs.reduce((n, g) => n + (g.b - g.a) / g.speed, 0) };
  });
  if (per.every(p => p.missing)) continue;
  const D = frames(Math.max(...per.map(p => p.dur ?? 0), 0.8)) / FPS;
  timeline.push({ key: k, caption: captionOf(k), t: T, d: D, per });
  T += D;
}
const bodyDur = T;

async function sideTrack(sd, si) {
  const parts = [];
  const nSegs = timeline.reduce((n, e) => n + (e.per[si].segs?.length ?? 0), 0);
  const lines = [nSegs
    ? `[0:v]fps=${FPS},scale=${PW}:-2:flags=lanczos,setsar=1,pad=${PW}:${PH}:0:0:color=${C.panel},split=${nSegs}${Array.from({ length: nSegs }, (_, i) => `[v${i}]`).join('')}`
    : '[0:v]nullsink'];
  let vi = 0;
  const ffMarks = [];
  timeline.forEach((e, ei) => {
    const p = e.per[si];
    if (p.missing) {
      lines.push(`color=c=${C.panel}:s=${PW}x${PH}:r=${FPS}:d=${f3(e.d)},format=yuv420p,setsar=1,${dt(MISSING[p.missing] ?? MISSING.absent, { size: Math.round(PW / 28), color: C.muted })}[s${ei}]`);
      parts.push(`[s${ei}]`);
      return;
    }
    let local = 0;
    const segLabels = p.segs.map(g => {
      const l = `[g${vi}]`;
      const chain = `[v${vi}]trim=start=${f3(g.a)}:end=${f3(g.b)},setpts=PTS-STARTPTS${g.speed !== 1 ? `,setpts=PTS/${g.speed},fps=${FPS}` : ''}${l}`;
      lines.push(chain);
      const d = (g.b - g.a) / g.speed;
      if (g.speed !== 1) ffMarks.push([e.t + local, e.t + Math.min(local + Math.max(d, 1), e.d)]);
      local += d;
      vi++;
      return l;
    });
    const joined = segLabels.length > 1 ? `${segLabels.join('')}concat=n=${segLabels.length}:v=1:a=0,` : `${segLabels[0]}`;
    lines.push(`${joined}${segLabels.length > 1 ? '' : 'null,'}setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=${f3(e.d + 1)},trim=duration=${f3(e.d)},setpts=PTS-STARTPTS,format=yuv420p,setsar=1[s${ei}]`);
    parts.push(`[s${ei}]`);
  });
  const marks = ffMarks.map(([a, b]) => dt(`FAST FORWARD ${speed}x`, { font: 'bold', size: Math.round(PW / 40), color: C.ff, x: 'w-text_w-28', y: '24', extra: `box=1:boxcolor=black@0.65:boxborderw=14:enable='between(t,${f3(a)},${f3(b)})'` }));
  lines.push(`${parts.join('')}concat=n=${parts.length}:v=1:a=0${marks.length ? ',' + marks.join(',') : ''}[out]`);
  const graph = path.join(tmp, `side${si}.fg`);
  fs.writeFileSync(graph, lines.join(';\n'));
  const file = path.join(tmp, `side${si}.mp4`);
  const r = await run('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', '-i', sd.video, '-/filter_complex', path.basename(graph), '-map', '[out]',
    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '12', '-pix_fmt', 'yuv420p', '-r', String(FPS), file], { cwd: tmp, quiet: true });
  if (r.code !== 0) throw new Error(`side track ${sd.name} failed:\n${r.out.slice(-2000)}\ngraph: ${graph}`);
  return file;
}

function wrap(text, max) {
  const words = String(text ?? '').split(/\s+/).filter(Boolean);
  const res = [];
  let line = '';
  for (const w of words) {
    if ((line + ' ' + w).trim().length > max) { if (line) res.push(line); line = w; } else line = (line + ' ' + w).trim();
  }
  if (line) res.push(line);
  return res.join('\n');
}

function sideSummary(sd) {
  const c = sd.checks;
  const recorded = sd.steps.steps.filter(s => !s.skipped).length;
  const only = sd.steps.steps.filter(s => s.skipped === 'only').length;
  const aborted = sd.steps.steps.filter(s => s.skipped === 'aborted').length;
  if (!c) return { ok: false, head: 'No checks.json', lines: [] };
  const head = c.ok ? `${c.passed} of ${c.total} checks passed` : `Deviation: ${c.error}`;
  const maxLine = Math.floor(((single ? W : PW) - 120) / 15);
  const lines = c.checks.map(x => `${x.ok ? 'ok  ' : 'FAIL'} ${x.step >= 0 ? `${x.step + 1}.` : 'setup'} ${x.label} ${x.op === x.kind ? '' : `${x.op} ${JSON.stringify(x.expected)}`}${x.ok ? '' : ` -> ${JSON.stringify(x.actual)}`}`)
    .map(l => l.length > maxLine ? l.slice(0, maxLine - 3) + '...' : l);
  const shown = lines.slice(0, 14);
  if (lines.length > shown.length) shown.push(`... ${lines.length - shown.length} more`);
  const extra = [`${recorded} steps recorded${only ? `, ${only} only in the other version` : ''}${aborted ? `, ${aborted} not reached` : ''}${c.dry ? ', dry run' : ''}`];
  return { ok: c.ok, head, lines: shown, extra };
}

const walk = sides.at(-1).steps.walk;
const title = args.title ?? walk.title;

function titleCard() {
  const labelLine = single ? `${sides[0].name === 'before' ? 'Before' : 'After'}: ${sides[0].label}` : null;
  const items = [
    `color=c=${C.bg}:s=${W}x${H}:r=${FPS}:d=${f3(titleSec)},format=yuv420p,setsar=1`,
    dt(wrap(title, Math.floor(W / 40)), { font: 'bold', size: 68, y: `h*0.30-text_h/2`, extra: 'line_spacing=14' }),
    dt(wrap(walk.description, Math.floor(W / 22)), { size: 38, color: C.muted, y: 'h*0.30+90', extra: 'line_spacing=12' }),
  ];
  if (single) items.push(dt(labelLine, { size: 40, color: sides[0].name === 'before' ? C.before : C.after, y: 'h*0.66' }));
  else {
    items.push(dt(`Before: ${sides[0].label}`, { size: 42, color: C.before, x: `w/4-text_w/2`, y: 'h*0.66' }));
    items.push(dt(`After: ${sides[1].label}`, { size: 42, color: C.after, x: `3*w/4-text_w/2`, y: 'h*0.66' }));
  }
  items.push(dt(`walk ${walk.id}`, { font: 'mono', size: 26, color: C.muted, y: 'h-80' }));
  return items.join(',') + '[tc]';
}

function endCard() {
  const items = [`color=c=${C.bg}:s=${W}x${H}:r=${FPS}:d=${f3(endSec)},format=yuv420p,setsar=1`,
    dt('Result', { font: 'bold', size: 60, y: '70' })];
  const colW = single ? W : W / 2;
  sides.forEach((sd, i) => {
    const s = sideSummary(sd);
    const x0 = Math.round(i * colW + 80);
    const name = sd.name === 'before' ? 'Before' : 'After';
    items.push(dt(`${name}: ${sd.label}`, { font: 'bold', size: 42, color: sd.name === 'before' ? C.before : C.after, x: String(x0), y: '190' }));
    const headSize = s.ok ? 40 : 34;
    const head = wrap(s.head, Math.floor((colW - 120) / (headSize * 0.55))).split('\n').slice(0, 4);
    items.push(dt(head.join('\n'), { font: 'bold', size: headSize, color: s.ok ? C.ok : C.fail, x: String(x0), y: '260', extra: 'line_spacing=8' }));
    let y = 260 + head.length * (headSize + 14) + 16;
    const extra = s.extra ?? [];
    if (extra.length) { items.push(dt(extra.join('\n'), { size: 30, color: C.muted, x: String(x0), y: String(y), extra: 'line_spacing=6' })); y += extra.length * 40 + 30; }
    const maxChars = Math.floor((colW - 120) / 14.5);
    const lines = s.lines.map(l => (l.length > maxChars ? l.slice(0, maxChars - 3) + '...' : l));
    if (lines.length) items.push(dt(lines.join('\n'), { font: 'mono', size: 26, color: C.ink, x: String(x0), y: String(y), extra: 'line_spacing=10' }));
  });
  return items.join(',') + '[ec]';
}

try {
  const t0 = Date.now();
  const tracks = await Promise.all(sides.map((sd, i) => sideTrack(sd, i)));
  const lines = [];
  sides.forEach((sd, i) => {
    const name = sd.name === 'before' ? 'BEFORE' : 'AFTER';
    lines.push(`[${i}:v]pad=${PW}:${HDR + PH}:0:${HDR}:color=${C.bg},${dt(`${name}   ${sd.label}`, { font: 'bold', size: 34, color: sd.name === 'before' ? C.before : C.after, x: '24', y: `(${HDR}-text_h)/2` })}[p${i}]`);
  });
  const caps = timeline.map((e, i) => [
    dt(`${i + 1} / ${timeline.length}`, { size: 30, color: C.muted, x: '30', y: `${HDR + PH}+(${BAR}-text_h)/2`, extra: `enable='between(t,${f3(e.t)},${f3(e.t + e.d - 0.001)})'` }),
    dt(e.caption, { size: Math.min(44, Math.floor((W - 280) / (e.caption.length * 0.55))), y: `${HDR + PH}+(${BAR}-text_h)/2`, extra: `enable='between(t,${f3(e.t)},${f3(e.t + e.d - 0.001)})'` }),
  ].join(','));
  const stack = single ? `[p0]null` : `[p0]pad=${PW + GAP}:${HDR + PH}:0:0:color=${C.bg}[p0g];[p0g][p1]hstack=inputs=2`;
  lines.push(`${stack},pad=${W}:${H}:0:0:color=${C.bg}${caps.length ? ',' + caps.join(',') : ''},format=yuv420p,setsar=1[body]`);
  lines.push(titleCard());
  lines.push(endCard());
  lines.push('[tc][body][ec]concat=n=3:v=1:a=0[out]');
  const graph = path.join(tmp, 'final.fg');
  fs.writeFileSync(graph, lines.join(';\n'));
  fs.mkdirSync(path.dirname(out), { recursive: true });
  const r = await run('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', ...tracks.flatMap(t => ['-i', t]), '-/filter_complex', 'final.fg', '-map', '[out]',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p', '-r', String(FPS), '-movflags', '+faststart', out], { cwd: tmp, quiet: true });
  if (r.code !== 0) throw new Error(`final render failed:\n${r.out.slice(-2000)}\ngraph: ${graph}`);
  writeJson(out.replace(/\.mp4$/i, '') + '.timeline.json', {
    walk: walk.id, title, mode: single ? 'single' : 'side-by-side', width: W, height: H, fps: FPS,
    titleSeconds: titleSec, endSeconds: endSec, duration: +(titleSec + bodyDur + endSec).toFixed(3),
    sides: sides.map(s => ({ name: s.name, label: s.label, dir: s.dir })),
    steps: timeline.map(e => ({ key: e.key, caption: e.caption, t: +(titleSec + e.t).toFixed(3), d: e.d, ...Object.fromEntries(sides.map((s, i) => [s.name, e.per[i].missing ? { missing: e.per[i].missing } : { shot: e.per[i].rec.shot, fast: e.per[i].segs.some(g => g.speed !== 1) }])) })),
  });
  const probe = await run('ffprobe', ['-v', 'error', '-show_entries', 'format=duration,size:stream=codec_name,width,height', '-of', 'compact', out], { quiet: true });
  console.log(`${out}\n${probe.out.trim()}\nrendered in ${((Date.now() - t0) / 1000).toFixed(1)} s`);
  if (!args['keep-temp']) fs.rmSync(tmp, { recursive: true, force: true });
  else console.log(`temp: ${tmp}`);
} catch (e) {
  console.error(e.message);
  console.error(`temp kept: ${tmp}`);
  process.exit(1);
}
