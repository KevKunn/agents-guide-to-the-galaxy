"""Usage: python gen-report.py [sweep_dir] [out.html]  ->  default <sweep_dir>/report/ui-sweep-report.html
Register it with review-hub.py (or serve it with serve-report.py) so decisions are saved to report/review-decisions.json."""
import base64, datetime, glob, html, json, os, re, sys
from collections import Counter

S = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
F = os.path.join(S, 'findings')
OUT = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else os.path.join(S, 'report', 'ui-sweep-report.html')


def load(name, default):
    p = os.path.join(S, name)
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else default


cfg = load('sweep.config.json', {})
status = load('status.json', {})
briefs = load('briefs.json', {})

TITLE = cfg.get('title', 'UI sweep')
LANG = (cfg.get('locale') or 'en').split('-')[0]
UI_LANG = cfg.get('uiLanguage', 'the product language')
VPS = cfg.get('viewports') or [{'width': 1600, 'height': 900}, {'width': 1280, 'height': 720}]
VP_MAIN = f'{VPS[0]["width"]}×{VPS[0]["height"]}'
VP_NARROW = f'{VPS[-1]["width"]}×{VPS[-1]["height"]}' if len(VPS) > 1 else VP_MAIN
LBL_B, LBL_A = cfg.get('beforeLabel', 'Before'), cfg.get('afterLabel', 'After')
SHOW_COVERAGE = cfg.get('coverage', True)
KEY = cfg.get('decisionsKey') or re.sub(r'[^a-z0-9]+', '-', TITLE.lower()).strip('-') + '-review-v1'

CHECKS = [tuple(c) for c in cfg.get('checks', [])] or [
    ('C1', 'Truncated text, horizontal', 'Captions, labels, column headers, tab titles, buttons, nav items, field and combo values. Defect: a word is cut or ellipsized so it is not readable. Measured: visible vs needed width in px.'),
    ('C2', 'Clipped text, vertical', 'Multi-line captions or values cut at top/bottom. Defect: any glyph cut. Measured: text height vs visible height.'),
    ('C3', 'Missing or broken icons', '404 images, empty SVGs, actions/nav items/object types without icon where siblings have one, generic placeholder icons.'),
    ('C4', 'Padding', 'Gap between text and its box edge (border, bar, background, button). Defect: < 4 px on any side.'),
    ('C5', 'Spacing', 'Gap between visually distinct boxes/rows/groups. Defect: < 4 px, or equivalent siblings differing by > 4 px.'),
    ('C6', 'Alignment', 'Edges/baselines of labels, values, columns, buttons meant to line up. Defect: > 2 px difference, or inconsistent label widths in one group.'),
    ('C7', 'Missing/empty/raw text', 'Empty captions, buttons without text/icon/tooltip, "N/A", "null", "{0}", auto-generated captions, technical names, leftover placeholders.'),
    ('C8', 'Language', f'Text not in {UI_LANG} or mixed (captions, buttons, tooltips, placeholders, empty states, dialogs, validation), spelling/grammar, inconsistent terminology.'),
    ('C9', 'Overlap', 'Unrelated elements drawn over each other. Defect: > 2 px overlap.'),
    ('C10', 'Overflow / scrollbars', 'Unintended horizontal scrollbars, content wider than its container, popups cut by the viewport, buttons out of view.'),
    ('C11', 'Narrow viewport', f'C1, C2, C9, C10 repeated at {VP_NARROW}; reported only when it breaks at {VP_NARROW} but not at {VP_MAIN}.'),
    ('C12', 'Console/network errors', 'Browser console errors and failed image requests; a finding only when it causes a visible defect.'),
    ('C13', 'Fonts and text metrics', 'Requested vs resolved font per surface (browser, reports, exports, chart images, mails, against the render host and embedded PDF fonts). Defect: silent fallback, labels cut with "…", mid-word breaks, changed line breaks/row heights/page count, replacement glyphs.'),
]
CHECK_TITLE = {c: t for c, t, _ in CHECKS}

AREAS, PREEXISTING = {}, set()
for a, v in (cfg.get('areas') or {}).items():
    AREAS[a] = v['title'] if isinstance(v, dict) else v
    if isinstance(v, dict) and v.get('preexisting'):
        PREEXISTING.add(a)

STATUS_ORDER = ['fixed', 'partly', 'planned', 'decision', 'open', 'legacy', 'accepted', 'data', 'bydesign']
STATUS_LABEL = {
    'fixed': 'Fixed', 'partly': 'Partly fixed', 'planned': 'Known solution (from a sibling project), to implement',
    'decision': 'Needs your decision', 'open': 'Not fixed (open)',
    'legacy': 'Same in the old app (accepted)', 'accepted': 'Accepted, as decided in a sibling project',
    'data': 'Data / deployment, not code', 'bydesign': 'By design / not a defect',
}
STATUS_SHORT = {'fixed': 'Fixed', 'partly': 'Partly fixed', 'planned': 'Planned', 'decision': 'Decision', 'open': 'Open',
                'legacy': 'Legacy', 'accepted': 'Accepted', 'data': 'Data', 'bydesign': 'By design'}
HIDE = set(cfg.get('hideStatuses') or [])
SEV_ORDER = {'high': 0, 'medium': 1, 'low': 2}
EFFORT = {'S': 'small (under 2 h)', 'M': 'medium (half a day to a day)', 'L': 'large'}

GROUPS = briefs.get('groups', {})
BRIEF_OF = {}
for gk, g in GROUPS.items():
    for m in g.get('members', []):
        BRIEF_OF[m] = dict(g, _gkey=re.sub(r'[^\w-]', '_', gk))
for fid, b in briefs.get('findings', {}).items():
    BRIEF_OF[fid] = b


def b64(p):
    return 'data:image/png;base64,' + base64.b64encode(open(p, 'rb').read()).decode() if os.path.exists(p) else None


def esc(s):
    return html.escape(str(s if s is not None else ''))


def area_of(fid):
    return fid.rsplit('-', 1)[0]


findings = []
for f in glob.glob(os.path.join(F, '*', '*.json')):
    if os.path.basename(f) == 'coverage.json':
        continue
    j = json.load(open(f, encoding='utf-8'))
    if 'id' not in j:
        continue
    d = os.path.dirname(f)
    j['_before'] = b64(os.path.join(d, j['id'] + '.before.png'))
    j['_after'] = b64(os.path.join(d, j['id'] + '.after.png'))
    j['_pairs'] = [(pr.get('caption', ''), b64(os.path.join(d, pr['before'])) if pr.get('before') else None,
                    b64(os.path.join(d, pr['after'])) if pr.get('after') else None) for pr in j.get('pairs') or []]
    st = status.get(j['id'], {'status': 'open', 'fix': ''})
    j['_status'] = st['status'] if st['status'] in STATUS_LABEL else 'open'
    j['_fix'] = st.get('fix', '')
    j['_issue'] = (BRIEF_OF.get(j['id']) or {}).get('issue') or st.get('issue') or ''
    j['_own'] = st.get('issue') or ''
    findings.append(j)

hidden = sorted(j['id'] for j in findings if j['_status'] in HIDE)
findings = [j for j in findings if j['_status'] not in HIDE]
if hidden:
    gone = set(hidden)
    for j in findings:
        j['_issue'] = '\n'.join(l for l in j['_issue'].split('\n') if not (m := re.match(r'- ([A-Z]+\d*-\d+):', l)) or m.group(1) not in gone)

findings.sort(key=lambda j: (STATUS_ORDER.index(j['_status']), SEV_ORDER.get(j.get('severity'), 3), j['id']))
ordered, placed = [], set()
for j in findings:
    if j['id'] in placed:
        continue
    gk = (BRIEF_OF.get(j['id']) or {}).get('_gkey')
    members = [m for m in findings if gk and (BRIEF_OF.get(m['id']) or {}).get('_gkey') == gk] or [j]
    for m in members:
        m['_group'] = gk if gk and len(members) > 1 else ''
        ordered.append(m)
        placed.add(m['id'])
findings = ordered

coverage = []
for f in sorted(glob.glob(os.path.join(F, '*', 'coverage.json'))):
    a = os.path.basename(os.path.dirname(f))
    for e in json.load(open(f, encoding='utf-8')):
        e['_agent'] = a
        coverage.append(e)

sev = Counter(j.get('severity') for j in findings if area_of(j['id']) not in PREEXISTING)
stc = Counter(j['_status'] for j in findings)
checkc = Counter(j.get('check') for j in findings)
cova = Counter(e['_agent'] for e in coverage)
fa = Counter(area_of(j['id']) for j in findings)
for a in sorted(set(cova) | set(fa)):
    AREAS.setdefault(a, '')
covc = Counter()
for e in coverage:
    for c, _, _ in CHECKS:
        v = str((e.get('checks') or {}).get(c, 'n/a'))
        covc['pass' if v == 'pass' else 'fail' if v.startswith('fail') else 'na'] += 1

DECISIONS_FILE = os.path.join(os.path.dirname(OUT), 'review-decisions.json')
preload = json.load(open(DECISIONS_FILE, encoding='utf-8')).get('decisions', {}) if os.path.exists(DECISIONS_FILE) else {}


def brief_out(b):
    if not b:
        return None
    m = re.match(r'Option (\d)', b.get('rec', ''))
    try:
        recn = int(b.get('recOption') or (m.group(1) if m else 0))
    except (TypeError, ValueError):
        recn = 0
    return {'title': b.get('title', ''), 'issue': b.get('issue', ''), 'options': b.get('options') or [], 'recn': recn,
            'rec': b.get('rec', ''), 'effort': EFFORT.get(b.get('effort'), b.get('effort') or ''), 'open': bool(b.get('open')),
            'reply': b.get('reply', '')}


IMG, data_findings, data_groups, data_briefs = {}, [], {}, {}
for j in findings:
    vp = j.get('viewport') or VPS[0]
    if j['_before']:
        IMG[j['id'] + ':b'] = j['_before']
    if j['_after']:
        IMG[j['id'] + ':a'] = j['_after']
    for n, (_, pb, pa) in enumerate(j['_pairs'], 1):
        if pb:
            IMG[f'{j["id"]}~{n}:b'] = pb
        if pa:
            IMG[f'{j["id"]}~{n}:a'] = pa
    desc = j.get('description') or ''
    data_findings.append({
        'id': j['id'], 'title': j.get('title', ''), 'page': j.get('page', ''), 'route': j.get('route', ''),
        'status': j['_status'], 'statusLabel': STATUS_LABEL[j['_status']], 'sev': j.get('severity') or '',
        'check': j.get('check') or '', 'checkTitle': CHECK_TITLE.get(j.get('check'), ''),
        'env': ' · '.join(str(x) for x in (j.get('tenant'), j.get('user'), j.get('module')) if x),
        'vp': f'{vp.get("width")}×{vp.get("height")}', 'area': AREAS.get(area_of(j['id']), ''), 'areaKey': area_of(j['id']),
        'issue': j['_issue'] or desc, 'desc': desc, 'own': j['_own'] or desc, 'fix': j['_fix'],
        'changed': j['_status'] in ('fixed', 'partly'),
        'measured': ', '.join(f'{k}: {v}' for k, v in (j.get('measurements') or {}).items()),
        'expected': j.get('expected') or '', 'cause': j.get('suspectedCause') or '',
        'also': '; '.join(map(str, j.get('alsoAffects') or [])), 'group': j['_group'],
        'shots': ([j.get('shotCaption') or 'Main'] + [c or f'Pair {n}' for n, (c, _, _) in enumerate(j['_pairs'], 1)]) if j['_pairs'] else [],
    })
    if j['_group']:
        if j['_group'] not in data_groups:
            data_groups[j['_group']] = brief_out(BRIEF_OF.get(j['id']))
    elif BRIEF_OF.get(j['id']):
        data_briefs[j['id']] = brief_out(BRIEF_OF[j['id']])

DATA = {'title': TITLE, 'key': KEY, 'findings': data_findings, 'groups': data_groups, 'briefs': data_briefs,
        'statusOrder': [s for s in STATUS_ORDER if stc[s]], 'statusShort': STATUS_SHORT,
        'lb': LBL_B, 'la': LBL_A, 'custom': 'afterLabel' in cfg, 'round': cfg.get('round')}

L = []
w = L.append
w(f'<header class="lv-hero"><div class="lv-eye">{esc(cfg.get("eyebrow", "UI sweep report"))}</div>')
w(f'<h1>{esc(TITLE)}</h1>')
if cfg.get('subtitle'):
    w(f'<p class="mut">{esc(cfg["subtitle"])}</p>')
w('<nav class="lv-toc"><a href="#lv-findings">Findings</a>')
if status.get('_files'):
    w('<a href="#lv-files">Changed files</a>')
if status.get('_notes'):
    w('<a href="#lv-notes">Notes</a>')
if SHOW_COVERAGE:
    w('<a href="#lv-method">Checks</a><a href="#lv-areas">Areas</a><a href="#lv-coverage">Coverage</a>')
w('</nav></header>')
w('<section class="lv-kpis">')
if SHOW_COVERAGE:
    w(f'<div class="lv-kpi"><b>{len(coverage)}</b><span>pages / states checked</span></div>')
w(f'<div class="lv-kpi"><b>{sum(sev.values())}</b><span>findings · {sev["high"]} high · {sev["medium"]} medium · {sev["low"]} low</span></div>')
for s in STATUS_ORDER:
    if stc[s]:
        w(f'<div class="lv-kpi k-{s}"><b>{stc[s]}</b><span>{STATUS_LABEL[s]}</span></div>')
w('</section>')
if findings:
    w('<div class="lv-bar" role="img" aria-label="Findings by status">')
    for s in STATUS_ORDER:
        if stc[s]:
            w(f'<i class="b-{s}" style="width:{100 * stc[s] / len(findings):.2f}%" title="{STATUS_LABEL[s]}: {stc[s]}"></i>')
    w('</div><div class="lv-legend">')
    for s in STATUS_ORDER:
        if stc[s]:
            w(f'<span><i class="b-{s}"></i>{STATUS_SHORT[s]} {stc[s]}</span>')
    w('</div>')
w(f'<h2 id="lv-findings">Findings <span class="n">{len(findings)}</span></h2>')
w('<div class="lv-tools"><span class="rv-seg" id="lsf"><button type="button" data-s="all" aria-pressed="true">All</button>')
for s in STATUS_ORDER:
    if stc[s]:
        w(f'<button type="button" data-s="{s}" aria-pressed="false">{STATUS_SHORT[s]} {stc[s]}</button>')
w('</span><span class="rv-seg" id="ldf"><button type="button" data-d="all" aria-pressed="true">Any decision</button><button type="button" data-d="undecided" aria-pressed="false">Undecided</button>'
  '<button type="button" data-d="rework" aria-pressed="false">Comment sent</button><button type="button" data-d="commented" aria-pressed="false">Commented</button>'
  '<button type="button" data-d="approved" aria-pressed="false">Approved</button><button type="button" data-d="q" aria-pressed="false">Open questions</button></span>'
  '<label class="lv-chk"><input type="checkbox" id="lhide"> Hide approved</label><span class="sp"></span><span class="mut" id="lcount"></span>'
  '<button class="rv-ghost" type="button" id="limp">Import</button><button class="rv-ghost" type="button" id="lcopy" title="Copy sent comments, comments and approved options as text">Copy summary</button></div>'
  '<div class="lv-cards" id="lcards"></div>')

if status.get('_files'):
    w(f'<h2 id="lv-files">Changed files <span class="n">{len(status["_files"])}</span></h2><div class="lv-panel lv-tw"><table><tr><th>File</th><th>Change</th></tr>')
    for fpath, what in status['_files']:
        w(f'<tr><td><code>{esc(fpath)}</code></td><td>{esc(what)}</td></tr>')
    w('</table></div>')
if status.get('_notes'):
    w('<h2 id="lv-notes">Verification and notes</h2><div class="lv-panel"><ul class="lv-notes">')
    for t in status['_notes']:
        w(f'<li>{esc(t)}</li>')
    w('</ul></div>')
