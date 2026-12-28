"""分类辅助：导出待分类清单 & 校验 Agent 产出的分类体系与分类结果。

  export    生成 classify_input_*.md（每个产品组的标题/卖点/关键参数），供 Agent 阅读后归纳分类体系
  validate  校验 taxonomy.json + classification.json：
            - 每个产品组都必须被分类，segment_id 必须存在于分类体系
            - evidence_quote 必须是该产品标题/卖点/参数中的原文片段（防止凭空归类）
            - 统计各细分数量与"其他"占比，"其他"超过 15% 时提示补充分类
"""

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import load_json, normalize_for_match  # noqa: E402

KEY_SPEC = re.compile(r"(mat|matière|material|style|forme|shape|form|source|alimentation|power|batter|couleur|color|colour|farbe|"
                      r"type|culot|socket|fassung|abat|shade|schirm|hauteur|height|höhe|interrupteur|switch|schalter|wattage|puissance)", re.I)


def group_text(g):
    parts = [g.get("title", "")] + [m.get("title", "") for m in g.get("members", [])]
    parts += g.get("bullets", [])
    parts += [f"{k}: {v}" for k, v in (g.get("specs") or {}).items()]
    return "\n".join(parts)


def cmd_export(args):
    run = Path(args.run_dir)
    data = load_json(run / "groups.json")
    groups = data["groups"]
    sym = data["meta"].get("symbol", "")
    batches = [groups[i:i + args.batch] for i in range(0, len(groups), args.batch)]
    for bi, batch in enumerate(batches, 1):
        lines = [f"# 待分类产品组 第 {bi}/{len(batches)} 批（共 {len(groups)} 组）\n",
                 "格式：组ID | 价格 | 榜单名次 | 月销下限 | 品牌 | 标题；下方为卖点与关键参数摘录\n"]
        for g in batch:
            bs = f"BS#{g['bs_best_rank']}" if g.get("bs_best_rank") else "非榜单"
            lines.append(f"## {g['group_id']} | {sym}{g.get('price') or 0:.2f} | {bs} | 月销{g.get('monthly_sales_lb') or 0}+ | "
                         f"{g.get('brand', '')[:30]} | {g.get('title', '')}")
            for b in (g.get("bullets") or [])[:4]:
                lines.append(f"- {b[:220]}")
            specs = [f"{k}: {v[:60]}" for k, v in (g.get("specs") or {}).items() if KEY_SPEC.search(k)]
            if specs:
                lines.append("- 参数: " + " ; ".join(specs[:10]))
            if len(g.get("members", [])) > 1:
                lines.append(f"- （本组含 {len(g['members'])} 个同款/变体链接）")
            lines.append("")
        out = run / f"classify_input_{bi}.md"
        out.write_text("\n".join(lines), encoding="utf-8")
        print(f"Wrote {out}")


def cmd_validate(args):
    run = Path(args.run_dir)
    groups = {g["group_id"]: g for g in load_json(run / "groups.json")["groups"]}
    tax = load_json(run / "taxonomy.json")
    cls = load_json(run / "classification.json")
    segs = {s["id"]: s for s in tax.get("segments", [])}
    errors, warns = [], []

    for need in ("OTHER",):
        if need not in segs:
            errors.append(f"taxonomy.json 缺少兜底细分 id='{need}'（无法判断的产品放这里，而不是硬塞进某个细分）")
    for sid, s in segs.items():
        for f in ("level1", "name_zh", "definition"):
            if not s.get(f):
                errors.append(f"细分 {sid} 缺少字段 {f}")

    for gid in groups:
        if gid not in cls:
            errors.append(f"{gid} 未分类")
    for gid, c in cls.items():
        if gid not in groups:
            errors.append(f"classification 中的 {gid} 不存在于 groups.json")
            continue
        sid = c.get("segment_id")
        if sid not in segs:
            errors.append(f"{gid} 的 segment_id={sid} 不在分类体系中")
        if sid != "OTHER":
            q = c.get("evidence_quote", "")
            qn = normalize_for_match(q)
            if len(qn) < 2:
                errors.append(f"{gid} 缺少有效 evidence_quote")
            elif qn not in normalize_for_match(group_text(groups[gid])):
                errors.append(f"{gid} 的 evidence_quote 不是产品原文片段：{q[:60]}")

    cnt = Counter(c.get("segment_id") for c in cls.values())
    total = max(len(groups), 1)
    other_share = cnt.get("OTHER", 0) / total
    if other_share > 0.15:
        warns.append(f"'OTHER' 占比 {other_share:.0%} > 15%，建议补充细分或细化定义后重新分类")
    low = [gid for gid, c in cls.items() if c.get("confidence") == "low"]
    if low:
        warns.append(f"低置信度 {len(low)} 组：{', '.join(low[:30])}")
    tiny = [sid for sid in segs if sid != "OTHER" and cnt.get(sid, 0) < 2]
    if tiny:
        warns.append(f"样本数 < 2 的细分：{', '.join(tiny)}（考虑合并到相近细分）")

    print("=== 细分分布 ===")
    for sid, s in segs.items():
        print(f"{sid:<8} {cnt.get(sid, 0):>4}  {s.get('level1', '')} / {s.get('level2', '') or '-'}  {s.get('name_zh', '')}"
              f"{'' if s.get('in_scope', True) else '  [范围外]'}")
    for w in warns:
        print(f"[WARN] {w}")
    for e in errors[:80]:
        print(f"[ERROR] {e}")
    if errors:
        print(f"\n校验失败：{len(errors)} 个错误，请修正 taxonomy.json / classification.json 后重跑。")
        sys.exit(1)
    print("\n校验通过。")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--run-dir", required=True)
    e.add_argument("--batch", type=int, default=60)
    v = sub.add_parser("validate")
    v.add_argument("--run-dir", required=True)
    args = ap.parse_args()
    {"export": cmd_export, "validate": cmd_validate}[args.cmd](args)


if __name__ == "__main__":
    main()
