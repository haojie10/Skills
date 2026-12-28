"""细分分级：按"榜单表现 vs 供给占比 + 月销 + 评论体量"给每个细分打分分级。

指标（只统计 in_scope 且非 OTHER 的细分）：
  bs_share      细分在 Best Seller 榜单产品组中的占比（卖得好的程度）
  supply_share  细分在关键词搜索结果产品组中的占比（市场供给/竞争的程度）
  demand_index  bs_share / supply_share；>1 表示上榜比例高于供给比例（供不应求），<0.5 表示供给多但卖不动
  sales_share   细分月销标签下限之和占全体的比例（月销标签只是下限，仅作相对比较）
  reviews_sum   评论总量（历史累计需求的代理）
综合分 = 0.35*pct(bs_share) + 0.30*pct(sales_share) + 0.20*pct(demand_index) + 0.15*pct(reviews_sum)，pct 为细分间百分位
分级：S(>=0.75 且上榜>=3) / A(>=0.5 且上榜>=1) / B(>=0.25) / C(其余)
"""

import argparse
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import load_json, save_json  # noqa: E402

WEIGHTS = {"bs_share": 0.35, "sales_share": 0.30, "demand_index": 0.20, "reviews_sum": 0.15}


def pct_rank(values):
    """返回每个值在列表中的百分位（0~1），并列取平均名次"""
    n = len(values)
    if n <= 1:
        return [1.0] * n
    order = sorted(range(n), key=lambda i: values[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2
        for k in range(i, j + 1):
            ranks[order[k]] = avg / (n - 1)
        i = j + 1
    return ranks


def quantile(vals, q):
    vals = sorted(v for v in vals if v)
    if not vals:
        return 0
    idx = min(len(vals) - 1, max(0, int(round(q * (len(vals) - 1)))))
    return vals[idx]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", required=True)
    args = ap.parse_args()
    run = Path(args.run_dir)

    gdata = load_json(run / "groups.json")
    groups = {g["group_id"]: g for g in gdata["groups"]}
    tax = load_json(run / "taxonomy.json")
    cls = load_json(run / "classification.json")
    segs = {s["id"]: s for s in tax["segments"]}

    def graded(sid):
        return sid != "OTHER" and segs[sid].get("in_scope", True)

    in_scope_gids = [gid for gid, c in cls.items() if segs.get(c["segment_id"], {}).get("in_scope", True)]
    total_bs = sum(1 for gid in in_scope_gids if groups[gid]["in_bestseller"]) or 1
    total_supply = sum(1 for gid in in_scope_gids if groups[gid]["in_search"]) or 1
    total_sales = sum(groups[gid]["monthly_sales_lb"] for gid in in_scope_gids) or 1

    rows = []
    for sid, s in segs.items():
        gids = [gid for gid, c in cls.items() if c["segment_id"] == sid]
        gs = [groups[g] for g in gids]
        gs.sort(key=lambda g: (g["bs_best_rank"] or 999, -g["monthly_sales_lb"], -g["reviews_count"]))
        bs_count = sum(1 for g in gs if g["in_bestseller"])
        supply_count = sum(1 for g in gs if g["in_search"])
        bs_share = bs_count / total_bs
        supply_share = supply_count / total_supply
        if supply_share > 0:
            demand_index = bs_share / supply_share
        else:
            demand_index = 3.0 if bs_count else 0.0  # 只在榜单出现、搜索里没有：视为强需求，封顶 3
        rev_total = sum(g["reviews_count"] for g in gs)
        rating_w = sum(g["rating"] * g["reviews_count"] for g in gs if g["rating"])
        lows = [g["rating_histogram"].get("1", g["rating_histogram"].get(1, 0)) + g["rating_histogram"].get("2", g["rating_histogram"].get(2, 0))
                for g in gs if g.get("rating_histogram")]
        brands = {}
        for g in gs:
            b = (g.get("brand") or "未知").strip()
            brands[b] = brands.get(b, 0) + (g["monthly_sales_lb"] or 0)
        top_brand = max(brands.items(), key=lambda x: x[1]) if brands else ("", 0)
        seg_sales = sum(g["monthly_sales_lb"] for g in gs)
        rows.append({
            "id": sid, "level1": s.get("level1", ""), "level2": s.get("level2", ""), "name_zh": s.get("name_zh", ""),
            "definition": s.get("definition", ""), "in_scope": s.get("in_scope", True), "graded": graded(sid),
            "n_groups": len(gs), "n_asins": sum(len(g["members"]) for g in gs),
            "bs_count": bs_count, "bs_top20": sum(1 for g in gs if g["bs_best_rank"] and g["bs_best_rank"] <= 20),
            "supply_count": supply_count, "bs_share": round(bs_share, 4), "supply_share": round(supply_share, 4),
            "demand_index": round(demand_index, 2), "sales_lb_sum": seg_sales,
            "sales_share": round(seg_sales / total_sales, 4), "reviews_sum": rev_total,
            "rating_avg": round(rating_w / rev_total, 2) if rev_total else 0,
            "low_star_pct": round(statistics.mean(lows), 1) if lows else None,
            "price_median": quantile([g["price"] for g in gs], 0.5),
            "price_p25": quantile([g["price"] for g in gs], 0.25), "price_p75": quantile([g["price"] for g in gs], 0.75),
            "top_brand": top_brand[0], "top_brand_sales_share": round(top_brand[1] / seg_sales, 2) if seg_sales else 0,
            "group_ids": [g["group_id"] for g in gs],
        })

    gr = [r for r in rows if r["graded"] and r["n_groups"] > 0]
    pcts = {k: pct_rank([r[k] for r in gr]) for k in WEIGHTS}
    for i, r in enumerate(gr):
        score = sum(WEIGHTS[k] * pcts[k][i] for k in WEIGHTS)
        r["score"] = round(score, 3)
        if score >= 0.75 and r["bs_count"] >= 3:
            r["grade"] = "S"
        elif score >= 0.5 and r["bs_count"] >= 1:
            r["grade"] = "A"
        elif score >= 0.25:
            r["grade"] = "B"
        else:
            r["grade"] = "C"
        flags = []
        if r["demand_index"] >= 1.5 and r["bs_count"] >= 2:
            flags.append("供不应求：上榜占比明显高于供给占比")
        if r["supply_share"] >= 0.05 and r["demand_index"] < 0.5:
            flags.append("供给过剩/卖得不好：搜索里很多但很少上榜")
        if r["n_groups"] < 3:
            flags.append("样本不足（<3 组），结论仅供参考")
        if r["top_brand_sales_share"] >= 0.6 and r["sales_lb_sum"] > 0:
            flags.append(f"品牌集中：{r['top_brand'][:20]} 占细分月销 {r['top_brand_sales_share']:.0%}")
        r["flags"] = flags
    for r in rows:
        r.setdefault("score", None)
        r.setdefault("grade", "-")
        r.setdefault("flags", [])

    rows.sort(key=lambda r: (not r["graded"], -(r["score"] or 0)))
    out = {"meta": gdata["meta"], "totals": {"in_scope_groups": len(in_scope_gids), "bestseller_groups": total_bs,
                                             "supply_groups": total_supply, "all_groups": len(groups)},
           "formula": __doc__.strip(), "segments": rows}
    save_json(run / "segments.json", out)
    print(f"{'ID':<8}{'级':<3}{'分':>6}{'组':>5}{'上榜':>5}{'供给':>5}{'需求指数':>9}{'月销下限':>9}  名称")
    for r in rows:
        print(f"{r['id']:<8}{r['grade']:<3}{(r['score'] or 0):>6.2f}{r['n_groups']:>5}{r['bs_count']:>5}{r['supply_count']:>5}"
              f"{r['demand_index']:>9.2f}{r['sales_lb_sum']:>9}  {r['name_zh']}  {' | '.join(r['flags'])}")
    print(f"Saved -> {run / 'segments.json'}")


if __name__ == "__main__":
    main()
