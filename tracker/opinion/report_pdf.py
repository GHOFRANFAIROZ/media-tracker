# tracker/opinion/report_pdf.py
"""ورقة PDF عربية (صفحة أو صفحتان) عن آراء الجمهور، جاهزة للإرفاق بتقرير الوزارة.

الرسم يدوي على reportlab: كل سطر عربي يُشكَّل (arabic-reshaper) ثم يُرتَّب من اليمين
إلى اليسار (python-bidi)، والالتفاف يُحسب على النص المنطقي حتى لا تنقلب الأسطر.
لا ألوان «خطر» للرأي السلبي: الإيجابي والسلبي بنفس الوزن البصري.
"""
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from tracker.opinion import vocab

FONT_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"
FONT, FONT_BOLD = "NotoKufiArabic", "NotoKufiArabic-Bold"

PAGE_W, PAGE_H = A4
MARGIN = 38
RIGHT = PAGE_W - MARGIN
WIDTH = PAGE_W - 2 * MARGIN
BOTTOM = 52

INK = HexColor("#0f172a")
MUTED = HexColor("#64748b")
LINE = HexColor("#e2e8f0")
SOFT = HexColor("#f8fafc")
BRAND = HexColor("#1e3a5f")
COLORS = {"POSITIVE": HexColor("#0f766e"), "NEGATIVE": HexColor("#b45309"),
          "NEUTRAL": HexColor("#94a3b8")}
STANCE_COLORS = {"SUPPORT": HexColor("#0f766e"), "OPPOSE": HexColor("#b45309"),
                 "NONE": HexColor("#94a3b8")}

TITLE = "قراءة رقمية لآراء الجمهور"
DISCLAIMER = "قراءة آلية — إشارات لا أحكام، وتحتاج مراجعة بشرية قبل اعتمادها."
PLATFORM_AR = {"x": "X", "facebook": "فيسبوك", "youtube": "يوتيوب"}
LIMITS = [
    "من يكتب على الإنترنت لا يمثّل كل الناس؛ فالنِّسب تصف العينة المجموعة، لا المجتمع كله.",
    "التصنيف آلي (Gemini)، ويخطئ أحياناً في السخرية واللهجات؛ لذا يحتاج مراجعة بشرية.",
    "النِّسب من الآراء ذات الصلة فقط، بعد استبعاد غير ذي الصلة وغير المؤكد.",
    "الأرقام كلها محسوبة بالكود من التصنيفات، والنموذج صاغ النص فقط.",
    "لا أسماء ولا هويات: الأمثلة منقّحة من الحسابات والروابط وأرقام الهواتف.",
]


def _register():
    if FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT, str(FONT_DIR / "NotoKufiArabic-Regular.ttf")))
        pdfmetrics.registerFont(TTFont(FONT_BOLD, str(FONT_DIR / "NotoKufiArabic-Bold.ttf")))


_NUMBER = re.compile(r"(\d[\d/.,:\-]*%?)")


def shape(text):
    """نص عربي جاهز للرسم: تشكيل الحروف، ثم ترتيب العرض من اليمين.

    كل رقم (مع % أو التاريخ) يُعزل باتجاه LTR حتى يبقى «62%» و«2026/11/20» كما هما.
    """
    text = _NUMBER.sub("\u202a\\1\u202c", str(text or ""))
    return get_display(arabic_reshaper.reshape(text))


def pct(x):
    return f"{round((x or 0) * 100)}%"


def fmt_day(value):
    """تاريخ بشَرطات مائلة: الشَّرطة العادية تنقلب داخل سطر عربي."""
    try:
        return datetime.fromisoformat(str(value)[:10]).strftime("%Y/%m/%d")
    except ValueError:
        return str(value or "")


def width_of(text, size, bold=False):
    return pdfmetrics.stringWidth(shape(text), FONT_BOLD if bold else FONT, size)


def wrap(text, size, width, bold=False):
    lines = []
    for para in str(text or "").splitlines() or [""]:
        line = ""
        for word in para.split():
            cand = f"{line} {word}".strip()
            if line and width_of(cand, size, bold) > width:
                lines.append(line)
                line = word
            else:
                line = cand
        lines.append(line)
    return lines


