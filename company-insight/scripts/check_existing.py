#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Company Insight · 前置查重脚本（Hard Gate 0）

调研启动前调用，判断平台是否已收录目标主体的报告。
查重由平台服务端完成（GET /api/agent/reports?company=... 返回 exists/matched），
匹配键是报告的 <meta name="company_name">（服务端字段 primary_company），并兼容 company_aliases。

用法：
  python check_existing.py --company "Epoca International"
  python check_existing.py --company "艾普柯" --json
  python check_existing.py --company "Beka" --website "https://fencing.bekaert.com"   # 带官网做根域名消歧
  python check_existing.py --search "泳帽"
  python check_existing.py --all

退出码（供自动化串联判断，勿改）：
  0 = 无重复（NEW，可继续调研；含「同名但根域名不同」的消歧放行）
  3 = 发现重复（EXISTS，应阻断；含跨国同源分支）
  1 = 请求失败（无法判定，按失败处理，不要当作"无重复"放行）
"""
import sys
import os
import io
import json
import argparse
import urllib.request
import urllib.parse
import urllib.error

# 确保 Windows 控制台输出 UTF-8
if sys.platform.startswith('win'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

EXIT_OK_NEW = 0
EXIT_EXISTS = 3
EXIT_ERROR = 1

# 结果标记（SKILL.md 依据这两个标记判断分支，勿改字符串）
MARK_NEW = '[无重复]'
MARK_EXISTS = '[发现重复/已存在]'
MARK_ERROR = '[查重失败]'


def _load_env_file(path):
    env = {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, v = line.split('=', 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    except Exception:
        pass
    return env


def find_env():
    """按 环境变量 -> 当前工作目录/.env -> 脚本所在目录逐级向上 的顺序解析配置。

    本技能根目录的 .env 是指向 Globaltradebuddy 项目 .env 的软链，
    工作区根目录（如 Reports/.env）通常也有一份，两者都兼容。
    """
    env = {}
    cur = os.path.dirname(os.path.abspath(__file__))
    candidates = [os.path.join(os.getcwd(), '.env')]
    for _ in range(6):
        candidates.append(os.path.join(cur, '.env'))
        cur = os.path.dirname(cur)

    for p in candidates:
        if not os.path.exists(p):
            continue
        loaded = _load_env_file(p)
        # 以第一个真正带 AGENT_API_KEY 的 env 为准
        if loaded.get('AGENT_API_KEY'):
            env = loaded
            break
        if loaded and not env:
            env = loaded

    for k in ('GTB_API_URL', 'AGENT_API_KEY'):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


# 常见多段公域后缀（apex 提取时需多取一段），覆盖跨境电商高频国别。
_MULTIPART_SUFFIXES = {
    'co.uk', 'org.uk', 'me.uk', 'co.jp', 'or.jp', 'ne.jp',
    'com.au', 'net.au', 'org.au', 'co.nz', 'net.nz', 'org.nz',
    'com.cn', 'net.cn', 'org.cn', 'com.hk', 'com.tw',
    'co.za', 'com.br', 'com.mx', 'co.kr', 'com.sg', 'com.my',
    'co.in', 'com.tr', 'com.ar', 'com.ua', 'co.il',
}


def apex_domain(url_or_host):
    """从任意 URL 或主机名提取根域名（Apex Domain）。

    例：
      https://fencing.bekaert.com/about  ->  bekaert.com
      www.bedsab.se                      ->  bedsab.se
      shop.example.co.uk                 ->  example.co.uk
    无效输入返回 ''。
    """
    if not url_or_host:
        return ''
    s = str(url_or_host).strip().lower()
    if not s:
        return ''
    if '://' in s:
        s = s.split('://', 1)[1]
    s = s.split('/', 1)[0]          # 去路径
    s = s.split('?', 1)[0].split('#', 1)[0]
    s = s.split('@')[-1]            # 去 userinfo
    s = s.split(':', 1)[0]          # 去端口
    s = s.rstrip('.')
    if not s or ' ' in s or '%' in s or '.' not in s:
        return ''                   # 非法主机名 / 无效输入
    parts = s.split('.')
    if len(parts) <= 2:
        return s
    last2 = '.'.join(parts[-2:])
    if last2 in _MULTIPART_SUFFIXES:
        return '.'.join(parts[-3:])
    return last2


def disambiguate_matches(matched, our_website):
    """同名/相似候选报告的「根域名消歧」判定。

    返回 (action, detail)：
      - ('block',  ...)  同源或无法判定 → 维持 EXISTS 阻断
      - ('allow',  ...)  全部候选与我方官网根域名均不同 → 消歧放行（独立同名企业）

    规则（保守优先）：
      1) 任一候选与我方官网同根域名 → 跨国同源分支，阻断；
      2) 我方未提供官网，或候选全部无 website → 无法比对，保守阻断；
      3) 全部候选均带 website 且根域名与我方完全不同 → 放行。
    """
    our_apex = apex_domain(our_website)
    if not our_apex:
        return 'block', '待调研主体未提供官网，无法做根域名消歧'
    pairs = []
    for rep in matched or []:
        site = (rep.get('website') or '').strip()
        pairs.append((site, apex_domain(site) if site else ''))
    if not pairs:
        return 'block', '候选报告均未登记 website，无法比对'
    for site, apex in pairs:
        if apex and apex == our_apex:
            return 'block', f'候选报告官网与待调研主体同源（{our_apex}），判为跨国同源分支'
    if all(apex for _, apex in pairs):
        detail = '候选官网根域名 ' + ' / '.join(a for _, a in pairs) + f' 均不同于待调研主体 {our_apex}，判为独立同名企业'
        return 'allow', detail
    return 'block', '部分候选未登记 website，无法完成全部比对'


def check_reports(company=None, product=None, region=None, search=None, all_reports=False):
    env = find_env()
    api_url = (env.get('GTB_API_URL') or 'https://marketgraphic.cn').rstrip('/')
    api_key = env.get('AGENT_API_KEY') or 'automation_agent_secret'

    params = {'apiKey': api_key}
    if company:
        params['company'] = company
    if product:
        params['product'] = product
    if region:
        params['region'] = region
    if search:
        params['search'] = search
    if all_reports:
        params['all'] = 'true'

    target_url = f"{api_url}/api/agent/reports?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(
        target_url,
        headers={
            'Authorization': f'Bearer {api_key}',
            'x-agent-api-key': api_key,  # 兼容旧网关
            'User-Agent': 'GTB-Agent-DuplicateChecker/1.0',
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        try:
            err_json = json.loads(e.read().decode('utf-8'))
            return {'error': err_json.get('error') or f"HTTP {e.code}: {e.reason}"}
        except Exception:
            return {'error': f"HTTP {e.code}: {e.reason}"}
    except Exception as e:
        return {'error': f"Request failed: {str(e)}"}


def main():
    parser = argparse.ArgumentParser(description="Company Insight 报告前置查重（调研启动前强制调用）")
    parser.add_argument('--company', type=str, help="按企业名称查重（如: Epoca International / 艾普柯）")
    parser.add_argument('--website', type=str, default=None,
                        help="待调研主体官网 URL（可选）。提供后启用根域名消歧：候选报告同名但官网根域名"
                             "完全不同（如 beka-cookware.com vs beka.cl）→ 判独立同名企业，消歧放行；"
                             "根域名一致 → 跨国同源分支，维持阻断。")
    parser.add_argument('--product', type=str, help="按产品/品类查重（如: 泳帽, 高顶灯）")
    parser.add_argument('--region', type=str, help="目标国家或区域（如: 加拿大, 美国, 英国）")
    parser.add_argument('--search', type=str, help="通用关键词模糊搜索")
    parser.add_argument('--all', action='store_true', help="获取平台全量报告清单")
    parser.add_argument('--json', action='store_true', help="以 JSON 输出结果（供脚本消费）")
    args = parser.parse_args()

    if not (args.company or args.product or args.search or args.all):
        parser.print_help()
        sys.exit(2)

    result = check_reports(
        company=args.company,
        product=args.product,
        region=args.region,
        search=args.search,
        all_reports=args.all,
    )

    if 'error' in result:
        if args.json:
            print(json.dumps({'status': 'error', 'error': result['error']}, ensure_ascii=False))
        else:
            print(f"{MARK_ERROR} 查重请求失败: {result['error']}", file=sys.stderr)
        sys.exit(EXIT_ERROR)

    if args.all:
        total = result.get('total', 0)
        reports = result.get('reports', [])
        if args.json:
            print(json.dumps({'total': total, 'reports': reports}, ensure_ascii=False))
        else:
            print(f"平台当前共有 {total} 篇报告：")
            for i, rep in enumerate(reports, 1):
                print(f"  {i}. [{rep.get('category', 'report')}] {rep.get('title')} "
                      f"({rep.get('market_region', '全球')}) - {rep.get('created_at')} -> {rep.get('url')}")
        sys.exit(EXIT_OK_NEW)

    exists = bool(result.get('exists', False))
    matched = result.get('matched', []) or []

    # 根域名消歧（2026-10-30 升级）：仅在命中候选且提供了官网时启用。
    # 放行时输出 MARK_NEW（SKILL.md 分支依赖该标记），并附加 [消歧放行] 说明行。
    disambiguated = False
    disambig_detail = ''
    if exists and matched and args.website:
        action, disambig_detail = disambiguate_matches(matched, args.website)
        if action == 'allow':
            disambiguated = True

    if args.json:
        payload = {'status': ('new' if disambiguated else ('exists' if exists else 'new')),
                   'exists': exists,
                   'disambiguated': disambiguated,
                   'disambig_detail': disambig_detail,
                   'count': result.get('count', len(matched)),
                   'matched': matched}
        print(json.dumps(payload, ensure_ascii=False))
        sys.exit(EXIT_OK_NEW if disambiguated else (EXIT_EXISTS if exists else EXIT_OK_NEW))

    if exists and not disambiguated:
        print(f"{MARK_EXISTS} 平台已存在 {len(matched)} 篇相关报告：")
        for i, rep in enumerate(matched, 1):
            print(f"  {i}. 《{rep.get('title')}》")
            print(f"     - 报告 ID（用于原地覆盖）: {rep.get('id')}")
            if rep.get('primary_company'):
                print(f"     - 标准主体名: {rep.get('primary_company')}")
            print(f"     - 类别: {rep.get('category')} | 区域: {rep.get('market_region')}")
            if rep.get('website'):
                print(f"     - 已有报告官网: {rep.get('website')}")
            print(f"     - 发布日期: {rep.get('created_at')}")
            print(f"     - 查看链接: {rep.get('url')}")
        if args.website:
            print(f"  [消歧判定] {disambig_detail}")
        sys.exit(EXIT_EXISTS)

    if disambiguated:
        print(f"{MARK_NEW} 平台存在同名候选，但根域名消歧判定为独立同名企业，允许安全新建：")
        print(f"  [消歧放行] {disambig_detail}")
        for i, rep in enumerate(matched, 1):
            print(f"  参考{i}. 《{rep.get('title')}》 -> {rep.get('url')}")
        sys.exit(EXIT_OK_NEW)

    print(f"{MARK_NEW} 平台尚未收录该主体报告，可放心开始调研（新建模式）。")
    sys.exit(EXIT_OK_NEW)


if __name__ == '__main__':
    main()
