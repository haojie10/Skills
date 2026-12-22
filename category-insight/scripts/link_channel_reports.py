# -*- coding: utf-8 -*-
"""
Market Graphic / Category Insight Channel Report Linker
自动识别品类洞察 HTML 报告中出现的零售商、分销商与渠道名称，
若平台已收录该渠道的企业洞察研报，自动将其渲染为优雅的超链接（直达平台对应报告）。
内置单次 Token 安全替换、属性保护、反向自嵌套保护与本地缓存机制。
"""

import os
import re
import sys
import json
import urllib.request
import urllib.parse

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "channel_reports_cache.json")
DEFAULT_API_URL = os.environ.get("GTB_API_URL", "https://marketgraphic.cn")
DEFAULT_API_KEY = os.environ.get("GTB_API_KEY") or os.environ.get("AGENT_API_KEY") or "gtb_contrib_5e9c2a8f4b1d7063e8a2c4f9b1d3a7c5"

# 常见零售巨头、连锁超市与专业分销商基础库（涵盖欧美及主流海外市场）
COMMON_CHANNELS = [
    # 荷兰及欧洲本土主流渠道
    "Wasco", "Plieger", "Gamma", "Praxis", "Karwei", "Technische Unie", "Solar Nederland",
    "Remeha", "Xenos", "Action", "Albert Heijn", "Jumbo", "Blokker", "HEMA", "Maxeda",
    "PontMeyer", "Raab Karcher", "Bouwmaat", "Hornbach", "Bauhaus", "OBI", "Toom",
    "Leroy Merlin", "B&Q", "Castorama", "Screwfix", "Toolstation", "Kingfisher", "MediaMarkt",
    "Fnac", "Darty", "Boulanger", "Conforama", "Decathlon", "Aldi", "Lidl", "Rewe", "Edeka",
    "Penny", "Tchibo", "Rossmann", "Selex", "Rinascente", "Obramat", "PCComponentes",
    "AutoDistribution", "Tout Faire", "Groupauto", "Wuerth", "Würth", "Rexel", "Sonepar",
    # 北美主流零售巨头与折价商超
    "Walmart", "Target", "Costco", "Dollarama", "Dollar General", "Dollar Tree", "Family Dollar",
    "Home Depot", "Lowe's", "Lowes", "Canadian Tire", "Princess Auto", "Best Buy", "Menards",
    "Tractor Supply", "Harbor Freight", "Ace Hardware", "True Value", "Kroger", "Walgreens",
    "CVS", "TJ Maxx", "Marshalls", "HomeGoods", "Ross", "Burlington", "Big Lots",
    # 国际知名大品牌/卫浴暖通专业分销供应链渠道
    "Grohe", "Hansgrohe", "Damixa", "Venlo", "Geberit", "Viega", "Vaillant", "NIBE",
    "Daikin", "Mitsubishi", "Bosch", "Buderus", "Ferguson", "Wolseley", "Quatt"
]

# 易与英语常用词产生歧义的特殊渠道名单（必须严格首字母大写或全大写才算作专有名词）
CASE_SENSITIVE_CHANNELS = {"Target", "Action", "Ross", "Lowes", "DM", "Next", "The Range"}

CSS_STYLES = """
/* Market Graphic 渠道报告互联样式 */
.channel-report-link {
    color: var(--brand-accent, #2563EB) !important;
    text-decoration: none !important;
    font-weight: 600 !important;
    border-bottom: 1.5px dashed var(--brand-accent, #2563EB) !important;
    padding-bottom: 1px !important;
    display: inline-flex !important;
    align-items: center !important;
    gap: 2px !important;
    transition: all 0.2s ease !important;
    cursor: pointer !important;
}
.channel-report-link:hover {
    color: var(--accent-warm, #ff641e) !important;
    border-bottom: 1.5px solid var(--accent-warm, #ff641e) !important;
    background-color: rgba(255, 100, 30, 0.08) !important;
    border-radius: 3px !important;
}
.channel-report-link::after {
    content: "↗" !important;
    font-size: 11px !important;
    opacity: 0.75 !important;
    margin-left: 2px !important;
    transform: translateY(-1px) !important;
    display: inline-block !important;
}
"""

