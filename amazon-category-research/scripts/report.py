"""生成单文件 HTML 品类研究报告（HOWSTODAY VI）。

输入（run 目录）：groups.json, taxonomy.json, classification.json, segments.json,
                  pain_points_verified.json（必须先跑 reviews.py verify）, insights.json（可选）
"""

import argparse
import base64
import json
import math
import sys
from datetime import datetime
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import load_json  # noqa: E402

ASSETS = Path(__file__).resolve().parent.parent / "assets"
GRADE_STYLE = {
    "S": ("#EA5504", "#FFFFFF"),
    "A": ("#1A1A1A", "#FFFFFF"),
    "B": ("#FFF4ED", "#EA5504"),
    "C": ("#E5E7EB", "#475569"),
    "-": ("#F1F5F9", "#94A3B8"),
}

CSS = """
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;font-family:"Microsoft YaHei","PingFang SC",-apple-system,Segoe UI,sans-serif;background:#F5F6F8;color:#1A1A1A;font-size:14px;line-height:1.6}
a{color:#EA5504;text-decoration:none}a:hover{text-decoration:underline}

/* 顶部导航 */
.nav{background:#fff;border-bottom:4px solid #EA5504;padding:12px 32px;display:flex;align-items:center;gap:16px;position:sticky;top:0;z-index:30;box-shadow:0 2px 6px rgba(0,0,0,.04)}
.nav img{height:30px}.nav .tag{font-size:11px;letter-spacing:2px;color:#64748B}
.nav .links{margin-left:auto;display:flex;gap:16px;font-size:13px;font-weight:600}.nav .links a{color:#1A1A1A;padding:4px 8px;border-radius:6px}.nav .links a:hover{background:#FFF4ED;color:#EA5504;text-decoration:none}

/* Hero：占满宽屏 */
.hero{background:#1A1A1A;color:#fff;padding:32px 32px 28px}
.hero-inner{max-width:1440px;margin:0 auto}
.hero h1{margin:0 0 8px;font-size:26px}.hero .sub{color:#CBD5E1;font-size:14px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
.chip{background:#2A2A2A;border:1px solid #3A3A3A;border-radius:6px;padding:4px 10px;font-size:12px;color:#E2E8F0}
.chip b{color:#FF8533}

/* 主体布局：上半部分全宽占满屏幕，下半部分双栏（左详情 + 右 sticky 筛选框） */
.page-body{max-width:1440px;margin:0 auto;padding:24px 32px}
.part-banner{display:flex;align-items:center;gap:12px;margin:8px 0 18px;padding:10px 16px;background:linear-gradient(90deg,#1A1A1A 0%,#334155 100%);color:#fff;border-radius:8px;font-size:13px;letter-spacing:.5px}
.part-banner.part-b{background:linear-gradient(90deg,#EA5504 0%,#C94600 100%);margin-top:32px}
.part-banner b{font-size:15px}
.part-banner .part-tip{margin-left:auto;font-size:12px;opacity:.92}

.bottom-layout{display:grid;grid-template-columns:minmax(0,1fr) 290px;gap:22px;align-items:start}
.bottom-main{min-width:0}

.sec{background:#fff;border-radius:10px;padding:24px;margin-bottom:22px;box-shadow:0 1px 3px rgba(0,0,0,.05)}
.sec h2{margin:0 0 16px;font-size:19px;border-left:5px solid #EA5504;padding-left:12px;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.sec h2 .no{background:#EA5504;color:#fff;font-size:11px;padding:2px 8px;border-radius:4px;letter-spacing:1px}
.sec h3{font-size:15px;margin:20px 0 10px;color:#0F172A}

/* 下半部分右侧 sticky 筛选栏：随下半部分上拉后固定在右侧，无收起按钮 */
.side-filter{position:sticky;top:72px;max-height:calc(100vh - 92px);background:#fff;border-radius:12px;box-shadow:0 6px 24px rgba(15,23,42,.10);border:1px solid #E2E8F0;display:flex;flex-direction:column;overflow:hidden}
.ff-head{background:#1A1A1A;color:#fff;padding:13px 14px;border-bottom:3px solid #EA5504;flex-shrink:0}
.ff-head .ff-title{font-size:14px;font-weight:700;display:flex;align-items:center;gap:6px}
.ff-head .ff-sub{font-size:11px;color:#CBD5E1;margin-top:3px}
.ff-list{overflow-y:auto;padding:8px;flex:1}
.ff-item{display:flex;align-items:flex-start;gap:8px;padding:9px 10px;margin-bottom:6px;border-radius:8px;border:1px solid #EEF0F3;background:#fff;cursor:pointer;transition:all .15s ease;text-align:left;width:100%;font-family:inherit}
.ff-item:hover{border-color:#FBD2B8;background:#FFFAF6;transform:translateX(-2px)}
.ff-item.on{border-color:#EA5504;border-left:4px solid #EA5504;background:#FFF4ED;box-shadow:0 2px 8px rgba(234,85,4,.12)}
.ff-item .ff-main{flex:1;min-width:0}
.ff-item .ff-name{font-size:13px;font-weight:700;color:#1A1A1A;line-height:1.35}
.ff-item.on .ff-name{color:#C94600}
.ff-item .ff-meta{font-size:11px;color:#64748B;margin-top:3px;display:flex;gap:8px;flex-wrap:wrap}
.ff-item .ff-cur{display:none;font-size:10px;background:#EA5504;color:#fff;padding:1px 6px;border-radius:10px;margin-top:4px;width:fit-content}
.ff-item.on .ff-cur{display:inline-block}

/* 公式说明卡片 */
.formula-box{background:#F8FAFC;border:1px solid #E2E8F0;border-radius:10px;padding:16px 18px;margin-top:14px}
.formula-intro{margin:0 0 12px;color:#334155;font-size:13px}
.formula-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:14px}
.f-card{background:#fff;border:1px solid #E2E8F0;border-radius:8px;padding:12px;border-top:3px solid #EA5504}
.f-card .f-pct{font-size:20px;font-weight:800;color:#EA5504;line-height:1.1}
.f-card .f-name{font-weight:700;font-size:13px;margin:4px 0;color:#1A1A1A}
.f-card .f-desc{font-size:12px;color:#64748B;line-height:1.5}
.grade-rules{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;padding-top:12px;border-top:1px dashed #CBD5E1}
.gr-item{display:flex;align-items:center;gap:8px;font-size:12px;color:#334155;background:#fff;padding:8px 10px;border-radius:6px;border:1px solid #EEF0F3}

/* 表格与标签 */
table{width:100%;border-collapse:collapse;font-size:13px}
th{background:#1A1A1A;color:#fff;font-weight:600;padding:9px 8px;text-align:left;white-space:nowrap}
th:first-child{background:#EA5504;text-align:center}
td{padding:9px 8px;border-bottom:1px solid #EEF0F3;vertical-align:middle}
td:first-child{text-align:center;width:44px}
tr:hover td{background:#FFFAF6}
.num{text-align:right;white-space:nowrap}
.col-seg{min-width:170px}
.col-flags{min-width:250px}
.flags-wrap{display:flex;flex-wrap:wrap;gap:5px;align-items:center}
.grade{display:inline-block;min-width:26px;text-align:center;font-weight:800;border-radius:4px;padding:1px 6px;font-size:12px}
.flag{display:inline-block;font-size:11.5px;line-height:1.45;background:#FFF4ED;border:1px solid #FBD2B8;color:#C94600;border-radius:4px;padding:2px 8px;white-space:nowrap}
.flag.dark{background:#F1F5F9;border-color:#E2E8F0;color:#475569}

/* 卡片与网格 */
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.card{border:1px solid #EEF0F3;border-radius:8px;padding:16px;background:#fff}
.tree .l1{font-weight:700;margin-top:12px;font-size:15px}
.tree .l2{margin:6px 0 6px 18px;padding:8px 12px;background:#F8FAFC;border-left:3px solid #FBD2B8;border-radius:4px}
.muted{color:#64748B;font-size:12px}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:10px;margin:14px 0}
.kpi{background:#F8FAFC;border-radius:8px;padding:10px 12px;border:1px solid #EEF0F3}
.kpi .v{font-size:17px;font-weight:800;color:#1A1A1A}.kpi .k{font-size:11px;color:#64748B;margin-top:2px}

/* SVG 图表容器 */
.svg-wrap{width:100%;position:relative}
.svg-wrap svg{width:100%;height:auto;display:block}
.bubble-pt{cursor:pointer;transition:opacity .15s ease}
.bubble-pt:hover{opacity:1;stroke:#1A1A1A;stroke-width:2}
.bar-row{cursor:pointer}
.bar-row:hover rect.bar-fill{opacity:.85}
.chart-tip{position:fixed;display:none;pointer-events:none;background:rgba(15,23,42,.94);color:#fff;padding:8px 12px;border-radius:8px;font-size:12px;line-height:1.5;z-index:100;box-shadow:0 4px 14px rgba(0,0,0,.2);max-width:260px}

/* 细分详情面板（与右侧筛选联动） */
.active-banner{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;background:#FFF4ED;border:1px solid #FBD2B8;border-radius:8px;padding:10px 14px;margin-bottom:16px;font-size:13px;color:#9A3412}
.active-banner b{color:#EA5504}
.pane{display:none}.pane.on{display:block;animation:fadeIn .2s ease}
@keyframes fadeIn{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}

.pp{border:1px solid #EEF0F3;border-radius:8px;padding:14px;margin-bottom:12px}
.pp .hd{display:flex;justify-content:space-between;gap:10px;margin-bottom:4px}
.pp .t{font-weight:700;font-size:15px}.pp .cnt{white-space:nowrap;font-size:12px;color:#C94600;font-weight:700}
.quote{border-left:3px solid #EA5504;background:#FFFAF6;padding:8px 12px;margin:8px 0;border-radius:0 6px 6px 0}
.quote .o{font-style:italic}.quote .z{color:#334155;margin-top:4px}.quote .m{font-size:11px;color:#64748B;margin-top:4px}
.praise .quote{border-left-color:#1A1A1A;background:#F8FAFC}

.prods{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
.prod{border:1px solid #EEF0F3;border-radius:8px;padding:12px;display:flex;flex-direction:column;background:#fff}
.prod img{width:100%;height:145px;object-fit:contain;background:#fff}
.prod .tt{font-size:12px;margin:8px 0;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.prod .meta{font-size:12px;color:#475569;line-height:1.65}.prod .pr{font-weight:800;font-size:16px;margin-bottom:4px}
.sales-hot{display:inline-block;color:#EA5504;font-weight:800;background:#FFF4ED;border:1px solid #FBD2B8;border-radius:4px;padding:0 6px;font-size:12px}
.sales-none{color:#94A3B8}
.prod .btn{margin-top:auto;display:block;text-align:center;background:#1A1A1A;color:#fff;border-radius:6px;padding:6px;font-size:12px;margin-top:8px}
.prod .btn:hover{background:#EA5504;text-decoration:none}
.prod .dups{font-size:11px;color:#64748B;margin-top:6px}

.infer{background:#F8FAFC;border:1px dashed #94A3B8;border-radius:8px;padding:12px 14px;margin:10px 0}
.infer .lbl{font-size:11px;font-weight:700;color:#475569;letter-spacing:1px;margin-bottom:4px}
.ref{font-size:11px;color:#64748B;background:#F1F5F9;border-radius:3px;padding:0 5px;margin-left:4px}

.foot{background:#1A1A1A;color:#94A3B8;text-align:center;padding:24px;font-size:12px;margin-top:20px}
.foot img{height:26px;filter:brightness(0) invert(1);margin-bottom:8px}

/* 小屏自适应 */
@media(max-width:1080px){
  .bottom-layout{grid-template-columns:1fr}
  .side-filter{position:static;max-height:none;order:-1}
  .ff-list{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px}
  .formula-grid,.grade-rules{grid-template-columns:repeat(2,1fr)}
}
@media(max-width:800px){
  .grid2,.formula-grid,.grade-rules{grid-template-columns:1fr}
  .prods{grid-template-columns:repeat(2,1fr)}
  .kpis{grid-template-columns:repeat(3,1fr)}
}
"""

