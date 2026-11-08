#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
将 company-insight 报告 HTML 转为「完全自包含」版本：移除全部外部 CDN 依赖，改内联本地资源。

解决的问题（报告在平台打开缓慢的根因）：
  <head> 中曾有 4 个同步阻塞外部资源，合计约 1.9MB：
    - cdn.tailwindcss.com           407KB  运行时 JIT，扫描全 DOM
    - cdn.jsdelivr.net echarts      1.0MB
    - fonts.googleapis.com          Google 域，国内 DNS 常达 3s 以上（且本模板实际用 system-ui，纯属浪费）
    - unpkg.com lucide@latest       438KB  且 @latest 每次都要版本解析跳转
  浏览器必须等这 4 个资源全部下载完成才能首屏渲染，冷缓存下可达 10s 以上。

做法：
  1. Tailwind          -> 用 Tailwind CLI 预编译为静态 CSS（约 12KB），内联，去掉运行时 JIT
  2. lucide            -> 只把用到的图标内联为 SVG（约 6KB），去掉 438KB 图标库
  3. echarts           -> 内联
  4. Google Fonts      -> 直接删除（模板 CSS 已是 system-ui 字体栈）

用法：
  python3 inline_assets.py <报告.html> [--tailwind-css compiled.css] [--echarts echarts.min.js]
                           [--out 输出路径]
  不给 --out 时原地覆盖，并自动备份为 <名字>.bak.html

依赖：仅标准库。Tailwind CSS 由调用方预先编译（见本目录 build 说明）。
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
ICON_DIR_DEFAULT = os.path.join(_HERE, '..', 'tmp', 'assets', 'icons')
# 优先用按需裁剪版（约 528KB）；完整包 1,024,740 字节，加上正文会超出平台上传上限。
ECHARTS_SLIM = os.path.join(_HERE, '..', 'tmp', 'assets', 'echarts-slim.js')
ECHARTS_FULL = os.path.join(_HERE, '..', 'tmp', 'assets', 'echarts.min.js')
ECHARTS_DEFAULT = ECHARTS_SLIM if os.path.exists(ECHARTS_SLIM) else ECHARTS_FULL
ECHARTS_SLIM_BUILDER = os.path.join(_HERE, 'build_echarts_slim.sh')
TAILWIND_DEFAULT = os.path.join(_HERE, '..', 'tmp', 'tw', 'out.css')

# 平台上传体积上限（唯一权威常量，勿再新增同义常量）：
# nginx client_max_body_size 实测为 1MB —— 2026-09-12 二分探测：请求体 1,048,003 字节通过、
# 1,100,003 字节返回 HTTP 413。实际请求体还要承载 title/summary 等字段，且 JSON 转义会把
# HTML 里的引号翻倍，故给 HTML 留出余量，按 900KB 设预算。
SIZE_BUDGET_BYTES = 900 * 1024
MAX_HTML_BYTES = SIZE_BUDGET_BYTES  # 兼容别名
ECHARTS_CDN_TAG = ('<script src="https://cdn.jsdelivr.net/npm/echarts@5.4.3/'
                   'dist/echarts.min.js"></script>')

# Tailwind CLI 版本（须为 v3：v4 的 CLI 与 @tailwind 指令不兼容）
TAILWIND_VERSION = 'tailwindcss@3.4.17'


def _which(name, fallbacks=()):
    p = shutil.which(name)
    if p:
        return p
    for f in fallbacks:
        if os.path.exists(f):
            return f
    return None


