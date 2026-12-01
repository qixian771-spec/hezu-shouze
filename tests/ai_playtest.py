"""AI 试玩体检（评估体系方法 2–7 一次跑完）+ 文本指标（方法 8），输出体检报告和版本对比记录。

每位读者都是全新的 Codex 会话（无记忆、无设定、在空目录里运行），自己做选择，按段读完整个第一章。
每到一个选择点或结局，就回答一次：
  2 逐段去留：会在哪一句划走（答完照样继续读，记下第一次想划走的位置）
  3 情绪曲线：这一段每个场景的好奇 / 惊讶 / 心动 / 紧张（1–10）
  4 选择测试：首选，以及每个选项“想亲手玩 / 看剪辑就够 / 不想碰”
  5 猜测测试：到目前为止猜这个故事在搞什么鬼
  6 记忆测试（结尾）：记得哪些细节
  7 结尾意愿（结尾）：付不付费、多少钱、想重玩哪里
AI 读者的数字只用来比较版本，不等于真人数据。

用法：python3 tests/ai_playtest.py 版本标签
会用掉你 ChatGPT 账号的额度（每位读者约 6 次调用）。
"""
import concurrent.futures as cf
import json
import os
import re
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
import export_script  # noqa: E402
import story  # noqa: E402
import text_metrics  # noqa: E402
from passerby_test import ask  # noqa: E402

CH1 = os.path.join(ROOT, 'scripts', 'ch1_v2.json')
REPORT = os.path.join(ROOT, 'docs', '体检报告.md')
LOG = os.path.join(ROOT, 'docs', '体检记录.md')
RAW = os.path.join(ROOT, 'tests', 'playtest_raw')

READERS = [
    ('通勤上班族', '26 岁男，在深圳做销售，下班地铁上刷手机，没耐心'),
    ('大学生', '20 岁男，宿舍里睡前刷，爱看搞笑和游戏切片'),
    ('短剧爱好者', '28 岁女，常刷霸总和悬疑短剧，看到套路会直接划'),
    ('游戏玩家', '30 岁男，玩过《完蛋！我被美女包围了！》，对"一群美女围着男主"有点腻'),
    ('规则怪谈爱好者', '25 岁男，程序员，爱看规则怪谈和悬疑推理，喜欢自己找线索'),
]

INTRO = ('你是{who}。朋友把一个互动影游的第一章发给你试玩。它是第一人称的真人互动剧，画面里你就是男主角，'
         '看不到自己的脸，角色看着镜头跟你说话；遇到选择时你自己选。【】里是镜头和声音，（）里是画面或男主心里的话。\n'
         '我会一段一段发给你。请按你真实的感受回答：无聊就老实说，别为了帮忙说好话。'
         '就算你会划走，也请继续往下看完，因为朋友就坐在旁边，等着听你的感受。\n\n')

ASK_COMMON = '''
请只回复一个 JSON，不要任何别的文字。字段：
"划走"：假如这是你在信息流里刷到的，你会在哪一句划走？照抄那一句的原文。不会划走就写 "无"。
"快进"：这一段里你最想快进的一句，照抄原文；没有就写 "无"。
"情绪"：给这一段里的每个场景打分，键必须是下面列出的场景标题，值是 {{"好奇":1-10,"惊讶":1-10,"心动":1-10,"紧张":1-10}}。本段场景：{scenes}
"猜"：到目前为止，你猜这个故事真正在搞什么鬼？一句话。'''

ASK_CHOICE = '''
"选择"：{{"首选":"字母","A":"想亲手玩/看剪辑就够/不想碰", ...每个选项都要写,"理由":"一句话"}}。
"想亲手玩"=你愿意自己点进去玩这条；"看剪辑就够"=知道发生了什么就行；"不想碰"=不感兴趣。
本次选择：{q}
{opts}'''

ASK_END = '''
"记得"：玩完以后你还记得的细节，最多 8 条，每条一句话。
"付费"："会" 或 "不会"（第二章要付费解锁）。
"价格"：你愿意付多少钱解锁第二章（数字，单位元；不会付就写 0）。
"重玩"：你最想回去换哪个选择，再玩一次？没有就写 "无"。
"评价"：你会怎么跟朋友一句话说这个游戏。
"循环"：你觉得男主是不是在一遍遍重复同一段时间？只写 "是" / "不是" / "说不准"。
"活着"：你觉得男主现在还活着吗？只写 "活着" / "死了" / "说不准"。'''

