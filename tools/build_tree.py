"""生成剧情树：docs/剧情树.html

内容：全剧剧情树、结局判定、第一章详细剧情树（从剧本自动生成）、变量表、可达状态覆盖表。
覆盖表里的测试结果来自 tests/coverage_result.json（先运行 tests/run_routes.py）。

用法：python3 tools/build_tree.py
"""
import collections
import html
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import story  # noqa: E402

CH1 = os.path.join(ROOT, 'scripts', 'ch1_v2.json')
FULL = os.path.join(ROOT, 'scripts', 'full_game.json')
COV = os.path.join(ROOT, 'tests', 'coverage_result.json')
OUT = os.path.join(ROOT, 'docs', '剧情树.html')
NUM = '一二三四五六七八'

e = lambda s: html.escape(str(s))  # noqa: E731


def lab(s):
    """Mermaid 节点 / 连线文字。"""
    return '"' + str(s).replace('"', '#quot;') + '"'


def fmt_set(st):
    out = []
    for k, v in (st or {}).items():
        out.append(f'{k} {v}' if isinstance(v, str) else f'{k} = {v}')
    return ' · '.join(out)


def mmss(s):
    return f'{s // 60}:{s % 60:02d}'


# ---------- 第一章剧情树 ----------
def ch1_graph(script, order):
    sc = script['scenes']
    L = ['flowchart TD']
    cls = collections.defaultdict(list)
    for sid, s in sc.items():
        title = s.get('title', sid)
        variants = []

        def scan(steps):
            for x in steps:
                if 'if' in x:
                    gotos = [y for y in x.get('then', []) + x.get('else', []) if 'goto' in y]
                    if not gotos:
                        variants.append(x['if'])
                    scan(x.get('then', []))
                    scan(x.get('else', []))
        scan(s['steps'])
        text = f'<b>{title}</b>'
        if variants:
            text += '<br/>' + '<br/>'.join(f'台词变体：{v}' for v in variants)
        L.append(f'  {sid}[{lab(text)}]')
        steps_json = json.dumps(s['steps'], ensure_ascii=False)
        if '"kind": "bad"' in steps_json:
            cls['bad'].append(sid)
        elif '"kind": "chapter"' in steps_json:
            cls['endc'].append(sid)
        elif '"choice"' in steps_json:
            cls['pick'].append(sid)
        elif sid.startswith(('s_c1', 's_c2', 's_c3', 's_c4')):
            cls['branch'].append(sid)

    for sid, s in sc.items():
        cond_goto = False

        def walk(steps, cond=None):
            nonlocal cond_goto
            for x in steps:
                if 'if' in x:
                    walk(x.get('then', []), x['if'])
                    walk(x.get('else', []), f"不满足 {x['if']}")
                elif 'goto' in x:
                    cond_goto = True
                    L.append(f'  {sid} -->|{lab(cond or "")}| {x["goto"]}')
                elif 'choice' in x:
                    q = f'{sid}_q'
                    head = f'选择{NUM[order[sid] - 1]}<br/>{x["choice"]}'
                    if x.get('timer'):
                        head += f'<br/>（{x["timer"]} 秒倒计时）'
                    L.append(f'  {sid} --> {q}{{{{{lab(head)}}}}}')
                    cls['q'].append(q)
                    for j, o in enumerate(x['options']):
                        t = f'{order[sid]}{"ABCD"[j]} {o["text"]}'
                        if o.get('set'):
                            t += '<br/>' + fmt_set(o['set'])
                        L.append(f'  {q} -->|{lab(t)}| {o["goto"]}')
                    if x.get('timer'):
                        t = f'{order[sid]}T 超时：{x["timeout"]["text"]}'
                        if x['timeout'].get('set'):
                            t += '<br/>' + fmt_set(x['timeout']['set'])
                        L.append(f'  {q} -.->|{lab(t)}| {x["timeout"]["goto"]}')
                elif 'end' in x:
                    n = f'{sid}_end'
                    L.append(f'  {sid} --> {n}([{lab(x["end"])}])')
                    cls['bad' if x.get('kind') == 'bad' else 'endc'].append(n)
                    if x.get('retry'):
                        L.append(f'  {n} -.->|{lab("重新入住 · " + fmt_set(x.get("set")))}| {script["start"]}')
        walk(s['steps'])
        if s.get('next'):
            L.append(f'  {sid} -->|{lab("其余情况" if cond_goto else "")}| {s["next"]}')
    L = [x.replace('|""|', '') for x in L]
    L.append('  classDef pick fill:#3b2f5c,stroke:#8f7fd6,color:#fff')
    L.append('  classDef q fill:#ff4d5e,stroke:#ff4d5e,color:#fff')
    L.append('  classDef branch fill:#24364d,stroke:#5d86b8,color:#fff')
    L.append('  classDef bad fill:#40404c,stroke:#8a96ad,color:#fff,stroke-dasharray:4 3')
    L.append('  classDef endc fill:#1f5c45,stroke:#3fb68b,color:#fff')
    for c, ids in cls.items():
        L.append(f'  class {",".join(ids)} {c}')
    return '\n'.join(L)


