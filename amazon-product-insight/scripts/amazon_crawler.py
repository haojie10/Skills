"""
Playwright 驱动的亚马逊抗反爬数据采集器
支持多站点 (US/DE/UK/FR等)，通过真实浏览器指纹模拟穿透防爬拦截，
获取热销列表及商品深度属性（外观图片、价格、月销预估、评分评论、规格参数、变体颜色）。
"""

import argparse
import asyncio
import io
import json
import logging
import random
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional
from playwright.async_api import async_playwright, Page, BrowserContext

# 强制将标准输出和错误输出配置为 UTF-8 编码，防止 Windows GBK 遇到英镑 £ 或特殊字符抛出 UnicodeEncodeError
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("amazon_crawler")

MARKETPLACE_DOMAINS = {
    "US": "https://www.amazon.com",
    "DE": "https://www.amazon.de",
    "UK": "https://www.amazon.co.uk",
    "FR": "https://www.amazon.fr",
    "JP": "https://www.amazon.co.jp",
}

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:129.0) Gecko/20100101 Firefox/129.0",
]

def parse_price(price_text: str) -> float:
    if not price_text:
        return 0.0
    text = price_text.replace("\xa0", " ").strip()
    # 德/欧格式: 1.234,56 或 16,80
    m_eu = re.search(r"(\d+(?:\.\d{3})*),(\d{2})", text)
    if m_eu:
        val_str = m_eu.group(1).replace(".", "") + "." + m_eu.group(2)
        try:
            return float(val_str)
        except ValueError:
            pass
    # 美/英格式: 1,234.56 或 16.80
    m_us = re.search(r"(\d+(?:,\d{3})*)\.(\d{2})", text)
    if m_us:
        val_str = m_us.group(1).replace(",", "") + "." + m_us.group(2)
        try:
            return float(val_str)
        except ValueError:
            pass
    # 纯整数兜底
    m_int = re.search(r"(\d+)", text)
    if m_int:
        try:
            return float(m_int.group(1))
        except ValueError:
            pass
    return 0.0

def parse_rating(rating_text: str) -> float:
    if not rating_text:
        return 0.0
    m = re.search(r"([0-9][\.,][0-9])", rating_text)
    if m:
        try:
            return float(m.group(1).replace(",", "."))
        except ValueError:
            pass
    m_single = re.search(r"\b([1-5])(?:\s*von|\s*out of|\s*stars|\s*Sterne|\s*Sternen)", rating_text, re.IGNORECASE)
    if m_single:
        try:
            return float(m_single.group(1))
        except ValueError:
            pass
    return 0.0

def parse_reviews_count(rev_text: str) -> int:
    if not rev_text:
        return 0
    clean_rev = rev_text.replace("\xa0", " ").replace("(", "").replace(")", "").replace("Sternebewertungen", "").replace("Bewertungen", "").replace("ratings", "").strip()
    # K/M 缩写支持: 1.5K, 1,5K, 2K
    k_match = re.search(r"([0-9]+(?:[\.,][0-9]+)?)\s*k\b", clean_rev, re.IGNORECASE)
    if k_match:
        num_val = float(k_match.group(1).replace(",", "."))
        return int(num_val * 1000)
    # 德语千位分隔符 (点号): 1.234
    de_th_match = re.search(r"\b([0-9]{1,3}(?:\.[0-9]{3})+)\b", clean_rev)
    if de_th_match:
        return int(de_th_match.group(1).replace(".", ""))
    # 美英千位分隔符 (逗号): 1,234
    us_th_match = re.search(r"\b([0-9]{1,3}(?:,[0-9]{3})+)\b", clean_rev)
    if us_th_match:
        return int(us_th_match.group(1).replace(",", ""))
    # 普通纯数字
    num_match = re.search(r"([0-9]+)", clean_rev)
    if num_match:
        return int(num_match.group(1))
    return 0