def load_cache():
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"[WARN] Failed to load cache: {e}")
    return {}

def save_cache(cache):
    try:
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        with open(CACHE_FILE, 'w', encoding='utf-8') as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[WARN] Failed to save cache: {e}")

def is_valid_company_match(channel_name, report_title, primary_company, aliases=None):
    """
    严格校验返回的研报是否真正对应候选渠道，防止子串或无关模糊匹配误伤
    """
    ch_norm = channel_name.strip().lower()
    title_norm = (report_title or "").lower()
    comp_norm = (primary_company or "").lower()
    alias_list = [(a or "").lower() for a in (aliases or [])]

    # 1. 主体公司名完全匹配或前缀匹配
    if ch_norm == comp_norm:
        return True
    if comp_norm.startswith(ch_norm + " ") or comp_norm.endswith(" " + ch_norm):
        return True

    # 2. 别名中精准匹配
    if ch_norm in alias_list:
        return True

    # 3. 报告标题中作为独立单词出现
    if re.search(rf'\b{re.escape(ch_norm)}\b', title_norm):
        return True

    return False

def query_platform_report(channel_name, api_url=DEFAULT_API_URL, api_key=DEFAULT_API_KEY, cache=None):
    """
    向平台查询该渠道是否已有相关研报，严格校验匹配度，优先返回 customer 类型的 360° 研报
    """
    clean_name = channel_name.strip()
    if not clean_name or len(clean_name) < 2:
        return None

    cache_key = clean_name.lower()
    if cache is not None and cache_key in cache:
        cached_val = cache[cache_key]
        if cached_val.get("exists"):
            return cached_val
        return None

    url = f"{api_url}/api/agent/reports?company={urllib.parse.quote(clean_name)}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "MarketGraphic-ChannelLinker/1.0",
        },
    )
    
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            if data.get("exists") and data.get("matched"):
                matched_list = data.get("matched", [])
                
                # 严格过滤误伤
                valid_matches = []
                for m in matched_list:
                    if is_valid_company_match(clean_name, m.get("title"), m.get("primary_company")):
                        valid_matches.append(m)

                if not valid_matches:
                    if cache is not None:
                        cache[cache_key] = {"exists": False, "channel": clean_name}
                        save_cache(cache)
                    return None

                # 严格限制：只允许匹配企业战略情报研报（customer / 客户洞察），绝不链接品类洞察报告（product）
                best_match = None
                for m in valid_matches:
                    if (m.get("category") or "").strip().lower() == "customer":
                        best_match = m
                        break
                if not best_match:
                    if cache is not None:
                        cache[cache_key] = {"exists": False, "channel": clean_name}
                        save_cache(cache)
                    return None

                res = {
                    "exists": True,
                    "channel": clean_name,
                    "report_id": best_match.get("id"),
                    "title": best_match.get("title"),
                    "url": best_match.get("url") or f"{api_url}/reports/{best_match.get('id')}",
                    "category": best_match.get("category")
                }
                if cache is not None:
                    cache[cache_key] = res
                    save_cache(cache)
                return res
            else:
                if cache is not None:
                    cache[cache_key] = {"exists": False, "channel": clean_name}
                    save_cache(cache)
                return None
    except Exception as e:
        print(f"[WARN] API query error for '{clean_name}': {e}")
        return None

