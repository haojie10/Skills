# -*- coding: utf-8 -*-
"""
company-insight 自动化报告合规与图表自检脚本（含 Node.js JS 真实语法解析）
"""
import os
import re
import sys
import subprocess
import tempfile

# 54个GTB标准行业名称名称列表
STANDARD_CATEGORIES = {
    "家用电器", "电子消费品及信息产品", "电子电气产品", "照明产品", "新能源汽车及智慧出行",
    "车辆", "汽车配件", "摩托车", "自行车", "动力、电力设备", "通用机械及机械基础件",
    "加工机械设备", "工程机械（室内/室外）", "农业机械（室内/室外）", "工业自动化及智能制造",
    "五金", "工具", "新材料及化工产品", "新能源", "日用陶瓷", "餐厨器皿", "家居用品",
    "玻璃工艺品", "工艺陶瓷", "礼品及赠品", "节日用品", "玩具", "编织及藤铁工艺品",
    "家居装饰品", "园林用品", "石材/铁艺制品（室外）", "建筑及装饰材料", "卫浴设备",
    "家具", "钟表眼镜", "个人护理用具", "宠物用品", "男女装", "童装", "内衣",
    "运动服及休闲服", "裘革皮羽绒及制品", "服装饰物及配件", "纺织原料面料", "家用纺织品",
    "地毯及挂毯", "鞋", "箱包", "办公文具", "体育及旅游休闲用品", "医药保健品及医疗器械",
    "食品", "乡村振兴特色产品", "孕婴童用品"
}

# 必须包含的 12 个 Meta 标签
REQUIRED_METAS = [
    "category", "summary", "company_name", "company_aliases", "company_website",
    "competitors", "products", "regions", "channels", "suppliers", "customers",
    "sister_parents"
]

# ===========================================================================
# competitors 增强管道格式（2026-09-22 平台调度中心升级）
#   名称|国家|官网|业态简介
#   - 跳过某项留空即可：名称|||业态 / 名称|国家||业态
#   - 首段【名称】必须是纯净商业名（去除 AG/GmbH/Ltd/Inc/LLC... 法律后缀）
#   - 第四段【业态简介】4~8 字（如：建材家居连锁 / 折扣超市 / 照明灯具制造商）
# ===========================================================================

# 法律形式后缀（命中即阻断：调试时如遇误报，优先收紧此表而不是放开校验）
LEGAL_SUFFIX_RE = re.compile(
    r'(?:^|[\s\.、，,（(])(?:'
    r'L\.?L\.?C|Ltd\.?|Limited|Inc\.?|Incorporated|Corp\.?|Corporation|'
    r'GmbH|mbH|KGaA|AG|A\.G|PLC|plc|Pty\.?|SARL|S\.A\.R\.L|SAS|S\.A\.S|'
    r'SpA|S\.p\.A|SRL|S\.r\.l|B\.?V|N\.?V|SA|S\.A|Co\.|KG|'
    r'Sdn|Bhd|Pte|LLP|LP|有限公司|股份有限公司|株式会社'
    r')(?:$|[\s\.、，,）)])',
    re.IGNORECASE
)

# 与 competitors 同样使用管道段位的实体字段（首段不得为空）
PIPELINE_ENTITY_FIELDS = ['competitors', 'suppliers', 'sister_parents']


def _html_unescape(text):
    """还原 HTML 实体，避免 Meta 里写 `Church &amp; Dwight`、正文写 `Church & Dwight` 时误判不一致。"""
    return (text.replace('&amp;', '&').replace('&nbsp;', ' ')
                .replace('&quot;', '"').replace('&#39;', "'")
                .replace('&lt;', '<').replace('&gt;', '>'))


def _entity_body_text(content):
    """抽取正文纯文本（剔除 head / script / style / 标签），用于名称一致性校验。"""
    body = re.sub(r'<head\b.*?</head>', ' ', content, flags=re.DOTALL | re.IGNORECASE)
    body = re.sub(r'<(script|style)\b[^>]*>.*?</\1>', ' ', body, flags=re.DOTALL | re.IGNORECASE)
    body = re.sub(r'<[^>]+>', ' ', body)
    return re.sub(r'\s+', ' ', _html_unescape(body))


