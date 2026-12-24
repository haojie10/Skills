# -*- coding: utf-8 -*-
"""
Market Graphic / Company Insight Pro Report Publisher
自动将 Base64 嵌入完成的自包含 HTML 企业洞察报告上传并发布至 GlobalTradeBuddy 平台。
支持全新发布以及指定 target_report_id 的原地覆盖更新。
内置大体积 Base64 图片自动压缩与 HTTP 413 自愈重试机制。
"""

import os
import re
import sys
import io
import json
import base64
import argparse
import urllib.request
import urllib.error
import urllib.parse
import ssl
import unicodedata

# 强制 UTF-8 跨平台输出
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

def load_env(env_path):
    env_vars = {}
    if not os.path.exists(env_path):
        return env_vars
    with open(env_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, val = line.split('=', 1)
                env_vars[key.strip()] = val.strip()
    return env_vars

def find_and_load_env():
    cur = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(os.getcwd(), '.env'),
        r"d:\我的APP\Globaltradebuddy\.env"
    ]
    for _ in range(5):
        candidates.append(os.path.join(cur, '.env'))
        cur = os.path.dirname(cur)
        
    for p in candidates:
        if os.path.exists(p):
            return load_env(p)
    return {}

def extract_meta(html, name):
    match = re.search(r'<meta[^>]*?name=["\']{}["\'][^>]*?content=(["\'])(.*?)\1'.format(name), html, re.IGNORECASE | re.DOTALL)
    if match:
        return match.group(2).strip()
    match_rev = re.search(r'<meta[^>]*?content=(["\'])(.*?)\1[^>]*?name=["\']{}["\']'.format(name), html, re.IGNORECASE | re.DOTALL)
    if match_rev:
        return match_rev.group(2).strip()
    return ''

def auto_compress_html_images(html_content, max_width=1100, quality=75):
    """
    搜索 HTML 中的大体积 Base64 图片并自动在内存中压缩
    """
    if not HAS_PIL:
        return html_content

    def _replace_b64(match):
        mime = match.group(1)
        b64_str = match.group(2)
        if len(b64_str) < 150000: # 小于 150KB 就不压缩了
            return match.group(0)
        try:
            raw_bytes = base64.b64decode(b64_str)
            im = Image.open(io.BytesIO(raw_bytes)).convert('RGB')
            if im.width > max_width:
                w = max_width
                h = int(im.height * (max_width / im.width))
                im = im.resize((w, h), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format='JPEG', quality=quality, optimize=True)
            compressed_b64 = base64.b64encode(buf.getvalue()).decode('utf-8')
            print(f"[INFO] 内存中自愈压缩图片: {len(b64_str)} -> {len(compressed_b64)} chars")
            return f"data:image/jpeg;base64,{compressed_b64}"
        except Exception as e:
            print(f"[WARN] 自愈压缩失败: {e}")
            return match.group(0)

    pattern = r'data:(image/[a-zA-Z0-9\+\-\.]+);base64,([A-Za-z0-9+/=]{1000,})'
    new_html = re.sub(pattern, _replace_b64, html_content)
    return new_html

_MULTI_PART_TLDS = {
    'co.uk', 'org.uk', 'me.uk', 'com.au', 'net.au', 'org.au',
    'co.nz', 'co.jp', 'ne.jp', 'or.jp', 'com.br', 'com.cn', 'net.cn',
    'org.cn', 'co.za', 'com.mx', 'com.ar', 'co.kr', 'com.tw', 'com.hk',
    'com.tr', 'org.tr', 'net.tr', 'com.pl', 'com.ua', 'com.sg', 'com.my',
    'co.id', 'com.vn', 'co.th', 'co.il', 'com.sa', 'com.eg', 'com.co',
    'com.pe', 'com.cl', 'com.ph', 'co.in', 'net.in', 'org.in'
}
_SECOND_LEVEL_GENERIC = {'co', 'com', 'org', 'net', 'gov', 'edu', 'ac', 'mil', 'ne', 'or', 'gr', 'go'}
_REDIRECT_CACHE = {}


