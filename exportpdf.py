"""제안서 비교표를 A4 가로 PDF로 그려 주는 모듈.

- A4 가로(842×595pt) 고정
- 비갱신 1장, 갱신 1장 (각각 1페이지 안에 꽉 차게)
- 세로 한 열(컬럼)은 항상 동일한 보험사
- 열(보험사) 정렬 순서: "암 진단비" 단가가 가장 저렴한 1위 보험사부터 2위, 3위, 4위… 순으로 왼쪽부터 배치
- 각 담보 행에서는 각 보험사의 금액/보험료 옆에 해당 담보의 순위(1위~4위)를 명확히 표시
- 질병 1~5종 수술비(합산) 및 5종 수술비(최대) 포함
"""

import io
import os
import re

import pymupdf

PAGE_W, PAGE_H = 842, 595          # A4 landscape (pt)
MARGIN = 24
MAX_BYTES = 180000                 # 미니앱 백엔드 응답 한도(192KB) 아래로

INK = (0.06, 0.09, 0.16)
INK_SOFT = (0.30, 0.35, 0.42)
MUTED = (0.55, 0.60, 0.67)
ACCENT = (0.06, 0.47, 0.43)
LINE = (0.83, 0.86, 0.90)
HEAD_BG = (0.95, 0.97, 0.98)
FIRST_BG = (1.0, 0.94, 0.25)
FIRST_TAG = (0.70, 0.22, 0.0)
WHITE = (1, 1, 1)
REN = (0.68, 0.32, 0.09)
REN_SOFT = (0.99, 0.95, 0.86)
NON = (0.10, 0.30, 0.55)
NON_SOFT = (0.93, 0.96, 1.0)

_HERE = os.path.dirname(os.path.abspath(__file__))
FONT_PAIRS = [
    (os.path.join(_HERE, "fonts", "NotoSansKR-Regular.ttf"),
     os.path.join(_HERE, "fonts", "NotoSansKR-Bold.ttf")),
    ("/workspace/assets/fonts/proposal-calculator/NotoSansKR-Regular.ttf",
     "/workspace/assets/fonts/proposal-calculator/NotoSansKR-Bold.ttf"),
    ("/workspace/fonts/NotoSansKR-var.ttf",
     "/workspace/fonts/NotoSansKR-var.ttf"),
]


def fmt_man(v):
    try:
        return f"{int(round(float(v))):,}"
    except (TypeError, ValueError):
        return "0"


def fmt_won(v):
    try:
        return f"{int(round(float(v))):,}원"
    except (TypeError, ValueError):
        return "0원"


def _pick_pair():
    for reg, bold in FONT_PAIRS:
        if os.path.exists(reg) and os.path.exists(bold):
            return reg, bold
    return None, None


def _subset(path, chars):
    try:
        from fontTools import subset as ftsubset
    except Exception:
        return None
    try:
        opts = ftsubset.Options()
        opts.set(layout_features=[], notdef_outline=True, recalc_bounds=True,
                 glyph_names=False, drop_tables=[])
        font = ftsubset.load_font(path, opts)
        sub = ftsubset.Subsetter(options=opts)
        sub.populate(text="".join(sorted(chars)))
        sub.subset(font)
        buf = io.BytesIO()
        font.save(buf)
        return buf.getvalue()
    except Exception:
        return None


def _font_bytes(chars):
    reg, bold = _pick_pair()
    if not reg:
        return None
    r = _subset(reg, chars)
    b = _subset(bold, chars)
    if not r:
        return None
    return {"regular": r, "bold": b or r}


PRIORITY_ORDER = [
    "암 진단비",
    "유사암 진단비",
    "뇌혈관질환 진단비",
    "심혈관(허혈성심장) 진단비",
    "상해수술비",
    "질병수술비",
    "종수술비(질병·재해) 1~5종",
    "상해 1~5종 수술비",
    "질병 1~5종 수술비",
    "상해입원일당",
    "질병입원일당",
    "입원일당",
    "상해후유장해(3%이상)",
    "질병후유장해(3%이상)",
    "일반사망",
    "상해,재해사망",
    "질병사망",
    "표적항암약물허가치료",
    "항암방사선치료",
    "항암약물치료",
    "골절진단비",
    "깁스치료비",
    "일배책(일상생활배상책임)",
]


