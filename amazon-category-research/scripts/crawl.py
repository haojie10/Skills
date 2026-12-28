"""亚马逊品类研究采集器（支持可见浏览器登录/验证并复用本地会话）

子命令：
  login     打开可见浏览器让用户本人手动登录/完成验证，并将本地会话保存到 profiles/<站点>
  discover  关键词搜索 → 打开头部商品详情 → 汇总 BSR 所属类目，推荐 Best Seller 榜单节点
  collect   采集 Best Seller 榜单（代表"卖得好"）与关键词搜索结果（代表"整体供给"）
  details   逐个打开详情页采集卖点/参数/BSR/变体/详情页可见评论，支持断点续采

遇到验证码 / 机器人校验页面时不做任何自动绕过：
- 非交互/无头模式：立即保存进度并退出（退出码 3）；
- 交互终端 + --headed 模式：暂停并提示用户在可见浏览器中自行完成验证后按回车继续。
"""

import argparse
import random
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus, urlsplit, urlunsplit

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from common import (clean_space, get_market, load_json, parse_count, parse_monthly_badge,  # noqa: E402
                    parse_price, parse_rating, save_json)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
PROFILES_ROOT = Path(__file__).resolve().parent.parent / "profiles"


class CaptchaBlocked(Exception):
    pass


def log(msg):
    print(f"{datetime.now():%H:%M:%S} {msg}", flush=True)


def resolve_profile_dir(args, market_code, auto_if_exists=True):
    if getattr(args, "no_profile", False):
        return None
    if getattr(args, "profile_dir", None):
        return Path(args.profile_dir)
    default_dir = PROFILES_ROOT / market_code
    if not auto_if_exists or default_dir.exists():
        return default_dir
    return None


def can_manual_verify(headed):
    return bool(headed and sys.stdin and sys.stdin.isatty())


# ---------------------------------------------------------------- 浏览器会话
def open_session(pw, market, headed=False, profile_dir=None):
    # 优先使用 Playwright 内置 Chromium；缺失时自动回退到本机 Chrome / Edge
    ctx_opts = {
        "user_agent": UA,
        "locale": market["locale"],
        "timezone_id": market["tz"],
        "viewport": {"width": 1440, "height": 900},
        "extra_http_headers": {"Accept-Language": market["accept"]},
    }
    cookies = [
        {"name": "lc-main", "value": market["lang"], "domain": market["cookie_domain"], "path": "/"},
        {"name": "i18n-prefs", "value": market["currency"], "domain": market["cookie_domain"], "path": "/"},
    ]
    last_err = None
    if profile_dir is not None:
        profile_dir = Path(profile_dir)
        profile_dir.mkdir(parents=True, exist_ok=True)
        ctx = None
        for kw in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
            try:
                ctx = pw.chromium.launch_persistent_context(
                    str(profile_dir), headless=not headed, **ctx_opts, **kw
                )
                break
            except Exception as e:
                last_err = e
        if ctx is None:
            raise last_err
        ctx.add_cookies(cookies)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        log(f"Using persistent browser profile: {profile_dir}")
        return ctx, page

    browser = None
    for kw in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
        try:
            browser = pw.chromium.launch(headless=not headed, **kw)
            break
        except Exception as e:
            last_err = e
    if browser is None:
        raise last_err
    ctx = browser.new_context(**ctx_opts)
    ctx.add_cookies(cookies)
    page = ctx.new_page()
    log("Using temporary anonymous session (run `crawl.py login` to save a browser profile).")
    return browser, page


def _is_captcha_page(page):
    try:
        url = page.url or ""
        title = (page.title() or "").lower()
    except Exception:
        # 页面若正在重定向，等待 DOM 就绪后再检测一次
        page.wait_for_load_state("domcontentloaded", timeout=10000)
        url = page.url or ""
        title = (page.title() or "").lower()
    if "validatecaptcha" in url.lower() or "robot check" in title or "captcha" in title:
        return True, url
    if page.query_selector("form[action*='validateCaptcha']"):
        return True, url
    return False, url