class Sheet:
    """صفحات بمؤشر y ينزل للأسفل، وصفحة جديدة عند الحاجة."""

    def __init__(self, buf, total_pages=None):
        self.c = canvas.Canvas(buf, pagesize=A4)
        self.c.setTitle(TITLE)
        self.page = 1
        self.total = total_pages
        self.y = PAGE_H - MARGIN

    # -------------------------------------------------------------- أساسيات

    def text(self, s, size=9.5, bold=False, color=INK, right=RIGHT, y=None):
        self.c.setFillColor(color)
        self.c.setFont(FONT_BOLD if bold else FONT, size)
        self.c.drawRightString(right, self.y if y is None else y, shape(s))

    def text_left(self, s, x, y, size=8, bold=False, color=INK):
        self.c.setFillColor(color)
        self.c.setFont(FONT_BOLD if bold else FONT, size)
        self.c.drawString(x, y, shape(s))

    def text_center(self, s, x, y, size=8, bold=False, color=INK):
        self.c.setFillColor(color)
        self.c.setFont(FONT_BOLD if bold else FONT, size)
        self.c.drawCentredString(x, y, shape(s))

    def footer(self):
        self.c.setStrokeColor(LINE)
        self.c.line(MARGIN, 36, RIGHT, 36)
        self.text(DISCLAIMER, size=7, color=MUTED, y=24)
        page = f"صفحة {self.page}" + (f" من {self.total}" if self.total else "")
        self.text_left(page, MARGIN, 24, size=7, color=MUTED)

    def need(self, h):
        if self.y - h < BOTTOM:
            self.footer()
            self.c.showPage()
            self.page += 1
            self.y = PAGE_H - MARGIN

    def gap(self, h=8):
        self.y -= h

    def para(self, s, size=9.5, leading=None, width=WIDTH, bold=False, color=INK,
             right=RIGHT):
        leading = leading or size * 1.75
        for line in wrap(s, size, width, bold):
            self.need(leading)
            self.y -= leading
            self.text(line, size, bold, color, right=right)

    def heading(self, s, keep=60):
        self.need(keep + 26)
        self.y -= 20
        self.c.setFillColor(BRAND)
        self.c.rect(RIGHT - 3, self.y - 3, 3, 15, stroke=0, fill=1)
        self.text(s, 11.5, bold=True, color=BRAND, right=RIGHT - 9)
        self.y -= 6

    # -------------------------------------------------------------- مكوّنات

    def cards(self, items, h=50):
        """items: (العنوان، القيمة، سطر فرعي، اللون). تُرتَّب من اليمين."""
        self.need(h + 8)
        self.y -= h + 4
        gap = 8
        w = (WIDTH - gap * (len(items) - 1)) / len(items)
        for n, (label, value, sub, color) in enumerate(items):
            x = RIGHT - (n + 1) * w - n * gap
            self.c.setFillColor(SOFT)
            self.c.setStrokeColor(LINE)
            self.c.roundRect(x, self.y, w, h, 6, stroke=1, fill=1)
            self.c.setFillColor(color)
            self.c.rect(x + w - 3, self.y + 6, 3, h - 12, stroke=0, fill=1)
            self.text(label, 7.5, color=MUTED, right=x + w - 9, y=self.y + h - 14)
            self.text(value, 15, bold=True, color=INK, right=x + w - 9, y=self.y + 16)
            if sub:
                self.text(sub, 6.5, color=MUTED, right=x + w - 9, y=self.y + 5)

    def stacked_bar(self, label, parts, label_w=80, h=12):
        """شريط أفقي من اليمين: parts = (الحصة، اللون، النص)."""
        self.need(h + 10)
        self.y -= h + 6
        self.text(label, 8, color=INK, right=RIGHT, y=self.y + 3)
        x_right, bar_w = RIGHT - label_w, WIDTH - label_w
        for share, color, caption in parts:
            w = bar_w * (share or 0)
            if w <= 0:
                continue
            self.c.setFillColor(color)
            self.c.rect(x_right - w, self.y, w, h, stroke=0, fill=1)
            if w > 26:
                self.text_center(caption, x_right - w / 2, self.y + 3, size=7,
                                 color=HexColor("#ffffff"), bold=True)
            x_right -= w

    def donut(self, title, parts, r=40):
        """رسم دائري (حلقة) بالنِّسب، وبجانبه شرح: parts = (الاسم، العدد، الحصة، اللون)."""
        h = 2 * r + 18
        self.need(h + 6)
        self.y -= h
        cx, cy = MARGIN + r + 30, self.y + r + 6
        start = 90.0
        total = sum(p[2] for p in parts) or 1
        for _, _, share, color in parts:
            extent = -360.0 * share / total
            if share > 0:
                self.c.setFillColor(color)
                self.c.wedge(cx - r, cy - r, cx + r, cy + r, start, extent, stroke=0, fill=1)
            start += extent
        self.c.setFillColor(HexColor("#ffffff"))
        self.c.circle(cx, cy, r * 0.55, stroke=0, fill=1)
        self.text_center(title, cx, cy - 3, size=7, color=MUTED)
        x = RIGHT
        self.text(title, 10, bold=True, right=x, y=self.y + h - 16)
        for n, (name, count, share, color) in enumerate(parts):
            y = self.y + h - 38 - n * 20
            self.c.setFillColor(color)
            self.c.rect(x - 10, y, 10, 10, stroke=0, fill=1)
            self.text(f"{name}: {pct(share)}", 10, bold=True, right=x - 16, y=y + 1)
            self.text(f"({count} رأياً)", 8, color=MUTED,
                      right=x - 24 - width_of(f"{name}: {pct(share)}", 10, True), y=y + 1)

    def legend(self, entries):
        self.need(14)
        self.y -= 13
        x = RIGHT
        for name, color in entries:
            self.c.setFillColor(color)
            self.c.rect(x - 8, self.y, 8, 8, stroke=0, fill=1)
            self.text(name, 7.5, color=MUTED, right=x - 12, y=self.y + 1)
            x -= 22 + width_of(name, 7.5)

    def table(self, headers, rows, col_w, size=8.5, row_h=17):
        """جدول من اليمين. col_w: عرض كل عمود بالترتيب من اليمين."""
        self.need(row_h * 2)

        def draw_row(cells, bold, fill):
            self.need(row_h)
            self.y -= row_h
            if fill:
                self.c.setFillColor(fill)
                self.c.rect(MARGIN, self.y, WIDTH, row_h, stroke=0, fill=1)
            x = RIGHT
            for cell, w in zip(cells, col_w):
                color = cell[1] if isinstance(cell, tuple) else INK
                value = cell[0] if isinstance(cell, tuple) else cell
                self.text(value, size, bold=bold, color=color, right=x - 6, y=self.y + 5)
                x -= w
            self.c.setStrokeColor(LINE)
            self.c.line(MARGIN, self.y, RIGHT, self.y)

        draw_row(headers, True, SOFT)
        for n, r in enumerate(rows):
            draw_row(r, False, None)

    def hbars(self, rows, label_w=230, h=11, color=BRAND):
        """rows: (النص، الحصة، التسمية على اليسار). الحصة نسبةً إلى الأكبر."""
        top = max((r[1] for r in rows), default=0) or 1
        bar_w = WIDTH - label_w - 40
        for label, share, caption in rows:
            self.need(h + 8)
            self.y -= h + 7
            self.text(label, 8.5, right=RIGHT, y=self.y + 2)
            w = max(2, bar_w * share / top)
            x0 = RIGHT - label_w
            self.c.setFillColor(color)
            self.c.rect(x0 - w, self.y, w, h, stroke=0, fill=1)
            self.text(caption, 7.5, color=MUTED, right=x0 - w - 4, y=self.y + 2)

    def columns(self, days, h=90):
        """أعمدة يومية مكدّسة بالاتجاهات، من اليمين إلى اليسار زمنياً."""
        self.need(h + 30)
        self.y -= h + 4
        base = self.y + 14
        top = max((d["n"] for d in days), default=0) or 1
        slot = WIDTH / max(len(days), 1)
        bar = min(26, slot * 0.7)
        step = max(1, len(days) // 10)
        for n, d in enumerate(days):
            cx = RIGHT - slot * (n + 0.5)
            y = base
            for key in ("NEGATIVE", "NEUTRAL", "POSITIVE"):
                hh = (h - 20) * d.get(key, 0) / top
                if hh > 0:
                    self.c.setFillColor(COLORS[key])
                    self.c.rect(cx - bar / 2, y, bar, hh, stroke=0, fill=1)
                    y += hh
            self.text_center(str(d["n"]), cx, y + 2, size=6.5, color=MUTED)
            if n % step == 0:
                self.text_center(fmt_day(d["day"])[5:], cx, base - 10, size=6.5, color=MUTED)
        self.c.setStrokeColor(LINE)
        self.c.line(MARGIN, base, RIGHT, base)
        self.y -= 2

    def quote(self, text, tag, color):
        lines = wrap(f"«{text}»", 8.5, WIDTH - 20)
        h = 14 + len(lines) * 14
        self.need(h + 6)
        self.y -= h + 5
        self.c.setFillColor(SOFT)
        self.c.rect(MARGIN, self.y, WIDTH, h, stroke=0, fill=1)
        self.c.setFillColor(color)
        self.c.rect(RIGHT - 3, self.y, 3, h, stroke=0, fill=1)
        y = self.y + h - 12
        self.text(tag, 7, color=MUTED, right=RIGHT - 9, y=y)
        for line in lines:
            y -= 14
            self.text(line, 8.5, right=RIGHT - 9, y=y + 2)

    def bullets(self, items, size=9):
        for item in items:
            lines = wrap(item, size, WIDTH - 14)
            self.need(len(lines) * size * 1.7 + 2)
            for n, line in enumerate(lines):
                self.y -= size * 1.7
                if n == 0:
                    self.c.setFillColor(BRAND)
                    self.c.circle(RIGHT - 3, self.y + size * 0.35, 1.8, stroke=0, fill=1)
                self.text(line, size, right=RIGHT - 12)

    def finish(self):
        self.footer()
        self.c.save()


# ------------------------------------------------------------------ أقسام الورقة


def _header(sh, report):
    s = report["stats"]
    meta = report.get("meta") or {}
    sh.c.setFillColor(BRAND)
    sh.c.rect(0, PAGE_H - 74, PAGE_W, 74, stroke=0, fill=1)
    white = HexColor("#ffffff")
    sh.text(TITLE, 9, color=HexColor("#cbd5e1"), y=PAGE_H - 26)
    sh.text(report["event"], 17, bold=True, color=white, y=PAGE_H - 50)
    sh.text_left(f"أُعدّت في {fmt_day(report.get('created_at'))}", MARGIN, PAGE_H - 26,
                 size=7.5, color=HexColor("#cbd5e1"))
    if meta.get("synthetic"):
        sh.text_left("بيانات مصطنعة للعرض فقط", MARGIN, PAGE_H - 50, size=9, bold=True,
                     color=HexColor("#fde68a"))
    sh.y = PAGE_H - 92
    per = s.get("period") or {}
    platforms = "، ".join(PLATFORM_AR.get(p, p) for p in meta.get("platforms", [])) or "—"
    when = (f"من {fmt_day(per['start'])} إلى {fmt_day(per['end'])}"
            if per.get("start") else "غير محددة")
    sh.text(f"الفترة: {when}    ·    المصدر: {platforms}", 8.5, color=MUTED)
    scope = meta.get("scope") or {}
    place = "، ".join(x for x in (scope.get("country"), scope.get("region")) if x)
    bits = [f"النطاق: {place}" if place else "",
            f"الفئة المعنية: {scope['group']}" if scope.get("group") else "",
            f"كلمات البحث: {scope['keywords']}" if scope.get("keywords") else ""]
    if any(bits):
        sh.para("    ·    ".join(b for b in bits if b), 8, color=MUTED, leading=14)
    titles = "، ".join(t for t in meta.get("titles", [])[:3] if t != report["event"])
    if titles:
        sh.para(f"ما جُمع: {titles}", 8, color=MUTED, leading=14)
    sh.y -= 15
    sh.text(f"العينة: {s['n_posts']} منشوراً و{s['n_comments']} تعليقاً · ذات صلة بالحدث: "
            f"{s['n_relevant']} · خارج الموضوع: {s['n_irrelevant']} · غير مؤكدة: "
            f"{s['n_uncertain']}", 8.5, color=INK)


def _indicators(sh, s):
    sh.heading("المؤشرات الرئيسية", keep=150)
    sent = {d["key"]: d for d in s["sentiment"]}
    n = s["n_relevant"]
    sub = f"من {n} رأياً ذا صلة"
    sh.cards([("إيجابي", pct(sent["POSITIVE"]["pct"]), sub, COLORS["POSITIVE"]),
              ("سلبي", pct(sent["NEGATIVE"]["pct"]), sub, COLORS["NEGATIVE"]),
              ("محايد", pct(sent["NEUTRAL"]["pct"]), sub, COLORS["NEUTRAL"]),
              ("حجم العينة", str(n), "عينة صغيرة: مؤشر أولي" if s["small_sample"]
               else "رأياً ذا صلة", BRAND)])
    sh.gap(4)
    sh.donut("الاتجاه العام", [(vocab.SENTIMENTS[k], sent[k]["count"], sent[k]["pct"], COLORS[k])
                               for k in ("POSITIVE", "NEGATIVE", "NEUTRAL")])
    sh.gap(4)
    stance = {d["key"]: d for d in s["stance"]}
    sh.stacked_bar("الموقف من طريقة التعامل",
                   [(stance[k]["pct"], STANCE_COLORS[k], pct(stance[k]["pct"]))
                    for k in ("SUPPORT", "NONE", "OPPOSE")], label_w=118)
    sh.legend([(vocab.STANCES[k], STANCE_COLORS[k]) for k in ("SUPPORT", "NONE", "OPPOSE")])
    if len(s.get("by_kind") or {}) > 1:
        sh.gap(4)
        for name, dist in s["by_kind"].items():
            d = {x["key"]: x for x in dist}
            count = s["kind_counts"].get(name, 0)
            sh.stacked_bar(f"{name} ({count})",
                           [(d[k]["pct"], COLORS[k], pct(d[k]["pct"]))
                            for k in ("POSITIVE", "NEUTRAL", "NEGATIVE")], label_w=118)
        sh.legend([(vocab.SENTIMENTS[k], COLORS[k]) for k in ("POSITIVE", "NEUTRAL",
                                                              "NEGATIVE")])
    _platforms(sh, s)


def _platforms(sh, s):
    """الاتجاه لكل منصة، حين تكون العينة من أكثر من منصة."""
    by = s.get("by_platform") or {}
    if len(by) < 2:
        return
    sh.gap(4)
    for name, dist in by.items():
        d = {x["key"]: x for x in dist}
        count = (s.get("platform_counts") or {}).get(name, 0)
        sh.stacked_bar(f"{name} ({count})",
                       [(d[k]["pct"], COLORS[k], pct(d[k]["pct"]))
                        for k in ("POSITIVE", "NEUTRAL", "NEGATIVE")], label_w=118)
    sh.legend([(vocab.SENTIMENTS[k], COLORS[k]) for k in ("POSITIVE", "NEUTRAL", "NEGATIVE")])


def _overview(sh, report):
    sh.heading("الخلاصة")
    sh.para(report.get("overview_ar") or "—", 9.5)


def _topics(sh, s):
    if not s["topics"]:
        return
    sh.heading("المحاور الأكثر تكراراً", keep=80)
    lean_color = {"يغلب السلبي": COLORS["NEGATIVE"], "يغلب الإيجابي": COLORS["POSITIVE"]}
    rows = [(t["name"], str(t["count"]), pct(t["pct"]),
             (t["lean"], lean_color.get(t["lean"], MUTED))) for t in s["topics"]]
    sh.table(["المحور", "العدد", "النسبة", "ما يغلب عليه"], rows, [255, 70, 70, 120])


def _demands(sh, s):
    sh.heading("أبرز المطالب والتطلعات", keep=60)
    if not s["demands"]:
        sh.para("لم تتكرر مطالب محددة في العينة.", 9, color=MUTED)
        return
    sh.text(f"{pct(s['demand_share'])} من الآراء ذات الصلة تضمّنت مطلباً أو مقترحاً. "
            "النسبة أدناه من كل الآراء ذات الصلة.", 8, color=MUTED, y=sh.y - 12)
    sh.y -= 14
    sh.hbars([(d["name"], d["count"], f"{d['count']} · {pct(d['pct'])}")
              for d in s["demands"]])


def _timeline(sh, s):
    days = s.get("timeline") or []
    if len(days) < 2:
        return
    sh.heading("التطور عبر الأيام", keep=120)
    sh.columns(days[-31:])
    sh.legend([(vocab.SENTIMENTS[k], COLORS[k]) for k in ("POSITIVE", "NEUTRAL", "NEGATIVE")])


def _examples(sh, s):
    if not s.get("examples"):
        return
    sh.heading("أمثلة ممثّلة (بلا أي أسماء)", keep=70)
    kind_ar = {"post": "منشور", "comment": "تعليق"}
    for ex in s["examples"]:
        tag = f"{vocab.sentiment_ar(ex['sentiment'])} · {kind_ar.get(ex['kind'], '')} · " \
              f"{ex.get('topic') or ''}"
        sh.quote(ex["text"], tag, COLORS.get(ex["sentiment"], MUTED))


def _insights(sh, report):
    sh.heading("ما يُستخلص (إشارات للانتباه، لا قرارات)", keep=70)
    sh.bullets(report.get("insights") or ["لا توجد نقاط كافية من هذه العينة."])


def _method(sh, report):
    sh.heading("المنهجية وحدود العينة", keep=90)
    s = report["stats"]
    lines = [f"جُمعت {s['n_items']} مادة من المنصات المذكورة، وصنّف كلَّ مادة نموذجُ Gemini "
             "إلى: الصلة بالحدث، والاتجاه، والموقف من طريقة التعامل، والمحور، والمطلب."]
    meta = report.get("meta") or {}
    if meta.get("capped"):
        lines.append(f"حُلّل أول {meta.get('max_items')} مادة فقط (الحد الأعلى المضبوط).")
    lines += [_log_line(c) for c in meta.get("collection") or []]
    sh.bullets(lines + LIMITS, size=8)


def _log_line(c):
    """سطر من سجل الجمع: المنصة، والبحث، والفترة، ووقت الجمع، والأعداد."""
    when = ""
    if c.get("date_from") or c.get("date_to"):
        when = f" · الفترة {c.get('date_from') or '…'} – {c.get('date_to') or '…'}"
    return (f"سجل الجمع — {PLATFORM_AR.get(c.get('platform'), c.get('platform'))}: "
            f"«{c.get('query') or c.get('title') or ''}»{when} · جُمع في "
            f"{fmt_day(c.get('collected_at'))} · {c.get('posts', 0)} مادة و"
            f"{c.get('comments', 0)} تعليقاً")


def _draw(report, total_pages=None):
    buf = BytesIO()
    sh = Sheet(buf, total_pages)
    _header(sh, report)
    s = report["stats"]
    if not s.get("n_relevant"):
        sh.heading("النتيجة")
        sh.para(report.get("overview_ar") or "لا توجد آراء ذات صلة في العينة.")
        _method(sh, report)
    else:
        _indicators(sh, s)
        _overview(sh, report)
        _topics(sh, s)
        _demands(sh, s)
        _timeline(sh, s)
        _examples(sh, s)
        _insights(sh, report)
        _method(sh, report)
    sh.finish()
    return buf.getvalue(), sh.page


def build_pdf(report):
    """report: كما يُرجعه store.get_report. يرجع bytes لملف PDF."""
    _register()
    _, pages = _draw(report)
    data, _ = _draw(report, pages)  # رسم ثانٍ ليُكتب «صفحة 1 من 2»
    return data


def file_name(report):
    safe = "".join(ch for ch in report["event"] if ch.isalnum() or ch in " _-").strip()
    return f"آراء-الجمهور-{safe.replace(' ', '-') or 'حدث'}-{fmt_day(report.get('created_at'))}" \
        .replace("/", "-") + ".pdf"
