"""全路线覆盖测试：在真实的模拟器里跑完每一条可达路线。

做法：
1. 用 tools/story.py 从剧本静态枚举所有可达路线（含坏结局后「重新入住」）。
2. 生成模拟器的临时副本，只加一个测试接口和自动选择脚本，不改 simulator/index.html。
3. 用 Chrome 无头模式 + 虚拟时间跑（计时器被快进，15 秒倒计时也会真的超时）。
4. 每条路线检查：剧本检查通过、没有页面报错、走到了结局、变量结果和静态分析一致。
   结果写入 tests/coverage_result.json，剧情树会读取它。

用法：python3 tests/run_routes.py [剧本.json]
默认剧本是 scripts/ch1_v2.json；用别的剧本时，模拟器会先导入它再跑。
"""
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import story  # noqa: E402

CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
SIM = os.path.join(ROOT, 'simulator', 'index.html')
OUT = os.path.join(ROOT, 'tests', 'coverage_result.json')

# 在模拟器代码块内部挂一个只读测试接口
HOOK = 'window.__T={get st(){return st},setAuto(v){auto=v},setSpeed(v){speed=v},run:c=>run(c),load:s=>load(s)};\n'

# 不画画面：去掉每帧重绘；走位动画的帧改用计时器驱动（无头 + 虚拟时间下不会触发画面帧）
NO_DRAW = ('<script>window.requestAnimationFrame=cb=>cb.name==="draw"?0:'
           'setTimeout(()=>cb(performance.now()),16);window.cancelAnimationFrame=id=>clearTimeout(id)</script>')

DRIVER = r'''
<script>
(async()=>{
 const T=window.__T,$=s=>document.querySelector(s),errs=[];
 window.addEventListener('error',e=>errs.push(String(e.message)));
 window.addEventListener('unhandledrejection',e=>errs.push(String(e.reason&&e.reason.message||e.reason)));
 const SCRIPT=__SCRIPT__, ROUTES=__ROUTES__, out={chk:'',routes:[],finished:false,at:''};
 const pre=document.createElement('pre');pre.id='__result';document.body.append(pre);
 const save=()=>{pre.textContent=JSON.stringify(out)};save();
 if(SCRIPT)T.load(SCRIPT);
 out.chk=($('#chk').className.includes('ok')?'ok ':'bad ')+$('#chk').textContent;
 T.setAuto(true);T.setSpeed(4);
 const tick=()=>new Promise(r=>setTimeout(r,40));
 async function play(picks){
  let i=0;const done=new Set();
  for(let g=0;g<400000;g++){await tick();const st=T.st;
   if(g%25===0){out.at=(st?st.scene:'')+' | '+$('#txt').textContent.slice(0,40)+' | t='+Math.round(performance.now()/1000);save()}
   if($('#who').textContent==='剧本出错，已停止')return{status:'error',msg:$('#txt').textContent,used:i};
   if(!$('#endrow').hidden)return{status:'end',used:i};
   if(st&&st.rulesDone)st.rulesDone();
   if(st&&st.pick&&$('#choice').classList.contains('show')&&!done.has(st.path.length)){
    done.add(st.path.length);const c=picks[i++];
    if(c===undefined)return{status:'too-many-choices',used:i};
    if(c!=='T')st.pick('ABCD'.indexOf(c));}}
  return{status:'hang',used:i}}
 for(const r of ROUTES){
  const e0=errs.length;let res;
  $('#who').textContent='';$('#txt').textContent='';
  T.run();
  if(r.prefix){res=await play(r.prefix);
   const b=$('#endrow .btn.red');
   if(res.status!=='end'||!b){out.routes.push({id:r.id,status:'retry-failed',msg:res.msg||''});continue}
   $('#who').textContent='';$('#txt').textContent='';b.click()}
  res=await play(r.picks);const st=T.st;
  out.routes.push({id:r.id,status:res.status,msg:res.msg||'',used:res.used,want:r.picks.length,
   vars:{...st.vars},est:Math.round(st.est),shots:st.shots.length,end:$('#txt').textContent.split('\n')[0],
   errors:errs.slice(e0)});save()}
 out.finished=true;save();
})();
</script>
'''


def build_page(script_obj, routes_payload, default_used):
    src = open(SIM, encoding='utf8').read()
    tail = '\nrequestAnimationFrame(draw);\n}\n</script>'
    assert src.count(tail) == 1, '模拟器结构变了，找不到脚本结尾，测试接口挂不上。'
    src = src.replace(tail, '\nrequestAnimationFrame(draw);\n' + HOOK + '}\n</script>')
    src = src.replace('<head>', '<head>' + NO_DRAW, 1)
    drv = DRIVER.replace('__SCRIPT__', 'null' if default_used else json.dumps(script_obj, ensure_ascii=False))
    drv = drv.replace('__ROUTES__', json.dumps(routes_payload, ensure_ascii=False))
    return src.replace('</body>', drv + '</body>')