def check_blocked(page, allow_manual=False):
    blocked, url = _is_captcha_page(page)
    if not blocked:
        return
    if allow_manual:
        log(f"[ACTION REQUIRED] 检测到验证页面：{url}")
        try:
            ans = input("请在可见浏览器窗口中由您本人手动完成验证/登录，完成后按回车继续（输入 q 回车退出）：").strip().lower()
        except (EOFError, KeyboardInterrupt):
            raise CaptchaBlocked(url)
        if ans == "q":
            raise CaptchaBlocked(url)
        time.sleep(1.0)
        still_blocked, url2 = _is_captcha_page(page)
        if not still_blocked:
            return
        raise CaptchaBlocked(url2)
    raise CaptchaBlocked(url)


def goto(page, url, wait=(1.2, 2.4), allow_manual=False):
    page.goto(url, timeout=45000, wait_until="domcontentloaded")
    time.sleep(random.uniform(*wait))
    check_blocked(page, allow_manual=allow_manual)
    try:
        btn = page.query_selector("#sp-cc-accept")
        if btn:
            btn.click()
            time.sleep(0.6)
    except Exception:
        pass


def set_postcode(page, market, allow_manual=False):
    """设置本国收货邮编，保证价格与可售状态是当地视角；失败不影响后续采集"""
    try:
        goto(page, market["domain"], allow_manual=allow_manual)
        pc = market["postcode"]
        loc_el = page.query_selector("#glow-ingress-line2")
        if loc_el and pc.split()[0].lower() in (loc_el.inner_text() or "").lower():
            log(f"Postcode already configured: {clean_space(loc_el.inner_text())}")
            return
        slot = page.query_selector("#nav-global-location-popover-link, #glow-ingress-block")
        if not slot:
            return
        slot.click()
        time.sleep(1.5)
        if market["code"] == "UK" and page.query_selector("#GLUXPostalCodeInput1"):
            a, b = pc.split(" ")
            page.fill("#GLUXPostalCodeInput1", a)
            page.fill("#GLUXPostalCodeInput2", b)
            page.click("#GLUXPostalCodeApply, #GLUXPostalCodeApplyInput")
        else:
            inp = page.query_selector("#GLUXZipUpdateInput")
            if not inp:
                return
            inp.fill(pc)
            page.click("#GLUXZipUpdate")
        time.sleep(1.5)
        done = page.query_selector("#GLUXConfirmClose, button[name='glowDoneButton'], .a-popover-footer input")
        if done:
            done.click()
            time.sleep(1.0)
        log(f"Postcode set to {pc}")
    except CaptchaBlocked:
        raise
    except Exception as e:
        log(f"[warn] postcode not set: {e}")


def scroll_full(page, steps=12):
    for _ in range(steps):
        page.mouse.wheel(0, 1200)
        time.sleep(0.35)


# ---------------------------------------------------------------- 页面解析（JS 端尽量只取原始文本，解析放 Python）
JS_BESTSELLER = r"""
() => {
  const res = {order: [], cards: {}};
  const grid = document.querySelector('[data-client-recs-list]');
  if (grid) {
    try {
      JSON.parse(grid.getAttribute('data-client-recs-list')).forEach(x => {
        const r = parseInt(((x.metadataMap || {})['render.zg.rank']) || '0');
        res.order.push({asin: x.id, rank: r});
      });
    } catch (e) {}
  }
  document.querySelectorAll('#gridItemRoot, .zg-grid-general-faceout').forEach(root => {
    const a = root.querySelector('a[href*="/dp/"]');
    if (!a) return;
    const m = (a.getAttribute('href') || '').match(/\/dp\/([A-Z0-9]{10})/);
    if (!m) return;
    const img = root.querySelector('img');
    const t = root.querySelector('[class*="line-clamp"]');
    const pr = root.querySelector('[class*="p13n-sc-price"], .a-price .a-offscreen, .a-color-price');
    const st = root.querySelector('.a-icon-alt');
    const rv = root.querySelector('a[href*="product-reviews"] span.a-size-small, a[href*="customerReviews"] span.a-size-small');
    const rk = root.querySelector('.zg-bdg-text');
    res.cards[m[1]] = {
      title: (t ? t.innerText : '') || (img ? img.alt : ''),
      image: img ? (img.getAttribute('src') || '') : '',
      price_text: pr ? pr.innerText : '', star_text: st ? st.innerText : '',
      reviews_text: rv ? rv.innerText : '', rank_text: rk ? rk.innerText : ''
    };
  });
  return res;
}
"""

