#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
batch_09 报告生成器：根据逐家调研得到的结构化数据，渲染符合 company-insight 规范的
单文件自包含 HTML 报告。模板 CSS/JS 来自 skill 的 report-template.html。
用法：python gen_batch.py <json数据文件> <输出html路径>
"""
import json, sys, html, os, re

def esc(s):
    return html.escape(str(s if s is not None else ""), quote=True)

def meta(name, content):
    return f'  <meta name="{esc(name)}" content="{esc(content)}">'

def row(k, v):
    return f'<tr><th>{esc(k)}</th><td>{esc(v) if v not in (None,"") else "—"}</td></tr>'

def h2(id_, t):
    return f'<h2 id="{id_}">{esc(t)}</h2>'

def p(text):
    return f"<p>{esc(text)}</p>"

def bullets(items):
    if not items:
        return "<p>暂无可靠公开信息。</p>"
    lis = "".join(f"<li>{esc(i)}</li>" for i in items)
    return f"<ul>{lis}</ul>"

def sources(items):
    if not items:
        return "<p>暂无。</p>"
    lis = "".join(
        f'<li><a href="{esc(u)}" target="_blank" rel="noopener">{esc(t)}</a></li>'
        for t, u in items
    )
    return f"<ul>{lis}</ul>"

# 54 标准品类名（来自公司洞察报告规范）
STANDARD_CATEGORIES = [
    "园林工具","五金工具及耗材","户外及园艺用品","个人护理及美妆","餐厨用具及收纳","家居清洁及日用品",
    "家纺及床上用品","宠物用品","家居收纳及置物","五金及建筑耗材","文具及办公用品","运动健身装备",
    "玩具及婴童用品","数码电子及配件","汽车汽配及养护","照明及电工","卫浴及管道","厨房及大家电",
    "暖通及环境电器","商用及专业设备","生鲜及食品","酒水饮料","烘焙及面食","调味品及干货",
    "服装鞋帽及配饰","箱包及旅行用品","安全防护及劳保","工业及MRO","新能源及储能","自行车及骑行",
    "建材及装饰材料","智能家居及安防","美妆及个护设备","家俱及坐具","儿童及母婴","灯饰及光源",
    "农机及园艺机械","商超及便利","电动两轮车","茶咖及冲调","乐器及影音","户外露营及运动","宠物食品及医疗",
    "文具及学生","礼品及节庆","保健及康复","厨房小电","清洁电器","VR及游戏","太阳能及光伏","工具及测量",
    "商用照明及工程","安防监控及报警",
]

def guess_category(cn_products):
    # 简单关键词匹配到标准品类
    text = (cn_products or "").lower()
    mapping = [
        ("照明", ["照明产品"]),
        ("灯", ["照明产品"]),
        ("光源", ["照明产品"]),
        ("led", ["照明产品"]),
        ("电工", ["电子电气产品"]),
        ("电气", ["电子电气产品"]),
        ("卫浴", ["卫浴设备"]),
        ("管道", ["卫浴设备"]),
        ("厨房", ["餐厨器皿"]),
        ("家电", ["家用电器"]),
        ("工具", ["工具"]),
        ("五金", ["五金"]),
        ("汽配", ["汽车配件"]),
        ("汽车", ["汽车配件"]),
        ("新能源", ["新能源"]),
        ("太阳能", ["新能源"]),
        ("储能", ["新能源"]),
        ("建材", ["建筑及装饰材料"]),
        ("家具", ["家具"]),
        ("家居", ["家居用品"]),
        ("宠物", ["宠物用品"]),
        ("玩具", ["玩具"]),
        ("数码", ["电子消费品及信息产品"]),
        ("电子", ["电子消费品及信息产品"]),
        ("户外", ["园林用品"]),
        ("园艺", ["园林用品"]),
        ("露营", ["体育及旅游休闲用品"]),
        ("运动", ["体育及旅游休闲用品"]),
        ("健身", ["体育及旅游休闲用品"]),
        ("安防", ["电子电气产品"]),
        ("清洁", ["家居用品"]),
        ("个护", ["个人护理用具"]),
        ("美妆", ["个人护理用具"]),
        ("文具", ["办公文具"]),
        ("服装", ["男女装"]),
        ("食品", ["食品"]),
        ("酒", ["食品"]),
        ("医疗", ["医药保健品及医疗器械"]),
        ("保健", ["医药保健品及医疗器械"]),
        ("箱包", ["箱包"]),
        ("鞋", ["鞋"]),
        ("礼品", ["礼品及赠品"]),
        ("节日", ["节日用品"]),
        ("纺织", ["家用纺织品"]),
    ]
    found = []
    for kw, cats in mapping:
        if kw in text:
            for c in cats:
                if c not in found:
                    found.append(c)
    return found[:3] if found else ["家居用品"]

TEMPLATE_HEAD = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
"""

