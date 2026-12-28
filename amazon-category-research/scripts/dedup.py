"""去重：把"同一父 ASIN 的变体"和"换链接的同款"合并成产品组（group）。

判定规则（任一成立即合并，且记录原因，便于人工抽查）：
  1. 同一 parent_asin，或互相出现在对方变体列表中          -> 变体
  2. 主图感知哈希距离 <= --img-strict                       -> 主图几乎一致（同款换链接最常见特征）
  3. 主图距离 <= --img-loose 且标题相似度 >= --title-loose   -> 主图相似 + 标题相似
  4. 同品牌且标题相似度 >= --title-brand                     -> 同品牌同款不同链接
人工修正：在 run 目录放 dedup_overrides.json：{"merge": [["ASIN1","ASIN2"]], "split": ["ASIN3"]}
"""

import argparse
import io
import re
import sys
from pathlib import Path

import requests
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from common import load_json, save_json  # noqa: E402

BRAND_NOISE = re.compile(
    r"(visiter la boutique|visit the|store|besuchen sie den|-store|marque\s*:|brand\s*:|marke\s*:|visita lo store di|visita la tienda de|のストアを表示)",
    re.I)


def norm_brand(b):
    b = BRAND_NOISE.sub(" ", b or "")
    return re.sub(r"\s+", " ", b).strip().lower()


def title_tokens(title, brand):
    t = (title or "").lower()
    if brand:
        t = t.replace(brand, " ")
    toks = re.findall(r"[a-zà-ÿ0-9]{3,}", t)
    return set(toks)


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def dhash(img_bytes, size=8):
    img = Image.open(io.BytesIO(img_bytes)).convert("L").resize((size + 1, size), Image.LANCZOS)
    px = list(img.getdata())
    bits = 0
    for row in range(size):
        for col in range(size):
            bits = (bits << 1) | (1 if px[row * (size + 1) + col] > px[row * (size + 1) + col + 1] else 0)
    return bits


def hamming(a, b):
    return bin(a ^ b).count("1")


class UF:
    def __init__(self, items):
        self.p = {i: i for i in items}
        self.reason = {}

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b, why):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra
            self.reason.setdefault(b, []).append(f"{why}（与 {a}）")
            return True
        return False