# ---------- 全剧剧情树 ----------
def full_graph(full):
    L = ['flowchart TD']
    ch = full['chapters']
    for c in ch:
        t = f'<b>第 {c["n"]} 章《{c["title"]}》</b><br/>{c["days"]}' + ('<br/>【Demo】' if c.get('demo') else '')
        L.append(f'  C{c["n"]}[{lab(t)}]')
    ee = {x['chapter']: x for x in full['early_endings']}
    for i, c in enumerate(ch[:-1]):
        n = c['n']
        if n in ee:
            x = ee[n]
            L.append(f'  C{n} -->|{lab(x["cond"])}| {x["id"]}([{lab(x["type"] + "：" + x["name"])}])')
            if x['retry'] != '待定':
                L.append(f'  {x["id"]} -.->|{lab("重新入住")}| C{n}')
            else:
                L.append(f'  {x["id"]} -.->|{lab("能否重来：待定")}| {x["id"]}_r((" "))')
            L.append(f'  C{n} -->|{lab("其余情况")}| C{ch[i + 1]["n"]}')
        else:
            L.append(f'  C{n} --> C{ch[i + 1]["n"]}')
    prev = f'C{ch[-1]["n"]}'
    for j in full['judge']:
        jid = f'J{j["order"]}'
        arrow = '-->|否|' if j['order'] > 1 else '-->'
        L.append(f'  {prev} {arrow} {jid}{{{{{lab("判定 " + str(j["order"]) + "<br/>" + j["cond"])}}}}}')
        for x in j['endings']:
            L.append(f'  {jid} -->|{lab(x.get("when", "是"))}| {x["id"]}([{lab(x["type"] + "：" + x["name"])}])')
        prev = jid
    L.append('  classDef ch fill:#24364d,stroke:#5d86b8,color:#fff')
    L.append('  classDef demo fill:#3b2f5c,stroke:#8f7fd6,color:#fff')
    L.append('  classDef j fill:#ff4d5e,stroke:#ff4d5e,color:#fff')
    L.append('  classDef bad fill:#40404c,stroke:#8a96ad,color:#fff,stroke-dasharray:4 3')
    L.append('  classDef good fill:#1f5c45,stroke:#3fb68b,color:#fff')
    L.append('  classDef hid fill:#6b4a12,stroke:#e0a83a,color:#fff')
    L.append('  classDef none fill:transparent,stroke:transparent')
    L.append('  class ' + ','.join(f'C{c["n"]}' for c in ch if not c.get('demo')) + ' ch')
    L.append('  class ' + ','.join(f'C{c["n"]}' for c in ch if c.get('demo')) + ' demo')
    L.append('  class ' + ','.join(f'J{j["order"]}' for j in full['judge']) + ' j')
    bad = [x['id'] for x in full['early_endings']] + [x['id'] for j in full['judge'] for x in j['endings'] if x['type'] == '坏结局']
    hid = [x['id'] for j in full['judge'] for x in j['endings'] if x['type'] == '隐藏结局']
    good = [x['id'] for j in full['judge'] for x in j['endings'] if x['id'] not in bad + hid]
    L.append('  class ' + ','.join(bad) + ' bad')
    L.append('  class ' + ','.join(good) + ' good')
    L.append('  class ' + ','.join(hid) + ' hid')
    undecided = [x['id'] + '_r' for x in full['early_endings'] if x['retry'] == '待定']
    if undecided:
        L.append('  class ' + ','.join(undecided) + ' none')
    return '\n'.join(L)