def _sort_coverages(coverages):
    order_map = {name: idx for idx, name in enumerate(PRIORITY_ORDER)}
    return sorted(coverages, key=lambda c: (order_map.get(c.get("name", ""), 999), c.get("name", "")))


def _cov_unit_base(cname, default_base):
    nm = cname or ""
    if "입원일당" in nm:
        return 1, "1만당"
    if any(k in nm for k in ("질병수술", "상해수술", "골절진단", "깁스치료")):
        return 10, "10만당"
    return default_base, f"{fmt_man(default_base)}만당"


def _norm_plan_type(ins):
    pt = ins.get("planType") or ins.get("type") or ""
    if pt in ("갱신", "비갱신"):
        return pt
    name = ins.get("name") or ""
    if "비갱신" in name:
        return "비갱신"
    if "갱신" in name:
        return "갱신"
    return "비갱신"


class Sheet:
    def __init__(self, fonts=None):
        self.doc = pymupdf.open()
        self.fonts = fonts
        if fonts:
            self.reg_name, self.bold_name = "R", "B"
            self.reg = pymupdf.Font(fontbuffer=fonts["regular"])
            self.bold = pymupdf.Font(fontbuffer=fonts["bold"])
        else:
            self.reg_name = self.bold_name = "korea"
            self.reg = pymupdf.Font("korea")
            self.bold = self.reg
        self.chars = set()
        self.page = None
        self.page_no = 0
        self.y = 0
        self._new_page()

    def _new_page(self):
        self.page = self.doc.new_page(width=PAGE_W, height=PAGE_H)
        self.page_no += 1
        if self.fonts:
            self.page.insert_font(fontname="R", fontbuffer=self.fonts["regular"])
            self.page.insert_font(fontname="B", fontbuffer=self.fonts["bold"])
        self.y = MARGIN

    def _w(self, s, size, bold=False):
        f = self.bold if bold else self.reg
        try:
            return f.text_length(s, size)
        except Exception:
            return len(s) * size * 0.55

    def text(self, x, y, s, size=9, color=INK, align="left", maxw=None, bold=False):
        s = "" if s is None else str(s)
        self.chars.update(s)
        if maxw is not None:
            s = self._fit(s, size, maxw, bold)
        w = self._w(s, size, bold)
        if align == "right":
            x = x + (maxw or 0) - w
        elif align == "center":
            x = x + ((maxw or 0) - w) / 2
        self.page.insert_text((x, y), s, fontname=(self.bold_name if bold else self.reg_name),
                              fontsize=size, color=color)
        return w

    def _fit(self, s, size, maxw, bold):
        if maxw <= 4:
            return ""
        if self._w(s, size, bold) <= maxw:
            return s
        cut = s
        while cut and self._w(cut + "…", size, bold) > maxw:
            cut = cut[:-1]
        return (cut + "…") if cut else ""

    def hline(self, x0, x1, y, color=LINE, width=0.6):
        self.page.draw_line((x0, y), (x1, y), color=color, width=width)

    def box(self, x, y, w, h, fill=None, stroke=LINE, width=0.5):
        rect = pymupdf.Rect(x, y, x + w, y + h)
        if fill is not None:
            self.page.draw_rect(rect, color=None, fill=fill, width=0)
        if stroke is not None:
            self.page.draw_rect(rect, color=stroke, fill=None, width=width)

    def pill(self, x, y, label, fill, color):
        w = self._w(label, 7.5, True) + 10
        self.box(x, y - 7.5, w, 11, fill=fill, stroke=None)
        self.text(x + 5, y + 0.5, label, size=7.5, color=color, bold=True)
        return w

    def header(self, title, subtitle):
        self.text(MARGIN, self.y + 13, title, size=14, bold=True)
        w = self._w(title, 14, True)
        self.text(MARGIN + w + 12, self.y + 13, subtitle, size=8.2, color=INK_SOFT)
        self.y += 19
        self.hline(MARGIN, PAGE_W - MARGIN, self.y, color=ACCENT, width=1.1)
        self.y += 7

    def group_page(self, pt, sorted_insurers, active_covs, cov_ranks, base, today):
        full_w = PAGE_W - 2 * MARGIN
        n = len(sorted_insurers)

        # 1) 상단 그룹 헤더
        fill, col = (REN_SOFT, REN) if pt == "갱신" else (NON_SOFT, NON)
        self.pill(MARGIN, self.y + 8, pt, fill, col)
        self.text(MARGIN + 42, self.y + 8.5,
                  f"{pt} 비교표 ({n}개사 · [암 진단비] 단가 저렴한 순 정렬)",
                  size=10.5, bold=True)
        if today:
            self.text(PAGE_W - MARGIN - 80, self.y + 8.5, today, size=8, color=MUTED,
                      align="right", maxw=80)
        self.y += 15

        # 2) 보험사 카드 요약 스트립 (암진단비 순위 배지 표시)
        per_row = min(n, 8)
        card_w = full_w / per_row
        card_h = 27
        for idx, ins in enumerate(sorted_insurers):
            r = idx // per_row
            c = idx % per_row
            if c == 0 and idx > 0:
                self.y += card_h
            cx = MARGIN + c * card_w
            bg = FIRST_BG if idx == 0 else HEAD_BG
            self.box(cx, self.y, card_w, card_h, fill=bg)
            # 암진단비 기준 순위 표시
            rank_txt = f"암단가 {idx + 1}위"
            self.pill(cx + 4, self.y + 9, rank_txt,
                      fill=(ACCENT if idx == 0 else LINE),
                      color=(WHITE if idx == 0 else INK))
            self.text(cx + 52, self.y + 9.5, ins.get("name", ""), size=8.0,
                      maxw=card_w - 56, bold=True)
            tp = ins.get("totalPremium") or ins.get("total")
            tl = ins.get("termLabel") or ""
            sub = f"합계 {fmt_won(tp) if tp else '-'} · {tl}".strip(" ·")
            self.text(cx + 5, self.y + 21, sub, size=6.8, color=INK_SOFT,
                      maxw=card_w - 10)
        self.y += card_h + 6

        if not active_covs:
            return

        # 3) 한 페이지 안에 무조건 맞추도록 행 높이 자동 계산
        avail_h = (PAGE_H - MARGIN - 12) - self.y - 38
        cnt = max(1, len(active_covs))
        row_h = max(11.8, min(21.5, avail_h / cnt))
        head_h = 17
        note_h = 20
        name_w = 145 if n <= 6 else (125 if n <= 10 else 105)
        col_w = (full_w - name_w) / n

        f_title = 7.3 if row_h >= 17 else 6.7
        f_sub = 6.4 if row_h >= 17 else 5.8
        f_name = 7.4 if row_h >= 17 else 6.8

        # 비고란 (심사유형 / 할증 / 부담보) - 보험사 바로 위
        self.box(MARGIN, self.y, full_w, note_h, fill=(0.98, 0.98, 0.99))
        self.text(MARGIN + 5, self.y + 13.0, "비고 (심사·부담보)", size=7.0, color=INK_SOFT, bold=True)
        for i, ins in enumerate(sorted_insurers):
            cx = MARGIN + name_w + col_w * i
            self.page.draw_line((cx, self.y), (cx, self.y + note_h), color=LINE, width=0.5)
            uw = ins.get("underwritingType") or ins.get("underwriting_type") or "-"
            is_simp = "간편" in uw
            uw_color = REN if is_simp else NON
            if "+" in uw and len(uw) > 16:
                p1, p2 = uw.split("+", 1)
                self.text(cx + 4, self.y + 8.5, p1.strip() + " +", size=6.6,
                          color=uw_color, align="center", maxw=col_w - 8, bold=True)
                self.text(cx + 4, self.y + 16.8, p2.strip(), size=6.3,
                          color=INK, align="center", maxw=col_w - 8, bold=True)
            else:
                self.text(cx + 4, self.y + 13.0, uw, size=7.0,
                          color=uw_color, align="center", maxw=col_w - 8, bold=True)
        self.y += note_h

        # 헤더 그리기 (각 열은 고정된 보험사)
        self.box(MARGIN, self.y, full_w, head_h, fill=HEAD_BG)
        self.text(MARGIN + 5, self.y + 11.5, "담보명", size=7.8, color=INK_SOFT, bold=True)
        for i, ins in enumerate(sorted_insurers):
            cx = MARGIN + name_w + col_w * i
            self.page.draw_line((cx, self.y), (cx, self.y + head_h), color=LINE, width=0.5)
            self.text(cx + 4, self.y + 11.5, ins.get("name", ""), size=7.8,
                      color=(ACCENT if i == 0 else INK_SOFT),
                      align="center", maxw=col_w - 8, bold=True)
        self.y += head_h

        # 각 담보 행 그리기 (세로 열 = 같은 보험사)
        for cov in active_covs:
            cname = cov.get("name", "")
            vals = cov.get("values") or {}
            ranks_map = cov_ranks.get(cname, {})

            self.box(MARGIN, self.y, full_w, row_h, fill=WHITE)
            self.text(MARGIN + 5, self.y + row_h * 0.68, cname,
                      size=f_name, maxw=name_w - 8, bold=True)

            for i, ins in enumerate(sorted_insurers):
                cx = MARGIN + name_w + col_w * i
                v = vals.get(ins.get("id")) or {}
                amt, prem = v.get("amount") or 0, v.get("premium") or 0
                rnk_info = ranks_map.get(ins.get("id"))

                # 1위인 셀은 확 튀는 선명한 노란색 배경
                is_first = bool(rnk_info and rnk_info.get("rank") == 1)
                if is_first:
                    self.box(cx, self.y, col_w, row_h, fill=FIRST_BG, stroke=None)
                self.page.draw_line((cx, self.y), (cx, self.y + row_h), color=LINE, width=0.5)

                if amt > 0 and prem > 0:
                    u_base, u_label = _cov_unit_base(cname, base)
                    unit = prem / amt * u_base
                    # 가입금액 문자열
                    disp_amt = v.get("display_amount") or f"{fmt_man(amt)}만"
                    rank_str = f"[{rnk_info['rank']}위]" if rnk_info else ""
                    self.text(cx + 4, self.y + row_h * 0.40, disp_amt,
                              size=(f_title + 0.4 if is_first else f_title), color=INK, bold=True)
                    if rank_str:
                        self.text(cx + col_w - 4, self.y + row_h * 0.40, rank_str,
                                  size=(f_title + 0.4 if is_first else f_title),
                                  color=(FIRST_TAG if is_first else INK_SOFT),
                                  align="right", bold=is_first)
                    # 2줄: 월 보험료 (단위당 단가) - 1위는 굵고 진하게
                    line2 = f"{fmt_won(prem)} ({u_label} {fmt_won(unit)})"
                    self.text(cx + 4, self.y + row_h * 0.82, line2,
                              size=f_sub, color=(INK if is_first else INK_SOFT),
                              maxw=col_w - 6, bold=is_first)
                else:
                    self.text(cx + 4, self.y + row_h * 0.64, "미가입",
                              size=f_sub, color=MUTED, align="center", maxw=col_w - 8)

            self.y += row_h

    def finish(self, note):
        total = self.page_no
        for i, page in enumerate(self.doc):
            page.insert_text((MARGIN, PAGE_H - 10), note, fontname=self.reg_name,
                             fontsize=6.8, color=MUTED)
            page.insert_text((PAGE_W - MARGIN - 30, PAGE_H - 10), f"{i + 1} / {total}",
                             fontname="korea", fontsize=6.8, color=MUTED)
        for page in self.doc:
            try:
                page.clean_contents(sanitize=False)
            except Exception:
                pass
        return self.doc.tobytes(deflate=True, garbage=4)