def load_hashes(products, cache_path):
    cache = load_json(cache_path, {})
    sess = requests.Session()
    sess.headers["User-Agent"] = "Mozilla/5.0"
    for p in products:
        url = p.get("image_url") or ""
        if not url.startswith("http") or url in cache:
            continue
        try:
            r = sess.get(url, timeout=15)
            r.raise_for_status()
            cache[url] = dhash(r.content)
        except Exception as e:
            print(f"[warn] image hash failed {p['asin']}: {e}")
            cache[url] = None
    save_json(cache_path, cache)
    return cache


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--img-strict", type=int, default=4)
    ap.add_argument("--img-loose", type=int, default=10)
    ap.add_argument("--title-loose", type=float, default=0.45)
    ap.add_argument("--title-brand", type=float, default=0.7)
    args = ap.parse_args()

    run = Path(args.run_dir)
    data = load_json(run / "products.json")
    products = data["products"]
    meta = data["meta"]
    by_asin = {p["asin"]: p for p in products}
    overrides = load_json(run / "dedup_overrides.json", {"merge": [], "split": []})
    split = set(overrides.get("split", []))

    hashes = load_hashes(products, run / "image_hashes.json")
    for p in products:
        p["_brand"] = norm_brand(p.get("brand", ""))
        p["_tok"] = title_tokens(p.get("title", ""), p["_brand"])
        p["_hash"] = hashes.get(p.get("image_url") or "")

    uf = UF(by_asin.keys())
    asins = [a for a in by_asin if a not in split]

    parent_first = {}
    for a in asins:
        p = by_asin[a]
        par = p.get("parent_asin")
        if par:
            if par in parent_first:
                uf.union(parent_first[par], a, "同一父ASIN变体")
            else:
                parent_first[par] = a
        for v in p.get("variant_asins") or []:
            if v in by_asin and v != a and v not in split:
                uf.union(a, v, "变体列表互含")

    for i, a in enumerate(asins):
        pa = by_asin[a]
        for b in asins[i + 1:]:
            pb = by_asin[b]
            tsim = jaccard(pa["_tok"], pb["_tok"])
            dist = hamming(pa["_hash"], pb["_hash"]) if pa["_hash"] is not None and pb["_hash"] is not None else 99
            if dist <= args.img_strict:
                uf.union(a, b, f"主图几乎一致(距离{dist})")
            elif dist <= args.img_loose and tsim >= args.title_loose:
                uf.union(a, b, f"主图相似(距离{dist})+标题相似({tsim:.2f})")
            elif pa["_brand"] and pa["_brand"] == pb["_brand"] and tsim >= args.title_brand:
                uf.union(a, b, f"同品牌标题高度相似({tsim:.2f})")

    for grp in overrides.get("merge", []):
        valid = [a for a in grp if a in by_asin]
        for b in valid[1:]:
            uf.union(valid[0], b, "人工指定合并")

    clusters = {}
    for a in by_asin:
        clusters.setdefault(uf.find(a), []).append(a)

    def rep_key(p):
        bs = min([x["rank"] or 999 for x in p.get("bs", [])], default=999)
        return (bs, -(p.get("reviews_count") or 0))

    groups = []
    for members in clusters.values():
        ms = sorted((by_asin[a] for a in members), key=rep_key)
        rep = ms[0]
        # 同父 ASIN 的变体共享评论数/月销，只取最大值；不同父 ASIN（同款换链接）才累加
        per_parent = {}
        for m in ms:
            key = m.get("parent_asin") or m["asin"]
            cur = per_parent.setdefault(key, {"reviews": 0, "sales": 0})
            cur["reviews"] = max(cur["reviews"], m.get("reviews_count") or 0)
            cur["sales"] = max(cur["sales"], m.get("monthly_sales_lb") or 0)
        seen_rev, reviews = set(), []
        for m in ms:
            for r in m.get("reviews", []):
                k = r.get("amazon_review_id") or r["body"][:80]
                if k in seen_rev:
                    continue
                seen_rev.add(k)
                reviews.append({**r, "asin": m["asin"]})
        bs_ranks = [b["rank"] for m in ms for b in m.get("bs", []) if b.get("rank")]
        groups.append({
            "rep_asin": rep["asin"], "title": rep.get("title", ""), "brand": rep.get("brand", ""),
            "url": rep["url"], "image_url": rep.get("image_url", ""), "price": rep.get("price") or 0,
            "price_min": min([m.get("price") or 0 for m in ms if m.get("price")], default=0),
            "price_max": max([m.get("price") or 0 for m in ms], default=0),
            "rating": rep.get("rating") or 0, "reviews_count": sum(v["reviews"] for v in per_parent.values()),
            "monthly_sales_lb": sum(v["sales"] for v in per_parent.values()),
            "in_bestseller": bool(bs_ranks), "bs_best_rank": min(bs_ranks) if bs_ranks else None,
            "in_search": any(m.get("search") for m in ms),
            "search_best_pos": min([s["page"] * 100 + s["position"] for m in ms for s in m.get("search", [])], default=None),
            "bsr": rep.get("bsr", []), "rating_histogram": rep.get("rating_histogram", {}),
            "amazon_ai_summary": rep.get("amazon_ai_summary", ""),
            "bullets": rep.get("bullets", []), "specs": rep.get("specs", {}),
            "has_detail": rep.get("has_detail", False),
            "members": [{"asin": m["asin"], "url": m["url"], "title": m.get("title", ""), "price": m.get("price") or 0,
                         "reviews_count": m.get("reviews_count") or 0, "monthly_sales_lb": m.get("monthly_sales_lb") or 0,
                         "merge_reason": "；".join(uf.reason.get(m["asin"], [])) or ("代表链接" if m is rep else "")}
                        for m in ms],
            "reviews": reviews,
        })

    groups.sort(key=lambda g: (g["bs_best_rank"] or 999, -(g["monthly_sales_lb"]), -(g["reviews_count"])))
    for i, g in enumerate(groups, 1):
        g["group_id"] = f"G{i:03d}"
    save_json(run / "groups.json", {"meta": meta, "groups": groups})

    merged = [g for g in groups if len(g["members"]) > 1]
    lines = [f"# 去重报告\n\n原始 ASIN {len(products)} 个 → 产品组 {len(groups)} 个（合并了 {len(merged)} 组）。",
             "请抽查下列合并是否合理；误合并写入 dedup_overrides.json 的 split，漏合并写入 merge，然后重跑本脚本。\n"]
    for g in merged:
        lines.append(f"## {g['group_id']}  {g['title'][:80]}")
        for m in g["members"]:
            lines.append(f"- {m['asin']} | {m['title'][:70]} | {m['merge_reason']}")
        lines.append("")
    (run / "dedup_report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"{len(products)} ASINs -> {len(groups)} groups ({len(merged)} merged). See {run / 'dedup_report.md'}")


if __name__ == "__main__":
    main()