# ---------- 变量表 ----------
def var_rows(script, routes, full, order):
    setters = collections.defaultdict(list)
    users = collections.defaultdict(list)
    sc = script['scenes']
    for sid, s in sc.items():
        t = s.get('title', sid)

        def walk(steps):
            for x in steps:
                if 'choice' in x:
                    for j, o in enumerate(x['options']):
                        for k, v in (o.get('set') or {}).items():
                            setters[k].append(f'选择{NUM[order[sid] - 1]} {"ABCD"[j]}（{v}）')
                    if x.get('timeout'):
                        for k, v in (x['timeout'].get('set') or {}).items():
                            setters[k].append(f'选择{NUM[order[sid] - 1]} 超时（{v}）')
                elif 'end' in x:
                    for k, v in (x.get('set') or {}).items():
                        setters[k].append(f'{t}（{v}）')
                elif 'if' in x:
                    k = story.COND.match(x['if']).group(1)
                    users[k].append(f'{t}：{x["if"]}')
                    walk(x.get('then', []))
                    walk(x.get('else', []))
                elif 'set' in x:
                    for k, v in x['set'].items():
                        setters[k].append(f'{t}（{v}）')
        walk(s['steps'])
    for r in script.get('rules', []):
        if r.get('reveal'):
            users[r['reveal']].append('守则面板：= 1 时揭开第 7 条胶带')
    rows = []
    persist = set(script.get('persist', []))
    for k, init in script['vars'].items():
        vals = sorted({r['vars'][k] for r in routes})
        plan = full['var_plan'].get(k, {})
        rows.append([k, plan.get('range', ''), init, '、'.join(map(str, vals)),
                     '<br/>'.join(map(e, setters.get(k, []))) or '—',
                     '<br/>'.join(map(e, users.get(k, []))) or '—',
                     e(plan.get('later', '')), '保留' if k in persist else '清零'])
    return rows


