"""针对单份报告重新编译并替换内联的预编译 Tailwind CSS。

为什么需要（2026-10-21 返工教训）：
    报告的 CSS 是生成时用 Tailwind CLI 按「当时出现的类」预编译的。此后内容层
    若新增类（indent-8 / text-justify / divide-x / grid-cols-2 / text-[#7a756f]
    / text-[10px] 等），报告里没有对应规则，写了也不生效，视觉上表现为「没加样式」。

用法:
    python3 scripts/recompile_tailwind.py <报告.html> [--dry]
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

TAILWIND = "tailwindcss@3.4.17"
BLOCK_RE = r'<style>/\* Tailwind 预编译.*?</style>'


def compile_for(html_path):
    """按给定 HTML 里的类名编译一份 Tailwind CSS，返回 CSS 文本（失败返回 None）。"""
    work = tempfile.mkdtemp(prefix="tw_")
    try:
        shutil.copy2(html_path, os.path.join(work, "scan.html"))
        with open(os.path.join(work, "input.css"), "w", encoding="utf-8") as f:
            f.write("@tailwind base;\n@tailwind components;\n@tailwind utilities;\n")
        with open(os.path.join(work, "tailwind.config.js"), "w", encoding="utf-8") as f:
            f.write('module.exports={content:["./scan.html"],theme:{extend:{}},plugins:[]};\n')
        out_css = os.path.join(work, "out.css")
        cmd = ["npx", "--yes", TAILWIND, "-c", "tailwind.config.js",
               "-i", "input.css", "-o", out_css, "--minify"]
        r = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=600)
        if not os.path.exists(out_css):
            print("[ERROR] Tailwind 编译失败：\n" + (r.stdout or "")[-800:] + (r.stderr or "")[-800:])
            return None
        return open(out_css, encoding="utf-8").read()
    finally:
        shutil.rmtree(work, ignore_errors=True)


def recompile_file(html_path, dry=False):
    s = open(html_path, encoding="utf-8", errors="ignore").read()
    blocks = list(re.finditer(BLOCK_RE, s, re.DOTALL))
    css = compile_for(html_path)
    if css is None:
        return False
    new_block = ("<style>/* Tailwind 预编译（原 cdn.tailwindcss.com 的静态替代）*/\n"
                 + css.replace("</style>", "<\\/style>") + "\n</style>")
    if blocks:
        out = s
        for m in reversed(blocks):
            out = out[:m.start()] + new_block + out[m.end():]
    else:
        # 没有预编译块（仍引用 CDN 的草稿）：插到第一个自定义 <style> 之前
        m = re.search(r"\n\s*<style>", s)
        if not m:
            print("[ERROR] 未找到可插入样式的位置")
            return False
        out = s[: m.start() + 1] + new_block + "\n    " + s[m.start() + 1:]
    print("[*] Tailwind 重编译: %d KB；报告 %d KB -> %d KB"
          % (len(css) // 1024, len(s) // 1024, len(out) // 1024))
    if not dry:
        open(html_path, "w", encoding="utf-8").write(out)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("html")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    return 0 if recompile_file(a.html, a.dry) else 1


if __name__ == "__main__":
    sys.exit(main())