# 记忆测试要找的线索：名称 → 关键词（出现在读者看过的文字里，才算他见过这条线索）
# 值也可以是 (见过的关键词, 记得的关键词)，用于“见过”和“记得”要用不同词判断的线索
CLUES = {
    '没报姓就被叫“陆先生”': ['陆先生'], '“这次是你先叫的”': ['先叫'], '两个枕头': ['枕头'],
    '新换的螺丝': ['螺丝'], '“你的心跳挺稳的”': ['心跳'], '冰箱第二层的蛋糕': ['蛋糕'],
    '停住的日历和秒针': ['日历', '秒针'], '第六条笔迹不同': ['笔迹'], '第七条 / 五个人': ['第七条', '五个人'],
    '安眠药': ['安眠药'], '门缝渗进的水': ['水'], '51 份合同': ['五十一', '51'], '垃圾站': ['垃圾站'],
    '自己的字迹': ['我的字', '自己的字', '笔迹你再熟悉不过'], '第 51 碗（红烧肉）': (['红烧肉'], ['红烧肉', '碗']),
    '空白合同': ['空着'],
}
GUESS = {
    '循环': ['循环', '轮回', '重复', '重来', '一遍又一遍', '五十一', '51', '回到', '又一次', '困在', '停在', '重新', '再过一遍', '又得从', '每回', '再演一遍', '陪我演', '下一次', '下一轮', '前几轮', '几轮', '五十次', '每次', '又一轮'],
    '已死': ['死了', '已经死', '是鬼', '鬼魂', '亡魂', '灵魂', '死人', '不在人世', '回响', '死去'],
}


def render(script, order, pairs):
    out, titles, last = [], [], None
    for sid, x in pairs:
        if sid != last:
            t = script['scenes'][sid].get('title', sid)
            out += ['', f'### {t}']
            titles.append(t)
            last = sid
        export_script.render(script, [x], order, sid, out, player=True)
    return '\n'.join(out).strip(), titles