def main():
    script = story.load(CH1)
    full = story.load(FULL)
    routes = story.routes(script)
    order = story.choice_order(script)
    cov = json.load(open(COV, encoding='utf8')) if os.path.exists(COV) else None
    tested = {r['id']: r for r in cov['routes']} if cov else {}

    # 覆盖统计
    first = [r for r in routes if not r['retry_from']]
    retry = [r for r in routes if r['retry_from']]
    end_states = {json.dumps({k: v for k, v in r['vars'].items()}, sort_keys=True, ensure_ascii=False) for r in routes}
    scene_hits = collections.Counter(s for r in routes for s in set(r['trail']))
    pick_hits = collections.Counter(p for r in routes for p in r['picks'])
    br_hits = collections.Counter(b for r in routes for b in set(r['branches']))
    ok_n = sum(1 for r in routes if tested.get(r['id'], {}).get('ok'))
    ch_est = [tested[r['id']]['est'] for r in routes if r['id'] in tested and r['end'].get('kind') == 'chapter']
    under10 = [r for r in routes if r['id'] in tested and r['end'].get('kind') == 'chapter' and tested[r['id']]['est'] < 600]

    P = []
    a = P.append
    a('<title>合租守则 剧情树</title>')
    a('<style>' + CSS + '</style>')
    a('<header><h1>《合租守则》剧情树</h1>')
    a(f'<p class="sub">第一章剧本：{e(os.path.relpath(CH1, ROOT))} · 结局规则：2026-12-01 定稿'
      + (f' · 全路线测试：{e(cov["tested_at"])}' if cov else ' · <b class="warn">还没有运行全路线测试</b>') + '</p>')
    a('<div class="stats">')
    for big, small in [(len(full['chapters']), '章'), (10, '个结局'), (max(order.values()), '个第一章选择'),
                       (len(routes), '条第一章可达路线'), (f'{ok_n}/{len(routes)}', '条测试通过'),
                       (f'{mmss(min(ch_est))}–{mmss(max(ch_est))}' if ch_est else '—', '第一章预计成片')]:
        a(f'<div><b>{e(big)}</b><span>{e(small)}</span></div>')
    a('</div>')
    a('<nav><a href="#full">全剧剧情树</a><a href="#judge">结局判定</a><a href="#ch1">第一章剧情树</a>'
      '<a href="#vars">变量表</a><a href="#cov">可达状态覆盖</a><a href="#todo">待定事项</a></nav></header><main>')

    # 1 全剧
    a('<section id="full"><h2>1. 全剧剧情树</h2>')
    a('<p class="lead">8 章主线，2 个章内坏结局，第 8 章按固定顺序判定其余 8 个结局。满足前面的判定，就不再看后面的，每个玩家只会进一个结局。</p>')
    a('<div class="legend"><i class="k demo"></i>Demo 章<i class="k ch"></i>正片章<i class="k j"></i>判定<i class="k good"></i>结局<i class="k hid"></i>隐藏结局<i class="k bad"></i>坏结局</div>')
    a(f'<div class="dia"><pre class="mermaid">{e(full_graph(full))}</pre></div>')
    a('<table><tr><th>章</th><th>天数</th><th>主要剧情</th><th>章末钩子</th><th>设定的变量</th></tr>')
    for c in full['chapters']:
        a(f'<tr><td class="nw">第 {c["n"]} 章《{e(c["title"])}》</td><td class="nw">{e(c["days"])}</td><td>{e(c["story"])}</td>'
          f'<td>{e(c["hook"]) or "—"}</td><td>{e("、".join(c["sets"])) or "—"}</td></tr>')
    a('</table></section>')

    # 2 判定
    a('<section id="judge"><h2>2. 结局判定</h2>')
    a('<table><tr><th>时机</th><th>条件</th><th>结局</th><th>之后</th></tr>')
    for x in full['early_endings']:
        a(f'<tr><td class="nw">第 {x["chapter"]} 章当场</td><td>{e(x["cond"])}</td><td class="nw">{e(x["type"])}「{e(x["name"])}」</td><td>{e(x["retry"])}</td></tr>')
    for j in full['judge']:
        names = '<br/>'.join(f'{e(x["type"])}「{e(x["name"])}」' + (f'（{e(x["when"])}）' if x.get('when') else '') for x in j['endings'])
        a(f'<tr><td class="nw">第 8 章 · 判定 {j["order"]}</td><td>{e(j["cond"])}</td><td>{names}</td><td>结束</td></tr>')
    a('</table><p class="note">判定 5 一定有结果：第 6 章路线锁定是必经选择，不设倒计时，所以「路线女主」一定有值。</p></section>')

    # 3 第一章
    a('<section id="ch1"><h2>3. 第一章《入住》详细剧情树</h2>')
    a(f'<p class="lead">从剧本自动生成：{len(script["scenes"])} 个场景；玩家会遇到 {max(order.values())} 个选择（共 {len(order)} 个选择节点，有的选择按前面的经历分版本）；1 个坏结局。连线上写着选项和变量变化；虚线是超时和重新入住。</p>')
    a('<div class="legend"><i class="k pick"></i>选择所在场景<i class="k j"></i>选择<i class="k ch"></i>分支场景<i class="k good"></i>本章结束<i class="k bad"></i>坏结局</div>')
    a(f'<div class="dia"><pre class="mermaid">{e(ch1_graph(script, order))}</pre></div></section>')

    # 4 变量
    a('<section id="vars"><h2>4. 变量表</h2><h3>第一章已使用的变量</h3><div class="sc"><table>')
    a('<tr><th>变量</th><th>全剧范围</th><th>初值</th><th>第一章实际取值</th><th>第一章在哪里改</th><th>第一章在哪里用</th><th>后续作用</th><th>重新入住时</th></tr>')
    for row in var_rows(script, routes, full, order):
        a('<tr>' + ''.join(f'<td{" class=nw" if i in (0, 2, 3, 7) else ""}>{c if i in (4, 5, 6) else e(c)}</td>' for i, c in enumerate(row)) + '</tr>')
    a('</table></div><h3>后续章节新增的变量</h3><table><tr><th>变量</th><th>类型</th><th>在哪章设定</th><th>作用</th></tr>')
    for v in full['later_vars']:
        a(f'<tr><td class="nw">{e(v["name"])}</td><td>{e(v["type"])}</td><td>{e(v["set"])}</td><td>{e(v["use"])}</td></tr>')
    a('</table></section>')

    # 5 覆盖
    a('<section id="cov"><h2>5. 第一章可达状态覆盖</h2>')
    a(f'<p class="lead">按剧本规则枚举所有能走到的路线：首次入住 {len(first)} 条（全部选择组合），坏结局后「重新入住」再 {len(retry)} 条。'
      f'每一条都在模拟器里实际跑过，并和静态分析的变量结果逐条比对。走到结局时共有 {len(end_states)} 种不同的变量组合。</p>')
    if under10:
        a(f'<p class="warn-box">有 {len(under10)} 条走到章末的路线预计成片不到 10:00（最短 {mmss(min(ch_est))}）。'
          f'提审要求 demo 10 分钟以上，录屏时要选 10:00 以上的路线，或者给短路线补内容。</p>')
    a('<div class="grid3"><div><h3>场景</h3><table><tr><th>场景</th><th>经过的路线</th></tr>')
    for sid, s in script['scenes'].items():
        a(f'<tr><td>{e(s.get("title", sid))}</td><td class="n">{scene_hits[sid] or "<b class=warn>0</b>"}</td></tr>')
    a('</table></div><div><h3>选项</h3><table><tr><th>选项</th><th>选它的路线</th></tr>')
    for sid, x in story.choice_nodes(script):
        for j, o in enumerate(x['options']):
            a(f'<tr><td>{order[sid]}{"ABCD"[j]} {e(o["text"])}</td><td class="n">{pick_hits[(sid, "ABCD"[j])]}</td></tr>')
        if x.get('timer'):
            a(f'<tr><td>{order[sid]}T 超时：{e(x["timeout"]["text"])}</td><td class="n">{pick_hits[(sid, "T")]}</td></tr>')
    a('</table><h3>条件分支</h3><table><tr><th>场景 · 条件</th><th>满足</th><th>不满足</th></tr>')
    conds = []
    for sid, s in script['scenes'].items():
        def walk(steps):
            for x in steps:
                if 'if' in x:
                    conds.append((sid, x['if']))
                    walk(x.get('then', []))
                    walk(x.get('else', []))
        walk(s['steps'])
    for sid, c in conds:
        y, n = br_hits[(sid, c, True)], br_hits[(sid, c, False)]
        a(f'<tr><td>{e(script["scenes"][sid].get("title", sid))} · {e(c)}</td><td class="n">{y or "<b class=warn>0</b>"}</td><td class="n">{n or "<b class=warn>0</b>"}</td></tr>')
    a('</table></div><div><h3>结局</h3><table><tr><th>结局</th><th>路线</th><th>预计成片</th></tr>')
    for kind, name in [('chapter', '第一章完 → 第二章'), ('bad', '坏结局「这次又失败了」')]:
        rs = [r for r in routes if r['end'].get('kind') == kind]
        es = [tested[r['id']]['est'] for r in rs if r['id'] in tested]
        a(f'<tr><td>{name}</td><td class="n">{len(rs)}</td><td class="nw">{mmss(min(es)) + "–" + mmss(max(es)) if es else "未测"}</td></tr>')
    a('</table></div></div>')

    keyvars = ['好感_小雅', '好感_林', '好感_以宁', '好感_江念', '真相值', '违规次数', '开门次数', '重来次数']
    for title, group in [('首次入住', first), ('坏结局后重新入住（先走 1A·2A·3A 进坏结局，再点「重新入住」）', retry)]:
        a(f'<details><summary>{e(title)}：{len(group)} 条路线</summary><div class="sc"><table class="cov"><tr><th>#</th><th>路线</th><th>结局</th>'
          + ''.join(f'<th>{e(k.replace("好感_", "好感<br/>") if False else k)}</th>' for k in keyvars)
          + '<th>线索</th><th>预计成片</th><th>镜头</th><th>测试</th></tr>')
        for i, r in enumerate(group, 1):
            t = tested.get(r['id'])
            clues = '、'.join(k.replace('线索_', '') for k, v in r['vars'].items() if k.startswith('线索_') and v)
            res = ('<b class="ok">通过</b>' if t['ok'] else '<b class="warn">失败</b><br/>' + e('；'.join(t['problems']))) if t else '<b class="warn">未测</b>'
            est = t['est'] if t else None
            a(f'<tr><td class="n">{i}</td><td class="nw">{e(story.code(script, r["picks"]))}</td>'
              f'<td class="nw">{"坏结局" if r["end"].get("kind") == "bad" else "章末"}</td>'
              + ''.join(f'<td class="n">{r["vars"][k]}</td>' for k in keyvars)
              + f'<td>{e(clues)}</td><td class="n{" short" if est is not None and est < 600 and r["end"].get("kind") == "chapter" else ""}">{mmss(est) if est is not None else "—"}</td>'
              f'<td class="n">{t["shots"] if t else "—"}</td><td>{res}</td></tr>')
        a('</table></div></details>')
    a('</section>')

    # 6 待定
    a('<section id="todo"><h2>6. 待定事项</h2><ul>' + ''.join(f'<li>{e(x)}</li>' for x in full['pending']) + '</ul>')
    a('<p class="note">本页由 <code>tools/build_tree.py</code> 生成。改剧本后先运行 <code>python3 tests/run_routes.py</code>，再运行 <code>python3 tools/build_tree.py</code>。</p></section></main>')
    a('<script src="https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js"></script>')
    a('<script>' + JS + '</script>')

    page = '<!DOCTYPE html>\n<html lang="zh"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">\n' \
        + P[0] + P[1] + '</head><body>\n' + '\n'.join(P[2:]) + '\n</body></html>\n'
    open(OUT, 'w', encoding='utf8').write(page)
    print(f'已生成 {os.path.relpath(OUT, ROOT)}：{len(routes)} 条路线，测试通过 {ok_n} 条'
          + (f'；{len(under10)} 条章末路线不到 10:00' if under10 else ''))