def compile_tailwind(html_path, workdir=None, npx_bin=None, node_bin=None):
    """针对给定 HTML 用 Tailwind CLI 预编译静态 CSS（替代 407KB 的 Play CDN 运行时 JIT）。

    返回编译出的 CSS 路径；失败返回 None（调用方应回退到内联 Play CDN 脚本或保留外链）。
    """
    npx = npx_bin or _which('npx')
    if not npx:
        print('[WARN] 未找到 npx，跳过 Tailwind 编译')
        return None

    node_dir = os.path.dirname(npx)
    env = dict(os.environ)
    env['PATH'] = node_dir + os.pathsep + env.get('PATH', '')

    workdir = workdir or tempfile.mkdtemp(prefix='tw-build-')
    os.makedirs(workdir, exist_ok=True)
    scan = os.path.join(workdir, 'scan.html')
    shutil.copy2(html_path, scan)
    with open(os.path.join(workdir, 'input.css'), 'w', encoding='utf-8') as f:
        f.write('@tailwind base;\n@tailwind components;\n@tailwind utilities;\n')
    with open(os.path.join(workdir, 'tailwind.config.js'), 'w', encoding='utf-8') as f:
        f.write('module.exports={content:["./scan.html"],theme:{extend:{}},plugins:[]};\n')

    out_css = os.path.join(workdir, 'out.css')
    cmd = [npx, '--yes', TAILWIND_VERSION, '-c', 'tailwind.config.js',
           '-i', 'input.css', '-o', out_css, '--minify']
    try:
        r = subprocess.run(cmd, cwd=workdir, env=env, timeout=300,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except Exception as e:
        print('[WARN] Tailwind 编译异常: %s' % e)
        return None
    if not os.path.exists(out_css):
        tail = (r.stdout or b'').decode('utf-8', 'replace')[-400:]
        print('[WARN] Tailwind 编译失败，输出:\n%s' % tail)
        return None
    print('[INFO] Tailwind 预编译完成: %d KB' % (os.path.getsize(out_css) // 1024))
    return out_css

# 需要移除的外部 CDN 标签（正则，按 <link>/<script> 整标签匹配）
CDN_PATTERNS = [
    r'<script[^>]*src="https?://cdn\.tailwindcss\.com[^"]*"[^>]*>\s*</script>',
    r'<script[^>]*src="https?://cdn\.jsdelivr\.net/npm/echarts[^"]*"[^>]*>\s*</script>',
    r'<link[^>]*href="https?://fonts\.googleapis\.com[^"]*"[^>]*>',
    r'<link[^>]*href="https?://fonts\.gstatic\.com[^"]*"[^>]*>',
    r'<script[^>]*src="https?://unpkg\.com/lucide[^"]*"[^>]*>\s*</script>',
]

ICON_RE = re.compile(r'<i\s+data-lucide="([^"]+)"([^>]*)>\s*</i>')
ATTR_RE = re.compile(r'(\w[\w-]*)\s*=\s*"([^"]*)"')


def guard_script_close(js: str) -> str:
    """防止内联 JS 中出现的 </script> 提前闭合标签。"""
    return js.replace('</script>', '<\\/script>')


def load_icon(name, icon_dir):
    """读取并规整单个 lucide 图标 SVG。"""
    path = os.path.join(icon_dir, name + '.svg')
    if not os.path.exists(path):
        return None
    svg = open(path, encoding='utf-8').read().strip()
    # 剥离 XML 声明与原生 width/height，交由外层尺寸控制
    svg = re.sub(r'<\?xml[^>]*\?>', '', svg).strip()
    svg = re.sub(r'\s+width="[^"]*"', '', svg, count=1)
    svg = re.sub(r'\s+height="[^"]*"', '', svg, count=1)
    return svg


def build_icon_svg(name, attrs, icon_dir):
    """把 <i data-lucide="x" size="24" class="..."> 还原成 lucide.createIcons() 会生成的 <svg>。"""
    base = load_icon(name, icon_dir)
    if base is None:
        return None
    size = 24
    extra_class = ''
    for k, v in ATTR_RE.findall(attrs):
        if k == 'size':
            size = v
        elif k == 'class':
            extra_class = v
    cls = 'lucide lucide-%s' % name + ((' ' + extra_class) if extra_class else '')

    def inject(m):
        tag = m.group(0)
        tag = tag[:-1]  # 去掉 '>'
        if 'class=' in tag:
            tag = re.sub(r'class="([^"]*)"', lambda mm: 'class="%s %s"' % (mm.group(1), cls), tag, count=1)
        else:
            tag += ' class="%s"' % cls
        return tag + ' width="%s" height="%s">' % (size, size)

    svg = re.sub(r'<svg\b[^>]*>', inject, base, count=1)
    return svg


def convert(html_path, tailwind_css=None, echarts_js=None, icon_dir=None, out_path=None,
            auto_tailwind=True, tw_workdir=None, fetch_missing=True):
    html = open(html_path, encoding='utf-8').read()
    orig_len = len(html.encode('utf-8'))
    icon_dir = icon_dir or ICON_DIR_DEFAULT
    echarts_js = ECHARTS_DEFAULT if echarts_js is None else echarts_js

    # 资源自愈：本地缺图标 / 缺 ECharts 时先补齐，避免产出「图标丢失」的残缺报告
    if fetch_missing and echarts_js != '__skip__':
        names = sorted(set(re.findall(r'data-lucide="([^"]+)"', html)))
        need = [n for n in names if not os.path.exists(os.path.join(icon_dir, n + '.svg'))]
        if need or not os.path.exists(echarts_js):
            ensure_assets(need or names, icon_dir, echarts_js)

    # ---- 0. Tailwind：无现成 CSS 时，针对本文件即时预编译 ----
    if auto_tailwind and not (tailwind_css and os.path.exists(tailwind_css)):
        tailwind_css = compile_tailwind(html_path, workdir=tw_workdir)

    # ---- 1. 移除外部 CDN 标签 ----
    removed = 0
    for pat in CDN_PATTERNS:
        html, n = re.subn(pat, '', html)
        removed += n

    # ---- 2. 内联 Tailwind 静态 CSS（放在自定义 <style> 之前，与原 Play CDN 的层叠顺序一致）----
    inlined_tw = 0
    if tailwind_css and os.path.exists(tailwind_css):
        css = open(tailwind_css, encoding='utf-8').read().strip()
        css = css.replace('</style>', '<\\/style>')
        block = '<style>/* Tailwind 预编译（原 cdn.tailwindcss.com 的静态替代）*/\n%s\n</style>\n    ' % css
        m = re.search(r'(\n\s*)<style>', html)
        if m:
            html = html[:m.start(1) + 1] + block + html[m.start(1) + 1:]
        else:
            html = re.sub(r'</head>', block + '</head>', html, count=1)
        inlined_tw = len(css.encode('utf-8'))

    # ---- 3. 内联 ECharts（受体积预算约束）----
    # 2026-09-12 实测：echarts.min.js 约 1MB，内联后单文件必然突破平台 nginx 约 1MB 的
    # client_max_body_size，上传报 413 Request Entity Too Large。
    # 故先做体积预估：超出预算则跳过内联，并把 CDN script 标签补回原位。
    inlined_ec = 0
    if echarts_js and os.path.exists(echarts_js):
        js = guard_script_close(open(echarts_js, encoding='utf-8').read())
        projected = len(html.encode('utf-8')) + len(js.encode('utf-8'))
        if projected > SIZE_BUDGET_BYTES:
            # 补回 CDN 标签（其内联初始化脚本仍在其后，功能等价）
            m = re.search(r'(\n\s*)<style>', html)
            if m:
                html = html[:m.start(1) + 1] + ECHARTS_CDN_TAG + html[m.start(1) + 1:]
            else:
                html = re.sub(r'</head>', ECHARTS_CDN_TAG + '</head>', html, count=1)
            print('[INFO] ECharts 内联将超出体积预算（预估 %d KB > %d KB），'
                  '已保留 CDN 引用以规避平台 413' % (projected // 1024, SIZE_BUDGET_BYTES // 1024))
        else:
            block = '<script>/* ECharts 5.4.3 内联（原 jsdelivr CDN 的本地替代）*/\n%s\n</script>\n    ' % js
            # 插到第一个 <style> 之前，保证在内联初始化脚本之前加载完成
            m = re.search(r'(\n\s*)<style>', html)
            if m:
                html = html[:m.start(1) + 1] + block + html[m.start(1) + 1:]
            else:
                html = re.sub(r'</head>', block + '</head>', html, count=1)
            inlined_ec = len(js.encode('utf-8'))

    # ---- 4. 内联 lucide 图标为 SVG，并去掉 lucide.createIcons() ----
    missing = []
    n_icons = 0

    def repl_icon(m):
        nonlocal n_icons
        name, attrs = m.group(1), m.group(2)
        svg = build_icon_svg(name, attrs, icon_dir)
        if svg is None:
            missing.append(name)
            return m.group(0)
        n_icons += 1
        return svg

    html = ICON_RE.sub(repl_icon, html)
    # 移除对已不存在的 lucide 全局对象的调用
    html = re.sub(r'\n\s*lucide\.createIcons\(\);\s*', '\n', html)
    html = re.sub(r'lucide\.createIcons\(\);', '', html)

    # ---- 5. 落地 ----
    out_path = out_path or html_path
    if os.path.abspath(out_path) == os.path.abspath(html_path):
        bak = os.path.splitext(html_path)[0] + '.bak.html'
        if not os.path.exists(bak):
            shutil.copy2(html_path, bak)
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(html)

    new_len = len(html.encode('utf-8'))
    remain = re.findall(r'(?:src|href)="https?://[^"]+"', html)
    external_scripts = [u for u in remain if any(
        k in u for k in ('cdn.', 'unpkg.', 'jsdelivr', 'googleapis', 'gstatic'))]

    print('[OK] 输出: %s' % out_path)
    print('     原始 %d KB -> %d KB' % (orig_len // 1024, new_len // 1024))
    print('     移除外部标签 %d 个；内联 Tailwind %d KB；内联 ECharts %d KB；内联图标 %d 个'
          % (removed, inlined_tw // 1024, inlined_ec // 1024, n_icons))
    if missing:
        print('     [WARN] 未找到图标文件: %s（该 <i> 标签原样保留，请补下载）' % ', '.join(sorted(set(missing))))
    blocking = [u for u in external_scripts if 'fonts.googleapis' in u or 'cdn.tailwindcss' in u
                or 'unpkg.com/lucide' in u]
    # ECharts 的 CDN 引用属「体积预算下的有意保留」（见步骤 3），不计为阻塞性失败。
    ec_cdn = [u for u in external_scripts if 'echarts' in u]
    print('     阻塞性外部资源剩余: %d 个 %s' % (len(blocking), blocking if blocking else ''))
    if ec_cdn:
        print('     说明: ECharts 保留 CDN 引用（%d 个），用于规避平台 413 体积上限' % len(ec_cdn))

    rc = 0
    if blocking:
        print('     [WARN] 仍有阻塞性外链，未能完全自包含')
        rc = 1

    # 平台上传体积预算：超限会在上传时被 nginx 以 413 拒绝，而那时错误信息离根因很远。
    # 必须在生成阶段就拦住，并给出可操作的对策。
    if new_len > SIZE_BUDGET_BYTES:
        print('     [ERROR] 超出平台上传预算：%d KB > %d KB（超 %d KB）'
              % (new_len // 1024, SIZE_BUDGET_BYTES // 1024,
                 (new_len - SIZE_BUDGET_BYTES) // 1024))
        print('             平台 nginx client_max_body_size 实测 1MB，超限上传直接 HTTP 413。')
        print('             对策：① 确认用的是裁剪版 ECharts（tmp/assets/echarts-slim.js，约 528KB；')
        print('                   跑 scripts/build_echarts_slim.sh 重建，新增图表类型需在 entry.mjs 补 import）')
        print('                   ② 压缩内嵌的 Base64 横幅图  ③ 精简正文')
        rc = 2

    return rc


def ensure_assets(icon_names, icon_dir, echarts_js):
    """首次使用时把所需图标与 ECharts 落到本地缓存（幂等，已存在则跳过）。"""
    import urllib.request
    os.makedirs(icon_dir, exist_ok=True)
    ua = {'User-Agent': 'Mozilla/5.0'}

    def fetch(url, dest):
        try:
            req = urllib.request.Request(url, headers=ua)
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            with open(dest, 'wb') as f:
                f.write(data)
            return True
        except Exception as e:
            print('[WARN] 下载失败 %s: %s' % (url, e))
            return False

    # ECharts：优先用裁剪版构建脚本产出；失败才退回完整包（完整包会逼近上传上限）
    if echarts_js != '__skip__' and not os.path.exists(echarts_js):
        built = False
        if os.path.exists(ECHARTS_SLIM_BUILDER):
            print('[INFO] 首次准备：构建按需裁剪版 ECharts')
            try:
                r = subprocess.run(['bash', ECHARTS_SLIM_BUILDER], timeout=900,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                built = os.path.exists(ECHARTS_SLIM)
                if not built:
                    print('[WARN] 裁剪构建失败：%s'
                          % (r.stdout or b'').decode('utf-8', 'replace')[-300:])
            except Exception as e:
                print('[WARN] 裁剪构建异常: %s' % e)
        if not built:
            print('[INFO] 退回下载 ECharts 完整包（注意：内联后可能超出平台 1MB 上传上限）')
            if not fetch('https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js', ECHARTS_FULL):
                return
            if echarts_js != ECHARTS_FULL:
                shutil.copy2(ECHARTS_FULL, echarts_js)

    for n in icon_names:
        dest = os.path.join(icon_dir, n + '.svg')
        if not os.path.exists(dest):
            print('[INFO] 首次准备：下载图标 %s' % n)
            fetch('https://cdn.jsdelivr.net/npm/lucide-static@latest/icons/%s.svg' % n, dest)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('html_path')
    ap.add_argument('--tailwind-css', default=None,
                    help='预编译好的 Tailwind CSS；不给则自动用 Tailwind CLI 编译')
    ap.add_argument('--echarts', default=ECHARTS_DEFAULT)
    ap.add_argument('--icons', default=ICON_DIR_DEFAULT)
    ap.add_argument('--out')
    ap.add_argument('--no-auto-tailwind', action='store_true')
    ap.add_argument('--no-fetch', action='store_true', help='缺少本地资源时不联网下载')
    a = ap.parse_args()

    if not a.no_fetch:
        names = sorted(set(re.findall(r'data-lucide="([^"]+)"',
                                      open(a.html_path, encoding='utf-8').read())))
        ensure_assets(names, a.icons, a.echarts)

    sys.exit(convert(a.html_path, a.tailwind_css, a.echarts, a.icons, a.out,
                     auto_tailwind=not a.no_auto_tailwind))


if __name__ == '__main__':
    main()
