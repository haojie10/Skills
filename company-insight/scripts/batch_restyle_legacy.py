"""批量返工历史报告：内容层对齐参考样式 + 重编译 Tailwind + 自检。

用法:
    python3 scripts/batch_restyle_legacy.py [--limit N] [--dry] [--order new|old]

流程：筛选 -> 备份（.prefix.bak.html）-> restyle -> validate -> 失败自动回滚
"""
import argparse
import glob
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))  # scripts->skill->skills->.codebuddy->项目根
REPORT_DIR = os.path.join(ROOT, "report", "Company Insight")
VALIDATOR = os.path.join(HERE, "validate_insight.py")
BAD = ("dark-card", "text-[#fdfbf7]", "text-[#cdc7bd]", "dark-tbl")
GRID2 = '<div class="grid grid-cols-1 md:grid-cols-2 gap-8">'


def section(s, sid):
    m = re.search(r'<section id="%s".*?</section>' % sid, s, re.DOTALL)
    return m.group(0) if m else ""


def needs_restyle(s):
    if any(t in section(s, "finance") for t in BAD):
        return "finance"
    if "<p>" in section(s, "overview"):
        return "overview"
    if section(s, "strategy").count(GRID2) >= 2:
        return "strategy-grid"
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--order", default="new", choices=("new", "old"))
    a = ap.parse_args()

    files = [f for f in glob.glob(os.path.join(REPORT_DIR, "*.html"))
             if not f.endswith(".bak.html")]
    targets = []
    for f in files:
        try:
            s = open(f, encoding="utf-8", errors="ignore").read()
        except Exception:
            continue
        why = needs_restyle(s)
        if why:
            targets.append((os.path.getmtime(f), f, why))
    targets.sort(reverse=(a.order == "new"))
    picked = targets[: a.limit]
    print(f"[*] 待返工 {len(targets)} 份，本次处理 {len(picked)} 份\n")

    ok = fail = 0
    for _, f, why in picked:
        name = os.path.basename(f)
        bak = f + ".prefix.bak.html"
        if not os.path.exists(bak):
            open(bak, "w", encoding="utf-8").write(open(f, encoding="utf-8", errors="ignore").read())
        if a.dry:
            print(f"DRY  {name}  ({why})")
            continue
        r = subprocess.run([sys.executable,
                            os.path.join(HERE, "restyle_legacy_report.py"), f],
                           capture_output=True, text=True)
        v = subprocess.run([sys.executable, VALIDATOR, f], capture_output=True, text=True)
        passed = "[SUCCESS]" in v.stdout
        print(f"{'OK  ' if passed else 'FAIL'} {name}  ({why})")
        if passed:
            ok += 1
        else:
            fail += 1
            open(f, "w", encoding="utf-8").write(
                open(bak, encoding="utf-8", errors="ignore").read())
            tail = [l for l in v.stdout.splitlines() if "[ERROR]" in l][:3]
            print("     回滚；" + " / ".join(tail))
    print(f"\n[汇总] 通过 {ok}，失败 {fail}" + ("（dry-run）" if a.dry else ""))


if __name__ == "__main__":
    raise SystemExit(main())
