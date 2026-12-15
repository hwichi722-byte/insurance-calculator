"""보험사 제안서 PDF에서 담보·가입금액·보험료를 뽑아내는 파서.

여러 보험사(KB라이프, KB손해보험, 메리츠화재, 신한라이프 등)의 제안서 양식이
서로 달라도 같은 규칙으로 읽히도록 만들었다.

읽는 순서
1) 페이지마다 글줄을 뽑아 '가입금액 칸'을 기준점(row anchor)으로 삼는다.
2) 기준점 앞줄에서 담보명을, 뒷줄에서 보험료와 보험기간을 모은다.
3) 한 문서에 '요약 담보표'와 '상세 보장내용'이 같이 있으면 요약표 구간만 쓴다.
4) 담보명을 표준 담보(암 진단비, 유사암, 뇌혈관 …)로 묶어 가입금액·보험료를 남긴다.
"""

import re

# ---------------------------------------------------------------- 숫자 해석

_KO_UNITS = {"억": 10000, "천만": 1000, "백만": 100, "십만": 10, "만": 1,
             "천": 1000, "백": 100, "십": 10}
_AMT_ALLOWED = set("0123456789,억천백십만원")


def _clean_cell(t):
    return re.sub(r"\s+", "", t or "")


def _ko_to_man(s):
    s = _clean_cell(s).replace("원", "").replace(",", "")
    total, found = 0, False
    for m in re.finditer(r"(\d+)(억|천만|백만|십만|만|천|백|십)?", s):
        n = int(m.group(1))
        u = m.group(2) or ""
        total += n * _KO_UNITS.get(u, 1)
        found = True
    return total if found else None


def as_amount(text):
    """'3천만원', '1백50만원', '10,000만원' -> 만원 단위 정수. 아니면 None."""
    c = _clean_cell(text)
    if not c or not re.search(r"\d", c):
        return None
    if not re.search(r"[억만]", c):
        return None
    if any(ch not in _AMT_ALLOWED for ch in c):
        return None
    if re.search(r"만\d", c):            # 17만7,793원 같은 '원' 단위 금액
        return None
    v = _ko_to_man(c)
    if not v or v <= 0 or v > 100000:
        return None
    return v


def as_plain_man(text):
    """'(단위: 만원)' 표에서 '3,000'처럼 단위 없이 적힌 가입금액."""
    c = _clean_cell(text)
    m = re.fullmatch(r"(\d{1,3}(?:,\d{3})+|\d+)", c)
    if not m:
        return None
    v = int(m.group(1).replace(",", ""))
    if v >= 100 and v % 100 == 0 and v <= 100000:
        return v
    return None


def as_premium(text):
    """'43,080원', '13,350 원0', '2,344' -> 원 단위 정수. 아니면 None."""
    c = _clean_cell(text)
    if "원" in c:
        c = c.split("원")[0]
    m = re.fullmatch(r"(\d{1,3}(?:,\d{3})+|\d+)", c)
    if not m:
        return None
    n = int(m.group(1).replace(",", ""))
    if 1 <= n <= 3000000:
        return n
    return None


# ---------------------------------------------------------------- 줄 분류

_TERM_RE = re.compile(
    r"(\d+\s*년\s*만기|\d+\s*세\s*만기|\d+\s*년\s*갱신|종신|"
    r"\d+\s*년\s*/\s*\d+\s*년|\d+\s*년\s*/\s*\d+\s*세|"
    r"\d+\s*세|전기납|\d+\s*년납|최대\s*\d+\s*세|갱신종료)"
)

_BOILER = [
    r"^본\s*자료는", r"^실제\s*설계", r"^모집인", r"^발행일시", r"^설계번호",
    r"^청약번호", r"^본\s*상품설명서는", r"^고객콜센터", r"^www\.", r"^page\s*:",
    r"^출력일", r"^산출기준일", r"^준법감시인", r"^상품제안서", r"^계약사항",
    r"^보험료사항", r"^가입담보리스트|^가입담보및", r"^\[피보험자", r"^보험기간\s*중",
    r"^※", r"^【", r"^고객님을\s*위한", r"^설$", r"^[0-9/]{1,6}$", r"^[0-9]{6,}$",
    r"^RQ26", r"^장기\s*2", r"^영업담당자", r"^이\s*설명서는", r"^본\s*보험",
    r"^보험의\s*종류$", r"^보험가입금액$", r"^보험기간$", r"^납입기간$",
    r"^초회보험료$", r"^보장명$", r"^보장명및", r"^가입금액$", r"^보험료",
    r"^가입담보$", r"^납입\|", r"^납기", r"^담보사항$", r"^구분$", r"^내용$",
    r"^상품명$", r"^보험형태$", r"^보험종목$", r"^보험계약관계자$",
    r"^주민등록번호$", r"^성별$", r"^가입나이$", r"^납입주기$", r"^소\s*속$",
    r"^컨설턴트$", r"^휴대전화$", r"^전화번호$", r"^계약자$", r"^피보험자$",
    r"^가계약번호$", r"^상품제안서_", r"^계약\s*내용$", r"^주계약$", r"^특약$",
    r"^제도성$", r"^기본계약$", r"^선택계약$", r"^합\s*계$", r"^보장보험료",
    r"^1회", r"^2회", r"^할인", r"^적립", r"^예상", r"^납입형태", r"^이\s*보험",
    r"^·", r"^[-–]", r"^[①②③④⑤]",
    r"^KB\s*3\.N", r"^신한\(간편가입\)", r"^\(무\)\s*메리츠", r"^\(무\)\s*백년친구", r"^무배당우리WON",
    r"상품설명서로", r"참고자료입니다", r"^제작\s*상품지원팀", r"^e-클린",
    r"^불완전판매율", r"^고객상담시", r"^사전안내", r"^금융상품판매",
    r"^위험보장내용", r"^보험료\s*및", r"^해약환급금$", r"^보험료감액청구",
    r"^고지의무", r"^보험료\s*납입연체", r"^보험수익자", r"^청약철회",
    r"^위법계약", r"^예금자보호", r"^보험금\s*지급\s*제한", r"^발행정보",
    r"^김\s*남\s*철", r"^고객님", r"^본\s*상품", r"^특약\(주계약\)명",
]
_BOILER_RE = [re.compile(p) for p in _BOILER]

