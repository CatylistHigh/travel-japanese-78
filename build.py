#!/usr/bin/env python3
"""여행 일본어 78회 교재 사이트 빌더.

content/book.md 를 읽어 dist/ 에 정적 사이트를 만든다.
모든 일본어 구간에 재생 버튼을 달고, 음원은 VOICEVOX(여성 冥鳴ひまり·남성 玄野武宏)로 생성해
dist/audio/f, dist/audio/m 에 mp3로 저장한다(이미 있는 파일은 다시 만들지 않는다).

사용법: python3 build.py            # 사이트 + 음원
        python3 build.py --no-audio # 음원 생성 생략
"""
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import markdown
from bs4 import BeautifulSoup, NavigableString

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "content", "book.md")
DIST = os.path.join(ROOT, "dist")
AUDIO = os.path.join(DIST, "audio")
ASSETS = os.path.join(ROOT, "assets")

SITE_TITLE = "6개월 여행 일본어"
SITE_SUB = "주 3회 · 1시간 · 78회로 끝내는 읽기·말하기 중심 독학 교재"

PHASES = [
    dict(n=1, name="문자 해독과 첫 인사", weeks="1–4주", sess="1–12회",
         focus="가나 92자 · 한자 12자 · 생존 표현 20개",
         gate=["가나 표 60초 90%", "편의점 역할극 완주"]),
    dict(n=2, name="숫자·돈·쇼핑", weeks="5–8주", sess="13–24회",
         focus="가격 듣기 · 영업시간 · 있다/없다 · い형용사",
         gate=["가격 10개 듣고 적기", "드럭스토어 역할극"]),
    dict(n=3, name="식당·카페", weeks="9–12주", sess="25–36회",
         focus="주문 · ～たい · ます형 · 한자어 음 규칙",
         gate=["메뉴 한자 30자 읽기", "이자카야 역할극"]),
    dict(n=4, name="교통·길찾기", weeks="13–16주", sess="37–48회",
         focus="조사 に・で・へ · ～てください · 금지 표지",
         gate=["역 표지 20장 읽기", "공항→숙소 역할극"]),
    dict(n=5, name="숙소·관광·문제 해결", weeks="17–21주", sess="49–63회",
         focus="～ています · ～ました · 분실·약국",
         gate=["문제 장면 5개", "숙소 역할극 완주"]),
    dict(n=6, name="통합·대화 확장·여행 리허설", weeks="22–26주", sess="64–78회",
         focus="자기소개 · 스몰토크 · 실제 일정 리허설",
         gate=["표지판 20장 중 16장", "장면 역할극 10개"]),
]

# ---------------------------------------------------------------- 원고 분해

def load_book():
    text = open(SRC, encoding="utf-8").read()
    text = text.replace("\\~", "~")
    lines = text.split("\n")
    # 제목·작성일·작성자 줄 제거(첫 '## ' 이전)
    first = next(i for i, l in enumerate(lines) if l.startswith("## "))
    lines = lines[first:]
    chunks, cur = [], None
    for l in lines:
        if l.startswith("## "):
            cur = {"title": l[3:].strip(), "lines": []}
            chunks.append(cur)
        else:
            cur["lines"].append(l)
    return chunks


def strip_rules(md):
    md = md.strip()
    while md.startswith("---"):
        md = md[3:].strip()
    while md.endswith("---"):
        md = md[:-3].strip()
    return md


def split_sessions(lines, pat=r"^### 제(\d+)회 · (.*)$"):
    intro, sessions, cur = [], [], None
    for l in lines:
        m = re.match(pat, l)
        if m:
            cur = {"no": int(m.group(1)), "title": m.group(2).strip(), "lines": []}
            sessions.append(cur)
        elif cur is None:
            intro.append(l)
        else:
            cur["lines"].append(l)
    return strip_rules("\n".join(intro)), [
        dict(s, md=strip_rules("\n".join(s["lines"]))) for s in sessions
    ]

# ---------------------------------------------------------------- 일본어 탐지

KANA_KANJI = r"぀-ゟ゠-ヿ㐀-䶿一-鿿豈-﫿々〆ー"
PUNCT = r"、。「-』〜～！？（）・，．：…"
JPCH = f"[{KANA_KANJI}{PUNCT}]"
RUN = re.compile(f"{JPCH}+(?:[ 　]+{JPCH}+)*")
CORE = re.compile(f"[぀-ゟ゠-ヿ㐀-䶿一-鿿豈-﫿々]")
SKIP_TAGS = {"script", "style", "button", "code", "pre", "title"}