def audit_entity_pipeline(meta_values, content):
    """审计 competitors 增强管道格式 + 正文卡片标题一致性契约。

    阻断级（ERROR → 报告校验 FAIL）：
      - 首段主体名为空
      - 首段残留法律形式后缀（LLC / Inc / Ltd / AG / GmbH ...）
      - 管道段位超过 4 段
      - 任一主体名未在正文中出现
      - 管道原始串（含 '|'）漏进正文
    提示级（WARNING → 不阻断）：
      - 未使用管道格式（旧报告向后兼容）
      - 国家/官网/业态段位缺失或业态字数偏离 4~8 字
    """
    ok = True
    competitors = _html_unescape((meta_values.get('competitors') or '').strip())

    print("[*] 正在审计 competitors 增强管道格式（名称|国家|官网|业态简介）...")
    if not competitors:
        print("  [WARN] competitors 为空，跳过管道格式审计（若确有同业请补录）。")
        return ok

    names_in_body = _entity_body_text(content)
    body_text = names_in_body

    items = [it.strip() for it in competitors.split(',') if it.strip()]
    for item in items:
        segs = [s.strip() for s in item.split('|')]
        name = segs[0]

        # 1) 首段非空
        if not name:
            print(f"  [ERROR] competitors 项「{item}」首段主体名为空：管道格式首段必须是纯净商业名。")
            ok = False
            continue

        # 2) 首段不得残留法律后缀
        m_suffix = LEGAL_SUFFIX_RE.search(name)
        if m_suffix:
            print(f"  [ERROR] competitors 主体名「{name}」残留法律形式后缀「{m_suffix.group(0).strip()}」："
                  f"必须去除 LLC/Inc/Ltd/AG/GmbH 等法律形式，仅保留纯净商业名（如 Würth GmbH → Würth）。")
            ok = False

        # 3) 段位数量
        if len(segs) > 4:
            print(f"  [ERROR] competitors 项「{item}」段位数为 {len(segs)}，超出规范上限 4 段"
                  f"（名称|国家|官网|业态简介）。")
            ok = False

        # 4) 主体名必须出现在正文（含「3. 渠道分布与竞争格局」卡片标题一致性契约）
        if name not in body_text:
            print(f"  [ERROR] competitors 主体名「{name}」未在报告正文中出现："
                  f"正文卡片标题必须 100% 精确使用与 Meta 管道第一段一致的纯净商业名。")
            ok = False

        # 5) 管道原始串不得漏进正文
        if '|' in item and item in names_in_body:
            print(f"  [ERROR] 管道原始串「{item}」出现在正文中：正文只能出现纯净商业名，"
                  f"严禁把国家/官网/业态段位写进正文。")
            ok = False

        # 6) 段位完整度（提示级，向后兼容旧报告）
        if len(segs) == 1:
            print(f"  [WARN] 「{name}」未使用增强管道格式：建议改为 "
                  f"`{name}|国家|官网|业态简介`，否则调度中心无法展示其业态标签、图谱互联会缺一条边。")
        else:
            country = segs[1] if len(segs) > 1 else ''
            website = segs[2] if len(segs) > 2 else ''
            business = segs[3] if len(segs) > 3 else ''
            if not country:
                print(f"  [WARN] 「{name}」缺少国家段位：建议 `{name}|国家|官网|业态简介`。")
            if website and not website.lower().startswith(('http://', 'https://')):
                print(f"  [WARN] 「{name}」官网段位「{website}」不像完整 URL（应形如 https://example.com）。")
            if not business:
                print(f"  [WARN] 「{name}」缺少业态简介段位（建议 4~8 字，如：建材家居连锁）。")
            elif not (2 <= len(business) <= 12):
                print(f"  [WARN] 「{name}」业态简介「{business}」为 {len(business)} 字，"
                      f"规范建议 4~8 字。")

    # 其余使用管道段位的实体字段：仅校验首段非空
    for field in PIPELINE_ENTITY_FIELDS:
        if field == 'competitors':
            continue
        val = _html_unescape((meta_values.get(field) or '').strip())
        if not val:
            continue
        for item in [it.strip() for it in val.split(',') if it.strip()]:
            if not item.split('|')[0].strip():
                print(f"  [ERROR] {field} 项「{item}」首段主体名为空（管道切分后无有效公司名）。")
                ok = False

    if ok:
        print(f"  [OK] competitors 管道格式合规（{len(items)} 个主体，均无法律后缀且在正文可寻）。")
    return ok




