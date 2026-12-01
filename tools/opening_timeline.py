"""开头时间轴：在模拟器里实际跑开头，记下每一句出现在第几秒，对照留存检查点。

检查点和目标见 docs/留存研究与指标.md。输出 docs/开头时间轴.md。
秒数用的是模拟器的预计成片时长算法（台词 1.5 秒 + 每字 0.25 秒、字幕卡 3 秒、音效 1 秒、走位每格 0.35 秒），
成片剪辑后会有出入，用来找结构问题，不当作精确时长。

用法：python3 tools/opening_timeline.py [剧本.json]
"""
import html
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import story  # noqa: E402
from run_routes import CHROME, HOOK, NO_DRAW, SIM  # noqa: E402

OUT = os.path.join(ROOT, 'docs', '开头时间轴.md')
CHECKS = [(1, '第一帧有人、有动作'), (2, '2 秒跳出率 < 30%'), (3, '核心钩子已出现'),
          (5, '5 秒完播率 > 45%'), (10, '3→10 秒留存 ≥ 65%：第二个钩子'), (30, '3→30 秒留存 ≥ 45%')]
SHOW_UNTIL = 60

# 记录每个镜头的起始秒数（在模拟器代码块内部包一层，不改原逻辑）
TAP = ('window.__TL=[];{const _r=record;record=function(kind,who,text,secs,sh){'
       'const t=kind==="idle"?st.est:st.est-secs;'
       'window.__TL.push({t:Math.round(t*10)/10,kind,who:who==="narr"?"旁白":who?charInfo(who).name:"",text,'
       'shot:kind==="caption"?"字幕卡":SHOTN[(sh||st.shot||{kind:"wide"}).kind]});return _r.apply(this,arguments)};'
       'const _s=sfx;sfx=function(k){window.__TL.push({t:Math.round(st.est*10)/10,kind:"sfx",who:"",'
       'text:{knock:"敲门声",door:"开门声",slam:"摔门声"}[k]||k,shot:"音效"});return _s.apply(this,arguments)}}\n')

DRIVER = r'''
<script>
(async()=>{
 const T=window.__T,$=s=>document.querySelector(s),out={};
 const SCRIPT=__SCRIPT__,PREFIX=__PREFIX__;
 if(SCRIPT)T.load(SCRIPT);
 T.setAuto(true);T.setSpeed(4);
 const tick=()=>new Promise(r=>setTimeout(r,40));
 async function untilChoice(picks){let i=0;
  for(let g=0;g<200000;g++){await tick();const st=T.st;
   if(st&&st.rulesDone)st.rulesDone();
   if(!$('#endrow').hidden)return 'end';
   if(st&&st.pick&&$('#choice').classList.contains('show')){
    if(!picks||i>=picks.length)return 'choice';
    const c=picks[i++];if(c!=='T')st.pick('ABCD'.indexOf(c));await tick();await tick()}}
  return 'hang'}
 window.__TL=[];T.run();out.first={stop:await untilChoice(null),tl:window.__TL.slice()};
 if(PREFIX){window.__TL=[];T.run();await untilChoice(PREFIX);
  for(let g=0;g<200000&&$('#endrow').hidden;g++)await tick();
  window.__TL=[];$('#endrow .btn.red').click();out.retry={stop:await untilChoice(null),tl:window.__TL.slice()}}
 const pre=document.createElement('pre');pre.id='__result';pre.textContent=JSON.stringify(out);document.body.append(pre);
})();
</script>
'''


def at(tl, sec):
    """sec 秒时画面上正在播的那一条。"""
    cur = None
    for e in tl:
        if e['t'] <= sec:
            cur = e
        else:
            break
    return cur


def desc(e):
    if not e:
        return '（还没开始）'
    if e['kind'] == 'sfx':
        return f'【{e["text"]}】'
    if e['kind'] == 'caption':
        return f'字幕卡「{e["text"]}」'
    who = f'{e["who"]}：' if e['who'] and e['who'] != '旁白' else ''
    return f'{e["shot"]} · {who}{e["text"]}'


