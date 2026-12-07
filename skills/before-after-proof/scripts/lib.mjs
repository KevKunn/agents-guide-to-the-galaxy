import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';

export const SIDES = ['before', 'after'];

export function parseArgs(argv, flags = []) {
  const a = { _: [] };
  for (let i = 0; i < argv.length; i++) {
    const t = argv[i];
    if (!t.startsWith('--')) { a._.push(t); continue; }
    const eq = t.indexOf('=');
    const k = eq > 0 ? t.slice(2, eq) : t.slice(2);
    if (eq > 0) a[k] = t.slice(eq + 1);
    else if (!flags.includes(k) && i + 1 < argv.length && !argv[i + 1].startsWith('--')) a[k] = argv[++i];
    else a[k] = true;
  }
  return a;
}

export const readJson = f => JSON.parse(fs.readFileSync(f, 'utf8').replace(/^﻿/, ''));
export const writeJson = (f, v) => fs.writeFileSync(f, JSON.stringify(v, null, 2) + '\n');
export const exists = f => { try { fs.accessSync(f); return true; } catch { return false; } };

export function stepKeys(steps) {
  const seen = new Map();
  return steps.map(s => {
    const base = s.id ?? s.caption;
    const n = (seen.get(base) ?? 0) + 1;
    seen.set(base, n);
    return n === 1 ? base : `${base}#${n}`;
  });
}

export function forSide(obj, side) {
  const { before, after, ...rest } = obj;
  return { ...rest, ...(side === 'before' ? before : after) };
}

function playwrightCandidates(scriptDir) {
  const skillRoot = path.resolve(scriptDir, '..');
  const exeDir = path.dirname(process.execPath);
  const globals = [path.join(exeDir, 'node_modules'), path.join(exeDir, '..', 'lib', 'node_modules')];
  if (process.env.npm_config_prefix) globals.unshift(path.join(process.env.npm_config_prefix, 'node_modules'));
  return [
    { kind: 'local', dir: path.join(skillRoot, 'node_modules', 'playwright') },
    { kind: 'local', dir: path.join(scriptDir, 'node_modules', 'playwright') },
    ...globals.map(g => ({ kind: 'global @playwright/cli', dir: path.join(g, '@playwright', 'cli', 'node_modules', 'playwright') })),
  ];
}

export function resolvePlaywright(scriptDir) {
  const tried = [];
  for (const c of playwrightCandidates(scriptDir)) {
    const pkg = path.join(c.dir, 'package.json');
    tried.push(c.dir);
    if (!exists(pkg)) continue;
    const require = createRequire(pkg);
    const pw = require(c.dir);
    return { pw, dir: c.dir, kind: c.kind, version: readJson(pkg).version };
  }
  throw new Error(`Playwright not found. Tried:\n  ${tried.join('\n  ')}\nInstall it next to the scripts (npm install in the skill folder) or install @playwright/cli globally.`);
}

export function installedBrowsers() {
  const root = process.env.PLAYWRIGHT_BROWSERS_PATH
    || (process.platform === 'win32' ? path.join(process.env.LOCALAPPDATA ?? os.homedir(), 'ms-playwright') : path.join(os.homedir(), process.platform === 'darwin' ? 'Library/Caches/ms-playwright' : '.cache/ms-playwright'));
  if (!exists(root)) return [];
  const out = [];
  for (const d of fs.readdirSync(root)) {
    if (!/^chromium(_headless_shell)?-\d+$/.test(d)) continue;
    for (const sub of fs.readdirSync(path.join(root, d), { withFileTypes: true })) {
      if (!sub.isDirectory()) continue;
      for (const name of ['chrome-headless-shell.exe', 'chrome-headless-shell', 'chrome.exe', 'chrome']) {
        const p = path.join(root, d, sub.name, name);
        if (exists(p)) out.push(p);
      }
    }
  }
  return out.sort();
}

export async function launchChromium(scriptDir, { executablePath, headed, log = console.log } = {}) {
  const r = resolvePlaywright(scriptDir);
  const exe = executablePath || process.env.PW_EXECUTABLE_PATH || undefined;
  let browser;
  try {
    browser = await r.pw.chromium.launch({ headless: !headed, executablePath: exe });
  } catch (e) {
    const found = installedBrowsers();
    const hint = found.length ? `Installed browsers:\n  ${found.join('\n  ')}\nPass one with --executable-path <exe> (or PW_EXECUTABLE_PATH).` : 'No Playwright chromium found under ms-playwright.';
    throw new Error(`Browser launch failed with playwright ${r.version} (${r.dir}):\n${e.message.split('\n').slice(0, 4).join('\n')}\n${hint}`);
  }
  const info = { playwright: r.version, playwrightDir: r.dir, source: r.kind, browser: browser.version(), executablePath: exe ?? 'bundled default' };
  log(`playwright ${info.playwright} (${info.source}: ${info.playwrightDir}); chromium ${info.browser} (${info.executablePath})`);
  return { browser, pw: r.pw, info };
}

export function run(cmd, args, { cwd, logFile, quiet, lowPriority } = {}) {
  return new Promise((resolve) => {
    const child = spawn(cmd, args, { cwd, windowsHide: true });
    if (lowPriority && child.pid) { try { os.setPriority(child.pid, os.constants.priority.PRIORITY_BELOW_NORMAL); } catch { /* keeps normal priority */ } }
    const chunks = [];
    const sink = logFile ? fs.createWriteStream(logFile) : null;
    const onData = d => { chunks.push(d); sink?.write(d); if (!quiet && !sink) process.stdout.write(d); };
    child.stdout.on('data', onData);
    child.stderr.on('data', onData);
    child.on('error', e => { sink?.end(); resolve({ code: -1, out: String(e) }); });
    child.on('close', code => { sink?.end(); resolve({ code, out: Buffer.concat(chunks).toString('utf8') }); });
  });
}

export function limiter(n) {
  let active = 0;
  const queue = [];
  const next = () => {
    if (active >= n || !queue.length) return;
    active++;
    const { fn, resolve, reject } = queue.shift();
    fn().then(resolve, reject).finally(() => { active--; next(); });
  };
  return fn => new Promise((resolve, reject) => { queue.push({ fn, resolve, reject }); next(); });
}