def extract_root_domain(url_or_domain):
    """提取 URL 或域名的根域名（完整兼容全球常见二级国家顶级域）"""
    if not url_or_domain:
        return ""
    s = url_or_domain.strip().lower()
    if not s:
        return ""
    if '://' not in s:
        s = 'http://' + s
    try:
        host = urllib.parse.urlparse(s).hostname or ""
    except Exception:
        host = ""
    if not host:
        return ""
    if host.startswith('www.'):
        host = host[4:]
    parts = [p for p in host.split('.') if p]
    if len(parts) <= 2:
        return '.'.join(parts)
    last_two = '.'.join(parts[-2:])
    if last_two in _MULTI_PART_TLDS or (
        parts[-2] in _SECOND_LEVEL_GENERIC and len(parts[-1]) == 2 and parts[-1].isalpha()
    ):
        return '.'.join(parts[-3:])
    return last_two


def extract_domain_sld(root_domain):
    """提取根域名主干（SLD），如 lcwaikiki.com -> lcwaikiki, korkmaz.com.tr -> korkmaz"""
    if not root_domain:
        return ""
    return root_domain.split('.')[0].replace('-', '').lower()


def strip_diacritics(text):
    """去除拉丁字母变音符并处理常见特殊字符（土耳其语 ı/İ、德语 ß、波兰语 ł）"""
    if not text:
        return ""
    s = text.replace('ı', 'i').replace('İ', 'I').replace('ß', 'ss').replace('ł', 'l').replace('Ł', 'L')
    decomposed = unicodedata.normalize('NFKD', s)
    return ''.join(ch for ch in decomposed if not unicodedata.combining(ch))


def get_region_tokens(region_str):
    """将区域/国家字符串切分为标准化集合与主市场国（首个标签）"""
    if not region_str:
        return [], set()
    raw = [strip_diacritics(t.strip()).lower() for t in re.split(r'[,，/;；、\s]+', region_str) if t.strip()]
    return raw, set(raw)


def is_country_match(country_a, country_b, primary_only_b=False):
    """判断两个国家/区域字符串是否存在交集；primary_only_b=True 时只匹配 B 的主市场国（首个标签）"""
    if not country_a or not country_b:
        return True
    _, tokens_a = get_region_tokens(country_a)
    list_b, tokens_b = get_region_tokens(country_b)
    if not tokens_a or not list_b:
        return True
    if primary_only_b:
        tokens_b = {list_b[0]}
    if tokens_a & tokens_b:
        return True
    for ta in tokens_a:
        for tb in tokens_b:
            if (len(ta) >= 2 and ta in tb) or (len(tb) >= 2 and tb in ta):
                return True
    return False


def _probe_redirect_root(domain):
    """轻量级探测域名 301/302 Location 跳转目标的根域名（带缓存与 3s 短超时）"""
    if domain in _REDIRECT_CACHE:
        return _REDIRECT_CACHE[domain]

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            self.target = newurl
            return None

    target_root = ""
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        handler = _NoRedirect()
        handler.target = ""
        opener = urllib.request.build_opener(handler, urllib.request.HTTPSHandler(context=ctx))
        req = urllib.request.Request(
            f"https://{domain}",
            headers={"User-Agent": "Mozilla/5.0"},
            method="HEAD"
        )
        try:
            opener.open(req, timeout=3)
        except urllib.error.HTTPError:
            pass
        if handler.target:
            target_root = extract_root_domain(handler.target)
    except Exception:
        target_root = ""
    _REDIRECT_CACHE[domain] = target_root
    return target_root


def are_domains_compatible(ent_domain, rep_domain, entity_norm=""):
    """
    判断两个非空根域名是否可判定为同一企业关联域名：
    1. 根域名完全相同；
    2. 主干 SLD 相同或存在明确包含关系（较短主干 >= 4 字符）；
    3. 一方为品牌多词缩写域名（如 LC Waikiki -> lcw.com）且另一方包含品牌主干；
    4. 存在 HTTP 301/302 直接跳转同源关系。
    """
    if not ent_domain or not rep_domain:
        return True
    if ent_domain == rep_domain:
        return True

    sld_a = extract_domain_sld(ent_domain)
    sld_b = extract_domain_sld(rep_domain)
    if sld_a and sld_b:
        if sld_a == sld_b:
            return True
        short_sld, long_sld = (sld_a, sld_b) if len(sld_a) <= len(sld_b) else (sld_b, sld_a)
        if len(short_sld) >= 4 and short_sld in long_sld:
            return True

        # 品牌多词缩写域名校验（例如 "lc waikiki" -> lcw vs lcwaikiki）
        words = [w for w in entity_norm.split() if w]
        if len(words) >= 2:
            full_compact = ''.join(words)
            abbrev_candidates = {
                ''.join(w[0] for w in words),
                words[0] + ''.join(w[0] for w in words[1:]),
            }
            if (sld_a in abbrev_candidates and len(sld_a) >= 2 and (full_compact in sld_b or sld_b in full_compact)) or \
               (sld_b in abbrev_candidates and len(sld_b) >= 2 and (full_compact in sld_a or sld_a in full_compact)):
                return True

    # 轻量级跳转兜底检测
    if _probe_redirect_root(ent_domain) == rep_domain or _probe_redirect_root(rep_domain) == ent_domain:
        return True
    return False


