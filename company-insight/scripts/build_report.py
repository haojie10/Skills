#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
根据 company-insight 模板批量生成企业洞察报告。
用法: python build_report.py <data.json> <output.html>
data.json 包含模板所有占位符对应的内容。
"""
import json
import re
import sys
import os

TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'report-template.html')

def main():
    if len(sys.argv) < 3:
        print("Usage: build_report.py <data.json> <output.html>")
        sys.exit(1)
    data_path, out_path = sys.argv[1], sys.argv[2]

    with open(data_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    with open(TEMPLATE, 'r', encoding='utf-8') as f:
        html = f.read()

    # 替换 banner 相关占位符（无真实图片时置空，由容错逻辑隐藏横幅）
    html = html.replace('{{BANNER_IMAGE_BASE64}}', data.get('banner_image', ''))
    html = html.replace('{{BANNER_ALT}}', data.get('banner_alt', ''))
    html = html.replace('{{BANNER_LOCATION}}', data.get('banner_location', ''))
    html = html.replace('{{BANNER_TITLE}}', data.get('banner_title', data.get('company_name', '')))

    # 注：横幅「占位符未替换」的探测串已改为模板内的裸串 'BANNER_IMAGE_BASE64'
    # （见 report-template.html 的 hideBrokenBanner）。原先这里对 src.indexOf('{{...}}')
    # 做字符串修补，但它执行在占位符替换之后，永远不会命中，属于死代码，故移除。

    # 通用占位符替换
    placeholders = {
        '{{CATEGORY}}': data.get('category', 'customer'),
        '{{SUMMARY}}': data.get('summary', ''),
        '{{COMPANY_NAME}}': data.get('company_name', ''),
        '{{COMPANY_ALIASES}}': data.get('company_aliases', ''),
        '{{COMPANY_WEBSITE}}': data.get('company_website', ''),
        '{{COMPETITORS}}': data.get('competitors', ''),
        '{{PRODUCTS}}': data.get('products', ''),
        '{{REGIONS}}': data.get('regions', ''),
        '{{CHANNELS}}': data.get('channels', ''),
        '{{SUPPLIERS}}': data.get('suppliers', ''),
        '{{CUSTOMERS}}': data.get('customers', ''),
        '{{SISTER_PARENTS}}': data.get('sister_parents', ''),
        '{{TIER_LEVEL}}': data.get('tier_level', '目标客户'),
        '{{REPORT_SUBTITLE}}': data.get('subtitle', ''),
        '{{SECTION_1_OVERVIEW}}': data.get('section1_overview', ''),
        '{{SECTION_1_REGISTRATION_TABLE}}': data.get('section1_registration', ''),
        '{{SECTION_1_BRAND_MATRIX}}': data.get('section1_brand_matrix', ''),
        '{{SECTION_1_TIMELINE}}': data.get('section1_timeline', ''),
        '{{FINANCE_CHART1_TITLE}}': data.get('finance_chart1_title', '业务构成'),
        '{{CHART1_OPTION}}': data.get('chart1_option', '{}'),
        '{{SECTION_2_INSIGHTS}}': data.get('section2_insights', ''),
        '{{CHANNEL_CHART_TITLE}}': data.get('channel_chart_title', '渠道分布'),
        '{{CHART2_OPTION}}': data.get('chart2_option', '{}'),
        '{{SECTION_3_CHANNEL_ANALYSIS}}': data.get('section3_channel_analysis', ''),
        '{{SECTION_3_COMPETITION}}': data.get('section3_competition', ''),
        '{{SECTION_4_BRAND_TABLE}}': data.get('section4_brand_table', ''),
        '{{SECTION_4_OEM_OPPORTUNITY}}': data.get('section4_oem', ''),
        '{{SECTION_5_DECISION_CHAIN}}': data.get('section5_decision_chain', ''),
        '{{SECTION_5_CONTACT_PATH}}': data.get('section5_contact_path', ''),
        '{{CHART3_OPTION}}': data.get('chart3_option', '{}'),
        '{{SECTION_6_PROCUREMENT}}': data.get('section6_procurement', ''),
        '{{SECTION_6_COMPLIANCE}}': data.get('section6_compliance', ''),
        '{{SECTION_6_LOGISTICS_TIP}}': data.get('section6_logistics', ''),
        '{{SECTION_7_PAIN_POINTS}}': data.get('section7_pain_points', ''),
        '{{SECTION_7_SOCIAL_MEDIA}}': data.get('section7_social', ''),
        '{{SECTION_7_IMPROVEMENTS}}': data.get('section7_improvements', ''),
        '{{SECTION_8_STRATEGIES}}': data.get('section8_strategies', ''),
    }

    for ph, val in placeholders.items():
        html = html.replace(ph, val)

    # 校验残留占位符
    leftover = re.findall(r'\{\{[A-Z0-9_]+\}\}', html)
    if leftover:
        print(f"[WARN] 残留占位符: {set(leftover)}")

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(html)
    print(f"[OK] 已生成: {out_path} ({len(html)} bytes)")

    # 关键一步：把 Tailwind / ECharts / lucide 全部内联，产出「完全自包含」HTML。
    # 不做这一步，报告在平台上首屏要等约 1.9MB 的 4 个外部 CDN（含 Google Fonts），
    # 冷缓存下会表现为「打开很慢甚至像打不开」。详见 inline_assets.py 头部说明。
    try:
        import inline_assets
        rc = inline_assets.convert(out_path, out_path=out_path)
        if rc != 0:
            print("[WARN] 自包含化未完全成功，报告仍含外部依赖，首屏可能偏慢")
    except Exception as e:
        print(f"[WARN] 自包含化失败（报告已生成，但含外部 CDN 依赖）: {e}")

if __name__ == '__main__':
    main()
