#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""令狐的成品頁：畫第一件成品、記進度、送錦囊。只用 Python 標準庫，不連網，只寫進「令狐藏寶閣」這個資料夾。

看進度：  python3 linghu.py start
交成品：  python3 linghu.py make 內容.json          （內容怎麼寫，見 references/00_見面禮.md）
改剛才那一頁：同上，後面加 --redo（蓋掉最新的一頁，不會多出一頁）
記一筆：  python3 linghu.py mark 編號 tried|kept|dropped [--note 他的一句話]
開錦囊：  python3 linghu.py letter
改名字：  python3 linghu.py name 阿明
懸著的事：python3 linghu.py hold "一句話"         （下次一回來，先問這一件；問到了，跑 unhold 1 拿掉第一條）
關／開：  python3 linghu.py letters off|on
共用參數：--home 資料夾（預設 令狐藏寶閣）
"""
import argparse, base64, datetime, html, json, math, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
PACK = json.loads((HERE / 'assets/pack.json').read_text(encoding='utf-8'))
TODAY = datetime.date.today()
STATUS = ('new', 'tried', 'kept', 'dropped')
E = lambda s: html.escape(str(s if s is not None else ''), quote=True)
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')


def show(d):
    print(json.dumps(d, ensure_ascii=False, indent=1))


BASES = [Path('.'), HERE.parent, HERE]      # 內容裡寫的圖片，從這幾個地方找；開了藏寶閣再加上它旁邊


def find(p):
    """換一個資料夾執行，圖片也找得到。"""
    p = Path(p)
    return next((b / p for b in BASES if (b / p).is_file()), p)


def data_uri(p):
    p = find(p)
    kind = {'.png': 'png', '.webp': 'webp', '.gif': 'gif'}.get(p.suffix.lower(), 'jpeg')
    return 'data:image/' + kind + ';base64,' + base64.b64encode(p.read_bytes()).decode() if p.is_file() else ''


def img(name):
    return data_uri(HERE / 'assets' / (name + '.jpg'))


def rich(s):
    """文字裡的換行留著，**粗體** 變粗。"""
    return re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', E(s)).replace('\n', '<br>')


# ---------- 存檔 ----------
class House:
    def __init__(self, home):
        self.home = Path(home)
        BASES[1:1] = [self.home.resolve().parent, self.home]
        self.s = None
        for lang in ('hant', 'hans'):
            p = self.home / (PACK[lang]['labels']['f_save'] + '.json')
            if p.exists():
                self.s = json.loads(p.read_text(encoding='utf-8'))

    def new(self, name, lang):
        self.s = {'pack': PACK['id'], 'name': name, 'lang': lang, 'since': str(TODAY), 'last': str(TODAY), 'gifts': [], 'items': {}, 'letters': [], 'letters_on': True}

    @property
    def T(self):
        return PACK[self.s['lang']]

    def L(self, k):
        return self.T['labels'][k]

    def page(self):
        return self.home / (self.L('f_home') + '.html')

    def save(self):
        self.home.mkdir(parents=True, exist_ok=True)
        self.s['last'] = str(TODAY)
        (self.home / (self.L('f_save') + '.json')).write_text(json.dumps(self.s, ensure_ascii=False, indent=1), encoding='utf-8')
        self.page().write_text(home_page(self), encoding='utf-8')

    def redraw(self):
        for g in self.s['gifts']:
            (self.home / g['file']).write_text(gift_page(self, g), encoding='utf-8')

    def gap(self):
        """隔了幾天才回來。同一天裡問幾次都一樣。"""
        v = self.s.get('visit') or {}
        if v.get('date') != str(TODAY):
            v = self.s['visit'] = {'date': str(TODAY), 'gap': (TODAY - datetime.date.fromisoformat(self.s['last'])).days}
        return v['gap']

    def count(self, *st):
        return sum(i['status'] in st for i in self.s['items'].values())

    def busy_today(self):
        """今天已經開過一號了嗎？同一個藏寶閣裡，別的資料包開過也算。"""
        for p in self.home.glob('*.json'):
            try:
                s = json.loads(p.read_text(encoding='utf-8'))
            except (ValueError, OSError):
                continue
            if isinstance(s, dict) and any(isinstance(x, dict) and x.get('date') == str(TODAY) for x in s.get('letters') or []):
                return True
        return any(x['date'] == str(TODAY) for x in self.s['letters'])

    def due(self, gap):
        """現在該開哪一號。每號只開一次，一天最多一號。"""
        s = self.s
        if not s['letters_on'] or self.busy_today():
            return None
        if s['gifts'] and s['gifts'][-1]['content'].get('quiet'):      # 上一件是難過的事，先不送；等他帶別的事回來再說
            return None
        got = {x['id'] for x in s['letters']}
        age = (TODAY - datetime.date.fromisoformat(s['since'])).days
        ok = {'first': bool(s['gifts']), 'kept': self.count('kept') >= 1, 'tried': self.count('tried', 'kept', 'dropped') >= 1, 'day30': age >= 30,
              'three': self.count('kept') >= 3, 'day7': age >= 7, 'back': gap >= 3 and self.count('new') >= 1}
        for k in ('first', 'tried', 'kept', 'day30', 'three', 'day7', 'back'):
            for x in self.T['letters']:
                if x['id'] == k and ok[k] and k not in got:
                    return x
        return None

    def open_letter(self, gap=0):
        x = self.due(gap)
        if x:
            self.s['letters'].append({'id': x['id'], 'date': str(TODAY)})
        return x


# ---------- 小零件 ----------
def fill(tpl, **kw):
    t = (HERE / 'assets' / tpl).read_text(encoding='utf-8')
    if kw.get('lang') == 'zh-Hans':      # 簡體頁面先用簡體字型、大陸的引號
        t = t.replace('「', '“').replace('」', '”')
        for a in ('PingFang', 'Songti'):
            x, y = f'"{a} TC","{a} SC"', f'"{a} SC","{a} TC"'
            t = t.replace(x, y)
            kw['css'] = str(kw.get('css', '')).replace(x, y)      # 各包自己的樣式也一起換
        t = t.replace('"Microsoft JhengHei"', '"Microsoft YaHei","Microsoft JhengHei"')
    return re.sub(r'\{\{(\w+)\}\}', lambda m: str(kw[m.group(1)]), t)


def copy_btn(text, L):
    return f'<button type="button" data-t="{E(text)}" data-ok="{E(L["copied"])}">{E(L["copy"])}</button>'


def say_box(text, L):
    return f'<div class="say"><p>{E(text)}</p>{copy_btn(text, L)}</div>'


def letter_html(x, L, left, total):
    if not x:
        return ''
    tail = L['letter_left'].format(n=left) if left else L['letter_last'].format(n=total)
    return (f'<section class="letter"><h2>{E(L["letter"])}</h2><div class="paper"><b class="seal">{E(x["no"])}</b><h3>{E(x["title"])}</h3>' + ''.join(f'<p>{E(p)}</p>' for p in x['body'])
            + f'<p class="sign">{E(L["linghu"])}</p>' + say_box(x['say'], L) + f'<p class="small">{E(L["letter_note"])}{E(tail)}</p></div></section>')


# ---------- 成品頁的區塊：一種 type 一個函式 ----------
def seg(t):
    """標題照標點換行，不把一個詞切成兩半；引號裡的一句話不拆開。"""
    x = re.findall(r'(?:[「『“‘][^」』”’]{1,14}[」』”’]|[^，。；：！？])+[，。；：！？」』”’）]*|.', str(t or ''))
    return E(t) if len(x) < 2 else ''.join(f'<span class="sg">{E(y)}</span>' for y in x)


def b_cards(v, L, d):
    return '<div class="cards">' + ''.join(f'<div class="card{" pick" if x.get("pick") else ""}"><h3><span>{seg(x["title"])}</span>' + (f'<em>{E(x["tag"])}</em>' if x.get('tag') else '') + f'</h3><p>{rich(x["text"])}</p></div>' for x in v) + '</div>'


def b_paste(v, L, d):
    return ''.join(f'<div class="paste"><div class="bar"><b>{E(x["title"])}</b>{copy_btn(x["text"], L)}</div>' + (f'<p class="where">{E(x["where"])}</p>' if x.get('where') else '') + f'<pre>{E(x["text"])}</pre></div>' for x in v)


def b_steps(v, L, d):
    return '<ol>' + ''.join(f'<li><span>{rich(x)}</span></li>' for x in v) + '</ol>'


def b_branch(v, L, d):
    return '<div class="branch">' + ''.join(f'<div><p class="if"><small>{E(d.get("if", ""))}</small>{rich(x["if"])}</p><p class="then"><small>{E(d.get("then", ""))}</small>{rich(x["then"])}</p></div>' for x in v) + '</div>'


def b_check(v, L, d):
    return '<div class="check">' + ''.join(f'<label><input type="checkbox"><span>{rich(x)}</span></label>' for x in v) + '</div>'


def b_table(v, L, d):
    h = v['head']
    return '<div class="tbl"><table><thead><tr>' + ''.join(f'<th>{E(x)}</th>' for x in h) + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join(f'<td data-h="{E(h[i])}">{rich(c)}</td>' for i, c in enumerate(r)) + '</tr>' for r in v['rows']) + '</tbody></table></div>'


def b_score(v, L, d):
    top = d.get('top', 3)
    return '<div class="score">' + ''.join(f'<div class="{"hi" if x["score"] >= top - 1 else ""}"><b>{E(x["name"])}</b><i style="--w:{max(6, round(100 * x["score"] / top)) if x["score"] else 0}%"></i><span>{E(x["who"])}</span><p>{rich(x["why"])}</p></div>' for x in v) + '</div>'


def b_big(v, L, d):
    return f'<p class="bigline">{rich(v)}</p>'


def b_text(v, L, d):
    return ''.join(f'<p class="para">{rich(p)}</p>' for p in str(v).split('\n\n'))


def b_image(v, L, d):
    return '<div class="figs">' + ''.join(f'<figure><img src="{data_uri(x["file"])}" alt="{E(x.get("caption"))}">' + (f'<figcaption>{E(x["caption"])}</figcaption>' if x.get('caption') else '') + '</figure>' for x in v) + '</div>'


def b_open(v, L, d):
    """一個大按鈕；做好的不只一樣，就寫成清單，一樣一個。"""
    return ''.join(f'<a class="openit" href="{E(x["file"])}"' + (' style="margin-top:12px"' if i else '') + f'><b>{E(x["label"])}</b><span>{E(x.get("note"))}</span></a>' for i, x in enumerate(v if isinstance(v, list) else [v]))


def b_stage(v, L, d):
    """圖上插旗子。位置寫在 pack.json 的 spots，照順序用。"""
    pins = ''.join(f'<a class="pin{" pick" if x.get("pick") else ""}" style="left:{sx}%;top:{sy}%" data-side="{"l" if sx < 30 else "r" if sx > 70 else "m"}"><i>{i + 1}</i><b>{E(x["name"])}</b></a>' for i, (x, (sx, sy)) in enumerate(zip(v, d['spots'])))
    return f'<div class="stage"><div style="aspect-ratio:{d.get("ratio", "1240/754")}"><img src="{img(d.get("image", "stage"))}" alt="" onerror="this.remove()">{pins}</div></div>'


def b_graph(v, L, d):
    """一張關聯圖：中間一個點，其餘繞一圈，線照 links 連。"""
    N = v['nodes']
    W, H = 640, 600
    pos = {N[0]['id']: (W / 2, H / 2)}
    k = max(1, len(N) - 1)
    for i, n in enumerate(N[1:]):
        a = -math.pi / 2 + 2 * math.pi * i / k
        pos[n['id']] = (W / 2 + 232 * math.cos(a), H / 2 + 222 * math.sin(a))
    line = ''.join(f'<line x1="{pos[a][0]:.0f}" y1="{pos[a][1]:.0f}" x2="{pos[b][0]:.0f}" y2="{pos[b][1]:.0f}"/>' for a, b in v['links'] if a in pos and b in pos)
    dot = ''
    for i, n in enumerate(N):
        x, y = pos[n['id']]
        words = [n['name'][j:j + 7] for j in range(0, len(n['name']), 7)][:3]
        r = 74 if i == 0 else 56
        dot += f'<g class="{"mid" if i == 0 else E(n.get("kind", ""))}"><circle cx="{x:.0f}" cy="{y:.0f}" r="{r}"/>' + ''.join(f'<text x="{x:.0f}" y="{y + (j - (len(words) - 1) / 2) * 21 + 6:.0f}">{E(w)}</text>' for j, w in enumerate(words)) + '</g>'
    return f'<svg class="graph" viewBox="0 0 {W} {H}" role="img">{line}{dot}</svg>'


BLOCK = {k[2:]: v for k, v in list(globals().items()) if k.startswith('b_')}


def text_len(v):
    if isinstance(v, str):
        return len(v)
    if isinstance(v, dict):
        return max([0] + [text_len(x) for k, x in v.items() if k not in ('file', 'url')])
    if isinstance(v, list):
        return max([0] + [text_len(x) for x in v])
    return 0


def limits():
    out = {}
    for d in PACK['slots']:
        n = [f'{d["count"][0]} 到 {d["count"][1]} 項'] if d.get('count') else []
        n += [f'每一段 {d["len"]} 字以內'] if d.get('len') else []
        n += [] if d.get('must', True) else ['用得上才寫']
        n += [f'已經寫了 {" 或 ".join(d["unless"])}，這一塊可以不寫'] if d.get('unless') else []
        out[d['key']] = '，'.join(n) or '一定要寫'
    return out


NEED = {'cards': ('title', 'text'), 'paste': ('title', 'text'), 'branch': ('if', 'then'), 'score': ('name', 'score', 'who', 'why'), 'stage': ('name',), 'image': ('file',)}


def problems(m):
    """內容不完整就不畫，一次把缺的全列出來。"""
    bad = [f'缺 {k}' for k in ('trouble', 'talk', 'items', 'tonight', 'next') if not m.get(k)]
    for d in PACK['slots']:
        k, v = d['key'], m.get(d['key'])
        if not v:
            if d.get('must', True) and not any(m.get(u) for u in d.get('unless', [])):
                bad.append(f'缺 {k}（{d["title"]}）')
            continue
        if d['type'] in NEED:
            if not isinstance(v, list):
                bad.append(f'{k} 要寫成清單 [ … ]')
                continue
            bad += [f'{k} 第 {i + 1} 項缺 {f}' for i, x in enumerate(v) for f in NEED[d['type']] if not isinstance(x, dict) or x.get(f) in (None, '')]
        if isinstance(v, list) and d.get('count') and not d['count'][0] <= len(v) <= d['count'][1]:
            bad.append(f'{k} 要 {d["count"][0]} 到 {d["count"][1]} 項，現在 {len(v)} 項')
        if d.get('len') and text_len(v) > d['len']:
            bad.append(f'{k} 有一段 {text_len(v)} 字，縮到 {d["len"]} 字以內，手機上才看得完')
        if d['type'] == 'open':
            bad += [f'{k} 缺 {f}' for x in (v if isinstance(v, list) else [v]) for f in ('file', 'label') if not x.get(f)]
        if d['type'] == 'image':
            bad += [f'找不到圖片 {x["file"]}' for x in v if isinstance(x, dict) and x.get('file') and not find(x['file']).is_file()]
        if d['type'] == 'table' and any(len(r) != len(v['head']) for r in v['rows']):
            bad.append(f'{k} 有一列的格數和表頭對不上')
        if d['type'] == 'graph' and not 3 <= len(v['nodes']) <= 11:
            bad.append(f'{k} 要 3 到 11 個點')
    for i, x in enumerate(m.get('items') or []):
        bad += [f'items 第 {i + 1} 項缺 {f}' for f in ('id', 'name', 'what') if not x.get(f)]
    n = m.get('tonight') or {}
    bad += [f'tonight 缺 {k}' for k in ('steps', 'done', 'say') if not n.get(k)]
    if len(n.get('steps') or []) > 4:
        bad.append('tonight.steps 最多四步')
    return bad


# ---------- 兩張頁面 ----------
def theme():
    return ';'.join(f'--{k}:{v}' for k, v in PACK['theme'].items())


def html_lang(s):
    return 'zh-Hans' if s['lang'] == 'hans' else 'zh-Hant'


QUIET_HOME = 'header{background:var(--main);min-height:0;padding:34px 0 28px}h1{font-size:clamp(30px,7.5vw,46px)}.stat,.rows em,header p{display:none}'
QUIET = '#line{padding-top:30px}.s-stage{display:none}main{display:block}header .pic{display:none}header .in{padding-top:34px}h1{font-size:clamp(30px,7.5vw,46px)}'


def gift_page(h, g):
    s, m, T, L = h.s, g['content'], h.T, h.T['labels']
    for k, v in (T.get('labels_if_no') or {}).items():      # 例如沒有寫航線、只有成品，固定的字就換一套
        if not m.get(k):
            L = {**L, **v}
    quiet = bool(m.get('quiet'))      # 他說的是難過的事：不放大圖、不放錦囊、不叫主公
    x = next((y for y in T['letters'] if y['id'] == g.get('letter')), None) if s['letters_on'] and not quiet else None
    got = [i['id'] for i in s['letters']]
    letter = letter_html(x, L, len(T['letters']) - 1 - got.index(x['id']), len(T['letters'])) if x else ''
    body = ''
    title = {d['key']: d for d in T['slots']}
    for d in PACK['slots']:
        v = m.get(d['key'])
        if v:
            t = {**title[d['key']], **((m.get('titles') or {}).get(d['key']) or {})}      # 標題可以照他的事換掉
            body += f'<section class="slot s-{d["type"]} {d.get("band", "")}" id="{d["key"]}"><div class="in">' + (f'<h2>{E(t["title"])}</h2>' if t.get('title') else '') + BLOCK[d['type']](v, L, {**d, **t}) + '</div></section>'
    n = m['tonight']
    tonight = b_steps(n['steps'], L, {}) + f'<p class="done"><b>{E(L["done_quiet" if quiet else "done"])}</b>{E(n["done"])}</p>' + say_box(n['say'], L)
    return fill('page.html', lang=html_lang(s), theme=theme(), css=PACK.get('css', '') + (QUIET if quiet else ''), title=E(m.get('title') or (L['gift_title'].format(name=s['name']) if s['name'] else L['gift_title0'])), said='' if quiet else E(L['said'] if s['name'] else L['said0']) + '：', trouble=E(m['trouble']), badge=E(m.get('badge') or ''),
                hero='' if quiet else img('hero'), face=img('face'), linghu=E(L['linghu']), avatar_note=E(L['avatar_note']), talk=rich(m['talk']), body=body, tonight_h=E(n.get('title') or L['tonight']), tonight=tonight,
                gap=f'<p class="in gap"><b>{E(L["gap"])}</b>{E(m["gap"])}</p>' if m.get('gap') else '', letter=letter, next_h=E(L['next']), next=''.join(say_box(y, L) for y in m['next']), foot=E(L['made_quiet' if quiet else 'made'].format(d=g['date'])) + '<br>' + E(L['ai_quiet'] if quiet else L['ai']))


def archive_text(s):
    L = PACK[s['lang']]['labels']
    quiet = bool(s['gifts'] and s['gifts'][-1]['content'].get('quiet'))      # 難過的事，不寫「還沒派」這種狀態
    calm = {i['id'] for g in s['gifts'] if g['content'].get('quiet') for i in g['content'].get('items') or []}      # 難過的事，存檔裡只留那一頁的標題，不把每一件都串出來
    rows = [v['name'] if quiet else f'{v["name"]}＝{L[v["status"]]}' for k, v in s['items'].items() if k not in calm]
    return (f'{L["f_head"]}｜{s["name"] or "—"}｜{s["since"]}｜' + '；'.join(dict.fromkeys(g['content'].get('title') if g['content'].get('quiet') and g['content'].get('title') else g['trouble'] for g in s['gifts'][-3:])) + '｜' + '，'.join(rows[-12:])).rstrip('｜')


def home_page(h):
    s, T = h.s, h.T
    L = T['labels']
    quiet = bool(s['gifts'] and s['gifts'][-1]['content'].get('quiet'))      # 最近一件是難過的事，這一頁也跟著安靜
    items = list(s['items'].items())
    order = {'kept': 0, 'tried': 1, 'new': 2, 'dropped': 3}
    shelf = ''.join(f'<li class="{i["status"]}"><a href="{E(i["file"])}"><b>{seg(i["name"])}</b>{"" if quiet else "<em>" + E(L[i["status"]]) + "</em>"}<span>{E(i["what"])}</span>' + ''.join(f'<q>{E(q)}</q>' for q in i.get('notes') or []) + '</a></li>' for _, i in sorted(items, key=lambda kv: order[kv[1]['status']]))
    gifts = ''.join(f'<li><a href="{E(g["file"])}"><b>{E(g["content"].get("title") if g["content"].get("quiet") and g["content"].get("title") else g["trouble"])}</b><span>{E(g["date"])}　{E(g["content"].get("badge"))}</span></a></li>' for g in s['gifts'][::-1])
    got = {x['id']: x['date'] for x in s['letters']}
    letters = ''.join(f'<details><summary><i>{E(x["no"])}</i><b>{E(x["title"])}</b><span>{E(got[x["id"]])}</span></summary>' + ''.join(f'<p>{E(p)}</p>' for p in x['body']) + say_box(x['say'], L) + '</details>'
                      if x['id'] in got else f'<div class="lock"><i>{E(x["no"])}</i><b>{E(L["letter_locked"])}</b></div>' for x in T['letters'])
    other = sorted(p.name for p in h.home.glob('打*.html') if p.name != h.page().name)
    others = f'<section><h2>{E(L["others"])}</h2><ul class="rows">' + ''.join(f'<li><a href="{E(p)}"><b>{E(p[:-5])}</b></a></li>' for p in other) + '</ul></section>' if other else ''
    age = (TODAY - datetime.date.fromisoformat(s['since'])).days + 1
    stat = ''.join(f'<li><b>{n}</b>{E(t)}</li>' for n, t in ((len(items), L['k_found']), (h.count('tried', 'kept', 'dropped'), L['k_tried']), (h.count('kept'), L['k_kept'])))
    if quiet:
        stat = ''
    return fill('home.html', lang=html_lang(s), theme=theme(), css=QUIET_HOME if quiet else '', title=E(L['home_quiet'] if quiet else L['home_title'].format(name=s['name']) if s['name'] else L['home_title0']), sub='' if quiet else E(L['home_sub'].format(d=age, m=len(s['gifts']))), hall='' if quiet else img('hall') or img('hero'), stat=stat, shelf_h=E(L['shelf_quiet' if quiet else 'shelf']), shelf=shelf,
                gifts_h=E(L['gifts_quiet' if quiet else 'gifts']), gifts=gifts, letters=f'<section><h2>{E(L["letters"])}</h2><p class="got">{E(L["letters_got"].format(n=len(got), m=len(T["letters"])))}</p>{letters}</section>' if s['letters_on'] and not quiet else '', others=others,
                cont_h=E(L['continue']), cont=say_box(L['say_quiet' if quiet else 'continue_say'], L), save_h=E(L['save']), save=say_box(archive_text(s), L), foot=E(L['ai_quiet'] if quiet else L['ai']))


# ---------- 指令 ----------
def make(h, path, redo=False):
    m = json.loads(Path(path).read_text(encoding='utf-8'))
    bad = problems(m)
    if bad:
        sys.exit('還不能交，先補齊：\n- ' + '\n- '.join(bad))
    if h.s is None:
        h.new('', m.get('lang') if m.get('lang') in ('hant', 'hans') else 'hant')
    if m.get('name') and m['name'] != '主公':
        h.s['name'] = m['name']
    was = h.s['gifts'].pop() if redo and h.s['gifts'] else None
    calm = re.sub(r'[\\/:*?"<>|\s.]+', '', m.get('title') or '')[:20] if m.get('quiet') else ''      # 難過的事，檔名用那一頁的標題，不寫「作戰圖」這種字
    fn = was['file'] if was else f'{calm or h.L("f_gift")}_{len(h.s["gifts"]) + 1:02d}_{TODAY}.html'
    for x in m['items']:
        old = h.s['items'].get(x['id'], {})
        h.s['items'][x['id']] = {'name': x['name'], 'what': x['what'], 'file': fn, 'status': old.get('status', 'new'), 'notes': old.get('notes'), 'date': str(TODAY)}
    g = {'file': fn, 'trouble': m['trouble'], 'date': str(TODAY), 'content': m, 'letter': was and was['letter']}
    h.s['gifts'].append(g)
    old = g['letter']
    x = None if old or m.get('quiet') else h.open_letter()
    if x:
        g['letter'] = x['id']
    no = next((y['no'] for y in h.T['letters'] if y['id'] == g['letter']), None) if h.s['letters_on'] and not m.get('quiet') else None
    h.save()
    (h.home / fn).write_text(gift_page(h, g), encoding='utf-8')
    show({'成品': str((h.home / fn).resolve()), '藏寶閣': str(h.page().resolve()), '頁面裡附了錦囊': no and (no + '（原本就有，不用再說一次）' if old else no), '還沒問名字': not h.s['name'] and not m.get('quiet')})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('do', choices=['start', 'make', 'mark', 'letter', 'letters', 'name', 'hold', 'unhold'])
    ap.add_argument('rest', nargs='*')
    ap.add_argument('--home')
    ap.add_argument('--note')
    ap.add_argument('--redo', action='store_true')
    a = ap.parse_args()
    h = House(a.home or next((d for d in ('令狐藏寶閣', '令狐藏宝阁') if Path(d).is_dir()), '令狐藏寶閣'))
    if a.do == 'make':
        return make(h, a.rest[0], a.redo)
    if h.s is None:
        return show({'第一次來': True, '內容每一格的上限（超過會被退回）': limits()})
    s = h.s
    gap = h.gap()
    if a.do == 'start':
        x = h.due(gap)
        h.save()      # 藏寶閣上的天數要是今天的
        calm = {'上次用安靜版': '是。不叫主公、不送錦囊、不放令狐說過，照 09 分冊「他說的是難過的事」'} if s['gifts'] and s['gifts'][-1]['content'].get('quiet') else {}
        held = {'還懸著的（先問這個）': [f'{i + 1}. {x["text"]}（{x["date"]}）' for i, x in enumerate(s['hold'])]} if s.get('hold') else {}
        show({'第一次來': False, **calm, **held, '名字': s['name'], '第幾天': (TODAY - datetime.date.fromisoformat(s['since'])).days + 1, '隔了幾天': gap, '他說過的事': [g['trouble'] for g in s['gifts'][-3:]],
              '手上的東西': {k: v['name'] + '＝' + h.L(v['status']) for k, v in s['items'].items()}, '上次還沒解決的': s['gifts'][-1]['content'].get('gap') if s['gifts'] else None, '該開的錦囊': x and x['no'], '藏寶閣': str(h.page().resolve())})
    elif a.do == 'mark':
        if len(a.rest) != 2 or a.rest[0] not in s['items'] or a.rest[1] not in STATUS:
            sys.exit('寫成 mark 編號 tried|kept|dropped。現在有的編號：' + '、'.join(s['items']))
        i = s['items'][a.rest[0]]
        i['status'] = a.rest[1]
        if a.note:
            i['notes'] = ((i.get('notes') or []) + [a.note])[-3:]      # 他說過的話留最近三句，不互相蓋掉
        x = h.due(gap)
        h.save()
        show({'記好了': i['name'], '狀態': h.L(i['status']), '手上有幾件（不算放掉的）': h.count('new', 'tried', 'kept'), '該開的錦囊': x and x['no']})
    elif a.do == 'letter':
        x = h.open_letter(gap)
        h.save()
        show(x or {'沒有該開的錦囊': True})
    elif a.do == 'hold':
        if not a.rest or not a.rest[0].strip():
            sys.exit('寫成 hold "一句話"')
        s['hold'] = ((s.get('hold') or []) + [{'text': a.rest[0].strip()[:60], 'date': str(TODAY)}])[-3:]      # 最多三件，多了就不叫要緊
        h.save()
        show({'下次一回來，先問': [x['text'] for x in s['hold']]})
    elif a.do == 'unhold':
        n = int(a.rest[0]) if a.rest and a.rest[0].isdigit() else 0
        if not 1 <= n <= len(s.get('hold') or []):
            sys.exit('寫成 unhold 1。現在懸著的：' + '；'.join(x['text'] for x in s.get('hold') or []))
        gone = s['hold'].pop(n - 1)
        h.save()
        show({'問到了，拿掉': gone['text'], '還懸著的': [x['text'] for x in s['hold']]})
    elif a.do == 'name':
        s['name'] = a.rest[0]
        h.save()
        h.redraw()
        print('換好了，下次就叫這個名字：' + a.rest[0] + '（安靜版的頁面上不放名字）' if s['gifts'] and s['gifts'][-1]['content'].get('quiet') else '換好了，成品和藏寶閣都寫上了：' + a.rest[0])
    else:
        s['letters_on'] = a.rest[:1] != ['off']
        h.save()
        h.redraw()
        print('錦囊已' + ('打開' if s['letters_on'] else '關掉'))


if __name__ == '__main__':
    main()