JS_SEARCH = r"""
() => {
  const out = [];
  document.querySelectorAll("div[data-component-type='s-search-result']").forEach((c, i) => {
    const asin = c.getAttribute('data-asin');
    if (!asin) return;
    const h2 = c.querySelector('h2');
    const pr = c.querySelector('.a-price:not([data-a-strike]) .a-offscreen');
    const st = c.querySelector('.a-icon-alt');
    const rv = c.querySelector("a[href*='customerReviews'] span, span[aria-label][class*='s-underline-text']");
    const img = c.querySelector('img.s-image');
    const sp = c.querySelector('.puis-sponsored-label-text, .s-sponsored-label-info-icon');
    out.push({
      asin, pos: i + 1, title: h2 ? h2.innerText : (img ? img.alt : ''),
      price_text: pr ? pr.innerText : '', star_text: st ? st.innerText : '',
      reviews_text: rv ? (rv.getAttribute('aria-label') || rv.innerText) : '',
      image: img ? img.getAttribute('src') : '', sponsored: !!sp, text: c.innerText
    });
  });
  return out;
}
"""

JS_DETAIL = r"""
() => {
  const q = s => document.querySelector(s);
  const txt = s => { const e = q(s); return e ? e.innerText.trim() : ''; };
  const bullets = [...document.querySelectorAll('#feature-bullets li span.a-list-item, #featurebullets_feature_div li span.a-list-item')]
      .map(e => e.innerText.trim()).filter(Boolean);
  const specs = {};
  document.querySelectorAll('#productDetails_techSpec_section_1 tr, #productDetails_detailBullets_sections1 tr, #prodDetails tr, #productOverview_feature_div tr, #technicalSpecifications_section_1 tr').forEach(r => {
    const th = r.querySelector('th') || r.querySelector('td');
    const tds = r.querySelectorAll('td');
    const td = tds.length ? tds[tds.length - 1] : null;
    if (th && td && th !== td) { const k = th.innerText.trim(), v = td.innerText.trim(); if (k && v) specs[k] = v; }
  });
  document.querySelectorAll('#detailBullets_feature_div li').forEach(li => {
    const parts = li.innerText.split(':');
    if (parts.length >= 2) specs[parts[0].trim()] = parts.slice(1).join(':').trim();
  });
  // BSR：找包含"畅销排名"字样的行
  let bsr = '';
  const bsrRe = /(meilleures ventes|Best Sellers Rank|Bestseller-Rang|Amazon Bestsellers|Posizione nella classifica|Clasificación en los más vendidos|売れ筋ランキング)/i;
  document.querySelectorAll('tr, #detailBullets_feature_div li, #SalesRank, ul.detail-bullet-list > li').forEach(el => {
    if (!bsr && bsrRe.test(el.innerText)) bsr = el.innerText;
  });
  const bsrLinks = [];
  document.querySelectorAll('a[href*="/gp/bestsellers/"], a[href*="/zgbs/"]').forEach(a => {
    const wrap = a.closest('tr, li, #SalesRank');
    if (wrap && bsrRe.test(wrap.innerText)) bsrLinks.push({text: a.innerText.trim(), href: a.href});
  });
  const reviews = [...document.querySelectorAll('[data-hook="review"]')].map(el => {
    const g = s => { const e = el.querySelector(s); return e ? e.innerText.trim() : ''; };
    const starEl = el.querySelector('[data-hook="review-star-rating"], [data-hook="cmps-review-star-rating"]');
    return {
      id: el.id || '', star_text: starEl ? (starEl.innerText || starEl.textContent) : '',
      title: g('[data-hook="reviewTitle"] span:not(.a-icon-alt)') || g('[data-hook="reviewTitle"]') || g('[data-hook="review-title"] span:not(.a-icon-alt)') || g('[data-hook="review-title"]'),
      body: g('[data-hook="reviewText"]') || g('[data-hook="review-body"]'), date: g('[data-hook="review-date"]'),
      verified: !!el.querySelector('[data-hook="avp-badge"], [data-hook="avp-badge-linkless"]'),
      variant: g('[data-hook="format-strip"], [data-hook="format-strip-linkless"]'),
      helpful: g('[data-hook="helpful-vote-statement"]')
    };
  });
  const hist = [...document.querySelectorAll('#histogramTable [aria-label], #cm_cr_dp_d_rating_histogram [aria-label]')].map(e => e.getAttribute('aria-label'));
  const html = document.documentElement.innerHTML;
  const pm = html.match(/"parentAsin"\s*:\s*"([A-Z0-9]{10})"/);
  const variants = new Set();
  const dm = html.match(/"dimensionToAsinMap"\s*:\s*\{([^}]*)\}/);
  if (dm) (dm[1].match(/[A-Z0-9]{10}/g) || []).forEach(a => variants.add(a));
  document.querySelectorAll('#twister_feature_div [data-asin], #twister [data-defaultasin], #inline-twister-expander-content [data-asin]').forEach(e => {
    const a = e.getAttribute('data-asin') || e.getAttribute('data-defaultasin');
    if (a && /^[A-Z0-9]{10}$/.test(a)) variants.add(a);
  });
  const li = q('#landingImage') || q('#imgTagWrapperId img');
  return {
    title: txt('#productTitle'), brand: txt('#bylineInfo'),
    price_text: txt('#corePrice_feature_div .a-offscreen') || txt('#corePriceDisplay_desktop_feature_div .a-offscreen') || txt('#apex_desktop .a-offscreen'),
    star_text: txt('#acrPopover .a-icon-alt') || (q('#acrPopover') ? q('#acrPopover').getAttribute('title') : ''),
    reviews_text: txt('#acrCustomerReviewText'),
    badge_text: txt('#social-proofing-faceout-title-tk_bought'),
    image: li ? (li.getAttribute('data-old-hires') || li.getAttribute('src') || '') : '',
    bullets, specs, bsr_text: bsr, bsr_links: bsrLinks, reviews, histogram: hist,
    ai_summary: txt('#product-summary p') || txt('[data-hook="cr-insights-widget-summary"]'),
    parent_asin: pm ? pm[1] : '', variant_asins: [...variants],
    unavailable: !!q('#outOfStock, #availability .a-color-price')
  };
}
"""