JS = """
function selectSeg(id, scrollToDetail){
  document.querySelectorAll('.ff-item').forEach(el => el.classList.toggle('on', el.dataset.id === id));
  document.querySelectorAll('.pane').forEach(p => p.classList.toggle('on', p.id === 'pane-' + id));
  const curName = document.querySelector('.ff-item.on .ff-name');
  const banner = document.getElementById('activeSegLabel');
  if(curName && banner){ banner.textContent = curName.textContent; }
  if(scrollToDetail){
    const target = document.getElementById('s7');
    if(target){
      const y = target.getBoundingClientRect().top + window.scrollY - 72;
      window.scrollTo({top: y, behavior: 'smooth'});
    }
  }
}

(function initTooltips(){
  const tip = document.getElementById('chartTip');
  if(!tip) return;
  document.querySelectorAll('[data-tip]').forEach(el => {
    el.addEventListener('mouseenter', e => {
      tip.innerHTML = el.getAttribute('data-tip');
      tip.style.display = 'block';
    });
    el.addEventListener('mousemove', e => {
      const left = Math.min(window.innerWidth - 280, e.clientX + 14);
      const top = Math.max(12, e.clientY - 12);
      tip.style.left = left + 'px';
      tip.style.top = top + 'px';
    });
    el.addEventListener('mouseleave', () => { tip.style.display = 'none'; });
  });
})();
"""