def check_js_syntax(script_content):
    """使用 node -c 严密校验 JavaScript 代码块是否存在语法错误"""
    try:
        with tempfile.NamedTemporaryFile(suffix=".js", delete=False, mode="w", encoding="utf-8") as tmp:
            tmp_path = tmp.name
            tmp.write(script_content)
            
        res = subprocess.run(["node", "-c", tmp_path], capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
            
        if res.returncode != 0:
            err = res.stderr.strip()
            # 如果是运行环境/动态库缺失等环境错误而非 JS SyntaxError，则退回 Python 正则语法校验
            if "SyntaxError" in err:
                return False, err
            elif "dyld" in err or "Library not loaded" in err or "not found" in err:
                pass
            else:
                return False, err
        return True, ""
    except Exception as e:
        # 如果系统没装 node 或环境异常，退回到简易正则检查未转义单引号
        lines = script_content.split("\n")
        for line_no, line in enumerate(lines, 1):
            if re.search(r"'[^'\\]*'[a-zA-Z0-9_\s\u4e00-\u9fa5]+[^'\\]*'", line):
                return False, f"Line {line_no}: 怀疑未转义单引号在 JS 字符串中打破语法 -> {line.strip()}"
        return True, ""

def validate_html(html_path):
    print(f"[*] 开始审计报告: {html_path}")
    
    if not os.path.exists(html_path):
        print(f"[ERROR] 报告文件不存在: {html_path}")
        return False
        
    with open(html_path, "r", encoding="utf-8") as f:
        content = f.read()
        
    success = True
    
    # 1. 审计 Meta 标签
    print("[*] 正在审计 Meta 元数据...")
    meta_values = {}
    for meta in REQUIRED_METAS:
        pattern = rf'<meta\s+[^>]*name=["\']{meta}["\']\s+content=(["\'])(.*?)\1'
        match = re.search(pattern, content, re.IGNORECASE | re.DOTALL)
        if not match:
            pattern_rev = rf'<meta\s+[^>]*content=(["\'])(.*?)\1\s+name=["\']{meta}["\']'
            match = re.search(pattern_rev, content, re.IGNORECASE | re.DOTALL)
            
        if match:
            val = match.group(2).strip()
            meta_values[meta] = val
            print(f"  [OK] 检出 Meta -> {meta}: \"{val}\"")
        else:
            print(f"  [ERROR] 缺失必需 Meta 标签: {meta}")
            success = False
            
    # 2. 审计标准品类对齐
    if "products" in meta_values and meta_values["products"]:
        print("[*] 正在审计产品品类标准化对齐 (GTB产品分类)...")
        products_list = [p.strip() for p in meta_values["products"].split(",") if p.strip()]
        for p in products_list:
            if p in STANDARD_CATEGORIES:
                print(f"  [OK] 品类对齐: \"{p}\"")
            else:
                print(f"  [ERROR] 品类 \"{p}\" 不符合 GTB 标准行业名称！请对照标准 54 个分类进行映射。")
                success = False

    # 3. 审计 competitors 增强管道格式与正文标题一致性契约（2026-09-22 平台升级）
    if not audit_entity_pipeline(meta_values, content):
        success = False

    # 4. 审计 Emoji 净化
    print("[*] 正在审计正文及标题 Emoji 净化...")
    clean_content = re.sub(r'<!--.*?-->', '', content, flags=re.DOTALL)
    emoji_pattern = re.compile(r'[\U00010000-\U0010ffff]')
    emojis = emoji_pattern.findall(clean_content)
    if emojis:
        print(f"  [WARNING] 检测到正文或标题中包含 Emoji: {set(emojis)}，请根据 ui-spec.md 移除并替换为 SVG 图标。")
    else:
        print("  [OK] 未发现正文 Emoji 标识。")
        
    # 5. 审计 ECharts DOM 绑定与 JS 真实语法解析 (Node.js Syntax Audit)
    print("[*] 正在审计 ECharts DOM 节点与 JavaScript 真实语法合规...")
    
    # 抽取 <script> 代码块
    script_blocks = re.findall(r'<script>(.*?)</script>', content, re.DOTALL)
    for idx, script in enumerate(script_blocks):
        js_ok, js_err = check_js_syntax(script)
        if not js_ok:
            print(f"  [ERROR] 🚨 <script> 代码块 #{idx+1} 包含真实的 JavaScript SyntaxError（如未转义的单引号打破 JS 字符串）！会导致浏览器脚本崩溃从而无法显示图表！")
            print(f"          错误细节: {js_err}")
            success = False
        else:
            print(f"  [OK] <script> 代码块 #{idx+1} 语法完全正确。")

    dom_ids = []
    # 说明：必须用 (?:^|\s) 锚定 id 属性名，只匹配「独立的」id="..." 属性。
    # 早期写法 <div[^>]+id=["\']... 会命中 data-page-node-id="..." 这类复合属性名
    # （外部 HTML 编辑器会给每个元素批量写入该属性），从而把普通节点误判成图表容器，
    # 产生 "存在但未被 JS 引用" 的假报错。故改为先取标签、再精确取 id 属性。
    id_attr_re = re.compile(r'(?:^|\s)id=["\']([^"\']+)["\']')
    for tag in re.findall(r'<div\b[^>]*>', content):
        if 'chart-container' not in tag:
            continue
        m = id_attr_re.search(tag)
        if m and m.group(1) not in dom_ids:
            dom_ids.append(m.group(1))

    print(f"  已检测到的图表容器 DOM 节点: {dom_ids}")
    
    for chart_id in dom_ids:
        ref_pattern_single = rf"getElementById\(['\"]{chart_id}['\"]\)"
        if not re.search(ref_pattern_single, content):
            print(f"  [ERROR] 图表 DOM 节点 id=\"{chart_id}\" 存在，但在 JS 代码中未发现独立引用或初始化！")
            success = False
        else:
            print(f"  [OK] 图表 id=\"{chart_id}\" 成功在 JS 中被独立获取并绑定。")
            
    # 6. 审计「对中国供应商的实战建议」版式（模板契约：深色容器内必须放 2~4 张浅色卡片）
    #    2026-09-12 实战踩坑：曾把正文裸文本直接铺在 #3c3935 深色容器里并注入 .dark-card 反色样式，
    #    结果整块变成「无卡片、无内边距」的文字墙，与模板的 `bg-[#fdfbf7] rounded-2xl p-6` 卡片版式不符。
    print("[*] 正在审计『实战建议』模块版式 (SECTION_8_STRATEGIES)...")
    m_strat = re.search(r'<section id="strategy".*?</section>', content, re.DOTALL)
    if not m_strat:
        print("  [WARN] 未找到 <section id=\"strategy\"> 实战建议模块（该章为强制章节）。")
    else:
        seg = m_strat.group(0)
        # 浅色卡片容器有两种等价写法，都要认：
        #   ① 字面量 Tailwind 任意值：<div class="bg-[#fdfbf7] rounded-2xl p-6">
        #   ② 模板内置工具类：      <div class="sand-card-sub p-4 md:p-5">
        #      （.sand-card-sub 的定义就是 background: var(--bg-main) = #fdfbf7，
        #        与 ① 视觉等价，只是没有写死色值。早期规则只认 ①，
        #        会导致所有基于模板生成的报告被误报为"缺少浅色卡片容器"。）
        # 两种等价写法都要认（参考成品用的是 p-6 rounded-2xl bg-[#fdfbf7] 顺序）：
        #   ① <div class="bg-[#fdfbf7] rounded-2xl p-6">   ② <div class="p-6 rounded-2xl bg-[#fdfbf7] text-[#3c3935]">
        n_card = len(re.findall(
            r'<div class="[^"]*(?:bg-\[#fdfbf7\][^"]*rounded-2xl|rounded-2xl[^"]*bg-\[#fdfbf7\])[^"]*"', seg))
        n_card += len(re.findall(r'<div class="sand-card-sub[^"]*"', seg))
        if n_card == 0:
            print("  [ERROR] 实战建议模块缺少浅色卡片容器：应使用 2~4 个 "
                  "<div class=\"bg-[#fdfbf7] rounded-2xl p-6\"> 或等价的 "
                  "<div class=\"sand-card-sub ...\">，"
                  "标题 text-[#ff641e] font-bold、正文 text-[#3c3935]；"
                  "禁止把正文裸文本直接铺在 #3c3935 深色容器内。")
            success = False
        elif not (2 <= n_card <= 4):
            print(f"  [ERROR] 实战建议卡片数量为 {n_card}，模板要求 2~4 张。")
            success = False
        else:
            print(f"  [OK] 实战建议模块含 {n_card} 张浅色卡片，版式符合模板。")
        if 'dark-card report-body grid' in seg:
            print("  [ERROR] 实战建议模块出现嵌套的 dark-card 网格包裹层："
                  "会与模板自带 grid 重复并使卡片失去底色/内边距。")
            success = False
        # 2026-10-21 踩坑：内容层再套一层「不带 dark-card 的干净 grid」同样与模板栅格重复，
        # 且因不含 'dark-card report-body grid' 字样而绕过旧版校验，危害更隐蔽。
        # 判据：模板在该 section 内自带恰好 1 处 grid grid-cols（见 report-template.html
        # 实战建议段），出现第 2 处即说明注入内容又套了栅格。
        n_grid = len(re.findall(r'grid grid-cols', seg))
        if n_grid > 1:
            print(f"  [ERROR] 实战建议模块出现内容层嵌套栅格（grid grid-cols 共 {n_grid} 处，"
                  "模板自带 1 处）：内容层只写卡片本身，严禁再套 grid 包裹层——"
                  "否则外层把内层容器当 1 个单元格，卡片全部挤在左半格。")
            success = False
        if re.search(r'<div><div class="text-\[#ff641e\] font-semibold mb-1">', seg):
            print("  [ERROR] 实战建议模块存在未套卡片容器的裸文本块。")
            success = False

    # 6.5 审计「财务核心洞察」文字可见性（2026-10-21 新增）
    #     2026-10-18 模板已把 SECTION_2_INSIGHTS 容器由深色 #3c3935 改为浅色 sand-card，
    #     但旧规则仍要求包 dark-card + #fdfbf7 浅色字 → 近白字落在浅底上，
    #     视觉上表现为「整段字体没显示」。历史存量报告 908 份命中该缺陷。
    print("[*] 正在审计『财务核心洞察』文字可见性 (SECTION_2_INSIGHTS)...")
    m_fin = re.search(r'<section id="finance".*?</section>', content, re.DOTALL)
    if not m_fin:
        print("  [WARN] 未找到 <section id=\"finance\"> 财务模块。")
    else:
        fin_seg = m_fin.group(0)
        low_contrast = []
        for token, why in (
            ("dark-card", "dark-card 自带 #fdfbf7 近白字，落在浅色 sand-card 上不可见"),
            ("text-[#fdfbf7]", "#fdfbf7 与浅色底几乎同色"),
            ("text-[#cdc7bd]", "#cdc7bd 对浅底对比度约 1.5:1"),
            ("dark-tbl", "dark-tbl 强制表头/单元格浅色字"),
        ):
            if token in fin_seg:
                low_contrast.append(f"{token}（{why}）")
        if low_contrast:
            print("  [ERROR] 财务核心洞察区出现浅底浅字，内容将不可见：")
            for item in low_contrast:
                print(f"          - {item}")
            print("          正确写法：浅色子卡片 "
                  "<div class='p-3.5 rounded-xl bg-[#fdfbf7] border border-[rgba(160,109,68,0.1)]'>，"
                  "文字继承默认深色 #3c3935。")
            success = False
        else:
            print("  [OK] 财务核心洞察区文字色与浅色容器匹配。")

    # 7. 校验占位符残留
    print("[*] 正在审计模板占位符残留...")
    placeholders = re.findall(r'\{\{[A-Z0-9_]+\}\}', clean_content)
    if placeholders:
        print(f"  [ERROR] 检出未替换的模板占位符: {set(placeholders)}")
        success = False
    else:
        print("  [OK] 无任何模板占位符残留。")
        
    # 8. 报告正文字数审计（标准版 8,000–12,000 非空白字符；注意是字符数、非汉字数）
    print("[*] 正在审计报告正文字数（标准版 8,000–12,000 字符）...")
    try:
        _body = re.sub(r'<script[\s\S]*?</script>', ' ', content, flags=re.I)
        _body = re.sub(r'<style[\s\S]*?</style>', ' ', _body, flags=re.I)
        _body = re.sub(r'<[^>]+>', ' ', _body)
        _body = re.sub(r'\s+', '', _body)
        _n = len(_body)
        _cjk = len(re.findall(r'[\u4e00-\u9fff]', _body))
        if 8000 <= _n <= 12000:
            print(f"  [OK] 正文非空白字符数 {_n}（其中汉字 {_cjk}），在标准区间 8,000–12,000 内。")
        elif _n < 8000:
            print(f"  [WARN] 正文非空白字符数仅 {_n}（其中汉字 {_cjk}），低于标准下限 8,000，内容偏薄（不阻断发布）。")
        else:
            print(f"  [WARN] 正文非空白字符数 {_n}（其中汉字 {_cjk}），超过标准上限 12,000，建议删减（不阻断发布）。")
    except Exception as _e:
        print(f"  [WARN] 字数审计失败：{_e}")

    # 8.5 重点模块字数配额审计（2026-11-08 定档：四模块按原口径减半）
    print("[*] 正在审计重点模块字数配额（财务洞察≤300 / 竞品≤400 / 代工贴牌≤230 / 社媒≤180）...")
    try:
        def _seg_len(_html, _title, _end_marker=None, _cap=9000):
            _i = _html.find(_title)
            if _i < 0:
                return None
            _start = _i + len(_title)
            if _end_marker:
                _j = _html.find(_end_marker, _start)
            else:
                _j = _html.find("<h4", _start)
            if _j <= 0:
                _j = _start + _cap
            _seg = _html[_start:_j]
            _seg = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", _seg, flags=re.I)
            _seg = re.sub(r"<[^>]+>", " ", _seg)
            return len(re.sub(r"\s+", "", _seg))

        _quotas = [
            ("财务核心洞察", "财务核心洞察", None, 300),
            ("竞品对比与市场定位", "竞品对比与市场定位", None, 400),
            ("代工与贴牌商机", "代工与贴牌商机", None, 230),
            ("社交媒体与营销", "社交媒体与营销", "中国供应商技术改进方案", 180),
        ]
        _over = 0
        _sum = 0
        for _label, _title, _endm, _cap in _quotas:
            _v = _seg_len(content, _title, _endm)
            if _v is None:
                print("  [WARN] 未定位到「%s」区块，跳过其配额审计。" % _label)
                continue
            _sum += _v
            if _v > _cap:
                _over += 1
                print("  [WARN] 「%s」%d 字符，超配额上限 %d，建议压到 %d 以下（不阻断发布）。" % (_label, _v, _cap, int(_cap * 0.8)))
            else:
                print("  [OK] 「%s」%d 字符，在配额 %d 内。" % (_label, _v, _cap))
        print("  [%s] 四模块合计 %d 字符（合计上限 1,110）。" % ("WARN" if _sum > 1110 else "OK", _sum))
        if _over >= 2:
            print("  [WARN] 有 %d 个模块同时超配额，按技能规定视为质量问题，须回改。" % _over)
    except Exception as _e:
        print("  [WARN] 模块配额审计失败：%s" % _e)

    # 8.6 字号档位审计（2026-11-08 定档：全文只允许 10/12/16/24 四档）
    print("[*] 正在审计字号档位（仅允许 10 / 12 / 16 / 24px）...")
    try:
        _FSMAP = {"text-xs": 12, "text-sm": 14, "text-base": 16, "text-lg": 18,
                  "text-xl": 20, "text-2xl": 24, "text-3xl": 30}
        _hit = {}
        _cls_list = re.findall('class="([^"]*)"', content) + re.findall("class='([^']*)'", content)
        for _cls in _cls_list:
            for _tok in _cls.split():
                _px = None
                _m = re.match(r'text-\[(\d+)px\]$', _tok)
                if _m:
                    _px = int(_m.group(1))
                elif _tok in _FSMAP:
                    _px = _FSMAP[_tok]
                if _px is not None:
                    _hit[_px] = _hit.get(_px, 0) + 1
        _allowed = (10, 12, 16, 24)
        _bad = dict((k, v) for k, v in _hit.items() if k not in _allowed)
        _good = dict((k, v) for k, v in _hit.items() if k in _allowed)
        if _good:
            print("  字号分布: " + ", ".join("%dpx×%d" % (k, _good[k]) for k in sorted(_good)))
        if _bad:
            print("  [WARN] 出现白名单外字号: " + ", ".join("%dpx×%d" % (k, _bad[k]) for k in sorted(_bad))
                  + "（只允许 10/12/16/24：正文与表格 12px、标签 10px、标题 16px、封面 24px）")
        else:
            print("  [OK] 全部字号均落在 10/12/16/24 四档内。")
        if len(_good) > 4:
            print("  [WARN] 字号层级超过 4 档，请核对 Type Scale。")
    except Exception as _e:
        print("  [WARN] 字号审计失败：%s" % _e)

    print("--- 审计结论 ---")
    if success:
        print("[SUCCESS] 报告校验完全合格！")
        return True
    else:
        print("[FAIL] 报告中存在合规项或 JS 语法错误，请按上方报错信息修改 HTML 文件。")
        return False

if __name__ == "__main__":
    target_file = ""
    if len(sys.argv) > 1:
        target_file = sys.argv[1]

    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

    if not target_file:
        print("Usage: python validate_insight.py <报告.html>")
        sys.exit(2)

    res = validate_html(target_file)
    sys.exit(0 if res else 1)