def parse_bsr(text):
    """兼容带前缀符号('n° 1 234 en ...' / '#460 in ...')及无前缀('Best Sellers Rank 460 in Lighting')格式"""
    out = []
    if not text:
        return out
    t = clean_space(text)
    for m in re.finditer(r"(?:n°|nº|#|Nr\.|n\.)\s*([\d][\d .,]*)\s+(?:en|in|dans|-)\s+([^()#]+?)(?=\s*\(|\s*(?:n°|nº|#|Nr\.|n\.)\s*\d|$)", t):
        rank = int(re.sub(r"[ .,]", "", m.group(1)))
        cat = m.group(2).strip(" :-")
        if cat:
            out.append({"rank": rank, "category": cat})
    if not out:
        for m in re.finditer(r"(?:Rank\s+|)\b([\d][\d,]*)\s+in\s+([^()#]+?)(?=\s*\(|\s+\d[\d,]*\s+in\s+|$)", t):
            rank_str = m.group(1).replace(",", "")
            if not rank_str.isdigit():
                continue
            cat = m.group(2).strip(" :-")
            if cat:
                out.append({"rank": int(rank_str), "category": cat})
    return out


def parse_histogram(labels):
    """aria-label 如 '52 % des évaluations ont 5 étoiles' / '5 stars represent 52% of rating' -> {5: 52}"""
    hist = {}
    for lab in labels or []:
        if not lab:
            continue
        pct = re.search(r"(\d+)\s*%", lab)
        star = re.search(r"([1-5])\s*(?:étoile|star|stern|stell|estrella|つ星)", lab, re.I)
        if pct and star:
            hist[int(star.group(1))] = int(pct.group(1))
    return hist


def merge_item(items, asin, base):
    cur = items.setdefault(asin, {"asin": asin, "bs": [], "search": []})
    for k, v in base.items():
        if k in ("bs", "search"):
            cur[k].extend(v)
        elif v and not cur.get(k):
            cur[k] = v
    return cur