def normalize_entity_name(name):
    """提取纯主体名并标准化（剥除报告标题后缀、法律后缀、变音符与标点），用于全等匹配"""
    if not name:
        return ""
    s = strip_diacritics(name)
    s = re.sub(r'\s*[-—–|]?\s*360°?\s*(企业)?战略情报报告.*$', '', s, flags=re.IGNORECASE)
    s = re.sub(
        r'(?<![a-zA-Z0-9])(AG|GmbH|LLC|Inc\.?|Ltd\.?\s*Sti\.?|Ltd\.?|Corp\.?|PLC|SA|SAS|BV|SE|S\.A\.B\.?|Co\.,\s*Ltd\.?|S\.p\.A\.?|Pty\s*Ltd\.?|Pty\s*Limited|Co\.?|Sp\.\s*z\s*o\.\s*o\.?|Sp\s*z\s*o\s*o|Spzoo|Spolka\s*z\s*o\s*o|s\.r\.o\.?|sro|A\.S\.?|AS|San\.\s*Tic\.?)(?![a-zA-Z0-9])',
        '',
        s,
        flags=re.IGNORECASE
    )
    s = re.sub(r"['’`\"“”]", '', s)
    s = re.sub(r'[\(\)\[\]（）\-—_,\.&+/\\:]', ' ', s)
    return re.sub(r'\s+', ' ', s).strip().lower()


def strip_parentheses(name):
    """剥除括号及其内部注释，如 'VitrA (Eczacıbaşı)' -> 'VitrA'"""
    if not name:
        return ""
    cleaned = re.sub(r'\s*[\(\[（][^)\]）]*[\)\]）]', '', name)
    return re.sub(r'\s+', ' ', cleaned).strip()


def _fold_with_index_map(text):
    """将文本折叠为去变音符版本，并记录每个折叠字符对应的原文本下标范围 (orig_start, orig_end)"""
    folded_chars = []
    index_map = []
    for idx, ch in enumerate(text):
        folded = strip_diacritics(ch)
        for fc in folded:
            folded_chars.append(fc)
            index_map.append((idx, idx + 1))
    return ''.join(folded_chars), index_map


def _inject_links_in_segment(segment_html, display_patterns, rep_url, rep_title, max_links):
    """在指定 HTML 片段的纯文本节点中注入超链接（跳过 <a>/<script>/<style>/<button>），兼容变音符并保留原文"""
    if max_links <= 0 or not segment_html:
        return segment_html, 0

    tokens = re.split(r'(<[^>]+>)', segment_html)
    in_skip_tag = 0
    injected = 0

    for i in range(len(tokens)):
        if injected >= max_links:
            break
        token = tokens[i]
        if token.startswith('<'):
            tag_match = re.match(r'<(/)?([a-zA-Z0-9]+)', token)
            if tag_match:
                is_closing = bool(tag_match.group(1))
                tag_name = tag_match.group(2).lower()
                if tag_name in ['a', 'script', 'style', 'button']:
                    if is_closing:
                        in_skip_tag = max(0, in_skip_tag - 1)
                    else:
                        in_skip_tag += 1
        elif in_skip_tag == 0:
            folded_token, idx_map = _fold_with_index_map(token)
            for pat in display_patterns:
                m = pat.search(folded_token)
                if m and m.start() < len(idx_map) and m.end() - 1 < len(idx_map):
                    orig_start = idx_map[m.start()][0]
                    orig_end = idx_map[m.end() - 1][1]
                    matched_text = token[orig_start:orig_end]
                    link_html = (
                        f'<a href="{rep_url}" target="_blank" rel="noopener noreferrer" '
                        f'class="text-[#ff641e] hover:underline font-semibold inline-flex items-center gap-0.5" '
                        f'title="点击查阅平台已收录报告：《{rep_title}》">{matched_text} '
                        f'<i data-lucide="external-link" size="11" class="inline opacity-80"></i></a>'
                    )
                    tokens[i] = token[:orig_start] + link_html + token[orig_end:]
                    injected += 1
                    break

    return ''.join(tokens), injected