def _calc_ranks(insurers, coverages, base):
    """담보별로 각 보험사의 단가 순위를 계산해 반환한다."""
    cov_ranks = {}
    for cov in coverages:
        cname = cov.get("name", "")
        u_base, _ = _cov_unit_base(cname, base)
        vals = cov.get("values") or {}
        entries = []
        for ins in insurers:
            v = vals.get(ins.get("id")) or {}
            amt, prem = v.get("amount") or 0, v.get("premium") or 0
            if amt > 0 and prem > 0:
                entries.append((prem / amt * u_base, ins.get("id")))
        entries.sort(key=lambda x: x[0])
        ranks_map = {}
        for r_idx, (unit, ins_id) in enumerate(entries):
            ranks_map[ins_id] = {"rank": r_idx + 1, "unit": unit}
        cov_ranks[cname] = ranks_map
    return cov_ranks


def _sort_insurers_by_cancer(insurers, coverages, base):
    """암 진단비 단가가 저렴한 순서(1위~4위)로 보험사 목록을 정렬한다."""
    cancer_cov = next((c for c in coverages if c.get("name") in ("암 진단비", "일반암 진단비")), None)
    if not cancer_cov:
        cancer_cov = next((c for c in coverages if "암" in c.get("name", "") and "진단" in c.get("name", "")), None)

    vals = (cancer_cov.get("values") or {}) if cancer_cov else {}

    def sort_key(ins):
        v = vals.get(ins.get("id")) or {}
        amt, prem = v.get("amount") or 0, v.get("premium") or 0
        if amt > 0 and prem > 0:
            return (0, prem / amt * base)
        return (1, ins.get("totalPremium") or ins.get("total") or 9999999)

    return sorted(insurers, key=sort_key)


