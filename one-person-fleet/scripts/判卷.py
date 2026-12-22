#!/usr/bin/env python3
"""一人艦隊判卷：讀出航資料夾裡的 考卷.json，跑每一道機器題，報「通過幾項、還差幾項、差在哪」。只用標準庫。

用法：python3 判卷.py <出航資料夾> [--only A1,A3] [--timeout 600] [--no-write]
考卷.json 的寫法見 references/01_考卷怎麼寫.md：
- 「機器」題：在出航資料夾裡執行「命令」，退出碼 0 算通過。
- 「半考卷」題：有「命令」就先跑機器部分；剩下的由人看，用戶拍板後在該題寫 "結果": "通過" 或 "沒過"。
- 「簽字」題：不跑命令，等用戶拍板，同樣寫 "結果"。
輸出：終端印總結。判全卷時覆蓋寫 判卷結果.md，並在 航海日誌.md 追加一行；用 --only 判部分題目時只印不寫（小隊自查用，免得互相蓋掉）。
退出碼：沒有「還差」的題為 0，有為 1，考卷寫錯為 2。
"""
import argparse
import datetime
import json
import os
import subprocess
import sys

TYPES = ('機器', '半考卷', '簽字')
PASS_WORDS = {'通過', '過', 'pass', 'ok'}
FAIL_WORDS = {'沒過', '不過', '不通過', 'fail'}
# 考卷只做只讀檢查；命令裡出現這些就拒跑，請改寫那一題。
DANGER = ('sudo ', 'rm -rf', 'rm -fr', 'rm -r ', 'git push', 'mkfs', 'shutdown', 'reboot', '| sh', '| bash', '|sh', '|bash')


def load(folder):
    path = os.path.join(folder, '考卷.json')
    if not os.path.isfile(path):
        raise ValueError(f'找不到 {path}')
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    items = data.get('考卷') if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        raise ValueError('考卷.json 裡要有一個非空的「考卷」清單')
    seen = set()
    for i, it in enumerate(items, 1):
        if not isinstance(it, dict):
            raise ValueError(f'第 {i} 題的格式不對，要是一個物件')
        num = str(it.get('編號') or '').strip()
        if not num:
            raise ValueError(f'第 {i} 題缺「編號」')
        if num in seen:
            raise ValueError(f'編號重複：{num}')
        seen.add(num)
        if it.get('類型') not in TYPES:
            raise ValueError(f'{num} 的「類型」要是 機器、半考卷、簽字 其中一個')
        if it.get('類型') == '機器' and not str(it.get('命令') or '').strip():
            raise ValueError(f'{num} 是機器題，要寫「命令」')
    return data, items


def tail(text, n=12):
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    return '\n'.join(lines[-n:])