def _build_text_patterns(raw_entity, primary_entity):
    """构造正文折叠匹配正则列表：优先匹配原名，其次去括号主名（均折叠变音符且大小写不敏感）"""
    candidates = []
    for cand in [raw_entity, primary_entity]:
        c = strip_diacritics((cand or '').strip())
        if c and len(re.sub(r'[^a-zA-Z0-9\u4e00-\u9fa5]', '', c)) >= 2:
            if c not in candidates:
                candidates.append(c)
    patterns = []
    for c in candidates:
        patterns.append(re.compile(rf'(?<![a-zA-Z0-9]){re.escape(c)}(?![a-zA-Z0-9])', re.IGNORECASE))
    return patterns


def search_entity_reports(entity_name, gtb_api_url, agent_api_key):
    """按实体名精准检索平台 customer 报告，避免全库翻页"""
    url = f"{gtb_api_url.rstrip('/')}/api/agent/reports?company={urllib.parse.quote(entity_name)}&category=customer"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {agent_api_key}"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            items = data.get('matched')
            if items is None:
                items = data.get('reports', [])
            return items or []
    except Exception as e:
        print(f"[WARN] 检索实体报告失败 ({entity_name}): {e}")
        return []


def auto_link_entities(html_content, gtb_api_url, agent_api_key):
    """
    自动识别报告中的竞争对手、核心供应商与关联企业，采用“分级置信度匹配 + 严防乱连”策略注入高亮超链接：
    - Tier 1: 根域名完全一致且国家不冲突（支持别名/子品牌跨名称精准互联）；
    - Tier 2: 名称标准化全等（支持去括号/去变音符）+ 主市场国一致 + 域名兼容（同根/同SLD/品牌缩写/跳转同源）；
    - Tier 3: 无国家无域名的供应商/关联方仅在词长 >= 4 且平台主市场国唯一无歧义时挂链。
    """
    self_company_norm = normalize_entity_name(extract_meta(html_content, 'company_name'))
    self_domain = extract_root_domain(extract_meta(html_content, 'company_website'))

    competitors = extract_meta(html_content, 'competitors')
    suppliers = extract_meta(html_content, 'suppliers')
    sister_parents = extract_meta(html_content, 'sister_parents')

    # 每项为 (entity_name, country, website, is_competitor)
    entities_meta = []
    if competitors:
        for e in competitors.split(','):
            parts = [p.strip() for p in e.split('|')]
            if len(parts) > 4:
                for i in range(0, len(parts), 4):
                    if parts[i]:
                        c_country = parts[i + 1] if i + 1 < len(parts) else ""
                        c_website = parts[i + 2] if i + 2 < len(parts) else ""
                        entities_meta.append((parts[i], c_country, c_website, True))
            elif parts and parts[0]:
                c_country = parts[1] if len(parts) > 1 else ""
                c_website = parts[2] if len(parts) > 2 else ""
                entities_meta.append((parts[0], c_country, c_website, True))
    for field in [suppliers, sister_parents]:
        if field:
            for e in field.split(','):
                e_clean = e.split('|')[0].strip()
                if e_clean:
                    entities_meta.append((e_clean, "", "", False))

    if not entities_meta:
        return html_content

    head_match = re.search(r'(<head.*?>.*?</head>)', html_content, re.IGNORECASE | re.DOTALL)
    if head_match:
        head_part = html_content[:head_match.end()]
        body_part = html_content[head_match.end():]
    else:
        head_part = ""
        body_part = html_content

    LEGAL_STOPWORDS = {
        'ltd', 'inc', 'corp', 'llc', 'gmbh', 'ag', 'plc', 'sa', 'sas', 'bv',
        'se', 'co', 'group', 'company', 'holdings', 'holding', 'international'
    }

    # 按实体名去重，优先保留竞品（带国家和官网元数据）
    dedup_entities = {}
    for name, c_country, c_website, is_comp in entities_meta:
        if name not in dedup_entities or (is_comp and not dedup_entities[name][2]):
            dedup_entities[name] = (c_country, c_website, is_comp)

    print(f"[INFO] 正在为 {len(dedup_entities)} 个关联实体执行平台知识图谱自动互联...")
    linked_count = 0

    for entity, (ent_country, ent_website, is_comp) in dedup_entities.items():
        primary_entity = strip_parentheses(entity)
        clean_word = re.sub(r'[^a-zA-Z0-9\u4e00-\u9fa5]', '', strip_diacritics(primary_entity or entity)).strip().lower()
        if len(clean_word) < 2 or clean_word in LEGAL_STOPWORDS:
            continue

        c_no_tld = re.sub(
            r'\.(com\.tr|com\.pl|co\.uk|com\.cn|com|ch|pl|de|ie|by|ru|fr|uk|eu|net|org|tr)$',
            '',
            (primary_entity or entity).strip(),
            flags=re.IGNORECASE
        ).strip()

        target_norms = set()
        for raw_name in [entity, primary_entity, c_no_tld]:
            norm = normalize_entity_name(raw_name)
            if norm and len(norm) >= 2 and norm not in LEGAL_STOPWORDS:
                target_norms.add(norm)
        if not target_norms:
            continue

        ent_domain = extract_root_domain(ent_website)

        # 跳过自链（不链接到当前报告自身）
        if (self_company_norm and self_company_norm in target_norms) or (self_domain and ent_domain and ent_domain == self_domain):
            continue

        search_query = c_no_tld if (c_no_tld and len(c_no_tld) >= 3) else (primary_entity or entity)
        reports_db = search_entity_reports(search_query, gtb_api_url, agent_api_key)
        if not reports_db and primary_entity and primary_entity != entity:
            reports_db = search_entity_reports(entity, gtb_api_url, agent_api_key)
        if not reports_db:
            continue

        # 分级置信度筛选候选报告
        tier1_matches = []  # 根域名完全一致 + 国家不冲突
        tier2_matches = []  # 名称全等 + 主市场国一致 + 域名兼容
        tier3_matches = []  # 无国家/无域名上下文下的精确名称匹配（需唯一性校验）

        for r in reports_db:
            if r.get('category') and r.get('category') != 'customer':
                continue
            rep_names = [
                r.get('primary_company') or '',
                r.get('company_name') or '',
                r.get('title') or '',
            ]
            rep_norms = {normalize_entity_name(n) for n in rep_names if n}
            rep_primary_norms = {normalize_entity_name(strip_parentheses(n)) for n in rep_names if n}
            all_rep_norms = rep_norms | rep_primary_norms

            rep_region = (r.get('market_region') or r.get('region') or r.get('country') or '').strip()
            rep_domain = extract_root_domain(r.get('website') or '')

            # 排除自链（按返回报告自身字段二次兜底）
            if (self_domain and rep_domain and rep_domain == self_domain) or (self_company_norm and self_company_norm in all_rep_norms):
                continue

            name_matched = bool(target_norms & all_rep_norms)
            primary_country_ok = is_country_match(ent_country, rep_region, primary_only_b=True)
            any_country_ok = is_country_match(ent_country, rep_region, primary_only_b=False)

            # Tier 1: 根域名 100% 一致 + 区域无冲突（可兼容子品牌/别名跨名匹配）
            if ent_domain and rep_domain and ent_domain == rep_domain and any_country_ok:
                tier1_matches.append(r)
                continue

            if not name_matched:
                continue

            # Tier 2: 有国家或域名上下文（主要是竞品），要求主市场国一致 + 域名兼容
            if ent_country or ent_domain:
                if ent_country and rep_region and not primary_country_ok:
                    continue
                if ent_domain and rep_domain:
                    matched_norm = next(iter(target_norms & all_rep_norms), "")
                    if not are_domains_compatible(ent_domain, rep_domain, matched_norm):
                        continue
                tier2_matches.append(r)
            else:
                # Tier 3: 无国家且无域名（suppliers / sister_parents），收紧词长避免短词误伤
                if len(clean_word) >= 4:
                    tier3_matches.append(r)

        matched = None
        if tier1_matches:
            matched = tier1_matches[0]
        elif tier2_matches:
            matched = tier2_matches[0]
        elif tier3_matches:
            # 无国家/无域名上下文时，若命中多个不同主市场国的同名实体则存在歧义，坚决不盲选
            distinct_primary_regions = {
                get_region_tokens(r.get('market_region') or r.get('region') or r.get('country') or '')[0][0]
                for r in tier3_matches
                if get_region_tokens(r.get('market_region') or r.get('region') or r.get('country') or '')[0]
            }
            if len(tier3_matches) == 1 or len(distinct_primary_regions) <= 1:
                matched = tier3_matches[0]

        if matched:
            rep_id = matched['id']
            rep_url = matched.get('url') or f"https://marketgraphic.cn/reports/{rep_id}"
            rep_title = matched.get('title', '')

            if rep_id in body_part or rep_url in body_part:
                continue

            display_patterns = _build_text_patterns(entity, primary_entity)
            if not display_patterns:
                continue

            entity_injected = 0
            # 优先在“竞品对比与市场定位”卡片区注入 1 次，避免名额全被前文消耗导致竞品栏无链
            comp_anchor = re.search(r'(竞品对比与市场定位.*?)(?=<section\b|<!--\s*═+|$)', body_part, re.DOTALL)
            if is_comp and comp_anchor:
                c_start, c_end = comp_anchor.span(1)
                comp_seg, cnt = _inject_links_in_segment(body_part[c_start:c_end], display_patterns, rep_url, rep_title, max_links=1)
                if cnt > 0:
                    body_part = body_part[:c_start] + comp_seg + body_part[c_end:]
                    entity_injected += cnt

            # 剩余名额（上限总计 2 处）在全正文按出现顺序补充
            remaining = 2 - entity_injected
            if remaining > 0:
                body_part, cnt = _inject_links_in_segment(body_part, display_patterns, rep_url, rep_title, max_links=remaining)
                entity_injected += cnt

            if entity_injected > 0:
                linked_count += entity_injected
                print(f"  [OK] 成功互联实体: [{entity}] -> 《{rep_title}》 (注入 {entity_injected} 处)")

    if linked_count > 0:
        print(f"[INFO] 知识图谱互联完成，共成功注入 {linked_count} 个互联跳转锚点。")
    return head_part + body_part