_NAME_HINT = re.compile(
    r"진단|수술|입원|장해|사망|보장|치료|일당|골절|화상|암|배상|간병|실손|"
    r"요양|치매|중증|질병|상해|후유|수술비|진단비|면제|지원|상급종합|종합병원|1인실|특실|2,3인실"
)

# 담보명에서 뜻이 없는 괄호·접두어
_NOISE = [
    r"\(간편\s*3\.5\.5\)", r"\(간편\)", r"\(간편가입\)", r"\(통합간편가입\)",
    r"\(통합간편심사형\)", r"\[삭감없음용\]", r"\(갱신형\)", r"\(비갱신형\)",
    r"\(무배당[^)]*\)?", r"\(해약\s*환급금\s*미지급형[^)]*\)?",
    r"\(계\s*약자적립액\s*미지급형[^)]*\)?", r"\(납입면제\s*형[^)]*\)?",
    r"\((?:3|2)\.10\.5\s*간편심사형\)", r"\(2\.0\)", r"\(3\.5\.5\)",
    r"특약", r"^갱신형\s*", r"^비갱신형\s*",
]
_NOISE_RE = [re.compile(p) for p in _NOISE]

_HEADER_LABELS = [
    "보험의종류", "보험가입금액", "보험기간", "납입기간", "초회보험료",
    "보장명", "가입금액", "보험료(원)", "보험료비중(%)", "납입|보험기간",
    "가입담보", "납기/만기", "상품명", "대표지급금액", "보험료",
    "특약(주계약)명및보험금지급사유", "보장명및보장내용",
    "가입담보및보장내용", "담보사항", "보장보험료",
]


def _is_boiler(t):
    return any(r.search(t) for r in _BOILER_RE)


def _is_term_line(t):
    c = _clean_cell(t)
    # 순수 납입기간('20년', '10년납') 단독 줄 허용
    if re.fullmatch(r"\d+\s*년납?", c):
        return True
    if len(c) > 34 or not _TERM_RE.search(c):
        return False
    if re.search(r"진단|수술|입원|장해|사망|보장|치료|일당|골절|화상|암", c):
        return False
    return True


def _looks_like_name(t):
    c = _clean_cell(t)
    if len(c) < 2 or len(t) > 90:
        return False
    if not re.search(r"[가-힣]", c):
        return False
    if _is_boiler(t):
        return False
    if re.search(r"(다\.|지급함|경우|합니다)", t):
        return False
    return True


def _tighten_parens(s):
    """줄바꿈 때문에 괄호 안에 끼어든 공백을 붙인다. (해약환급 금 → 해약환급금)"""
    out, depth = [], 0
    for ch in s:
        if ch == "(":
            depth += 1
            out.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            out.append(ch)
        elif ch == " " and depth > 0:
            continue
        else:
            out.append(ch)
    return "".join(out)


def clean_name(t):
    s = re.sub(r"\s+", " ", t or "").strip()
    s = _tighten_parens(s)
    s = re.sub(r"^\[?\d+(?:-\d+)?\]?[\.\)]?\s*", "", s)
    for _ in range(3):
        before = s
        for r in _NOISE_RE:
            s = r.sub(" ", s)
        s = re.sub(r"\s+", " ", s).strip()
        if s == before:
            break
    s = re.sub(r"(^|\s)특$", "", s)
    s = s.replace("  ", " ")
    return re.sub(r"\s+", " ", s).strip(" ,-·:;")


# ---------------------------------------------------------------- 행 추출