def main():
    spath = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, 'scripts', 'ch1_v2.json')
    script = story.load(spath)
    routes = story.routes(script)
    letters = lambda picks: [c for _, c in picks]  # noqa: E731
    payload = [{'id': r['id'], 'picks': letters(r['picks']),
                'prefix': letters(r['retry_from']) if r['retry_from'] else None} for r in routes]

    # 内置剧本和文件一致时直接用内置的，顺便验证两边同步
    src = open(SIM, encoding='utf8').read()
    i = src.index('const DEFAULT')
    default, _ = json.JSONDecoder().raw_decode(src[src.index('=', i) + 1:].lstrip())
    default_used = default == script
    print(f'剧本：{os.path.relpath(spath, ROOT)}（{"与模拟器内置剧本一致" if default_used else "与内置剧本不同，测试时先导入"}）')
    print(f'可达路线：{len(routes)} 条，开始在模拟器里逐条跑……')

    tmp = tempfile.mkdtemp(prefix='hezu-test-')
    page = os.path.join(tmp, 'sim_test.html')
    open(page, 'w', encoding='utf8').write(build_page(script, payload, default_used))
    t0 = time.time()
    # 虚拟时间预算：每条路线按 15 分钟成片 × 2（含重来前缀）留足
    budget = len(routes) * 30 * 60 * 1000
    p = subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--no-first-run', '--mute-audio',
                        f'--user-data-dir={os.path.join(tmp, "profile")}',
                        f'--virtual-time-budget={budget}', '--dump-dom', 'file://' + page],
                       capture_output=True, text=True, timeout=3600)
    m = re.search(r'<pre id="__result">(.*?)</pre>', p.stdout, re.S)
    if not m:
        print('没有拿到测试结果。Chrome 输出：', p.stderr[-2000:])
        sys.exit(2)
    res = json.loads(html.unescape(m.group(1)))
    if not res['finished']:
        print(f"Chrome 的虚拟时间用完了，测试没跑完：已跑 {len(res['routes'])} 条，停在「{res['at']}」")
    print(f'Chrome 用时 {time.time() - t0:.0f} 秒')

    fails = []
    if not res['chk'].startswith('ok'):
        fails.append('剧本检查没有通过：' + res['chk'])
    by_id = {r['id']: r for r in routes}
    rows = []
    for got in res['routes']:
        want = by_id[got['id']]
        problems = []
        if got['status'] != 'end':
            problems.append(f"没有走到结局（{got['status']}）{got.get('msg', '')}")
        else:
            if got['used'] != got['want']:
                problems.append(f"选择次数 {got['used']}，应为 {got['want']}")
            if got['vars'] != want['vars']:
                diff = {k: (got['vars'].get(k), v) for k, v in want['vars'].items() if got['vars'].get(k) != v}
                problems.append(f'变量和静态分析不一致（模拟器, 应为）：{diff}')
        if got.get('errors'):
            problems.append('页面报错：' + '；'.join(got['errors']))
        rows.append({'id': got['id'], 'ok': not problems, 'problems': problems,
                     'est': got.get('est'), 'shots': got.get('shots'),
                     'end_kind': want['end'].get('kind'), 'end': want['end']['end'],
                     'vars': want['vars'], 'trail': want['trail'],
                     'retry_from': story.code(script, want['retry_from']) if want['retry_from'] else None})
        if problems:
            fails.append(f"{got['id']}：" + '；'.join(problems))
    missing = set(by_id) - {g['id'] for g in res['routes']}
    for mid in sorted(missing):
        fails.append(f'{mid}：没有跑到')

    json.dump({'script': os.path.relpath(spath, ROOT), 'tested_at': time.strftime('%Y-%m-%d %H:%M'),
               'chk': res['chk'], 'total': len(routes), 'passed': sum(r['ok'] for r in rows), 'routes': rows},
              open(OUT, 'w', encoding='utf8'), ensure_ascii=False, indent=1)

    ests = [r['est'] for r in rows if r['ok']]
    print(res['chk'].splitlines()[0])
    print(f"通过 {sum(r['ok'] for r in rows)} / {len(routes)} 条")
    if ests:
        fmt = lambda s: f'{s // 60}:{s % 60:02d}'  # noqa: E731
        ch = [r['est'] for r in rows if r['ok'] and r['end_kind'] == 'chapter']
        be = [r['est'] for r in rows if r['ok'] and r['end_kind'] == 'bad']
        if ch:
            print(f'走到章末的路线：预计成片 {fmt(min(ch))}–{fmt(max(ch))}')
        if be:
            print(f'坏结局路线：预计成片 {fmt(min(be))}–{fmt(max(be))}')
    print(f'结果已写入 {os.path.relpath(OUT, ROOT)}')
    if fails:
        print('\n失败：')
        for f in fails[:50]:
            print(' -', f)
        sys.exit(1)


if __name__ == '__main__':
    main()