def e(x):
    return escape(str(x if x is not None else ""))


def grade_badge(g):
    bg, fg = GRADE_STYLE.get(g, GRADE_STYLE["-"])
    return f'<span class="grade" style="background:{bg};color:{fg}">{e(g)}</span>'


def refs(items):
    return "".join(f'<span class="ref">{e(r)}</span>' for r in items or [])


def money(sym, v):
    return f"{sym}{v:.2f}" if v else "-"


def section(no, title, body, anchor):
    return f'<div class="sec" id="{anchor}"><h2><span class="no">SECTION {no:02d}</span>{e(title)}</h2>{body}</div>'


def render_quote(ev):
    star = f"{ev.get('star'):.0f}星" if ev.get("star") else "?星"
    ver = "认证购买" if ev.get("verified") else "未认证"
    return (f'<div class="quote"><div class="o">“{e(ev.get("quote"))}”</div>'
            + (f'<div class="z">{e(ev.get("quote_zh"))}</div>' if ev.get("quote_zh") else "")
            + f'<div class="m">{star} · {ver} · {e(ev.get("date", ""))[:50]} · '
              f'<a href="{e(ev.get("url"))}" target="_blank">{e(ev.get("asin"))}</a> · 评论ID {e(ev.get("review_id"))}</div></div>')


def render_points(points, cls_name=""):
    if not points:
        return '<p class="muted">无通过原文校验的条目。</p>'
    out = []
    for p in points:
        rate = f"，占该细分已采集评论 {p['mention_rate']:.0%}" if p.get("mention_rate") else ""
        out.append(f'<div class="pp {cls_name}"><div class="hd"><div class="t">{e(p.get("title_zh"))}</div>'
                   f'<div class="cnt">{p["mention_count"]} 条评论提及（1~3星 {p["low_star_mentions"]} 条）{rate}</div></div>'
                   f'<div>{e(p.get("description_zh"))}</div>'
                   + "".join(render_quote(ev) for ev in p["evidence"][:6])
                   + (f'<div class="muted">另有 {len(p["evidence"]) - 6} 条同类引用略</div>' if len(p["evidence"]) > 6 else "")
                   + "</div>")
    return "".join(out)


def render_product(g, sym):
    bs = f"BS #{g['bs_best_rank']}" if g.get("bs_best_rank") else "非榜单"
    if g.get("monthly_sales_lb"):
        sales = f'<span class="sales-hot">月销 {g["monthly_sales_lb"]:,}+</span>'
    else:
        sales = '<span class="sales-none">无月销标签</span>'
    dups = ""
    if len(g["members"]) > 1:
        links = " ".join(f'<a href="{e(m["url"])}" target="_blank">{e(m["asin"])}</a>' for m in g["members"][1:8])
        dups = f'<div class="dups">同款/变体链接 {len(g["members"]) - 1} 个：{links}</div>'
    return (f'<div class="prod"><a href="{e(g["url"])}" target="_blank"><img loading="lazy" src="{e(g.get("image_url"))}" alt=""></a>'
            f'<div class="tt" title="{e(g["title"])}">{e(g["title"])}</div>'
            f'<div class="pr">{money(sym, g.get("price") or 0)}</div>'
            f'<div class="meta">{bs} · {sales}<br>★ {g.get("rating") or "-"} · {g.get("reviews_count") or 0} 条评论 · {e(g["group_id"])}</div>'
            f'{dups}<a class="btn" href="{e(g["url"])}" target="_blank">查看亚马逊详情 ↗</a></div>')