def _page_rows(ptext, pno, plain_man=False):
    rows = []
    lines = [re.sub(r"\s+", " ", ln.strip())
             for ln in ptext.splitlines() if ln.strip()]
    amt_of = as_plain_man if plain_man else as_amount
    i, n = 0, len(lines)
    while i < n:
        amt = amt_of(lines[i])
        if amt is None:
            i += 1
            continue
        prem, terms = None, []
        j = i + 1
        while j < n and j <= i + 8:
            ln = lines[j]
            if amt_of(ln) is not None:
                j += 1
                continue
            # 현대해상 등: '424 20년납20년만기갱신(최대100세)'처럼 보험료+기간이 한 줄에 붙은 경우
            m_pt = re.match(r"^(\d{1,3}(?:,\d{3})+|\d+)\s+(.+)$", ln)
            if m_pt and prem is None:
                p_cand = as_premium(m_pt.group(1))
                t_cand = m_pt.group(2)
                if p_cand is not None and _is_term_line(t_cand):
                    prem = p_cand
                    terms.append(t_cand)
                    j += 1
                    break
            if _is_term_line(ln):
                terms.append(ln)
                j += 1
                continue
            p = as_premium(ln)
            if p is not None and prem is None:
                prem = p
                j += 1
                continue
            if prem is not None and terms:
                break
            if prem is not None:
                j += 1
                if j - i > 5:
                    break
                continue
            break
        cand, k = [], i - 1
        while k >= 0 and len(cand) < 6 and (i - k) <= 7:
            ln = lines[k]
            if amt_of(ln) is not None or as_premium(ln) is not None:
                break
            if ln == "미지급":
                k -= 1
                continue
            cand.append(ln)
            k -= 1
        cand.reverse()
        name_lines = [ln for ln in cand if _looks_like_name(ln)]
        start = 0
        for idx, ln in enumerate(name_lines):
            if _NAME_HINT.search(ln):
                start = idx
                break
        name = clean_name(" ".join(name_lines[start:]))
        rows.append(dict(page=pno + 1, name=name, amount=amt, premium=prem,
                         term=" ".join(terms)))
        i = max(j, i + 1)
    return rows


def _header_key(ptext):
    lines = {re.sub(r"\s+", "", ln) for ln in ptext.splitlines() if ln.strip()}
    return tuple(sorted(h for h in _HEADER_LABELS if h in lines))


def _row_ok(r):
    return bool(r["premium"]) and bool(r["name"]) and 2 <= len(r["name"]) <= 75 \
        and bool(_NAME_HINT.search(r["name"]))


def _same_header(a, b):
    if not a or not b:
        return True
    inter = len(set(a) & set(b))
    union = len(set(a) | set(b))
    return union > 0 and inter / union >= 0.5


def _sections(page_rows, page_texts):
    """머리글 모양이 같은 페이지끼리 한 구간으로 묶는다."""
    sections, cur, prev_key = [], [], None
    for rows, ptext in zip(page_rows, page_texts):
        key = _header_key(ptext) or prev_key
        if cur and not _same_header(key, prev_key):
            sections.append(cur)
            cur = []
        cur.extend(rows)
        prev_key = key
    if cur:
        sections.append(cur)
    return sections


def _split_and_pick(pages, plain_man=False):
    page_rows = [_page_rows(p, idx, plain_man) for idx, p in enumerate(pages)]
    sections = _sections(page_rows, pages)
    if not sections:
        return []
    scored = [(sum(1 for r in s if _row_ok(r)), len(s), s) for s in sections]
    chosen = None
    for good, total, s in scored:          # 요약 담보표가 보통 앞쪽에 먼저 나온다
        if good >= 8:
            chosen = s
            break
    if chosen is None:
        chosen = max(scored, key=lambda x: (x[0], x[1]))[2]
    out, seen = [], set()
    for r in chosen:
        if not r["premium"] or not r["name"]:
            continue
        key = (re.sub(r"\s+", "", r["name"]), r["amount"])
        if key in seen:
            continue
        seen.add(key)
        r["i"] = len(out)
        out.append(r)
    return out


def extract_rows(pages):
    rows = _split_and_pick(pages)
    if len(rows) < 3:
        alt = _split_and_pick(pages, plain_man=True)
        if len(alt) > len(rows):
            rows = alt
    return rows


# ---------------------------------------------------------------- 보험사 / 갱신 구분

_INSURERS = [
    ("KB라이프", [r"KB\s*라이프", r"KB라이프생명", r"딱좋은"]),
    ("KB손해보험", [r"KB\s*손해보험", r"KB손보", r"kbinsure", r"슬기로운\s*간편건강보험"]),
    ("메리츠화재", [r"메리츠", r"meritz"]),
    ("신한라이프", [r"신한\s*라이프", r"신한\(간편가입\)"]),
    ("삼성화재", [r"삼성화재"]),
    ("현대해상", [r"현대해상"]),
    ("DB손해보험", [r"DB\s*손해보험", r"DB손보", r"db손해", r"idbins", r"프로미라이프"]),
    ("한화손해보험", [r"한화손해보험"]),
    ("롯데손해보험", [r"롯데손해보험"]),
    ("흥국화재", [r"흥국화재"]),
    ("NH농협손해보험", [r"NH\s*농협손해보험", r"농협손해보험"]),
    ("삼성생명", [r"삼성생명"]),
    ("한화생명", [r"한화생명"]),
    ("교보생명", [r"교보생명"]),
    ("라이나생명", [r"라이나생명"]),
    ("동양생명", [r"동양생명"]),
    ("AIA생명", [r"AIA\s*생명"]),
    ("미래에셋생명", [r"미래에셋생명"]),
    ("DB생명", [r"DB생명", r"idblife"]),
    ("KDB생명", [r"KDB생명"]),
    ("ABL생명", [r"ABL생명"]),
    ("흥국생명", [r"흥국생명"]),
    ("동부화재", [r"동부화재"]),
]