LIST_END = len(L)
w('<h2 id="lv-method">How it was checked</h2>')
w(f'<details class="lv-sec lv-panel"><summary>The {len(CHECKS)} checks applied to every page and state <span class="n">pass {covc["pass"]} · fail {covc["fail"]} · n/a {covc["na"]}</span></summary>'
  '<p class="lv-note mut">Each candidate was first measured in the DOM (bounding boxes, scroll/client widths, computed styles, image requests) and then confirmed on a screenshot. '
  'Only defects confirmed both ways were reported. One finding per root cause; other places with the same cause are listed under "Also affects".</p>'
  '<div class="lv-tw"><table><tr><th>Code</th><th>Check</th><th>Exact criterion</th><th>Findings</th></tr>')
for c, t, d in CHECKS:
    w(f'<tr><td><b>{c}</b></td><td>{esc(t)}</td><td>{esc(d)}</td><td class="num">{checkc.get(c, 0)}</td></tr>')
w('</table></div></details>')
w(f'<details class="lv-sec lv-panel" id="lv-areas"><summary>Areas <span class="n">{len(AREAS)}</span></summary><div class="lv-tw"><table><tr><th>Area</th><th>Scope</th><th>Pages/states</th><th>Findings</th></tr>')
for a, t in AREAS.items():
    w(f'<tr><td><b>{esc(a)}</b></td><td>{esc(t)}</td><td class="num">{cova.get(a, 0)}</td><td class="num">{fa.get(a, 0)}</td></tr>')
w('</table></div></details>')
w(f'<details class="lv-sec lv-panel" id="lv-coverage"><summary>Coverage: every page/state and the result of each check <span class="n">{len(coverage)} rows</span></summary>'
  '<div class="lv-ctool"><span class="rv-seg" id="ltf"><button type="button" data-t="all" aria-pressed="true">All tenants</button>')
for t in sorted({e.get('tenant') for e in coverage if e.get('tenant')}):
    w(f'<button type="button" data-t="{esc(t)}" aria-pressed="false">{esc(t)}</button>')
w('</span></div><div class="lv-cov"><table><tr><th>Area</th><th>Tenant</th><th>User</th><th>Module</th><th>Page</th><th>State</th><th>Viewports</th>')
for c, _, _ in CHECKS:
    w(f'<th>{c}</th>')
w('<th>Notes</th></tr>')
for e in coverage:
    w(f'<tr data-t="{esc(e.get("tenant"))}"><td>{esc(e["_agent"])}</td><td>{esc(e.get("tenant"))}</td><td>{esc(e.get("user"))}</td><td>{esc(e.get("module"))}</td>'
      f'<td>{esc(e.get("page"))}</td><td>{esc(e.get("state"))}</td><td>{esc(", ".join(e.get("viewports") or []))}</td>')
    for c, _, _ in CHECKS:
        v = str((e.get('checks') or {}).get(c, 'n/a'))
        cls = 'pass' if v == 'pass' else 'fail' if v.startswith('fail') else 'na'
        ids = re.findall(r'[A-Z][A-Z0-9]*-\d+', v) if cls == 'fail' else []
        txt = ' '.join(f'<a href="#{i}" data-fid="{i}">{i}</a>' for i in ids) if ids else esc(v)
        w(f'<td class="{cls}">{txt}</td>')
    w(f'<td>{esc(e.get("notes"))}</td></tr>')
w('</table></div></details>')
if not SHOW_COVERAGE:
    del L[LIST_END:]
w(f'<footer class="lv-foot">Generated {datetime.datetime.now():%Y-%m-%d %H:%M} by gen-report.py · served by serve-report.py, decisions are saved to report/review-decisions.json; opened as a file, they stay in this browser</footer>')
LIST_HTML = ''.join(L)

LIGHT = ('--bg:#F5F6F8;--surface:#FFFFFF;--soft:#EEF0F4;--side:#FBFBFC;--line:#E3E6EB;--line2:#D5DAE2;--ink:#18202C;--ink2:#3E4757;--mut:#5B6576;'
         '--acc:#2353D3;--accbg:#E8EEFC;--accsoft:#F3F6FE;--cur:#E8EEFC;--ok:#17784A;--okbg:#E3F4EA;--okfg:#12613B;--onok:#FFFFFF;'
         '--warn:#C2540F;--warnbg:#FDF1E3;--warnfg:#8A4108;--onwarn:#FFFFFF;--medbg:#FFF4DB;--medfg:#7A5000;--highbg:#FDE8E7;--highfg:#9F1C14;'
         '--infobg:#E6EEFE;--infofg:#1D4FB8;--shotbg:#E9ECF1;--bar:rgba(255,255,255,.94);--toast:#18202C;--toastfg:#FFFFFF;--idbg:#18202C;--idfg:#FFFFFF;'
         '--ring:#B8BFCB;--segon:#FFFFFF;--apbg:#17784A;--apfg:#FFFFFF;--rwon:#C2540F;--onrw:#FFFFFF;--imgline:rgba(16,24,40,.12);'
         '--shadow:0 1px 2px rgba(16,24,40,.12);--card:0 1px 2px rgba(16,24,40,.05),0 2px 8px rgba(16,24,40,.05);'
         '--amb:#C98A12;--ambfg:#8A5A00;--ambbg:#FDF3DC;--ambline:#EBCB85;--onacc:#FFFFFF;--pop:#FFFFFF;--popline:#D5DAE2;--popshadow:0 12px 32px rgba(16,24,40,.16);'
         '--boxbg:#F7F8FA;--track:#E3E6EB;--figbg:#FFFFFF;--scrim:rgba(16,24,40,.35);color-scheme:light')
DARK = ('--bg:#191919;--surface:#202020;--soft:#2A2A2A;--side:#1D1D1D;--line:#2F2F2F;--line2:#3A3A3A;--ink:#E6E6E4;--ink2:#BDBDBA;--mut:#9B9A97;'
        '--acc:#5AA2D6;--accbg:#22323E;--accsoft:#1F262C;--cur:#2C2C2C;--ok:#58B08A;--okbg:#22382C;--okfg:#8CCBA8;--onok:#191919;'
        '--warn:#D9853B;--warnbg:#3A2B1F;--warnfg:#E8AE78;--onwarn:#191919;--medbg:#38301C;--medfg:#D8B868;--highbg:#3B2221;--highfg:#F0938A;'
        '--infobg:#1E2A36;--infofg:#8CB8DE;--shotbg:#161616;--bar:rgba(29,29,29,.96);--toast:#2F2F2F;--toastfg:#E6E6E4;--idbg:#2F2F2F;--idfg:#E6E6E4;'
        '--ring:#5A5A58;--segon:#3A3A3A;--apbg:#2F6B4F;--apfg:#EEF6F1;--rwon:#7A4320;--onrw:#F6E6D8;--imgline:rgba(255,255,255,.08);'
        '--shadow:none;--card:none;'
        '--amb:#E0A849;--ambfg:#E8BE6E;--ambbg:#3A2C12;--ambline:#5A4318;--onacc:#10202C;--pop:#262626;--popline:#3A3A3A;--popshadow:0 14px 40px rgba(0,0,0,.55);'
        '--boxbg:#232323;--track:#2E2E2E;--figbg:#222222;--scrim:rgba(0,0,0,.55);color-scheme:dark')

