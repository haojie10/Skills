"""评论分析辅助：导出各细分的真实评论 & 校验 Agent 提炼的痛点引用。

  export  为每个细分导出 reviews_input/<细分ID>.md（评论 ID、星级、是否认证购买、原文），
          亚马逊 AI 摘要单独标注为"非用户原话"，不得作为痛点证据
  verify  校验 pain_points.json：
          - 每条 evidence 的 review_id 必须存在，quote 必须是该评论标题/正文中的原文片段（逐字比对，忽略大小写/空白/引号样式）
          - 不通过的证据被剔除；一条证据都不剩的痛点整条剔除
          - 提及数 = 通过校验的不同评论数；同时给出其中 1~3 星评论数
          同时校验 insights.json 中 based_on 引用的痛点/细分 ID 是否真实存在
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import load_json, normalize_for_match, save_json  # noqa: E402


def load_ctx(run):
    groups = {g["group_id"]: g for g in load_json(run / "groups.json")["groups"]}
    segs = load_json(run / "segments.json")["segments"]
    cls = load_json(run / "classification.json")
    review_index = {}
    for g in groups.values():
        for r in g.get("reviews", []):
            review_index[r["review_id"]] = {**r, "group_id": g["group_id"], "segment_id": cls.get(g["group_id"], {}).get("segment_id")}
    return groups, segs, cls, review_index


def cmd_export(args):
    run = Path(args.run_dir)
    groups, segs, cls, _ = load_ctx(run)
    out_dir = run / "reviews_input"
    out_dir.mkdir(exist_ok=True)
    print(f"{'细分':<8}{'产品组':>6}{'评论':>6}{'1-3星':>7}")
    for s in segs:
        if not s["in_scope"] or s["id"] == "OTHER" or not s["group_ids"]:
            continue
        lines = [f"# {s['id']} {s['name_zh']} — 真实评论（仅详情页可见部分，未登录模式）\n",
                 "只能引用下方 [评论ID] 对应的原文作为痛点证据；'亚马逊AI摘要' 不是用户原话，不能作为证据。\n"]
        n_rev = n_low = 0
        for gid in s["group_ids"][: args.top]:
            g = groups[gid]
            lines.append(f"## {gid} {g['title'][:90]}")
            lines.append(f"链接 {g['url']} | 评分 {g['rating']} | 评论总数 {g['reviews_count']} | 星级分布(%) {g.get('rating_histogram')}")
            if g.get("amazon_ai_summary"):
                lines.append(f"> 亚马逊AI摘要（非用户原话，仅供参考）：{g['amazon_ai_summary']}")
            for r in g.get("reviews", []):
                n_rev += 1
                n_low += 1 if r.get("star") and r["star"] <= 3 else 0
                tag = "认证购买" if r.get("verified") else "未认证"
                lines.append(f"- [{r['review_id']}] {r.get('star') or '?'}星 | {tag} | {r.get('date', '')[:60]} | {r.get('variant', '')[:40]}")
                lines.append(f"  标题：{r.get('title', '')}")
                lines.append(f"  正文：{r['body']}")
            lines.append("")
        (out_dir / f"{s['id']}.md").write_text("\n".join(lines), encoding="utf-8")
        warn = "  [WARN] 评论偏少，痛点结论需谨慎" if n_rev < 15 else ""
        print(f"{s['id']:<8}{min(len(s['group_ids']), args.top):>6}{n_rev:>6}{n_low:>7}{warn}")
    print(f"Wrote review files -> {out_dir}")


def cmd_verify(args):
    run = Path(args.run_dir)
    groups, segs, cls, rindex = load_ctx(run)
    seg_ids = {s["id"] for s in segs}
    pp = load_json(run / "pain_points.json")
    report, out = [], {"segments": {}}
    valid_ids = set(seg_ids)
    totals = {"evidence": 0, "evidence_ok": 0, "points": 0, "points_ok": 0}

    seg_review_total = {}
    for r in rindex.values():
        seg_review_total[r["segment_id"]] = seg_review_total.get(r["segment_id"], 0) + 1

    for sid, block in (pp.get("segments") or {}).items():
        if sid not in seg_ids and sid != "ALL":
            report.append(f"[ERROR] pain_points 中的细分 {sid} 不存在")
            continue
        out_block = {}
        for kind in ("pain_points", "praises"):
            kept = []
            for p in block.get(kind, []):
                totals["points"] += 1
                ok_ev, seen = [], set()
                for ev in p.get("evidence", []):
                    totals["evidence"] += 1
                    rid = ev.get("review_id", "")
                    r = rindex.get(rid)
                    if not r:
                        report.append(f"[DROP] {p.get('id')} 引用了不存在的评论 {rid}")
                        continue
                    src = normalize_for_match(f"{r.get('title', '')} {r['body']}")
                    q = normalize_for_match(ev.get("quote", ""))
                    if len(q) < 8 or q not in src:
                        report.append(f"[DROP] {p.get('id')} 引用与评论 {rid} 原文不一致：{ev.get('quote', '')[:60]}")
                        continue
                    if sid != "ALL" and r["segment_id"] != sid:
                        report.append(f"[NOTE] {p.get('id')} 引用的评论 {rid} 属于细分 {r['segment_id']}")
                    if rid in seen:
                        continue
                    seen.add(rid)
                    totals["evidence_ok"] += 1
                    ok_ev.append({**ev, "star": r.get("star"), "verified": r.get("verified"), "asin": r.get("asin"),
                                  "group_id": r["group_id"], "url": groups[r["group_id"]]["url"], "date": r.get("date", "")})
                if not ok_ev:
                    report.append(f"[DROP-POINT] {p.get('id')} {p.get('title_zh', '')} 无有效证据，整条剔除")
                    continue
                totals["points_ok"] += 1
                base = seg_review_total.get(sid, 0) if sid != "ALL" else len(rindex)
                kept.append({**p, "evidence": ok_ev, "mention_count": len(ok_ev),
                             "low_star_mentions": sum(1 for e in ok_ev if e.get("star") and e["star"] <= 3),
                             "mention_rate": round(len(ok_ev) / base, 3) if base else None})
                valid_ids.add(p.get("id"))
            kept.sort(key=lambda x: -x["mention_count"])
            out_block[kind] = kept
        out_block["reviews_available"] = seg_review_total.get(sid, 0) if sid != "ALL" else len(rindex)
        out["segments"][sid] = out_block

    ins_path = run / "insights.json"
    if ins_path.exists():
        ins = load_json(ins_path)

        def check(items, where):
            for it in items or []:
                for ref in it.get("based_on", []):
                    if ref.startswith("metric:"):
                        continue
                    if ref not in valid_ids:
                        report.append(f"[ERROR] insights {where} 引用了不存在或已被剔除的依据 {ref}")
                if not it.get("based_on"):
                    report.append(f"[ERROR] insights {where} 有一条建议没有 based_on 依据：{it.get('text_zh', '')[:40]}")
        check(ins.get("executive_summary"), "executive_summary")
        check(ins.get("development_priorities"), "development_priorities")
        for sid, blk in (ins.get("segments") or {}).items():
            check(blk.get("recommendations"), f"segments.{sid}")

    save_json(run / "pain_points_verified.json", out)
    head = (f"证据 {totals['evidence_ok']}/{totals['evidence']} 条通过逐字校验；"
            f"痛点/好评点 {totals['points_ok']}/{totals['points']} 条保留。")
    (run / "verify_report.md").write_text("# 引用校验报告\n\n" + head + "\n\n" + "\n".join(report), encoding="utf-8")
    print(head)
    for line in report[:60]:
        print(line)
    if any(l.startswith("[ERROR]") for l in report):
        print("存在 [ERROR]，请修正 pain_points.json / insights.json 后重跑。")
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--run-dir", required=True)
    e.add_argument("--top", type=int, default=10, help="Top N product groups per segment to export reviews")
    v = sub.add_parser("verify")
    v.add_argument("--run-dir", required=True)
    args = ap.parse_args()
    {"export": cmd_export, "verify": cmd_verify}[args.cmd](args)


if __name__ == "__main__":
    main()