KANJI_READ = {}
for _l in open(os.path.join(ROOT, "content", "kanji_readings.tsv"), encoding="utf-8"):
    if "\t" in _l:
        _k, _v = _l.rstrip("\n").split("\t")
        KANJI_READ[_k] = _v
SINGLE_KANJI = re.compile(r"^[㐀-䶿一-鿿豈-﫿]$")
UNCOVERED = set()


def hira2kata(t):
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in t)


def speech_text(s, letter_mode=False):
    """음성 합성용 문자열: 띄어쓰기·물결표·괄호 등을 정리한다."""
    toks = [x.strip("、。.,") for x in re.split(r"[ 　]+", s)]
    toks = [x for x in toks if x]
    if toks and all(SINGLE_KANJI.match(x) for x in toks):
        # 한자 낱자(또는 낱자 나열)는 지정한 읽기로 하나씩 읽는다
        for x in toks:
            if x not in KANJI_READ:
                UNCOVERED.add(x)
        return "、".join(KANJI_READ.get(x, x) for x in toks)
    t = re.sub(r"[ 　]+", "", s)
    t = re.sub(r"[〜～（）「」『』…]", "", t)
    t = t.strip("、・，")
    if t in KANJI_READ:
        t = KANJI_READ[t]
    elif letter_mode and re.fullmatch(r"[ぁ-ゖ]{1,2}", t):
        # 글자 학습 회차(1–12회): は·へ·を 등을 조사가 아니라 글자 소리로 읽는다
        t = hira2kata(t)
    return t


OVERRIDE = {}
try:
    KNOWN_MISSING = set(json.load(open(os.path.join(DIST, "missing.json"))))
except Exception:
    KNOWN_MISSING = set()


def audio_id(t):
    return hashlib.sha1(t.encode("utf-8")).hexdigest()[:12]


def wrap_japanese(soup, bucket, letter_mode=False):
    for node in list(soup.find_all(string=True)):
        if not isinstance(node, NavigableString):
            continue
        if any(p.name in SKIP_TAGS for p in node.parents if p.name):
            continue
        s = str(node)
        if not CORE.search(s):
            continue
        parts, pos = [], 0
        for m in RUN.finditer(s):
            run = m.group(0)
            t = speech_text(run, letter_mode)
            if not CORE.search(t) or len(re.sub(r"[゛゜ー゙゚]", "", t)) == 0:
                continue
            t = OVERRIDE.get(t, t)
            aid = audio_id(t)
            if aid in KNOWN_MISSING:
                continue
            parts.append(html.escape(s[pos:m.start()]))
            bucket[aid] = t
            label = html.escape(f"발음 듣기: {run}")
            parts.append(
                f'<span class="jp" lang="ja">{html.escape(run)}'
                f'\u2060<button class="play" type="button" data-a="{aid}" aria-label="{label}" title="발음 듣기">'
                f'<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 3.5v9l7.5-4.5z"/></svg></button></span>'
            )
            pos = m.end()
        if pos == 0:
            continue
        parts.append(html.escape(s[pos:]))
        frag = BeautifulSoup("".join(parts), "html.parser")
        node.replace_with(frag)


def md_to_html(md, bucket, letter_mode=False):
    h = markdown.markdown(md, extensions=["tables", "sane_lists"])
    soup = BeautifulSoup(h, "html.parser")
    # 정답 문단은 가려 두었다가 눌러서 확인(인출 연습)
    for p in soup.find_all("p"):
        if p.get_text().strip().startswith("정답"):
            p["class"] = p.get("class", []) + ["answer"]
            p["tabindex"] = "0"
            p["title"] = "눌러서 정답 보기"
    # 표는 가로 스크롤 상자에 넣고 연속 재생 버튼을 붙인다
    for tbl in soup.find_all("table"):
        wrap = soup.new_tag("div", attrs={"class": "table-wrap"})
        tbl.wrap(wrap)
    wrap_japanese(soup, bucket, letter_mode)
    for wrap in soup.find_all("div", class_="table-wrap"):
        if len(wrap.find_all("button", class_="play")) >= 2:
            btn = soup.new_tag("button", attrs={"class": "play-all", "type": "button"})
            btn.string = "▶ 표 전체 연속 듣기"
            wrap.insert_before(btn)
    for h3 in soup.find_all("h3"):
        h3["id"] = re.sub(r"[^\w가-힣]+", "-", h3.get_text()).strip("-")
    return str(soup)