# ---------------------------------------------------------------- 子命令
def cmd_login(args):
    market = get_market(args.marketplace)
    profile_dir = resolve_profile_dir(args, market["code"], auto_if_exists=False)
    with sync_playwright() as pw:
        closer, page = open_session(pw, market, headed=True, profile_dir=profile_dir)
        try:
            page.goto(market["domain"], timeout=45000, wait_until="domcontentloaded")
            print(f"\n已在可见浏览器中打开 {market['domain']}")
            print(f"本地会话目录：{profile_dir}")
            print(f"请在浏览器窗口中由您本人手动完成登录或验证（建议同时将收货邮编设为 {market['postcode']}）。")
            try:
                input("完成后请回到本终端按回车键保存会话并关闭浏览器...")
            except (EOFError, KeyboardInterrupt):
                pass
        finally:
            closer.close()
    log(f"Browser profile saved at {profile_dir}")


def cmd_collect(args):
    market = get_market(args.marketplace)
    run = Path(args.run_dir)
    out_path = run / "listing.json"
    data = load_json(out_path, {"meta": {}, "items": {}})
    items = data["items"]
    profile_dir = resolve_profile_dir(args, market["code"])
    allow_manual = can_manual_verify(args.headed)
    with sync_playwright() as pw:
        closer, page = open_session(pw, market, args.headed, profile_dir=profile_dir)
        try:
            set_postcode(page, market, allow_manual=allow_manual)
            for node_url in args.bestseller_url or []:
                parts = urlsplit(node_url)
                base = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
                for pg in (1, 2):
                    url = base if pg == 1 else f"{base}?pg=2"
                    log(f"Best Sellers page {pg}: {url}")
                    goto(page, url, allow_manual=allow_manual)
                    scroll_full(page)
                    res = page.evaluate(JS_BESTSELLER)
                    order = res.get("order") or []
                    cards = res.get("cards") or {}
                    if not order:
                        order = [{"asin": a, "rank": 0} for a in cards]
                    for o in order:
                        c = cards.get(o["asin"], {})
                        rank = o.get("rank") or parse_count(c.get("rank_text", ""))
                        merge_item(items, o["asin"], {
                            "title": clean_space(c.get("title", "")), "image_url": c.get("image", ""),
                            "price": parse_price(c.get("price_text", "")), "rating": parse_rating(c.get("star_text", "")),
                            "reviews_count": parse_count(c.get("reviews_text", "")),
                            "bs": [{"node_url": base, "rank": rank}],
                        })
                    log(f"  got {len(order)} items")
            for kw in args.keyword or []:
                for pg in range(1, args.search_pages + 1):
                    url = f"{market['domain']}/s?k={quote_plus(kw)}&page={pg}"
                    log(f"Search '{kw}' page {pg}")
                    goto(page, url, allow_manual=allow_manual)
                    scroll_full(page, 6)
                    cards = page.evaluate(JS_SEARCH)
                    for c in cards:
                        merge_item(items, c["asin"], {
                            "title": clean_space(c.get("title", "")), "image_url": c.get("image", ""),
                            "price": parse_price(c.get("price_text", "")), "rating": parse_rating(c.get("star_text", "")),
                            "reviews_count": parse_count(c.get("reviews_text", "")),
                            "monthly_badge": next((clean_space(l) for l in c.get("text", "").split("\n") if parse_monthly_badge(l)), ""),
                            "search": [{"keyword": kw, "page": pg, "position": c["pos"], "sponsored": c.get("sponsored", False)}],
                        })
                    log(f"  got {len(cards)} cards")
        except CaptchaBlocked as e:
            log(f"[BLOCKED] Captcha / robot check at {e}. Progress saved; stop and retry later. No bypass attempted.")
            data["meta"]["blocked"] = str(e)
        finally:
            for it in items.values():
                it["monthly_sales_lb"] = parse_monthly_badge(it.get("monthly_badge", ""))
            data["meta"].update({
                "marketplace": market["code"], "domain": market["domain"], "symbol": market["symbol"],
                "bestseller_urls": sorted(set((data["meta"].get("bestseller_urls") or []) + (args.bestseller_url or []))),
                "keywords": sorted(set((data["meta"].get("keywords") or []) + (args.keyword or []))),
                "search_pages": args.search_pages, "collected_at": datetime.now().isoformat(timespec="seconds"),
            })
            save_json(out_path, data)
            closer.close()
    n_bs = sum(1 for i in items.values() if i["bs"])
    n_sr = sum(1 for i in items.values() if i["search"])
    log(f"Saved {len(items)} unique ASINs ({n_bs} from Best Sellers, {n_sr} from search) -> {out_path}")
    if data["meta"].get("blocked"):
        sys.exit(3)


