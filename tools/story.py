"""剧本静态分析：按剧本规则枚举所有可达路线。

和模拟器是两套独立实现：测试时用模拟器实际跑一遍，结果必须和这里算出来的一致。
"""
import json
import re

LETTERS = 'ABCD'
COND = re.compile(r'^\s*(.+?)\s*(==|!=|>=|<=|>|<)\s*(-?\d+)\s*$')
OPS = {'==': int.__eq__, '!=': int.__ne__, '>=': int.__ge__,
       '<=': int.__le__, '>': int.__gt__, '<': int.__lt__}


def load(path):
    with open(path, encoding='utf8') as f:
        return json.load(f)


def test(cond, v):
    k, op, n = COND.match(cond).groups()
    return OPS[op](v[k], int(n))


def apply(v, s):
    v = dict(v)
    for k, x in (s or {}).items():
        v[k] = v[k] + int(x) if isinstance(x, str) else x
    return v


def choice_nodes(script):
    """[(场景id, 选择步骤)]，按剧本顺序。"""
    out = []

    def walk(sid, steps):
        for x in steps:
            if 'choice' in x:
                out.append((sid, x))
            if 'if' in x:
                walk(sid, x.get('then', []))
                walk(sid, x.get('else', []))
    for sid, sc in script['scenes'].items():
        walk(sid, sc['steps'])
    return out


def _steps(script, sid, steps, v, trail, picks, br):
    """展开一个场景，返回 [(类型, 去向或结局, 变量, 走过的场景, 选择, 条件分支)]。"""
    sc = script['scenes']
    for i, x in enumerate(steps):
        if 'if' in x:
            ok = test(x['if'], v)
            body = x.get('then', []) if ok else x.get('else', [])
            return _steps(script, sid, body + steps[i + 1:], v, trail, picks, br + [(sid, x['if'], ok)])
        if 'choice' in x:
            outs = [('goto', o['goto'], apply(v, o.get('set')), trail, picks + [(sid, LETTERS[j])], br)
                    for j, o in enumerate(x['options'])]
            if x.get('timer'):
                t = x['timeout']
                outs.append(('goto', t['goto'], apply(v, t.get('set')), trail, picks + [(sid, 'T')], br))
            return outs
        if 'goto' in x:
            return [('goto', x['goto'], v, trail, picks, br)]
        if 'end' in x:
            return [('end', x, apply(v, x.get('set')), trail, picks, br)]
        if 'set' in x and 'say' not in x:
            v = apply(v, x['set'])
    return [('goto', sc[sid].get('next'), v, trail, picks, br)]


def _walk(script, sid, v, trail, picks, br, out):
    for kind, p, v2, tr, pk, b in _steps(script, sid, script['scenes'][sid]['steps'], v, trail + [sid], picks, br):
        if kind == 'end':
            out.append({'picks': pk, 'trail': tr, 'end': p, 'vars': v2, 'branches': b})
        else:
            _walk(script, p, v2, tr, pk, b, out)


def play(script, carry=None):
    """从开头展开所有路线。carry 是重来时保留的变量。"""
    v0 = dict(script['vars'])
    v0.update(carry or {})
    out = []
    _walk(script, script['start'], v0, [], [], [], out)
    return out


def choice_order(script):
    """每个选择节点是玩家遇到的第几个选择（同一位置可能有几个版本，例如按前面的经历分开的选择四）。"""
    order = {}
    for r in play(script):
        for i, (sid, _) in enumerate(r['picks']):
            assert order.setdefault(sid, i + 1) == i + 1, f'选择「{sid}」在不同路线里的位置不一样'
    return order


def code(script, picks):
    """选择序列的短写，例如 1A·2B·3T·4C。"""
    return '·'.join(f'{i + 1}{c}' for i, (_, c) in enumerate(picks))


def routes(script):
    """全部可达路线：先是首次入住的所有路线；再是每种坏结局之后「重新入住」的所有路线。"""
    first = play(script)
    res = []
    for r in first:
        res.append(dict(r, retry_from=None))
    # 坏结局后重来：重来次数只由 persist 变量决定，所以每种 persist 取值组合各展开一次
    persist = script.get('persist', [])
    retry_seen = {}
    for r in first:
        if r['end'].get('retry'):
            carry = {k: r['vars'][k] for k in persist}
            key = json.dumps(carry, sort_keys=True, ensure_ascii=False)
            retry_seen.setdefault(key, (carry, r))
    for key, (carry, prefix) in retry_seen.items():
        for r in play(script, carry):
            res.append(dict(r, retry_from=prefix['picks']))
    for i, r in enumerate(res):
        r['id'] = ('重来后 ' if r['retry_from'] else '') + code(script, r['picks'])
    return res


# ---------- 按路线把剧本拉直 ----------
def secs_of(step):
    """和模拟器一致的预计成片秒数（走位按 0 计）。"""
    if 'say' in step:
        return 1.5 + len(step['text']) * 0.25
    if 'caption' in step:
        return 3
    if 'sfx' in step:
        return 1
    if 'rules' in step:
        return 4
    if 'wait' in step:
        return step['wait'] / 1000
    return 0


class Walker:
    """一步一步走剧本：遇到选择或结局就停，等外面给出选择。if 已按变量展开。"""

    def __init__(self, script, carry=None):
        self.s = script
        self.v = dict(script['vars'])
        self.v.update(carry or {})
        self.sid = script['start']
        self.steps = list(script['scenes'][self.sid]['steps'])
        self.i = 0
        self.entered = True  # 当前场景刚进入（还没输出标题）

    def run(self):
        """返回 (走过的 [(场景id, 步骤)], 停下的事件)。事件：('choice', 步骤) 或 ('end', 步骤)。"""
        out = []
        while True:
            if self.i >= len(self.steps):
                nxt = self.s['scenes'][self.sid].get('next')
                self._enter(nxt)
                continue
            x = self.steps[self.i]
            if 'if' in x:
                body = x.get('then', []) if test(x['if'], self.v) else x.get('else', [])
                self.steps = body + self.steps[self.i + 1:]
                self.i = 0
                continue
            self.i += 1
            if 'goto' in x:
                self._enter(x['goto'])
                continue
            if 'choice' in x:
                return out, ('choice', x)
            if 'end' in x:
                self.v = apply(self.v, x.get('set'))
                return out, ('end', x)
            if 'set' in x and 'say' not in x:
                self.v = apply(self.v, x['set'])
            out.append((self.sid, x))

    def pick(self, choice_step, letter):
        o = choice_step['timeout'] if letter == 'T' else choice_step['options']['ABCD'.index(letter)]
        self.v = apply(self.v, o.get('set'))
        self._enter(o['goto'])

    def _enter(self, sid):
        self.sid = sid
        self.steps = list(self.s['scenes'][sid]['steps'])
        self.i = 0


def linearize(script, picks, carry=None):
    """按给定选择序列走完一条路线，返回 [(场景id, 步骤)]（含选择步骤本身）和最后的变量。"""
    w = Walker(script, carry)
    seq = []
    for letter in list(picks) + [None]:
        part, (kind, x) = w.run()
        seq += part
        seq.append((w.sid, x))
        if kind == 'end':
            return seq, w.v
        w.pick(x, letter)
    return seq, w.v