# ---------------------------------------------------------------- 음원 생성

VOICE_DIRS = ("f", "m")   # f: 冥鳴ひまり, m: 玄野武宏 (VOICEVOX)


def make_audio(bucket):
    """VOICEVOX로 남녀 음원을 만든다(voicegen.py). 이미 있는 파일은 건너뛴다."""
    os.makedirs(AUDIO, exist_ok=True)
    for f in os.listdir(AUDIO):            # 예전 단일 음성(Open JTalk) 파일 정리
        if f.endswith(".mp3"):
            os.remove(os.path.join(AUDIO, f))
    for v in VOICE_DIRS:
        d = os.path.join(AUDIO, v)
        os.makedirs(d, exist_ok=True)
        for f in os.listdir(d):
            if f.endswith(".mp3") and f[:-4] not in bucket:
                os.remove(os.path.join(d, f))
    bj = os.path.join(ROOT, ".bucket.json")
    json.dump(bucket, open(bj, "w", encoding="utf-8"), ensure_ascii=False)
    subprocess.run([sys.executable, os.path.join(ROOT, "voicegen.py"), bj, AUDIO], check=True)


def has_audio(k):
    return all(os.path.exists(os.path.join(AUDIO, v, k + ".mp3")) for v in VOICE_DIRS)


# ---------------------------------------------------------------- 페이지 틀

def nav_html(phases, current):
    out = ['<nav class="side" id="side" aria-label="교재 목차"><div class="side-inner">',
           f'<a class="side-link{" on" if current=="index" else ""}" href="index.html">홈</a>',
           f'<a class="side-link{" on" if current=="guide" else ""}" href="guide.html">과정 안내·학습 원리</a>']
    for ph in phases:
        if ph["n"] == 2 and KATA:
            k_open = current in ("kt",) or current.startswith("k") and current[1:].isdigit()
            out.append(f'<details class="side-phase"{" open" if k_open else ""}><summary>'
                       f'<span class="pn">보충</span> 가타카나 집중 과정</summary>')
            out.append(f'<a class="side-link sub{" on" if current=="kt" else ""}" href="kt.html">과정 소개</a>')
            for s in KATA:
                key = f"k{s['no']}"
                out.append(f'<a class="side-link sub{" on" if current==key else ""}" href="{key}.html">'
                           f'<span class="no">K{s["no"]}</span>{html.escape(s["title"])}</a>')
            out.append("</details>")
        open_ = any(current == f"s{s['no']:02d}" for s in ph["sessions"]) or current == f"p{ph['n']}"
        out.append(f'<details class="side-phase"{" open" if open_ else ""}><summary>'
                   f'<span class="pn">{ph["n"]}단계</span> {html.escape(ph["name"])}</summary>')
        out.append(f'<a class="side-link sub{" on" if current==f"p{ph["n"]}" else ""}" href="phase{ph["n"]}.html">단계 소개</a>')
        for s in ph["sessions"]:
            key = f"s{s['no']:02d}"
            out.append(f'<a class="side-link sub{" on" if current==key else ""}" data-s="{s["no"]}" href="{key}.html">'
                       f'<span class="no">{s["no"]}</span>{html.escape(s["title"])}</a>')
        out.append("</details>")
    out.append(f'<a class="side-link{" on" if current=="tools" else ""}" href="tools.html">자가 점검·도구·참고문헌</a>')
    out.append(f'<a class="side-link{" on" if current=="about" else ""}" href="about.html">이 사이트에 대해</a>')
    out.append("</div></nav>")
    return "\n".join(out)


def page(title, body, nav, desc=None, extra_head=""):
    desc = desc or SITE_SUB
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}">
<meta property="og:title" content="{html.escape(title)}">
<meta property="og:description" content="{html.escape(desc)}">
<meta name="theme-color" content="#b8322a">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://cdn.jsdelivr.net">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<link rel="stylesheet" href="style.css">
{extra_head}
</head>
<body>
<header class="top">
  <button class="menu" id="menuBtn" type="button" aria-label="목차 열기" aria-controls="side" aria-expanded="false">
    <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 5h14M3 10h14M3 15h14"/></svg></button>
  <a class="brand" href="index.html"><span class="seal" aria-hidden="true">日</span>{SITE_TITLE}</a>
  <div class="voice" role="group" aria-label="목소리">
    <button type="button" data-voice="f">여성</button>
    <button type="button" data-voice="m">남성</button>
  </div>
  <div class="speed" role="group" aria-label="재생 속도">
    <span class="speed-l">속도</span>
    <button type="button" data-rate="0.7">느리게</button>
    <button type="button" data-rate="0.85">조금 느리게</button>
    <button type="button" data-rate="1">보통</button>
  </div>