def fetch_detail(page, market, asin, allow_manual=False):
    goto(page, f"{market['domain']}/dp/{asin}", wait=(1.5, 3.0), allow_manual=allow_manual)
    # 分段滚动以触发英国站等详情页底部懒加载评论区
    for y in (3500, 7500, 11500):
        page.evaluate(f"window.scrollTo(0, {y})")
        time.sleep(0.55)
    d = page.evaluate(JS_DETAIL)
    reviews = []
    for idx, r in enumerate(d.get("reviews") or []):
        body = clean_space(r.get("body", ""))
        if not body:
            continue
        reviews.append({
            "review_id": f"{asin}#{idx + 1}", "amazon_review_id": r.get("id", ""),
            "star": parse_rating(r.get("star_text", "")), "title": clean_space(r.get("title", "")),
            "body": body, "date": clean_space(r.get("date", "")), "verified": r.get("verified", False),
            "variant": clean_space(r.get("variant", "")), "helpful": clean_space(r.get("helpful", "")),
        })
    return {
        "asin": asin, "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "title": clean_space(d.get("title", "")), "brand": clean_space(d.get("brand", "")),
        "price": parse_price(d.get("price_text", "")), "rating": parse_rating(d.get("star_text", "")),
        "reviews_count": parse_count(d.get("reviews_text", "")),
        "monthly_badge": clean_space(d.get("badge_text", "")), "image_url": d.get("image", ""),
        "bullets": [clean_space(b) for b in d.get("bullets", [])],
        "specs": {clean_space(k): clean_space(v) for k, v in (d.get("specs") or {}).items()},
        "bsr": parse_bsr(d.get("bsr_text", "")), "bsr_links": d.get("bsr_links", []),
        "rating_histogram": parse_histogram(d.get("histogram")),
        "amazon_ai_summary": clean_space(d.get("ai_summary", "")),
        "parent_asin": d.get("parent_asin", ""), "variant_asins": d.get("variant_asins", []),
        "reviews": reviews,
    }


def cmd_details(args):
    market = get_market(args.marketplace)
    run = Path(args.run_dir)
    listing = load_json(run / "listing.json")
    cache = run / "details"
    cache.mkdir(parents=True, exist_ok=True)

    def priority(it):
        bs = min([b["rank"] or 999 for b in it["bs"]], default=999)
        sr = min([s["page"] * 100 + s["position"] for s in it["search"]], default=9999)
        return (bs, sr)

    queue = sorted(listing["items"].values(), key=priority)
    if args.limit:
        queue = queue[: args.limit]
    todo = [it["asin"] for it in queue if not (cache / f"{it['asin']}.json").exists()]
    log(f"{len(queue)} ASINs in scope, {len(todo)} to fetch (cached: {len(queue) - len(todo)})")
    blocked = False
    profile_dir = resolve_profile_dir(args, market["code"])
    allow_manual = can_manual_verify(args.headed)
    with sync_playwright() as pw:
        closer, page = open_session(pw, market, args.headed, profile_dir=profile_dir)
        try:
            set_postcode(page, market, allow_manual=allow_manual)
            for i, asin in enumerate(todo, 1):
                try:
                    d = fetch_detail(page, market, asin, allow_manual=allow_manual)
                    save_json(cache / f"{asin}.json", d)
                    log(f"[{i}/{len(todo)}] {asin} reviews={len(d['reviews'])} bsr={d['bsr'][:1]}")
                except CaptchaBlocked:
                    raise
                except Exception as e:
                    log(f"[warn] {asin} failed: {e}")
                time.sleep(random.uniform(args.delay, args.delay * 1.8))
        except CaptchaBlocked as e:
            blocked = True
            log(f"[BLOCKED] Captcha / robot check at {e}. Cached progress kept; rerun later to resume. No bypass attempted.")
        finally:
            closer.close()

    # 合并为 products.json（列表信息 + 详情信息，详情优先）
    products = []
    for it in queue:
        p = dict(it)
        cf = cache / f"{it['asin']}.json"
        if cf.exists():
            d = load_json(cf)
            for k, v in d.items():
                if v not in (None, "", [], {}, 0, 0.0):
                    p[k] = v
            p["has_detail"] = True
        else:
            p["has_detail"] = False
        p.setdefault("reviews", [])
        p["monthly_sales_lb"] = max(parse_monthly_badge(p.get("monthly_badge", "")), it.get("monthly_sales_lb", 0))
        p["url"] = f"{market['domain']}/dp/{it['asin']}"
        products.append(p)
    save_json(run / "products.json", {"meta": listing["meta"], "products": products})
    log(f"Merged {len(products)} products ({sum(p['has_detail'] for p in products)} with detail) -> {run / 'products.json'}")
    if blocked:
        sys.exit(3)