async def create_stealth_context(p, marketplace: str = "US") -> BrowserContext:
    """创建具备真实指纹特征的浏览器会话，支持多站点本地化与锁定货币"""
    launch_args = [
        "--disable-blink-features=AutomationControlled",
        "--no-sandbox",
        "--disable-setuid-sandbox",
        "--disable-infobars",
        "--window-position=0,0",
        "--ignore-certificate-errors",
    ]
    try:
        browser = await p.chromium.launch(headless=True, args=launch_args)
    except Exception:
        browser = await p.chromium.launch(channel="chrome", headless=True, args=launch_args)
    
    m_upper = marketplace.upper()
    if m_upper == "DE":
        locale = "de-DE"
        tz_id = "Europe/Berlin"
        extra_headers = {"Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7"}
    elif m_upper == "UK":
        locale = "en-GB"
        tz_id = "Europe/London"
        extra_headers = {
            "Accept-Language": "en-GB,en;q=0.9,en-US;q=0.8",
            "Sec-Ch-Ua": '"Chromium";v="128", "Not;A=Brand";v="24", "Google Chrome";v="128"',
            "Sec-Ch-Ua-Mobile": "?0",
            "Sec-Ch-Ua-Platform": '"Windows"',
            "Upgrade-Insecure-Requests": "1"
        }
    else:
        locale = "en-US"
        tz_id = "America/New_York"
        extra_headers = {"Accept-Language": "en-US,en;q=0.9"}
        
    context = await browser.new_context(
        user_agent=random.choice(USER_AGENTS),
        viewport={"width": 1440, "height": 900},
        locale=locale,
        timezone_id=tz_id,
        device_scale_factor=1,
        extra_http_headers=extra_headers
    )
    
    # 注入货币 Cookie 与本地配送偏好
    if m_upper == "DE":
        await context.add_cookies([
            {"name": "i18n-prefs", "value": "EUR", "domain": ".amazon.de", "path": "/"},
            {"name": "lc-main", "value": "de_DE", "domain": ".amazon.de", "path": "/"},
            {"name": "sp-cdn", "value": "L5Z9:DE", "domain": ".amazon.de", "path": "/"}
        ])
    elif m_upper == "UK":
        await context.add_cookies([
            {"name": "i18n-prefs", "value": "GBP", "domain": ".amazon.co.uk", "path": "/"},
            {"name": "lc-main", "value": "en_GB", "domain": ".amazon.co.uk", "path": "/"},
            {"name": "sp-cdn", "value": "L5Z9:GB", "domain": ".amazon.co.uk", "path": "/"}
        ])

    # 注入规避自动化检测脚本
    await context.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
        navigator.plugins = [1, 2, 3, 4, 5];
        navigator.languages = ['en-GB', 'en-US', 'en'];
        window.chrome = { runtime: {} };
    """)
    return context

async def set_delivery_location(page: Page, marketplace: str, base_url: str):
    """设置亚马逊目标国家/城市的本地邮编（如英国伦敦 SW1A 1AA / 美国纽约 10001 / 德国柏林 10115），确保展示真实在售价格与现货库存"""
    try:
        m_upper = marketplace.upper()
        logger.info(f"Setting local delivery postcode for marketplace {m_upper}...")
        await page.goto(base_url, timeout=30000, wait_until="domcontentloaded")
        await asyncio.sleep(1.2)

        # 检查并跳过 Cookie 弹窗
        try:
            accept_btn = await page.query_selector("#sp-cc-accept, input#sp-cc-accept")
            if accept_btn:
                await accept_btn.click()
                await asyncio.sleep(0.8)
        except Exception:
            pass

        loc_el = await page.query_selector("#glow-ingress-line2, #nav-global-location-slot")
        if loc_el:
            loc_txt = await loc_el.inner_text()
            if m_upper == "UK" and any(k in loc_txt for k in ["London", "SW1A", "E1", "UK", "United Kingdom"]):
                logger.info(f"Location already set to UK: {loc_txt.strip()}")
                return
            elif m_upper == "US" and any(k in loc_txt for k in ["New York", "10001", "90001", "United States"]):
                logger.info(f"Location already set to US: {loc_txt.strip()}")
                return
            elif m_upper == "DE" and any(k in loc_txt for k in ["Berlin", "10115", "Deutschland", "Germany"]):
                logger.info(f"Location already set to DE: {loc_txt.strip()}")
                return

        # 点击定位按钮打开弹窗
        slot = await page.query_selector("#nav-global-location-slot, #glow-ingress-block, #nav-packard-glow-loc-icon")
        if slot:
            await slot.click()
            await asyncio.sleep(1.5)

            if m_upper == "UK":
                inp1 = await page.query_selector("#GLUXPostalCodeInput1")
                inp2 = await page.query_selector("#GLUXPostalCodeInput2")
                if inp1 and inp2:
                    await inp1.fill("SW1A")
                    await inp2.fill("1AA")
                    btn = await page.query_selector("#GLUXPostalCodeApplyInput, input[aria-labelledby='GLUXPostalCodeApplyInput-announce']")
                    if btn:
                        await btn.click()
                        await asyncio.sleep(1.5)
                else:
                    single_inp = await page.query_selector("#GLUXZipUpdateInput, input#GLUXPostalCode")
                    if single_inp:
                        await single_inp.fill("SW1A 1AA")
                        btn = await page.query_selector("#GLUXZipUpdate, input[aria-labelledby='GLUXZipUpdate-announce']")
                        if btn:
                            await btn.click()
                            await asyncio.sleep(1.5)
            elif m_upper == "US":
                single_inp = await page.query_selector("#GLUXZipUpdateInput, input#GLUXPostalCode")
                if single_inp:
                    await single_inp.fill("10001")
                    btn = await page.query_selector("#GLUXZipUpdate, input[aria-labelledby='GLUXZipUpdate-announce']")
                    if btn:
                        await btn.click()
                        await asyncio.sleep(1.5)
            elif m_upper == "DE":
                single_inp = await page.query_selector("#GLUXZipUpdateInput, input#GLUXPostalCode")
                if single_inp:
                    await single_inp.fill("10115")
                    btn = await page.query_selector("#GLUXZipUpdate, input[aria-labelledby='GLUXZipUpdate-announce']")
                    if btn:
                        await btn.click()
                        await asyncio.sleep(1.5)

            done_btn = await page.query_selector(".a-popover-footer #GLUXConfirmClose, input[name='glowDoneButton'], button[name='glowDoneButton'], .a-popover-close")
            if done_btn:
                await done_btn.click()
                await asyncio.sleep(1.5)

        logger.info(f"Successfully configured local delivery address for {m_upper}.")
    except Exception as e:
        logger.warning(f"Note: Could not set delivery location via popover: {e}")

async def parse_search_item(card) -> Optional[Dict[str, Any]]:
    """解析单个商品卡片信息"""
    try:
        asin = await card.get_attribute("data-asin")
        if not asin or len(asin) < 5:
            return None

        # 标题 (全量兼容自然搜索卡片与 ZGBS 畅销榜卡片)
        title = ""
        title_el = await card.query_selector("h2 a span, h2 span, h2 a, h2, div._cDEzb_p13n-sc-css-line-clamp-1_1Fn1y, div._cDEzb_p13n-sc-css-line-clamp-2_EW2du, .p13n-sc-truncate, [data-cy='title-recipe'], .a-size-medium, .a-size-base-plus")
        if title_el:
            title = (await title_el.inner_text()).strip()

        if not title:
            img_alt = await card.query_selector("img.s-image, img")
            if img_alt:
                title = ((await img_alt.get_attribute("alt")) or "").strip()

        if not title:
            return None

        # 多层级价格解析与兜底
        price = 0.0
        price_el = await card.query_selector(".a-price:not([data-a-strike]) .a-offscreen, .a-price .a-offscreen")
        if price_el:
            price_text = await price_el.inner_text()
            price = parse_price(price_text)

        if price == 0.0:
            whole_el = await card.query_selector(".a-price:not([data-a-strike]) .a-price-whole, .a-price .a-price-whole")
            frac_el = await card.query_selector(".a-price:not([data-a-strike]) .a-price-fraction, .a-price .a-price-fraction")
            if whole_el:
                w_txt = (await whole_el.inner_text()).replace(".", "").replace(",", "").strip()
                f_txt = (await frac_el.inner_text()).strip() if frac_el else "00"
                try:
                    price = float(f"{w_txt}.{f_txt}")
                except ValueError:
                    pass

        if price == 0.0:
            sec_el = await card.query_selector("span[data-a-color='price'], span.a-color-price, span.a-size-base.a-color-secondary:has-text('from'), span.a-size-base.a-color-secondary:has-text('£'), span.a-size-base.a-color-secondary:has-text('€'), span.a-size-base.a-color-secondary:has-text('$')")
            if sec_el:
                sec_txt = await sec_el.inner_text()
                price = parse_price(sec_txt)

        # 打折前原价
        orig_price = price
        orig_el = await card.query_selector(".a-text-price .a-offscreen")
        if orig_el:
            orig_text = await orig_el.inner_text()
            orig_price = parse_price(orig_text)

        # 评分
        rating = 0.0
        rating_el = await card.query_selector(".a-icon-alt, i[class*='a-star'] span, i[class*='a-icon-star'], [aria-label*='Stern'], [aria-label*='star'], [aria-label*='von 5']")
        if rating_el:
            r_text = (await rating_el.text_content()) or (await rating_el.get_attribute("aria-label")) or ""
            rating = parse_rating(r_text)

        # 降级：若文本提取为空，直接从 i 标签 class 属性解析 (例如 a-star-mini-4-5, a-star-small-4)
        if rating == 0.0:
            star_i_el = await card.query_selector("i[class*='a-icon-star'], i[class*='a-star']")
            if star_i_el:
                cls_str = (await star_i_el.get_attribute("class")) or ""
                m_cls = re.search(r"a-star-(?:mini|small|medium)-([1-5])(?:-([0-9]))?", cls_str)
                if m_cls:
                    main_d = m_cls.group(1)
                    dec_d = m_cls.group(2) if m_cls.group(2) else "0"
                    try:
                        rating = float(f"{main_d}.{dec_d}")
                    except ValueError:
                        pass

        # 评论数
        reviews_count = 0
        reviews_el = await card.query_selector("a[href*='customerReviews'] span, span[aria-label*='ratings'], a[href*='customerReviews'], span[aria-label*='Sternebewertungen'], a[href*='#customerReviews']")
        if reviews_el:
            rev_text = (await reviews_el.text_content()) or (await reviews_el.inner_text()) or ""
            reviews_count = parse_reviews_count(rev_text)

        # 销量标签 (支持美站 'bought in past month' 与德站 'Mal im letzten Monat gekauft')
        monthly_sales_badge = ""
        badge_el = await card.query_selector("span.a-size-base.a-color-secondary:has-text('bought in past month'), span.a-size-base.a-color-secondary:has-text('letzten Monat')")
        if badge_el:
            raw_badge = (await badge_el.inner_text()).strip()
            b_match = re.search(r"([0-9]+[Kk\.]*\+?\s*(?:Mal im letzten Monat gekauft|im letzten Monat gekauft|bought in past month))", raw_badge, re.IGNORECASE)
            if b_match:
                monthly_sales_badge = b_match.group(1)
            else:
                m_short = re.search(r"([0-9]+[Kk\.]*\+?)", raw_badge)
                if m_short:
                    monthly_sales_badge = f"{m_short.group(1)} bought in past month"

        # 图片解析 (支持标准 s-image, zgbs 榜单图片及懒加载 data-src / data-a-hires / srcset)
        image_url = ""
        img_el = await card.query_selector("img.s-image, img.p13n-product-image, img._cDEzb_p13n-sc-dynamic-image_1epda, img[data-a-hires], img")
        if img_el:
            for attr in ["src", "data-a-hires", "data-src", "data-old-hires"]:
                val = await img_el.get_attribute(attr)
                if val and val.startswith("http") and "grey-pixel" not in val and "transparent-pixel" not in val:
                    image_url = val
                    break
            if not image_url:
                srcset = await img_el.get_attribute("srcset")
                if srcset:
                    candidates = [c.strip().split()[0] for c in srcset.split(",") if c.strip().startswith("http")]
                    if candidates:
                        image_url = candidates[-1]

        # 强制门槛：无有效商品主图链接的一律剔除
        if not image_url or not image_url.startswith("http"):
            return None

        # 是否赞助推广 (Sponsored)
        is_sponsored = False
        sponsored_el = await card.query_selector(".puis-sponsored-label-text, .s-sponsored-label-info-icon")
        if sponsored_el:
            is_sponsored = True

        # 畅销榜与精选认证 (Best Seller / Amazon's Choice)
        bestseller_badge = ""
        badge_bs_el = await card.query_selector(".a-badge-text, span.a-badge-label, span[data-component-type='s-status-badge-component'], .zg-bdg-text, .zg-badge-text")
        if badge_bs_el:
            b_txt = (await badge_bs_el.inner_text()).strip()
            if any(k in b_txt.lower() for k in ["best seller", "bestseller", "choice", "#1", "overall pick", "top pick", "nr. 1"]):
                bestseller_badge = b_txt

        return {
            "asin": asin,
            "title": title,
            "price": price,
            "original_price": orig_price,
            "rating": rating,
            "reviews_count": reviews_count,
            "monthly_sales_badge": monthly_sales_badge,
            "bestseller_badge": bestseller_badge,
            "image_url": image_url,
            "is_sponsored": is_sponsored,
            "url": f"/dp/{asin}",
        }
    except Exception as e:
        logger.debug(f"Error parsing item card: {e}")
        return None

async def fetch_product_details(page: Page, base_url: str, asin: str) -> Dict[str, Any]:
    """访问单个商品详情页提取深度属性"""
    url = f"{base_url}/dp/{asin}"
    details = {
        "bullet_points": [],
        "specs": {},
        "colors": [],
        "sample_reviews": []
    }
    try:
        await page.goto(url, timeout=25000, wait_until="domcontentloaded")
        await asyncio.sleep(random.uniform(0.8, 1.8))

        # 提取五点卖点 (Bullet Points)
        bullet_els = await page.query_selector_all("#feature-bullets ul li span.a-list-item")
        for b in bullet_els[:6]:
            txt = (await b.inner_text()).strip()
            if txt and not txt.startswith("Make sure this fits"):
                details["bullet_points"].append(txt)

        # 提取技术参数表 (Specs)
        spec_rows = await page.query_selector_all("#productDetails_techSpec_section_1 tr, #prodDetails tr, .prodDetTable tr")
        for row in spec_rows:
            th = await row.query_selector("th")
            td = await row.query_selector("td")
            if th and td:
                k = (await th.inner_text()).strip()
                v = (await td.inner_text()).strip()
                if k and v:
                    details["specs"][k] = v

        # 提取变体颜色列表
        color_els = await page.query_selector_all("#variation_color_name li img, #tp-inline-twister-dim-values-container li img")
        for c in color_els:
            alt = await c.get_attribute("alt")
            if alt and alt not in details["colors"]:
                details["colors"].append(alt.strip())

        # 提取高价值买家评价 (前 3~5 条)
        review_cards = await page.query_selector_all("div[data-hook='review']")
        for rc in review_cards[:4]:
            rev_title_el = await rc.query_selector("a[data-hook='review-title'] span:not(.a-icon-alt)")
            rev_body_el = await rc.query_selector("span[data-hook='review-body'] span")
            rev_star_el = await rc.query_selector("i[data-hook='review-star-rating'] span")
            
            t = (await rev_title_el.inner_text()).strip() if rev_title_el else ""
            b = (await rev_body_el.inner_text()).strip() if rev_body_el else ""
            s = (await rev_star_el.inner_text()).strip() if rev_star_el else ""
            if b:
                details["sample_reviews"].append({
                    "star": s,
                    "title": t,
                    "body": b[:300]
                })

        # 提取详情页精准售价 (BuyBox 实际成交价)
        detail_price_el = await page.query_selector("#corePrice_feature_div .a-offscreen, #apex_desktop .a-offscreen, #corePriceDisplay_desktop_feature_div .a-offscreen, #priceblock_ourprice, #priceblock_dealprice, #price_inside_buybox, .swatch-price-container, span.a-price:not([data-a-strike]) .a-offscreen")
        if detail_price_el:
            d_price_txt = await detail_price_el.inner_text()
            d_p = parse_price(d_price_txt)
            if d_p > 0:
                details["price"] = d_p

    except Exception as e:
        logger.warning(f"Failed to fetch detail for ASIN {asin}: {e}")

    return details

async def crawl_amazon(
    marketplace: str,
    keyword: str,
    limit: int = 50,
    fetch_details_count: int = 15
) -> List[Dict[str, Any]]:
    """主抓取流程"""
    base_url = MARKETPLACE_DOMAINS.get(marketplace.upper(), "https://www.amazon.com")
    search_url = f"{base_url}/s?k={keyword.replace(' ', '+')}"
    logger.info(f"Connecting to {base_url} for '{keyword}' (Limit: {limit})...")

    results: List[Dict[str, Any]] = []
    seen_asins = set()

    # 生成细分品类关联搜索词库，确保样本库丰富度与代表性
    search_queries = [keyword]
    kw_lower = keyword.lower()
    if "spiegel" in kw_lower or "mirror" in kw_lower or "化妆镜" in keyword or "镜" in keyword:
        if marketplace.upper() == "DE":
            search_queries.extend([
                "led schminkspiegel mit beleuchtung",
                "kosmetikspiegel beleuchtet akku",
                "schminkspiegel mit licht 3 farben dimmbar",
                "led make up spiegel vergrößerung 10x",
                "hollywood spiegel mit beleuchtung",
                "wandkosmetikspiegel led beleuchtet",
                "reise schminkspiegel led aufladbar"
            ])
        else:
            search_queries.extend([
                "led makeup mirror with lights",
                "lighted vanity mirror rechargeable",
                "trifold makeup mirror with 10x magnification",
                "hollywood vanity mirror with lights",
                "travel light up makeup mirror",
                "wall mounted led makeup mirror"
            ])
    elif "kerze" in kw_lower or "candle" in kw_lower or "蜡烛" in kw_lower:
        if marketplace.upper() == "DE":
            search_queries.extend([
                "flammenlose kerzen echtwachs",
                "led stabkerzen mit fernbedienung",
                "led teelichter mit timer flackernd",
                "led kerzen outdoor wasserdicht",
                "led kerzen im glas",
                "led stumpenkerzen 3er set",
                "led kerzen wiederaufladbar"
            ])
        else:
            search_queries.extend([
                "flameless candles real wax",
                "led taper candles flickering timer",
                "flameless tea lights battery operated",
                "outdoor waterproof led pillar candles",
                "glass pillar led candles",
                "rechargeable led candles"
            ])
    elif "candle" in kw_lower or "kerze" in kw_lower or "蜡烛" in kw_lower or "flameless" in kw_lower:
        search_queries.extend([
            "flameless candles with remote",
            "battery operated candles flickering",
            "flameless pillar candles real wax",
            "flameless taper candles with timer",
            "led tea lights candles battery operated",
            "floating candles with magic wand",
            "outdoor waterproof flameless candles",
            "rechargeable flameless candles with remote"
        ])
    elif "spiegel" in kw_lower or "mirror" in kw_lower or "schmink" in kw_lower or "makeup" in kw_lower or "化妆镜" in kw_lower:
        if marketplace.upper() == "DE":
            search_queries.extend([
                "schminkspiegel mit beleuchtung",
                "kosmetikspiegel beleuchtet 10-fach",
                "schminkspiegel led 3 farben touch",
                "wandkosmetikspiegel beleuchtet",
                "hollywood spiegel mit beleuchtung",
                "taschenspiegel mit licht"
            ])
        else:
            search_queries.extend([
                "lighted makeup mirror",
                "makeup vanity mirror with lights",
                "trifold lighted makeup mirror 10x",
                "hollywood vanity mirror with lights",
                "travel makeup mirror with light rechargeable",
                "wall mounted lighted makeup mirror",
                "magnifying makeup mirror with light"
            ])
    elif any(k in kw_lower for k in ["bar", "cordless", "rechargeable", "akku", "kabellos", "吧台", "餐桌灯", "bistro", "restaurant"]):
        if marketplace.upper() == "DE":
            search_queries.extend([
                "akku tischleuchte restaurant",
                "kabellose tischlampe bar akku",
                "led tischlampe outdoor kabellos dimmbar",
                "tischleuchte akku gastronomie metall"
            ])
        else:
            search_queries.extend([
                "rechargeable table lamp for restaurant",
                "cordless bar lamp",
                "battery operated table lamp cordless",
                "cordless dining table lamp",
                "mushroom cordless table lamp",
                "crystal cordless table lamp",
                "dimmable cordless bedside table lamp touch",
                "rechargeable table lamp 2 pack"
            ])
    elif any(k in kw_lower for k in ["家居", "nachttisch", "wohnzimmer", "schlafzimmer", "bedside", "bedroom", "nightstand", "living room", "home lamp", "desk lamp", "table lamp", "台灯"]):
        if marketplace.upper() == "DE":
            search_queries.extend([
                "tischlampe wohnzimmer modern",
                "nachttischlampe touch dimmbar",
                "tischleuchte schlafzimmer stoffschirm",
                "led tischlampe kabellos akku dimmbar",
                "vintage tischlampe holz nachttisch"
            ])
        else:
            search_queries.extend([
                "table lamps for living room set of 2",
                "bedside table lamp touch dimmable",
                "modern table lamp for bedroom",
                "nightstand lamp with usb c ports",
                "farmhouse table lamp for living room set of 2",
                "ceramic table lamp for living room",
                "cordless rechargeable table lamp home",
                "touch control bedside lamp with bulb"
            ])
    elif "pillow" in kw_lower or "kissen" in kw_lower or "cushion" in kw_lower or "抱枕" in kw_lower:
        if marketplace.upper() == "DE":
            search_queries = [
                "kissenbezug 45x45 2er set",
                "dekokissen sofa wohnzimmer",
                "kissenhülle samt 45x45",
                "cord kissenbezug 45x45",
                "kissenfüllung 45x45 2er set",
                "boho kissenbezug quasten",
                "outdoor kissen wasserdicht",
                "dekokissen mit füllung couch",
                "kissenbezug 50x50 2er set",
                "lendenkissen 30x50"
            ]
        else:
            search_queries.extend([
                "throw pillows for couch",
                "throw pillow covers 18x18 set of 2",
                "decorative pillows for living room",
                "boho throw pillow covers",
                "outdoor throw pillows waterproof",
                "velvet throw pillow covers 18x18",
                "lumbar throw pillow covers 12x20",
                "couch pillows with inserts"
            ])
    elif any(k in kw_lower for k in ["fabric storage", "storage cube", "storage bin", "cloth storage", "storage box", "布艺收纳", "收纳盒", "储物盒"]) and "christmas" not in kw_lower and "xmas" not in kw_lower:
        search_queries = [
            "fabric storage cubes 11 inch set of 6",
            "fabric storage bins with lids for closet",
            "fabric storage box with lid and handles",
            "foldable fabric storage box closet organizer",
            "linen fabric storage bins decorative",
            "underbed fabric storage containers with lids",
            "large fabric storage box with metal frame",
            "closet organizer bins foldable fabric storage",
            "fabric storage cubes 13x13 inch",
            "fabric drawer organizers for clothes"
        ]
    elif any(k in kw_lower for k in ["christmas storage", "holiday storage", "ornament storage", "tree storage", "圣诞收纳", "wrapping paper storage", "wreath storage"]):
        search_queries = [
            "christmas tree storage bag",
            "christmas ornament storage box",
            "christmas wreath storage bag",
            "gift wrap organizer storage bag",
            "christmas light storage reel box",
            "rolling christmas tree storage bag heavy duty",
            "christmas ornament organizer with dividers",
            "holiday storage container fabric"
        ]
    elif any(k in kw_lower for k in ["ev charger", "ev charging", "wallbox", "type 2 charger", "electric car charger"]):
        search_queries = [
            "ev charger",
            "portable ev charger uk 3 pin",
            "ev charger cable type 2",
            "type 2 to type 2 ev charging cable",
            "ev home charger 7kw type 2",
            "wallbox ev charger 7kw",
            "3 pin to type 2 ev charger",
            "type 2 ev charger cable 10m",
            "ev charger wall mount holder",
            "smart ev charger wifi app 7kw"
        ]
    else:
        search_queries.extend([
            f"best {keyword}",
            f"{keyword} bestseller",
            f"{keyword} set"
        ])

    # 动态构建品类相关性过滤词库
    if any(k in kw_lower for k in ["fabric storage", "storage cube", "storage bin", "cloth storage", "storage box", "布艺收纳", "收纳盒", "储物盒"]) and "christmas" not in kw_lower and "xmas" not in kw_lower:
        filter_terms = ["storage", "box", "bin", "cube", "basket", "organizer", "fabric", "cloth", "linen", "closet", "foldable", "container", "tote", "drawer", "shelf", "cubes", "boxes", "bins"]
    elif any(k in kw_lower for k in ["pillow", "kissen", "cushion", "抱枕"]):
        filter_terms = ["pillow", "cushion", "kissen", "throw", "couch", "sofa", "cover", "lumbar", "case", "insert", "hülle", "bezug", "inlett", "füllung"]
    elif any(k in kw_lower for k in ["christmas storage", "holiday storage", "ornament storage", "tree storage", "圣诞收纳", "wrapping paper storage", "wreath storage"]):
        filter_terms = ["storage", "bag", "box", "organizer", "container", "tote", "tree", "ornament", "wreath", "wrap", "light", "holiday", "christmas"]
    elif any(k in kw_lower for k in ["spiegel", "mirror", "schmink", "makeup", "化妆镜"]):
        filter_terms = ["mirror", "spiegel", "makeup", "vanity", "light", "magnifying", "schmink"]
    elif any(k in kw_lower for k in ["candle", "kerze", "蜡烛", "flameless"]):
        filter_terms = ["candle", "kerze", "flameless", "flicker", "wax", "pillar", "taper", "tealight", "tea light", "votive"]
    elif any(k in kw_lower for k in ["ev charger", "ev charging", "wallbox", "type 2 charger", "electric car charger"]):
        filter_terms = ["ev", "type 2", "type2", "electric vehicle", "car charger", "wallbox", "7kw", "22kw", "3 pin", "3-pin", "charging cable", "iec 62196", "mennekes", "tesla"]
    elif any(k in kw_lower for k in ["lamp", "light", "leuchte", "lantern", "lighting", "台灯", "bar lamp"]):
        filter_terms = ["lamp", "light", "leuchte", "lantern", "lighting", "table", "bar", "desk", "nightlight"]
    else:
        filter_terms = [w.lower() for w in keyword.split() if len(w) > 2]

    async with async_playwright() as p:
        context = await create_stealth_context(p, marketplace=marketplace)
        page = await context.new_page()

        try:
            # 1. 优先设置目标国家/城市本地配送地址（如伦敦/纽约/柏林），避免跨国IP导致价格隐藏与不可配送
            await set_delivery_location(page, marketplace, base_url)

            # 畅销榜优先链路：若为英国站灯具调研，先爬取官方 Best Sellers 细分榜单
            if marketplace.upper() == "UK" and any(k in kw_lower for k in ["lamp", "bar", "table", "light", "台灯"]):
                bestseller_urls = [
                    f"{base_url}/Best-Sellers-Lighting-Indoor-Lighting/zgbs/lighting/10709301",
                    f"{base_url}/Best-Sellers-Lighting-Lamps-Bases-Shades/zgbs/lighting/3764795031",
                    f"{base_url}/Best-Sellers-Lighting-Speciality-Decorative-Lighting/zgbs/lighting/11716791"
                ]
                for bs_url in bestseller_urls:
                    if len(results) >= limit:
                        break
                    logger.info(f"Crawling Official Best Sellers Category: {bs_url}...")
                    try:
                        await page.goto(bs_url, timeout=35000, wait_until="domcontentloaded")
                        await asyncio.sleep(1.5)
                        try:
                            accept_btn = await page.query_selector("#sp-cc-accept, input#sp-cc-accept")
                            if accept_btn: await accept_btn.click()
                        except Exception:
                            pass

                        # 滚动加载全部卡片
                        for _ in range(4):
                            await page.evaluate("window.scrollBy(0, 800);")
                            await asyncio.sleep(0.3)

                        bs_cards = await page.query_selector_all("div#gridItemRoot, div.p13n-grid-content, div[data-asin]:not([data-asin=''])")
                        logger.info(f"Found {len(bs_cards)} items on Best Sellers ranking page.")
                        for bsc in bs_cards:
                            if len(results) >= limit: break
                            item = await parse_search_item(bsc)
                            if item and item["asin"] not in seen_asins:
                                t_low = item["title"].lower()
                                neg_check = any(nk in t_low for nk in ["floor lamp", "ceiling", "strip light", "wall sconce", "bulb only", "light bulb", "under cabinet", "cupboard", "wardrobe", "closet", "puck light", "tea light", "flameless candle", "clip on", "book light", "string lights", "fairy light", "pendant light", "chandelier", "mirror"])
                                pos_check = any(k in t_low for k in ["cordless", "rechargeable", "battery", "bar", "restaurant", "mushroom", "table lamp", "touch", "dining", "portable", "nightlight", "desk lamp"])
                                if pos_check and not neg_check:
                                    seen_asins.add(item["asin"])
                                    if not item.get("bestseller_badge"):
                                        item["bestseller_badge"] = "#1 Official Best Seller"
                                    results.append(item)
                    except Exception as ex:
                        logger.warning(f"Error crawling official best sellers node: {ex}")

            for q_idx, q_kw in enumerate(search_queries):
                if len(results) >= limit:
                    break
                # 强制使用亚马逊官方销量人气排行参数 (&s=exact-aware-popularity-rank)
                search_url = f"{base_url}/s?k={urllib.parse.quote_plus(q_kw)}&s=exact-aware-popularity-rank"
                logger.info(f"[{q_idx+1}/{len(search_queries)}] Querying Best Sellers for '{q_kw}' (Current: {len(results)}/{limit})...")
                try:
                    await page.goto(search_url, timeout=35000, wait_until="domcontentloaded")
                    await asyncio.sleep(1.5)

                    try:
                        accept_btn = await page.query_selector("#sp-cc-accept, input#sp-cc-accept")
                        if accept_btn:
                            await accept_btn.click()
                            await asyncio.sleep(0.8)
                    except Exception:
                        pass

                    title_text = await page.title()
                    if "Robot Check" in title_text or "Captcha" in title_text:
                        logger.warning(f"Detected Robot Check on '{q_kw}', waiting and reloading...")
                        await asyncio.sleep(random.uniform(2.5, 4.0))
                        await page.goto(search_url, timeout=35000, wait_until="domcontentloaded")
                        await asyncio.sleep(2.0)

                    # 模拟自然浏览滚动
                    for _ in range(4):
                        try:
                            await page.evaluate("window.scrollBy(0, 800);")
                            await asyncio.sleep(0.4)
                        except Exception:
                            pass

                    cards = await page.query_selector_all("div[data-component-type='s-search-result'], div[data-asin]:not([data-asin='']), div.s-result-item[data-asin]:not([data-asin=''])")
                    logger.info(f"Found {len(cards)} candidate cards for query '{q_kw}'.")

                    added_for_q = 0
                    for card in cards:
                        if len(results) >= limit:
                            break
                        item = await parse_search_item(card)
                        if item and item["asin"] not in seen_asins:
                            # 严格过滤非相关品类杂项与无图商品
                            t_low = item["title"].lower()
                            if any(k in kw_lower for k in ["pillow", "kissen", "cushion", "抱枕"]):
                                neg_check = any(nk in t_low for nk in ["mattress", "topper", "bed frame", "bettgestell", "matratze", "deckenlampe", "spiegel", "mirror", "vorhang", "curtain", "table runner", "tischläufer", "bettwäsche", "duvet", "kopfkissen", "nackenstützkissen", "nackenkissen", "seitenschläferkissen", "orthopädisches kissen", "orthopädisch", "babykissen", "stillkissen", "hundekissen", "katzenkissen"])
                            elif any(k in kw_lower for k in ["christmas storage", "holiday storage", "ornament storage", "tree storage", "圣诞收纳", "wrapping paper storage", "wreath storage", "收纳"]):
                                neg_check = any(nk in t_low for nk in ["costume", "dress", "sweater", "pajama", "socks", "curtain", "tree skirt only", "real tree only", "live tree", "pillow cover only"])
                            elif any(k in kw_lower for k in ["lamp", "light", "leuchte", "台灯"]):
                                neg_check = any(nk in t_low for nk in ["floor lamp", "ceiling", "strip light", "wall sconce", "bulb only", "light bulb", "under cabinet", "cupboard", "wardrobe", "closet", "puck light", "tea light", "flameless candle", "clip on", "book light", "string lights", "fairy light", "pendant light", "chandelier", "mirror"])
                            elif any(k in kw_lower for k in ["ev charger", "ev charging", "wallbox", "type 2 charger", "electric car charger"]):
                                neg_check = any(nk in t_low for nk in ["iphone", "macbook", "ipad", "samsung", "phone charger", "laptop", "watch", "scooter", "e-bike", "ebike", "hoverboard", "12v battery charger", "cigarette lighter", "usb-c", "usb c", "car jump starter", "solar panel", "toy car"])
                            elif any(k in kw_lower for k in ["spiegel", "mirror", "化妆镜"]):
                                neg_check = any(nk in t_low for nk in ["floor mirror", "full length", "standspiegel groß", "lamp only"])
                            else:
                                neg_check = False

                            pos_check = any(k in t_low for k in filter_terms)
                            if pos_check and not neg_check and item.get("image_url", "").startswith("http"):
                                seen_asins.add(item["asin"])
                                results.append(item)
                                added_for_q += 1

                    logger.info(f"Added {added_for_q} Best Seller items from '{q_kw}'. Total collected: {len(results)}")
                except Exception as ex:
                    logger.warning(f"Error querying '{q_kw}': {ex}")

                await asyncio.sleep(random.uniform(1.0, 1.8))

            logger.info(f"Successfully collected {len(results)} total unique products for the category.")

            # 对排名前 N 的代表性爆款进行详情深度采集
            deep_count = min(fetch_details_count, len(results))
            logger.info(f"Deep scraping top {deep_count} products for specs, variants & reviews...")
            for i in range(deep_count):
                asin = results[i]["asin"]
                logger.info(f"[{i+1}/{deep_count}] Fetching details for {asin}...")
                details = await fetch_product_details(page, base_url, asin)
                # 优先采用详情页实际 BuyBox 成交价 (覆盖秒杀Deal与默认变体)
                if details.get("price", 0) > 0:
                    results[i]["price"] = details["price"]
                results[i].update(details)
                await asyncio.sleep(random.uniform(0.8, 1.5))

            # 针对依然缺失价格的商品，快速回溯访问详情页补全实际 BuyBox 价格
            zero_price_items = [p for p in results if p.get("price", 0.0) <= 0.0]
            if zero_price_items:
                logger.info(f"Backfilling real BuyBox prices for {len(zero_price_items)} items missing price...")
                for zp in zero_price_items:
                    try:
                        url = f"{base_url}/dp/{zp['asin']}"
                        await page.goto(url, timeout=20000, wait_until="domcontentloaded")
                        await asyncio.sleep(0.6)
                        detail_price_el = await page.query_selector("#corePrice_feature_div .a-offscreen, #apex_desktop .a-offscreen, #corePriceDisplay_desktop_feature_div .a-offscreen, #priceblock_ourprice, #priceblock_dealprice, #price_inside_buybox, .swatch-price-container, span.a-price:not([data-a-strike]) .a-offscreen")
                        if detail_price_el:
                            d_price_txt = await detail_price_el.inner_text()
                            d_p = parse_price(d_price_txt)
                            if d_p > 0:
                                zp["price"] = d_p
                                logger.info(f"Backfilled price for {zp['asin']}: {d_p}")
                    except Exception as ex:
                        logger.debug(f"Could not backfill price for {zp['asin']}: {ex}")

        finally:
            await context.browser.close()

    return results

def main():
    parser = argparse.ArgumentParser(description="Amazon Category & Product Scraper")
    parser.add_argument("--marketplace", type=str, default="US", help="Marketplace code (US/DE/UK/FR/JP)")
    parser.add_argument("--keyword", type=str, default="cordless table lamp bar", help="Search keyword")
    parser.add_argument("--limit", type=int, default=50, help="Max products to crawl")
    parser.add_argument("--deep-count", type=int, default=15, help="Number of products to deep scrape")
    parser.add_argument("--output", type=str, default="raw_products.json", help="Output JSON path")
    args = parser.parse_args()

    data = asyncio.run(crawl_amazon(
        marketplace=args.marketplace,
        keyword=args.keyword,
        limit=args.limit,
        fetch_details_count=args.deep_count
    ))

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    logger.info(f"Finished. Saved {len(data)} items to {out_path.resolve()}")

if __name__ == "__main__":
    main()