</header>
<div class="layout">
{nav}
<main class="main" id="main">
{body}
</main>
</div>
<footer class="foot">
  <p>{SITE_TITLE} · 누구나 무료로 공부할 수 있는 독학 교재 · 음성: VOICEVOX:冥鳴ひまり · VOICEVOX:玄野武宏 · <a href="about.html">출처와 라이선스</a></p>
</footer>
<script src="app.js"></script>
</body>
</html>"""

# ---------------------------------------------------------------- 빌드

KATA = []
KATA_INTRO = ""


def build(do_audio=True):
    global KATA_INTRO
    chunks = load_book()
    bucket = {}
    guide, phases, tools = [], [], []
    for c in chunks:
        t = c["title"]
        m = re.match(r"^(\d+)\.", t)
        num = int(m.group(1)) if m else None
        if t.startswith("7-1"):
            KATA_INTRO, ks = split_sessions(c["lines"], r"^### 가타카나 K(\d+) · (.*)$")
            KATA.extend(ks)
            continue
        if num is not None and num <= 6:
            guide.append(c)
        elif num is not None and 7 <= num <= 12:
            intro, sessions = split_sessions(c["lines"])
            meta = PHASES[num - 7]
            phases.append(dict(meta, title=t, intro=intro, sessions=sessions))
        else:
            tools.append(c)

    os.makedirs(DIST, exist_ok=True)
    for f in os.listdir(DIST):
        p = os.path.join(DIST, f)
        if f != "audio" and os.path.isfile(p):
            os.remove(p)
    for f in os.listdir(ASSETS):
        shutil.copy(os.path.join(ASSETS, f), DIST)

    all_sessions = [s for ph in phases for s in ph["sessions"]]
    for ph in phases:
        for s in ph["sessions"]:
            s["phase"] = ph["n"]

    def write(name, content):
        open(os.path.join(DIST, name), "w", encoding="utf-8").write(content)

    # 홈
    cards = []
    for ph in phases:
        first = ph["sessions"][0]["no"]
        cards.append(f"""<a class="phase-card" href="phase{ph['n']}.html">
  <div class="pc-top"><span class="pc-n">{ph['n']}단계</span><span class="pc-w">{ph['weeks']} · {ph['sess']}</span></div>
  <h3>{html.escape(ph['name'])}</h3>
  <p class="pc-f">{html.escape(ph['focus'])}</p>
  <p class="pc-g"><span>통과 기준</span> {html.escape(' · '.join(ph['gate']))}</p>
  <div class="pc-bar" data-from="{first}" data-to="{ph['sessions'][-1]['no']}"><i></i></div>
</a>""")
    if KATA:
        cards.insert(1, f"""<a class="phase-card" href="kt.html">
  <div class="pc-top"><span class="pc-n">보충</span><span class="pc-w">5–8주 병행 · K1–K8</span></div>
  <h3>가타카나 집중 과정</h3>
  <p class="pc-f">외래어 변환 규칙 · 편의점·드럭스토어·메뉴판 상품명 읽기</p>
  <p class="pc-g"><span>통과 기준</span> 처음 보는 상품명 20개 중 16개 읽기</p>
</a>""")
    home = f"""
<section class="hero">
  <p class="eyebrow">주 3회 · 1회 60분 · 26주 · 78회</p>
  <h1>{SITE_TITLE}</h1>
  <p class="lead">6개월 뒤 일본 여행에서 <strong>띄엄띄엄 대화하고</strong>, <strong>표지판·간판·상품을 읽는</strong> 것을 목표로 하는 한국어 화자용 독학 교재입니다.
  간격 반복·인출 연습·교차 학습·섀도잉 같은 학습 과학 원리로 회차를 짰고, 교재 속 <span class="jp-demo">모든 일본어 옆의 재생 버튼</span>으로 발음을 들을 수 있습니다.</p>
  <div class="hero-cta">
    <a class="btn primary" id="resumeBtn" href="s01.html">제1회부터 시작하기</a>
    <a class="btn" href="guide.html">과정 안내 읽기</a>
  </div>
  <p class="progress-line" id="progressLine"></p>
