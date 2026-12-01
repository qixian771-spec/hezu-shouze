"""把剧本同步进模拟器的内置剧本（simulator/index.html 里的 DEFAULT）。

改完 scripts/ch1_v2.json 后运行一次，模拟器打开就是最新剧本。
用法：python3 tools/sync_simulator.py [剧本.json]
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM = os.path.join(ROOT, 'simulator', 'index.html')


def main():
    spath = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, 'scripts', 'ch1_v2.json')
    script = json.load(open(spath, encoding='utf8'))
    h = open(SIM, encoding='utf8').read()
    i = h.index('const DEFAULT')
    j = h.index('=', i) + 1
    k = j + (len(h[j:]) - len(h[j:].lstrip()))
    old, end = json.JSONDecoder().raw_decode(h[k:])
    if old == script:
        print('模拟器内置剧本已经是最新的，不用改。')
        return
    h = h[:k] + json.dumps(script, ensure_ascii=False, separators=(',', ':')) + h[k + end:]
    open(SIM, 'w', encoding='utf8').write(h)
    print(f'已把 {os.path.relpath(spath, ROOT)} 同步进 simulator/index.html')


if __name__ == '__main__':
    main()
