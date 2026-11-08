#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Market Graphic / Company Insight Report Publisher
自动将 Base64 嵌入完成的自包含 HTML 企业战略情报报告上传并发布至 GlobalTradeBuddy 平台。
"""

import os
import re
import json
import sys
import argparse
import urllib.request
import urllib.error

def load_env(env_path):
    env_vars = {}
    if not os.path.exists(env_path):
        return env_vars
    with open(env_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if '=' in line:
                key, val = line.split('=', 1)
                env_vars[key.strip()] = val.strip()
    return env_vars

def find_and_load_env():
    cur = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(os.getcwd(), '.env'),
    ]
    for _ in range(5):
        candidates.append(os.path.join(cur, '.env'))
        cur = os.path.dirname(cur)
        
    for p in candidates:
        if os.path.exists(p):
            return load_env(p)
    return {}

import ssl

def extract_meta(html, name):
    # 支持双引号和单引号包裹，并避免内容中的单引号导致截断
    match = re.search(r'<meta[^>]*?name=["\']' + re.escape(name) + r'["\'][^>]*?content=(["\'])(.*?)\1', html, re.IGNORECASE | re.DOTALL)
    if match:
        return match.group(2).strip()
    match_rev = re.search(r'<meta[^>]*?content=(["\'])(.*?)\1[^>]*?name=["\']' + re.escape(name) + r'["\']', html, re.IGNORECASE | re.DOTALL)
    if match_rev:
        return match_rev.group(2).strip()
    return ''

# ===========================================================================
# 实体清洗 + 知识图谱超链接自动注入
# ---------------------------------------------------------------------------
# 2026-09-22 平台升级：调度中心支持 competitors 的「增强管道格式（|）」，
#   名称|国家|官网|业态简介   （跳过某项写空即可，如 名称|||业态 / 名称|国家||业态）
# 因此所有消费实体 meta 的地方，都必须先做「管道切分 + strip」再使用纯净主体名，
# 否则 name|country|site|business 这种带后缀的字符串在全网报告库里永远匹配不上，
# 表现为「超链接静默丢失」。
# ===========================================================================
import urllib.parse
from html import escape as _html_escape

# 参与图谱互联的三类实体字段
ENTITY_FIELDS = ('competitors', 'suppliers', 'sister_parents')

# 环境开关：GTB_AUTO_LINK=0 / false / off 可整体关闭注入（默认开启，且任何异常都不阻断发布）
def _auto_link_enabled(cli_flag=None):
    if cli_flag is False:
        return False
    val = (os.environ.get('GTB_AUTO_LINK') or '').strip().lower()
    if val in ('0', 'false', 'no', 'off'):
        return False
    return True


def clean_entity_names(field_value):
    """把实体类 meta 的原始值清洗为「纯净主体名」列表（管道格式感知）。

    切分顺序：先按半角逗号分列 → 再按管道 '|' 取第 1 段 → strip。
    首段即平台规范要求的纯净商业名（已去除 AG/GmbH/Ltd/Inc/LLC 等法律后缀）。
    """
    names = []
    for item in (field_value or '').split(','):
        e_clean = item.split('|')[0].strip()
        if e_clean and e_clean not in names:
            names.append(e_clean)
    return names


def collect_entities(competitors='', suppliers='', sister_parents=''):
    """显式收集三类实体字段并做管道切分与去空格（与平台管道段位规范一一对应）。

    实现刻意保持与规范给出的伪代码同构，便于后续维护对照：
        entities = []
        for field in [competitors, suppliers, sister_parents]:
            if field:
                for e in field.split(','):
                    e_clean = e.split('|')[0].strip()
                    if e_clean:
                        entities.append(e_clean)
    """
    entities = []
    for field in [competitors, suppliers, sister_parents]:
        if field:
            for e in field.split(','):
                e_clean = e.split('|')[0].strip()
                if e_clean and e_clean not in entities:
                    entities.append(e_clean)
    return entities


def parse_entity_pipeline(field_value):
    """解析增强管道格式，返回结构化列表（供日志/调试查看各段位）。

    每项：{name, country, website, business, raw}
    段位不足时缺省为 ''（兼容 名称|国家||业态 这类跳过官网的写法）。
    """
    rows = []
    for item in (field_value or '').split(','):
        item = item.strip()
        if not item:
            continue
        segs = [s.strip() for s in item.split('|')]
        segs += [''] * (4 - len(segs))
        rows.append({
            'name': segs[0],
            'country': segs[1],
            'website': segs[2],
            'business': segs[3],
            'raw': item,
        })
    return rows


def fetch_report_library(api_url, api_key, timeout=8):
    """拉取平台「全网报告库」，构建 {主体名: 报告URL} 映射用于图谱互联。

    服务端（2026-10-30 升级）：GET /api/agent/reports?all=true
    单次网络请求即可拿全所有实体（服务端做字段瘦身：id/title/primary_company/website/products）。
    鉴权：Authorization: Bearer <AGENT_API_KEY>（兼容保留 x-agent-api-key 头）。

    优雅降级（Graceful Degradation）：超链接注入属于增值展示，任何网络超时或异常
    均静默降级返回 {} 并保留原始文本，不得阻断主发布流程，也不得据此记录
    "全公司级故障"。
    """
    mapping = {}
    try:
        url = f"{api_url.rstrip('/')}/api/agent/reports?all=true"
        req = urllib.request.Request(url, headers={
            'Authorization': f'Bearer {api_key}',
            'x-agent-api-key': api_key,  # 兼容旧网关
            'User-Agent': 'GTB-Agent-EntityLinker/1.0',
        })
        ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        for rep in (data.get('reports') or []):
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
                # 标题形如「Conair - 360° 企业战略情报报告」→ 取破折号前的商业名
                for sep in (' - ', ' – ', ' — ', '-', '—'):
                    if sep in title:
                        cands.append(title.split(sep)[0].strip())
                        break
            for c in cands:
                if c and c not in mapping:
                    mapping[c] = href
    except Exception as e:
        # 优雅降级：超链接注入受阻 ≠ 平台故障，静默保留原始文本继续发布
        print(f"[WARN] 知识图谱报告库拉取超时/异常，静默降级跳过超链接注入（不影响主发布流程）: {e}")
        return {}
    return mapping


# 参与模糊匹配的库名最小长度。低于此值的键（如 'Al'、'OO'、'3M'）一律不参与，
# 否则任何以该串开头的实体都会被吸附到同一篇报告上。
_FUZZY_MIN_KEY_LEN = 5


def _lookup_report(entity, entity_map):
    """在报告库映射里为实体名找报告 URL：精确 → 忽略大小写 → 前后缀包含。

    2026-10-12 修复：报告库索引中存在极短的历史键（'Al' → Al-Murad 报告），
    原逻辑的 `low.startswith(kl)` 会让 *所有* Al 开头的实体（Alps Alpine、
    All Rig Supply、Almaroma、Alke Total Confort…）被统一误链到同一篇报告。
    修复手段：
      1) 键长低于 _FUZZY_MIN_KEY_LEN 的一律跳过模糊匹配；
      2) 跳过被 entity-link HTML 污染的历史键（形如 '<a class="entity-link"…'）；
      3) 实体名自身过短（<4）时不做模糊匹配，只允许精确命中。
    """
    if entity in entity_map:
        return entity_map[entity]
    low = entity.lower()
    for k, v in entity_map.items():
        if k.lower() == low:
            return v
    if len(low) < 4:
        return None
    for k, v in entity_map.items():
        kl = k.lower()
        if len(kl) < _FUZZY_MIN_KEY_LEN:
            continue
        if '<' in k or '>' in k:
            continue
        if low in kl or kl.startswith(low) or low.startswith(kl):
            return v
    return None


def _is_self_like(entity, exclude_low):
    """实体名与报告主体名（或其别名）互为前缀/包含关系时视为"自身"，不应自链。

    典型场景：sister_parents 写了母公司 'Alps Alpine'，而本报告主体是
    'Alps Alpine Europe'——库里只有后者的报告，若链接就会形成 A→A 自链。
    """
    e = (entity or '').strip().lower()
    if not e:
        return False
    for x in exclude_low:
        if not x:
            continue
        if e == x:
            return True
        if len(e) < 4:
            continue
        if e.startswith(x) or x.startswith(e) or e in x or x in e:
            return True
    return False


def _mask_raw_blocks(html_content):
    """把 <script>/<style> 内容替换为等长占位，避免在其中注入超链接。"""
    store = {}

    def _sub(m):
        key = f"@@RAWBLOCK{len(store)}@@"
        store[key] = m.group(0)
        return key

    # 2026-10-12：<head>/<title> 一并掩码。此前标题文本被注入 entity-link 后，
    # 平台把带 HTML 的标题回写进报告标题与库索引，文件名会显示成
    # '<a class="entity-link" …>Alps Alpine</a> Europe - 360° 企业战略情报报告'。
    masked = re.sub(r'<(script|style|head|title)\b[^>]*>.*?</\1>', _sub, html_content,
                    flags=re.DOTALL | re.IGNORECASE)
    return masked, store


def _unmask_raw_blocks(masked, store):
    out = masked
    for k, v in store.items():
        out = out.replace(k, v)
    return out


def auto_link_entities(html_content, competitors='', suppliers='', sister_parents='',
                       entity_map=None, api_url='https://marketgraphic.cn', api_key=None,
                       exclude=None, max_links_per_entity=2,
                       link_class='entity-link', verbose=True):
    """把正文纯文本节点中的实体名，替换为指向全网报告库对应报告的 <a> 超链接。

    要点（本次升级核心）：
      1. 实体名统一先经 clean_entity_names()（split('|')[0].strip()）清洗，
         彻底避免管道后缀（国家/官网/业态）导致超链接匹配丢失；
      2. 只在「纯文本节点」中替换：跳过 <script>/<style>（先整体掩码）、
         跳过已在 <a>…</a> 内的文本、跳过标签属性；
      3. 每个实体默认最多注入 max_links_per_entity 处，且已存在同名链接则不重复注入（幂等）；
      4. 报告库里没有该主体时静默跳过，只记录到统计信息中。

    返回 (new_html, stats)。
    """
    stats = {'entities': [], 'linked': [], 'no_report': [], 'excluded': []}
    if entity_map is None:
        entity_map = {}
    if exclude is None:
        exclude = []

    entities = collect_entities(competitors, suppliers, sister_parents)
    stats['entities'] = list(entities)
    if not entities:
        if verbose:
            print("[LINK] 三个实体字段均为空（或全为管道空段），无需注入超链接。")
        return html_content, stats

    # 过滤：排除报告主体自身/别名，以及过短的名字
    exclude_low = {str(x).strip().lower() for x in exclude if str(x).strip()}
    candidates = []
    for e in entities:
        if len(e) < 2:
            stats['excluded'].append(e)
            continue
        if _is_self_like(e, exclude_low):
            stats['excluded'].append(e)
            continue
        href = _lookup_report(e, entity_map)
        if not href:
            stats['no_report'].append(e)
            continue
        # 幂等保护：仅当已存在「指向同一报告」的同名锚点时才跳过。
        # 注意不能写成 `>OBI</a>` 这种宽泛判断——报告里本来就可能存在指向
        # 其它站点（来源链接）的同名 <a>，那样会误判为"已注入"而漏掉图谱互联。
        esc_href = _html_escape(href, quote=True)
        if re.search(r'<a[^>]+href="' + re.escape(esc_href) + r'"[^>]*>\s*'
                     + re.escape(e) + r'\s*</a>', html_content):
            stats['linked'].append((e, href, 0))
            continue
        candidates.append((e, href))

    if not candidates:
        if verbose:
            print(f"[LINK] 实体清洗(管道切分)后共 {len(entities)} 个，"
                  f"报告库命中 0 个，未注入超链接。")
            if stats['no_report']:
                print(f"[LINK] 未在报告库中找到（跳过）: {', '.join(stats['no_report'])}")
            if stats['excluded']:
                print(f"[LINK] 因与报告主体同名/过短而排除: {', '.join(stats['excluded'])}")
        return html_content, stats

    # 长名优先，避免「Nedis」先命中导致「Nedis Group」类长名失配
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
        print(f"[LINK] 实体清洗(管道切分)后共 {len(entities)} 个；"
              f"报告库命中 {len(stats['linked'])} 个，实际注入超链接 {total_links} 处（{hit} 个主体）。")
        for name, href, c in stats['linked']:
            if c > 0:
                print(f"        - {name} ×{c} -> {href}")
        if stats['no_report']:
            print(f"[LINK] 未在报告库中找到（跳过）: {', '.join(stats['no_report'])}")
        if stats['excluded']:
            print(f"[LINK] 因与报告主体同名/过短而排除: {', '.join(stats['excluded'])}")
    return new_html, stats


def publish_report_file(html_path, target_url=None, api_key=None, target_id=None,
                        auto_link=None):
    if not os.path.exists(html_path):
        print(f"[ERR] File not found: {html_path}")
        return False

    # 读取环境变量
    env_vars = find_and_load_env()
    
    gtb_api_url = target_url or env_vars.get('GTB_API_URL', 'https://marketgraphic.cn')
    agent_api_key = api_key or env_vars.get('AGENT_API_KEY', 'automation_agent_secret')

    with open(html_path, 'r', encoding='utf-8') as f:
        html_content = f.read()

    title_match = re.search(r'<title>([\s\S]*?)</title>', html_content, re.IGNORECASE)
    title = title_match.group(1).strip() if title_match else "未命名企业战略情报报告"

    summary = extract_meta(html_content, 'summary')
    regions = extract_meta(html_content, 'regions')
    products = extract_meta(html_content, 'products')
    company_name = extract_meta(html_content, 'company_name')

    # 原地覆盖目标报告 ID：命令行 --target-id 优先，其次取 HTML 内的 target_report_id meta。
    # 用于"平台已存在同一主体报告时，在原有报告上覆盖更新"，保证 URL 与已解锁状态不变。
    meta_target_id = extract_meta(html_content, 'target_report_id')
    final_target_id = (target_id or meta_target_id or '').strip()

    # 尝试进行 GTB 标准行业品类自动校验与校正
    try:
        excel_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'references', 'GTB产品结构.xlsx')
        if os.path.exists(excel_path):
            import pandas as pd
            from difflib import get_close_matches
            df = pd.read_excel(excel_path)
            valid_set = set(df['行业名称 (Category CN)'].dropna().astype(str).str.strip())
            
            prod_list = [p.strip() for p in products.split(',') if p.strip()]
            corrected_prods = []
            has_changed = False
            for p in prod_list:
                if p in valid_set:
                    corrected_prods.append(p)
                else:
                    matches = get_close_matches(p, valid_set, n=1, cutoff=0.3)
                    if matches:
                        match_word = matches[0]
                        print(f"[AUTO-CORRECT] 非标品类词 '{p}' 自动更正为 GTB 标准名称 '{match_word}'")
                        corrected_prods.append(match_word)
                        html_content = html_content.replace(p, match_word)
                        has_changed = True
                    else:
                        corrected_prods.append(p)
            if has_changed:
                products = ', '.join(corrected_prods)
                title_match = re.search(r'<title>([\s\S]*?)</title>', html_content, re.IGNORECASE)
                title = title_match.group(1).strip() if title_match else title
    except Exception as ve:
        print(f"[WARN] GTB Category validation skipped: {ve}")

    # ---- 实体超链接自动注入（知识图谱互联，2026-09-22 升级）----
    # competitors 采用「增强管道格式」：名称|国家|官网|业态简介。
    # 注入前必须先做管道切分（split('|')[0].strip()）拿到纯净主体名，
    # 否则带管道后缀的字符串在报告库里匹配不上，超链接会静默丢失。
    if _auto_link_enabled(auto_link):
        try:
            competitors_meta = extract_meta(html_content, 'competitors')
            suppliers_meta = extract_meta(html_content, 'suppliers')
            sisters_meta = extract_meta(html_content, 'sister_parents')

            rows = parse_entity_pipeline(competitors_meta)
            if rows:
                print("[LINK] competitors 管道解析: " + " | ".join(
                    f"{r['name']}({r['country'] or '-'}/{r['business'] or '-'})" for r in rows))

            entity_map = fetch_report_library(gtb_api_url, agent_api_key)
            if not entity_map:
                print("[LINK] 报告库为空或拉取失败，跳过超链接注入。")
            else:
                print(f"[LINK] 全网报告库载入 {len(entity_map)} 个主体，开始匹配…")
                exclude = [company_name] + clean_entity_names(extract_meta(html_content, 'company_aliases'))
                html_content, _link_stats = auto_link_entities(
                    html_content,
                    competitors=competitors_meta,
                    suppliers=suppliers_meta,
                    sister_parents=sisters_meta,
                    entity_map=entity_map,
                    api_url=gtb_api_url,
                    api_key=agent_api_key,
                    exclude=exclude,
                )
        except Exception as le:
            # 图谱注入属于增值环节，任何异常都不得阻断发布
            print(f"[WARN] 超链接自动注入失败（不影响发布）: {le}")
    else:
        print("[LINK] 已按开关关闭实体超链接自动注入（GTB_AUTO_LINK=0 / --no-auto-link）。")

    # ---- regions 长度兜底（平台落库硬上限 100 字符，超长会 HTTP 500）----
    if regions and len(regions) > 100:
        cut = regions[:100]
        if ',' in cut:
            cut = cut[:cut.rfind(',')]
        print(f"[FIX] regions 超过 100 字符（{len(regions)}），已在内存中截断为 {len(cut)} 字符：{cut}")
        regions = cut

    payload = {
        "type": "report",
        "title": title,
        "summary": summary or "",
        "contentHtml": html_content,
        "region": regions.split(',')[0].strip() if regions else "全球",
        "country": regions if regions else "全球",
        "industry": products.split(',')[0].strip() if products else "综合品类",
        "tags": [p.strip() for p in products.split(',')] if products else ["企业洞察"]
    }

    if final_target_id:
        payload["target_report_id"] = final_target_id
        print(f"[INFO] 启用原地覆盖模式，目标 Report ID: {final_target_id}")

    endpoint = f"{gtb_api_url.rstrip('/')}/api/agent/publish"
    data = json.dumps(payload).encode('utf-8')

    req = urllib.request.Request(
        endpoint,
        data=data,
        headers={
            "Authorization": f"Bearer {agent_api_key}",
            "Content-Type": "application/json; charset=utf-8"
        },
        method='POST'
    )

    print(f"[INFO] Publishing company insight report: {os.path.basename(html_path)}")
    print(f"[INFO] Target endpoint: {endpoint}")
    print(f"[INFO] Company: {company_name or 'N/A'}, Title: {title}")

    ctx = ssl._create_unverified_context()
    try:
        with urllib.request.urlopen(req, timeout=90, context=ctx) as response:
            res_body = response.read().decode('utf-8')
            res_json = json.loads(res_body)
            print(f"[OK] Report published successfully! ID: {res_json.get('id') or res_json.get('reportId')}")
            return True
    except urllib.error.HTTPError as e:
        err_body = e.read().decode('utf-8')
        print(f"[ERR] HTTP {e.code} Error during upload: {err_body}")
    except Exception as e:
        print(f"[ERR] Network/Upload Error: {str(e)}")

    if gtb_api_url != "http://localhost:3000":
        local_endpoint = "http://localhost:3000/api/agent/publish"
        print(f"[RETRY] Trying local endpoint: {local_endpoint}")
        local_req = urllib.request.Request(
            local_endpoint,
            data=data,
            headers={
                "Authorization": f"Bearer {agent_api_key}",
                "Content-Type": "application/json; charset=utf-8"
            },
            method='POST'
        )
        try:
            with urllib.request.urlopen(local_req, timeout=10) as response:
                res_body = response.read().decode('utf-8')
                res_json = json.loads(res_body)
                print(f"[OK] Local publish successful! ID: {res_json.get('id')}")
                return True
        except Exception as le:
            print(f"[ERR] Local retry also failed: {str(le)}")

    return False

def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')

    parser = argparse.ArgumentParser(description="Upload and publish company insight HTML report to GlobalTradeBuddy platform.")
    parser.add_argument("html_path", help="Path to the generated HTML report file.")
    parser.add_argument("--url", help="Target API URL (optional)")
    parser.add_argument("--key", help="Agent API Key (optional)")
    parser.add_argument("--target-id", dest="target_id",
                        help="目标报告 ID，原地覆盖更新已有报告（可选；亦可由 HTML 内 <meta name=\"target_report_id\"> 指定）")
    parser.add_argument("--no-auto-link", action="store_true",
                        help="关闭实体超链接自动注入（等价于环境变量 GTB_AUTO_LINK=0）")

    args = parser.parse_args()
    success = publish_report_file(args.html_path, target_url=args.url, api_key=args.key,
                                 target_id=args.target_id,
                                 auto_link=False if args.no_auto_link else None)
    if not success:
        sys.exit(1)

if __name__ == '__main__':
    main()