</section>
<section class="how">
  <h2>이렇게 공부합니다</h2>
  <ol class="steps">
    <li><b>① 꺼내기</b> 지난 회차 카드를 가리고 떠올린다</li>
    <li><b>② 입력</b> 오늘의 장면 대화를 듣고 읽는다</li>
    <li><b>③ 형태</b> 꼭 필요한 문법·글자·한자를 익힌다</li>
    <li><b>④ 출력</b> 섀도잉과 역할극으로 직접 말한다</li>
    <li><b>⑤ 퀴즈</b> 답을 가린 채 풀고, 눌러서 정답을 확인한다</li>
  </ol>
  <p class="tip">재생 버튼 <span class="inline-play" aria-hidden="true"><svg viewBox="0 0 16 16"><path d="M5 3.5v9l7.5-4.5z"/></svg></span> 을 누르면 그 일본어를 읽어 줍니다. 위쪽 <b>여성·남성</b> 버튼으로 목소리를 고르고, <b>속도</b>에서 느리게 들을 수 있고, 표 위의 <b>표 전체 연속 듣기</b>로 섀도잉을 할 수 있습니다. 회차를 마치면 아래쪽의 <b>완료</b> 버튼을 눌러 진도를 기록하세요(이 브라우저에만 저장됩니다).</p>
</section>
<section>
  <h2>6단계 로드맵</h2>
  <div class="phase-grid">{''.join(cards)}</div>
</section>"""
    write("index.html", page(f"{SITE_TITLE} — 78회 독학 교재", home, nav_html(phases, "index")))

    # 과정 안내
    gmd = "\n\n".join(f"## {c['title']}\n" + "\n".join(c["lines"]) for c in guide)
    roadmap_tbl = "| 단계 · 기간 | 장면과 핵심 내용 | 통과 기준 |\n| --- | --- | --- |\n" + "\n".join(
        f"| {p['n']}단계 · {p['weeks']} ({p['sess']}) | **{p['name']}** — {p['focus']} | {' · '.join(p['gate'])} |" for p in PHASES)
    gmd = re.sub(r"^.*\[embedded content:.*$", roadmap_tbl, gmd, flags=re.M)
    body = f'<article class="doc"><h1>과정 안내와 학습 원리</h1>{md_to_html(gmd, bucket)}</article>'
    write("guide.html", page(f"과정 안내 — {SITE_TITLE}", body, nav_html(phases, "guide")))

    # 단계 소개
    for ph in phases:
        lis = "".join(f'<li><a href="s{s["no"]:02d}.html" data-s="{s["no"]}"><span class="no">제{s["no"]}회</span> {html.escape(s["title"])}</a></li>' for s in ph["sessions"])
        body = f"""<article class="doc">
<p class="eyebrow">{ph['n']}단계 · {ph['weeks']} · {ph['sess']}</p>
<h1>{html.escape(ph['name'])}</h1>
{md_to_html(ph['intro'], bucket)}
<h2>회차 목록</h2><ol class="sess-list">{lis}</ol>
</article>"""
        write(f"phase{ph['n']}.html", page(f"{ph['n']}단계 {ph['name']} — {SITE_TITLE}", body, nav_html(phases, f"p{ph['n']}")))

    # 가타카나 집중 과정
    if KATA:
        lis = "".join(f'<li><a href="k{s["no"]}.html"><span class="no">K{s["no"]}</span> {html.escape(s["title"])}</a></li>' for s in KATA)
        body = f"""<article class="doc">
<p class="eyebrow">보충 과정 · 2단계(5–8주)와 병행 · K1–K8</p>
<h1>가타카나 집중 과정: 외래어·상품명 읽기</h1>
{md_to_html(KATA_INTRO, bucket)}
<h2>회차 목록</h2><ol class="sess-list">{lis}</ol>
</article>"""
        write("kt.html", page(f"가타카나 집중 과정 — {SITE_TITLE}", body, nav_html(phases, "kt")))
        for i, s in enumerate(KATA):
            prev = KATA[i - 1] if i > 0 else None
            nxt = KATA[i + 1] if i + 1 < len(KATA) else None
            pager = '<nav class="pager" aria-label="회차 이동">'
            pager += (f'<a class="prev" href="k{prev["no"]}.html"><small>이전</small>K{prev["no"]} · {html.escape(prev["title"])}</a>' if prev else '<a class="prev" href="kt.html"><small>이전</small>과정 소개</a>')
            pager += (f'<a class="next" href="k{nxt["no"]}.html"><small>다음</small>K{nxt["no"]} · {html.escape(nxt["title"])}</a>' if nxt else '<a class="next" href="phase2.html"><small>다음</small>2단계로</a>')
            pager += "</nav>"
            body = f"""<article class="doc session">