def parse(reply):
    m = re.search(r'\{.*\}', reply, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def play(script, order, name, who):
    export_script.revealed.clear()
    w = story.Walker(script)
    rec = {'name': name, 'who': who, 'segments': [], 'picks': [], 'seen': ''}
    sid = None
    for k in range(12):
        pairs, (kind, x) = w.run()
        text, titles = render(script, order, pairs)
        rec['seen'] += text
        q = ASK_COMMON.format(scenes='、'.join(titles))
        if kind == 'choice':
            opts = [f'{"ABCD"[j]}. {o["text"]}' + (f'〔{o["tag"]}〕' if o.get('tag') else '') for j, o in enumerate(x['options'])]
            if x.get('timer'):
                opts.append(f'T. 什么都不选，让 {x["timer"]} 秒倒计时走完')
            q += ASK_CHOICE.format(q=x['choice'], opts='\n'.join(opts))
            text += f'\n\n**▶ {x["choice"]}**' + (f'（{x["timer"]} 秒倒计时）' if x.get('timer') else '')
        else:
            text += f'\n\n**【{"坏结局" if x.get("kind") == "bad" else "本章结束"}】{x["end"]}**'
            q += ASK_END
        msg = (INTRO.format(who=who) if k == 0 else '') + f'【第 {k + 1} 段】\n{text}\n{q}'
        data = None
        for _ in range(2):
            sid, reply, log = ask(msg, sid)
            data = parse(reply)
            if data:
                break
            msg = '刚才的回复不是合法 JSON。请只回复那个 JSON。'
        if not data:
            rec['error'] = (reply or log)[-400:]
            return rec
        rec['segments'].append({'titles': titles, 'kind': kind, 'scene_ids': list(dict.fromkeys(s for s, _ in pairs)),
                                'choice_sid': w.sid if kind == 'choice' else None, 'data': data})
        if kind == 'end':
            rec['end_kind'] = x.get('kind')
            break
        letter = str((data.get('选择') or {}).get('首选', 'A')).strip()[:1].upper()
        if letter not in [*'ABCD'[:len(x['options'])], *(['T'] if x.get('timer') else [])]:
            letter = 'A'
        rec['picks'].append((w.sid, letter))
        w.pick(x, letter)
    rec['session'] = sid
    return rec


def has(text, words):
    return any(wd in (text or '') for wd in words)


def analyze(script, order, recs):
    ok = [r for r in recs if not r.get('error') and r['segments']]
    n = len(ok)
    res = {'n': n, 'errors': [r['name'] for r in recs if r.get('error')]}
    # 2 去留
    leave = []
    for r in ok:
        at = next(((i, s) for i, s in enumerate(r['segments']) if str(s['data'].get('划走', '无')).strip() not in ('无', '', 'None')), None)
        leave.append((r, at))
    res['leave'] = leave
    maxseg = max(len(r['segments']) for r in ok)
    res['curve'] = [sum(1 for r, at in leave if at is None or at[0] > i) for i in range(maxseg)]
    res['stayed_all'] = sum(1 for _, at in leave if at is None)
    res['ffwd'] = [(r['name'], s['data'].get('快进')) for r in ok for s in r['segments'] if str(s['data'].get('快进', '无')).strip() not in ('无', '')]
    # 3 情绪
    emo = {}
    drops = {}
    for r in ok:
        seq = []
        for s in r['segments']:
            sc = s['data'].get('情绪') or {}
            for t in s['titles']:
                v = sc.get(t)
                if isinstance(v, dict):
                    seq.append((t, v))
        prev = None
        low = 0
        for t, v in seq:
            emo.setdefault(t, []).append(v)
            cur = v.get('好奇', 0)
            if prev is not None and cur <= prev - 2:
                drops.setdefault(t, []).append(r['name'])
            prev = cur
            low = low + 1 if v.get('惊讶', 0) <= 3 else 0
            if low == 2:
                drops.setdefault('惊讶断档@' + t, []).append(r['name'])
    title_order = [sc.get('title', s) for s, sc in script['scenes'].items()]
    res['emo'] = [(t, {d: statistics.mean(x.get(d, 0) for x in emo[t]) for d in ('好奇', '惊讶', '心动', '紧张')}, len(emo[t]))
                  for t in title_order if t in emo]
    res['drops'] = drops
    # 4 选择
    ch = {}
    for r in ok:
        for s in r['segments']:
            if s['kind'] != 'choice':
                continue
            c = s['data'].get('选择') or {}
            node = ch.setdefault(s['choice_sid'], {'n': 0, 'first': {}, 'want': {}, 'none': {}, 'all3': 0})
            node['n'] += 1
            f = str(c.get('首选', '?'))[:1].upper()
            node['first'][f] = node['first'].get(f, 0) + 1
            step = next(x for sid, x in story.choice_nodes(script) if sid == s['choice_sid'])
            letters = 'ABCD'[:len(step['options'])]
            wants = [L for L in letters if '想亲手' in str(c.get(L, ''))]
            for L in letters:
                node['want'][L] = node['want'].get(L, 0) + (L in wants)
                node['none'][L] = node['none'].get(L, 0) + ('不想碰' in str(c.get(L, '')))
            node['all3'] += len(wants) == len(letters)
    res['choices'] = ch
    # 5 猜测
    g = {}
    for key, words in GUESS.items():
        first = []
        for r in ok:
            i = next((i for i, s in enumerate(r['segments']) if has(s['data'].get('猜'), words)), None)
            first.append(i)
        g[key] = first
    res['guess'] = g
    res['final_guess'] = [(r['name'], r['segments'][-1]['data'].get('猜')) for r in ok]
    # 6 记忆 7 意愿
    endrecs = [r for r in ok if r['segments'][-1]['kind'] == 'end']
    recall = {}
    for r in endrecs:
        mem = ' '.join(map(str, r['segments'][-1]['data'].get('记得') or []))
        for clue, words in CLUES.items():
            seen_w, mem_w = words if isinstance(words, tuple) else (words, words)
            if has(r['seen'], seen_w):
                a = recall.setdefault(clue, [0, 0])
                a[1] += 1
                a[0] += has(mem, mem_w)
    res['recall'] = recall
    pays = [r['segments'][-1]['data'] for r in endrecs]
    res['pay'] = sum(1 for d in pays if str(d.get('付费', '')).startswith('会'))
    prices = []
    for d in pays:
        try:
            prices.append(float(d.get('价格', 0)))
        except (TypeError, ValueError):
            pass
    res['price'] = statistics.mean(prices) if prices else 0
    res['ends'] = [(r['name'], r.get('end_kind'), r['segments'][-1]['data']) for r in endrecs]
    return res


def pct(a, b):
    return f'{a}/{b}（{a * 100 // b if b else 0}%）'


def write(label, script, order, recs, res, tm_lines, tm_fails):
    n = res['n']
    L = [f'# 体检报告：{label}', '',
         f'{time.strftime("%Y-%m-%d %H:%M")} · {n} 位全新 GPT 读者（无记忆、无设定）各自做选择读完第一章。'
         'AI 读者的数字只用来比较版本，不等于真人数据。方法说明见 `docs/留存研究与指标.md`。', '']
    if res['errors']:
        L += [f'⚠️ 出错没跑完的读者：{"、".join(res["errors"])}', '']
    L += ['## 1. 文本指标（方法 8）', ''] + tm_lines + ['']
    L += ['## 2. 逐段去留（方法 2）', '', '“划走”= 假如在信息流里刷到，会在哪一句走；答完照样继续读。', '',
          '| 段 | 还没想走的人 |', '| --- | --- |']
    for i, c in enumerate(res['curve']):
        L.append(f'| 第 {i + 1} 段 | {pct(c, n)} |')
    L += ['', f'从头到尾都没想走：{pct(res["stayed_all"], n)}', '', '| 读者 | 第一次想划走的位置 |', '| --- | --- |']
    for r, at in res['leave']:
        L.append(f'| {r["name"]} | ' + (f'第 {at[0] + 1} 段：{at[1]["data"].get("划走")}' if at else '没有') + ' |')
    if res['ffwd']:
        L += ['', '最想快进的句子：'] + [f'- {nm}：{t}' for nm, t in res['ffwd']]
    L += ['', '## 3. 情绪曲线（方法 3）', '', '每场平均分（1–10）。“好奇掉 2 分以上”和“惊讶连续两场 ≤ 3”的人次列在最后一列。', '',
          '| 场景 | 好奇 | 惊讶 | 心动 | 紧张 | 读者数 | 掉分 |', '| --- | --- | --- | --- | --- | --- | --- |']
    for t, a, cnt in res['emo']:
        dr = len(res['drops'].get(t, [])) + len(res['drops'].get('惊讶断档@' + t, []))
        L.append(f'| {t} | {a["好奇"]:.1f} | {a["惊讶"]:.1f} | {a["心动"]:.1f} | {a["紧张"]:.1f} | {cnt} | {dr or ""} |')
    L += ['', '## 4. 选择测试（方法 4）', '', '| 选择 | 读者 | 首选分布 | 想亲手玩（每个选项） | 不想碰 | 三条都想亲手玩 |',
          '| --- | --- | --- | --- | --- | --- |']
    all3 = tot = 0
    for sid, step in story.choice_nodes(script):
        node = res['choices'].get(sid)
        if not node:
            continue
        all3 += node['all3']
        tot += node['n']
        L.append(f'| {order[sid]}. {step["choice"]} | {node["n"]} | ' + ' '.join(f'{k}:{v}' for k, v in sorted(node['first'].items())) +
                 ' | ' + ' '.join(f'{k}:{v}' for k, v in node['want'].items()) + ' | ' +
                 (' '.join(f'{k}:{v}' for k, v in node['none'].items() if v) or '—') + f' | {pct(node["all3"], node["n"])} |')
    res['all3_rate'] = (all3, tot)
    L += ['', '## 5. 猜测测试（方法 5）', '']
    for key, first in res['guess'].items():
        hit = [x for x in first if x is not None]
        L.append(f'- 猜到「{key}」：{pct(len(hit), n)}' + (f'，最早在第 {min(hit) + 1} 段' if hit else ''))
    direct = [(nm, d.get('循环'), d.get('活着')) for nm, _, d in res['ends'] if d.get('循环') or d.get('活着')]
    if direct:
        L += ['', '结尾直接问（故事结束后才问，不影响阅读）：',
              f'- 觉得在重复同一段时间：{pct(sum(1 for _, a, _ in direct if str(a).startswith("是")), len(direct))}',
              f'- 觉得男主已经死了：{pct(sum(1 for _, _, b in direct if str(b).startswith("死")), len(direct))}']
    L += ['', '读完时的猜测：'] + [f'- {nm}：{t}' for nm, t in res['final_guess']]
    L += ['', '## 6. 记忆测试（方法 6）', '', '只统计读者看过的线索。', '', '| 线索 | 记得 / 见过 |', '| --- | --- |']
    for clue, (a, b) in sorted(res['recall'].items(), key=lambda kv: kv[1][0] / max(1, kv[1][1])):
        L.append(f'| {clue} | {pct(a, b)} |')
    endn = len(res['ends'])
    L += ['', '## 7. 结尾意愿（方法 7）', '', f'会付费解锁第二章：{pct(res["pay"], endn)}，平均愿付 {res["price"]:.1f} 元', '',
          '| 读者 | 结局 | 价格 | 想重玩 | 一句话评价 |', '| --- | --- | --- | --- | --- |']
    for nm, kind, d in res['ends']:
        L.append(f'| {nm} | {"坏结局" if kind == "bad" else "章末"} | {d.get("价格")} | {d.get("重玩")} | {d.get("评价")} |')
    open(REPORT, 'w', encoding='utf8').write('\n'.join(L) + '\n')

    # 版本对比记录
    emo_avg = statistics.mean(a['好奇'] for _, a, _ in res['emo']) if res['emo'] else 0
    hit = {k: sum(1 for x in v if x is not None) for k, v in res['guess'].items()}
    rc = [a / b for a, b in res['recall'].values() if b]
    row = (f'| {label} | {time.strftime("%m-%d %H:%M")} | {n} | {pct(res["stayed_all"], n)} | {emo_avg:.1f} | '
           f'{pct(all3, tot)} | {pct(hit["循环"], n)} | {pct(hit["已死"], n)} | {(statistics.mean(rc) * 100 if rc else 0):.0f}% | '
           f'{pct(res["pay"], endn)} | {res["price"]:.1f} | {len(tm_fails)} |')
    if not os.path.exists(LOG):
        open(LOG, 'w', encoding='utf8').write(
            '# 体检记录（版本对比）\n\n每次改稿后跑 `python3 tests/ai_playtest.py 版本标签`，自动追加一行。AI 读者数字只用来比较版本。\n\n'
            '| 版本 | 时间 | 读者 | 从头到尾没想走 | 平均好奇 | 三条都想亲手玩 | 猜到循环 | 猜到已死 | 线索记住率 | 会付费 | 平均价格 | 文本指标未达标 |\n'
            '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n')
    open(LOG, 'a', encoding='utf8').write(row + '\n')
    return row


def reanalyze(label):
    """用已存的原始记录重算（改了统计方法时用），不重新调用 GPT，不追加版本记录。"""
    script = story.load(CH1)
    order = story.choice_order(script)
    recs = json.load(open(os.path.join(RAW, f'{label}.json'), encoding='utf8'))
    res = analyze(script, order, recs)
    for k, v in res['guess'].items():
        print(k, sum(1 for x in v if x is not None), '/', res['n'])
    return res


def main():
    if len(sys.argv) > 2 and sys.argv[1] == '--reanalyze':
        reanalyze(sys.argv[2])
        return
    label = sys.argv[1] if len(sys.argv) > 1 else time.strftime('%m%d-%H%M')
    script = story.load(CH1)
    order = story.choice_order(script)
    t0 = time.time()
    with cf.ThreadPoolExecutor(len(READERS)) as ex:
        recs = list(ex.map(lambda r: play(script, order, r[0], r[1]), READERS))
    os.makedirs(RAW, exist_ok=True)
    json.dump(recs, open(os.path.join(RAW, f'{label}.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    res = analyze(script, order, recs)
    tm_lines, _, tm_fails = text_metrics.report(script)
    row = write(label, script, order, recs, res, tm_lines, tm_fails)
    print(f'用时 {time.time() - t0:.0f} 秒。体检报告：{os.path.relpath(REPORT, ROOT)}；版本记录追加：')
    print(row)


if __name__ == '__main__':
    main()
