# -*- coding: utf-8 -*-
"""
Market Graphic / Category Insight Report Publisher
自动将 Base64 嵌入完成的自包含 HTML 洞察报告上传并发布至 GlobalTradeBuddy 平台。
内置：
1. 前置体积防护与图片语法自愈校验。
2. 官方完整高清 Market Graphic Logo 自动检测与自愈补全。
3. 渠道与竞品实体超链接自动注入（双向知识图谱互联）。
"""

import os
import re
import sys
import ssl
import json
import argparse
import urllib.request
import urllib.error
from html import escape as _html_escape

# 尝试导入 embed_images 模块以提供自愈与压缩能力
try:
    from embed_images import embed_images_in_html, sanitize_existing_base64, ensure_official_mg_logo
except ImportError:
    sys.path.insert(0, os.path.dirname(__file__))
    try:
        from embed_images import embed_images_in_html, sanitize_existing_base64, ensure_official_mg_logo
    except Exception:
        embed_images_in_html = None
        sanitize_existing_base64 = None
        ensure_official_mg_logo = None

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
    match = re.search(r'<meta[^>]*?name=["\']{}["\'][^>]*?content=["\']([^"\']*)["\']'.format(name), html, re.IGNORECASE)
    if match:
        return match[1].strip()
    match_rev = re.search(r'<meta[^>]*?content=["\']([^"\']*)["\'][^>]*?name=["\']{}["\']'.format(name), html, re.IGNORECASE)
    if match_rev:
        return match_rev[1].strip()
    return ''

# ===========================================================================
# 渠道与竞品实体清洗 + 知识图谱超链接自动注入
# ===========================================================================
def _auto_link_enabled(cli_flag=None):
    if cli_flag is False:
        return False
    val = (os.environ.get('GTB_AUTO_LINK') or '').strip().lower()
    if val in ('0', 'false', 'no', 'off'):
        return False
    return True

def clean_entity_names(field_value):
    names = []
    for item in (field_value or '').split(','):
        e_clean = item.split('|')[0].strip()
        if e_clean and e_clean not in names:
            names.append(e_clean)
    return names

def collect_entities(channels='', competitors='', suppliers='', sister_parents='', company_name=''):
    entities = []
    for field in [channels, competitors, suppliers, sister_parents, company_name]:
        if field:
            for item in field.split(','):
                e_clean = item.split('|')[0].strip()
                if e_clean and e_clean not in entities:
                    entities.append(e_clean)
    return entities

def fetch_report_library(api_url, api_key, timeout=8):
    """拉取平台全网报告库，构建 {主体名/渠道名: 报告URL} 映射表"""
    mapping = {}
    try:
        url = f"{api_url.rstrip('/')}/api/agent/reports?all=true"
        req = urllib.request.Request(url, headers={
            'Authorization': f'Bearer {api_key}',
            'x-agent-api-key': api_key,
            'User-Agent': 'GTB-Agent-EntityLinker/1.0',
        })
        ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        for rep in (data.get('reports') or []):
            # 严格门禁：只允许链接客户洞察（360°企业战略情报研报），严禁链接品类洞察报告（product）
            if (rep.get('category') or '').strip().lower() != 'customer':
                continue
            rid = (rep.get('id') or '').strip()
            href = (rep.get('url') or (f"{api_url.rstrip('/')}/reports/{rid}" if rid else '')).strip()
            if not href:
                continue
            cands = []
            if rep.get('primary_company'):
                cands.append(str(rep['primary_company']).strip())
            title = str(rep.get('title') or '').strip()
            if title:
                cands.append(title)
                for sep in (' - ', ' – ', ' — ', '-', '—'):
                    if sep in title:
                        cands.append(title.split(sep)[0].strip())
                        break
            for c in cands:
                if c and c not in mapping:
                    mapping[c] = href
    except Exception as e:
        print(f"[WARN] 知识图谱报告库拉取超时或异常，静默降级跳过超链接注入: {e}")
        return {}
    return mapping

_FUZZY_MIN_KEY_LEN = 3

def _lookup_report(entity, entity_map):
    """在报告库映射中查找对应报告 URL（精确 -> 忽略大小写 -> 独立单词匹配，严禁子串包含误伤）"""
    if entity in entity_map:
        return entity_map[entity]
    low = entity.strip().lower()
    for k, v in entity_map.items():
        if k.strip().lower() == low:
            return v
    # 严格独立单词匹配：防止如 ozon 误伤 autozone 等子串问题
    try:
        pattern = re.compile(rf'\b{re.escape(low)}\b', re.IGNORECASE)
        for k, v in entity_map.items():
            if '<' in k or '>' in k:
                continue
            if pattern.search(k):
                return v
    except Exception:
        pass
    return None