def detect_insurer(filename, head_text, full_text):
    for name, pats in _INSURERS:
        for p in pats:
            if re.search(p, filename):
                return name
    for name, pats in _INSURERS:
        for p in pats:
            if re.search(p, head_text):
                return name
    for name, pats in _INSURERS:
        for p in pats:
            if re.search(p, full_text):
                return name
    base = re.sub(r"[\d_\-.]+", " ", filename).split("김")[0].strip()
    return (base or filename)[:24]


def row_plan_type(term, name="", default="비갱신"):
    """연만기·납입=만기는 갱신, 세만기·종신·납입 후 보장유지는 비갱신."""
    t = _clean_cell(term) or _clean_cell(name)
    if "종신" in t:
        return "비갱신"
    m = re.search(r"(\d+)\s*년\s*/\s*(\d+)\s*(년|세)", t)
    if m:
        return "비갱신" if m.group(3) == "세" else "갱신"
    if re.search(r"\d+\s*세\s*만기", t):
        return "비갱신"
    if re.search(r"\d+\s*년\s*(갱신|만기)", t):
        return "갱신"
    if "세만기" in t:
        return "비갱신"
    if "연만기" in t:
        return "갱신"
    return default


def normalize_term(term, name=""):
    t = _clean_cell(term) or _clean_cell(name)
    m = re.search(r"(\d+)\s*년\s*/\s*(\d+)\s*(년|세)", t)
    if m:
        pay, mat, unit = m.group(1), m.group(2), m.group(3)
        return f"{pay}년납 {mat}년만기" if unit == "년" else f"{pay}년납 {mat}세만기"
    pay = re.search(r"(\d+)\s*년납", t)
    if pay:
        pay = f"{pay.group(1)}년납"
    elif "전기납" in t:
        pay = "전기납"
    else:
        pay = ""
    if "종신" in t:
        return f"{pay} 종신".strip()
    mat = re.search(r"(\d+)\s*(세|년)\s*만기", t)
    if mat:
        return f"{pay} {mat.group(1)}{mat.group(2)}만기".strip()
    gen = re.search(r"(\d+)\s*년\s*갱신", t)
    if gen:
        return f"{pay} {gen.group(1)}년만기(갱신)".strip()
    return (term or "").strip()[:40]


def detect_plan(rows, title_zone, filename):
    head = title_zone or ""
    if re.search(r"연만기", head):
        plan = "갱신"
    elif re.search(r"세만기", head):
        plan = "비갱신"
    elif "비갱신" in head:
        plan = "비갱신"
    elif "갱신" in head:
        plan = "갱신"
    else:
        plan = None
    if plan is None and rows and (rows[0]["term"] or "").strip():
        cand = row_plan_type(rows[0]["term"], rows[0]["name"], "")
        if cand in ("갱신", "비갱신"):
            plan = cand
    if plan is None and rows:
        yes = sum(1 for r in rows if row_plan_type(r["term"], r["name"], "") == "갱신")
        plan = "갱신" if yes * 2 >= len(rows) else "비갱신"
    if plan is None:
        if "비갱신" in filename:
            plan = "비갱신"
        elif "갱신" in filename:
            plan = "갱신"
    plan = plan or "비갱신"
    label = normalize_term(rows[0]["term"], rows[0]["name"]) if rows else plan
    return plan, (label or plan)


# ---------------------------------------------------------------- 표준 담보 묶음

def _pre(name):
    """비교용 이름: '유사암제외'는 일반암이라는 뜻이라 지운다."""
    n = re.sub(r"\s+", "", name or "")
    return n.replace("유사암제외", "").replace("소액암제외", "")


# 1·2로 나뉜 담보(예: 뇌혈관질환Ⅰ+Ⅱ, 심혈관질환1+2, 심장질환(특정Ⅰ)+(특정Ⅱ))는
# 어차피 함께 가입해야 하므로 가입금액과 보험료를 합쳐 하나로 본다.
_SPLIT_TOPIC = re.compile(r"뇌혈관|뇌졸중|뇌출혈|심혈관|심장|허혈|심근경색|뇌")
_SPLIT_MARKS = [
    re.compile(r"특정\s*(Ⅰ|Ⅱ|1|2)"),
    re.compile(r"\(\s*제?\s*([12])\s*\)"),
    re.compile(r"제\s*([12])\s*(?=차|종|부|편)"),
    re.compile(r"(Ⅰ|Ⅱ)(?=진단|보장|치료|수술|$|[^가-힣])"),
    re.compile(r"(?<=[가-힣])\s*([12])(?=진단|보장|치료|수술|$)"),
]
_ROMAN = {"Ⅰ": "1", "Ⅱ": "2", "I": "1", "II": "2"}


def split_variant(name):
    """(1·2 구분을 지운 기본 이름, '1' 또는 '2') 를 돌려준다. 해당 없으면 (None, None)."""
    raw = name or ""
    n = _pre(raw)
    if not _SPLIT_TOPIC.search(n):
        return None, None
    for pat in _SPLIT_MARKS:
        m = pat.search(n)
        if not m:
            continue
        token = m.group(1)
        variant = _ROMAN.get(token, token)
        if variant not in ("1", "2"):
            continue
        base = (n[:m.start()] + n[m.end():])
        base = re.sub(r"\(\s*\)", "", base)
        return base, variant
    return None, None