def build(payload):
    raw_insurers = [i for i in (payload.get("insurers") or []) if i.get("id") and i.get("name")]
    for ins in raw_insurers:
        ins["planType"] = _norm_plan_type(ins)
    raw_coverages = [c for c in (payload.get("coverages") or []) if c.get("name") and c.get("name") != "전이암 진단비"]
    coverages = _sort_coverages(raw_coverages)
    try:
        base = int(payload.get("baseAmount") or 1000)
    except (TypeError, ValueError):
        base = 1000
    base = base if base > 0 else 1000
    if not raw_insurers:
        raise ValueError("비교할 보험사가 없습니다.")

    today = payload.get("generatedAt") or ""
    note = "피클 · 제안서 담보별 보험료 계산기 (세로 열=동일 보험사 · 왼쪽부터 암진단비 순위별 · 담보별 순위 표기)"

    # 비갱신/갱신 분리
    non_grp = [i for i in raw_insurers if _norm_plan_type(i) == "비갱신"]
    ren_grp = [i for i in raw_insurers if _norm_plan_type(i) == "갱신"]

    def _render(fonts_obj):
        sheet = Sheet(fonts_obj)
        sheet.chars.update(note)
        sheet.header(
            "제안서 담보별 보험료 비교표",
            f"비갱신 {len(non_grp)}곳 · 갱신 {len(ren_grp)}곳 · 기준 {fmt_man(base)}만원당 단가 (세로 열: 동일 보험사 고정)",
        )
        first = True
        for pt, grp in (("비갱신", non_grp), ("갱신", ren_grp)):
            if not grp:
                continue
            if not first:
                sheet._new_page()
            first = False

            # 1) 암 진단비 기준으로 보험사 열 정렬 (1위 -> 4위 순)
            sorted_ins = _sort_insurers_by_cancer(grp, coverages, base)

            # 2) 담보별 순위 계산
            cov_ranks = _calc_ranks(sorted_ins, coverages, base)

            # 3) 값이 있는 담보 + 사망 기본 3종(미가입이어도 표시)
            active_covs = [
                c for c in coverages
                if c.get("name") in ("일반사망", "상해,재해사망", "질병사망")
                or any((c.get("values", {}).get(i["id"], {}).get("amount") or 0) > 0 for i in sorted_ins)
            ]

            sheet.group_page(pt, sorted_ins, active_covs, cov_ranks, base, today)
        return sheet

    probe = _render(None)
    fonts = _font_bytes(probe.chars)
    sheet = _render(fonts) if fonts else probe
    data = sheet.finish(note)
    if len(data) > MAX_BYTES and fonts:
        sheet = _render(None)
        data = sheet.finish(note)
    return data