def _mask_raw_blocks(html_content):
    store = {}
    def _sub(m):
        key = f"@@RAWBLOCK{len(store)}@@"
        store[key] = m.group(0)
        return key
    masked = re.sub(r'<(script|style|head|title)\b[^>]*>.*?</\1>', _sub, html_content,
                    flags=re.DOTALL | re.IGNORECASE)
    return masked, store

def _unmask_raw_blocks(masked, store):
    out = masked
    for k, v in store.items():
        out = out.replace(k, v)
    return out

def ensure_entity_link_css(html_content):
    """确保 HTML 中包含 .entity-link 专用高亮样式"""
    if '.entity-link' in html_content:
        return html_content
    css_rule = """
        /* 知识图谱互联超链接：由 publish_report.py 自动注入 */
        .entity-link {
            color: var(--primary, #ff641e);
            text-decoration: none;
            border-bottom: 1px dashed rgba(255, 100, 30, 0.45);
            font-weight: 500;
            transition: var(--transition, all 0.2s ease);
        }
        .entity-link::after {
            content: " ↗";
            font-size: 0.78em;
            margin-left: 1px;
            opacity: 0.75;
        }
        .entity-link:hover {
            opacity: 0.85;
            border-bottom: 1px solid var(--primary, #ff641e);
        }
    """
    if '</style>' in html_content:
        return html_content.replace('</style>', f"{css_rule}\n    </style>", 1)
    elif '</head>' in html_content:
        return html_content.replace('</head>', f"<style>{css_rule}</style>\n</head>", 1)
    return html_content

def auto_link_entities(html_content, channels='', competitors='', suppliers='', sister_parents='',
                       company_name='', entity_map=None, max_links_per_entity=2,
                       link_class='entity-link', verbose=True):
    """把正文纯文本节点中的渠道与竞品名，替换为指向全网报告库对应研报的 <a> 超链接"""
    stats = {'entities': [], 'linked': [], 'no_report': [], 'excluded': []}
    if not entity_map:
        return html_content, stats

    entities = collect_entities(channels, competitors, suppliers, sister_parents, company_name)
    stats['entities'] = list(entities)
    if not entities:
        return html_content, stats

    candidates = []
    for e in entities:
        if len(e) < 2:
            stats['excluded'].append(e)
            continue
        href = _lookup_report(e, entity_map)
        if not href:
            stats['no_report'].append(e)
            continue
        esc_href = _html_escape(href, quote=True)
        # 幂等保护：若已存在指向同一报告的同名链接则跳过
        if re.search(r'<a[^>]+href="' + re.escape(esc_href) + r'"[^>]*>\s*' + re.escape(e) + r'\s*</a>', html_content):
            stats['linked'].append((e, href, 0))
            continue
        candidates.append((e, href))

    if not candidates:
        if verbose:
            print(f"[LINK] 渠道与竞品实体清洗后共 {len(entities)} 个，报告库命中 0 个。")
        return html_content, stats

    # 优先匹配较长的名称，防止短名抢先失配
    candidates.sort(key=lambda x: len(x[0]), reverse=True)
    counter = {name: 0 for name, _ in candidates}

    masked, raw_store = _mask_raw_blocks(html_content)
    tokens = re.split(r'(<[^>]+>)', masked)
    a_depth = 0
    for i, tok in enumerate(tokens):
        if tok.startswith('<'):
            low = tok.lower()
            if re.match(r'<\s*a\b', low) and not low.startswith('</'):
                a_depth += 1
            elif low.startswith('</a'):
                a_depth = max(0, a_depth - 1)
            continue
        if not tok or a_depth > 0:
            continue
        text = tok
        for name, href in candidates:
            if counter[name] >= max_links_per_entity:
                continue
            if name not in text:
                continue
            anchor = (f'<a class="{link_class}" href="{_html_escape(href, quote=True)}" '
                      f'target="_blank" rel="noopener">{name}</a>')
            text = text.replace(name, anchor, 1)
            counter[name] += 1
        tokens[i] = text

    new_html = _unmask_raw_blocks(''.join(tokens), raw_store)
    for name, href in candidates:
        stats['linked'].append((name, href, counter[name]))

    if verbose:
        hit = len([1 for _, _, c in stats['linked'] if c > 0])
        total_links = sum(c for _, _, c in stats['linked'])
        print(f"[LINK] 渠道与实体清洗后共 {len(entities)} 个；"
              f"报告库命中 {len(stats['linked'])} 个，实际注入知识图谱超链接 {total_links} 处（{hit} 个主体）。")
        for name, href, c in stats['linked']:
            if c > 0:
                print(f"       ✓ {name} ({c} 处) -> {href}")

    return new_html, stats