def cmd_discover(args):
    market = get_market(args.marketplace)
    nodes = Counter()
    names = {}
    blocked = False
    profile_dir = resolve_profile_dir(args, market["code"])
    allow_manual = can_manual_verify(args.headed)
    with sync_playwright() as pw:
        closer, page = open_session(pw, market, args.headed, profile_dir=profile_dir)
        try:
            set_postcode(page, market, allow_manual=allow_manual)
            for kw in args.keyword:
                goto(page, f"{market['domain']}/s?k={quote_plus(kw)}", allow_manual=allow_manual)
                cards = [c for c in page.evaluate(JS_SEARCH) if not c.get("sponsored")][: args.n]
                for c in cards:
                    goto(page, f"{market['domain']}/dp/{c['asin']}", allow_manual=allow_manual)
                    d = page.evaluate(JS_DETAIL)
                    for link in d.get("bsr_links", []):
                        href = link["href"].split("/ref=")[0]
                        nodes[href] += 1
                        names[href] = link["text"]
                    log(f"  {c['asin']}: {clean_space(d.get('bsr_text', ''))[:140]}")
                    time.sleep(random.uniform(1.0, 2.0))
        except CaptchaBlocked as e:
            blocked = True
            log(f"[BLOCKED] Captcha at {e}. No bypass attempted.")
        finally:
            closer.close()
    print("\n=== Candidate Best Seller nodes (count of sampled products in node) ===")
    for href, cnt in nodes.most_common(15):
        print(f"{cnt:>3}  {names[href]}  ->  {href}")
    if args.run_dir:
        save_json(Path(args.run_dir) / "nodes.json",
                  [{"name": names[h], "url": h, "count": c} for h, c in nodes.most_common()])
    if blocked:
        sys.exit(3)


def add_browser_args(parser):
    parser.add_argument("--headed", action="store_true", help="使用可见浏览器窗口运行")
    parser.add_argument("--profile-dir", help="自定义持久化浏览器配置目录（默认若存在 profiles/<站点> 会自动复用）")
    parser.add_argument("--no-profile", action="store_true", help="强制使用临时匿名会话，不复用已保存配置")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    lg = sub.add_parser("login", help="打开可见浏览器由用户本人登录或完成验证并保存本地会话")
    lg.add_argument("--marketplace", required=True)
    lg.add_argument("--profile-dir", help="自定义保存路径（默认 skills/amazon-category-research/profiles/<站点>）")

    d = sub.add_parser("discover")
    d.add_argument("--marketplace", required=True)
    d.add_argument("--keyword", action="append", required=True)
    d.add_argument("--n", type=int, default=8, help="Top organic products per keyword to inspect")
    d.add_argument("--run-dir")
    add_browser_args(d)

    c = sub.add_parser("collect")
    c.add_argument("--marketplace", required=True)
    c.add_argument("--run-dir", required=True)
    c.add_argument("--bestseller-url", action="append", help="Best Sellers node URL (repeatable)")
    c.add_argument("--keyword", action="append", help="Search keyword for supply sampling (repeatable)")
    c.add_argument("--search-pages", type=int, default=3)
    add_browser_args(c)

    t = sub.add_parser("details")
    t.add_argument("--marketplace", required=True)
    t.add_argument("--run-dir", required=True)
    t.add_argument("--limit", type=int, default=0, help="Only fetch top N by priority (0 = all)")
    t.add_argument("--delay", type=float, default=2.0, help="Base seconds between product pages")
    add_browser_args(t)

    args = ap.parse_args()
    {"login": cmd_login, "discover": cmd_discover, "collect": cmd_collect, "details": cmd_details}[args.cmd](args)


if __name__ == "__main__":
    main()