def flags(tl):
    """按 docs/留存研究与指标.md 的原则，自动找出结构问题。"""
    f = []
    first = tl[0] if tl else None
    if first and first['kind'] in ('caption', 'sfx'):
        f.append(f'第一帧是{"字幕卡" if first["kind"] == "caption" else "只有声音"}（{desc(first)}），不是有人、有动作的画面。')
    early = [e for e in tl if e['t'] < 3]
    if not any(e['kind'] == 'say' and e['who'] not in ('', '旁白') for e in early):
        f.append('前 3 秒没有任何人开口说话。')
    caps = [e for e in tl if e['kind'] == 'caption' and e['t'] < 30]
    if len(caps) >= 2:
        f.append(f'前 30 秒有 {len(caps)} 张字幕卡（{"、".join(c["text"] for c in caps)}），每张 3 秒，加起来 {3 * len(caps)} 秒没有戏。')
    return f


def section(name, run):
    tl = run['tl']
    L = [f'## {name}', '']
    fl = flags(tl)
    L.append('**自动检查**：' + ('没有发现结构问题。' if not fl else ''))
    for x in fl:
        L.append(f'- ⚠️ {x}')
    L += ['', '| 检查点 | 目标 | 这一秒画面里 |', '| --- | --- | --- |']
    for sec, goal in CHECKS:
        L.append(f'| 第 {sec} 秒 | {goal} | {desc(at(tl, sec)).replace("|", "／")} |')
    L += ['', f'<details><summary>前 {SHOW_UNTIL} 秒逐条</summary>', '', '| 秒 | 内容 |', '| --- | --- |']
    for e in tl:
        if e['t'] > SHOW_UNTIL:
            break
        L.append(f'| {e["t"]:.1f} | {desc(e).replace("|", "／")} |')
    L += ['', '</details>', '']
    return L


def main():
    spath = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, 'scripts', 'ch1_v2.json')
    script = story.load(spath)
    routes = story.routes(script)
    be = next((r for r in routes if r['end'].get('retry') and not r['retry_from']), None)
    prefix = [c for _, c in be['picks']] if be else None

    src = open(SIM, encoding='utf8').read()
    i = src.index('const DEFAULT')
    default, _ = json.JSONDecoder().raw_decode(src[src.index('=', i) + 1:].lstrip())
    tail = '\nrequestAnimationFrame(draw);\n}\n</script>'
    assert src.count(tail) == 1, '模拟器结构变了，接口挂不上。'
    page = src.replace(tail, '\nrequestAnimationFrame(draw);\n' + HOOK + TAP + '}\n</script>')
    page = page.replace('<head>', '<head>' + NO_DRAW, 1)
    drv = DRIVER.replace('__SCRIPT__', 'null' if default == script else json.dumps(script, ensure_ascii=False))
    drv = drv.replace('__PREFIX__', json.dumps(prefix))
    page = page.replace('</body>', drv + '</body>')

    tmp = tempfile.mkdtemp(prefix='hezu-tl-')
    f = os.path.join(tmp, 'tl.html')
    open(f, 'w', encoding='utf8').write(page)
    p = subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--no-first-run', '--mute-audio',
                        f'--user-data-dir={os.path.join(tmp, "profile")}',
                        '--virtual-time-budget=7200000', '--dump-dom', 'file://' + f],
                       capture_output=True, text=True, timeout=600)
    m = re.search(r'<pre id="__result">(.*?)</pre>', p.stdout, re.S)
    if not m:
        print('没有拿到结果：', p.stderr[-1500:])
        sys.exit(2)
    res = json.loads(html.unescape(m.group(1)))

    L = ['# 开头时间轴', '',
         f'剧本：`{os.path.relpath(spath, ROOT)}`。由 `tools/opening_timeline.py` 在模拟器里实际跑出，目标见 `docs/留存研究与指标.md`。',
         '秒数是模拟器的预计成片时长，成片剪辑后会有出入；这里用来找结构问题。', '']
    L += section('首次入住（玩家第一次打开游戏）', res['first'])
    if 'retry' in res:
        L += section(f'坏结局后「重新入住」（先走 {story.code(script, be["picks"])}）', res['retry'])
    open(OUT, 'w', encoding='utf8').write('\n'.join(L))
    print(f'已生成 {os.path.relpath(OUT, ROOT)}')
    for name, key in [('首次入住', 'first'), ('重新入住', 'retry')]:
        if key in res:
            print(f'\n[{name}]')
            for sec, goal in CHECKS:
                print(f'  第 {sec:>2} 秒：{desc(at(res[key]["tl"], sec))}')
            for x in flags(res[key]['tl']):
                print('  ⚠️', x)


if __name__ == '__main__':
    main()