def base_label(base):
    """합산 묶음에 붙일 이름: 괄호·기호를 정리해 읽기 쉽게."""
    s = re.sub(r"\(\)", "", base or "")
    s = re.sub(r"\s+", " ", s).strip()
    return s or "담보"


def merge_split_pairs(rows):
    """1·2 두 갈래가 모두 있으면 한 줄로 합치고, 없으면 그대로 둔다."""
    groups = {}
    for r in rows:
        base, variant = split_variant(r["name"])
        if not base:
            continue
        groups.setdefault(base, {}).setdefault(variant, []).append(r)

    drop, add = set(), []
    for base, by_var in groups.items():
        if "1" not in by_var or "2" not in by_var:
            continue
        members = by_var["1"][:1] + by_var["2"][:1]
        amount = sum(m["amount"] for m in members)
        premium = sum(m["premium"] for m in members)
        add.append(dict(
            page=members[0]["page"],
            name=f"{base_label(base)} (1·2합산)",
            amount=amount,
            premium=premium,
            term=members[0]["term"] or members[1]["term"],
            split=True,
            parts=len(members),
            src=" + ".join(m["name"] for m in members),
            note=f"1·2 합산 ({members[0]['amount']:,}만 + {members[1]['amount']:,}만)",
        ))
        for m in members:
            drop.add(m["i"])

    if not add:
        return rows
    out = [r for r in rows if r["i"] not in drop] + add
    for idx, r in enumerate(out):
        r["i"] = idx
    return out


COVERAGE_RULES = [
    dict(name="일반사망",
         inc=[r"사망보험금", r"사망", r"주계약\(사망"],
         exc=[r"상해사망|재해사망|질병사망|교통사망|후유|장해|유족|배상|법률|납입면제|보험료납입"],
         prefer="amount_desc"),
    dict(name="상해,재해사망",
         inc=[r"상해사망", r"일반상해사망", r"재해사망"],
         exc=[r"질병사망|후유|장해|유족|배상|법률|납입면제|보험료납입"],
         prefer="amount_desc"),
    dict(name="질병사망",
         inc=[r"질병사망"],
         exc=[r"상해사망|재해사망|후유|장해|유족|배상|법률|납입면제|보험료납입"],
         prefer="amount_desc"),
    dict(name="상해후유장해(3%이상)",
         inc=[r"상해.*후유장해", r"일반상해.*후유장해", r"재해장해", r"재해후유장해"],
         exc=[r"80%|50%|사망|수술|진단|납입면제|질병"],
         prefer="short"),
    dict(name="질병후유장해(3%이상)",
         inc=[r"질병.*후유장해", r"질병장해"],
         exc=[r"80%|50%|사망|수술|진단|납입면제"],
         prefer="short"),
    dict(name="암 진단비",
         inc=[r"암진단", r"일반암", r"암 진단", r"암\(\)진단"],
         exc=[r"유사암|소액암|전이|특정암|고액암|고액치료비|부위암|위암|폐암|간암|대장암|"
              r"갑상선|전립선|유방|방광|신장|췌장|식도|담도|뇌|림프|백혈병|골수|"
              r"피부|흑색종|중피|부신|내분비|비뇨|생식|구강|입술|혀|편도|침샘|"
              r"남녀특정|주요치료|통합치료|중점치료|직접치료|항암약물|항암방사선|약물치료|방사선치료|"
              r"치료비\]|치료비\)|치료비\b|수술|입원|로봇|다빈치"],
         agg=[r"통합암진단비"],
         prefer="short"),
    dict(name="유사암 진단비",
         inc=[r"유사암", r"소액암"],
         exc=[r"전이|치료|수술|입원|주요치료|통합암"],
         prefer="amount_desc"),
    dict(name="뇌혈관질환 진단비",
         inc=[r"뇌혈관질환진단", r"뇌혈관.*진단비", r"뇌혈관질환.*진단"],
         exc=[r"수술|주요치료|통합치료|혈전|후유|허혈"],
         prefer="short"),
    dict(name="심혈관(허혈성심장) 진단비",
         inc=[r"1·2합산", r"허혈성심장.*진단", r"허혈심장.*진단", r"심혈관질환.*진단"],
         alias=[r"심장질환\(특정Ⅰ\).*진단", r"특정심장질환Ⅰ"],
         exc=[r"뇌혈관|뇌졸중|뇌출혈|수술|주요치료|통합치료|혈전"],
         bonus=[r"1·2합산"],
         prefer="amount_desc"),
    dict(name="질병수술비",
         inc=[r"질병수술", r"질병.*수술비"],
         exc=[r"1~5종|1-5종|116대|130대|32대|특정|상급|암|뇌|심장|관혈|백내장|"
              r"다빈도|치핵|충수|유방|편도|후각|관절"],
         prefer="short"),
    dict(name="상해수술비",
         inc=[r"상해수술", r"재해수술"],
         exc=[r"1~5종|1-5종|중대한|흉터|골절|신인공|급여|화상"],
         prefer="short"),
    dict(name="골절진단비",
         inc=[r"골절진단", r"재해골절진단", r"골절.*진단비"],
         exc=[r"수술|치아파절제외|5대골절|부목"],
         prefer="short"),
    dict(name="깁스치료비",
         inc=[r"깁스치료", r"깁스.*치료비"],
         exc=[r"부목치료비"],
         prefer="short"),
    dict(name="질병입원일당",
         inc=[r"질병입원", r"질병.*입원일당"],
         exc=[r"간병|간호|상급|종합병원|1인실|특실|2,3인실|2·3인실|2~3인실|2-3인실|30일한도|181일|61일|중환자"],
         prefer="short"),
    dict(name="상해입원일당",
         inc=[r"상해입원", r"일반상해입원", r"재해입원"],
         exc=[r"간병|간호|상급|종합병원|1인실|특실|2,3인실|2·3인실|2~3인실|2-3인실|30일한도|181일|61일|중환자"],
         prefer="short"),
    dict(name="입원일당",
         inc=[r"입원"],
         exc=[r"질병|상해|재해|간병|간호|상급|종합병원|1인실|특실|2,3인실|2·3인실|2~3인실|2-3인실|30일한도|181일|61일|"
              r"중환자|요양|일당.*제외|보험료"],
         prefer="short"),
    dict(name="종합병원질병1인실입원일당",
         inc=[r"종합병원.*1인실.*질병", r"종합병원.*질병.*1인실"],
         exc=[r"상급|2,3인실|2·3인실|2~3인실|2-3인실"],
         prefer="short"),
    dict(name="종합병원상해1인실입원일당",
         inc=[r"종합병원.*1인실.*상해", r"종합병원.*상해.*1인실"],
         exc=[r"상급|2,3인실|2·3인실|2~3인실|2-3인실"],
         prefer="short"),
    dict(name="표적항암약물허가치료",
         inc=[r"표적항암약물허가"],
         exc=[r"비급여"],
         prefer="short"),
    dict(name="항암방사선치료",
         inc=[r"항암.*방사선치료", r"항암방사선"],
         exc=[r"세기조절|양성자|중입자|표적|전이|약물|로봇|생식|전립선|음경|고환"],
         prefer="short"),
    dict(name="항암약물치료",
         inc=[r"항암약물치료", r"항암방사선약물치료"],
         exc=[r"표적|카티|CAR|전이|호르몬|비급여"],
         prefer="short"),
]