def run(cmd, folder, timeout):
    """回傳 (通過與否, 說明)。通過與否為 None 表示拒跑。"""
    low = cmd.lower()
    for d in DANGER:
        if d in low:
            return None, f'拒跑：命令裡有「{d.strip()}」。考卷只准做只讀檢查，請改寫這一題。'
    try:
        p = subprocess.run(cmd, shell=True, cwd=folder, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, f'超時（{timeout} 秒）'
    out = (p.stdout or b'').decode('utf-8', 'replace') + (p.stderr or b'').decode('utf-8', 'replace')
    msg = tail(out)
    if p.returncode != 0 and not msg:
        msg = f'退出碼 {p.returncode}'
    return p.returncode == 0, msg


def human(it):
    r = str(it.get('結果') or '').strip().lower()
    if r in PASS_WORDS:
        return '通過'
    if r in FAIL_WORDS:
        return '沒過'
    return None


def judge(it, folder, timeout):
    """回傳 (狀態, 說明)。狀態：通過、沒過、待你看、待你簽字。"""
    kind = it['類型']
    cmd = str(it.get('命令') or '').strip()
    if kind == '機器':
        ok, msg = run(cmd, folder, timeout)
        return ('通過' if ok else '沒過'), msg
    if kind == '半考卷':
        if cmd:
            ok, msg = run(cmd, folder, timeout)
            if not ok:
                return '沒過', '機器部分沒過：' + msg
        h = human(it)
        if h:
            return h, f'用戶拍板：{h}'
        return '待你看', str(it.get('人看') or '機器部分已過，剩下的請你看一眼')
    h = human(it)
    if h:
        return h, f'用戶簽字：{h}'
    return '待你簽字', ''


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    ap = argparse.ArgumentParser(description='一人艦隊判卷')
    ap.add_argument('folder', help='出航資料夾（裡面有 考卷.json）')
    ap.add_argument('--only', default='', help='只判這幾題，用逗號隔開，例如 A1,A3')
    ap.add_argument('--timeout', type=int, default=600, help='每題最多跑幾秒，預設 600')
    ap.add_argument('--no-write', action='store_true', help='只印結果，不寫檔')
    a = ap.parse_args()

    folder = os.path.abspath(os.path.expanduser(a.folder))
    try:
        data, items = load(folder)
    except (ValueError, json.JSONDecodeError) as e:
        print(f'考卷有問題：{e}')
        return 2

    only = [s.strip() for s in a.only.split(',') if s.strip()]
    if only:
        missing = [s for s in only if s not in {str(it['編號']).strip() for it in items}]
        if missing:
            print(f'考卷裡沒有這幾題：{"、".join(missing)}')
            return 2
        items = [it for it in items if str(it['編號']).strip() in only]

    rows = []
    for it in items:
        state, msg = judge(it, folder, a.timeout)
        rows.append((str(it['編號']).strip(), it['類型'], str(it.get('說明') or ''), state, msg))

    passed = [r for r in rows if r[3] == '通過']
    failed = [r for r in rows if r[3] == '沒過']
    pending = [r for r in rows if r[3] in ('待你看', '待你簽字')]
    machine = [r for r in rows if r[1] == '機器']
    machine_ok = [r for r in machine if r[3] == '通過']
    now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
    headline = f'通過 {len(passed)} 項，還差 {len(failed)} 項，待你拍板 {len(pending)} 項（共 {len(rows)} 項；機器題 {len(machine_ok)}/{len(machine)}）'
    scope = f'（只判了 {"、".join(only)}）' if only else ''

    print(headline + scope)
    for num, kind, desc, state, msg in failed:
        first = msg.splitlines()[-1] if msg else ''
        print(f'  還差 {num}　{desc}　差在：{first}')
    for num, kind, desc, state, msg in pending:
        print(f'  {state} {num}　{desc}')

    if only or a.no_write:
        return 1 if failed else 0

    lines = ['# 判卷結果', '', f'題目：{data.get("題目", "")}', f'時間：{now}', '', f'**{headline}**', '']
    if failed:
        lines += ['## 還差的', '']
        for num, kind, desc, state, msg in failed:
            lines += [f'### {num}　{desc}（{kind}）', '', '```text', msg or '（沒有輸出）', '```', '']
    if pending:
        lines += ['## 待你拍板', '']
        for num, kind, desc, state, msg in pending:
            lines.append(f'- **{num}**　{desc}（{state}）' + (f'：{msg}' if msg else ''))
        lines.append('')
    if passed:
        lines += ['## 通過的', '']
        for num, kind, desc, state, msg in passed:
            lines.append(f'- {num}　{desc}')
        lines.append('')
    with open(os.path.join(folder, '判卷結果.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))

    log = os.path.join(folder, '航海日誌.md')
    new = not os.path.exists(log)
    with open(log, 'a', encoding='utf-8') as f:
        if new:
            f.write('# 航海日誌\n\n')
        f.write(f'- {now}　判卷：{headline}\n')
    print(f'已寫入 {os.path.join(folder, "判卷結果.md")}')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