PAGE = r'''<!doctype html><html lang="__LANG__" data-theme="auto"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__PTITLE__</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@500;600&display=swap" rel="stylesheet">
<style>
:root{__LIGHT__}
:root[data-theme=dark]{__DARK__}
@media (prefers-color-scheme:dark){:root[data-theme=auto]{__DARK__}}
*{box-sizing:border-box}html,body{margin:0}[hidden]{display:none!important}
body{background:var(--bg);color:var(--ink);font:15px/1.6 Inter,"Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,sans-serif;-webkit-font-smoothing:antialiased}
button,input,textarea,select{font:inherit;color:inherit}button:focus:not(:focus-visible){outline:none}button:focus-visible{outline:2px solid var(--acc);outline-offset:2px}a{color:var(--acc);text-decoration:none}a:hover{text-decoration:underline}
code{font:12.5px/1.4 "JetBrains Mono",ui-monospace,Consolas,monospace;background:var(--soft);border-radius:4px;padding:1px 5px;overflow-wrap:anywhere}
.mut{color:var(--mut)}.sp{flex:1}
#app{display:flex;flex-direction:column;min-height:100vh}
body.m-review{overflow:hidden}body.m-review #app{height:100vh}
body.m-list #review,body.m-list #ask,body.m-review #list{display:none}
a.rv-ib{color:inherit;text-decoration:none}
.rv-top{position:sticky;top:0;z-index:8;flex:none;height:60px;display:flex;align-items:center;gap:12px;padding:0 16px;background:var(--bar);border-bottom:1px solid var(--line);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px)}
.rv-ib{flex:none;position:relative;width:36px;height:36px;display:inline-flex;align-items:center;justify-content:center;border:0;background:transparent;color:var(--ink2);border-radius:9px;cursor:pointer;padding:0}
.rv-ib:hover:not(:disabled),.rv-ib[aria-expanded=true],.rv-ib[aria-pressed=true]{background:var(--soft);color:var(--ink)}.rv-ib:disabled{opacity:.35;cursor:default}.rv-ib.sm{width:32px;height:32px}
.rv-ib.warn:after{content:"";position:absolute;top:6px;right:6px;width:7px;height:7px;border-radius:50%;background:var(--amb)}
.rv-qm{font-size:15px;font-weight:700;line-height:1}
.rv-ghost{border:1px solid var(--line2);background:var(--surface);color:var(--ink);border-radius:8px;padding:7px 12px;font-size:13.5px;font-weight:500;cursor:pointer;white-space:nowrap}
.rv-ghost:hover{background:var(--soft);color:var(--ink)}
.rv-btn{flex:none;height:36px;padding:0 16px;border:0;border-radius:9px;background:var(--soft);color:var(--ink);font-size:13.5px;font-weight:600;cursor:pointer;white-space:nowrap}.rv-btn:hover{background:var(--line2)}
.rv-seg{display:inline-flex;flex-wrap:wrap;background:var(--soft);border-radius:9px;padding:3px;gap:1px;flex:none}
.rv-seg button{border:0;border-radius:7px;padding:4px 11px;font-size:12.5px;font-weight:500;cursor:pointer;background:transparent;color:var(--mut);white-space:nowrap}
.rv-seg button:hover:not(:disabled){color:var(--ink)}
.rv-seg button[aria-pressed=true]{background:var(--segon);color:var(--ink);box-shadow:var(--shadow)}
.rv-seg button:disabled{color:var(--ring);cursor:default}
.rv-tabs{flex:0 1 auto;flex-wrap:nowrap;min-width:64px;max-width:100%;overflow:hidden}.rv-tabs button{flex:0 1 auto;min-width:4.6em;max-width:130px;overflow:hidden;text-overflow:ellipsis}
.rv-rows,.rv-card,.rv-figbody,#askmsgs{scrollbar-width:thin;scrollbar-color:var(--line2) transparent}
kbd{display:inline-block;min-width:18px;padding:0 5px;border-radius:4px;border:1px solid var(--line2);border-bottom-width:2px;background:var(--surface);color:var(--mut);font:500 11px/1.5 "JetBrains Mono",ui-monospace,Consolas,monospace;text-align:center;white-space:nowrap;vertical-align:middle}
.rv-seg kbd{border:0;background:none;padding:0 0 0 3px;min-width:0;opacity:.75;color:inherit}.rv-dec kbd{background:transparent;border-color:currentColor;color:inherit;opacity:.7}
.rv-ttl{flex:0 1 auto;min-width:0;display:flex;align-items:baseline;gap:12px}
.rv-ttl b{min-width:0;font-weight:600;font-size:15px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.rv-ttl>span{flex:none;font-size:13.5px;color:var(--mut);white-space:nowrap}
.rv-jk{display:inline-flex;gap:3px;align-self:center}
.rv-prog{flex:0 1 330px;min-width:220px;display:flex;flex-direction:column;gap:6px;padding:8px 12px 9px;border-radius:10px;background:var(--boxbg);border:1px solid var(--line)}
.rv-progt{display:flex;align-items:baseline;gap:5px;font-size:13px;color:var(--mut);white-space:nowrap}.rv-progt b{font-weight:650;color:var(--ink);font-variant-numeric:tabular-nums}
.rv-leg{margin-left:auto;display:flex;gap:10px;font-size:12px;font-weight:600;color:var(--ink2);font-variant-numeric:tabular-nums}.rv-leg span{display:inline-flex;align-items:center;gap:4px;cursor:default}
.rv-pbar{display:flex;gap:2px;height:6px;border-radius:3px;overflow:hidden;background:var(--track)}.rv-pbar i{display:block;min-width:0;transition:flex-grow .25s}
.rv-d{flex:none;display:inline-block;width:7px;height:7px;border-radius:50%;box-sizing:border-box}
.dk-approved,.bk-approved{background:var(--ok)}.dk-rework,.bk-rework{background:var(--amb)}.dk-commented,.bk-commented{background:var(--acc)}.dk-undecided{border:1.5px solid var(--ring)}.bk-undecided{background:var(--track)}
#menu{position:fixed;top:56px;right:16px;z-index:20;width:280px;max-width:calc(100vw - 32px);padding:6px;border-radius:10px;background:var(--pop);border:1px solid var(--popline);box-shadow:var(--popshadow)}
.rv-mlab{padding:6px 10px 4px;font-size:12px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--mut)}
.rv-mi{display:flex;align-items:center;gap:10px;width:100%;border:0;border-radius:6px;padding:7px 10px;background:none;color:var(--ink);font-size:13.5px;text-align:left;cursor:pointer}
.rv-mi:hover,.rv-mi:focus-visible{background:var(--soft);outline:none}.rv-mi .mk{flex:none;width:15px;display:inline-flex;justify-content:center;color:var(--acc)}.rv-mi kbd{margin-left:auto}.rv-mi.rv-show-md{display:none}
.rv-msep{height:1px;background:var(--popline);margin:6px 4px}
#msync{display:flex;gap:8px;align-items:flex-start;padding:6px 10px;font-size:12.5px;line-height:1.45;color:var(--mut)}#msync svg{flex:none;margin-top:2px}#msync.ok{color:var(--okfg)}#msync.warn{color:var(--ambfg)}
#review{flex:1;min-height:0;display:flex;position:relative}
.rv-scrim{display:none}
.rv-lbl{font-size:12px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--mut)}
#rail{flex:none;width:300px;display:flex;flex-direction:column;min-height:0;background:var(--side);border-right:1px solid var(--line)}
.rv-rx{flex:1;min-height:0;display:flex;flex-direction:column}
.rv-rh{flex:none;display:flex;gap:6px;padding:14px 14px 4px}
.rv-rfind{flex:1;min-width:0;height:34px;padding:0 12px;border-radius:9px;border:1px solid transparent;background:var(--soft);color:var(--ink);font-size:14px}.rv-rfind::placeholder{color:var(--mut)}.rv-rfind:focus{outline:2px solid var(--acc);outline-offset:-1px}
.rv-rows{flex:1;min-height:0;overflow-y:auto;padding:0 14px 20px}
.rv-gh{position:sticky;top:0;z-index:1;display:flex;padding:14px 10px 6px;background:var(--side);font-size:12px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--mut)}.rv-gh span:last-child{margin-left:auto;font-weight:500;letter-spacing:0;font-variant-numeric:tabular-nums}
.rv-row{display:flex;align-items:center;gap:12px;width:100%;border:0;border-radius:9px;padding:8px 10px;background:transparent;color:var(--mut);font-size:14px;font-weight:500;text-align:left;cursor:pointer}
.rv-row.k-undecided{color:var(--ink)}.rv-row:hover{background:var(--soft)}.rv-row[aria-current=step]{background:var(--cur);color:var(--ink)}
.rv-row .rv-d{width:8px;height:8px}.rv-rt{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.rv-rq{flex:none;font-size:12.5px;font-weight:700;color:var(--ambfg)}
.rv-strip{display:none;flex:1;min-height:0;flex-direction:column;align-items:center}
.rv-dots{flex:1;min-height:0;width:100%;overflow-y:auto;display:flex;flex-direction:column;align-items:center;gap:4px;padding:14px 0;scrollbar-width:none}
.rv-sd{flex:none;width:40px;height:22px;border:0;border-radius:6px;padding:0;background:transparent;display:grid;place-items:center;cursor:pointer}.rv-sd:hover{background:var(--soft)}.rv-sd[aria-current=step]{background:var(--cur);box-shadow:inset 0 0 0 1px var(--line2)}.rv-sd .rv-d{width:9px;height:9px}
.rv-sn{flex:none;padding:8px 0 14px;font:600 11px/1 "JetBrains Mono",Consolas,monospace;color:var(--mut)}
body.rail-min #rail{width:56px}body.rail-min .rv-rx{display:none}body.rail-min .rv-strip{display:flex}
.rv-confetti{position:fixed;inset:0;pointer-events:none;overflow:hidden;z-index:9999}.rv-confetti i{position:absolute;top:-14px;width:8px;height:12px;border-radius:2px;animation:rv-fall linear forwards}@keyframes rv-fall{to{transform:translate(var(--dx),105vh) rotate(var(--r))}}
#rcol{flex:1;min-width:0;display:flex;flex-direction:column;position:relative}
#rmain{flex:1;min-width:0;min-height:0;overflow-y:auto;padding:24px 32px 40px}
.rv-art{max-width:1040px;margin:0 auto;display:grid;grid-template-columns:minmax(0,1fr);grid-template-areas:"card" "shot";row-gap:20px}
.rv-card{grid-area:card;min-width:0;display:flex;flex-direction:column;background:var(--surface);border:1px solid var(--line);border-radius:12px;box-shadow:var(--card)}
.rv-cb{flex:1 0 auto;display:flex;flex-direction:column;gap:16px;padding:22px 24px}.rv-cb>*{margin-top:0;margin-bottom:0}.rv-cb>.rv-det{border-top:0;padding-top:0}
.rv-foot{position:sticky;bottom:0;z-index:2;flex:none;display:flex;flex-direction:column;gap:10px;padding:14px 24px 18px;background:var(--surface);border-top:1px solid var(--line);border-radius:0 0 12px 12px}
.rv-shot{grid-area:shot;min-width:0}
.rv-meta{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 7px;font-size:13px;color:var(--mut)}
.rv-mid{font:600 12.5px/1.5 "JetBrains Mono",Consolas,monospace;color:var(--ink2)}
.tx-high{color:var(--highfg)}.tx-medium{color:var(--medfg)}.tx-low{color:var(--mut)}.tx-ok{color:var(--okfg)}.tx-info{color:var(--infofg)}.tx-amb{color:var(--ambfg)}.tx-acc{color:var(--acc)}.tx-n{color:var(--ink2)}
.rv-mdec{font-weight:600}.rv-mdec button{border:0;background:none;padding:0 0 0 6px;color:var(--mut);font-size:12.5px;font-weight:500;text-decoration:underline;cursor:pointer}.rv-mdec button:hover{color:var(--ink)}
.rv-area{font-size:13px;color:var(--mut);margin-bottom:12px}
.rv-h1{margin:0;font-size:23px;line-height:1.3;font-weight:650;letter-spacing:-.01em;text-wrap:balance}
.rv-where{margin-top:6px;font-size:13.5px;color:var(--mut);display:flex;flex-wrap:wrap;gap:2px 14px}
.rv-members{margin-top:12px;display:flex;flex-wrap:wrap;align-items:center;gap:6px;font-size:13px;color:var(--ink2)}
.rv-members button{font:600 12px/1.5 "JetBrains Mono",Consolas,monospace;padding:1px 7px;border-radius:5px;background:var(--soft);color:var(--ink2);border:1px solid transparent;cursor:pointer}
.rv-members button[aria-pressed=true]{border-color:var(--acc);color:var(--acc)}
.rv-sect{margin-top:18px}
.rv-issue{margin:6px 0 0;font-size:17px;line-height:1.65;max-width:72ch}.rv-issue p,.rv-issue ul{margin:0 0 .7em}.rv-issue>:last-child{margin-bottom:0}.rv-issue ul{padding-left:1.25em}.rv-issue li{margin:.2em 0}.rv-issue li::marker{color:var(--mut)}
.rv-issue .rv-q{padding:8px 12px;border-radius:8px;background:var(--warnbg);color:var(--ink)}.rv-issue .rv-q b{color:var(--warnfg)}
.rv-reply{padding:12px 14px;border-radius:10px;background:var(--infobg)}.rv-reply .rv-lbl{color:var(--infofg);margin-bottom:6px}
.rv-reply p{margin:0;font-size:14px;line-height:1.55;white-space:pre-line;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}.rv-reply.all p{display:block}
.rv-more{margin-top:6px;border:0;padding:0;background:none;color:var(--infofg);font-size:13px;font-weight:600;cursor:pointer}
.rv-chg{font-size:13.5px;line-height:1.5;color:var(--okfg)}.rv-chg.so{color:var(--ink2)}.rv-chg b{font-weight:600}
.rv-fig{margin:0;background:var(--surface);border:1px solid var(--line);border-radius:12px;overflow:hidden;display:flex;flex-direction:column;box-shadow:var(--card)}
.rv-figbar{flex:none;display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:8px;border-bottom:1px solid var(--line)}body.compact .rv-figbar{flex-wrap:nowrap}
.rv-lay{display:inline-flex;align-items:center;gap:2px}
.rv-cap{flex:none;padding:8px 14px;border-bottom:1px solid var(--line);font-size:13.5px;color:var(--ink2)}.rv-cap .rv-cid{font:600 12px/1 "JetBrains Mono",Consolas,monospace;color:var(--acc);margin-right:6px}
.rv-figbody{flex:1;min-height:0;display:flex;flex-wrap:wrap;align-items:flex-start;align-content:flex-start;gap:16px;padding:16px;background:var(--shotbg);overflow:auto}
.rv-pane{flex:1 1 280px;min-width:0;margin:0;background:var(--figbg);border:1px solid var(--line);border-radius:8px;overflow:hidden}
.rv-pane figcaption{padding:8px 12px;border-bottom:1px solid var(--line);font-size:12px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rv-shotbtn{display:block;width:100%;border:0;padding:10px;background:transparent;cursor:zoom-in}
.rv-img{display:block;max-width:100%;height:auto;margin:0 auto;border-radius:4px;background:#FFFFFF;box-shadow:0 0 0 1px var(--imgline)}
.rv-noimg{margin:10px;border:1px dashed var(--line2);border-radius:8px;height:160px;display:flex;align-items:center;justify-content:center;color:var(--mut);font-size:14px;text-align:center;padding:0 16px}
.rv-figbody.lay-row{flex-wrap:nowrap}.rv-figbody.lay-row .rv-pane{flex:1 1 0}
.rv-figbody.lay-col{flex-direction:column;flex-wrap:nowrap;align-items:stretch}.rv-figbody.lay-col .rv-pane{flex:none;width:100%}
.rv-figbody.lay-one .rv-pane{flex:1 1 100%}
.rv-h2{margin:0;font-size:16px;font-weight:600}
.rv-opts{margin-top:10px;display:flex;flex-direction:column;gap:6px}
.rv-opt{display:flex;gap:12px;align-items:flex-start;width:100%;text-align:left;cursor:pointer;border-radius:10px;padding:12px 14px;border:1px solid var(--line);background:var(--surface);color:var(--ink);font-size:15px;line-height:1.5}
.rv-opt:hover{border-color:var(--line2);background:var(--soft)}.rv-opt[aria-pressed=true]{border-color:var(--acc);background:var(--accsoft)}
.rv-radio{flex:none;width:18px;height:18px;margin-top:2px;border-radius:50%;border:1.5px solid var(--ring);background:var(--surface);display:flex;align-items:center;justify-content:center}
.rv-opt[aria-pressed=true] .rv-radio{border-color:var(--acc)}.rv-opt[aria-pressed=true] .rv-radio:after{content:"";width:8px;height:8px;border-radius:50%;background:var(--acc)}
.rv-opt .t{flex:1;min-width:0}.rv-rec{flex:none;font-size:11.5px;font-weight:500;color:var(--okfg);background:var(--okbg);border-radius:5px;padding:1px 8px;margin-top:1px}
.rv-why{margin:10px 0 0;font-size:14px;color:var(--ink2);max-width:80ch}.rv-why b{color:var(--ink);font-weight:600}
.rv-det{margin-top:16px;border-top:1px solid var(--line);padding-top:10px}.rv-det summary{cursor:pointer;font-size:13.5px;color:var(--mut);font-weight:500;width:max-content}.rv-det summary:hover{color:var(--ink)}
.rv-det dl{display:grid;grid-template-columns:130px minmax(0,1fr);gap:4px 14px;margin:10px 0 0;font-size:13.5px}.rv-det dt{color:var(--mut)}.rv-det dd{margin:0;overflow-wrap:anywhere}
.rv-recl{display:block;margin-top:2px;font-size:12.5px;color:var(--okfg)}
.rv-ta{display:block;width:100%;min-height:44px;max-height:180px;field-sizing:content;resize:none;border:1px solid var(--line2);border-radius:10px;background:var(--bg);color:var(--ink);font-size:14.5px;line-height:1.55;padding:10px 12px;overflow-wrap:anywhere}
.rv-ta::placeholder,#askq::placeholder{color:var(--mut)}.rv-ta:focus{outline:2px solid var(--acc);outline-offset:-1px;border-color:transparent}
.rv-fr{display:flex;flex-wrap:wrap;align-items:center;gap:8px}.rv-btns{display:flex;gap:8px;margin-left:auto}.rv-hint{font-size:12px;color:var(--mut)}
.rv-dec{flex:none;height:38px;display:inline-flex;align-items:center;justify-content:center;gap:7px;padding:0 14px;border-radius:9px;font-size:14px;font-weight:600;white-space:nowrap;cursor:pointer}
.rv-dec:hover{filter:brightness(1.08)}
.rv-dec.cm{border:1px solid var(--ambline);background:var(--ambbg);color:var(--ambfg)}.rv-dec.cm[aria-disabled=true]{opacity:.6}.rv-dec.cm.on{border-color:var(--amb);box-shadow:0 0 0 3px var(--ambbg)}
.rv-dec.ap{border:1px solid var(--apbg);background:var(--apbg);color:var(--apfg)}.rv-dec.ap.on{box-shadow:0 0 0 3px var(--okbg)}
#ask{position:absolute;right:40px;bottom:32px;z-index:5;display:flex;flex-direction:column;align-items:flex-end;gap:8px;max-width:calc(100% - 32px);pointer-events:none}#ask>*{pointer-events:auto}
#askform{width:420px;max-width:100%;display:flex;align-items:flex-end;gap:10px;padding:7px 7px 7px 16px;border-radius:24px;background:var(--pop);border:1px solid var(--popline);box-shadow:var(--popshadow)}
#askform:focus-within{border-color:var(--acc)}#askform>svg{flex:none;margin-bottom:10px;color:var(--infofg)}
#askq{flex:1;min-width:0;min-height:36px;max-height:160px;field-sizing:content;resize:none;border:0;background:none;color:var(--ink);padding:7px 0;font-size:14.5px;line-height:1.55}#askq:focus{outline:none}
#askform>kbd{margin-bottom:9px}#askform:focus-within>kbd{display:none}
.rv-badge{flex:none;margin-bottom:8px;border:0;padding:2px 8px;border-radius:99px;background:var(--infobg);color:var(--infofg);font-size:11.5px;font-weight:600;white-space:nowrap;cursor:pointer}
#asksend{flex:none;width:36px;height:36px;border:0;border-radius:50%;background:var(--acc);color:var(--onacc);display:grid;place-items:center;cursor:pointer;padding:0}#asksend.stop{background:var(--soft);color:var(--ink)}
body.has-ask:not(.compact) #rmain{padding-bottom:110px}body.has-ask.compact .rv-figbody{padding-bottom:88px}
#askthread{display:flex;flex-direction:column;max-height:min(52vh,560px);margin-bottom:8px;background:var(--surface);border:1px solid var(--line2);border-radius:14px;box-shadow:0 12px 36px rgba(0,0,0,.22)}
.ask-h{display:flex;align-items:center;gap:10px;padding:8px 16px 2px}.ask-h .rv-ib{width:30px;height:30px}
#askmsgs{overflow-y:auto;padding:6px 16px 10px;display:flex;flex-direction:column;gap:10px}
.am{font-size:14.5px;line-height:1.6;overflow-wrap:anywhere}
.am.u{align-self:flex-end;max-width:min(760px,88%);background:var(--accbg);border-radius:12px 12px 4px 12px;padding:7px 12px}
.am.u button{border:0;background:var(--idbg);color:var(--idfg);border-radius:5px;padding:0 6px;margin-right:6px;font:600 11.5px/1.7 "JetBrains Mono",Consolas,monospace;cursor:pointer}
.am.a{align-self:flex-start;max-width:min(980px,96%);background:var(--bg);border:1px solid var(--line);border-radius:12px 12px 12px 4px;padding:10px 14px}
.am.a p{margin:0 0 8px}.am.a>:last-child{margin-bottom:0}.am.a ul,.am.a ol{margin:0 0 8px;padding-left:22px}.am.a li{margin:2px 0}
.am.a pre{margin:0 0 8px;padding:8px 10px;background:var(--soft);border-radius:6px;overflow-x:auto;font:12.5px/1.45 "JetBrains Mono",Consolas,monospace;white-space:pre}
.am.a table{border-collapse:collapse;margin:0 0 8px;font-size:13.5px}.am.a td,.am.a th{border:1px solid var(--line2);padding:3px 8px;text-align:left;vertical-align:top}
.am.p{color:var(--mut);font-size:13px}.am.p::before{content:"";display:inline-block;width:8px;height:8px;margin-right:8px;border-radius:50%;background:var(--acc);animation:askp 1s ease-in-out infinite alternate}
@keyframes askp{from{opacity:.25}to{opacity:1}}
.am.s{align-self:stretch;border:1px dashed var(--ok);background:var(--okbg);border-radius:10px;padding:8px 12px;font-size:14px}.am.s p{margin:0 0 6px}.am.s>:last-child{margin-bottom:0}.am-sh{font-size:12.5px;font-weight:600;color:var(--okfg);margin-bottom:4px}
#askbox{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:6px 16px 8px;border-bottom:1px solid var(--line)}
#asknote{flex:1 1 260px;min-width:0;border:1px solid var(--line2);border-radius:8px;background:var(--surface);color:var(--ink);padding:7px 12px;font-size:14px}
#askbox .rv-pri{border:0;border-radius:8px;background:var(--acc);color:var(--surface);padding:7px 14px;font-size:13.5px;font-weight:600;cursor:pointer}#askbox button:disabled,#askqueue button:disabled{opacity:.5;cursor:default}
#askqueue{padding:6px 16px 8px;border-bottom:1px solid var(--line);display:flex;flex-direction:column;gap:6px;max-height:40%;overflow-y:auto}
.aq-h{display:flex;align-items:center;gap:8px}.aq{border:1px solid var(--line);border-radius:8px;padding:6px 10px;font-size:13.5px;background:var(--bg)}
.aq summary{cursor:pointer;display:flex;align-items:center;gap:8px;list-style:none}.aq summary::-webkit-details-marker{display:none}.aq summary b{font:600 11.5px/1.7 "JetBrains Mono",Consolas,monospace}
.aq-t{margin-top:6px}.aq-t p{margin:0 0 6px}.aq button{margin-left:auto;border:0;background:none;color:var(--mut);cursor:pointer;font-size:12.5px}.aq button:hover{color:var(--highfg)}
#askqueue .rv-pri{border:0;border-radius:8px;background:var(--acc);color:var(--surface);padding:6px 14px;font-size:13.5px;font-weight:600;cursor:pointer}
.am.e{align-self:flex-start;background:var(--highbg);color:var(--highfg);border-radius:10px;padding:7px 12px;font-size:14px}
#askthread{width:min(760px,calc(100vw - 80px))}
.rv-kbd{font:500 11px/1 "JetBrains Mono",Consolas,monospace;opacity:.7}
#toast{position:fixed;left:50%;bottom:var(--toastb,24px);transform:translateX(-50%);z-index:20;display:flex;align-items:center;gap:12px;padding:8px 8px 8px 16px;border-radius:10px;background:var(--toast);color:var(--toastfg);border:1px solid var(--line2);font-size:14px;box-shadow:0 10px 30px rgba(0,0,0,.28);max-width:calc(100vw - 32px)}
#toast #tmsg{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#toast button{flex:none;border:0;cursor:pointer}#tundo{border-radius:6px;padding:6px 12px;font-size:13.5px;font-weight:600;background:var(--toastfg);color:var(--toast)}
#tclose{background:transparent;color:inherit;opacity:.7;font-size:18px;line-height:1;padding:4px 6px}
#help{position:fixed;inset:0;z-index:25;display:grid;place-items:center;padding:16px;background:var(--scrim)}
.rv-hbox{width:min(780px,100%);max-height:calc(100vh - 32px);overflow:auto;background:var(--pop);border:1px solid var(--popline);border-radius:12px;box-shadow:var(--popshadow);padding:18px 22px 22px}
.rv-hh{display:flex;align-items:center;gap:10px;margin-bottom:14px}.rv-hh h3{margin:0;font-size:16px;font-weight:600}
.rv-hg{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:20px 32px}
.rv-hg h4{margin:0 0 8px;font-size:12px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--mut)}
.rv-hg dl{display:grid;grid-template-columns:auto 1fr;gap:7px 12px;margin:0;font-size:13.5px;align-items:baseline}.rv-hg dt{white-space:nowrap}.rv-hg dd{margin:0;color:var(--ink2)}
#zoom{position:fixed;inset:0;z-index:30;background:rgba(10,10,10,.94);display:flex;flex-direction:column;color:#E6E6E4}
.zbar{flex:none;display:flex;align-items:center;gap:12px;padding:10px 16px;font-size:14px}
.zbar .rv-seg{background:rgba(255,255,255,.1)}.zbar .rv-seg button{color:#BDBDBA}.zbar .rv-seg button[aria-pressed=true]{background:rgba(255,255,255,.18);color:#fff}
.zbar .zb{border:1px solid rgba(255,255,255,.28);background:transparent;color:#E6E6E4;border-radius:6px;padding:5px 12px;font-size:13.5px;cursor:pointer}.zbar .zb:hover{background:rgba(255,255,255,.08)}
#zvp{flex:1;position:relative;overflow:hidden;cursor:grab;touch-action:none}#zvp.drag{cursor:grabbing}
#zimg{position:absolute;left:0;top:0;transform-origin:0 0;max-width:none;background:#fff;border-radius:4px;user-select:none;-webkit-user-drag:none}
body.compact #rmain{overflow:hidden;padding:20px 24px 16px}
body.compact .rv-art{max-width:none;height:100%;grid-template-columns:minmax(300px,var(--split,40%)) 14px minmax(0,1fr);grid-template-areas:"card gut shot";grid-template-rows:minmax(0,1fr);column-gap:3px}
body.compact .rv-card{min-height:0;overflow-y:auto;overscroll-behavior:contain}
body.compact .rv-shot{min-height:0}body.compact .rv-fig{height:100%}
body.compact .rv-img{max-height:calc(100vh - 250px);width:auto}body.compact .rv-figbody.lay-col .rv-img{max-height:none}
.rv-gut{display:none}
body.compact .rv-gut{display:block;grid-area:gut;position:relative;cursor:col-resize;touch-action:none;border-radius:6px}
body.compact .rv-gut:after{content:"";position:absolute;left:6px;top:0;bottom:0;width:2px;border-radius:1px;background:var(--line)}
body.compact .rv-gut:hover:after,body.compact .rv-gut:focus-visible:after,body.resizing .rv-gut:after{background:var(--acc);width:3px;left:5.5px}
body.compact .rv-gut:focus-visible{outline:2px solid var(--acc);outline-offset:-2px}
body.resizing{cursor:col-resize;user-select:none}body.resizing img{pointer-events:none}
body.compact .rv-issue{font-size:15px;line-height:1.6}
body.compact .rv-opt{padding:10px 14px;font-size:14.5px}
body.compact .rv-area{display:none}
#list{width:100%;max-width:1280px;margin:0 auto;padding:8px 24px 64px}
.lv-hero{padding:28px 0 4px}.lv-eye{font-size:12px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--acc)}
.lv-hero h1{font-size:30px;line-height:1.2;margin:6px 0;letter-spacing:-.01em}.lv-hero p{margin:0}
.lv-toc{display:flex;flex-wrap:wrap;gap:4px 18px;margin:12px 0 0;font-size:13px}.lv-toc a{color:var(--mut)}
#list h2{font-size:19px;margin:36px 0 12px;display:flex;align-items:baseline;gap:10px;scroll-margin-top:80px}#list h2 .n{font-size:13px;font-weight:500;color:var(--mut)}
.lv-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:22px 0 12px}
.lv-kpi{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:14px 16px;box-shadow:var(--card)}
.lv-kpi b{font-size:26px;line-height:1.1;display:block;font-variant-numeric:tabular-nums}.lv-kpi span{color:var(--mut);font-size:13px}
.lv-bar{display:flex;height:8px;border-radius:6px;overflow:hidden;background:var(--soft);margin:4px 0 6px}.lv-bar i{display:block;height:100%}
.lv-legend{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:12px;color:var(--mut)}.lv-legend i{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:6px}
.b-fixed,.b-partly,.b-planned{background:var(--ok)}.b-decision,.b-open{background:var(--warn)}.b-legacy,.b-accepted,.b-data{background:var(--acc)}.b-bydesign{background:var(--ring)}
.lv-tools{position:sticky;top:60px;z-index:5;display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:10px 0;background:var(--bg)}
.lv-chk{display:flex;gap:6px;align-items:center;cursor:pointer;font-size:13px;color:var(--ink2)}.lv-chk input{accent-color:var(--acc)}
.lv-cards{display:flex;flex-direction:column;gap:10px;margin-top:6px}
.lc{display:flex;gap:16px;background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:14px 16px;box-shadow:var(--card);scroll-margin-top:120px}
.lc.k-approved{border-color:color-mix(in srgb,var(--ok) 40%,var(--line))}.lc.k-rework{border-color:color-mix(in srgb,var(--amb) 45%,var(--line))}
.lc-m{flex:1;min-width:0}.lc h3{margin:8px 0 0;font-size:16px;line-height:1.35}
.lc-t{border:0;background:none;padding:0;text-align:left;cursor:pointer;font:inherit;font-weight:600;color:var(--ink)}.lc-t:hover{color:var(--acc)}
.lc-p{margin:4px 0 0;color:var(--ink2);font-size:14px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.lc-f{display:flex;flex-wrap:wrap;gap:6px 8px;align-items:center;margin-top:10px;font-size:13px}
.lc-b{border:1px solid var(--line2);background:var(--surface);border-radius:7px;padding:4px 11px;font-size:13px;font-weight:500;cursor:pointer;white-space:nowrap}.lc-b:hover{background:var(--soft)}
.lc-b.ap.on{background:var(--apbg);border-color:var(--apbg);color:var(--apfg)}.lc-b.rw.on{background:var(--rwon);border-color:var(--rwon);color:var(--onrw)}
.lc-th{flex:none;display:flex;gap:6px;align-items:flex-start}
.lc-th button{border:0;padding:0;background:var(--shotbg);border-radius:6px;width:150px;height:96px;display:flex;align-items:center;justify-content:center;overflow:hidden;cursor:pointer}
.lc-th img{max-width:100%;max-height:100%;display:block}
.lv-panel{background:var(--surface);border:1px solid var(--line);border-radius:12px;box-shadow:var(--card);overflow:hidden}
.lv-tw{overflow-x:auto}#list table{border-collapse:collapse;width:100%}#list th,#list td{border-bottom:1px solid var(--line);padding:8px 12px;text-align:left;vertical-align:top;font-size:13.5px}
#list th{background:var(--soft);font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.04em;color:var(--mut);position:sticky;top:0}
#list tr:last-child td{border-bottom:0}td.num{text-align:right;font-variant-numeric:tabular-nums}
td.pass{background:var(--okbg);color:var(--okfg)}td.fail{background:var(--warnbg);color:var(--warnfg);font-weight:600}td.na{color:var(--ring)}
.lv-sec{margin-top:12px}.lv-sec>summary{cursor:pointer;list-style:none;display:flex;align-items:center;gap:10px;padding:14px 18px;font-weight:600}
.lv-sec>summary::-webkit-details-marker{display:none}.lv-sec>summary:before{content:"›";font-size:20px;line-height:1;color:var(--mut);transition:transform .15s}
.lv-sec[open]>summary:before{transform:rotate(90deg)}.lv-sec>summary .n{font-weight:400;font-size:13px;color:var(--mut)}.lv-sec[open]>summary{border-bottom:1px solid var(--line)}
.lv-note{padding:12px 18px;margin:0;font-size:13px}.lv-notes{margin:0;padding:14px 18px 14px 36px}.lv-notes li{margin:3px 0}
.lv-ctool{padding:10px 18px;border-bottom:1px solid var(--line)}.lv-cov{overflow:auto;max-height:75vh}.lv-cov td,.lv-cov th{white-space:nowrap;font-size:12px!important;padding:5px 8px!important}
.lv-foot{margin-top:40px;color:var(--mut);font-size:12px;text-align:center}
@media (max-width:1100px){body.compact .rv-figbar{flex-wrap:wrap}body.compact #rmain{overflow-y:auto;padding:20px 20px 28px}body.compact .rv-art{height:auto;grid-template-columns:minmax(0,1fr);grid-template-areas:"card" "shot";grid-template-rows:none;row-gap:20px}body.compact .rv-gut{display:none}body.compact .rv-card{overflow:visible}body.compact .rv-fig{height:auto}body.compact .rv-img{max-height:none}.rv-prog{flex-basis:280px;min-width:0}body.has-ask.compact .rv-figbody{padding-bottom:16px}body.has-ask.compact #rmain{padding-bottom:110px}body.has-ask .rv-foot{position:static}}
@media (max-width:960px){#rail,body.rail-min #rail{display:none;position:absolute;top:0;bottom:0;left:0;z-index:7;width:min(320px,86vw);box-shadow:0 12px 32px rgba(0,0,0,.3)}body.rail-open #rail{display:flex}body.rail-open .rv-scrim{display:block;position:absolute;inset:0;z-index:6;border:0;padding:0;background:var(--scrim);cursor:pointer}#rmain,body.compact #rmain{padding:16px 16px 24px}#ask{right:16px;bottom:16px}}
@media (max-width:760px){.rv-hide-md{display:none!important}.rv-mi.rv-show-md{display:flex}.rv-top{gap:8px;padding:0 10px}.rv-leg{display:none}.rv-prog{flex:1 1 auto;min-width:90px;padding:6px 10px 7px}.rv-progt{font-size:12px}.rv-h1{font-size:21px}.rv-issue{font-size:15px}.rv-kbd{display:none}#askform{width:100%}
.lc{flex-direction:column}.lc-th button{width:120px;height:80px}#list{padding:8px 16px 48px}.lv-tools{position:static}}
@media (max-width:520px){.rv-hide-sm{display:none!important}.lv-tools .rv-seg{flex:0 1 auto;max-width:100%}.rv-ttl b{display:none}#rmain,body.compact #rmain{padding:12px 12px 20px}.rv-cb{padding:16px}.rv-foot{padding:12px 16px 14px}.rv-dec{flex:1 1 auto}.rv-figbody{padding:10px}.rv-det dl{grid-template-columns:1fr}#ask{right:10px;bottom:10px}#askthread{width:calc(100vw - 20px)}.ask-h .mut{display:none}}
</style></head><body class="m-review">
<div id="app">
<header class="rv-top">
 <a class="rv-ib" id="bhub" href="/" title="All reviews (review hub)" aria-label="All reviews"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg></a>
 <button class="rv-ib" type="button" id="brail" title="Collapse or expand the step list ( [ )" aria-label="Collapse or expand the step list"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/></svg></button>
 <div class="rv-ttl"><b id="ttitle"></b><span id="tsub"></span><span class="rv-jk rv-hide-md" id="tjk" title="Previous step ( K or ← ) · next step ( J or → )"><kbd>K</kbd><kbd>J</kbd></span></div>
 <span class="sp"></span>
 <div class="rv-prog" id="prog" role="group"><span class="rv-progt"><b id="pdone"></b><span id="ptot"></span><span class="rv-leg" id="pleg"></span></span><span class="rv-pbar" id="pbar"></span></div>
 <span class="sp"></span>
 <button class="rv-btn rv-hide-md" type="button" id="bexp" title="Download the decisions as JSON">Export</button>
 <button class="rv-ib rv-hide-sm" type="button" id="bhelp" title="Keyboard shortcuts ( ? )" aria-label="Keyboard shortcuts"><span class="rv-qm" aria-hidden="true">?</span></button>
 <button class="rv-ib" type="button" id="bmenu" title="More" aria-label="More" aria-haspopup="menu" aria-expanded="false" aria-controls="menu"><svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/></svg></button>
</header>
<div id="menu" role="menu" aria-label="More" hidden>
 <div class="rv-mlab" role="presentation">View</div>
 <button class="rv-mi" type="button" role="menuitemradio" id="mrev" tabindex="-1"><span class="mk"></span>Review one by one<kbd>V</kbd></button>
 <button class="rv-mi" type="button" role="menuitemradio" id="mlist" tabindex="-1"><span class="mk"></span>List of all cards</button>
 <button class="rv-mi" type="button" role="menuitemcheckbox" id="mauto" tabindex="-1"><span class="mk"></span>Jump to next undecided</button>
 <button class="rv-mi" type="button" role="menuitemcheckbox" id="mcomfy" tabindex="-1"><span class="mk"></span>Comfortable layout</button>
 <div class="rv-msep" role="separator"></div>
 <button class="rv-mi" type="button" role="menuitem" id="mtheme" tabindex="-1"><span class="mk" id="mthemei"></span><span id="mthemel">Theme</span><kbd>T</kbd></button>
 <button class="rv-mi" type="button" role="menuitem" id="mhelp" tabindex="-1"><span class="mk"></span>Keyboard shortcuts<kbd>?</kbd></button>
 <button class="rv-mi rv-show-md" type="button" role="menuitem" id="mexp" tabindex="-1"><span class="mk"></span>Export decisions</button>
 <div class="rv-msep" role="separator"></div>
 <div id="msync" role="status"></div>
</div>
<div id="review">
 <button class="rv-scrim" type="button" id="scrim" aria-label="Close the step list"></button>
 <nav id="rail" aria-label="Steps">
  <div class="rv-rx"><div class="rv-rh"><input class="rv-rfind" id="rfind" type="search" autocomplete="off" placeholder="Filter steps" aria-label="Filter steps by id or text"><span class="rv-seg" id="rf" role="group" aria-label="Show"><button type="button" data-f="all">All</button><button type="button" data-f="undecided" title="Steps without a decision">Open</button><button type="button" data-f="q" title="Open questions" aria-label="Open questions">?</button></span></div><div class="rv-rows" id="rows"></div></div>
  <div class="rv-strip"><div class="rv-dots" id="dots"></div><span class="rv-sn" id="sn"></span></div>
 </nav>
 <div id="rcol"><main id="rmain"></main>
<div id="ask" hidden>
  <div id="askthread" hidden><div class="ask-h"><span class="rv-lbl">Ask Claude</span><span class="mut" style="font-size:12.5px">reads the evidence and the code, changes nothing</span><span class="sp"></span><button class="rv-ghost" type="button" id="askrev" hidden>Send to reviewer</button><button class="rv-ghost" type="button" id="asknew">New chat</button><button class="rv-ib" type="button" id="askmin" title="Hide the answers" aria-label="Hide the answers"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button></div><div id="askbox" hidden><span class="rv-seg" id="askmode" role="group" aria-label="What to send"><button type="button" data-m="summary" aria-pressed="true" title="Result, how it was checked and why">Summary</button><button type="button" data-m="chat" aria-pressed="false">Whole chat</button></span><input id="asknote" type="text" autocomplete="off" placeholder="Note for the reviewer (optional)" aria-label="Note for the reviewer"><button class="rv-pri" type="button" id="asknow">Send now</button><button class="rv-ghost" type="button" id="askqadd">Add to queue</button><button class="rv-ghost" type="button" id="askx">Cancel</button><span class="mut" id="askst" style="font-size:13px"></span></div>
 <div id="askqueue" hidden><div class="aq-h"><span class="rv-lbl">Queue for the reviewer</span><span class="sp"></span><span class="mut" id="askqst" style="font-size:13px"></span><button class="rv-pri" type="button" id="askqsend">Send all</button><button class="rv-ghost" type="button" id="askqclose">Close</button></div><div id="askqlist"></div></div><div id="askmsgs" aria-live="polite"></div></div>
  <form id="askform"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12Z"/></svg><textarea id="askq" rows="1" autocomplete="off" aria-label="Ask Claude about this card"></textarea><kbd class="rv-hide-md" title="Q focuses the question box">Q</kbd><button class="rv-badge" type="button" id="askqbtn" hidden></button><button class="rv-badge" type="button" id="askshow" hidden></button><button type="submit" id="asksend" aria-label="Ask"></button></form>
 </div></div>
</div>
<div id="list">__LIST__</div>
</div>
<div id="toast" role="status" hidden><span id="tmsg"></span><button type="button" id="tundo">Undo <span class="rv-kbd">Z</span></button><button type="button" id="tclose" aria-label="Dismiss">×</button></div>
<div id="help" role="dialog" aria-modal="true" aria-labelledby="hhead" hidden><div class="rv-hbox"><div class="rv-hh"><h3 id="hhead">Keyboard shortcuts</h3><span class="sp"></span><button class="rv-ib sm" type="button" id="hclose" title="Close ( Esc )" aria-label="Close"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button></div><div class="rv-hg">
<section><h4>Navigate</h4><dl><dt><kbd>J</kbd> <kbd>→</kbd></dt><dd>Next step</dd><dt><kbd>K</kbd> <kbd>←</kbd></dt><dd>Previous step</dd><dt><kbd>[</kbd></dt><dd>Collapse or expand the step list</dd><dt><kbd>V</kbd></dt><dd>Review one by one or list of all cards</dd><dt><kbd>Esc</kbd></dt><dd>Close the menu, this overview or the step list overlay</dd></dl></section>
<section><h4>Decide</h4><dl><dt><kbd>A</kbd></dt><dd>Approve, takes the selected option; again removes it</dd><dt><kbd>C</kbd></dt><dd>Write a comment</dd><dt><kbd>Ctrl</kbd> <kbd>Enter</kbd></dt><dd>Send the comment (in the comment box)</dd><dt><kbd>N</kbd></dt><dd>Send the comment (the former Needs work key)</dd><dt><kbd>Z</kbd> <kbd>Ctrl</kbd> <kbd>Z</kbd></dt><dd>Undo the last decision</dd><dt><kbd>Esc</kbd></dt><dd>Leave the comment box</dd><dt><kbd>Q</kbd></dt><dd>Ask Claude about this card (review hub); <kbd>Enter</kbd> asks, <kbd>Shift</kbd> <kbd>Enter</kbd> adds a line</dd></dl></section>
<section><h4>Images</h4><dl><dt><kbd>1</kbd> <kbd>2</kbd> <kbd>3</kbd></dt><dd>__LB__ / __LA__ / both</dd><dt><kbd>L</kbd></dt><dd>Both screenshots next to or below each other</dd><dt><kbd>F</kbd></dt><dd>Screenshot full screen</dd><dt>Full screen</dt><dd>Scroll zooms, drag pans, double-click 100 %, <kbd>0</kbd> fits, <kbd>+</kbd> <kbd>-</kbd> zoom, <kbd>1</kbd> <kbd>2</kbd> or <kbd>←</kbd> <kbd>→</kbd> switch, <kbd>Esc</kbd> closes</dd></dl></section>
<section><h4>View</h4><dl><dt><kbd>T</kbd></dt><dd>Theme: system, light, dark</dd><dt><kbd>?</kbd></dt><dd>This overview</dd><dt>Divider</dt><dd>Drag for a wider card or screenshot; <kbd>←</kbd> <kbd>→</kbd> when focused, double-click resets</dd></dl></section>
</div></div></div>
<div id="zoom" hidden><div class="zbar"><b id="zid" style="font-family:'JetBrains Mono',Consolas,monospace"></b><span class="rv-seg" id="ztabs"></span><span class="mut rv-hide-sm" style="color:#9B9A97">Scroll to zoom · drag to pan · double-click 100 % · 0 fits</span><span class="sp"></span><span id="zpct" style="font-variant-numeric:tabular-nums;color:#BDBDBA"></span><button class="zb" type="button" id="zfit">Fit</button><button class="zb" type="button" id="zclose">Close · Esc</button></div><div id="zvp"><img id="zimg" alt=""></div></div>
<input type="file" id="ifile" accept=".json,application/json" hidden>
<script>
(()=>{
const DATA=__DATA__,IMG=__IMG__,PRE=__PRELOAD__,KEY=DATA.key,TITLE=DATA.title,LB=DATA.lb||'Before',LA=DATA.la||'After';
const $=id=>document.getElementById(id),body=document.body,root=document.documentElement;
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=t=>String(t??'').trim().split(/\n\s*\n/).map(blk=>{const ls=blk.split('\n').map(l=>l.trim()).filter(Boolean),bul=l=>/^[-•*]\s+/.test(l);
 if(ls.length&&ls.every(bul))return '<ul>'+ls.map(l=>'<li>'+esc(l.replace(/^[-•*]\s+/,''))+'</li>').join('')+'</ul>';
 let h='',ul=[];const fl=()=>{if(ul.length){h+='<ul>'+ul.map(l=>'<li>'+esc(l)+'</li>').join('')+'</ul>';ul=[]}};
 ls.forEach(l=>{if(bul(l))ul.push(l.replace(/^[-•*]\s+/,''));else{fl();const q=/^(Question(?: for [^:]+)?|Frage):\s*/i.exec(l);h+=q?'<p class="rv-q"><b>'+esc(q[1])+':</b> '+esc(l.slice(q[0].length))+'</p>':'<p>'+esc(l)+'</p>'}});fl();return h}).join('');
const store={get(k,d){try{const v=localStorage.getItem(k);return v?JSON.parse(v):d}catch(e){return d}},set(k,v){try{localStorage.setItem(k,JSON.stringify(v));return true}catch(e){return false}}};
const now=()=>new Date().toISOString();
let D=store.get(KEY,{})||{};
const merge=src=>{let n=0;for(const[k,v]of Object.entries(src||{})){if(v&&typeof v==='object'&&(!D[k]||String(v.at||'')>String(D[k].at||''))){D[k]=v;n++}}return n};
merge(PRE);
const P=Object.assign({theme:'auto',compact:true,rail:null,auto:true,mode:'review',lay:'row',split:null},store.get(KEY+'-prefs',{}));
const savePrefs=()=>store.set(KEY+'-prefs',P);
const narrow=matchMedia('(max-width:960px)');
if(P.rail===null)P.rail=true;
let over=false;

const F=DATA.findings,FI=Object.fromEntries(F.map(f=>[f.id,f]));
const STEPS=[];{const g=new Map();for(const f of F){if(f.group){let s=g.get(f.group);if(!s){s={key:f.group,grp:DATA.groups[f.group]||{title:f.group,options:[]},ids:[]};g.set(f.group,s);STEPS.push(s)}s.ids.push(f.id)}else STEPS.push({key:f.id,grp:null,ids:[f.id]})}}
const SEVR={high:0,medium:1,low:2};
STEPS.forEach((s,i)=>{s.i=i;s.f=FI[s.ids[0]];s.b=s.grp||DATA.briefs[s.f.id]||null;s.open=!!(s.b&&s.b.open);
 s.sev=s.ids.map(id=>FI[id].sev).sort((a,b)=>(SEVR[a]??3)-(SEVR[b]??3))[0]||'';s.title=s.grp?(s.grp.title||s.key):s.f.title;s.label=s.grp?s.key:s.f.id;
 s.opts=(s.b&&s.b.options)||[];s.recn=(s.b&&s.b.recn)||0});
const kind=id=>{const d=D[id]||{};return d.decision==='approved'?'approved':d.decision==='rework'?'rework':(d.comment||'').trim()?'commented':'undecided'};
const skind=s=>s.ids.some(id=>kind(id)==='undecided')?'undecided':kind(s.ids[0]);
const ent=s=>D[s.ids[0]]||{};
const optOf=s=>s.opts.length?(ent(s).option||s.recn||0):0;
const stepOf=id=>STEPS.find(s=>s.key===id||s.ids.includes(id));
const UI={},ui=s=>UI[s.key]||(UI[s.key]={m:0,v:null,p:0}),ik=(s,m)=>m.id+(ui(s).p?'~'+ui(s).p:'');
const KL={approved:'Approved',rework:'Comment sent',commented:'Commented',undecided:'Open'};
const KT={approved:'Approved',rework:'Comment sent (needs work)',commented:'Comment written, not sent',undecided:'No decision yet'};
const STC={fixed:'ok',partly:'ok',planned:'ok',legacy:'info',accepted:'info',data:'info',bydesign:'info',decision:'amb',open:'n'};
const FS=!!(window.CSS&&CSS.supports&&CSS.supports('field-sizing','content'));
const grow=t=>{if(FS||!t)return;t.style.height='auto';t.style.height=Math.min(t.scrollHeight+2,parseFloat(getComputedStyle(t).maxHeight)||180)+'px'};
const SEND='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>';
const STOP='<svg width="13" height="13" viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="3" fill="currentColor"/></svg>';
const CHECK='<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>';
const INFO='<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 8h.01"/></svg>';
const SEVL={high:'High',medium:'Medium',low:'Low'};

let cur=0,railF='all',railQ='',hist=[],toastT=null,lsF='all',ldF='all';
{const h=decodeURIComponent(location.hash.slice(1));const s=h&&stepOf(h);const u=STEPS.findIndex(s=>skind(s)==='undecided');cur=s?s.i:Math.max(0,u)}

const API='api/decisions',HTTP=location.protocol.startsWith('http');
let sync={mode:HTTP?'connecting':'offline',at:null},pushT=null,pushing=false,again=false;
function persist(){store.set(KEY,D);if(sync.mode!=='offline'&&sync.mode!=='stale'){clearTimeout(pushT);pushT=setTimeout(push,300)}renderSync()}
async function push(){if(pushing){again=true;return}pushing=true;if(sync.mode!=='error')sync.mode='saving';renderSync();
 try{const r=await fetch(API,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({report:TITLE,key:KEY,decisions:D})});if(r.status===409){sync.mode='stale';pushing=false;renderSync();return}if(!r.ok)throw new Error('HTTP '+r.status);
  const j=await r.json();if(merge(j.decisions)){store.set(KEY,D);safeRender()}sync={mode:'saved',at:new Date()}}
 catch(e){sync.mode='error';clearTimeout(pushT);pushT=setTimeout(push,5000)}
 pushing=false;renderSync();if(again){again=false;push()}}
async function pull(){if(!HTTP||pushing||sync.mode==='stale')return;try{const r=await fetch(API,{cache:'no-store'});if(!r.ok)throw 0;const j=await r.json(),srv=j.decisions||{};
 if(j.key&&j.key!==KEY){sync.mode='stale';renderSync();return}
 if(merge(srv)){store.set(KEY,D);safeRender()}const ahead=Object.keys(D).some(k=>!srv[k]||String(D[k].at||'')>String(srv[k].at||''));
 if(sync.mode==='connecting')sync={mode:'saved',at:j.saved?new Date(j.saved):null};if(ahead)push();else renderSync()}
 catch(e){if(sync.mode==='connecting')sync.mode='offline';renderSync()}}
const typing=()=>{const a=document.activeElement;return a&&(a.tagName==='TEXTAREA'||a.tagName==='INPUT'&&a.type==='text')};
function safeRender(){if(typing()){renderRail();renderTop();renderDock()}else render()}
function ago(d){if(!d)return'';const s=(Date.now()-d)/1000;if(s<45)return'just now';if(s<3600)return Math.round(s/60)+' min ago';return d.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})}
function renderSync(){const e=$('msync'),m=sync.mode;let cls='',txt;
 if(m==='saved'){cls='ok';txt='Every change is saved to report/review-decisions.json'+(sync.at?' · '+ago(sync.at):'')+'.'}
 else if(m==='saving')txt='Saving to report/review-decisions.json…';
 else if(m==='connecting')txt='Looking for serve-report.py…';
 else if(m==='stale'){cls='warn';txt='The review has moved on to a new round, so clicks on this page are not saved. Reload to get the current round.'}
 else if(m==='error'){cls='warn';txt='The review server did not answer. Changes are kept in this browser and sent again.'}
 else{cls='warn';txt='Decisions are kept only in this browser until you export them.'}
 e.className=cls;e.innerHTML=(cls==='ok'?CHECK.replace(/17/g,'14'):cls==='warn'?INFO.replace(/17/g,'14'):'')+'<span>'+esc(txt)+'</span>';
 $('bmenu').classList.toggle('warn',m==='stale'||m==='error')}

function toast(msg,canUndo){$('tmsg').textContent=msg;$('tundo').hidden=!canUndo;$('toast').hidden=false;clearTimeout(toastT);toastT=setTimeout(()=>$('toast').hidden=true,7000)}
function setStep(s,patch,undoable){if(undoable){hist.push({key:s.key,prev:s.ids.map(id=>({decision:(D[id]||{}).decision||'',option:(D[id]||{}).option||0}))});if(hist.length>300)hist.shift()}
 const at=now();s.ids.forEach(id=>{D[id]=Object.assign({},D[id],patch,{at})});persist()}
function undo(){const h=hist.pop();if(!h){toast('Nothing to undo',false);return}const s=STEPS.find(x=>x.key===h.key);const at=now();
 s.ids.forEach((id,i)=>{D[id]=Object.assign({},D[id],h.prev[i]||{decision:'',option:0},{at})});persist();if(P.mode==='review')go(s.i);else render();toast('Undone · '+s.label,false)}
function nextOpen(from){for(let k=1;k<=STEPS.length;k++){const j=(from+k)%STEPS.length;if(skind(STEPS[j])==='undecided')return j}return -1}
function decide(s,v){if(!s)return;const was=ent(s).decision||'',nv=was===v?'':v,patch={decision:nv};if(nv==='approved'&&s.opts.length&&!ent(s).option&&s.recn)patch.option=s.recn;
 setStep(s,patch,true);let msg=(nv==='approved'?(s.opts.length&&optOf(s)?'Approved option '+optOf(s):'Approved'):nv==='rework'?'Comment sent':'Decision removed')+' · '+s.label;
 const j=nextOpen(s.i);if(nv&&j<0)msg+=' · every step has a decision';toast(msg,true);render();
 if(nv&&P.mode==='review'&&P.auto&&j>=0){const from=s.i;setTimeout(()=>{if(cur===from)go(j)},350)}}
function sendComment(s){if(!s)return;const ta=$('rcomment');if(ta&&ta._flush)ta._flush();
 if(!(ent(s).comment||'').trim()){focusComment();toast('Write the comment first, then send it with Ctrl+Enter',false);return}
 setStep(s,{decision:'rework'},true);const j=nextOpen(s.i);toast('Comment sent · '+s.label+(j<0?' · every step has a decision':''),true);render();
 if(P.mode==='review'&&P.auto&&j>=0){const from=s.i;setTimeout(()=>{if(cur===from)go(j)},350)}}
function go(i){if(!STEPS.length)return;cur=Math.min(STEPS.length-1,Math.max(0,i));over=false;render();$('rmain').scrollTop=0;const c=document.querySelector('.rv-card');if(c)c.scrollTop=0;
 try{history.replaceState(null,'','#'+encodeURIComponent(STEPS[cur].key))}catch(e){}}
function setRail(on){if(narrow.matches)over=on;else{P.rail=on;savePrefs()}renderTop();renderRail()}
function setMode(m){P.mode=m;savePrefs();render();if(m==='list'){const c=document.querySelector('.lc[data-i="'+cur+'"]');if(c)c.scrollIntoView({block:'center'})}else{$('rmain').scrollTop=0;window.scrollTo(0,0)}}
function setView(v){const s=STEPS[cur];if(!s)return;const m=FI[s.ids[ui(s).m]],K=ik(s,m),B=IMG[K+':b'],A=IMG[K+':a'];if(v==='before'?!B:v==='after'?!A:!(A&&B))return;ui(s).v=v;renderStep()}
function focusComment(){const t=$('rcomment');if(t){t.focus();t.scrollIntoView({block:'nearest'})}}

let wasDone=null;
function confetti(){if(matchMedia('(prefers-reduced-motion: reduce)').matches)return;const box=document.createElement('div'),cols=['#e5484d','#30a46c','#0090ff','#ffb224','#8e4ec6'];box.className='rv-confetti';box.setAttribute('aria-hidden','true');
 for(let i=0;i<90;i++){const p=document.createElement('i');p.style.cssText='left:'+Math.random()*100+'%;background:'+cols[i%cols.length]+';animation-delay:'+Math.random()*.4+'s;animation-duration:'+(1.6+Math.random()*1.4)+'s;--dx:'+(Math.random()*160-80)+'px;--r:'+(Math.random()*720-360)+'deg';box.appendChild(p)}
 body.appendChild(box);setTimeout(()=>box.remove(),3600)}
function counts(){const c={approved:0,rework:0,commented:0,undecided:0};STEPS.forEach(s=>c[skind(s)]++);return c}
const THEMEI={light:'<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
 dark:'<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>',
 auto:'<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 1 0 18Z" fill="currentColor"/></svg>'};
function mark(id,on,radio){const b=$(id);b.setAttribute('aria-checked',!!on);b.querySelector('.mk').innerHTML=on?(radio?'<i class="rv-d" style="background:currentColor"></i>':CHECK.replace(/17/g,'14')):''}
function renderTop(){const c=counts(),n=STEPS.length,dn=n-c.undecided;if(wasDone===false&&n&&!c.undecided)confetti();wasDone=!!n&&!c.undecided;
 $('ttitle').textContent=TITLE;$('ttitle').title=TITLE;$('tsub').textContent=(DATA.round>1?'Round '+DATA.round+' · ':'')+(P.mode==='review'&&n?'Step '+(cur+1)+' of '+n:n+' steps');$('tjk').hidden=P.mode!=='review';
 $('pdone').textContent=dn;$('ptot').textContent='of '+n+' decided';$('prog').setAttribute('aria-label','Progress: '+dn+' of '+n+' decided');
 const ks=['approved','rework','commented','undecided'];
 $('pleg').innerHTML=ks.map(k=>'<span title="'+KT[k]+'"><i class="rv-d dk-'+k+'"></i>'+c[k]+'</span>').join('');
 $('pbar').innerHTML=ks.filter(k=>c[k]).map(k=>'<i class="bk-'+k+'" style="flex-grow:'+c[k]+'" title="'+c[k]+' · '+KT[k]+'"></i>').join('');
 const wide=!narrow.matches;
 body.classList.toggle('m-review',P.mode==='review');body.classList.toggle('m-list',P.mode==='list');body.classList.toggle('compact',!!P.compact);
 body.classList.toggle('rail-open',!wide&&over&&P.mode==='review');body.classList.toggle('rail-min',wide&&!P.rail);
 mark('mrev',P.mode==='review',1);mark('mlist',P.mode==='list',1);mark('mauto',P.auto);mark('mcomfy',!P.compact);applySplit();
 $('brail').hidden=P.mode!=='review';$('brail').setAttribute('aria-expanded',wide?!!P.rail:over);
 root.dataset.theme=P.theme;$('mthemel').textContent={auto:'Theme: follows the system',light:'Theme: light',dark:'Theme: dark'}[P.theme];$('mthemei').innerHTML=THEMEI[P.theme]||THEMEI.auto}
function renderRail(){document.querySelectorAll('#rf button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.f===railF));
 const q=railQ.trim().toLowerCase(),stOf=s=>s.f.status||'open',seen=new Set(),tot={},done={};
 STEPS.forEach(s=>{const st=stOf(s);tot[st]=(tot[st]||0)+1;if(skind(s)!=='undecided')done[st]=(done[st]||0)+1});
 let h='';
 STEPS.forEach(s=>{const k=skind(s);
  if(!(s.i===cur||railF==='all'||(railF==='undecided'?k==='undecided':s.open)))return;
  if(q&&s.i!==cur&&!(s.label+' '+s.ids.join(' ')+' '+s.title).toLowerCase().includes(q))return;
  const st=stOf(s);if(!seen.has(st)){seen.add(st);h+='<div class="rv-gh"><span>'+esc((DATA.statusShort||{})[st]||st)+'</span><span title="'+(done[st]||0)+' of '+tot[st]+' decided">'+(done[st]||0)+'/'+tot[st]+'</span></div>'}
  h+='<button class="rv-row k-'+k+'" type="button" data-go="'+s.i+'"'+(s.i===cur?' aria-current="step"':'')+' title="'+esc(s.label+' · '+s.title+' · '+KL[k])+'"><i class="rv-d dk-'+k+'"></i><span class="rv-rt">'+esc(s.title)+'</span>'+(s.open?'<span class="rv-rq" title="Open question" aria-label="Open question">?</span>':'')+'</button>'});
 $('rows').innerHTML=h||'<p class="mut" style="padding:10px;margin:0;font-size:13.5px">No step matches.</p>';
 $('dots').innerHTML=STEPS.map(s=>{const k=skind(s);return '<button class="rv-sd" type="button" data-go="'+s.i+'"'+(s.i===cur?' aria-current="step"':'')+' title="'+esc((s.i+1)+' · '+s.label+' · '+s.title+' · '+KL[k])+'" aria-label="'+esc('Step '+(s.i+1)+': '+s.title)+'"><i class="rv-d dk-'+k+'"></i></button>'}).join('');
 const c=counts();$('sn').textContent=(STEPS.length-c.undecided)+'/'+STEPS.length;
 const r=(body.classList.contains('rail-min')?$('dots'):$('rows')).querySelector('[aria-current]');if(r)r.scrollIntoView({block:'nearest'})}
function meta(s,withDec){const k=skind(s),f=s.f,p=['<span class="rv-mid">'+esc(s.grp?'Group · '+s.ids.length:f.id)+'</span>'];
 if(s.sev)p.push('<span class="tx-'+esc(s.sev)+'">'+esc(SEVL[s.sev]||s.sev)+'</span>');
 p.push('<span class="tx-'+(STC[f.status]||'n')+'">'+esc(f.statusLabel)+'</span>');if(s.open)p.push('<span class="tx-amb">Open question</span>');
 if(withDec&&k!=='undecided')p.push('<span class="rv-mdec tx-'+(k==='approved'?'ok':k==='rework'?'amb':'acc')+'">'+(k==='approved'?(optOf(s)?'Approved · option '+optOf(s):'Approved'):k==='rework'?'Comment sent':'Comment not sent yet')
  +(withDec===1&&k!=='commented'?'<button type="button" data-act="clear" title="Remove this decision">Undo</button>':'')+'</span>');
 return p.join('<span aria-hidden="true">·</span>')}
const shortCap=c=>(String(c||'').split(/\s*[,:;(–—]\s*/)[0]||String(c||'')).trim();
const shortLbl=l=>String(l).replace(/\s*\([^)]*\)\s*$/,'')||l;
function renderStep(){const main=$('rmain'),s=STEPS[cur];if(!s){main.innerHTML='<p class="mut">No findings.</p>';return}
 const f=s.f,b=s.b,u=ui(s),mi=Math.min(u.m,s.ids.length-1),m=FI[s.ids[mi]],K=ik(s,m),B=IMG[K+':b'],A=IMG[K+':a'],d=ent(s).decision||'';
 let v=u.v;if(!A)v='before';else if(!B)v='after';else v=v||'both';
 const issue=(b&&b.issue)||f.issue;let h='<article class="rv-art"><section class="rv-card" aria-label="Card"><div class="rv-cb">';
 if(f.area)h+='<div class="rv-area">Area '+esc(f.areaKey)+' · '+esc(f.area)+'</div>';
 h+='<div class="rv-meta">'+meta(s,1)+'</div><div><h1 class="rv-h1">'+esc(s.title)+'</h1>';
 h+='<div class="rv-where"><span>'+esc(f.page)+(f.route?' · <code>'+esc(f.route)+'</code>':'')+'</span><span>'+esc([f.env,f.vp].filter(Boolean).join(' · '))+'</span></div></div>';
 if(s.grp)h+='<div class="rv-members"><span>One decision covers</span>'+s.ids.map((id,i)=>'<button type="button" data-act="member" data-m="'+i+'" aria-pressed="'+(i===mi)+'" title="'+esc(FI[id].title)+'">'+esc(id)+'</button>').join('')+'</div>';
 h+='<div class="rv-issue">'+fmt(issue)+'</div>';
 if(b&&b.reply)h+='<div class="rv-reply'+(u.more?' all':'')+'"><div class="rv-lbl">Answer to your comment</div><p>'+esc(b.reply)+'</p><button class="rv-more" type="button" data-act="more" hidden>'+(u.more?'Show less':'Show all')+'</button></div>';
 if(f.fix)h+='<div class="rv-chg'+(f.changed?'':' so')+'"><b>'+(f.changed?'What changed:':'Decision so far:')+'</b> '+esc(f.fix)+'</div>';
 if(s.opts.length){const o=optOf(s);h+='<section class="rv-sect"><div class="rv-lbl">How should it be handled?</div><div class="rv-opts">'
  +s.opts.map((t,i)=>'<button class="rv-opt" type="button" data-act="opt" data-n="'+(i+1)+'" aria-pressed="'+(o===i+1)+'"><span class="rv-radio"></span><span class="t">'+esc(t)+(s.recn===i+1?'<span class="rv-recl">Recommended'+(b.effort?' · effort '+esc(b.effort):'')+'</span>':'')+'</span></button>').join('')+'</div>'
  +(b.rec?'<p class="rv-why"><b>Recommendation.</b> '+esc(b.rec)+'</p>':'')+'</section>'}
 else if(b&&b.rec)h+='<p class="rv-why"><b>Recommendation.</b> '+esc(b.rec)+'</p>';
 const dl=[['Technical background',b&&b.tech],['Observed',m.desc!==issue?m.desc:''],['Measured',m.measured],['Expected',m.expected],['Suspected cause',m.cause],['Also affects',m.also],['Check',m.check?m.check+' · '+m.checkTitle:''],['Where',s.grp?m.page+(m.route?' · '+m.route:''):'']].filter(x=>x[1]);
 if(dl.length)h+='<details class="rv-det"'+(u.det?' open':'')+'><summary>Technical details'+(s.grp?' · '+esc(m.id):'')+'</summary><dl>'+dl.map(x=>'<dt>'+x[0]+'</dt><dd>'+esc(x[1])+'</dd>').join('')+'</dl></details>';
 const cl=s.grp?'Comment for all '+s.ids.length+' findings':'Your comment';
 h+='</div><div class="rv-foot"><textarea id="rcomment" class="rv-ta" rows="2" aria-label="'+cl+' (saved as you type)" placeholder="'+(s.grp?cl+': what should change?':'What should change?')+'">'+esc(ent(s).comment||'')+'</textarea>'
  +'<div class="rv-fr"><span class="rv-hint">'+(s.opts.length?'Approve takes the selected option':'Comments are saved as you type')+'<span class="rv-hide-md"> · <kbd>C</kbd> comment</span></span><span class="rv-btns">'
  +'<button class="rv-dec cm'+(d==='rework'?' on':'')+'" type="button" id="dsend" data-act="send"><span id="dsendl">Send comment</span><kbd class="rv-hide-md">Ctrl+Enter</kbd></button>'
  +'<button class="rv-dec ap'+(d==='approved'?' on':'')+'" type="button" id="dap" data-act="approve">'+CHECK.replace(/17/g,'14')+'<span id="daplbl">Approve</span><kbd class="rv-hide-md">A</kbd></button></span></div></div></section>';
 h+='<div class="rv-gut" role="separator" aria-orientation="vertical" aria-label="Width of the card" aria-valuemin="20" aria-valuemax="75" aria-valuenow="'+Math.round(P.split||40)+'" tabindex="0" title="Drag to resize · double-click to reset"></div>'
  +'<section class="rv-shot" aria-label="Screenshots"><figure class="rv-fig"><div class="rv-figbar">';
 if(m.shots&&m.shots.length>1)h+='<span class="rv-seg rv-tabs" role="tablist" aria-label="Screenshot pairs">'+m.shots.map((c,i)=>'<button type="button" role="tab" data-act="shot" data-p="'+i+'" aria-selected="'+(i===(u.p||0))+'" aria-pressed="'+(i===(u.p||0))+'" title="'+esc(c)+'">'+esc(shortCap(c))+'</button>').join('')+'</span>';
 h+='<span class="sp"></span>';
 if(!A)h+='<span class="mut rv-hide-sm" style="font-size:12.5px">'+(DATA.custom?'No '+esc(LA)+' screenshot':f.changed?'No after image was taken':'No after image until it is fixed')+'</span>';
 h+='<span class="rv-seg" role="group" aria-label="Screenshot">'
  +'<button type="button" data-act="view" data-v="before" aria-pressed="'+(v==='before')+'"'+(B?'':' disabled')+' title="'+esc(LB)+' ( 1 )">'+esc(shortLbl(LB))+'<kbd class="rv-hide-md">1</kbd></button>'
  +'<button type="button" data-act="view" data-v="after" aria-pressed="'+(v==='after')+'"'+(A?'':' disabled')+' title="'+esc(LA)+' ( 2 )">'+esc(shortLbl(LA))+'<kbd class="rv-hide-md">2</kbd></button>'
  +'<button type="button" data-act="view" data-v="both" aria-pressed="'+(v==='both')+'"'+(A&&B?'':' disabled')+' title="Both ( 3 )">Both<kbd class="rv-hide-md">3</kbd></button></span>';
 h+='<span class="rv-lay rv-hide-sm" role="group" aria-label="Arrangement of both screenshots">'
  +'<button class="rv-ib sm" type="button" data-act="lay" data-l="row" aria-pressed="'+(v==='both'&&P.lay!=='col')+'"'+(v==='both'?'':' disabled')+' title="Next to each other ( L )" aria-label="Next to each other"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3" y="4" width="8" height="16" rx="1.5"/><rect x="13" y="4" width="8" height="16" rx="1.5"/></svg></button>'
  +'<button class="rv-ib sm" type="button" data-act="lay" data-l="col" aria-pressed="'+(v==='both'&&P.lay==='col')+'"'+(v==='both'?'':' disabled')+' title="Below each other ( L )" aria-label="Below each other"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="4" y="3" width="16" height="8" rx="1.5"/><rect x="4" y="13" width="16" height="8" rx="1.5"/></svg></button><kbd class="rv-hide-md">L</kbd></span>';
 if(A||B)h+='<span class="rv-lay"><button class="rv-ib sm" type="button" data-act="zoom" title="Full screen ( F )" aria-label="Open the screenshot full screen"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg></button><kbd class="rv-hide-md">F</kbd></span>';
 h+='</div>';
 if(s.grp){const own=m.own&&m.own!==issue?m.own:'';h+='<div class="rv-cap"><span class="rv-cid">'+esc(m.id)+'</span>'+esc(m.title)+(own?' <span class="mut">· '+esc(own)+'</span>':'')+'</div>'}
 h+='<div class="rv-figbody'+(v==='both'?(P.lay==='col'?' lay-col':' lay-row'):' lay-one')+'">';
 const pane=(w,src,lbl)=>'<figure class="rv-pane"><figcaption title="'+esc(lbl)+'">'+esc(lbl)+'</figcaption>'+(src?'<button class="rv-shotbtn" type="button" data-act="zoom" data-w="'+w+'" aria-label="Enlarge the '+esc(lbl)+' screenshot"><img class="rv-img" src="'+src+'" alt="'+esc(lbl)+': '+esc(m.title)+'"></button>':'<div class="rv-noimg">No screenshot</div>')+'</figure>';
 if(v!=='after')h+=pane('b',B,LB);if(v!=='before'&&A)h+=pane('a',A,LA);
 h+='</div></figure></section></article>';
 main.innerHTML=h;
 const ta=$('rcomment'),flush=()=>{clearTimeout(ta._t);if(ta.value===(ent(s).comment||''))return;const at=now();s.ids.forEach(id=>{D[id]=Object.assign({},D[id],{comment:ta.value,at})});persist();renderRail();renderTop();renderDock()};
 ta._flush=flush;grow(ta);
 ta.addEventListener('input',()=>{grow(ta);renderDock();clearTimeout(ta._t);ta._t=setTimeout(flush,400)});ta.addEventListener('blur',flush);
 ta.addEventListener('keydown',e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();flush();sendComment(s)}});
 const det=main.querySelector('.rv-det');if(det)det.addEventListener('toggle',()=>u.det=det.open);
 const rp=main.querySelector('.rv-reply');if(rp){const p=rp.querySelector('p');rp.querySelector('.rv-more').hidden=!(u.more||p.scrollHeight>p.clientHeight+1)}
 renderDock()}
function renderDock(){const s=STEPS[cur],ap=$('dap'),sd=$('dsend'),ta=$('rcomment');if(!s||!ap||!sd)return;const d=ent(s).decision||'',has=!!(ta&&ta.value.trim());
 ap.classList.toggle('on',d==='approved');sd.classList.toggle('on',d==='rework');
 $('dsendl').textContent=d==='rework'?'Comment sent':'Send comment';
 ap.title=d==='approved'?'Approved'+(optOf(s)?' option '+optOf(s):'')+': press again to remove ( A )':'Approve'+(optOf(s)?' option '+optOf(s):'')+' ( A )';
 sd.title=d==='rework'?'Sent. Edits are saved as you type; press again to send it again ( Ctrl+Enter )':has?'Send the comment ( Ctrl+Enter )':'Write a comment first ( C )';
 sd.setAttribute('aria-disabled',!has&&d!=='rework')}
function renderList(){const hide=$('lhide').checked;let n=0;
 document.querySelectorAll('#lsf button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.s===lsF));document.querySelectorAll('#ldf button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.d===ldF));
 $('lcards').innerHTML=STEPS.filter(s=>{const k=skind(s);return(lsF==='all'||s.ids.some(id=>FI[id].status===lsF))&&(ldF==='all'||k===ldF||(ldF==='q'&&s.open))&&!(hide&&k==='approved'&&ldF!=='approved')}).map(s=>{n++;const k=skind(s),d=ent(s).decision,m=s.f;
  const th=s.ids.slice(0,1).flatMap(id=>[['b',LB],['a',LA]].filter(([w])=>IMG[id+':'+w]).map(([w,l])=>'<button type="button" data-act="lzoom" data-id="'+id+'" data-w="'+w+'" title="'+esc(l)+'"><img loading="lazy" src="'+IMG[id+':'+w]+'" alt="'+esc(l)+' '+esc(id)+'"></button>')).join('');
  return '<article class="lc k-'+k+'" data-i="'+s.i+'" id="lc-'+esc(s.key)+'"><div class="lc-m"><div class="rv-meta">'+meta(s,2)+'</div>'
   +'<h3><button class="lc-t" type="button" data-act="open">'+esc(s.title)+'</button></h3><p class="lc-p">'+esc((s.b&&s.b.issue)||m.issue)+'</p>'
   +'<div class="lc-f"><span class="mut">'+(s.grp?esc(s.ids.join(', ')):esc(m.page))+'</span><span class="sp"></span><button class="lc-b ap'+(d==='approved'?' on':'')+'" type="button" data-act="lap">Approve</button><button class="lc-b" type="button" data-act="open">Review →</button></div></div>'
   +(th?'<div class="lc-th">'+th+'</div>':'')+'</article>'}).join('')||'<p class="mut">Nothing matches these filters.</p>';
 $('lcount').textContent=n+' of '+STEPS.length+' steps'}
const HUB=window.REVIEW_HUB||null,AK=KEY+'-ask';
let A=Object.assign({session:null,msgs:[],open:true,last:null},store.get(AK,{})),askCtl=null,askProg='';
const saveAsk=()=>{A.msgs=A.msgs.slice(-80);store.set(AK,A)};
function md(t){const out=[];let list=null,tbl=null,code=null;
 const inl=x=>esc(x).replace(/`([^`]+)`/g,'<code>$1</code>').replace(/\*\*([^*]+)\*\*/g,'<b>$1</b>');
 const close=()=>{if(list){out.push('<'+list.t+'>'+list.i.map(x=>'<li>'+inl(x)+'</li>').join('')+'</'+list.t+'>');list=null}
  if(tbl){out.push('<table>'+tbl.map((r,i)=>'<tr>'+r.map(c=>i?'<td>'+inl(c)+'</td>':'<th>'+inl(c)+'</th>').join('')+'</tr>').join('')+'</table>');tbl=null}};
 for(const l of String(t||'').split('\n')){
  if(/^\s*```/.test(l)){if(code!==null){out.push('<pre>'+esc(code)+'</pre>');code=null}else{close();code=''}continue}
  if(code!==null){code+=l+'\n';continue}
  if(/^\s*\|/.test(l)){if(list)close();if(/^\s*\|?[\s:|-]+\|?\s*$/.test(l))continue;(tbl=tbl||[]).push(l.trim().replace(/^\||\|$/g,'').split('|').map(c=>c.trim()));continue}
  const b=/^\s*([-*•]|\d+[.)])\s+(.*)$/.exec(l);
  if(b){if(tbl)close();const t2=/\d/.test(b[1])?'ol':'ul';if(list&&list.t!==t2)close();(list=list||{t:t2,i:[]}).i.push(b[2]);continue}
  close();const h=/^#{1,6}\s+(.*)$/.exec(l);if(h)out.push('<p><b>'+inl(h[1])+'</b></p>');else if(l.trim())out.push('<p>'+inl(l)+'</p>')}
 if(code!==null)out.push('<pre>'+esc(code)+'</pre>');close();return out.join('')}
function cardCtx(s){return{card:s.label,title:s.title,findings:s.ids.map(id=>FI[id]),brief:s.b,options:s.opts,recommended:s.recn,decision:ent(s),screenshots:[LB,LA]}}
function renderAsk(){const on=!!(HUB&&HUB.ask);$('ask').hidden=!on;body.classList.toggle('has-ask',on);if(!on)return;const s=STEPS[cur];
 $('askq').placeholder=s?'Ask Claude about '+s.label+'…':'Ask Claude…';
 const has=A.msgs.length||askCtl||Q.length,na=A.msgs.filter(m=>m.r!=='u').length;$('askthread').hidden=!has||!A.open;$('askshow').hidden=!has||A.open;$('askshow').textContent=na+(na===1?' answer':' answers');$('askshow').title='Show the answers';
 $('askmsgs').innerHTML=A.msgs.map(m=>m.r==='u'?'<div class="am u">'+(m.card?'<button type="button" data-card="'+esc(m.card)+'" title="Go to this card">'+esc(m.card)+'</button>':'')+esc(m.t)+'</div>':m.r==='e'?'<div class="am e">'+esc(m.t)+'</div>':m.r==='s'?'<div class="am s"><div class="am-sh">'+(m.q?'Added to the queue for the reviewer':m.mode==='batch'?'Sent the queue to the reviewer':'Sent to the reviewer')+(m.mode==='chat'?' (whole chat)':m.mode==='summary'?' (summary)':'')+'</div>'+md(m.t)+'</div>':'<div class="am a">'+md(m.t)+'</div>').join('')
  +(askCtl?'<div class="am p">'+esc(askProg||'Thinking…')+'</div>':'');
 const rv=$('askrev');rv.hidden=!(HUB.reviewer&&A.msgs.some(m=>m.r==='a'));rv.title='Reviewer session: '+(HUB.reviewer||'');
 const qb=$('askqbtn');qb.hidden=!Q.length;qb.textContent=Q.length+' queued';qb.title='Show the queue for the reviewer';renderQueue();
 const b=$('asksend');b.innerHTML=askCtl?STOP:SEND;b.setAttribute('aria-label',askCtl?'Stop':'Ask');b.title=askCtl?'Stop':'Ask ( Enter )';b.classList.toggle('stop',!!askCtl);const ms=$('askmsgs');ms.scrollTop=ms.scrollHeight}
async function ask(){if(askCtl){askCtl.abort();return}const q=$('askq').value.trim(),s=STEPS[cur];if(!q||!s)return;
 const same=A.session&&A.last===s.label;A.msgs.push({r:'u',t:q,card:s.label});A.open=true;$('askq').value='';grow($('askq'));askProg='';askCtl=new AbortController();saveAsk();renderAsk();let got=false;
 try{const r=await fetch('api/ask',{method:'POST',headers:{'Content-Type':'application/json','X-Review-Token':HUB.token},signal:askCtl.signal,
   body:JSON.stringify({question:q,session:A.session,card:same?null:cardCtx(s),cardId:s.label})});
  if(!r.ok)throw new Error(r.status===403?'the hub was restarted, reload the page':'HTTP '+r.status);
  const rd=r.body.getReader(),dec=new TextDecoder();let buf='';
  for(;;){const{value,done}=await rd.read();if(done)break;buf+=dec.decode(value,{stream:true});let i;
   while((i=buf.indexOf('\n\n'))>=0){const blk=buf.slice(0,i);buf=buf.slice(i+2);let ev='',data='';
    for(const l of blk.split('\n')){if(l.startsWith('event: '))ev=l.slice(7);else if(l.startsWith('data: '))data+=l.slice(6)}
    if(!data)continue;const d=JSON.parse(data);
    if(ev==='progress'){askProg=d.text;renderAsk()}else if(ev==='answer'){got=true;A.msgs.push({r:'a',t:d.text});if(d.session)A.session=d.session;A.last=s.label}else if(ev==='failure'){got=true;A.msgs.push({r:'e',t:d.message})}}}
  if(!got)A.msgs.push({r:'e',t:'No answer came back.'})}
 catch(e){A.msgs.push({r:'e',t:e.name==='AbortError'?'Stopped.':'Could not ask: '+e.message})}
 askCtl=null;saveAsk();renderAsk()}
let Q=[],askMode='summary';
function renderQueue(){$('askqueue').hidden=!$('askqueue').dataset.open||!Q.length;$('askqlist').innerHTML=Q.map(it=>'<details class="aq"><summary><b>'+esc(it.cards)+'</b>'+(it.mode==='chat'?'Whole chat':'Summary')+(it.note?' · '+esc(it.note):'')+'<button type="button" data-rm="'+esc(it.id)+'">Remove</button></summary><div class="aq-t">'+md(it.text)+'</div></details>').join('')}
async function hubPost(url,body){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-Review-Token':HUB.token},body:JSON.stringify(body)});
 const j=await r.json().catch(()=>({}));if(!r.ok||j.error)throw new Error(r.status===403?'the hub was restarted, reload the page':j.error||'HTTP '+r.status);return j}
async function loadQueue(){if(!HUB||!HUB.reviewer)return;try{Q=(await (await fetch('api/queue',{cache:'no-store'})).json()).items||[];renderAsk()}catch(e){}}
async function sendReviewer(queue){const st=$('askst'),bs=[$('asknow'),$('askqadd')];bs.forEach(x=>x.disabled=true);
 st.textContent=(askMode==='summary'?'Writing the summary':'Preparing the chat')+(queue?' for the queue…':' and sending it…');
 try{const j=await hubPost('api/send',{mode:askMode,queue,session:A.session,note:$('asknote').value,msgs:A.msgs.filter(m=>m.r==='u'||m.r==='a')});
  if(queue){Q=j.items||Q;A.msgs.push({r:'s',t:j.item.text,mode:askMode,q:true})}else A.msgs.push({r:'s',t:j.message,mode:askMode});
  $('asknote').value='';$('askbox').hidden=true;st.textContent='';saveAsk();renderAsk()}
 catch(e){st.textContent=(queue?'Not queued: ':'Not sent: ')+e.message}bs.forEach(x=>x.disabled=false)}
$('askrev').onclick=()=>{const bx=$('askbox');bx.hidden=!bx.hidden;$('askst').textContent='';if(!bx.hidden)$('asknote').focus()};
$('askmode').onclick=e=>{const b=e.target.closest('button[data-m]');if(!b)return;askMode=b.dataset.m;$('askmode').querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',x===b))};
$('askx').onclick=()=>{$('askbox').hidden=true};
$('asknow').onclick=()=>sendReviewer(false);$('askqadd').onclick=()=>sendReviewer(true);
$('asknote').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();sendReviewer(false)}};
$('askqbtn').onclick=()=>{const q=$('askqueue');q.dataset.open=q.dataset.open?'':'1';A.open=true;saveAsk();renderAsk()};
$('askqclose').onclick=()=>{$('askqueue').dataset.open='';renderAsk()};
$('askqlist').onclick=async e=>{const b=e.target.closest('button[data-rm]');if(!b)return;e.preventDefault();try{Q=(await hubPost('api/queue',{action:'remove',id:b.dataset.rm})).items||[];renderAsk()}catch(x){$('askqst').textContent=x.message}};
$('askqsend').onclick=async()=>{const b=$('askqsend'),st=$('askqst');b.disabled=true;st.textContent='Sending '+Q.length+' topic'+(Q.length>1?'s':'')+'…';
 try{const j=await hubPost('api/queue',{action:'send'});Q=j.items||[];A.msgs.push({r:'s',t:j.message,mode:'batch'});st.textContent='';$('askqueue').dataset.open='';saveAsk();renderAsk()}
 catch(e){st.textContent='Not sent: '+e.message}b.disabled=false};
$('askform').onsubmit=e=>{e.preventDefault();ask()};loadQueue();
$('askq').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.ctrlKey&&!e.isComposing){e.preventDefault();ask()}});
$('askq').addEventListener('input',()=>grow($('askq')));
$('asknew').onclick=()=>{if(askCtl)askCtl.abort();A={session:null,msgs:[],open:true,last:null};saveAsk();renderAsk();$('askq').focus()};
$('askmin').onclick=()=>{A.open=false;saveAsk();renderAsk()};
$('askshow').onclick=()=>{A.open=true;saveAsk();renderAsk()};
$('askmsgs').onclick=e=>{const b=e.target.closest('button[data-card]');if(!b)return;const st=stepOf(b.dataset.card);if(st)go(st.i)};
function render(){renderTop();renderSync();renderAsk();if(P.mode==='review'){renderRail();renderStep()}else renderList()}

if(!/^\/r\//.test(location.pathname))$('bhub').remove();
$('brail').onclick=()=>setRail(narrow.matches?!over:!P.rail);$('scrim').onclick=()=>setRail(false);
const mItems=()=>[...$('menu').querySelectorAll('.rv-mi')].filter(b=>b.offsetParent);
function menuOpen(on,focus){$('menu').hidden=!on;$('bmenu').setAttribute('aria-expanded',!!on);if(on&&focus){const it=mItems();(it.find(b=>b.getAttribute('aria-checked')==='true')||it[0]).focus()}}
$('bmenu').onclick=e=>menuOpen($('menu').hidden,e.detail===0);
$('bmenu').addEventListener('keydown',e=>{if(e.key==='ArrowDown'){e.preventDefault();menuOpen(true,true)}});
$('menu').addEventListener('keydown',e=>{const it=mItems(),i=it.indexOf(document.activeElement),n=it.length,k=e.key;
 if(k==='ArrowDown'||k==='ArrowUp'){e.preventDefault();const dn=k==='ArrowDown';it[i<0?(dn?0:n-1):(i+(dn?1:-1)+n)%n].focus()}
 else if(k==='Home'){e.preventDefault();it[0].focus()}else if(k==='End'){e.preventDefault();it[n-1].focus()}
 else if(k==='Escape'){e.preventDefault();e.stopPropagation();menuOpen(false);$('bmenu').focus()}else if(k==='Tab')menuOpen(false)});
document.addEventListener('pointerdown',e=>{if(!$('menu').hidden&&!e.target.closest('#menu,#bmenu'))menuOpen(false)});
function cycleTheme(){P.theme={auto:'light',light:'dark',dark:'auto'}[P.theme]||'auto';savePrefs();renderTop()}
function showHelp(on){$('help').hidden=!on;if(on)$('hclose').focus()}
$('mrev').onclick=()=>{menuOpen(false);setMode('review')};$('mlist').onclick=()=>{menuOpen(false);setMode('list')};
$('mauto').onclick=()=>{P.auto=!P.auto;savePrefs();renderTop()};$('mcomfy').onclick=()=>{P.compact=!P.compact;savePrefs();render()};
$('mtheme').onclick=cycleTheme;$('mhelp').onclick=()=>{menuOpen(false);showHelp(true)};$('mexp').onclick=()=>{menuOpen(false);exportD()};
$('bhelp').onclick=()=>showHelp($('help').hidden);$('hclose').onclick=()=>showHelp(false);$('help').onclick=e=>{if(e.target===$('help'))showHelp(false)};
$('rf').onclick=e=>{const b=e.target.closest('button');if(b){railF=b.dataset.f;renderRail()}};
$('rfind').oninput=e=>{railQ=e.target.value;renderRail()};
$('rows').onclick=$('dots').onclick=e=>{const b=e.target.closest('[data-go]');if(b)go(+b.dataset.go)};
$('tundo').onclick=undo;$('tclose').onclick=()=>$('toast').hidden=true;
$('rmain').addEventListener('click',e=>{const t=e.target.closest('[data-act]');if(!t)return;const s=STEPS[cur],a=t.dataset.act;
 if(a==='view'){ui(s).v=t.dataset.v;renderStep()}else if(a==='member'){ui(s).m=+t.dataset.m;ui(s).v=null;ui(s).p=0;renderStep()}
 else if(a==='shot'){ui(s).p=+t.dataset.p;ui(s).v=null;renderStep()}
 else if(a==='opt'){setStep(s,{option:+t.dataset.n},true);renderStep();renderRail()}
 else if(a==='clear'){setStep(s,{decision:''},true);toast('Decision removed · '+s.label,true);render()}
 else if(a==='send')sendComment(s);else if(a==='approve')decide(s,'approved');
 else if(a==='more'){const u=ui(s);u.more=!u.more;t.closest('.rv-reply').classList.toggle('all',u.more);t.textContent=u.more?'Show less':'Show all'}
 else if(a==='lay')setLay(t.dataset.l)
 else if(a==='zoom')openZoom(s,ui(s).m,t.dataset.w)});
function setLay(l){P.lay=l==='col'?'col':'row';savePrefs();renderStep()}
function applySplit(){body.style.setProperty('--split',(P.split||40)+'%');const g=document.querySelector('.rv-gut');if(g)g.setAttribute('aria-valuenow',Math.round(P.split||40))}
function setSplit(p){if(!isFinite(p))return;P.split=Math.round(Math.min(75,Math.max(20,p))*10)/10;applySplit()}
$('rmain').addEventListener('pointerdown',e=>{const g=e.target.closest('.rv-gut');if(!g||e.button!==0)return;e.preventDefault();
 const r=g.parentElement.getBoundingClientRect();g.setPointerCapture(e.pointerId);body.classList.add('resizing');
 const mv=ev=>setSplit((ev.clientX-r.left-7)/r.width*100),up=()=>{g.removeEventListener('pointermove',mv);g.removeEventListener('pointerup',up);g.removeEventListener('pointercancel',up);body.classList.remove('resizing');savePrefs()};
 g.addEventListener('pointermove',mv);g.addEventListener('pointerup',up);g.addEventListener('pointercancel',up)});
$('rmain').addEventListener('dblclick',e=>{if(e.target.closest('.rv-gut')){P.split=null;applySplit();savePrefs()}});
$('lcards').addEventListener('click',e=>{const t=e.target.closest('[data-act]');if(!t)return;const c=t.closest('.lc'),s=STEPS[+c.dataset.i],a=t.dataset.act;
 if(a==='open'){cur=s.i;setMode('review');go(s.i)}else if(a==='lap')decide(s,'approved');
 else if(a==='lzoom')openZoom(s,Math.max(0,s.ids.indexOf(t.dataset.id)),t.dataset.w)});
$('lsf').onclick=e=>{const b=e.target.closest('button');if(b){lsF=b.dataset.s;renderList()}};
$('ldf').onclick=e=>{const b=e.target.closest('button');if(b){ldF=b.dataset.d;renderList()}};
$('lhide').onchange=renderList;
{const tb=document.querySelectorAll('#ltf button');tb.forEach(x=>x.onclick=()=>{tb.forEach(y=>y.setAttribute('aria-pressed',y===x));const v=x.dataset.t;document.querySelectorAll('tr[data-t]').forEach(r=>r.style.display=(v==='all'||r.dataset.t===v)?'':'none')})}
document.addEventListener('click',e=>{const a=e.target.closest('a[data-fid]');if(!a)return;const s=stepOf(a.dataset.fid);if(!s)return;e.preventDefault();setMode('review');go(s.i);ui(s).m=Math.max(0,s.ids.indexOf(a.dataset.fid));renderStep()});
function exportD(){const out={report:TITLE,exported:now(),decisions:D};const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(out,null,1)],{type:'application/json'}));a.download='review-decisions.json';a.click();toast('Exported '+Object.keys(D).length+' entries',false)}
$('bexp').onclick=exportD;
$('limp').onclick=()=>$('ifile').click();
$('ifile').onchange=async e=>{const f=e.target.files[0];if(!f)return;try{const j=JSON.parse(await f.text());const n=merge(j.decisions||j);persist();render();toast('Imported '+n+' newer entries',false)}catch(err){toast('Import failed: '+err.message,false)}e.target.value=''};
$('lcopy').onclick=async()=>{const lines=[];STEPS.forEach(s=>{const k=skind(s),d=ent(s);if(k==='rework'||k==='commented'||(k==='approved'&&optOf(s)))lines.push(s.ids.join(', ')+' ['+(k==='rework'?'needs work':k==='commented'?'comment':'approved option '+optOf(s))+']'+((d.comment||'').trim()?': '+d.comment.trim():''))});
 const txt=lines.join('\n')||'No items need work.';try{await navigator.clipboard.writeText(txt);toast('Copied '+lines.length+' items',false)}catch(err){prompt('Copy:',txt)}};

let Z=null;
function openZoom(s,mi,w){const m=FI[s.ids[mi||0]],K=(mi||0)===ui(s).m?ik(s,m):m.id,list=[['b',LB],['a',LA]].filter(([x])=>IMG[K+':'+x]);if(!list.length)return;
 const v=ui(s).v;let idx=w?list.findIndex(x=>x[0]===w):v==='after'?list.findIndex(x=>x[0]==='a'):0;Z={m,k:K,list,idx:Math.max(0,idx),s:1,x:0,y:0,fit:1};$('zoom').hidden=false;zshow()}
function zshow(){const[w]=Z.list[Z.idx],img=$('zimg');$('zid').textContent=Z.m.id;
 $('ztabs').innerHTML=Z.list.map(([x,l],i)=>'<button type="button" data-zi="'+i+'" aria-pressed="'+(i===Z.idx)+'">'+l+' <span class="rv-kbd">'+(i+1)+'</span></button>').join('');
 img.onload=zfit;img.src=IMG[Z.k+':'+w];if(img.complete&&img.naturalWidth)zfit()}
function zfit(){const r=$('zvp').getBoundingClientRect(),img=$('zimg'),iw=img.naturalWidth||1,ih=img.naturalHeight||1;const s=Math.min(1,(r.width-32)/iw,(r.height-32)/ih);Z.fit=s;Z.s=s;Z.x=(r.width-iw*s)/2;Z.y=(r.height-ih*s)/2;zapply()}
function zapply(){$('zimg').style.transform='translate('+Z.x+'px,'+Z.y+'px) scale('+Z.s+')';$('zpct').textContent=Math.round(Z.s*100)+' %'}
function zat(f,cx,cy){const ns=Math.min(8,Math.max(.05,Z.s*f));Z.x=cx-(cx-Z.x)*ns/Z.s;Z.y=cy-(cy-Z.y)*ns/Z.s;Z.s=ns;zapply()}
function zclose(){$('zoom').hidden=true;Z=null}
$('zclose').onclick=zclose;$('zfit').onclick=()=>zfit();
$('ztabs').onclick=e=>{const b=e.target.closest('[data-zi]');if(b){Z.idx=+b.dataset.zi;zshow()}};
{const vp=$('zvp');let drag=null,moved=false;
 vp.addEventListener('wheel',e=>{if(!Z)return;e.preventDefault();const r=vp.getBoundingClientRect();zat(e.deltaY<0?1.15:1/1.15,e.clientX-r.left,e.clientY-r.top)},{passive:false});
 vp.addEventListener('pointerdown',e=>{if(!Z)return;drag={x:e.clientX,y:e.clientY,ox:Z.x,oy:Z.y};moved=false;vp.setPointerCapture(e.pointerId);vp.classList.add('drag')});
 vp.addEventListener('pointermove',e=>{if(!drag)return;const dx=e.clientX-drag.x,dy=e.clientY-drag.y;if(Math.abs(dx)+Math.abs(dy)>3)moved=true;Z.x=drag.ox+dx;Z.y=drag.oy+dy;zapply()});
 const end=()=>{drag=null;vp.classList.remove('drag')};vp.addEventListener('pointerup',end);vp.addEventListener('pointercancel',end);
 vp.addEventListener('dblclick',e=>{const r=vp.getBoundingClientRect();if(Math.abs(Z.s-Z.fit)<.01&&Z.fit<1)zat(1/Z.s,e.clientX-r.left,e.clientY-r.top);else zfit()});
 vp.addEventListener('click',e=>{if(!moved&&e.target===vp)zclose()});
 window.addEventListener('resize',()=>{if(Z)zfit()})}

document.addEventListener('keydown',e=>{const key=e.key;
 if(Z){const r=$('zvp').getBoundingClientRect();if(key==='Escape')zclose();else if(key==='0')zfit();else if(key==='+'||key==='=')zat(1.25,r.width/2,r.height/2);else if(key==='-')zat(.8,r.width/2,r.height/2);
  else if(/^[12]$/.test(key)&&Z.list[+key-1]){Z.idx=+key-1;zshow()}else if((key==='ArrowRight'||key==='ArrowLeft')&&Z.list.length>1){Z.idx=1-Z.idx;zshow()}else return;e.preventDefault();return}
 const t=e.target,inField=/^(TEXTAREA|INPUT|SELECT)$/.test(t.tagName)||t.isContentEditable;
 if(key==='Escape'){if(!$('help').hidden){showHelp(false);return}if(!$('menu').hidden){menuOpen(false);$('bmenu').focus();return}if(inField){t.blur();return}if(narrow.matches&&over){setRail(false);return}$('toast').hidden=true;return}
 if(t.closest&&t.closest('.rv-gut')&&(key==='ArrowLeft'||key==='ArrowRight')){setSplit((P.split||40)+(key==='ArrowLeft'?-2:2));savePrefs();e.preventDefault();return}
 if(inField)return;
 if((e.ctrlKey||e.metaKey)&&!e.shiftKey&&!e.altKey&&key.toLowerCase()==='z'){undo();e.preventDefault();return}
 if(e.ctrlKey||e.metaKey||e.altKey)return;
 const k=key.length===1?key.toLowerCase():key;
 if(key==='?'){showHelp($('help').hidden);e.preventDefault();return}
 if(k==='t'){cycleTheme();e.preventDefault();return}
 if(k==='v'){setMode(P.mode==='review'?'list':'review');e.preventDefault();return}
 if(P.mode!=='review'){if(k==='z'){undo();e.preventDefault()}return}
 const s=STEPS[cur];
 const act={a:()=>decide(s,'approved'),n:()=>sendComment(s),c:focusComment,z:undo,ArrowRight:()=>go(cur+1),ArrowLeft:()=>go(cur-1),j:()=>go(cur+1),k:()=>go(cur-1),'[':()=>setRail(narrow.matches?!over:!P.rail),
  f:()=>s&&openZoom(s,ui(s).m),q:()=>{if(HUB&&HUB.ask)$('askq').focus()},'1':()=>setView('before'),'2':()=>setView('after'),'3':()=>setView('both'),l:()=>{if(s&&ui(s).v!=='before'&&ui(s).v!=='after'){setLay(P.lay==='col'?'row':'col')}}}[k];
 if(act){act();e.preventDefault()}});
narrow.addEventListener('change',()=>{over=false;renderTop();renderRail()});
setInterval(()=>{if(!document.hidden)pull()},15000);setInterval(renderSync,30000);window.addEventListener('focus',pull);
render();pull();
})();
</script></body></html>'''