def _match_rule(rule, nm):
    how = None
    if any(re.search(p, nm) for p in rule["inc"]):
        how = "inc"
    elif rule.get("alias") and any(re.search(p, nm) for p in rule["alias"]):
        how = "alias"
    if not how:
        return None
    if any(re.search(p, nm) for p in (rule.get("exc") or [])):
        return None
    return how


def _choose(rule, cands):
    bonus = rule.get("bonus") or []

    def bonus_score(r):
        if not bonus:
            return 0
        return 0 if any(re.search(b, _pre(r["name"])) for b in bonus) else 1

    if rule.get("prefer") == "amount_desc":
        cands.sort(key=lambda r: (bonus_score(r), -r["amount"], len(r["name"])))
    else:
        cands.sort(key=lambda r: (bonus_score(r), len(r["name"]), -r["amount"]))
    return cands[0]


def _agg_note(n, amount):
    return f"{amount:,}만원 × {n}개 담보 합산" if n > 1 else ""


def _extract_class_surgery(rows, used, got):
    """1~5종 수술비를 손보사(질병/상해)와 생보사(질병·재해 통합)로 분리해 집계한다."""
    by_cat = {"질병": {}, "상해": {}, "통합": {}}
    matched_ids = []
    for r in rows:
        if r["i"] in used:
            continue
        nm = _pre(r["name"])
        if "수술" not in nm or not re.search(r"1[~-]5종|종수술", nm):
            continue
        cleaned = re.sub(r"1[~-]5종", "", nm)
        m_cls = re.search(r"([1-5])종", cleaned)
        if not m_cls:
            continue
        cls_num = int(m_cls.group(1))
        if "질병" in nm and "상해" not in nm and "재해" not in nm:
            cat = "질병"
        elif ("상해" in nm or "재해" in nm) and "질병" not in nm:
            cat = "상해"
        else:
            cat = "통합"
        prev = by_cat[cat].get(cls_num)
        if prev is None or (r["amount"] or 0) > (prev["amount"] or 0):
            by_cat[cat][cls_num] = r
        matched_ids.append(r["i"])

    # 1) 생명보험사 전용: 질병·재해 구분 없는 통합 종수술비
    if by_cat["통합"]:
        pool_map = by_cat["통합"]
        items = [pool_map[k] for k in sorted(pool_map.keys())]
        sum_prem = sum(it["premium"] or 0 for it in items)
        min_k = min(pool_map.keys())
        max_k = max(pool_map.keys())
        min_amt = pool_map[min_k]["amount"] or 0
        max_amt = pool_map[max_k]["amount"] or 0
        cname = "종수술비(질병·재해) 1~5종"
        got[cname] = dict(
            name=cname,
            amount=max_amt,
            display_amount="최대1,000만",
            premium=sum_prem,
            term=items[0]["term"],
            page=items[0]["page"],
            parts=len(items),
            note=f"1~5종 최종 합산보험료 {sum_prem:,}원",
            src=items[0]["name"],
        )

    # 2) 손해보험사 전용: 질병 1~5종 / 상해 1~5종
    for target, label in (("질병", "질병 1~5종 수술비"), ("상해", "상해 1~5종 수술비")):
        if not by_cat[target]:
            continue
        pool_map = by_cat[target]
        items = [pool_map[k] for k in sorted(pool_map.keys())]
        sum_prem = sum(it["premium"] or 0 for it in items)
        min_k = min(pool_map.keys())
        max_k = max(pool_map.keys())
        min_amt = pool_map[min_k]["amount"] or 0
        max_amt = pool_map[max_k]["amount"] or 0
        cname = label
        got[cname] = dict(
            name=cname,
            amount=max_amt,
            display_amount=f"최대{max_amt}만",
            premium=sum_prem,
            term=items[0]["term"],
            page=items[0]["page"],
            parts=len(items),
            note=f"1~5종 최종 합산보험료 {sum_prem:,}원",
            src=items[0]["name"],
        )
    used.update(matched_ids)