def extract_meta_channels(html):
    channels = set()
    # 提取 <meta name="channels" content="...">
    m = re.search(r'<meta[^>]*?name=["\']channels["\'][^>]*?content=["\']([^"\']*)["\']', html, re.I)
    if not m:
        m = re.search(r'<meta[^>]*?content=["\']([^"\']*)["\'][^>]*?name=["\']channels["\']', html, re.I)
    if m:
        for c in re.split(r'[,，/|;；\n]', m.group(1)):
            c_clean = c.strip()
            if c_clean:
                channels.add(c_clean)

    # 提取 .meta-card 中目标渠道
    card_m = re.search(r'<div class="meta-card">[\s\S]*?<div class="label">[^<]*?(?:渠道|Target Channel)[^<]*?</div>[\s\S]*?<div class="val">([^<]+)</div>', html, re.I)
    if card_m:
        raw_val = card_m.group(1).strip()
        parts = re.split(r'[\(\)（）/,\s]+', raw_val)
        for p in parts:
            p_clean = p.strip()
            if len(p_clean) >= 2:
                channels.add(p_clean)

    return list(channels)

def inject_channel_styles(html):
    """如果 HTML 中没有 channel-report-link 样式，注入到 <style> 中"""
    if ".channel-report-link" in html:
        return html
    if "</style>" in html:
        return html.replace("</style>", CSS_STYLES + "\n    </style>", 1)
    if "</head>" in html:
        return html.replace("</head>", f"<style>{CSS_STYLES}</style>\n</head>", 1)
    return html

def safe_single_pass_replace(html_body, channel_map, max_per_channel=3):
    """
    单次遍历（Single-Pass）安全替换算法：
    1. 保护所有现有 <a>、<script>、<style>、<svg> 标签；
    2. 切分出纯文本节点；
    3. 构建统一联合正则表达式，单次替换，彻底杜绝自相矛盾和生成属性被二次替换的问题；
    4. 还原受保护代码块。
    """
    # 1. 保护现有代码块
    protected_blocks = []
    def protect_sub(match):
        idx = len(protected_blocks)
        protected_blocks.append(match.group(0))
        return f"___PROTECTED_BLOCK_{idx}___"

    content = re.sub(r'<(?:a|script|style|svg)\b[^>]*>[\s\S]*?<\/(?:a|script|style|svg)>', protect_sub, html_body, flags=re.I)

    # 2. 准备候选渠道与匹配模式（按词长降序，确保长词优先匹配）
    sorted_channels = sorted(channel_map.keys(), key=lambda x: len(x), reverse=True)
    if not sorted_channels:
        return html_body, {}

    # 构建匹配字典与正则（大小写规则区分）
    # 大小写敏感词：必须严格大小写；普通渠道词：首字母大写或全大写
    patterns = []
    ch_lookup = {}
    for ch in sorted_channels:
        key = ch.lower()
        ch_lookup[key] = ch
        if ch in CASE_SENSITIVE_CHANNELS:
            # 严格大小写
            patterns.append(rf'(?P<ch_{len(patterns)}>\b{re.escape(ch)}\b)')
        else:
            # 必须首字母大写，例如 Wasco 或 WASCO，防止误伤全小写 common word
            # 首字母大写模式：(W|w)asco 或 \bWasco\b(不区分大小写但不能是全小写)
            cap_pattern = rf'(?P<ch_{len(patterns)}>\b(?:{re.escape(ch)}|{re.escape(ch.upper())})\b)'
            patterns.append(cap_pattern)

    combined_regex = re.compile("|".join(patterns))

    # 3. 切分出 HTML 标签与纯文本
    tokens = re.split(r'(<[^>]+>)', content)
    channel_counts = {ch: 0 for ch in sorted_channels}

    def replace_match(match):
        matched_text = match.group(0)
        matched_key = matched_text.lower()
        orig_ch = ch_lookup.get(matched_key)
        if not orig_ch or orig_ch not in channel_map:
            return matched_text

        if channel_counts[orig_ch] >= max_per_channel:
            return matched_text

        info = channel_map[orig_ch]
        url = info["url"]
        title = f"在 Market Graphic 查看 {orig_ch} 360° 深度企业洞察报告"
        channel_counts[orig_ch] += 1
        return f'<a href="{url}" target="_blank" rel="noopener noreferrer" class="channel-report-link" title="{title}">{matched_text}</a>'

    for i in range(len(tokens)):
        token = tokens[i]
        # 跳过标签
        if token.startswith('<') and token.endswith('>'):
            continue
        # 在文本节点中执行单次匹配替换
        tokens[i] = combined_regex.sub(replace_match, token)

    content = "".join(tokens)

    # 4. 还原受保护块
    for idx, block in enumerate(protected_blocks):
        content = content.replace(f"___PROTECTED_BLOCK_{idx}___", block)

    return content, channel_counts

