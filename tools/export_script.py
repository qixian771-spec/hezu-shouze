"""把剧本 JSON 导出成给人读的剧本：
- docs/送审包_合租守则.md：完整版（含隐藏数值和全剧设定），给审查 / 编辑看
- docs/试玩剧本_合租守则.md：玩家版（没有隐藏数值、没有剧透设定），给"真人玩家"看

结构：阅读说明 → 第一章剧本（按玩家看到的顺序，所有分支都写出来）→ 全剧设定（含剧透，取自 docs/项目方案.md 第 1–4 节）。
改剧本或方案后重新运行：python3 tools/export_script.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import story  # noqa: E402

CH1 = os.path.join(ROOT, 'scripts', 'ch1_v2.json')
PLAN = os.path.join(ROOT, 'docs', '项目方案.md')
OUT = os.path.join(ROOT, 'docs', '送审包_合租守则.md')
OUT_PLAYER = os.path.join(ROOT, 'docs', '试玩剧本_合租守则.md')
NUM = '一二三四五六七八'
ITEM = {'phone': '手机屏幕', 'door': '房门', 'rules': '门后的《合租守则》', 'calendar': '客厅日历', 'clock': '挂钟',
        'cake': '冰箱第二层的蛋糕', 'footprints': '地上的湿脚印 / 水迹', 'pills': '安眠药', 'contracts': '抽屉里的文件 / 合同'}
COND = {'重来次数>=1': '如果玩家是从坏结局「重新入住」回来的',
        '违规次数>=1': '如果玩家之前违反过守则（选择二选了 A 或 C）',
        '线索_抽屉>=1': '如果玩家在选择二选了 B（见过这个抽屉）',
        '线索_熟睡>=1': '如果玩家昨晚选了 3C（跟林晚秋亲眼看见小雅在熟睡）'}


def who(script, k):
    if k == 'narr':
        return None
    if k == 'me':
        return '陆沉（你）'
    if k in script['chars']:
        return script['chars'][k]['name']
    return script['voices'][k]['name']


def fx(st):
    return '，'.join(f'{k} {v}' if isinstance(v, str) else f'{k} = {v}' for k, v in (st or {}).items())


revealed = set()  # 已经揭开的守则（按剧本顺序导出时累积）


def render(script, steps, order, sid, out, ind='', player=False):
    for x in steps:
        if 'say' in x:
            shot = f'【特写：{ITEM.get(x["item"], x["item"])}】' if x.get('shot') == 'item' else ''
            name = who(script, x['say'])
            line = f'（{x["text"]}）' if name is None else f'**{name}**：{x["text"]}'
            out.append(f'{ind}{shot}{line}  ')
        elif 'caption' in x:
            out.append(f'{ind}【字幕卡：{x["caption"]}】  ')
        elif 'sfx' in x:
            out.append(f'{ind}【音效：{ {"knock": "敲门声", "door": "开门声", "slam": "摔门声"}.get(x["sfx"], x["sfx"]) }】  ')
        elif 'shake' in x:
            out.append(f'{ind}【画面震动】  ')
        elif 'emote' in x:
            out.append(f'{ind}【{script["chars"][x["emote"]]["name"]}：{x.get("icon", "!")}】  ')
        elif 'rules' in x:
            out.append(f'{ind}【画面：门后的《合租守则》，玩家之后可随时回看】  ')
            for i, r in enumerate(script['rules'], 1):
                taped = r.get('reveal') and r['reveal'] not in revealed
                note = '（被黑胶带封住，看不到）' if taped else ('（胶带被撕开了一角，露出了这一条）' if r.get('reveal') else ('（笔迹和其他条明显不同）' if r.get('hand') else ''))
                text = '■' * 12 if taped else r['text']
                out.append(f'{ind}> {i}. {text}{note}  ')
        elif 'if' in x:
            c = x['if'].replace(' ', '')
            out.append(f'{ind}')
            out.append(f'{ind}▸ **{COND.get(c, c)}：**  ')
            render(script, x.get('then', []), order, sid, out, ind + '> ', player)
            if x.get('else'):
                out.append(f'{ind}')
                out.append(f'{ind}▸ **否则：**  ')
                render(script, x.get('else', []), order, sid, out, ind + '> ', player)
            out.append(f'{ind}')
        elif 'set' in x and 'end' not in x:
            revealed.update(k for k, v in x['set'].items() if v == 1 or v == '+1')
        elif 'goto' in x:
            out.append(f'{ind}→ 进入「{script["scenes"][x["goto"]]["title"]}」  ')
        elif 'choice' in x:
            n = NUM[order[sid] - 1]
            out.append('')
            head = f'**▶ 选择{n}：{x["choice"]}**'
            if x.get('timer'):
                head += f'（{x["timer"]} 秒倒计时' + ('，选择期间门外一直在敲' if x.get('idle') == 'knock' else '') + '）'
            out.append(head)
            out.append('')
            for j, o in enumerate(x['options']):
                tag = f'〔{o["tag"]}〕' if o.get('tag') else ''
                hid = '' if player else f'　*隐藏数值：{fx(o.get("set"))}*'
                out.append(f'- {order[sid]}{"ABCD"[j]}. {o["text"]} {tag} → 见「{script["scenes"][o["goto"]]["title"]}」{hid}')
            if x.get('timer'):
                t = x['timeout']
                hid = '' if player else f'　*隐藏数值：{fx(t.get("set"))}*'
                out.append(f'- {order[sid]}T. 倒计时结束还没选：{t["text"]} → 见「{script["scenes"][t["goto"]]["title"]}」{hid}')
            out.append('')
        elif 'end' in x:
            kind = {'bad': '坏结局', 'chapter': '本章结束'}.get(x.get('kind'), '结束')
            out.append(f'{ind}')
            out.append(f'{ind}**【{kind}】{x["end"]}**' + (f'　*{fx(x.get("set"))}*' if x.get('set') and not player else ''))
            if x.get('retry'):
                out.append(f'{ind}　按钮：「重新入住（保留记忆）」→ 回到开场，开场台词会变')


def main():
    script = story.load(CH1)
    order = story.choice_order(script)
    plan = open(PLAN, encoding='utf8').read()
    setting = plan[plan.index('## 1. 项目简介'):plan.index('## 5. ')].strip()
    for a, b in [('## 1. ', '### 1. '), ('## 2. ', '### 2. '), ('## 3. ', '### 3. '), ('## 4. ', '### 4. ')]:
        setting = setting.replace('\n' + a, '\n' + b)
    setting = setting.replace('## 1. ', '### 1. ', 1)

    out = ['# 《合租守则》送审包', '',
           '## 阅读说明', '',
           '- 这是一部 AI 生成画面的互动影游（类似《完蛋！我被美女包围了！》的第一人称真人互动剧），投稿网易天马。评级只看第一章 10 分钟 demo。',
           '- 下面先给**第一章完整剧本**，按玩家看到的顺序排。每个选择后面的所有分支都写出来了，玩家一次只会看到其中一条。',
           '- 第一章预计成片 10:09–10:28（全部能走到章末的路线），坏结局路线约 7:12。',
           '- 「隐藏数值」玩家看不到，只用于后面章节和结局。',
           '- **剧本后面是全剧设定，含核心剧透。** 想先以玩家身份读的话，先只看第一章剧本。', '',
           '---', '', f'## 第一章《入住》剧本', '',
           '人物：' + '；'.join(f'{c["name"]}——{c["look"]}' for k, c in script['chars'].items()), '']
    revealed.clear()
    for sid, sc in script['scenes'].items():
        out.append(f'### {sc.get("title", sid)}')
        out.append('')
        render(script, sc['steps'], order, sid, out)
        if sc.get('next'):
            out.append('')
            out.append(f'→ 接「{script["scenes"][sc["next"]]["title"]}」')
        out.append('')
    out += ['---', '', '## 全剧设定（含剧透）', '', setting, '']
    open(OUT, 'w', encoding='utf8').write('\n'.join(out))
    print(f'已生成 {os.path.relpath(OUT, ROOT)}，约 {sum(len(x) for x in out)} 字')

    # 玩家版：只有玩家能看到的东西
    pl = ['# 合租守则 · 第一章《入住》', '',
          '第一人称互动影游。画面里你就是陆沉，看不到自己的脸；女生们看着镜头跟你说话。'
          '遇到选择时，从选项里挑一个，然后只读那一条分支；读到「接……」就跳回主线继续。', '',
          '【】里是镜头和声音，（）里是画面或你心里的话。', '']
    revealed.clear()
    for sid, sc in script['scenes'].items():
        pl.append(f'### {sc.get("title", sid)}')
        pl.append('')
        render(script, sc['steps'], order, sid, pl, player=True)
        if sc.get('next'):
            pl.append('')
            pl.append(f'→ 接「{script["scenes"][sc["next"]]["title"]}」')
        pl.append('')
    open(OUT_PLAYER, 'w', encoding='utf8').write('\n'.join(pl))
    print(f'已生成 {os.path.relpath(OUT_PLAYER, ROOT)}，约 {sum(len(x) for x in pl)} 字')


if __name__ == '__main__':
    main()