# 完整 CSS 来自 report-template.html
CSS = open(os.path.join(os.path.dirname(__file__), "..", "assets", "report-template.html"), encoding="utf-8").read()
# 提取 <style> ... </style> 与 <script> ... </script> 区块
def extract_block(text, tag):
    m = re.search(r"<" + tag + r"[^>]*>([\s\S]*?)</" + tag + r">", text, re.IGNORECASE)
    return m.group(0) if m else ""

def build(data):
    company = data["company_name"]
    cn = data.get("cn_name", company)
    country = data["country"]
    region_map = {
        "意大利":"欧洲","阿联酋":"中东","阿富汗":"中亚","韩国":"东亚","澳大利亚":"大洋洲","俄罗斯":"东欧/中亚",
        "巴西":"南美","南非":"非洲","荷兰":"欧洲","加拿大":"北美","黎巴嫩":"中东","德国":"欧洲","比利时":"欧洲",
        "英国":"欧洲","法国":"欧洲","摩洛哥":"非洲","波兰":"欧洲","美国":"北美","新加坡":"东南亚","阿根廷":"南美",
        "丹麦":"欧洲","菲律宾":"东南亚",
    }
    region = data.get("region") or region_map.get(country, "全球")
    products_cn = data.get("products_cn") or ""
    cats = data.get("categories") or guess_category(products_cn + " " + (data.get("business_scope","") or ""))
    cats_str = ", ".join(cats)
    summary = data.get("summary","")
    location = data.get("location","")
    founded = data.get("founded","")
    employees = data.get("employees","")
    website = data.get("website","")
    role = data.get("role","")
    biz = data.get("business_scope","")
    products = data.get("products","")
    channels = data.get("channels","")
    buyers = data.get("buyers","")
    financials = data.get("financials","")
    compliance = data.get("compliance","")
    procurement = data.get("procurement","")
    strategy = data.get("strategy","")
    opp = data.get("opportunity","")
    risks = data.get("risks","")
    sources_list = data.get("sources",[])

    # 图表数据
    radar = data.get("radar", [3,3,3,3,3,3])
    bars = data.get("bars", [])
    bars = bars if bars else [
        ("财务稳健", 3),("渠道控制", 3),("采购透明度", 3),
        ("舆情健康", 3),("出口合规", 3),("品类专业度", 3),
    ]
    radar_labels = ["财务稳健","渠道控制","采购透明度","舆情健康","出口合规","品类专业度"]
    bar_labels = [b[0] for b in bars]
    bar_vals = [b[1] for b in bars]
    sankey = data.get("sankey", {"nodes":["中国供应商","目标客户","终端市场"],"links":[["中国供应商","目标客户",60],["目标客户","终端市场",100]]})

    title = f"{cn}（{country}）企业战略洞察报告"
    slug = re.sub(r"[^A-Za-z0-9]+","-", company.lower()).strip("-")

    head = TEMPLATE_HEAD
    head += meta("description", summary)
    head += meta("keywords", f"{company}, {country}, 企业洞察, 客户调研, {cats_str}")
    head += meta("author", "Company Insight")
    head += meta("summary", summary)
    head += meta("company_name", company)
    head += meta("company_aliases", data.get("aliases", company))
    head += meta("company_website", website or "")
    head += meta("category", cats_str)
    head += meta("competitors", data.get("competitors", "—"))
    head += meta("channels", channels or "—")
    head += meta("suppliers", data.get("suppliers", "—"))
    head += meta("customers", buyers or "—")
    head += meta("sister_parents", data.get("sister_parents", "—"))
    head += meta("regions", f"{region}, {country}")
    head += meta("products", cats_str)
    head += f"<title>{esc(title)}</title>\n"
    head += extract_block(CSS, "style")
    head += "</head>\n<body>\n"

    body = ""
    body += f'<div class="page">\n'
    body += f'<header class="report-header">\n'
    body += f'<div class="header-top">\n'
    body += f'<h1>{esc(title)}</h1>\n'
    body += f'<div class="company-meta">\n'
    body += f'<span class="tag">{esc(region)}</span>\n'
    body += f'<span class="tag">{esc(country)}</span>\n'
    body += f'<span class="tag">{esc(cats_str)}</span>\n'
    body += f'</div></div>\n'
    body += f'<div class="header-sub">\n'
    body += f'<span>客户简称：{esc(company)}</span>\n'
    if location: body += f'<span>总部/布局：{esc(location)}</span>\n'
    if founded: body += f'<span>成立：{esc(founded)}</span>\n'
    if website: body += f'<span>官网：<a href="{esc(website)}" target="_blank" rel="noopener">{esc(website)}</a></span>\n'
    body += f'</div></header>\n'

    # 执行摘要
    body += '<section class="section">\n'
    body += h2("exec", "执行摘要")
    body += p(summary)
    body += '</section>\n'

    # 1 企业基础与角色
    body += '<section class="section">\n'
    body += h2("basic", "一、企业基础与渠道角色")
    body += '<table class="info-table">\n<tbody>\n'
    body += row("公司全称", cn)
    body += row("客户国家", country)
    body += row("总部/布局", location)
    body += row("成立时间", founded)
    body += row("员工规模", employees)
    body += row("官网", website)
    body += row("渠道角色", role)
    body += row("经营范围", biz)
    body += '</tbody></table>\n'
    body += '</section>\n'

    # 2 主营产品与品类
    body += '<section class="section">\n'
    body += h2("product", "二、主营产品与标准品类映射")
    body += p(products)
    body += f'<p>映射至 GTB 标准品类：<strong>{esc(cats_str)}</strong></p>\n'
    body += '</section>\n'

    # 3 渠道与下游
    body += '<section class="section">\n'
    body += h2("channel", "三、渠道网络与下游客户")
    body += p(channels)
    body += p(buyers)
    body += '</section>\n'

    # 4 财务穿透
    body += '<section class="section">\n'
    body += h2("finance", "四、财务穿透与经营信号")
    body += p(financials)
    body += '</section>\n'

    # 5 舆情
    body += '<section class="section">\n'
    body += h2("sentiment", "五、舆情与品牌健康")
    body += p(data.get("sentiment", "暂无显著负面舆情；公开渠道以产品与渠道信息为主。"))
    body += '</section>\n'

    # 6 合规
    body += '<section class="section">\n'
    body += h2("compliance", "六、出口准入与合规")
    body += p(compliance)
    body += '</section>\n'

    # 7 采购
    body += '<section class="section">\n'
    body += h2("procurement", "七、采购逻辑与供应商策略")
    body += p(procurement)
    body += '</section>\n'

    # 8 战略
    body += '<section class="section">\n'
    body += h2("strategy", "八、战略研判")
    body += p(strategy)
    body += '</section>\n'

    # 图表
    body += '<section class="section">\n'
    body += h2("chart", "九、能力雷达与渠道流向")
    body += '<div class="chart-grid">\n'
    body += '<div class="chart-card"><div class="chart-title">综合能力雷达</div><div id="radarChart" class="chart-box"></div></div>\n'
    body += '<div class="chart-card"><div class="chart-title">维度评分</div><div id="barChart" class="chart-box"></div></div>\n'
    body += '</div>\n'
    body += '<div class="chart-card"><div class="chart-title">采购—分销—终端流向</div><div id="sankeyChart" class="chart-box"></div></div>\n'
    body += f'''
<script>
var RADAR_LABELS = {json.dumps(radar_labels, ensure_ascii=False)};
var RADAR_DATA = {json.dumps(radar, ensure_ascii=False)};
var BAR_LABELS = {json.dumps(bar_labels, ensure_ascii=False)};
var BAR_DATA = {json.dumps(bar_vals, ensure_ascii=False)};
var SANKEY_NODES = {json.dumps(sankey["nodes"], ensure_ascii=False)};
var SANKEY_LINKS = {json.dumps(sankey["links"], ensure_ascii=False)};
</script>
'''
    body += '</section>\n'

    # 10 机会与风险
    body += '<section class="section">\n'
    body += h2("opp", "十、机会与风险")
    body += f'<h3>合作机会</h3>{bullets(opp.split("|") if isinstance(opp,str) else opp)}\n'
    body += f'<h3>风险提示</h3>{bullets(risks.split("|") if isinstance(risks,str) else risks)}\n'
    body += '</section>\n'

    # 来源
    body += '<section class="section">\n'
    body += h2("src", "参考来源（可查证）")
    body += sources(sources_list)
    body += '</section>\n'

    body += '</div>\n'  # page

    # JS
    body += extract_block(CSS, "script")
    body += """
<script>
document.addEventListener('DOMContentLoaded', function(){
  if (typeof echarts === 'undefined') return;
  var radar = echarts.init(document.getElementById('radarChart'));
  radar.setOption({
    tooltip:{},
    radar:{ indicator: RADAR_LABELS.map(function(n){return {name:n, max:5};}) },
    series:[{type:'radar', data:[{value:RADAR_DATA, areaStyle:{opacity:0.25}}]}]
  });
  var bar = echarts.init(document.getElementById('barChart'));
  bar.setOption({
    tooltip:{}, grid:{left:80,right:20,top:20,bottom:20},
    xAxis:{type:'value', max:5}, yAxis:{type:'category', data:BAR_LABELS},
    series:[{type:'bar', data:BAR_DATA, itemStyle:{color:'#2f6fed'}}]
  });
  var sankey = echarts.init(document.getElementById('sankeyChart'));
  var nodes = SANKEY_NODES.map(function(n){return {name:n};});
  var links = SANKEY_LINKS.map(function(l){return {source:l[0], target:l[1], value:l[2]};});
  sankey.setOption({ tooltip:{trigger:'item'}, series:[{type:'sankey', data:nodes, links:links, emphasis:{focus:'adjacency'}}] });
  window.addEventListener('resize', function(){ radar.resize(); bar.resize(); sankey.resize(); });
});
</script>
</body>
</html>
"""
    return head + body

if __name__ == "__main__":
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    out = sys.argv[2]
    with open(out, "w", encoding="utf-8") as f:
        f.write(build(data))
    print(f"[OK] Generated report: {out}")