# ===========================================================================
# 报告发布核心流程
# ===========================================================================
def publish_report_file(html_path, target_url=None, api_key=None, enable_link=True):
    if not os.path.exists(html_path):
        print(f"[ERR] File not found: {html_path}")
        return False

    # 1. 前置健康自检与体积自愈防护
    file_size_kb = os.path.getsize(html_path) / 1024
    if file_size_kb > 1200 and embed_images_in_html:
        print(f"[INFO] HTML file size is large ({file_size_kb:.1f} KB). Running automatic optimization...")
        try:
            embed_images_in_html(html_path)
        except Exception as e:
            print(f"[WARN] Auto-optimization error: {e}")

    # 读取环境变量
    env_vars = find_and_load_env()
    
    gtb_api_url = target_url or os.environ.get('GTB_API_URL') or env_vars.get('GTB_API_URL', 'https://marketgraphic.cn')
    # 优先级：命令行 --key > 环境变量 GTB_API_KEY/AGENT_API_KEY > 本地 .env > 共享投稿 Key（团队零配置即用）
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

    # 清洗可能存在的重复 Base64 前缀
    if sanitize_existing_base64:
        html_content = sanitize_existing_base64(html_content)

    # 强制自愈：无条件检测并补全/修复 Market Graphic 官方完整高清 Base64 Logo，并同步回写本地
    if ensure_official_mg_logo:
        fixed_content = ensure_official_mg_logo(html_content)
        if fixed_content != html_content:
            html_content = fixed_content
            try:
                with open(html_path, 'w', encoding='utf-8') as f:
                    f.write(html_content)
                print(f"[OK] Auto-healed official Market Graphic Logo and synchronized to: {os.path.basename(html_path)}")
            except Exception as e:
                print(f"[WARN] Failed to write back healed logo to local file: {e}")

    # 强制修正：category meta 必须为 "product"（服务端枚举校验）
    html_content = re.sub(
        r'(<meta\s+name=["\']category["\']\s+content=["\'])[^"\']*(["\'])',
        r'\g<1>product\2',
        html_content,
        flags=re.IGNORECASE
    )

    # 提取关键信息
    title_match = re.search(r'<title>(.*?)</title>', html_content, re.IGNORECASE)
    title = title_match.group(1).strip() if title_match else os.path.basename(html_path)

    summary = extract_meta(html_content, 'summary')
    regions = extract_meta(html_content, 'regions')
    products = extract_meta(html_content, 'products')
    channels = extract_meta(html_content, 'channels')
    competitors = extract_meta(html_content, 'competitors')
    suppliers = extract_meta(html_content, 'suppliers')
    sister_parents = extract_meta(html_content, 'sister_parents')
    company_name = extract_meta(html_content, 'company_name')

    # 2. 知识图谱超链接自动注入（如果平台上有对应渠道/竞品报告，自动生成超链接）
    if _auto_link_enabled(enable_link):
        entity_map = fetch_report_library(gtb_api_url, agent_api_key)
        if entity_map:
            new_html, link_stats = auto_link_entities(
                html_content,
                channels=channels,
                competitors=competitors,
                suppliers=suppliers,
                sister_parents=sister_parents,
                company_name=company_name,
                entity_map=entity_map,
                verbose=True
            )
            new_html = ensure_entity_link_css(new_html)
            if new_html != html_content:
                html_content = new_html
                try:
                    with open(html_path, 'w', encoding='utf-8') as f:
                        f.write(html_content)
                    print(f"[OK] Successfully injected entity links and synced back to: {os.path.basename(html_path)}")
                except Exception as e:
                    print(f"[WARN] Failed to write back linked HTML to local file: {e}")

    # 尝试进行 GTB 标准行业品类自动校验与校正
    try:
        cur_dir = os.path.dirname(os.path.abspath(__file__))
        ref_xlsx = os.path.join(cur_dir, "..", "references", "GTB产品结构.xlsx")
        if os.path.exists(ref_xlsx):
            import openpyxl
            wb = openpyxl.load_workbook(ref_xlsx, data_only=True)
            ws = wb.active
            std_categories = set()
            for row in ws.iter_rows(min_row=2, values_only=True):
                if row:
                    if len(row) > 1 and row[1]:
                        std_categories.add(str(row[1]).strip())
                    if row[0]:
                        std_categories.add(str(row[0]).strip())
            
            if products:
                prod_list = [p.strip() for p in products.split(',') if p.strip()]
                invalid_prods = [p for p in prod_list if p not in std_categories]
                if invalid_prods:
                    print(f"[WARN] 检测到以下品类不符合 GTB 54个标准行业名称: {invalid_prods}")
                    print(f"       请确保使用 references/GTB产品结构.xlsx 中的标准行业名称！")
    except Exception:
        pass

    region_val = regions.split(',')[0].strip() if regions else "北美"
    country_val = regions.split(',')[0].strip() if regions else "美国"
    industry_val = products.split(',')[0].strip() if products else "家居日用品"

    payload = {
        "type": "report",
        "category": "product",
        "title": title,
        "summary": summary if summary else title,
        "contentHtml": html_content,
        "region": region_val,
        "country": country_val,
        "industry": industry_val,
        "tags": [p.strip() for p in products.split(',')] if products else ["品类洞察"]
    }
    if submitter:
        payload["submitter"] = submitter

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

    final_kb = len(data) / 1024
    print(f"[INFO] Publishing report: {os.path.basename(html_path)} (Payload: {final_kb:.1f} KB)")
    print(f"[INFO] Target endpoint: {endpoint}")
    print(f"[INFO] Title: {title}")

    try:
        with urllib.request.urlopen(req) as resp:
            resp_body = resp.read().decode('utf-8')
            res = json.loads(resp_body)
            if res.get('success'):
                if res.get('status') == 'pending_review':
                    sub_id = res.get('submissionId') or 'N/A'
                    print(f"[OK] 报告已提交至待审核队列！Submission ID: {sub_id}")
                    print("[INFO] 管理员审核通过后将自动上线至 GlobalTradeBuddy 平台。")
                    return True
                report_id = res.get('reportId') or res.get('id') or 'N/A'
                print(f"[OK] Report published successfully! ID: {report_id}")
                print(f"[OK] Online URL: https://marketgraphic.cn/reports/{report_id}")
                return True
            else:
                print(f"[ERR] Failed to publish: {res.get('error')}")
                return False
    except urllib.error.HTTPError as e:
        err_msg = e.read().decode('utf-8') if e.fp else str(e)
        print(f"[ERR] HTTP {e.code} Error during upload: {err_msg}")
        
        # 降级尝试本地开发环境
        if 'localhost' not in gtb_api_url and '127.0.0.1' not in gtb_api_url:
            local_url = "http://localhost:3000/api/agent/publish"
            print(f"[RETRY] Trying local endpoint: {local_url}")
            try:
                local_req = urllib.request.Request(
                    local_url,
                    data=data,
                    headers={
                        'Authorization': f'Bearer {agent_api_key}',
                        'Content-Type': 'application/json; charset=utf-8'
                    },
                    method='POST'
                )
                with urllib.request.urlopen(local_req) as local_resp:
                    res = json.loads(local_resp.read().decode('utf-8'))
                    if res.get('success'):
                        print(f"[OK] Local fallback succeeded! ID: {res.get('reportId') or res.get('id')}")
                        return True
            except Exception as local_e:
                print(f"[ERR] Local retry also failed: {local_e}")

        return False
    except Exception as e:
        print(f"[ERR] Network or system error: {e}")
        return False

def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')

    parser = argparse.ArgumentParser(description="Publish Category Insight HTML report to GlobalTradeBuddy platform.")
    parser.add_argument("html_path", help="Path to the generated HTML report file.")
    parser.add_argument("--url", help="Target API URL (optional)")
    parser.add_argument("--key", help="Agent API Key (optional)")
    parser.add_argument("--no-link", action="store_true", help="Disable automatic entity hyperlinking")

    args = parser.parse_args()
    success = publish_report_file(args.html_path, target_url=args.url, api_key=args.key, enable_link=not args.no_link)
    if not success:
        sys.exit(1)

if __name__ == "__main__":
    main()