def publish_report_file(html_path, target_url=None, api_key=None, target_id=None):
    if not os.path.exists(html_path):
        print(f"[ERR] File not found: {html_path}")
        return False, None

    env_vars = find_and_load_env()
    gtb_api_url = target_url or os.environ.get('GTB_API_URL') or env_vars.get('GTB_API_URL', 'https://marketgraphic.cn')
    # 优先级：命令行 --key > 环境变量 GTB_API_KEY/AGENT_API_KEY > 本地 .env > 共享投稿 Key（默认零配置即用）
    agent_api_key = (
        api_key
        or os.environ.get('GTB_API_KEY')
        or os.environ.get('AGENT_API_KEY')
        or env_vars.get('GTB_API_KEY')
        or env_vars.get('AGENT_API_KEY')
        or 'gtb_contrib_5e9c2a8f4b1d7063e8a2c4f9b1d3a7c5'
    )
    submitter = (os.environ.get('GTB_SUBMITTER') or env_vars.get('GTB_SUBMITTER') or '').strip()

    with open(html_path, 'r', encoding='utf-8') as f:
        html_content = f.read()

    # 1. 自动执行关联企业与竞品的知识图谱超链接注入
    html_content = auto_link_entities(html_content, gtb_api_url, agent_api_key)

    # 2. 如果文件体积预估大于 850KB，预先进行内存自愈压缩
    if len(html_content.encode('utf-8')) > 850 * 1024:
        print(f"[INFO] 检测到 HTML 文件较大 ({len(html_content)} chars)，正在自动优化图片体积...")
        html_content = auto_compress_html_images(html_content)

    # 回写本地文件保持一致
    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(html_content)

    title_match = re.search(r'<title>(.*?)</title>', html_content, re.IGNORECASE)
    title = title_match.group(1).strip() if title_match else os.path.basename(html_path)

    summary = extract_meta(html_content, 'summary')
    regions = extract_meta(html_content, 'regions')
    products = extract_meta(html_content, 'products')
    company_name = extract_meta(html_content, 'company_name')
    meta_target_id = extract_meta(html_content, 'target_report_id')

    final_target_id = (target_id or meta_target_id or '').strip()

    # 强制修正：企业洞察 category meta 必须为 "customer"
    html_content = re.sub(
        r'(<meta\s+name=["\']category["\']\s+content=["\'])[^"\']*(["\'])',
        r'\g<1>customer\2',
        html_content,
        flags=re.IGNORECASE
    )

    region_val = regions.split(',')[0].strip() if regions else "欧洲"
    country_val = regions.split(',')[0].strip() if regions else "欧洲"
    industry_val = products.split(',')[0].strip() if products else "综合零售"

    payload = {
        "type": "report",
        "category": "customer",
        "title": title,
        "summary": summary if summary else title,
        "contentHtml": html_content,
        "region": region_val,
        "country": country_val,
        "industry": industry_val,
        "tags": [p.strip() for p in products.split(',')] if products else ["企业洞察"]
    }
    if submitter:
        payload["submitter"] = submitter

    if final_target_id:
        payload["target_report_id"] = final_target_id
        print(f"[INFO] 🎯 启用目标报告覆盖模式，指定 Report ID: {final_target_id}")

    endpoint = f"{gtb_api_url.rstrip('/')}/api/agent/publish"
    data = json.dumps(payload).encode('utf-8')

    req = urllib.request.Request(
        endpoint,
        data=data,
        headers={
            'Authorization': f'Bearer {agent_api_key}',
            'Content-Type': 'application/json; charset=utf-8'
        },
        method='POST'
    )

    print(f"[INFO] Publishing company insight report: {os.path.basename(html_path)}")
    print(f"[INFO] Target endpoint: {endpoint}")
    print(f"[INFO] Company: {company_name or 'N/A'}, Title: {title}")

    try:
        with urllib.request.urlopen(req) as resp:
            resp_body = resp.read().decode('utf-8')
            res = json.loads(resp_body)
            if res.get('success'):
                if res.get('status') == 'pending_review':
                    sub_id = res.get('submissionId') or 'N/A'
                    print(f"[OK] 报告已提交至待审核队列！Submission ID: {sub_id}")
                    print("[INFO] 管理员审核通过后将自动上线至 GlobalTradeBuddy 平台。")
                    return True, f"submission:{sub_id}"
                report_id = res.get('reportId') or res.get('id') or 'N/A'
                print(f"[OK] Report published successfully! ID: {report_id}")
                print(f"[OK] Online URL: https://marketgraphic.cn/reports/{report_id}")
                return True, report_id
            else:
                print(f"[ERR] Failed to publish: {res.get('error')}")
                return False, None
    except urllib.error.HTTPError as e:
        if e.code == 413:
            print("[WARN] 触发 HTTP 413 (Entity Too Large)，启动深度自愈压缩重试...")
            compressed_html = auto_compress_html_images(html_content, max_width=960, quality=65)
            payload["contentHtml"] = compressed_html
            retry_data = json.dumps(payload).encode('utf-8')
            retry_req = urllib.request.Request(
                endpoint,
                data=retry_data,
                headers={
                    'Authorization': f'Bearer {agent_api_key}',
                    'Content-Type': 'application/json; charset=utf-8'
                },
                method='POST'
            )
            try:
                with urllib.request.urlopen(retry_req) as resp:
                    res = json.loads(resp.read().decode('utf-8'))
                    if res.get('success'):
                        if res.get('status') == 'pending_review':
                            sub_id = res.get('submissionId') or 'N/A'
                            print(f"[OK] 自愈重试提交至待审核队列成功！Submission ID: {sub_id}")
                            return True, f"submission:{sub_id}"
                        report_id = res.get('reportId') or res.get('id') or 'N/A'
                        print(f"[OK] 自愈重试发布成功！ID: {report_id}")
                        return True, report_id
            except Exception as re_e:
                print(f"[ERR] 重试发布仍失败: {re_e}")
                return False, None

        err_msg = e.read().decode('utf-8') if e.fp else str(e)
        print(f"[ERR] HTTP {e.code} Error during upload: {err_msg}")
        return False, None
    except Exception as e:
        print(f"[ERR] Network or system error: {e}")
        return False, None

def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')

    parser = argparse.ArgumentParser(description="Publish Company Insight HTML report to GlobalTradeBuddy platform.")
    parser.add_argument("html_path", help="Path to the generated HTML report file.")
    parser.add_argument("--url", help="Target API URL (optional)")
    parser.add_argument("--key", help="Agent API Key (optional)")
    parser.add_argument("--target-id", help="Target Report ID to overwrite (optional, for updating existing reports)")

    args = parser.parse_args()
    success, report_id = publish_report_file(args.html_path, target_url=args.url, api_key=args.key, target_id=args.target_id)
    if not success:
        sys.exit(1)

if __name__ == "__main__":
    main()