def link_channel_reports_in_html(html_path, api_url=DEFAULT_API_URL, api_key=DEFAULT_API_KEY):
    """
    核心入口：扫描 HTML，提取渠道并校验平台报告，自动注入超链接
    """
    if not os.path.exists(html_path):
        print(f"[ERR] File not found: {html_path}")
        return False

    with open(html_path, 'r', encoding='utf-8') as f:
        html = f.read()

    # 清除可能历史遗留的错误自嵌套残损
    html = re.sub(r'<a[^>]*class=["\']channel-report-link["\'][^>]*>\s*target\s*</a>=["\']_blank["\']', '', html, flags=re.I)

    cache = load_cache()

    # 1. 收集潜在渠道候选
    meta_channels = extract_meta_channels(html)
    candidates = set(meta_channels)

    # 结合常见渠道词库扫描正文（仅限首字母大写或全大写出现的专有名词）
    body_part = html.split('<body', 1)[-1] if '<body' in html else html
    for ch in COMMON_CHANNELS:
        if ch in CASE_SENSITIVE_CHANNELS:
            if re.search(rf'\b{re.escape(ch)}\b', body_part):
                candidates.add(ch)
        else:
            if re.search(rf'\b(?:{re.escape(ch)}|{re.escape(ch.upper())})\b', body_part):
                candidates.add(ch)

    print(f"[INFO] Discovered {len(candidates)} potential channel candidate(s): {', '.join(sorted(candidates))}")

    # 2. 查询平台并建立渠道 -> 报告映射
    channel_map = {}
    for cand in candidates:
        match_info = query_platform_report(cand, api_url=api_url, api_key=api_key, cache=cache)
        if match_info:
            channel_map[cand] = match_info
            print(f"  [FOUND] [{cand}]: {match_info['title']} -> {match_info['url']}")

    if not channel_map:
        print("[INFO] No matching platform reports found for discovered channels. HTML remains unchanged.")
        return False

    # 3. 注入 CSS 样式
    updated_html = inject_channel_styles(html)

    # 4. 拆分 <head> 与 <body>，仅对 <body> 内部进行精准文本替换
    if '<body' in updated_html:
        head_part, body_part = updated_html.split('<body', 1)
        body_tag_match = re.match(r'([^>]*>)([\s\S]*)', body_part)
        if body_tag_match:
            body_open = '<body' + body_tag_match.group(1)
            body_content = body_tag_match.group(2)
            
            new_body_content, counts = safe_single_pass_replace(body_content, channel_map)
            final_html = head_part + body_open + new_body_content
            
            total_links = sum(counts.values())
            print(f"[OK] Injected {total_links} channel report hyperlink(s) across {len(channel_map)} channel(s):")
            for ch, cnt in counts.items():
                if cnt > 0:
                    print(f"     - {ch}: {cnt} link(s)")

            # 回写文件
            with open(html_path, 'w', encoding='utf-8') as f:
                f.write(final_html)
            print(f"[OK] Successfully updated HTML: {os.path.basename(html_path)}")
            return True

    return False

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python link_channel_reports.py <path_to_html>")
        sys.exit(1)

    target_path = sys.argv[1]
    link_channel_reports_in_html(target_path)