<p class="eyebrow"><a href="kt.html">보충 · 가타카나 집중 과정</a></p>
<h1><span class="h-no">K{s['no']}</span>{html.escape(s['title'])}</h1>
{md_to_html(s['md'], bucket)}
{pager}
</article>"""
            write(f"k{s['no']}.html", page(f"가타카나 K{s['no']} {s['title']} — {SITE_TITLE}", body, nav_html(phases, f"k{s['no']}")))

    # 회차
    for i, s in enumerate(all_sessions):
        prev = all_sessions[i - 1] if i > 0 else None
        nxt = all_sessions[i + 1] if i + 1 < len(all_sessions) else None
        pager = '<nav class="pager" aria-label="회차 이동">'
        pager += (f'<a class="prev" href="s{prev["no"]:02d}.html"><small>이전</small>제{prev["no"]}회 · {html.escape(prev["title"])}</a>' if prev else '<span></span>')
        pager += (f'<a class="next" href="s{nxt["no"]:02d}.html"><small>다음</small>제{nxt["no"]}회 · {html.escape(nxt["title"])}</a>' if nxt else '<a class="next" href="tools.html"><small>다음</small>자가 점검·도구</a>')
        pager += "</nav>"
        ph = PHASES[s["phase"] - 1]
        body = f"""<article class="doc session" data-session="{s['no']}">
<p class="eyebrow"><a href="phase{s['phase']}.html">{s['phase']}단계 · {html.escape(ph['name'])}</a></p>
<h1><span class="h-no">제{s['no']}회</span>{html.escape(s['title'])}</h1>
{md_to_html(s['md'], bucket, s['no'] <= 12)}
<div class="done-row"><button class="done-btn" type="button" data-done="{s['no']}">이 회차 완료로 표시</button></div>
{pager}
</article>"""
        write(f"s{s['no']:02d}.html", page(f"제{s['no']}회 {s['title']} — {SITE_TITLE}", body, nav_html(phases, f"s{s['no']:02d}")))

    # 도구·참고문헌
    tmd = "\n\n".join(f"## {c['title']}\n" + "\n".join(c["lines"]) for c in tools)
    body = f'<article class="doc refs"><h1>자가 점검·도구·참고문헌</h1>{md_to_html(tmd, bucket)}</article>'
    write("tools.html", page(f"자가 점검·도구·참고문헌 — {SITE_TITLE}", body, nav_html(phases, "tools")))

    about = open(os.path.join(ROOT, "content", "about.md"), encoding="utf-8").read()
    body = f'<article class="doc">{md_to_html(about, bucket)}</article>'
    write("about.html", page(f"이 사이트에 대해 — {SITE_TITLE}", body, nav_html(phases, "about")))

    # 세션 목록(진도 계산용)
    write("sessions.json", json.dumps([{"no": s["no"], "title": s["title"], "phase": s["phase"]} for s in all_sessions], ensure_ascii=False))
    write("404.html", page(f"페이지를 찾을 수 없습니다 — {SITE_TITLE}",
                           '<article class="doc"><h1>페이지를 찾을 수 없습니다</h1><p><a href="index.html">홈으로 돌아가기</a></p></article>',
                           nav_html(phases, "")))

    if UNCOVERED:
        print("읽기 미지정 단독 한자:", " ".join(sorted(UNCOVERED)))
    print(f"페이지 생성 완료: 회차 {len(all_sessions)}개, 일본어 구간 {len(bucket)}개")
    json.dump(bucket, open(os.path.join(ROOT, ".bucket.json"), "w", encoding="utf-8"), ensure_ascii=False)
    if not do_audio:
        return
    make_audio(bucket)
    missing = [k for k in bucket if not has_audio(k)]
    write("missing.json", json.dumps(sorted(KNOWN_MISSING | set(missing))))
    print(f"음원 없는 구간: {len(missing)}개")
    if missing and "--second" not in sys.argv:
        print("음원을 만들 수 없는 구간의 버튼을 빼고 다시 빌드합니다.")
        os.execv(sys.executable, [sys.executable] + sys.argv + ["--second"])


if __name__ == "__main__":
    build(do_audio="--no-audio" not in sys.argv)
