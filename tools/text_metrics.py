"""文本指标（评估体系方法 8，不用 AI、不花额度）：从剧本直接算节奏和戏份。

对每一条「首次入住、走到章末」的路线计算，再取最小 / 中位 / 最大。
秒数沿用模拟器的预计成片算法（走位按 0 计），用来比较版本，不当作精确时长。
输出 docs/文本指标.md；被 tests/ai_playtest.py 的体检报告引用。

用法：python3 tools/text_metrics.py
"""
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import story  # noqa: E402

CH1 = os.path.join(ROOT, 'scripts', 'ch1_v2.json')
OUT = os.path.join(ROOT, 'docs', '文本指标.md')
HEROINES = ['xy', 'lin', 'ning', 'nian']

# 指标：(键, 名称, 单位, 方向, 阈值, 说明)
METRICS = [
    ('narr', '无对白画面占比', '%', 'max', 35, '剧本里的旁白是画面描述，成片里这段时间没人说话；太多容易变成看风景'),
    ('mono', '陆沉内心独白占比', '%', 'max', 12, '第一人称容易靠独白解释，阿杰两次想跳过独白'),
    ('cards', '字幕卡张数', '张', 'max', 3, '每张 3 秒没有戏'),
    ('gap', '两次选择之间最长间隔', '秒', 'max', 150, '太久不让玩家动手，就变成“看片”'),
    ('silent', '最长“没人开口”段', '秒', 'max', 20, '连续只有旁白、字幕、音效'),
    ('minshare', '戏份最少的女主占比', '%', 'min', 15, '四位女主台词时长里，最少的那位'),
    ('avglen', '平均每句台词字数', '字', 'max', 22, '句子太长，演员难演，玩家难读'),
]


def route_metrics(script, seq):
    names = {k: script['chars'][k]['name'] for k in HEROINES}
    total = narr = mono = 0.0
    cards = 0
    gaps, t, last_choice = [], 0.0, 0.0
    silent = best_silent = 0.0
    lines = []
    share = {k: 0.0 for k in HEROINES}
    for _, x in seq:
        if 'choice' in x:
            gaps.append(t - last_choice)
            last_choice = t
            continue
        d = story.secs_of(x)
        t += d
        total += d
        if 'caption' in x:
            cards += 1
        if 'say' in x:
            who = x['say']
            if who == 'narr':
                narr += d
            elif who == 'me' and x['text'].startswith('（'):
                mono += d
            if who in share:
                share[who] += d
            if who != 'narr':
                lines.append(len(x['text']))
        if 'say' in x and x['say'] != 'narr':
            silent = 0
        elif d:
            silent += d
            best_silent = max(best_silent, silent)
    gaps.append(t - last_choice)
    hs = sum(share.values()) or 1
    return {
        'narr': narr / total * 100, 'mono': mono / total * 100, 'cards': cards,
        'gap': max(gaps), 'silent': best_silent,
        'minshare': min(share.values()) / hs * 100,
        'avglen': statistics.mean(lines) if lines else 0,
        '_share': {names[k]: v / hs * 100 for k, v in share.items()},
        '_total': total,
    }


def compute(script):
    rows = []
    for r in story.routes(script):
        if r['retry_from'] or r['end'].get('kind') != 'chapter':
            continue
        seq, _ = story.linearize(script, [c for _, c in r['picks']])
        m = route_metrics(script, seq)
        m['_id'] = r['id']
        rows.append(m)
    summary = {}
    for k, *_ in METRICS:
        vals = [m[k] for m in rows]
        summary[k] = (min(vals), statistics.median(vals), max(vals))
    shares = {}
    for m in rows:
        for n, v in m['_share'].items():
            shares.setdefault(n, []).append(v)
    return rows, summary, {n: statistics.median(v) for n, v in shares.items()}


def verdict(direction, limit, lo, hi):
    worst = hi if direction == 'max' else lo
    ok = worst <= limit if direction == 'max' else worst >= limit
    return ok, worst


def report(script):
    rows, summary, shares = compute(script)
    L = [f'共 {len(rows)} 条首次入住、走到章末的路线。秒数不含走位。',
         '目标值是我们自定的初始值（不是研究数据），用来比较版本；以后按真人数据再校准。', '',
         '| 指标 | 目标 | 最小 | 中位 | 最大 | 结果 |', '| --- | --- | --- | --- | --- | --- |']
    fails = []
    for k, name, unit, direction, limit, why in METRICS:
        lo, med, hi = summary[k]
        ok, worst = verdict(direction, limit, lo, hi)
        goal = f'{"≤" if direction == "max" else "≥"} {limit}{unit}'
        f = (lambda v: f'{v:.0f}{unit}')
        L.append(f'| {name} | {goal} | {f(lo)} | {f(med)} | {f(hi)} | {"✅" if ok else "⚠️"} |')
        if not ok:
            worst_route = (max if direction == 'max' else min)(rows, key=lambda m: m[k])['_id']
            fails.append(f'{name}：最差 {f(worst)}（路线 {worst_route}）。{why}')
    L += ['', '四位女主的台词时长占比（中位数）：' + '，'.join(f'{n} {v:.0f}%' for n, v in shares.items())]
    if fails:
        L += ['', '**没达标的：**'] + [f'- {x}' for x in fails]
    return L, summary, fails


def main():
    script = story.load(CH1)
    L, _, fails = report(script)
    open(OUT, 'w', encoding='utf8').write('\n'.join(['# 文本指标', '', '由 `tools/text_metrics.py` 从剧本直接计算，不用 AI。', ''] + L) + '\n')
    print('\n'.join(L))
    print(f'\n已生成 {os.path.relpath(OUT, ROOT)}')


if __name__ == '__main__':
    main()