CSS = '''
:root{color-scheme:light;--bg:#f3f1f7;--panel:#fff;--ink:#1b1826;--mute:#625e78;--line:#dcd8e6;--acc:#ff4d5e;--ok:#1f8a5f;--chip:#efedf5}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){color-scheme:dark;--bg:#100e18;--panel:#1a1726;--ink:#ece9f5;--mute:#9a95b0;--line:#2d293d;--ok:#3fb68b;--chip:#24203a}}
:root[data-theme=dark]{color-scheme:dark;--bg:#100e18;--panel:#1a1726;--ink:#ece9f5;--mute:#9a95b0;--line:#2d293d;--ok:#3fb68b;--chip:#24203a}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 "Noto Sans SC","PingFang SC",system-ui,sans-serif;padding:0 max(16px,3vw) 48px}
header{max-width:1280px;margin:0 auto;padding-top:28px}
h1{font-size:28px;margin:0;font-weight:900}
.sub{color:var(--mute);margin:6px 0 16px}
.stats{display:flex;flex-wrap:wrap;gap:10px}
.stats div{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 16px;min-width:120px}
.stats b{display:block;font-size:22px;color:var(--acc);font-variant-numeric:tabular-nums}
.stats span{color:var(--mute);font-size:13px}
nav{position:sticky;top:env(safe-area-inset-top,0px);z-index:5;display:flex;flex-wrap:wrap;gap:6px;padding:12px 0;background:var(--bg)}
nav a{color:var(--ink);text-decoration:none;background:var(--panel);border:1px solid var(--line);border-radius:999px;padding:4px 14px;font-size:14px}
nav a:hover{border-color:var(--acc)}
main{max-width:1280px;margin:0 auto}
section{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:20px 22px;margin:16px 0;scroll-margin-top:64px}
h2{margin:0 0 8px;font-size:20px}
h3{font-size:15px;margin:18px 0 8px}
.lead{color:var(--mute);margin:0 0 12px}
.note{color:var(--mute);font-size:13px}
.dia{overflow-x:auto;border:1px solid var(--line);border-radius:10px;padding:12px;margin:8px 0 16px;background:var(--bg)}
.dia pre{margin:0;min-width:640px}
.sc{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{color:var(--mute);font-weight:700;background:var(--chip);white-space:nowrap}
td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.nw{white-space:nowrap}
.ok{color:var(--ok)}.warn{color:var(--acc)}
td.short{color:var(--acc);font-weight:700}
.warn-box{border-left:4px solid var(--acc);background:var(--chip);padding:10px 14px;border-radius:6px}
.grid3{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:18px}
details{margin-top:14px;border:1px solid var(--line);border-radius:10px;padding:8px 12px}
summary{cursor:pointer;font-weight:700}
table.cov td,table.cov th{padding:4px 6px}
.legend{display:flex;flex-wrap:wrap;align-items:center;gap:4px 14px;font-size:13px;color:var(--mute)}
.k{display:inline-block;width:14px;height:14px;border-radius:3px;margin-right:4px;vertical-align:-2px}
.k.demo,.k.pick{background:#3b2f5c;border:1px solid #8f7fd6}.k.ch{background:#24364d;border:1px solid #5d86b8}.k.j{background:#ff4d5e}
.k.good{background:#1f5c45;border:1px solid #3fb68b}.k.hid{background:#6b4a12;border:1px solid #e0a83a}.k.bad{background:#40404c;border:1px dashed #8a96ad}
code{background:var(--chip);padding:1px 5px;border-radius:4px}
'''

JS = '''
(function(){
 const root=document.documentElement;
 const dark=root.dataset.theme?root.dataset.theme==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
 if(!window.mermaid){document.querySelectorAll('.dia').forEach(d=>{const p=document.createElement('p');p.className='warn';p.textContent='流程图需要联网加载 Mermaid 才能显示。下面是流程图源码，可以贴到 mermaid.live 查看。';d.prepend(p)});return}
 mermaid.initialize({startOnLoad:true,theme:dark?'dark':'default',securityLevel:'strict',flowchart:{htmlLabels:true,curve:'basis',nodeSpacing:28,rankSpacing:44,useMaxWidth:false}});
})();
'''

if __name__ == '__main__':
    main()
