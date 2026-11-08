#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
发布包装器：GlobalTradeBuddy 平台后端在解析 contentHtml 时，会因其中的
<meta name="category" ...> 标签抛 500。本脚本在发布前临时剔除该 meta 标签
（报告磁盘文件保留完整 meta 以供 validate 自检），再调用 publish_report.py 逻辑上传。
用法：python publish_stripped.py <报告路径> [--target-id <已有ReportID>] [--no-auto-link]
  --target-id：原地覆盖更新已有报告（URL 与已解锁状态不变），
               用于「同一主体报告已存在时修订内容」，避免生成重复报告。
"""
import os, re, sys, argparse, tempfile, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import publish_report as pr

def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description="发布包装器：剔除 category meta 后上传（支持原地覆盖）")
    parser.add_argument("html_path", help="报告 HTML 路径")
    parser.add_argument("--target-id", dest="target_id", default=None,
                        help="目标报告 ID，原地覆盖更新已有报告（可选）")
    parser.add_argument("--no-auto-link", action="store_true",
                        help="关闭实体超链接自动注入")
    args = parser.parse_args()

    html_path = args.html_path
    with open(html_path, 'r', encoding='utf-8') as f:
        content = f.read()
    # 剔除 category meta（平台后端解析会 500）
    cleaned = re.sub(r'<meta\s+name=["\']category["\'][^>]*>', '', content, flags=re.IGNORECASE)
    tmp = tempfile.NamedTemporaryFile(mode='w', suffix='.html', encoding='utf-8', delete=False)
    tmp.write(cleaned)
    tmp.close()
    try:
        ok = pr.publish_report_file(tmp.name, target_id=args.target_id,
                                    auto_link=False if args.no_auto_link else None)
    finally:
        os.unlink(tmp.name)
    if not ok:
        sys.exit(1)

if __name__ == '__main__':
    main()
