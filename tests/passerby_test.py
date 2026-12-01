"""开头逐段盲测：找几个全新的 GPT 路人，一段一段给他看开头，每段只问"留 / 划走"。

- 每位路人都是全新的 Codex 会话（codex exec，不 fork），没有任何记忆，也不给设定和剧透。
- 说"划走"就停，不再给后面的内容。
- 分段在 tests/opening_segments.json；人设见 docs/GPT人设提示词.md 人设三。
- 结果写入 docs/开头盲测结果.md。AI 路人的比例不等于真人数据，只用来找最容易被划走的那一拍。

用法：python3 tests/passerby_test.py
会用掉你 ChatGPT 账号的额度（每位路人最多 4 次调用）。
"""
import concurrent.futures as cf
import json
import os
import re
import subprocess
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODEX = '/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex'
SEG = os.path.join(ROOT, 'tests', 'opening_segments.json')
OUT = os.path.join(ROOT, 'docs', '开头盲测结果.md')

READERS = [
    ('通勤上班族', '26 岁男，在深圳做销售，下班地铁上刷抖音，没耐心'),
    ('大学生', '20 岁男，宿舍里睡前刷，爱看搞笑和游戏切片'),
    ('短剧爱好者', '28 岁女，常刷霸总和悬疑短剧，看到套路会直接划'),
    ('游戏玩家', '30 岁男，玩过《完蛋！我被美女包围了！》，对"一群美女围着男主"有点腻'),
    ('很少刷剧的人', '40 岁男，平时只看新闻和钓鱼视频，偶尔被推到别的'),
    ('规则怪谈爱好者', '25 岁男，程序员，爱看规则怪谈和悬疑推理，喜欢自己找线索'),
    ('恐怖实况观众', '27 岁男，自由职业，爱看主播玩恐怖游戏的实况'),
    ('夜班保安', '35 岁男，值夜班时刷手机打发时间，看东西不挑但很容易走神'),
]

PERSONA = ('你是{who}。你正在抖音信息流里随手往下划。你不知道接下来刷到的是什么，没人请你看，也没人会问你意见。'
           '我会把一条视频按时间切成几段，一段一段描述给你。每一段你只回答两件事：\n'
           '第一行只写"留"或"划走"两个字之一。\n第二行用一句话说为什么，写你脑子里第一个冒出来的念头，不要分析。\n'
           '你一旦说"划走"，这条视频就结束了。不要因为想帮忙而留下，大部分视频你都会划走，这很正常。')


def ask(prompt, session=None):
    tmp = tempfile.mkdtemp(prefix='hezu-pb-')
    out = os.path.join(tmp, 'last.md')
    cmd = [CODEX, 'exec']
    if session:
        cmd += ['resume', '--skip-git-repo-check', '-o', out, session, prompt]
    else:
        cmd += ['--skip-git-repo-check', '-o', out, prompt]
    p = subprocess.run(cmd, cwd=tmp, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=600)
    log = p.stdout + p.stderr
    sid = session or (re.search(r'session id: ([0-9a-f-]+)', log) or [None, None])[1]
    reply = open(out, encoding='utf8').read().strip() if os.path.exists(out) else ''
    return sid, reply, log


def run_reader(name, who, segs):
    rec = {'name': name, 'who': who, 'steps': [], 'left_at': None}
    sid = None
    for i, s in enumerate(segs):
        msg = (PERSONA.format(who=who) + '\n\n' if i == 0 else '') + f'【{s["range"]}】\n{s["text"]}'
        sid, reply, log = ask(msg, sid)
        if not reply:
            rec['error'] = log[-500:]
            break
        first = reply.splitlines()[0].strip()
        stay = first.startswith('留')
        rec['steps'].append({'range': s['range'], 'stay': stay, 'reply': reply})
        if not stay:
            rec['left_at'] = s['range']
            break
    rec['session'] = sid
    return rec


def main():
    cfg = json.load(open(SEG, encoding='utf8'))
    segs = cfg['segments']
    t0 = time.time()
    with cf.ThreadPoolExecutor(len(READERS)) as ex:
        recs = list(ex.map(lambda r: run_reader(r[0], r[1], segs), READERS))
    n = len(recs)
    L = ['# 开头盲测结果', '',
         f'版本：{cfg["version"]}。{time.strftime("%Y-%m-%d %H:%M")}，{n} 位全新 GPT 路人（各自独立的全新会话，无记忆、无设定）。',
         '**AI 路人的比例不等于真人数据**，只用来找最容易被划走的那一拍。目标见 `docs/留存研究与指标.md`。', '',
         '| 分段 | 还在看 | 比例 |', '| --- | --- | --- |']
    for i, s in enumerate(segs):
        alive = sum(1 for r in recs if len(r['steps']) > i and r['steps'][i]['stay'])
        L.append(f'| {s["range"]} | {alive}/{n} | {alive * 100 // n}% |')
    L += ['', '| 路人 | 在哪一段划走 | 原话 |', '| --- | --- | --- |']
    for r in recs:
        if r.get('error'):
            L.append(f'| {r["name"]} | 出错 | {r["error"][:80]} |')
            continue
        last = r['steps'][-1]['reply'].replace('\n', ' ').replace('|', '／') if r['steps'] else ''
        L.append(f'| {r["name"]}（{r["who"]}） | {r["left_at"] or "看完了"} | {last} |')
    L += ['', '<details><summary>逐段原话</summary>', '']
    for r in recs:
        L.append(f'**{r["name"]}**')
        for st in r['steps']:
            L.append(f'- {st["range"]}：{st["reply"].replace(chr(10), " ")}')
        L.append('')
    L.append('</details>')
    open(OUT, 'w', encoding='utf8').write('\n'.join(L))
    print('\n'.join(L[:12 + len(segs) + n]))
    print(f'\n用时 {time.time() - t0:.0f} 秒，结果写入 {os.path.relpath(OUT, ROOT)}')


if __name__ == '__main__':
    main()