def _extract_liability(rows, used, got):
    """일상생활배상책임(일배책): 특약이 여러 개로 나뉘어 있어도 가입금액은 1억 고정, 보험료는 최종 합산."""
    liab_rows = []
    for r in rows:
        if r["i"] in used:
            continue
        nm = _pre(r["name"])
        if re.search(r"일상생활.*배상책임|가족일상.*배상책임|일배책|일상배상", nm):
            liab_rows.append(r)
    if not liab_rows:
        return
    sum_prem = sum(r["premium"] or 0 for r in liab_rows)
    got["일배책(일상생활배상책임)"] = dict(
        name="일배책(일상생활배상책임)",
        amount=10000,  # 1억원 고정
        display_amount="1억원",
        premium=sum_prem,
        term=liab_rows[0]["term"],
        page=liab_rows[0]["page"],
        parts=len(liab_rows),
        note=f"{len(liab_rows)}개 특약 보험료 합산 ({sum_prem:,}원)" if len(liab_rows) > 1 else "1억원 한도",
        src=liab_rows[0]["name"],
    )
    used.update(r["i"] for r in liab_rows)


def map_coverages(rows):
    used, got = set(), {}
    _extract_class_surgery(rows, used, got)
    _extract_liability(rows, used, got)
    for rule in COVERAGE_RULES:
        pool = [r for r in rows if r["i"] not in used]
        agg = rule.get("agg")
        agg_rows = []
        if agg:
            agg_rows = [r for r in pool if any(re.search(p, _pre(r["name"])) for p in agg)]
            if len({r["amount"] for r in agg_rows}) > 1:
                top = max(r["amount"] for r in agg_rows)
                agg_rows = [r for r in agg_rows if r["amount"] == top]
        if len(agg_rows) >= 2:
            prem = sum(r["premium"] for r in agg_rows)
            got[rule["name"]] = dict(name=rule["name"], amount=agg_rows[0]["amount"],
                                     premium=prem, term=agg_rows[0]["term"],
                                     page=agg_rows[0]["page"], parts=len(agg_rows),
                                     note=_agg_note(len(agg_rows), agg_rows[0]["amount"]),
                                     src=agg_rows[0]["name"])
            used.update(r["i"] for r in agg_rows)
            continue
        strong, weak = [], []
        for r in pool:
            how = _match_rule(rule, _pre(r["name"]))
            if not how:
                continue
            (strong if how == "inc" else weak).append(r)
        cands = strong or weak
        if cands:
            best = _choose(rule, list(cands))
            got[rule["name"]] = dict(name=rule["name"], amount=best["amount"],
                                     premium=best["premium"], term=best["term"],
                                     page=best["page"], parts=best.get("parts", 1),
                                     note=best.get("note", ""),
                                     src=best.get("src", best["name"]))
            used.add(best["i"])
            continue
        if agg_rows:
            r = _choose(rule, list(agg_rows))
            got[rule["name"]] = dict(name=rule["name"], amount=r["amount"],
                                     premium=r["premium"], term=r["term"],
                                     page=r["page"], parts=1, note="",
                                     src=r["name"])
            used.add(r["i"])
    extras = [r for r in rows if r["i"] not in used and r["premium"] >= 30]
    extras.sort(key=lambda r: -r["premium"])
    return got, extras


# ---------------------------------------------------------------- 질병코드

_NEURO = ["I60", "I61", "I62", "I63", "I64", "I65", "I66", "I67", "I68", "I69"]
_HEART = ["I20", "I21", "I22", "I23", "I24", "I25"]


def detect_codes(rows):
    names = " ".join(_pre(r["name"]) for r in rows)
    yes = set()
    if re.search(r"뇌혈관", names):
        yes.update(_NEURO)
    if re.search(r"뇌졸중|뇌출혈", names):
        yes.update(["I60", "I61", "I62", "I63", "I65", "I66"])
    if re.search(r"허혈성심장|허혈심장|심장질환\(특정Ⅰ\)", names):
        yes.update(_HEART)
    if re.search(r"급성심근경색|심근경색|심장질환\(특정Ⅱ\)", names):
        yes.update(["I21", "I22", "I23"])
    codes = {c: ("yes" if c in yes else "no") for c in _NEURO + _HEART}
    codes["I30~I50"] = "no"
    return codes