def build_scatter_svg(graded):
    """纯内联 SVG 气泡图：供给占比(X) vs 上榜占比(Y)，气泡大小=月销下限。零外部依赖。"""
    if not graded:
        return '<p class="muted">暂无可绘制数据。</p>'
    W, H = 560, 340
    pl, pr, pt, pb = 54, 24, 24, 48
    pw, ph = W - pl - pr, H - pt - pb

    max_x = max(max(s["supply_share"] * 100 for s in graded), 10.0)
    max_y = max(max(s["bs_share"] * 100 for s in graded), 10.0)
    axis_max = math.ceil(max(max_x, max_y) / 5.0) * 5.0 + 3.0
    max_sales = max(max(s["sales_lb_sum"] for s in graded), 1)

    def sx(v):
        return pl + (v / axis_max) * pw

    def sy(v):
        return pt + ph - (v / axis_max) * ph

    parts = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="供给占比 vs 上榜占比气泡图">']
    # 区域背景（对角线上方=供不应求，下方=供给过剩）
    x0, y0 = sx(0), sy(0)
    xm, ym = sx(axis_max), sy(axis_max)
    parts.append(f'<polygon points="{x0:.1f},{y0:.1f} {x0:.1f},{ym:.1f} {xm:.1f},{ym:.1f}" fill="#FFF7F2" />')
    parts.append(f'<polygon points="{x0:.1f},{y0:.1f} {xm:.1f},{y0:.1f} {xm:.1f},{ym:.1f}" fill="#F8FAFC" />')

    # 网格线与刻度
    step = 5 if axis_max <= 30 else 10
    v = 0
    while v <= axis_max:
        gx, gy = sx(v), sy(v)
        parts.append(f'<line x1="{gx:.1f}" y1="{pt}" x2="{gx:.1f}" y2="{pt+ph}" stroke="#E2E8F0" stroke-width="1"/>')
        parts.append(f'<line x1="{pl}" y1="{gy:.1f}" x2="{pl+pw}" y2="{gy:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        parts.append(f'<text x="{gx:.1f}" y="{pt+ph+16}" text-anchor="middle" font-size="11" fill="#64748B">{int(v)}%</text>')
        parts.append(f'<text x="{pl-8}" y="{gy+4:.1f}" text-anchor="end" font-size="11" fill="#64748B">{int(v)}%</text>')
        v += step

    # 45° 供需平衡虚线
    parts.append(f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{xm:.1f}" y2="{ym:.1f}" stroke="#EA5504" stroke-width="1.5" stroke-dasharray="5,4" opacity="0.7"/>')
    parts.append(f'<text x="{pl+8}" y="{pt+16}" font-size="11" font-weight="700" fill="#C94600">↖ 供不应求（上榜占比 &gt; 供给占比）</text>')
    parts.append(f'<text x="{pl+pw-8}" y="{pt+ph-10}" text-anchor="end" font-size="11" font-weight="700" fill="#64748B">供给过剩 / 内卷（供给多但上榜少）↘</text>')

    # 坐标轴标题
    parts.append(f'<text x="{pl + pw/2:.1f}" y="{H-8}" text-anchor="middle" font-size="12" font-weight="600" fill="#334155">供给占比（搜索结果占比 %）</text>')
    parts.append(f'<text x="15" y="{pt + ph/2:.1f}" text-anchor="middle" font-size="12" font-weight="600" fill="#334155" transform="rotate(-90 15 {pt + ph/2:.1f})">上榜占比（Best Seller 占比 %）</text>')

    # 气泡（从大到小画，避免大气泡盖住小气泡）
    ordered = sorted(graded, key=lambda item: item["sales_lb_sum"], reverse=True)
    for s in ordered:
        cx = sx(s["supply_share"] * 100)
        cy = sy(s["bs_share"] * 100)
        r = 7 + 17 * ((s["sales_lb_sum"] / max_sales) ** 0.5)
        color = "#EA5504" if s["grade"] == "S" else ("#1A1A1A" if s["grade"] == "A" else ("#F97316" if s["grade"] == "B" else "#94A3B8"))
        tip = e(
            f'<b>{s["id"]} {s["name_zh"]}</b>（{s["grade"]}级 · 综合分 {s["score"]}）<br>'
            f'供给占比：{s["supply_share"]:.1%}（{s["supply_count"]}组）<br>'
            f'上榜占比：{s["bs_share"]:.1%}（{s["bs_count"]}组）<br>'
            f'需求指数：{s["demand_index"]} ｜ 月销下限：{s["sales_lb_sum"]:,}+<br>'
            f'<span style="color:#FF8533">点击查看该细分详情 →</span>'
        )
        parts.append(
            f'<g class="bubble-pt" data-tip="{tip}" onclick="selectSeg(\'{e(s["id"])}\', true)">'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{color}" fill-opacity="0.72" stroke="{color}" stroke-width="1.5"/>'
            f'<text x="{cx:.1f}" y="{cy+3.5:.1f}" text-anchor="middle" font-size="10" font-weight="700" fill="#FFFFFF" pointer-events="none">{e(s["id"])}</text>'
            f'</g>'
        )
    parts.append("</svg>")
    return f'<div class="svg-wrap">{"".join(parts)}</div>'


def build_bar_svg(graded):
    """纯内联 SVG 综合分排名水平柱状图。零外部依赖。"""
    if not graded:
        return '<p class="muted">暂无可绘制数据。</p>'
    ordered = sorted(graded, key=lambda s: (s["score"] or 0), reverse=True)
    row_h = 26
    pt, pb, pl, pr = 12, 24, 178, 62
    W = 560
    H = pt + pb + row_h * len(ordered)
    pw = W - pl - pr

    parts = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="细分综合分排名柱状图">']
    # 垂直刻度辅助线
    for tick in (0.0, 0.25, 0.5, 0.75, 1.0):
        tx = pl + tick * pw
        parts.append(f'<line x1="{tx:.1f}" y1="{pt}" x2="{tx:.1f}" y2="{H-pb}" stroke="#E2E8F0" stroke-width="1" stroke-dasharray="3,3"/>')
        parts.append(f'<text x="{tx:.1f}" y="{H-6}" text-anchor="middle" font-size="10" fill="#64748B">{tick:.2f}</text>')

    for idx, s in enumerate(ordered):
        y = pt + idx * row_h
        score = s["score"] or 0.0
        bw = max(2.0, score * pw)
        color = "#EA5504" if s["grade"] == "S" else ("#1A1A1A" if s["grade"] == "A" else ("#FB923C" if s["grade"] == "B" else "#94A3B8"))
        short_name = s["name_zh"][:10] + ("…" if len(s["name_zh"]) > 10 else "")
        label = f'{s["id"]} {short_name}'
        tip = e(
            f'<b>{s["id"]} {s["name_zh"]}</b>（{s["grade"]}级）<br>'
            f'综合分：{score:.2f} ｜ 需求指数：{s["demand_index"]}<br>'
            f'上榜：{s["bs_count"]}组 / 供给：{s["supply_count"]}组 ｜ 月销：{s["sales_lb_sum"]:,}+<br>'
            f'<span style="color:#FF8533">点击查看该细分详情 →</span>'
        )
        parts.append(f'<g class="bar-row" data-tip="{tip}" onclick="selectSeg(\'{e(s["id"])}\', true)">')
        parts.append(f'<text x="{pl-8}" y="{y+16}" text-anchor="end" font-size="11.5" fill="#1E293B" font-weight="600">{e(label)}</text>')
        parts.append(f'<rect x="{pl}" y="{y+5}" width="{pw}" height="15" rx="3" fill="#F1F5F9"/>')
        parts.append(f'<rect class="bar-fill" x="{pl}" y="{y+5}" width="{bw:.1f}" height="15" rx="3" fill="{color}"/>')
        parts.append(f'<text x="{pl+bw+6:.1f}" y="{y+16}" font-size="11" font-weight="700" fill="{color}">{score:.2f} ({e(s["grade"])})</text>')
        parts.append('</g>')
    parts.append("</svg>")
    return f'<div class="svg-wrap">{"".join(parts)}</div>'


def build_formula_html():
    """用通俗易懂的商业语言展示分级打分逻辑，替代技术代码注释。"""
    return """
<h3>分级打分规则（一句话看懂怎么评 S/A/B/C）</h3>
<div class="formula-box">
  <p class="formula-intro">
    我们把所有细分品类放在一起横向 PK，按 <b>4 个商业维度</b>的相对排名（0~1 分，排第一得 1 分，排最后接近 0 分）加权算出 <b>综合分（满分 1.00）</b>：
  </p>
  <div class="formula-grid">
    <div class="f-card">
      <div class="f-pct">35%</div>
      <div class="f-name">热销上榜占比</div>
      <div class="f-desc">该细分在 Best Seller 榜单里占了多少席位——<b>代表“现在卖得有多火”</b>。</div>
    </div>
    <div class="f-card">
      <div class="f-pct">30%</div>
      <div class="f-name">月销体量占比</div>
      <div class="f-desc">该细分所有商品“近一月销量下限”合计占比——<b>代表“真实出货规模”</b>。</div>
    </div>
    <div class="f-card">
      <div class="f-pct">20%</div>
      <div class="f-name">供需紧缺度（需求指数）</div>
      <div class="f-desc"><b>上榜占比 ÷ 供给占比</b>。大于 1 说明卖得好但卖家还不多（供不应求）；小于 0.5 说明卖家扎堆内卷。</div>
    </div>
    <div class="f-card">
      <div class="f-pct">15%</div>
      <div class="f-name">历史评论总量</div>
      <div class="f-desc">该细分累计评论数总和——<b>代表“市场需求是否长期稳定”</b>，防止短期冲榜误判。</div>
    </div>
  </div>
  <div class="grade-rules">
    <div class="gr-item"><span class="grade" style="background:#EA5504;color:#fff">S</span><span>综合分 ≥ 0.75 且至少 3 组上榜（核心基本盘/头部大机会）</span></div>
    <div class="gr-item"><span class="grade" style="background:#1A1A1A;color:#fff">A</span><span>综合分 ≥ 0.50 且至少 1 组上榜（高景气/主力成长赛道）</span></div>
    <div class="gr-item"><span class="grade" style="background:#FFF4ED;color:#EA5504">B</span><span>综合分 ≥ 0.25（中坚/特色或已开始内卷的细分）</span></div>
    <div class="gr-item"><span class="grade" style="background:#E5E7EB;color:#475569">C</span><span>综合分 &lt; 0.25（小众长尾或低转化细分）</span></div>
  </div>
</div>"""


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--title", required=True, help="品类中文名，如 英国站台灯")
    ap.add_argument("--out", required=True, help="输出 HTML 路径")
    ap.add_argument("--products-per-segment", type=int, default=12)
    args = ap.parse_args()
    run = Path(args.run_dir)

    gdata = load_json(run / "groups.json")
    meta = gdata["meta"]
    groups = {g["group_id"]: g for g in gdata["groups"]}
    tax = load_json(run / "taxonomy.json")
    sdata = load_json(run / "segments.json")
    segs = sdata["segments"]
    pv = load_json(run / "pain_points_verified.json")["segments"]
    ins = load_json(run / "insights.json", {})
    sym = meta.get("symbol", "")
    n_asin = sum(len(g["members"]) for g in groups.values())
    n_rev = sum(len(g.get("reviews", [])) for g in groups.values())
    logo = base64.b64encode((ASSETS / "howstoday_logo_orange.png").read_bytes()).decode()

    in_scope_segs = [s for s in segs if s["n_groups"] and s["id"] != "OTHER" and s["in_scope"]]
    graded = [s for s in segs if s["graded"] and s["n_groups"]]

    # ---------- 01 核心结论
    if ins.get("executive_summary"):
        body1 = "<ul>" + "".join(
            f'<li style="margin-bottom:8px">{e(it.get("text_zh"))}{refs(it.get("based_on"))}</li>'
            for it in ins["executive_summary"]
        ) + "</ul>"
        body1 += '<p class="muted">灰色标签为该结论对应的数据依据（细分 ID / 痛点 ID / 指标名）。</p>'
    else:
        body1 = '<p class="muted">未提供 insights.json，本节为空。</p>'

    # ---------- 02 方法与局限 + 通俗分级说明
    body2 = f"""
<div class="grid2"><div class="card"><h3 style="margin-top:0">数据来源</h3><ul>
<li>站点：{e(meta.get('marketplace'))}（{e(meta.get('domain'))}），采集时间 {e(meta.get('collected_at'))}</li>
<li>“卖得好”样本：Best Seller 榜单节点 {len(meta.get('bestseller_urls', []))} 个（每个 Top100）：{"、".join(f'<a href="{e(u)}" target="_blank">节点{i + 1}</a>' for i, u in enumerate(meta.get('bestseller_urls', [])))}</li>
<li>“整体供给”样本：关键词 {e("、".join(meta.get('keywords', [])))}，各取搜索结果前 {e(meta.get('search_pages'))} 页</li>
<li>原始 ASIN {n_asin} 个 → 去重后产品组 {len(groups)} 个（已合并同父 ASIN 变体与同款换链接）</li>
<li>真实评论 {n_rev} 条（详情页可见部分）</li></ul></div>
<div class="card"><h3 style="margin-top:0">数据局限（请结合判断）</h3><ul>
<li>仅采集详情页直接展示的约 8~14 条评论，差评样本偏少；痛点“提及数”为已采集评论中的真实计数，不代表全量比例。</li>
<li>月销数据来自亚马逊“过去一个月购买 X+”标签，为保守下限值且并非每个商品都有，仅用于细分间相对比较。</li>
<li>Best Seller 榜单为采集时点的快照，会随季节与促销活动波动。</li>
<li>所有产品归类均有原文依据并经脚本校验；所有痛点与认可点引用均已逐字比对评论原文通过。</li>
<li>灰底虚线框中的“分析与开发建议”为基于数据的商业推断，非用户原话。</li></ul></div></div>
{build_formula_html()}"""

    # ---------- 03 分类体系
    by_l1 = {}
    for s in in_scope_segs:
        by_l1.setdefault(s["level1"] or "其他", []).append(s)
    tree = ['<div class="tree">', f'<p>{e(tax.get("dimension_logic", ""))}</p>']
    for l1, items in by_l1.items():
        tree.append(f'<div class="l1">{e(l1)} <span class="muted">({sum(i["n_groups"] for i in items)} 组)</span></div>')
        for s in items:
            tree.append(
                f'<div class="l2">{grade_badge(s["grade"])} '
                f'<a href="#s7" onclick="selectSeg(\'{e(s["id"])}\', true)" style="font-weight:700">{e(s["id"])} {e(s["name_zh"])}</a>'
                f' <span class="muted">{s["n_groups"]} 组 / {s["n_asins"]} 个链接</span><br>'
                f'<span class="muted">{e(s["definition"])}</span></div>'
            )
    tree.append("</div>")
    body3 = "".join(tree)

    # ---------- 04 分级总览（表格 + 离线必显内联 SVG 双图）
    rows = []
    for s in in_scope_segs:
        link_html = f'<a href="#s7" onclick="selectSeg(\'{e(s["id"])}\', true)"><b>{e(s["id"])} {e(s["name_zh"])}</b></a>'
        flags_html = "".join(f'<span class="flag">{e(f)}</span>' for f in s["flags"])
        rows.append(
            f'<tr><td>{grade_badge(s["grade"])}</td><td class="col-seg">{link_html}</td>'
            f'<td class="num">{s["score"] if s["score"] is not None else "-"}</td><td class="num">{s["n_groups"]}</td>'
            f'<td class="num">{s["bs_count"]}（Top20: {s["bs_top20"]}）</td><td class="num">{s["supply_count"]}</td>'
            f'<td class="num">{s["bs_share"]:.0%} / {s["supply_share"]:.0%}</td><td class="num">{s["demand_index"]}</td>'
            f'<td class="num">{s["sales_lb_sum"]:,}+</td><td class="num">{s["reviews_sum"]:,}</td><td class="num">{s["rating_avg"] or "-"}</td>'
            f'<td class="num">{money(sym, s["price_p25"])}~{money(sym, s["price_p75"])}</td>'
            f'<td class="col-flags"><div class="flags-wrap">{flags_html}</div></td></tr>'
        )
    scatter_svg = build_scatter_svg(graded)
    bar_svg = build_bar_svg(graded)
    body4 = (
        '<div style="overflow-x:auto"><table><tr><th>级</th><th>细分（点击直达详情）</th><th>综合分</th><th>产品组</th><th>上榜组</th><th>供给组</th>'
        '<th>上榜占比/供给占比</th><th>需求指数</th><th>月销下限合计</th><th>评论总量</th><th>加权评分</th><th>主流价格带</th><th>提示</th></tr>'
        + "".join(rows) + "</table></div>"
        '<div class="grid2" style="margin-top:20px">'
        '<div class="card"><h3 style="margin-top:0">供给占比 vs 上榜占比（气泡大小 = 月销下限）</h3>'
        '<p class="muted">橙色虚线上方 = 供不应求/卖得好；下方 = 供给扎堆/卖不动。鼠标悬停看详情，点击气泡直达细分。</p>'
        f'{scatter_svg}</div>'
        '<div class="card"><h3 style="margin-top:0">综合分排名（满分 1.00）</h3>'
        '<p class="muted">按综合分从高到低排序，点击任意柱条可切换下方细分详情。</p>'
        f'{bar_svg}</div></div>'
    )

    # ---------- 05 卖得好 / 卖得不好
    good = [s for s in graded if s["grade"] in ("S", "A")]
    bad = [s for s in graded if s["grade"] == "C" or any("供给过剩" in f for f in s["flags"])]

    def mini(lst):
        if not lst:
            return '<p class="muted">无</p>'
        return "<ul>" + "".join(
            f'<li style="margin-bottom:6px">{grade_badge(s["grade"])} '
            f'<a href="#s7" onclick="selectSeg(\'{e(s["id"])}\', true)"><b>{e(s["name_zh"])}</b></a>：'
            f'上榜 {s["bs_count"]} 组、供给 {s["supply_count"]} 组、需求指数 {s["demand_index"]}、月销下限 {s["sales_lb_sum"]:,}+ '
            f'{"".join(f"<span class=flag>{e(f)}</span>" for f in s["flags"])}</li>'
            for s in lst
        ) + "</ul>"

    body5 = (
        f'<div class="grid2"><div class="card"><h3 style="margin-top:0">卖得好的细分（S / A 级）</h3>{mini(good)}</div>'
        f'<div class="card"><h3 style="margin-top:0">卖得不好或内卷的细分（C 级 / 供给过剩）</h3>{mini(bad)}</div></div>'
    )

    # ---------- 06 产品开发优先级（归入上半部分“全局总结”）
    if ins.get("development_priorities"):
        body6 = "".join(
            f'<div class="infer"><div class="lbl">推断 · 优先级 {i + 1}</div><b>{e(d.get("title_zh"))}</b>'
            f'<p style="margin:6px 0">{e(d.get("text_zh"))}</p>{refs(d.get("based_on"))}</div>'
            for i, d in enumerate(ins["development_priorities"])
        )
    else:
        body6 = '<p class="muted">未提供。</p>'

    # ---------- 下半部分 07 细分详情 + 右侧悬浮筛选栏（不显示跨细分共性痛点，不显示附录）
    ff_items, panes = [], []
    ins_seg = ins.get("segments", {})
    first_seg_label = f'{in_scope_segs[0]["id"]} {in_scope_segs[0]["name_zh"]}' if in_scope_segs else ""
    for i, s in enumerate(in_scope_segs):
        sid = s["id"]
        on = " on" if i == 0 else ""
        ff_items.append(
            f'<button type="button" class="ff-item{on}" data-id="{e(sid)}" onclick="selectSeg(\'{e(sid)}\', true)">'
            f'{grade_badge(s["grade"])}'
            f'<div class="ff-main">'
            f'<div class="ff-name">{e(sid)} {e(s["name_zh"])}</div>'
            f'<div class="ff-meta"><span>上榜 {s["bs_count"]}</span><span>供给 {s["supply_count"]}</span><span>指数 {s["demand_index"]}</span></div>'
            f'<span class="ff-cur">当前查看中</span>'
            f'</div></button>'
        )
        blk = pv.get(sid, {})
        isg = ins_seg.get(sid, {})
        kpis = [
            ("等级 / 综合分", f'{s["grade"]} / {s["score"] if s["score"] is not None else "-"}'),
            ("产品组 / 链接", f'{s["n_groups"]} / {s["n_asins"]}'),
            ("上榜组（Top20）", f'{s["bs_count"]}（{s["bs_top20"]}）'),
            ("需求指数", s["demand_index"]),
            ("月销下限合计", f'{s["sales_lb_sum"]:,}+'),
            ("主流价格带", f'{money(sym, s["price_p25"])}~{money(sym, s["price_p75"])}'),
        ]
        kp = '<div class="kpis">' + "".join(
            f'<div class="kpi"><div class="v">{e(v)}</div><div class="k">{e(k)}</div></div>' for k, v in kpis
        ) + "</div>"
        verdict = ""
        if isg.get("verdict_zh") or isg.get("recommendations"):
            verdict = (
                '<div class="infer"><div class="lbl">分析与开发建议（基于数据的推断，非用户原话）</div>'
                + (f'<p style="margin:6px 0">{e(isg.get("verdict_zh"))}</p>' if isg.get("verdict_zh") else "")
                + '<ul style="margin:6px 0 0;padding-left:20px">'
                + "".join(f'<li>{e(r.get("text_zh"))}{refs(r.get("based_on"))}</li>' for r in isg.get("recommendations", []))
                + "</ul></div>"
            )
        prods = "".join(render_product(groups[g], sym) for g in s["group_ids"][: args.products_per_segment])
        more = ""
        if len(s["group_ids"]) > args.products_per_segment:
            rest = s["group_ids"][args.products_per_segment:]
            more = (
                '<details style="margin-top:12px"><summary style="cursor:pointer;color:#EA5504;font-weight:600">展开其余 '
                + str(len(rest)) + ' 个产品组</summary>'
                '<table style="margin-top:8px"><tr><th>组</th><th>标题</th><th>价格</th><th>榜单</th><th>月销</th><th>评论</th></tr>'
                + "".join(
                    f'<tr><td>{e(g)}</td><td><a href="{e(groups[g]["url"])}" target="_blank">{e(groups[g]["title"][:90])}</a></td>'
                    f'<td class="num">{money(sym, groups[g]["price"])}</td><td class="num">{groups[g]["bs_best_rank"] or "-"}</td>'
                    f'<td class="num">' + (f'<span class="sales-hot">{groups[g]["monthly_sales_lb"]:,}+</span>' if groups[g]["monthly_sales_lb"] else "-") + f'</td><td class="num">{groups[g]["reviews_count"]}</td></tr>'
                    for g in rest
                ) + "</table></details>"
            )
        panes.append(
            f'<div class="pane{on}" id="pane-{e(sid)}"><a id="seg-{e(sid)}"></a>'
            f'<h3 style="margin-top:0;font-size:18px">{grade_badge(s["grade"])} {e(sid)} {e(s["name_zh"])} '
            f'<span class="muted">{e(s["level1"])} / {e(s["level2"])}</span></h3>'
            f'<p class="muted" style="margin:6px 0">{e(s["definition"])}</p>'
            f'{"".join(f"<span class=flag>{e(f)}</span>" for f in s["flags"])}{kp}{verdict}'
            f'<h3>用户痛点（已采集评论 {blk.get("reviews_available", 0)} 条，引用均已逐字校验）</h3>{render_points(blk.get("pain_points"))}'
            f'<h3>用户认可点</h3>{render_points(blk.get("praises"), "praise")}'
            f'<h3>代表产品（按榜单名次 → 月销 → 评论数排序，已去重）</h3><div class="prods">{prods}</div>{more}</div>'
        )

    body7 = (
        f'<div class="active-banner"><span>当前正在查看：<b id="activeSegLabel">{e(first_seg_label)}</b></span>'
        '<span>👉 在页面<b>右侧悬浮筛选栏</b>点击任意细分，即可随时切换本区域的痛点、认可点与代表产品</span></div>'
        + "".join(panes)
    )

    side_filter = (
        '<aside class="side-filter" id="sideFilter" aria-label="细分品类筛选栏">'
        '<div class="ff-head">'
        '<div class="ff-title">🎯 细分品类筛选器</div>'
        '<div class="ff-sub">点击下方任意品类，联动切换左侧详情</div>'
        '</div>'
        f'<div class="ff-list">{"".join(ff_items)}</div>'
        '</aside>'
    )

    part_top = (
        '<div class="part-banner"><b>上半部分 · 品类全局总览与战略结论</b>'
        '<span class="part-tip">大盘结论 · 分级规则 · 供需图表 · 开发优先级</span></div>'
        + section(1, "核心结论", body1, "s1")
        + section(2, "研究方法、分级规则与数据局限", body2, "s2")
        + section(3, "品类分类体系", body3, "s3")
        + section(4, "细分分级总览", body4, "s4")
        + section(5, "卖得好 vs 卖得不好", body5, "s5")
        + section(6, "产品开发优先级", body6, "s6")
    )
    part_bottom = (
        '<div class="part-banner part-b"><b>下半部分 · 单一细分深度详情（右侧筛选联动）</b>'
        '<span class="part-tip">点击右侧筛选器即可随时切换查看不同细分</span></div>'
        + f'<div class="bottom-layout"><div class="bottom-main">{section(7, "细分详情：痛点、认可点与代表产品", body7, "s7")}</div>{side_filter}</div>'
    )

    html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(args.title)} · 亚马逊品类研究报告</title><style>{CSS}</style></head><body>
<div class="nav"><img src="data:image/png;base64,{logo}" alt="HOWSTODAY"><span class="tag">EXTRAORDINARY EXPERIENCE OF HOME</span>
<div class="links"><a href="#s1">结论</a><a href="#s2">分级规则</a><a href="#s3">分类</a><a href="#s4">分级与图表</a><a href="#s6">开发优先级</a><a href="#s7">细分详情</a></div></div>
<div class="hero"><div class="hero-inner"><h1>{e(args.title)} · 亚马逊品类研究报告</h1><div class="sub">{e(tax.get("target_scope", ""))}</div>
<div class="chips"><span class="chip">站点 <b>{e(meta.get("marketplace"))}</b></span><span class="chip">原始链接 <b>{n_asin}</b></span>
<span class="chip">去重后产品组 <b>{len(groups)}</b></span><span class="chip">细分 <b>{len(graded)}</b></span>
<span class="chip">真实评论 <b>{n_rev}</b></span><span class="chip">采集 <b>{e(str(meta.get("collected_at", ""))[:10])}</b></span>
<span class="chip">生成 <b>{datetime.now():%Y-%m-%d}</b></span></div></div></div>
<div class="page-body">{part_top}{part_bottom}</div>
<div class="chart-tip" id="chartTip"></div>
<div class="foot"><img src="data:image/png;base64,{logo}" alt=""><div>宁波昊特赛进出口有限公司 · HOWSTODAY GLOBAL · www.howstoday.com</div></div>
<script>{JS}</script></body></html>"""
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"HTML report -> {out}")


if __name__ == "__main__":
    main()
