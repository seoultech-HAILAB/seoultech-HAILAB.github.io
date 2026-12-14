#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assets/search-index.json 을 만든다.

    python tools/build_search_index.py

GitHub Pages 는 정적이라 검색 서버가 없다. 페이지에서 제목·항목만 뽑아
브라우저가 훑을 수 있는 평평한 목록으로 저장한다. 홈은 다른 페이지의
내용을 그대로 다시 보여주는 자리라 색인에서 뺀다 (넣으면 결과가 홈 중복으로 덮인다).

글마다 상세 페이지가 생겼으므로, 목록에서 뽑은 항목은 목록이 아니라 그 글로 곧장
연결한다. 상세 페이지의 본문도 앞부분을 함께 담아 제목에 없는 말로도 찾을 수 있게 한다.
"""
import collections
import glob
import html
import io
import json
import os
import posixpath
import re
from lxml import html as lxml_html
from build_list_pages import per_of
from build_patents import load_patents, patent_id

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 데모 상세는 영어 단일이라, 색인용 국문은 데이터 파일에서 가져온다 (아래 데모 분기)
try:
    DEMOS_KO = {x["slug"]: x for x in json.loads(io.open(
        os.path.join(ROOT, "tools", "demos_data.json"), encoding="utf-8").read())["demos"]}
except Exception:
    DEMOS_KO = {}

CONFLICT = re.compile(r"-DESKTOP-[^.]*\.html$", re.I)
skipped_conflict = []

PAGES = {
    "about/index.html": ("Research Area", "About"),
    "about/facility.html": ("Facility", "About"),
    "members/index.html": ("Professor", "Members"),
    "members/researcher.html": ("Researcher", "Members"),
    "members/alumni.html": ("Alumni", "Members"),
    "members/history.html": ("History", "Members"),
    "research/index.html": ("Projects", "Research"),
    "research/videos.html": ("Video", "Research"),
    # research/demos.html 은 넣지 않는다 — 카드의 제목·소개가 그대로 상세(demo-*.html)에
    # 있어, 목록을 색인하면 같은 줄이 두 번 나오고 하나는 목록으로 이어진다. 홈을 뺀 이유와 같다.
    "publications/index.html": ("Publications", "Publications"),
    "board/index.html": ("News", "Board"),
    "board/gallery.html": ("Gallery", "Board"),
    "board/vlog.html": ("V-log", "Board"),
}

# 상세 페이지 묶음 — (파일 패턴, 페이지 이름, 대메뉴)
# 메뉴 이름으로도 페이지를 찾게 하는 항목. 'Publications' 나 '논문' 을 치면 그 쪽이
# 결과에 뜨고 눌러서 이동한다. 본문 줄과 겹치지 않도록 '… 페이지' 로 따로 적는다.
MENU = [
    ("index.html",              "Home",          "Home",         "홈 메인 처음 시작"),
    ("about/index.html",        "Research Area", "About",        "연구분야 연구영역 어바웃 소개"),
    ("about/facility.html",     "Facility",      "About",        "장비 시설 인프라 서버 GPU"),
    ("about/patents.html",      "Patent",        "About",        "특허 지식재산"),
    ("members/index.html",      "Professor",     "Members",      "교수 지도교수 서경원 멤버"),
    ("members/researcher.html", "Researcher",    "Members",      "연구원 구성원 멤버 인원 사람"),
    ("members/alumni.html",     "Alumni",        "Members",      "졸업생 동문 알럼나이"),
    ("members/history.html",    "History",       "Members",      "이력 연혁 히스토리"),
    ("research/index.html",     "Projects",      "Research",     "과제 프로젝트 연구과제 리서치"),
    ("research/videos.html",    "Video",         "Research",     "영상 비디오 동영상"),
    ("research/demos.html",     "Demos",         "Research",     "데모 시연 체험 직접"),
    ("publications/index.html", "Publications",  "Publications", "논문 퍼블리케이션 출판 페이퍼"),
    ("board/index.html",        "News",          "Board",        "소식 뉴스 게시판"),
    ("board/gallery.html",      "Gallery",       "Board",        "갤러리 사진 앨범"),
    ("board/vlog.html",         "V-log",         "Board",        "브이로그 영상 유튜브"),
]

# 글은 종류별 폴더에 있다 (tools/organize_posts.py 가 옮겼다). 폴더 바로 아래만
# 본다 — board/2/ 같은 숫자 폴더는 목록의 쪽 사본이라 색인하면 전부 중복이다.
POSTS = [
    ("board/news/*.html", "News", "Board"),
    ("board/gallery/*.html", "Gallery", "Board"),
    ("board/vlog/*.html", "V-log", "Board"),
    ("research/project/*.html", "Projects", "Research"),
    ("research/video/*.html", "Video", "Research"),
    ("research/demo-*.html", "Demos", "Research"),
]

FIELDS = re.compile(
    r'<h[34][^>]*>(.*?)</h[34]>'
    r'|<span class="gal_tit">(.*?)</span>'
    r'|<span class="subject">(.*?)</span>'
    r'|<span class="vtit">(.*?)</span>'          # 영상 목록 (옛 mvp_tit)
    r'|<figcaption>(.*?)</figcaption>'           # 갤러리 목록
    r'|<li class="lrow"[^>]*>(.*?)</li>', re.S)

# 항목 안에 상세 글 링크가 있으면 목록 대신 그리로 보낸다
# 글은 news/82.html 처럼 폴더 아래 번호로, 데모 상세만 slug 로 (demo-kiosk.html)
DETAIL = re.compile(
    r'href="((?:\.\./)*(?:[a-z]+/)*'
    r'(?:(?:news|gallery|vlog|project|video)/\d+|demo-[a-z0-9-]+)\.html)"')

MAX_BODY_CHUNKS = 3        # 글 하나에서 본문은 앞 세 문단까지만

# 과제 글의 머리말 — '공동연구책임자 / 2026.07.01 ~ ...', '기간: ...', 'Funding: ...',
# 'English Summary:' 처럼 검색어가 될 일이 없는 줄이다. 이것들이 위 세 자리를 먼저
# 차지해 버려서, 정작 과제 설명이 색인에 들어가지 못했다.
SKIP_BODY = re.compile(
    r'^(기간|Funding|English Summary|Period)\s*[::]'
    r'|^\S.{0,40}\s/\s\d{4}\.\d{2}\.\d{2}\s*~')

# 사람 카드는 조각내지 않고 한 줄로 담는다.
#   "Sabin Lee — Netmarble AI Engineer (2026년 졸업)"
# 이름과 소속을 따로 담으면 둘이 같은 사람인지 알 수 없어, '졸업생들 어디 갔나요'
# 같은 질문에 이름만 늘어놓게 된다.
CARD = re.compile(r'<article class="(acard|mcard)"([^>]*)>(.*?)</article>', re.S)


def person_lines(body):
    for m in CARD.finditer(body):
        kind, attrs, c = m.group(1), m.group(2), m.group(3)
        def pick(pat):
            g = re.search(pat, c, re.S)
            return clean(g.group(1)) if g else ""
        name = pick(r"<h4>(.*?)</h4>")
        if not name:
            continue
        if kind == "acard":
            year, now = pick(r'<p class="ayear">(.*?)</p>'), pick(r'<p class="anow">(.*?)</p>')
            diss = pick(r'<p class="diss">(.*?)</p>')
            # 졸업생 카드에만 data-year 가 붙는다. 없으면 방문 교수다.
            grad = "data-year" in attrs
            bits = [name, "— 석사 졸업생" if grad else "— 방문 교수 (졸업생 아님)"]
            if now:
                bits.append(", " + now)
            if year and grad:
                bits.append("(%s년 졸업)" % year)
            yield " ".join(bits).replace(" ,", ",")
            if diss:
                yield "%s %s" % (name, diss)
        else:
            role, mint = pick(r'<p class="mrole">(.*?)</p>'), pick(r'<p class="mint">(.*?)</p>')
            bits = [name]
            if role:
                bits.append("— " + role)
            if mint:
                bits.append("· " + mint)
            yield " ".join(bits)

def publication_records(source, aliases):
    with open(os.path.join(ROOT, "tools", "fwci_data.json"), encoding="utf-8") as f:
        doi_by_title = {w["title"]: w["doi"] for w in json.load(f)["works"] if w.get("doi")}
    (listing,) = lxml_html.fromstring(source).xpath('//ol[@class="publist"]')
    per_page = per_of('<ol class="publist">')
    for pos, row in enumerate(listing.findall("li")):
        title = row.find(".//h4").text_content()
        authors = row.find('.//p[@class="authors"]').text_content()
        page = pos // per_page + 1
        path = "publications/index.html" if page == 1 else f"publications/{page}/index.html"
        terms = [authors, row.find('.//p[@class="venue"]').text_content(), row.get("data-year")]
        terms.extend(row.xpath('.//p[@class="pub_m"]/span/text()'))
        terms.extend(alias for name, names in aliases.items() if name in authors for alias in names)
        if title in doi_by_title:
            terms.append("https://doi.org/" + doi_by_title[title])
        if row.get("data-title-ko"):
            terms.append(row.get("data-title-ko"))
        yield {"t": title, "p": path + "#" + row.attrib["id"], "s": "Publications",
               "pt": "Publications", "a": " ".join(terms)}


def load_aliases():
    """영문 이름에 한글 표기를 붙여 준다. '박보겸' 으로 쳐도 'Bogyeom Park' 이 걸리게 하는 표.
    부분 일치라 '보겸' 만 쳐도 찾는다. tools/name_aliases.json 에서 관리한다."""
    p = os.path.join(ROOT, "tools", "name_aliases.json")
    if not os.path.exists(p):
        return {}
    raw = json.loads(io.open(p, encoding="utf-8").read())
    return {k: v for k, v in raw.items() if not k.startswith("_") and v}


def clean(t):
    t = re.sub(r'<[^>]+>', ' ', t)
    return re.sub(r'\s+', ' ', html.unescape(t)).strip()


def norm(t):
    """중복 판정용 열쇠. 목록 행과 상세 제목이 "[Ongoing] " 같은 머리표 하나 차이로
    둘 다 살아남아 같은 글이 검색에 두 번 나왔다 — 머리표를 뗀 것으로 견준다."""
    return re.sub(r'^\[[^\]]+\]\s*', '', t)


def rec_for(text, path, section, page_title, aliases):
    r = {"t": text, "p": path, "s": section, "pt": page_title}
    extra = [a for name, al in aliases.items() if name in text for a in al]
    if extra:
        r["a"] = " ".join(extra)
    return r


def main():
    aliases = load_aliases()
    recs, seen_global = [], set()
    for mpath, label, msection, malias in MENU:
        recs.append({"t": label + " 페이지", "p": mpath, "s": msection,
                     "pt": label, "a": malias})

    recs.extend([
        {"t": "Join Us", "p": "about/join.html", "s": "About", "pt": "Join Us",
         "a": "recruitment recruiting admissions how to apply application openings "
              "join the lab join our lab graduate students undergraduate researchers"},
        {"t": "모집 안내", "p": "about/join.ko.html", "s": "About", "pt": "모집 안내",
         "a": "모집안내 연구실 지원 대학원 지원 연구실 모집 대학원생 모집 학부연구생 모집 입학 지원 방법"},
    ])
    # 목록과 동일한 정렬과 쪽 크기를 사용해 검색 결과에서 해당 행으로 바로 이동한다.
    per_page = per_of('<ol class="patlist">')
    for pos, p in enumerate(load_patents()):
        page = pos // per_page + 1
        path = "about/patents.html" if page == 1 else f"about/patents/{page}/index.html"
        titles = list(dict.fromkeys(t for t in (p["title"], p.get("title_en")) if t))
        terms = []
        for key, label in (("filed_no", "출원번호"), ("reg_no", "등록번호")):
            if p.get(key):
                n = p[key]
                terms.extend((f"{label} {n}", n.replace("-", "")))
        if p.get("reg_no"):
            terms.append(f'제{p["reg_no"]}호')
        recs.append({"t": " · ".join(titles), "p": path + "#" + patent_id(p),
                     "s": "About", "pt": "Patent", "a": " ".join(terms)})

    # 1) 고정 페이지 — 목록 항목은 상세 글로 연결
    for path, (title, section) in PAGES.items():
        full = os.path.join(ROOT, path)
        if not os.path.exists(full):
            print("  건너뜀 (없음):", path)
            continue
        src = io.open(full, encoding="utf-8").read()
        m = re.search(r'<div class="sub_body">(.*?)</div>\s*</div>', src, re.S)
        body = m.group(1) if m else src
        folder = path.rsplit("/", 1)[0]
        bare = set()
        if path.startswith("publications/"):
            for record in publication_records(src, aliases):
                bare.add(record["t"])
                recs.append(record)
        for line in person_lines(body):
            # 이름만 남은 조각을 걸러내려면 이름 부분만 떼야 한다.
            # 줄 모양은 '이름 — 역할 · 관심분야' 인데 역할이나 관심분야가 없을 수도 있다.
            bare.add(re.split(r' [—·] | Dissertation ', line)[0].strip())
            if 4 <= len(line) <= 240 and (norm(line), path) not in seen_global:
                seen_global.add((norm(line), path))
                recs.append(rec_for(line, path, section, title, aliases))

        for f in FIELDS.finditer(body):
            raw = next(g for g in f.groups() if g is not None)
            # 목록 행의 날짜(<time>)는 떼고 담는다. 두면 같은 글이 색인에 두 번 생긴다 —
            # 목록에서 온 "2026.03.31 HAI Lab 2026 Recruitment…" 와 상세에서 온
            # "HAI Lab 2026 Recruitment…" 는 글자가 달라 중복 걸러내기를 통과했다.
            # 글 번호(.lno)와 갈래 태그(.ntag)도 같은 이유로 뗀다 — 남겨 두면
            # 검색 결과가 "73 Paper Dana You Publishes…" 처럼 읽힌다.
            raw = re.sub(r'<time[^>]*>.*?</time>', '', raw, flags=re.S)
            raw = re.sub(r'<span class="(?:lno|ntag[^"]*)">.*?</span>', '',
                         raw, flags=re.S)
            # 제목 속 강조(<em class="nkey">)는 껍데기만 벗긴다. clean() 은 태그를
            # 공백으로 바꾸므로 그대로 두면 "( SSCI, Q1 )" 처럼 괄호에 공백이 끼어,
            # 상세 글 제목과 글자가 달라져 같은 글이 색인에 두 번 남는다.
            raw = re.sub(r'</?em[^>]*>', '', raw)
            t = clean(raw)
            if len(t) < 4 or len(t) > 240:
                continue
            if t in bare:
                continue      # 위에서 소속까지 붙여 이미 담은 사람이다
            d = DETAIL.search(raw)
            # 링크는 목록 기준 상대 경로다 (news/82.html) — 루트 기준으로 편다
            target = posixpath.normpath(posixpath.join(folder, d.group(1))) if d else path
            key = (norm(t), target)
            if key in seen_global:
                continue
            seen_global.add(key)
            recs.append(rec_for(t, target, section, title, aliases))

    # 2) 상세 글 — 제목과 본문 앞부분
    for pattern, title, section in POSTS:
        for full in sorted(glob.glob(os.path.join(ROOT, pattern))):
            # OneDrive 가 만든 충돌 사본(news-12-DESKTOP-이름.html)이 섞이면
            # 서버에 없는 쪽으로 가는 항목이 수백 개 생긴다.
            if CONFLICT.search(os.path.basename(full)):
                skipped_conflict.append(os.path.basename(full))
                continue
            path = os.path.relpath(full, ROOT).replace("\\", "/")
            src = io.open(full, encoding="utf-8").read()
            h = re.search(r'<h3 class="(?:post_tit|demo_title)">(.*?)</h3>', src, re.S)
            if h:
                t = clean(h.group(1))
                if 4 <= len(t) <= 240 and (norm(t), path) not in seen_global:
                    seen_global.add((norm(t), path))
                    recs.append(rec_for(t, path, section, title, aliases))
            b = re.search(r'<div class="post_body">(.*?)\n\s*</div>', src, re.S)
            if not b:
                # 데모 상세다 (post_body 가 없다). 페이지는 영어 단일이라 본문을 긁으면
                # 영문만 담기고 한국어 검색("키오스크")이 데모를 못 찾는다.
                # demos_data.json 에 색인 전용으로 남긴 국문(title_ko·lead_ko·know[].ko)을
                # 그대로 담는다 — 영문 제목 행은 위 h3 추출이 이미 담았다.
                # 본문용 20자 하한과 3조각 상한을 태우지 않는 것은 국문 제목(짧다)과
                # know 넉 줄(내용이다)을 다 남기기 위해서다.
                slug = os.path.basename(path)[len("demo-"):-len(".html")]
                entry = DEMOS_KO.get(slug, {})
                for c in ([entry.get("title_ko", ""), entry.get("lead_ko", "")]
                          + [k.get("ko", "") for k in entry.get("know", [])]):
                    t = clean(c)[:240]
                    if len(t) >= 4 and (norm(t), path) not in seen_global:
                        seen_global.add((norm(t), path))
                        recs.append(rec_for(t, path, section, title, aliases))
                continue
            chunks = re.findall(r'<p>(.*?)</p>', b.group(1), re.S)
            if not chunks:
                continue
            # 상세 제목 — 본문 첫 문단이 "제목 (English Title…)" 로 제목을 통째로
            # 되풀이하는 글이 많다. 제목을 떼고 영문 등 나머지만 담는다.
            tit0 = norm(clean(h.group(1))) if h else ""
            n = 0
            for p in chunks:
                t = clean(p)
                if tit0 and norm(t).startswith(tit0):
                    t = norm(t)[len(tit0):].strip(" ()–—-·")
                if len(t) < 20 or SKIP_BODY.search(t):
                    continue
                t = t[:240]
                if (norm(t), path) in seen_global:
                    continue
                seen_global.add((norm(t), path))
                recs.append(rec_for(t, path, section, title, aliases))
                n += 1
                if n >= MAX_BODY_CHUNKS:
                    break

    out = os.path.join(ROOT, "assets", "search-index.json")
    io.open(out, "w", encoding="utf-8", newline="\n").write(
        json.dumps(recs, ensure_ascii=False, separators=(",", ":")))
    print("색인 %d건 -> assets/search-index.json (%d KB)"
          % (len(recs), os.path.getsize(out) // 1024))
    for s, n in collections.Counter(r["s"] for r in recs).most_common():
        print("  %4d  %s" % (n, s))
    tagged = sum(1 for r in recs if "a" in r)
    print("  별칭 붙은 항목 %d건 (이름 %d개 등록)" % (tagged, len(aliases)))
    # 글은 폴더 아래 번호(news/82.html), 데모 상세는 slug — 둘 다 '상세'로 센다
    lists = sum(1 for r in recs
                if not re.search(r"(?:/\d+|-[a-z][a-z0-9-]*)\.html$", r["p"]))
    print("  상세 글로 연결 %d건 / 목록으로 연결 %d건" % (len(recs) - lists, lists))


if __name__ == "__main__":
    main()
