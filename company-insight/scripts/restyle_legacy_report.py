"""历史报告样式返工：把内容层写法对齐参考成品，并重编译内联 Tailwind。

背景（2026-10-21 返工教训）：
  1. 部分报告在模板既有栅格内又套了一层 grid，导致卡片只占半格、整体挤在左半边；
  2. 概览正文用裸 <p>、注册表用 border-collapse 裸表，与参考成品的缩进/圆角差距明显；
  3. 报告的 Tailwind CSS 是生成时按当时类名预编译的，事后新增的类没有对应规则，
     必须重编译才生效。

用法:
    python3 scripts/restyle_legacy_report.py <报告.html> [--no-recompile] [--dry]

处理项（幂等，可重复执行）：
    overview  裸 <p> 补 text-justify indent-8 ...；注册表转 2×2 圆角卡片
    finance   财务洞察区拆成三段式浅色子卡片（标题 + 状态标签 + #7a756f 正文）
    strategy  拆除内容层重复 grid；卡片/标题/正文类名对齐参考
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recompile_tailwind as tw  # noqa: E402

P_CLASS = "text-justify indent-8 text-sm leading-relaxed mb-4 text-[#3c3935]"
CARD = "p-3.5 rounded-xl bg-[#fdfbf7] border border-[rgba(160,109,68,0.1)]"

TAG_RULES = (
    (("财务", "营收", "营业额", "收入", "利润", "毛利", "净利", "销售额", "付费", "区间"), "财务锚点", "text-[#ff641e]"),
    (("供应", "采购", "供货", "供应商", "代理", "独家", "品牌方", "原厂", "工厂", "产能"), "供应依赖", "text-[#2563eb]"),
    (("法规", "合规", "认证", "标准", "监管", "证书", "准入"), "合规窗口", "text-green-600"),
    (("渠道", "客户", "覆盖", "门店", "网络", "经销", "仓储", "物流"), "渠道覆盖", "text-[#f59e0b]"),
    (("风险", "诉讼", "负债", "亏损", "汇率", "波动", "不确定"), "风险提示", "text-red-500"),
)
DEFAULT_TAG = ("关键判据", "text-[#7a756f]")


def find_matching_div(s, start):
    depth, i = 0, start
    while i < len(s):
        o, c = s.find("<div", i), s.find("</div>", i)
        if c < 0:
            return -1
        if 0 <= o < c:
            depth += 1
            i = o + 4
        else:
            depth -= 1
            i = c + 6
            if depth == 0:
                return c
    return -1


def strip_tags(t):
    return re.sub(r"<[^>]+>", "", t)


def pick_tag(text):
    best, score = DEFAULT_TAG, 0
    for kws, name, color in TAG_RULES:
        hit = sum(text.count(k) for k in kws)
        if hit > score:
            best, score = (name, color), hit
    return best


# ---------------- overview ----------------
def unwrap_report_body(seg):
    """去掉 `report-body` 包装层——它把段落字号强制成 15px，与参考的 text-sm 不一致。"""
    pat = r'<div class="report-body[^"]*">'
    m = re.search(pat, seg)
    if not m:
        return seg
    end = find_matching_div(seg, m.start())
    if end < 0:
        return seg
    return seg[:m.start()] + seg[m.end():end] + seg[end + len("</div>"):]


def kvt_rows(table_html):
    """若表格每行恰好 2 个 td，返回 [(key, value), ...]；否则 None。"""
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", table_html, re.DOTALL)
    rows = []
    for tr in trs:
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.DOTALL)
        if len(tds) != 2:
            return None
        rows.append((tds[0], tds[1]))
    return rows


def build_kv_table(rows):
    lab = "p-2.5 font-medium bg-[#f6f3ec]/60 text-[#7a756f] w-1/4"
    val = "p-2.5 text-[#3c3935] w-1/4"
    out = ['<div class="mt-4 overflow-hidden rounded-xl border border-[rgba(160,109,68,0.12)]">',
           '    <table class="w-full text-xs text-left">',
           '        <tbody class="divide-y divide-[rgba(160,109,68,0.06)]">']
    for i in range(0, len(rows), 2):
        pair = rows[i:i + 2]
        cells = []
        for k, v in pair:
            cells.append('                <td class="%s">%s</td>' % (lab, k.strip()))
            cells.append('                <td class="%s">%s</td>' % (val, v.strip()))
        if len(pair) == 1:
            cells += ['                <td class="%s"></td>' % lab, '                <td class="%s"></td>' % val]
        out.append('            <tr class="divide-x divide-[rgba(160,109,68,0.06)]">')
        out += cells
        out.append('            </tr>')
    out += ["        </tbody>", "    </table>", "</div>"]
    return "\n".join(out)


def style_plain_table(tbl):
    """多列表（非键值对）：套统一圆角卡片表样式，替换掉无定义的裸表类（如 mini-tbl）。"""
    tbl = re.sub(r"<table[^>]*>", '<table class="w-full text-xs text-left">', tbl, count=1)
    tbl = re.sub(r"<th[^>]*>", '<th class="p-2.5 bg-[#f6f3ec] text-[#ff641e] font-bold text-left">', tbl)
    tbl = re.sub(r"<td[^>]*>", '<td class="p-2.5 border-b border-[rgba(160,109,68,0.06)] text-[#3c3935] align-top">', tbl)
    tbl = tbl.replace('<tbody class="text-[#3c3935]">', "<tbody>")
    return ('<div class="mt-4 overflow-hidden rounded-xl border border-[rgba(160,109,68,0.12)]">'
            + tbl + "</div>")


def fix_overview(seg):
    seg = unwrap_report_body(seg)
    seg = seg.replace("<p>", '<p class="%s">' % P_CLASS)

    # 概览表格统一：两列键值表 -> 2×2 四列；多列表 -> 统一圆角卡片表样式
    pos = 0
    while True:
        m = re.search(r"<table[^>]*>.*?</table>", seg[pos:], re.DOTALL)
        if not m:
            break
        st, en = pos + m.start(), pos + m.end()
        before = seg[max(0, st - 260):st]
        if "overflow-hidden rounded-xl border" in before:
            pos = en
            continue
        rows = kvt_rows(m.group(0))
        seg = seg[:st] + (build_kv_table(rows) if rows else style_plain_table(m.group(0))) + seg[en:]
        pos = st + 40
    return seg


# ---------------- finance ----------------
def parse_para(p):
    inner = re.sub(r"^<p\b[^>]*>", "", p).rstrip()
    if inner.endswith("</p>"):
        inner = inner[:-4]
    m = re.match(r"\s*<strong[^>]*>(.*?)</strong>\s*[：:]\s*", inner, re.DOTALL)
    if m:
        title, body = strip_tags(m.group(1)).strip(), inner[m.end():]
    else:
        title, body = "", inner
    return title, re.sub(r"</?strong[^>]*>", "", body).strip()


def build_card(idx, p):
    title, body = parse_para(p)
    tag, color = pick_tag(strip_tags(p))
    head = ("洞察 %d：%s" % (idx, title)) if title else ("洞察 %d" % idx)
    return (
        '<div class="%s">\n' % CARD
        + '  <div class="flex justify-between items-center mb-1">\n'
        + '    <strong class="text-[#3c3935] text-xs font-bold">%s</strong>\n' % head
        + '    <span class="text-[10px] %s font-semibold whitespace-nowrap ml-3">%s</span>\n' % (color, tag)
        + "  </div>\n"
        + '  <p class="text-[#7a756f] leading-relaxed">%s</p>\n' % body
        + "</div>"
    )


def fix_finance(seg):
    k = seg.find("财务核心洞察")
    head, tail = (seg[:k], seg[k:]) if k > 0 else ("", seg)
    n = 0
    while "dark-card" in tail:
        c = tail.find("dark-card")
        st = tail.rfind("<div", 0, c)
        en = find_matching_div(tail, st)
        if st < 0 or en < 0:
            break
        blob = tail[st:en]
        gt = blob.find(">")
        inner = blob[gt + 1:] if gt >= 0 else ""
        paras = re.findall(r"<p\b[^>]*>.*?</p>", inner, re.DOTALL)
        if paras:
            cards = "\n".join(build_card(i + 1, p) for i, p in enumerate(paras))
        else:
            cards = '<div class="%s">\n  <p class="text-[#7a756f] leading-relaxed">%s</p>\n</div>' % (
                CARD, inner.strip())
        tail = tail[:st] + cards + tail[en + len("</div>"):]
        n += 1
    tail = tail.replace("text-[#fdfbf7]", "text-[#7a756f]").replace("text-[#cdc7bd]", "text-[#7a756f]")
    tail = tail.replace("dark-tbl", "")
    return head + tail, n


# ---------------- strategy ----------------
def fix_strategy(seg):
    grid = '<div class="grid grid-cols-1 md:grid-cols-2 gap-8">'
    first = seg.find(grid)
    second = seg.find(grid, first + len(grid)) if first >= 0 else -1
    if second >= 0:
        end = find_matching_div(seg, second)
        if end > 0:
            seg = seg[:second] + seg[second + len(grid):end] + seg[end + len("</div>"):]
    seg = seg.replace('<div class="bg-[#fdfbf7] rounded-2xl p-6">',
                      '<div class="p-6 rounded-2xl bg-[#fdfbf7] text-[#3c3935]">')
    seg = seg.replace('<h4 class="text-[#ff641e] font-bold mb-3">',
                      '<h4 class="text-base font-bold text-[#ff641e] mb-2 flex items-center gap-2">')
    seg = seg.replace('<p class="text-xs leading-relaxed text-[#3c3935]">',
                      '<p class="text-xs text-[#7a756f] leading-relaxed">')
    return seg


SECTIONS = (("overview", fix_overview), ("finance", fix_finance), ("strategy", fix_strategy))


def process(s):
    log = []
    for sid, fn in SECTIONS:
        m = re.search(r'<section id="%s".*?</section>' % sid, s, re.DOTALL)
        if not m:
            log.append("%-9s 未找到" % sid)
            continue
        seg = m.group(0)
        new = fn(seg)
        if isinstance(new, tuple):
            new, n = new
            log.append("%-9s %s（拆卡 %d 组）" % (sid, "已改" if new != seg else "无变化", n))
        else:
            log.append("%-9s %s" % (sid, "已改" if new != seg else "无变化"))
        s = s.replace(seg, new, 1)
    return s, log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("html")
    ap.add_argument("--no-recompile", action="store_true")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()

    s = open(a.html, encoding="utf-8", errors="ignore").read()
    out, log = process(s)
    print("[*]", a.html)
    for x in log:
        print("   ", x)

    if a.dry:
        print("    [DRY-RUN] 未写盘")
        return 0
    if out != s:
        open(a.html, "w", encoding="utf-8").write(out)
        print("    [OK] 内容层已写回")
    if not a.no_recompile:
        tw.recompile_file(a.html)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