def js(v):
    return json.dumps(v, ensure_ascii=False).replace('</', '<\\/')


os.makedirs(os.path.dirname(OUT), exist_ok=True)
page = (PAGE.replace('__LIGHT__', LIGHT).replace('__DARK__', DARK).replace('__LANG__', esc(LANG)).replace('__LB__', esc(LBL_B)).replace('__LA__', esc(LBL_A).lower()).replace('__PTITLE__', esc(cfg.get('pageTitle', 'UI Sweep Report'))).replace('__LIST__', LIST_HTML)
        .replace('__DATA__', js(DATA)).replace('__PRELOAD__', js(preload)).replace('__IMG__', js(IMG)))
open(OUT, 'w', encoding='utf-8').write(page)
meta_steps, by_group = [], {}
for f in data_findings:
    g = f['group']
    if g and g in by_group:
        by_group[g]['ids'].append(f['id'])
        continue
    st = {'key': g or f['id'], 'ids': [f['id']], 'open': bool(((data_groups.get(g) if g else data_briefs.get(f['id'])) or {}).get('open'))}
    if g:
        by_group[g] = st
    meta_steps.append(st)
json.dump({'title': TITLE, 'subtitle': cfg.get('subtitle', ''), 'page': os.path.basename(OUT), 'findings': len(findings),
           'generated': datetime.datetime.now().astimezone().isoformat(timespec='seconds'), 'steps': meta_steps},
          open(os.path.join(os.path.dirname(OUT), 'review-meta.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
missing = sorted(j['id'] for j in findings if j['id'] not in status)
no_desc = sorted(j['id'] for j in findings if not j['_issue'])
print('written', OUT, round(os.path.getsize(OUT) / 1e6, 1), 'MB;', len(findings), 'findings;', len(coverage), 'coverage rows; without status:', ' '.join(missing) or '-',
      '; without plain-language issue (card falls back to the finding description):', ' '.join(no_desc) or '-',
      '; hidden by hideStatuses:', len(hidden))