# ---------------------------------------------------------------- 문서 파싱

def _find_total_premium(full_text):
    pats = [
        r"보장보험료\s*합계\s*([\d,]{3,})",
        r"보험료\s*합계\s*([\d,]{3,})\s*원",
        r"합\s*계\s*월?\s*([\d,]{3,})\s*원",
        r"보험료\s*[:：]\s*([\d,]{3,})\s*원",
        r"월납\s*([\d,]{3,})\s*원",
        r"1회\s*보험료\s*([\d,]{3,})\s*원",
        r"할인후초회보험료\s*([\d,]{3,})\s*원",
    ]
    for p in pats:
        m = re.search(p, full_text)
        if m:
            v = int(m.group(1).replace(",", ""))
            if 100 <= v <= 5000000:
                return v
    return 0


def detect_underwriting(pages):
    """건강체 vs 간편심사(3.5.5 / 3.10.5 / 3.1.5 / 3.1.5.5 등) 판별."""
    zone = "\n".join(pages[:8]) if pages else ""
    # 세액공제(13.2% 등) 백분율 숫자 제거 후 매칭
    cleaned_zone = re.sub(r"\d+\.\d+\s*%", "", zone)

    # 1) 명시적 3.X.X.X 또는 3.X.X 또는 3.X 간편 플랜
    m_dot = re.search(r"(?:간편[^\n]{0,25}?|)(3\.(?:10|[0-9])\.(?:[0-9]{1,2})(?:\.[0-9]+)?|3\.[1-9](?!\d))", cleaned_zone)
    if m_dot and ("간편" in cleaned_zone[max(0, m_dot.start()-30):m_dot.end()+15] or "." in m_dot.group(1)):
        if re.search(r"간편|고지|심사", cleaned_zone[max(0, m_dot.start()-35):m_dot.end()+20]):
            return f"간편 {m_dot.group(1)}"

    # 2) 붙어 있는 3자리 숫자 플랜: 315간편심사, 315 간편심사형, 간편심사(355)형 등
    m_num_pre = re.search(r"(3[1-5][05])\s*간편", cleaned_zone)
    if m_num_pre:
        d = m_num_pre.group(1)
        return f"간편 {d[0]}.{d[1]}.{d[2]}"
    m_num_post = re.search(r"간편[^\n]{0,20}?(3[1-5][05])", cleaned_zone)
    if m_num_post:
        d = m_num_post.group(1)
        return f"간편 {d[0]}.{d[1]}.{d[2]}"

    # 3) 일반 간편 키워드만 있는 경우
    if re.search(r"간편심사|간편가입|통합간편|유병자", cleaned_zone):
        return "간편심사"
    return "건강체"


def parse_proposal(pages, filename=""):
    full_text = "\n".join(pages)
    title_zone = "\n".join(pages[0].splitlines()[:18]) if pages else ""
    head_text = "\n".join(pages[:2])

    rows = extract_rows(pages)
    rows = merge_split_pairs(rows)
    if rows and not _NAME_HINT.search(rows[0]["name"]):
        # 첫 줄은 주계약(상품명)인 경우가 많고, 지급사유가 사망이면 사망보험금이다.
        if re.search(r"사망보험금|사망하였을\s*때|사망한\s*경우", full_text[:60000]):
            rows[0]["name"] = "주계약(사망보험금)"

    insurer = detect_insurer(filename, head_text, full_text)
    plan, term_label = detect_plan(rows, title_zone, filename)
    underwriting = detect_underwriting(pages)
    mapped, extras = map_coverages(rows)

    has_reduction = bool(re.search(r"1년\s*미만[^)]{0,40}?50\s*%", full_text)) or \
        bool(re.search(r"감액", full_text))
    coverages = {}
    for name, r in mapped.items():
        is_cancer = "암" in name
        waiting = 90 if (is_cancer and "90일" in full_text) else 0
        red_m = 12 if has_reduction else 0
        coverages[name] = {
            "amount": int(r["amount"]),
            "premium": int(r["premium"]),
            "waitingDays": waiting,
            "reductionMonths": red_m,
            "reductionPct": 50 if red_m else 100,
            "planType": row_plan_type(r.get("term", ""), r.get("name", ""), plan),
            "note": r.get("note", ""),
            "parts": r.get("parts", 1),
            "sourceName": r.get("src") or r.get("name", ""),
        }

    notes = []
    if not rows:
        notes.append("표 구조를 읽지 못했습니다. 이 양식의 PDF를 하나 보내주시면 규칙을 추가하겠습니다.")
    return {
        "insurer_name": insurer,
        "underwriting_type": underwriting,
        "plan_type": plan,
        "term_label": term_label,
        "coverages": coverages,
        "codes": detect_codes(rows),
        "row_count": len(rows),
        "matched_count": len(mapped),
        "total_premium": _find_total_premium(full_text),
        "extras": [{"name": r["name"][:60], "amount": r["amount"],
                    "premium": r["premium"]} for r in extras[:20]],
        "extra_count": len(extras),
        "notes": notes,
    }
