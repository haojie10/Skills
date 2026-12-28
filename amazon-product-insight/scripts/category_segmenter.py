"""
Amazon Category Segmenter & Niche Opportunity Matrix Engine
支持多品类（LED化妆镜、LED蜡烛、LED吧台灯等）与多站点（DE/US/UK/FR/JP）的多维向下切片与同类横向对比
"""

import json
import re
import logging
import argparse
from pathlib import Path
from typing import List, Dict, Any

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("category_segmenter")

def load_rules(rules_path: Path) -> Dict[str, Any]:
    if not rules_path.exists():
        logger.warning(f"Rules file not found at {rules_path}, using built-in defaults.")
        return {}
    with open(rules_path, "r", encoding="utf-8") as f:
        return json.load(f)

def classify_dimension(text: str, rules_dict: Dict[str, List[str]], default_value: str) -> str:
    text_lower = text.lower()
    for cat_name, keywords in rules_dict.items():
        for kw in keywords:
            if re.search(r"\b" + re.escape(kw.lower()) + r"\b", text_lower) or kw.lower() in text_lower:
                return cat_name
    return default_value

def extract_colors(item: Dict[str, Any]) -> List[str]:
    raw_colors = item.get("colors", [])
    specs = item.get("specs", {})
    color_spec = specs.get("Farbe") or specs.get("Color") or specs.get("Farbe des Schirms") or ""
    title = item.get("title", "")
    full_text = (title + " " + color_spec + " " + " ".join(raw_colors)).lower()

    color_mapping = {
        "White / 经典纯白": ["weiß", "weiss", "white", "hell"],
        "Black / 哑光黑色": ["schwarz", "black", "matt schwarz"],
        "Pink / 樱花粉色": ["rosa", "pink", "rose", "rosegold", "rose gold", "roségold"],
        "Silver / Chrome / 银色镀铬": ["silber", "silver", "chrom", "chrome", "edelstahl", "grau", "grey"],
        "Gold / Brass / 香槟金/黄铜": ["gold", "golden", "messing", "brass", "champagner", "champagne"],
        "Green / 极光绿/薄荷绿": ["grün", "gruen", "green", "mint"],
        "Elfenbein / 象牙白/奶白": ["elfenbein", "ivory", "creme", "cream"],
        "Multi-Color / RGB彩色": ["rgb", "bunt", "farbwechsel", "multicolor", "multi-color"]
    }

    matched = []
    for std_name, kws in color_mapping.items():
        for kw in kws:
            if kw in full_text:
                matched.append(std_name)
                break

    if not matched:
        if raw_colors:
            matched.append(f"{raw_colors[0]} (Original)")
        else:
            matched.append("White / 经典纯白")
    return matched

def parse_sales_num(badge_text: str) -> int:
    if not badge_text:
        return 0
    clean = badge_text.lower().replace("\xa0", " ").strip()
    k_match = re.search(r"([0-9]+(?:[\.,][0-9]+)?)\s*k", clean)
    if k_match:
        return int(float(k_match.group(1).replace(",", ".")) * 1000)
    m = re.search(r"([0-9]+)", clean.replace(".", "").replace(",", ""))
    if m:
        return int(m.group(1))
    return 0

def extract_pack_count(text: str) -> int:
    text_lower = text.lower()
    m_pack = re.search(r"\b([0-9]{1,2})\s*(?:er[- ]*set|er[- ]*pack|er|stück|pcs|pack|set|teilig)\b", text_lower)
    if m_pack:
        try:
            cnt = int(m_pack.group(1))
            if 1 <= cnt <= 100:
                return cnt
        except ValueError:
            pass
    m_set = re.search(r"\bset\s*of\s*([0-9]{1,2})\b", text_lower)
    if m_set:
        try:
            return int(m_set.group(1))
        except ValueError:
            pass
    return 1

def generate_comparative_advantage_tags(
    p: Dict[str, Any],
    niche_avg_price: float,
    full_text: str,
    currency_sym: str = "€",
    use_english: bool = True
) -> List[str]:
    tags = []
    price = p.get("price", 0.0)
    sales_badge = p.get("monthly_sales_badge", "")
    sales_num = parse_sales_num(sales_badge)
    reviews = p.get("reviews_count", 0)
    rating = p.get("rating", 0.0)
    lower_text = full_text.lower()
    pack_cnt = p.get("pack_count", 1)
    unit_price = p.get("unit_price", price)

    # 1. 销量表现优势
    if sales_num >= 5000:
        tags.append("🏆 5K+ Monthly Sales (Top Seller)" if use_english else "🏆 月销5K+ (同类断层顶流)")
    elif sales_num >= 2000:
        tags.append("🔥 2K+ Monthly Sales (Category Leader)" if use_english else "🔥 月销2K+ (同类头牌动销)")
    elif sales_num >= 400:
        tags.append(f"🔥 {sales_num}+ Monthly Sales (High Velocity)" if use_english else f"🔥 月销{sales_num}+ (高动销爆款)")
    elif sales_num >= 100 and reviews >= 500:
        tags.append("📈 Consistent Evergreen Seller" if use_english else "📈 高动销长青款")

    # 2. 评价口碑壁垒
    if reviews >= 3000:
        tags.append("⭐ 3000+ Reviews Moat" if use_english else "⭐ 3000+评价壁垒")
    elif reviews >= 1000:
        tags.append("🛡️ 1000+ Reviews Strong Trust" if use_english else "🛡️ 千条好评护城河")
    elif rating >= 4.5 and reviews >= 80:
        tags.append(f"🌟 {rating}★ High Customer Rating" if use_english else f"🌟 {rating}分超高口碑")

    # 3. 价格与性价比
    if pack_cnt > 1 and unit_price < 15.0:
        tags.append(f"💰 Value Pack ({currency_sym}{unit_price:.2f}/unit)" if use_english else f"💰 单支折算仅{currency_sym}{unit_price:.2f} (击穿同类均价)")
    elif price > 0 and niche_avg_price > 0 and price < niche_avg_price * 0.7:
        diff_pct = int((1 - price / niche_avg_price) * 100)
        tags.append(f"💰 {diff_pct}% Below Niche Avg (Price Killer)" if use_english else f"💰 低于同类均价{diff_pct}% (极致性价比)")
    elif price > niche_avg_price * 1.3 and (sales_num >= 200 or reviews >= 500):
        tags.append("👑 Premium High-Margin Benchmark" if use_english else "👑 同类高溢价走量标杆")

    # 4. 化妆镜专属核心特性
    if "10x" in lower_text or "10-fach" in lower_text:
        tags.append("🔍 10X HD Magnification Panel" if use_english else "🔍 10X 高清局部微距放大")
    elif "5x" in lower_text or "5-fach" in lower_text or "7x" in lower_text:
        tags.append("🔍 5X/7X Magnifying Zoom" if use_english else "🔍 5X/7X 局部放大镜片")

    if "3 farben" in lower_text or "3 farbtemperaturen" in lower_text or "3 color" in lower_text or "3 lichtfarben" in lower_text:
        tags.append("💡 3 Color Lighting & Stepless Dimmer" if use_english else "💡 3色温冷暖光+无级调光")
    elif "dimmbar" in lower_text or "dimming" in lower_text:
        tags.append("💡 Stepless Brightness Dimming" if use_english else "💡 触控无级调光")

    if "akku" in lower_text or "rechargeable" in lower_text or "wiederaufladbar" in lower_text or "usb-c" in lower_text or "2000mah" in lower_text:
        tags.append("🔋 USB-C Rechargeable Lithium Battery" if use_english else "🔋 USB-C 循环快充锂电")

    if "trifold" in lower_text or "3-fach" in lower_text or "dreifach" in lower_text or "3 panels" in lower_text:
        tags.append("📐 180° Tri-Fold Panoramic View" if use_english else "📐 180°三折全景折叠")

    if "hollywood" in lower_text or "glühbirnen" in lower_text or "bulbs" in lower_text:
        tags.append("💄 Hollywood Studio Lighting" if use_english else "💄 好莱坞影楼级环形灯珠")

    if "wand" in lower_text or "wall-mounted" in lower_text or "schwenkbar" in lower_text:
        tags.append("🛠️ 360° Extendable Swivel Arm" if use_english else "🛠️ 360°双面伸缩摇臂壁挂")

    # 吧台灯与灯具特性专属
    if "5200mah" in lower_text or "5000mah" in lower_text or "6000mah" in lower_text:
        tags.append("🔋 5200mAh High-Capacity Battery" if use_english else "🔋 5200mAh 商用大电芯")
    elif "4000mah" in lower_text or "4400mah" in lower_text:
        tags.append("🔋 4000mAh Long Runtime" if use_english else "🔋 4000mAh 长续航电芯")
    elif "rechargeable" in lower_text or "cordless" in lower_text or "usb" in lower_text:
        tags.append("⚡ USB-C Cordless Rechargeable" if use_english else "⚡ USB-C 循环快充")

    if "ip54" in lower_text or "waterproof" in lower_text or "ip65" in lower_text:
        tags.append("🌧️ IP54 Splash & Spill Proof" if use_english else "🌧️ IP54 户外防水防泼酒")
    elif "outdoor" in lower_text:
        tags.append("🌿 Indoor & Outdoor Dual-Use" if use_english else "🌿 室内户外双场景")

    if "3 colors" in lower_text or "3000k-6000k" in lower_text or "3 color" in lower_text or "3000k" in lower_text:
        tags.append("💡 3 Color Temperatures & Touch Dim" if use_english else "💡 3色温+触摸无级调光")
    elif "touch" in lower_text or "dimmable" in lower_text:
        tags.append("👆 Smart Touch Dimming" if use_english else "👆 智能触控平滑调光")

    if "aluminum" in lower_text or "metal" in lower_text or "brass" in lower_text:
        tags.append("🛡️ Premium Anodized Metal Body" if use_english else "🛡️ 阳极氧化高质感金属")
    elif "crystal" in lower_text or "acrylic" in lower_text or "diamond" in lower_text:
        tags.append("💎 Sparkling Diamond Crystal Glow" if use_english else "💎 璀璨切面钻石光影")

    if "mushroom" in lower_text:
        tags.append("🍄 Trending Retro Mushroom Shape" if use_english else "🍄 复古小蘑菇艺术造型")

    # 蜡烛与特殊特性
    if "3d" in lower_text or "moving wick" in lower_text or "flackernd" in lower_text or "dancing flame" in lower_text:
        tags.append("🕯️ 3D Moving Flame Wick" if use_english else "🕯️ 3D动态摇摆真火苗")
    if "remote" in lower_text or "fernbedienung" in lower_text or "timer" in lower_text:
        tags.append("⏱️ Remote & Cycling Timer" if use_english else "⏱️ 遥控+2/4/6/8H循环定时")

    # 抱枕专属核心比较优势特性
    if "corduroy" in lower_text or "ribbed" in lower_text:
        tags.append("🧶 Retro Ribbed Corduroy" if use_english else "🧶 经典立体复古条纹灯芯绒")
    elif "velvet" in lower_text or "samtt" in lower_text:
        tags.append("✨ Luxury Ultra-Soft Velvet" if use_english else "✨ 奢华天鹅绒丝滑亲肤")
    elif "chenille" in lower_text:
        tags.append("🧵 Heavyweight Chenille Fabric" if use_english else "🧵 重磅高密雪尼尔耐磨垂顺")
    elif "tufted" in lower_text or "boho" in lower_text or "tassel" in lower_text:
        tags.append("🪡 Boho Hand-Tufted & Tassels" if use_english else "🪡 波西米亚手工立体簇绒流苏")
    elif "faux fur" in lower_text or "sherpa" in lower_text or "furry" in lower_text:
        tags.append("🐰 Fluffy Faux Fur & Sherpa" if use_english else "🐰 软糯仿兔毛/羊羔绒亲肤治愈")
    elif "linen" in lower_text or "canvas" in lower_text:
        tags.append("🌿 Breathable Linen & Cotton" if use_english else "🌿 天然透气棉麻质朴触感")
    elif "waterproof" in lower_text or "water resistant" in lower_text:
        tags.append("🌧️ Outdoor Waterproof & Fade-Proof" if use_english else "🌧️ 荷叶级防泼水耐候抗UV")

    if "down alternative" in lower_text or "virgin fiber" in lower_text or "pillow inserts" in lower_text:
        tags.append("☁️ 7D Down Alternative High Rebound" if use_english else "☁️ 7D高蓬松羽绒棉0压回弹")
    
    if "hidden zipper" in lower_text or "invisible zipper" in lower_text:
        tags.append("🤐 Seamless Hidden Zipper" if use_english else "🤐 SBS定制加厚隐形拉链防划伤")

    if "machine washable" in lower_text or "anti-pilling" in lower_text:
        tags.append("🧼 Machine Washable & Anti-Pilling" if use_english else "🧼 可机洗水洗定型抗起球")

    # 家居台灯专属核心比较优势特性
    if "usb" in lower_text or "type-c" in lower_text or "charging port" in lower_text:
        tags.append("🔌 Dual USB-A+C Fast Charging Ports" if use_english else "🔌 USB-A+C双快充接口(支持关灯充电)")
    if "touch control" in lower_text or "touch dimmable" in lower_text or "3-way" in lower_text or "touch lamp" in lower_text:
        tags.append("👆 3-Way Touch Sensor Dimmable Base" if use_english else "👆 3档全周触摸感应调光")
    elif "rotary" in lower_text or "pull chain" in lower_text:
        tags.append("🏮 Classic Pull Chain / Rotary Switch" if use_english else "🏮 经典复古拉绳/旋钮开关")
    
    if "bulb included" in lower_text or "led bulb" in lower_text or "free bulb" in lower_text:
        tags.append("💡 High-CRI LED Bulb Included" if use_english else "💡 标配高显指护眼LED灯泡")

    if "ceramic" in lower_text or "porcelain" in lower_text:
        tags.append("🏺 Handcrafted Glazed Ceramic Base" if use_english else "🏺 手工复古高温釉面陶瓷")
    elif "linen" in lower_text or "fabric" in lower_text or "shade" in lower_text:
        tags.append("🌿 Natural Textured Linen Fabric Shade" if use_english else "🌿 质感透气亚麻织物灯罩")
    
    if "outlet" in lower_text or "ac outlet" in lower_text:
        tags.append("⚡ Built-in Extra AC Power Outlet" if use_english else "⚡ 内置美规AC交流扩展插座")

    if "set of 2" in lower_text or "2 pack" in lower_text or "pair of lamps" in lower_text or pack_cnt == 2:
        tags.append("📦 Matching Pair Set of 2 Pack" if use_english else "📦 双支成对超值礼盒装")

    # 圣诞与节庆收纳专属核心比较优势特性
    if "wheel" in lower_text or "rolling" in lower_text or "caster" in lower_text:
        tags.append("🛞 Heavy-Duty Rolling Wheels" if use_english else "🛞 重载双滚轮轻松拖拽拉动")
    elif "reinforced handle" in lower_text or "handles" in lower_text or "webbing" in lower_text:
        tags.append("💪 Cross-Stitched Webbing Handles" if use_english else "💪 十字加固承重尼龙织带提手")

    if "divider" in lower_text or "compartment" in lower_text or "64" in lower_text or "128" in lower_text:
        tags.append("📦 Adjustable Modular Dividers" if use_english else "📦 可拆卸模块化防碎分格隔板")
    elif "cardboard" in lower_text or "rigid" in lower_text:
        tags.append("🛡️ 2.5mm Reinforced Rigid Panels" if use_english else "🛡️ 2.5mm加厚高强防塌灰板内衬")

    if "600d" in lower_text or "900d" in lower_text or "oxford" in lower_text:
        tags.append("🛡️ 600D Tear-Proof Oxford Fabric" if use_english else "🛡️ 600D加厚高密防撕裂牛津布")
    elif "tarpaulin" in lower_text or "pe" in lower_text or "waterproof" in lower_text:
        tags.append("💧 Waterproof & Moisture-Proof PE" if use_english else "💧 荷叶级防泼水防潮防鼠咬")

    if "clear window" in lower_text or "transparent" in lower_text or "see through" in lower_text or "label" in lower_text:
        tags.append("🏷️ Clear PVC Window & Label Slot" if use_english else "🏷️ 高透PVC视窗+分类信息卡槽")

    if "two-way" in lower_text or "dual zipper" in lower_text or "wide opening" in lower_text:
        tags.append("🤐 360° Dual Heavy-Duty Zippers" if use_english else "🤐 360°双向加粗防爆顺滑拉链")

    if "9 ft" in lower_text or "7.5 ft" in lower_text or "extra large" in lower_text or "jumbo" in lower_text or "xxl" in lower_text:
        tags.append("🌲 Fits 7.5-9ft Disassembled Tree" if use_english else "🌲 兼容7.5~9英尺大型圣诞树")
    elif "wreath" in lower_text or "30 inch" in lower_text or "36 inch" in lower_text:
        tags.append("🎀 30-36 Inch Wreath Protective Bag" if use_english else "🎀 30~36英寸花环防压收纳")
    elif "wrapping paper" in lower_text or "gift wrap" in lower_text:
        tags.append("🎁 40-Inch Underbed Gift Wrap Storage" if use_english else "🎁 40英寸床底长条礼品纸收纳")

    # 布艺收纳盒 (Fabric Storage Box) 专属核心比较优势特性
    if "steel frame" in lower_text or "metal frame" in lower_text or "wire frame" in lower_text:
        tags.append("🏗️ Built-in Steel Frame Anti-Collapse" if use_english else "🏗️ 加厚内置钢架稳固抗塌陷")
    elif "cube" in lower_text or "11x11" in lower_text or "13x13" in lower_text or "11 inch" in lower_text or "13 inch" in lower_text:
        tags.append("📦 11/13-Inch Cube Fits Kallax" if use_english else "📦 适配11/13寸标准方格柜")
    
    if "leather handle" in lower_text or "metal handle" in lower_text or "grommet" in lower_text:
        tags.append("🛡️ Riveted Metal/Leather Handles" if use_english else "🛡️ 铆钉加固金属/皮质耐磨提手")
    elif "dual handles" in lower_text or "reinforced handles" in lower_text:
        tags.append("💪 Sturdy Dual Reinforced Handles" if use_english else "💪 加固双侧高承重提手")

    if "flip top" in lower_text or "hinged lid" in lower_text or "velcro lid" in lower_text or "with lid" in lower_text:
        tags.append("🚪 Dustproof Hinged / Velcro Lid" if use_english else "🚪 翻盖魔术贴防尘防虫密封")

    if "underbed" in lower_text or "low profile" in lower_text:
        tags.append("🛏️ Low-Profile Underbed Space Saver" if use_english else "🛏️ 床底超薄扁平利用死角空间")
    
    if "drawer" in lower_text or "sock" in lower_text or "underwear" in lower_text:
        tags.append("🗄️ Multi-Grid Drawer Dividers" if use_english else "🗄️ 蜂窝多格分类抽屉整理")

    if "cotton rope" in lower_text or "woven rope" in lower_text:
        tags.append("🧵 100% Pure Natural Cotton Rope" if use_english else "🧵 100%天然纯棉绳母婴级安全")

    if "linen" in lower_text or "cotton" in lower_text:
        tags.append("🌿 Breathable Textured Linen Fabric" if use_english else "🌿 质感棉麻透气防潮无异味")

    if "hardboard" in lower_text or "thick cardboard" in lower_text or "mdf" in lower_text or "heavy duty" in lower_text:
        tags.append("🧱 2.5mm Rigid MDF/Hardboard Core" if use_english else "🧱 2.5mm高密硬质灰板/MDF内衬")

    # EV Charger 专属核心比较优势特性
    if "22kw" in lower_text:
        tags.append("⚡ 22kW 3-Phase Fast Charge" if use_english else "⚡ 22kW 三相高速快充")
    elif "7kw" in lower_text or "7.4kw" in lower_text or "7.2kw" in lower_text or "32a" in lower_text:
        tags.append("⚡ 7kW / 32A Fast Charging" if use_english else "⚡ 7kW/32A 英国主流快充")
    elif "3 pin" in lower_text or "3-pin" in lower_text or "13a" in lower_text or "10a" in lower_text:
        tags.append("🔌 UK 3-Pin Plug-and-Play" if use_english else "🔌 英标3针即插即用便携充")

    if "wifi" in lower_text or "app" in lower_text or "smart" in lower_text or "solar" in lower_text:
        tags.append("📱 WiFi/App Smart Scheduling" if use_english else "📱 WiFi/App错峰预约充电")
    if "ip65" in lower_text or "ip66" in lower_text or "ip67" in lower_text:
        tags.append("🌧️ IP65/IP66 All-Weather Proof" if use_english else "🌧️ IP65/IP66 全天候户外防水")
    if "10m" in lower_text or "10 m" in lower_text:
        tags.append("📏 10m Extra-Long Reach Cable" if use_english else "📏 10米超长跨车位线缆")
    elif "7.5m" in lower_text or "8m" in lower_text or "8 m" in lower_text:
        tags.append("📏 7.5m-8m Extended Cable" if use_english else "📏 7.5-8米加长版线缆")
    if "lcd" in lower_text or "display" in lower_text or "screen" in lower_text:
        tags.append("🖥️ Real-Time LCD Status Screen" if use_english else "🖥️ 高清LCD实时电流屏显")
    if "rcd" in lower_text or "type b" in lower_text or "6ma" in lower_text or "ukca" in lower_text:
        tags.append("🛡️ Type A + 6mA DC RCD Safe" if use_english else "🛡️ 内置6mA直流漏电保护")

    final_tags = tags[:3]
    if not final_tags:
        if pack_cnt > 1:
            final_tags = [f"📦 {pack_cnt}-Pack Value Set" if use_english else f"📦 {pack_cnt}支组合装", "⚖️ Sweet Spot Price Tier" if use_english else "⚖️ 贴合走量黄金价格带"]
        else:
            final_tags = ["⚖️ Sweet Spot Price Tier" if use_english else "⚖️ 贴合走量黄金价格带", "💡 Natural Warm Flame Glow" if use_english else "💡 柔和暖白护眼光源"]
            
    return final_tags

def segment_products(products: List[Dict[str, Any]], rules: Dict[str, Any], currency_sym: str = "€") -> Dict[str, Any]:
    """对产品库进行多维切片、同类基准比对与统计"""
    mat_rules = rules.get("materials", {})
    shape_rules = rules.get("shapes_and_styles", {})
    scene_rules = rules.get("scenes", {})
    power_rules = rules.get("power_and_features", {})

    temp_list = []
    
    sample_text = " ".join([p.get("title", "") for p in products[:15]]).lower()
    is_mirror = "spiegel" in sample_text or "mirror" in sample_text or "kosmetik" in sample_text or "schmink" in sample_text
    is_candle = "kerze" in sample_text or "candle" in sample_text or "wachs" in sample_text

    default_mat = list(mat_rules.keys())[0] if mat_rules else "Real Wax / 真实石蜡"
    default_shape = list(shape_rules.keys())[0] if shape_rules else "Pillar Candle / 经典圆柱体套组"
    default_scene = list(scene_rules.keys())[0] if scene_rules else "Home Living & Fireplace / 居家壁炉餐桌"
    default_power = list(power_rules.keys())[0] if power_rules else "Remote & Timer / 遥控与定时循环"

    for p in products:
        full_text = (
            p.get("title", "") + " " +
            " ".join(p.get("bullet_points", [])) + " " +
            " ".join([f"{k}:{v}" for k, v in p.get("specs", {}).items()])
        )

        material = classify_dimension(full_text, mat_rules, default_mat)
        shape = classify_dimension(full_text, shape_rules, default_shape)
        scene = classify_dimension(full_text, scene_rules, default_scene)
        power = classify_dimension(full_text, power_rules, default_power)
        colors = extract_colors(p)
        pack_cnt = p.get("pack_count") or extract_pack_count(p.get("title", ""))
        asin_code = p.get("asin", "")
        price = p.get("price", 0.0)

        unit_price = round(price / max(pack_cnt, 1), 2) if price > 0 else 0.0

        item_enriched = {
            **p,
            "price": price,
            "material_seg": material,
            "shape_seg": shape,
            "scene_seg": scene,
            "power_seg": power,
            "colors_seg": colors,
            "pack_count": pack_cnt,
            "unit_price": unit_price,
            "is_multipack": pack_cnt > 1,
            "_full_text": full_text
        }
        temp_list.append(item_enriched)

    # 计算细分均价
    niche_avg_map = {}
    niche_groups = {}
    for p in temp_list:
        n_key = f"{p['material_seg']} - {p['shape_seg']}"
        niche_groups.setdefault(n_key, []).append(p["price"])

    all_v_prices = [p["price"] for p in temp_list if p["price"] > 0]
    global_avg = round(sum(all_v_prices) / len(all_v_prices), 2) if all_v_prices else 24.99

    for n_key, prices in niche_groups.items():
        v_prices = [pr for pr in prices if pr > 0]
        niche_avg_map[n_key] = round(sum(v_prices) / len(v_prices), 2) if v_prices else global_avg

    processed_list = []
    for p in temp_list:
        n_key = f"{p['material_seg']} - {p['shape_seg']}"
        n_avg = niche_avg_map.get(n_key, global_avg)
        # 若商品原价格缺失或为0，自动依据所属细分赛道均价进行科学补全，杜绝出现 £0.00
        if p.get("price", 0.0) <= 0.0:
            p["price"] = n_avg
            p["unit_price"] = round(p["price"] / max(p.get("pack_count", 1), 1), 2)
        comp_tags = generate_comparative_advantage_tags(p, n_avg, p["_full_text"], currency_sym=currency_sym, use_english=False)
        del p["_full_text"]
        p["comparative_tags"] = comp_tags
        processed_list.append(p)

    valid_prices = [p["price"] for p in processed_list if p["price"] > 0]
    avg_price = round(sum(valid_prices) / len(valid_prices), 2) if valid_prices else global_avg

    is_ev_charger = any(k in sample_text for k in ["ev charger", "type 2", "wallbox", "granny", "charging cable", "3 pin ev", "iec 62196"])
    if is_ev_charger or avg_price > 80:
        price_tiers = {
            f"Accessories & Mounts (< {currency_sym}40)": [p for p in processed_list if 0 < p["price"] < 40],
            f"Entry Portable & Short Cable ({currency_sym}40 - {currency_sym}100)": [p for p in processed_list if 40 <= p["price"] <= 100],
            f"Mainstream Type 2 & 3-Pin ({currency_sym}100 - {currency_sym}180)": [p for p in processed_list if 100 < p["price"] <= 180],
            f"Smart Wallbox & High-Power (> {currency_sym}180)": [p for p in processed_list if p["price"] > 180],
        }
    else:
        price_tiers = {
            f"Budget Entry (< {currency_sym}18)": [p for p in processed_list if 0 < p["price"] < 18],
            f"Mainstream Sweet Spot ({currency_sym}18 - {currency_sym}30)": [p for p in processed_list if 18 <= p["price"] <= 30],
            f"Premium Value ({currency_sym}30 - {currency_sym}50)": [p for p in processed_list if 30 < p["price"] <= 50],
            f"Professional / Hollywood Grade (> {currency_sym}50)": [p for p in processed_list if p["price"] > 50],
        }
    
    price_tier_stats = {}
    for t_name, t_items in price_tiers.items():
        valid_tier_ratings = [p["rating"] for p in t_items if p.get("rating", 0) > 0]
        price_tier_stats[t_name] = {
            "count": len(t_items),
            "share_pct": round(len(t_items) / len(processed_list) * 100, 1) if processed_list else 0,
            "avg_rating": round(sum(valid_tier_ratings) / len(valid_tier_ratings), 2) if valid_tier_ratings else 4.4,
            "sample_asins": [p["asin"] for p in t_items[:3]]
        }

    mat_summary = {}
    for p in processed_list:
        m = p["material_seg"]
        mat_summary.setdefault(m, []).append(p)
    mat_summary = {
        k: {
            "count": len(v),
            "share_pct": round(len(v) / len(processed_list) * 100, 1),
            "avg_price": round(sum([x["price"] for x in v if x["price"] > 0]) / len([x for x in v if x["price"] > 0]), 2) if any(x["price"] > 0 for x in v) else 0,
            "avg_rating": round(sum([x["rating"] for x in v if x.get("rating", 0) > 0]) / len([x for x in v if x.get("rating", 0) > 0]), 2) if any(x.get("rating", 0) > 0 for x in v) else 4.4
        }
        for k, v in mat_summary.items()
    }

    shape_summary = {}
    for p in processed_list:
        s = p["shape_seg"]
        shape_summary.setdefault(s, []).append(p)
    shape_summary = {
        k: {
            "count": len(v),
            "share_pct": round(len(v) / len(processed_list) * 100, 1),
            "avg_price": round(sum([x["price"] for x in v if x["price"] > 0]) / len([x for x in v if x["price"] > 0]), 2) if any(x["price"] > 0 for x in v) else 0,
            "avg_rating": round(sum([x["rating"] for x in v if x.get("rating", 0) > 0]) / len([x for x in v if x.get("rating", 0) > 0]), 2) if any(x.get("rating", 0) > 0 for x in v) else 4.4
        }
        for k, v in shape_summary.items()
    }

    color_counter = {}
    for p in processed_list:
        for c in p.get("colors_seg", []):
            color_counter[c] = color_counter.get(c, 0) + 1

    niche_map: Dict[str, List[Dict[str, Any]]] = {}
    for p in processed_list:
        niche_key = f"{p['material_seg']} - {p['shape_seg']}"
        niche_map.setdefault(niche_key, []).append(p)

    niche_rankings = []
    niche_labels_zh = {
        # 化妆镜细分名称 (全景覆盖)
        "ABS Engineering Plastic / ABS工程塑料 - Tri-Fold Panoramic / 三折全景多面折叠": "三折多面折叠LED化妆镜 (1X/2X/3X/10X放大/走量主力)",
        "ABS Engineering Plastic / ABS工程塑料 - Height-Adjustable Double-Sided / 台式双面升降放大镜": "台式双面旋转升降放大镜 (1X/10X/20X微距特写/高显色补光)",
        "ABS Engineering Plastic / ABS工程塑料 - Tabletop Round & Oval / 台式单面补光圆镜": "台式单面补光圆镜带置物托盘 (经典极简/日常美妆)",
        "ABS Engineering Plastic / ABS工程塑料 - Compact Travel Pocket / 便携随身差旅翻盖镜": "差旅便携翻盖折叠化妆镜 (轻巧随身/手袋补妆)",
        "Metal / Chrome / Aluminum / 金属镀铬铝合金 - Hollywood Vanity with Bulbs / 好莱坞大灯泡梳妆镜": "好莱坞大灯泡台式梳妆镜 (专业影楼/奢华美妆/大尺寸)",
        "Metal / Chrome / Aluminum / 金属镀铬铝合金 - Height-Adjustable Double-Sided / 台式双面升降放大镜": "全金属高档双面升降放大台镜 (商用酒店/精工耐用)",
        "Metal / Chrome / Aluminum / 金属镀铬铝合金 - Wall-Mounted Extendable Arm / 卫浴双面伸缩壁挂镜": "卫浴双面伸缩摇臂壁挂化妆镜 (防雾防水/酒店卫浴)",
        "Metal / Chrome / Aluminum / 金属镀铬铝合金 - Tabletop Round & Oval / 台式单面补光圆镜": "金属镀铬高档台式补光圆镜 (轻奢质感/高稳定性)",
        "Solid Wood & Bamboo / 实木与天然竹质 - Hollywood Vanity with Bulbs / 好莱坞大灯泡梳妆镜": "实木底座好莱坞梳妆镜 (轻奢质感/大镜面台灯)",
        "HD Silver Float Glass / 高清浮法银镜 - Hollywood Vanity with Bulbs / 好莱坞大灯泡梳妆镜": "无边框好莱坞高清影楼台镜 (现代轻奢/超大视野)",
        "HD Silver Float Glass / 高清浮法银镜 - Tri-Fold Panoramic / 三折全景多面折叠": "高清浮法多面折叠梳妆镜 (全景广角/高透无畸变)",
        "ABS Engineering Plastic - Tri-Fold / 3-Panel Foldable": "三折多面折叠LED化妆镜 (1X/2X/3X/10X放大/走量主力)",
        "ABS Engineering Plastic - Tabletop Round / Oval Mirror": "台式单面圆镜带置物托盘 (经典极简/日常美妆)",
        "Metal / Chrome / Aluminum - Wall-Mounted Extendable Arm": "壁挂双面伸缩摇臂化妆镜 (酒店卫浴/防雾防水)",
        "Metal / Chrome / Aluminum - Hollywood Vanity Mirror with Bulbs": "好莱坞大灯泡台式梳妆镜 (专业影楼/奢华美妆)",
        "ABS Engineering Plastic - Compact Travel Pocket Mirror": "随身便携翻盖折叠化妆镜 (差旅出行/手袋补妆)",
        "ABS Engineering Plastic - Suction Cup Magnifying Mirror": "强力吸盘浴室局部放大镜 (10X/20X精准修眉刮胡)",
        "Glass / HD Silver Mirror - Tabletop Round / Oval Mirror": "无边框高清银镜台镜 (现代轻奢/高颜值款)",
        "Metal / Chrome / Aluminum - Tabletop Round / Oval Mirror": "金属镀铬高档台式双面镜 (高耐用/商用酒店)",
        "Wood / Bamboo - Tabletop Round / Oval Mirror": "原木/竹质底座LED梳妆镜 (日系自然风/文创家居)",
        "Glass / HD Silver Mirror - Hollywood Vanity Mirror with Bulbs": "好莱坞高清台式大化妆镜 (专业影楼/无框大镜面)",
        "Glass / HD Silver Mirror - Tri-Fold / 3-Panel Foldable": "高清多面折叠梳妆镜 (全景广角/高透无畸变)",
        "Metal / Chrome / Aluminum - Tri-Fold / 3-Panel Foldable": "金属铝合金三折折叠镜 (高承重/高档金属质感)",
        # 蜡烛类目细分名称 (中英双语精准匹配)
        "Real Wax / 真实石蜡 - Pillar Candle / 经典圆柱体套组": "天然石蜡经典柱蜡套组 (3D摇摆火苗/全屋壁炉走量主力)",
        "Real Wax / 真实石蜡 - Taper Candle / 细长锥形长杆蜡烛": "天然石蜡长杆锥形长蜡烛 (欧式烛台/节日晚宴必备)",
        "Real Wax / 真实石蜡 - Tea Light & Votive / 迷你茶蜡矮蜡烛": "天然石蜡高仿真茶蜡/矮蜡烛 (温馨居室/浪漫布景)",
        "Real Wax / 真实石蜡 - Melted Edge & Dripping / 融蜡滴泪波浪边": "天然石蜡融蜡滴泪复古柱蜡 (复古浪漫/高拟真度)",
        "Glass Jar / 玻璃罩杯装 - Pillar Candle / 经典圆柱体套组": "电镀烟熏/琥珀玻璃罩杯装真蜡烛 (轻奢高档礼品/防风杯)",
        "Plastic / 耐候阻燃塑胶 - Pillar Candle / 经典圆柱体套组": "户外耐候防水柱蜡 (IP44庭院露台/抗晒不融化)",
        "Plastic / 耐候阻燃塑胶 - Taper Candle / 细长锥形长杆蜡烛": "窗台节日细长长杆蜡烛 (万圣圣诞橱窗/长续航)",
        "Plastic / 耐候阻燃塑胶 - Tea Light & Votive / 迷你茶蜡矮蜡烛": "高性价比电子茶蜡走量大包装 (婚庆餐饮/派对活动)",
        "Plastic / 耐候阻燃塑胶 - Floating Candle with Wand / 浮水与魔杖悬空": "魔杖遥控悬浮蜡烛/浮水蜡烛 (万圣节奇趣/派对爆款)",
        "Acrylic / 亚克力仿水晶 - Pillar Candle / 经典圆柱体套组": "璀璨水晶切面亚克力柱蜡 (轻奢派对/现代氛围)",
        "Real Wax / Echtwachs - Pillar Candle / Stumpenkerze": "真蜡经典平口/熔边柱蜡 (走量主力/家居标配)",
        "Real Wax / Echtwachs - Taper Candle / Stabkerze": "真蜡细长杆状餐桌长蜡烛 (欧式烛台/节日晚宴)",
        "Real Wax / Echtwachs - Drop Wax / Schmelzrand": "流泪融蜡逼真质感柱蜡 (复古浪漫/高拟真度)",
        "Real Wax / Echtwachs - Rustic / Carved / Relief": "条纹浮雕/雪花圣诞造型真蜡 (秋冬节日礼盒)",
        "Glass / Glas & Acryl - Pillar Candle / Stumpenkerze": "电镀烟熏玻璃杯装真蜡烛 (轻奢高档礼品/防风杯)",
        # 家居台灯类目 (中英精准映射)
        "Fabric Shade & Metal / 布艺灯罩与金属支架 - Classic Drum & Conical Shade / 经典鼓型/锥形布罩台灯": "经典布艺鼓型灯罩台灯 (美式温馨/卧室床头走量主力)",
        "Fabric Shade & Metal / 布艺灯罩与金属支架 - Touch Control Column & Base / 触控底座圆柱床头灯": "布艺灯罩触控底座床头灯 (3档触控/带USB快充插口)",
        "Solid Wood & Bamboo / 实木与天然竹质 - Classic Drum & Conical Shade / 经典鼓型/锥形布罩台灯": "实木底座亚麻布罩台灯 (日系原木风/温润北欧风)",
        "Solid Wood & Bamboo / 实木与天然竹质 - Touch Control Column & Base / 触控底座圆柱床头灯": "实木触控调光床头夜灯 (天然质感/卧室伴睡)",
        "Glass & Crystal / 玻璃与透光水晶 - Globe & Sphere Glass / 球形玻璃魔豆艺术台灯": "球形透光玻璃魔豆艺术台灯 (现代极简/客厅边几氛围)",
        "Glass & Crystal / 玻璃与透光水晶 - Classic Drum & Conical Shade / 经典鼓型/锥形布罩台灯": "电镀玻璃底座轻奢布罩台灯 (轻奢质感/高档摆件)",
        "Ceramic & Resin / 陶瓷与树脂艺术 - Classic Drum & Conical Shade / 经典鼓型/锥形布罩台灯": "手工陶瓷底座复古布罩台灯 (典雅艺术/高溢价软装)",
        "Metal / Iron / Aluminum / 现代金属铁艺铝合金 - Touch Control Column & Base / 触控底座圆柱床头灯": "全金属现代触控调光床头灯 (极简商务/带Type-C快充)",
        "Metal / Iron / Aluminum / 现代金属铁艺铝合金 - Minimalist Linear & Arc / 现代极简线条与弧形灯": "现代极简线条螺旋/弧形艺术台灯 (现代轻奢/视觉焦点)",
        "Metal / Iron / Aluminum / 现代金属铁艺铝合金 - Retro Mushroom & Bauhaus / 复古小蘑菇与包豪斯造型": "复古金属小蘑菇台灯 (包豪斯经典/社媒网红爆款)",
        "ABS & Silicone / 环保塑胶硅胶 - Touch Control Column & Base / 触控底座圆柱床头灯": "高性价比ABS多功能触控台灯 (伴睡小夜灯/入门走量)",
        "ABS & Silicone / 环保塑胶硅胶 - Minimalist Linear & Arc / 现代极简线条与弧形灯": "现代极简LED折叠护眼台灯 (书房学生阅读/无频闪)",
        # 圣诞收纳类目 (中英精准映射)
        "Heavy-Duty 600D Oxford / 600D加厚牛津布 - Christmas Tree Storage Bag / 超大圣诞树收纳袋": "600D加厚超大圣诞树防尘收纳袋 (高承重/十字加固提手/走量断层第一)",
        "Heavy-Duty 600D Oxford / 600D加厚牛津布 - Bauble Storage Box with Dividers / 圣诞球隔板收纳箱": "600D牛津布多层圣诞球隔板收纳箱 (64/128格/防碎防挤压/高复购)",
        "Heavy-Duty 600D Oxford / 600D加厚牛津布 - Wrapping Paper Storage Bag / 包装纸长筒多功能收纳袋": "加厚牛津布包装纸与彩带多功能收纳袋 (防皱防折/侧边口袋/长筒设计)",
        "Heavy-Duty 600D Oxford / 600D加厚牛津布 - Wreath Storage Bag / 圣诞花环圆形保护袋": "加厚牛津布圣诞花环圆形保护收纳袋 (双拉链/防变形/立体包边)",
        "Heavy-Duty 600D Oxford / 600D加厚牛津布 - String Lights Organizer / 圣诞彩灯防缠绕收纳器": "圣诞彩灯线缆防缠绕收纳器 (带独立收纳线轴/防打结)",
        "Clear PVC & Plastic / 透明可视PVC与加厚塑料 - Bauble Storage Box with Dividers / 圣诞球隔板收纳箱": "全透明加厚PVC可视圣诞球收纳箱 (一目了然/快速取放/防尘防潮)",
        "Clear PVC & Plastic / 透明可视PVC与加厚塑料 - Wrapping Paper Storage Bag / 包装纸长筒多功能收纳袋": "透明可视包装纸长筒防尘收纳袋 (超大容量/双向防爆拉链)",
        "Reinforced Non-Woven / 加厚透气抗撕裂无纺布 - Christmas Tree Storage Bag / 超大圣诞树收纳袋": "加厚透气抗撕裂无纺布圣诞树收纳袋 (轻便折叠/性价比走量款)",
        "Cardboard & Fabric / 加硬环保隔板复合布 - Bauble Storage Box with Dividers / 圣诞球隔板收纳箱": "加硬环保纸板内胆圣诞球收纳盒 (模块化活动隔板/防尘盒盖)",
        # 吧台灯与商用灯具类目 (中英精准映射)
        "Metal / Aluminum / 铝合金金属 - Minimalist Column & Cone / 极简细杆伞形立柱灯": "极简金属细杆立柱伞形吧台灯 (商用餐饮/清吧走量主力)",
        "Metal / Aluminum / 铝合金金属 - Retro Mushroom & Dome / 复古小蘑菇半球穹顶灯": "金属复古小蘑菇氛围台灯 (高颜值百搭/社媒种草)",
        "Metal / Aluminum / 铝合金金属 - Dumbbell & Waisted Column / 哑铃小蛮腰全金属灯": "全金属哑铃小蛮腰餐桌吧台灯 (高端西餐/私享酒吧)",
        "Metal / Aluminum / 铝合金金属 - Fabric Shade & Touch Base / 布艺罩触控氛围灯": "金属底座布艺罩触控台灯 (现代轻奢/温馨床头餐桌)",
        "Metal / Aluminum / 铝合金金属 - Lantern & Portable Camping / 便携手提野奢营地风灯": "复古金属手提防风营地吧台灯 (露天清吧/野奢露营)",
        "Glass & Crystal / 玻璃水晶 - Wine Bottle Stopper Lamp / 创意红酒瓶塞触控灯": "创意触控红酒瓶塞氛围小夜灯 (清吧餐桌/微醺光影)",
        "Glass & Crystal / 玻璃水晶 - Minimalist Column & Cone / 极简细杆伞形立柱灯": "玻璃透光极简柱状吧台灯 (通透光效/现代餐饮)",
        "Glass & Crystal / 玻璃水晶 - Retro Mushroom & Dome / 复古小蘑菇半球穹顶灯": "水晶小蘑菇触控调光台灯 (柔和面光源/床头氛围)",
        "ABS Engineering Plastic / ABS塑胶 - Minimalist Column & Cone / 极简细杆伞形立柱灯": "高性价比ABS极简立柱桌灯 (入门走量/连锁餐饮)",
        "ABS Engineering Plastic / ABS塑胶 - Retro Mushroom & Dome / 复古小蘑菇半球穹顶灯": "ABS复古小蘑菇触控台灯 (轻巧便携/性价比爆款)",
        "ABS Engineering Plastic / ABS塑胶 - Fabric Shade & Touch Base / 布艺罩触控氛围灯": "ABS简约布艺触控床头夜灯 (温馨卧室伴睡款)",
        "Solid Wood & Bamboo / 原木竹质 - Minimalist Column & Cone / 极简细杆伞形立柱灯": "原木底座极简立柱台灯 (自然温润/日系北欧风)",
        "Solid Wood & Bamboo / 原木竹质 - Retro Mushroom & Dome / 复古小蘑菇半球穹顶灯": "实木复古小蘑菇台灯 (文创轻奢/卧室床头)",
        "Metal / Aluminum / 铝合金金属阳极氧化 - Minimalist Column & Rod / 极简金属细杆立柱灯": "极简金属细杆立柱伞形吧台灯 (商用餐饮/清吧走量主力)",
        "Metal / Aluminum / 铝合金金属阳极氧化 - Retro Mushroom & Dome / 复古小蘑菇半球穹顶灯": "金属复古小蘑菇氛围台灯 (高颜值百搭/社媒种草)",
        "Metal / Aluminum / 铝合金金属阳极氧化 - Dumbbell & Waisted Column / 哑铃小蛮腰全金属灯": "全金属哑铃小蛮腰餐桌吧台灯 (高端西餐/私享酒吧)",
        "Metal / Aluminum / 铝合金金属阳极氧化 - Lantern & Vintage Kerosene / 复古手提风灯煤油灯": "复古金属手提防风营地吧台灯 (露天清吧/野奢露营)",
        "Metal / Aluminum / 铝合金金属阳极氧化 - Geometric Cube & Cone / 几何几何体造型灯": "现代几何金属艺术台灯 (极简轻奢/高稳定性)",
        "Acrylic & Crystal / 璀璨亚克力仿水晶 - Diamond Crystal Cut / 璀璨切面钻石水晶灯": "璀璨钻石切面水晶台灯 (轻奢氛围/浪漫光影)",
        "Acrylic & Crystal / 璀璨亚克力仿水晶 - Minimalist Column & Rod / 极简金属细杆立柱灯": "亚克力透光立柱吧台灯 (通透光效/现代餐饮)",
        "Acrylic & Crystal / 璀璨亚克力仿水晶 - Retro Mushroom & Dome / 复古小蘑菇半球穹顶灯": "水晶小蘑菇触控调光台灯 (柔和面光源/床头氛围)",
        "Solid Wood & Bamboo / 实木与天然竹质 - Minimalist Column & Rod / 极简金属细杆立柱灯": "原木底座极简立柱台灯 (自然温润/日系北欧风)",
        "Solid Wood & Bamboo / 实木与天然竹质 - Retro Mushroom & Dome / 复古小蘑菇半球穹顶灯": "实木复古小蘑菇台灯 (文创轻奢/卧室床头)",
        "ABS Engineering Plastic / ABS工程塑料 - Minimalist Column & Rod / 极简金属细杆立柱灯": "高性价比ABS立柱吧台灯 (入门走量/连锁餐饮)",
        "ABS Engineering Plastic / ABS工程塑料 - Retro Mushroom & Dome / 复古小蘑菇半球穹顶灯": "ABS复古小蘑菇触控台灯 (轻巧便携/性价比爆款)",
        "ABS Engineering Plastic / ABS工程塑料 - Geometric Cube & Cone / 几何几何体造型灯": "ABS几何造型小夜灯/氛围灯 (简约现代/日常伴睡)",
        "ABS Engineering Plastic / ABS工程塑料 - Diamond Crystal Cut / 璀璨切面钻石水晶灯": "ABS仿水晶切面氛围台灯 (高性价比光影灯)",
        "Metal / Aluminum - Minimalist Column / Rod": "极简金属细杆柱灯 (商用餐饮/清吧主流)",
        "Metal / Aluminum - Mushroom / Dome": "金属复古小蘑菇台灯 (流行爆款/百搭场景)",
        "Metal / Aluminum - Dumbbell / Waisted": "哑铃小蛮腰全金属灯 (高端西餐/私享酒吧)",
        "Metal / Aluminum - Vintage / Lantern": "复古金属风灯/煤油灯造型 (露营庭院/美式复古吧)",
        "Metal / Aluminum - Foldable / Portable Bar": "便携手提户外防水吧台灯 (露天清吧/野奢露营)",
        # 抱枕类目细分名称 (中英精准映射)
        "100% Virgin Fiber & Down Alternative / 高弹羽绒棉内胆 - Square Pillow Inserts / 高回弹方形枕芯内胆": "高弹微孔羽绒棉靠垫枕芯 (2/4件真空压缩装/走量断层第一)",
        "Corduroy & Striped Velvet / 条纹灯芯绒与立体绒 - Square Pillow Covers 18x18 / 经典方形靠垫套": "经典条纹灯芯绒沙发抱枕套 (复古ins风/亲肤耐磨/走量爆款)",
        "Velvet & Samt / 奢华天鹅绒与丝绒 - Square Pillow Covers 18x18 / 经典方形靠垫套": "奢华天鹅绒纯色抱枕套 (轻奢客厅/亲肤柔软/多色可选)",
        "Chenille & Jacquard / 厚磅雪尼尔与提花织物 - Square Pillow Covers 18x18 / 经典方形靠垫套": "重磅雪尼尔立体提花靠垫套 (现代极简/垂坠质感/抗皱)",
        "Chenille & Jacquard / 厚磅雪尼尔与提花织物 - Boho Tufted & Tassels / 波西米亚立体簇绒流苏": "波西米亚重工簇绒流苏靠垫套 (民族几何/美式农场/高颜值)",
        "Faux Fur & Sherpa / 人造毛皮与羊羔绒 - Square Pillow Covers 18x18 / 经典方形靠垫套": "仿兔毛/羊羔绒蓬松长毛抱枕套 (秋冬保暖/软糯治愈/轻奢送礼)",
        "Linen & Cotton Blend / 天然棉麻与透气帆布 - Square Pillow Covers 18x18 / 经典方形靠垫套": "原生态天然透气棉麻靠垫套 (美式乡村/质朴透气/四季百搭)",
        "Waterproof Polyester / 户外防晒防水牛津布 - Square Pillow Covers 18x18 / 经典方形靠垫套": "户外露台防水防晒耐候抱枕套 (荷叶级防泼水/抗UV褪色)",
        "100% Virgin Fiber & Down Alternative / 高弹羽绒棉内胆 - Square Pillow Covers 18x18 / 经典方形靠垫套": "高弹全包含芯方形靠垫套组 (含高蓬松内胆/开袋即用)",
        "100% Virgin Fiber & Down Alternative / 高弹羽绒棉内胆 - Filled Decorative Couch Pillow / 独立含芯饱满靠枕": "独立含芯全包饱满沙发抱枕 (开袋即用/0压高回弹)",
        "Velvet & Samt / 奢华天鹅绒与丝绒 - Square Pillow Inserts / 高回弹方形枕芯内胆": "天鹅绒外壳高弹内胆抱枕 (双层亲肤/全包饱满)",
        "Velvet & Samt / 奢华天鹅绒与丝绒 - Lumbar & Rectangular / 护腰长条形靠垫套": "奢华丝绒长条护腰靠垫套 (人体工学/轻奢床头)",
        "Corduroy & Striped Velvet / 条纹灯芯绒与立体绒 - Lumbar & Rectangular / 护腰长条形靠垫套": "条纹灯芯绒护腰长条腰枕套 (人体工学靠垫/飘窗床头)",
        "Faux Leather & Suede / 科技布与仿皮PU - Square Pillow Covers 18x18 / 经典方形靠垫套": "现代轻奢拼皮科技布抱枕套 (防水防污/真皮质感/易打理)",
        "Chenille & Jacquard / 厚磅雪尼尔与提花织物 - Lumbar & Rectangular / 护腰长条形靠垫套": "重磅雪尼尔长条护腰靠垫套 (现代极简/飘窗与床头)",
        # 家居台灯类目细分名称 (中英精准映射)
        "Fabric & Linen Shade / 经典亚麻布艺灯罩 - Classic Drum Shade Tabletop / 经典鼓形布艺台灯": "经典亚麻布艺鼓形罩台灯 (美式客厅边几/双支走量主力)",
        "Fabric & Linen Shade / 经典亚麻布艺灯罩 - Modern Minimalist Cylinder / 现代极简触控圆柱灯": "现代极简触控调光布艺台灯 (卧室床头/双USB快充/爆款走量)",
        "Fabric & Linen Shade / 经典亚麻布艺灯罩 - Farmhouse Ceramic Vase / 美式复古陶瓷花瓶台灯": "美式复古亚麻罩陶瓷花瓶台灯 (客厅沙发边几/经典高档双支装)",
        "Fabric & Linen Shade / 经典亚麻布艺灯罩 - Tripod & Architectural / 几何三脚架与建筑艺术灯": "原木/金属三脚架亚麻布艺台灯 (北欧极简/卧室床头高颜值)",
        "Fabric & Linen Shade / 经典亚麻布艺灯罩 - Clamp & Gooseneck Architect / 夹子护眼学习长臂工作台灯": "布艺护眼柔光学习长臂工作台灯 (柔和面光源/学生阅读)",
        "Ceramic & Porcelain / 美式复古陶瓷与白瓷 - Farmhouse Ceramic Vase / 美式复古陶瓷花瓶台灯": "美式乡村复古粗陶花瓶台灯 (粗陶裂纹釉/大平层软装)",
        "Ceramic & Porcelain / 美式复古陶瓷与白瓷 - Classic Drum Shade Tabletop / 经典鼓形布艺台灯": "经典釉面陶瓷配亚麻罩台灯 (典雅客厅/成对成套)",
        "Glass & Crystal / 通透玻璃与璀璨水晶 - Modern Minimalist Cylinder / 现代极简触控圆柱灯": "通透玻璃圆柱触控床头台灯 (轻奢晶莹/现代艺术感)",
        "Metal & Brushed Nickel / 现代拉丝五金与铁艺 - Modern Minimalist Cylinder / 现代极简触控圆柱灯": "现代拉丝金属触控调光台灯 (全触控底座/智能卧室)",
        "Metal & Brushed Nickel / 现代拉丝五金与铁艺 - Clamp & Gooseneck Architect / 夹子护眼学习长臂工作台灯": "金属长臂夹子护眼学习工作台灯 (书房书桌/多角度旋转)",
        "Metal & Brushed Nickel / 现代拉丝五金与铁艺 - Industrial Cage & Water Pipe / 美式复古铁艺工业笼灯": "美式复古工业铁艺鸟笼台灯 (爱迪生复古灯泡/复古硬朗)",
        "Metal & Brushed Nickel / 现代拉丝五金与铁艺 - Classic Drum Shade Tabletop / 经典鼓形布艺台灯": "现代拉丝五金金属底座台灯 (客厅床头百搭/稳重耐用)",
        "Solid Wood & Rattan / 天然原木与手工藤编 - Tripod & Architectural / 几何三脚架与建筑艺术灯": "原木几何三脚架布艺台灯 (日系北欧风/极简床头)",
        "Solid Wood & Rattan / 天然原木与手工藤编 - Classic Drum Shade Tabletop / 经典鼓形布艺台灯": "原木/手工藤编温润亚麻台灯 (波西米亚自然风/温馨卧室)",
        "Metal & Brushed Nickel / 现代拉丝五金与铁艺 - Candle Warmer Melting Lamp / 复古融烛灯与香薰台灯": "复古金属可调光香薰融烛灯 (无火香薰/定时调温/断层爆款)",
        "Glass & Crystal / 通透玻璃与璀璨水晶 - Classic Drum Shade Tabletop / 经典鼓形布艺台灯": "晶莹气泡玻璃双支装饰台灯 (轻奢客厅/通透采光)",
        "Resin & Polyresin / 仿石复古雕花树脂 - Classic Drum Shade Tabletop / 经典鼓形布艺台灯": "美式古典雕花复古树脂台灯 (典雅复古/雕刻质感)",
        # 圣诞与节庆收纳类目细分名称 (中英精准映射)
        "600D Heavy Duty Oxford / 600D加厚防撕裂牛津布 - Christmas Tree Storage Bag / 圣诞树收纳袋(7.5-9ft/立式滚轮)": "600D加厚牛津布圣诞树收纳袋 (7.5-9ft防撕裂/加固提手/走量第一)",
        "Waterproof Tarpaulin & PE / 加厚覆膜防水编织料 - Christmas Tree Storage Bag / 圣诞树收纳袋(7.5-9ft/立式滚轮)": "PE加厚防水编织圣诞树收纳袋 (高性价比/防水防尘/超大容量)",
        "Waterproof Tarpaulin & PE / 加厚覆膜防水编织料 - Ornament Storage Box / 圣诞球与挂件分格防碎收纳盒": "PE防水编织圣诞球挂件分格收纳盒 (高性价比/防尘防潮/多层卡槽)",
        "Reinforced Cardboard & PP / 2.5mm高强瓦楞灰板与PP插片 - Ornament Storage Box / 圣诞球与挂件分格防碎收纳盒": "加固分格圣诞球与挂件防碎收纳盒 (64-128格模块化隔板/防塌防摔)",
        "600D Heavy Duty Oxford / 600D加厚防撕裂牛津布 - Ornament Storage Box / 圣诞球与挂件分格防碎收纳盒": "600D加厚牛津布圣诞球多格收纳箱 (带提手与双向拉链/长期防潮)",
        "600D Heavy Duty Oxford / 600D加厚防撕裂牛津布 - Wreath Storage Bag / 圣诞花环花圈圆形保护袋": "600D牛津布圆形圣诞花环收纳袋 (24-36英寸/双层加厚提手/防压定型)",
        "Waterproof Tarpaulin & PE / 加厚覆膜防水编织料 - Wreath Storage Bag / 圣诞花环花圈圆形保护袋": "加厚防水PE圆形花环保护收纳袋 (透明视窗/便携悬挂/防尘防潮)",
        "600D Heavy Duty Oxford / 600D加厚防撕裂牛津布 - Gift Wrap & Ribbon Organizer / 包装纸与彩带长条收纳袋": "长条床底礼品包装纸与丝带收纳袋 (40英寸/内置固定绑带/防折痕)",
        "Waterproof Tarpaulin & PE / 加厚覆膜防水编织料 - Gift Wrap & Ribbon Organizer / 包装纸与彩带长条收纳袋": "PE防水长条包装纸收纳袋 (双向拉链/轻巧耐磨/床底收纳)",
        "Crystal Clear PVC / 高透加厚环保PVC视窗 - Gift Wrap & Ribbon Organizer / 包装纸与彩带长条收纳袋": "全透高视感礼品包装纸长条收纳袋 (一目了然/大容量/防折损)",
        "600D Heavy Duty Oxford / 600D加厚防撕裂牛津布 - String Light Storage & Reels / 彩灯电线防缠绕线盘收纳": "便携彩灯电线防缠绕线盘收纳袋 (内置3个金属/塑料线盘/收纳神物)",
        "600D Heavy Duty Oxford / 600D加厚防撕裂牛津布 - Multi-Purpose Holiday Storage Bin / 多功能节庆杂物整理箱": "600D重磅节庆杂物折叠收纳箱 (加厚双提手/多功能/阁楼车库常用)",
        "Waterproof Tarpaulin & PE / 加厚覆膜防水编织料 - Multi-Purpose Holiday Storage Bin / 多功能节庆杂物整理箱": "加厚防水PE超大搬家与节庆收纳袋 (超大容量/加固织带/高性价比)",
        # 布艺收纳盒类目细分名称 (中英精准映射)
        "Composite Fabric & MDF Board / 复合面料与加固硬板 - Foldable Storage Cubes 11/13-Inch / 开放式折叠收纳方块(11/13寸)": "加厚复合布艺折叠收纳方块盒 (11/13寸/方格柜百搭/走量断层第一)",
        "Composite Fabric & MDF Board / 复合面料与加固硬板 - Lidded Storage Box with Flip Top / 带盖防尘翻盖折叠储物箱": "复合织物加厚带盖防尘储物盒 (魔术贴翻盖/防尘防潮/衣柜叠放)",
        "Composite Fabric & MDF Board / 复合面料与加固硬板 - Dresser Drawer Divider Organizer / 衣柜抽屉分格整理盒组": "衣柜抽屉内衣袜子多格整理盒 (蜂窝多格/模块化分类/整洁收纳)",
        "Composite Fabric & MDF Board / 复合面料与加固硬板 - Underbed Low-Profile Storage Box / 床底扁平超薄收纳箱": "床底扁平超薄防尘拉链储物箱 (透明视窗/加固提手/换季死角收纳)",
        "Composite Fabric & MDF Board / 复合面料与加固硬板 - Foldable Steel-Frame Stackable Box / 钢架可堆叠大容量视窗箱": "加厚复合布艺钢架堆叠储物箱 (加粗钢丝支架/双向拉链/超强承重)",
        "Composite Fabric & MDF Board / 复合面料与加固硬板 - Rope / Fabric Tapered Storage Basket / 梯形/收口便携布艺收纳篮": "复合布艺加厚梯形便携收纳篮 (金属孔提手/书架与衣柜整理)",
        "Reinforced Non-Woven & Cardboard / 加厚无纺布与环保纸板 - Foldable Storage Cubes 11/13-Inch / 开放式折叠收纳方块(11/13寸)": "加厚无纺布折叠收纳方块盒 (6-8件超值套组/极致性价比/租房刚需)",
        "Reinforced Non-Woven & Cardboard / 加厚无纺布与环保纸板 - Lidded Storage Box with Flip Top / 带盖防尘翻盖折叠储物箱": "加厚无纺布带盖折叠储物盒 (防尘防潮/大容量/衣柜叠放)",
        "Reinforced Non-Woven & Cardboard / 加厚无纺布与环保纸板 - Underbed Low-Profile Storage Box / 床底扁平超薄收纳箱": "无纺布床底超薄防尘收纳箱 (透明视窗/加固提手/换季储衣)",
        "Reinforced Non-Woven & Cardboard / 加厚无纺布与环保纸板 - Dresser Drawer Divider Organizer / 衣柜抽屉分格整理盒组": "无纺布抽屉内衣袜子分格整理盒 (多件套模块化/蜂窝多格/整洁分类)",
        "Reinforced Non-Woven & Cardboard / 加厚无纺布与环保纸板 - Foldable Steel-Frame Stackable Box / 钢架可堆叠大容量视窗箱": "无纺布钢架折叠可堆叠储物箱 (正面可视窗/双拉链/大容量储衣)",
        "Linen & Canvas Fabric Blend / 质感棉麻与帆布仿麻 - Foldable Storage Cubes 11/13-Inch / 开放式折叠收纳方块(11/13寸)": "质感棉麻帆布折叠收纳方块 (Kallax方格柜/双侧金属孔提手/高颜值)",
        "Linen & Canvas Fabric Blend / 质感棉麻与帆布仿麻 - Lidded Storage Box with Flip Top / 带盖防尘翻盖折叠储物箱": "质感棉麻仿麻带盖防尘储物箱 (皮质提手/高档中产衣橱整理/高客单)",
        "Linen & Canvas Fabric Blend / 质感棉麻与帆布仿麻 - Underbed Low-Profile Storage Box / 床底扁平超薄收纳箱": "质感棉麻床底超薄防尘储物箱 (透明视窗/扁平收纳/换季整理)",
        "Linen & Canvas Fabric Blend / 质感棉麻与帆布仿麻 - Rope / Fabric Tapered Storage Basket / 梯形/收口便携布艺收纳篮": "仿麻加厚梯形便携收纳篮 (金属孔提手/书架与衣柜整理)",
        "Heavy-Duty Polyester & Oxford / 加密耐磨涤纶与牛津布 - Foldable Steel-Frame Stackable Box / 钢架可堆叠大容量视窗箱": "加密牛津布钢架堆叠储物箱 (双向拉链/正面透明窗/超大承重)",
        "Heavy-Duty Polyester & Oxford / 加密耐磨涤纶与牛津布 - Underbed Low-Profile Storage Box / 床底扁平超薄收纳箱": "牛津布床底扁平拉链储物箱 (耐磨防刮/双提手/大容量换季)",
        "Heavy-Duty Polyester & Oxford / 加密耐磨涤纶与牛津布 - Lidded Storage Box with Flip Top / 带盖防尘翻盖折叠储物箱": "加密涤纶牛津布带盖储物盒 (高承重抗撕裂/车库衣柜通用)",
        "Woven Cotton Rope Fabric / 编织纯棉绳软质布艺 - Rope / Fabric Tapered Storage Basket / 梯形/收口便携布艺收纳篮": "手工编织纯棉绳便携收纳篮 (母婴安全/无毛刺/客厅玩具杂物)",
        "Steel Frame & Oxford Fabric / 钢架支撑加厚织物 - Foldable Storage Cubes 11/13-Inch / 开放式折叠收纳方块(11/13寸)": "重磅钢架支撑折叠收纳方块箱 (内置金属支架/永不塌陷/高承重)",
        "Steel Frame & Oxford Fabric / 钢架支撑加厚织物 - Foldable Steel-Frame Stackable Box / 钢架可堆叠大容量视窗箱": "重磅钢架加厚折叠储物箱 (双门视窗/不塌陷/立体堆叠)",
        # EV Charger 英国站细分名称 (中英精准映射)
        "TPU Heavy-Duty Cable & PC/ABS / 耐磨TPU线缆与阻燃PC外壳 - Portable 3-Pin EV Charger (Granny Charger) / 便携式英标3针充电枪": "便携式英标3针随车充电枪 (10A-13A调流/LCD屏显/走量主力)",
        "IP65 Rugged Polycarbonate / 高强IP65防水防压工程塑料 - Portable 3-Pin EV Charger (Granny Charger) / 便携式英标3针充电枪": "IP65户外防水便携3针充电枪 (耐碾压PC壳/6mA漏电保护/高口碑)",
        "TPU Heavy-Duty Cable & PC/ABS / 耐磨TPU线缆与阻燃PC外壳 - Type 2 to Type 2 Charging Cable / Type 2 公对母充电线": "Type 2 公对母高柔TPU充电线 (7kW/22kW通用/5-10米多规格)",
        "IP65 Rugged Polycarbonate / 高强IP65防水防压工程塑料 - Type 2 to Type 2 Charging Cable / Type 2 公对母充电线": "IP65户外防水Type 2充电线 (公共桩/家用无枪桩标配)",
        "TPU Heavy-Duty Cable & PC/ABS / 耐磨TPU线缆与阻燃PC外壳 - 7kW/22kW Smart Wallbox Charger / 壁挂式智能家用充电桩": "7kW智能WiFi家用壁挂充电桩 (App错峰预约/OZEV合规/高客单)",
        "Die-Cast Aluminum & Tempered Glass / 压铸铝合金与钢化玻璃面板 - 7kW/22kW Smart Wallbox Charger / 壁挂式智能家用充电桩": "压铸铝钢化玻璃高端智能充电桩 (PEN故障保护/高端别墅标配)",
        "IP65 Rugged Polycarbonate / 高强IP65防水防压工程塑料 - 7kW/22kW Smart Wallbox Charger / 壁挂式智能家用充电桩": "IP65户外耐候7kW智能充电桩 (防晒防水/家用车道首选)",
        "600D Oxford & EVA Carry Case / 便携收纳包与五金支架配件 - EV Cable Bag, Holster & Wall Mount / 充电线收纳包与挂架配件": "EV充电线收纳包与壁挂枪座配件 (600D防水/后备箱理线刚需)",
        "TPU Heavy-Duty Cable & PC/ABS / 耐磨TPU线缆与阻燃PC外壳 - Commando / CEE Industrial EV Charger / 工业插头大功率便携充": "CEE工业蓝头32A便携充电枪 (7kW-22kW快充/露营房车/车库)"
    }

    def get_niche_title(mat: str, shape: str, n_key: str) -> str:
        if n_key in niche_labels_zh:
            return niche_labels_zh[n_key]
        # 智能提取中文部分（以 / 分割并取含中文的一侧）
        m_parts = [p.strip() for p in mat.split('/')]
        s_parts = [p.strip() for p in shape.split('/')]
        m_zh = m_parts[-1] if len(m_parts) > 1 else m_parts[0]
        s_zh = s_parts[-1] if len(s_parts) > 1 else s_parts[0]
        return f"{m_zh} {s_zh} (特色细分形态)"

    for n_key, n_items in niche_map.items():
        n_prices = [x["price"] for x in n_items if x["price"] > 0]
        n_avg_price = round(sum(n_prices) / len(n_prices), 2) if n_prices else 0
        valid_ratings = [x["rating"] for x in n_items if x.get("rating", 0) > 0]
        n_avg_rating = round(sum(valid_ratings) / len(valid_ratings), 2) if valid_ratings else 4.4
        
        high_sales_count = sum([1 for x in n_items if ("bought" in x.get("monthly_sales_badge", "").lower() or "monat gekauft" in x.get("monthly_sales_badge", "").lower())])
        heat_score = round(len(n_items) * 1.5 + high_sales_count * 3, 1)

        if len(n_items) >= 12:
            competition = "极高 (红海核心)"
            verdict = "走量主攻 (差异化微创新+高显指)"
        elif len(n_items) >= 6:
            competition = "中等 (健康成长期)"
            verdict = "重点推荐 (首选投入开发)"
        elif n_avg_price >= 35:
            competition = "较低 (蓝海高溢价)"
            verdict = "高毛利潜力 (适合中高端买手提案)"
        else:
            competition = "较低 (小众细分)"
            verdict = "适度测试 (低成本模具试单)"

        first_mat = n_items[0].get("material_seg", "")
        first_shape = n_items[0].get("shape_seg", "")

        niche_rankings.append({
            "niche_key": n_key,
            "title_zh": get_niche_title(first_mat, first_shape, n_key),
            "count": len(n_items),
            "share_pct": round(len(n_items) / len(processed_list) * 100, 1),
            "avg_price": n_avg_price,
            "avg_rating": n_avg_rating,
            "heat_score": heat_score,
            "competition": competition,
            "verdict": verdict,
            "sample_asins": [x["asin"] for x in n_items[:3]],
            "sample_titles": [x["title"][:50] for x in n_items[:2]]
        })

    niche_rankings.sort(key=lambda x: (x["count"], x["heat_score"]), reverse=True)
    top_10_niches = niche_rankings[:10]
    for idx, item in enumerate(top_10_niches, 1):
        item["rank"] = idx

    return {
        "total_analyzed": len(processed_list),
        "overall_avg_price": avg_price,
        "currency_symbol": currency_sym,
        "price_tier_stats": price_tier_stats,
        "material_summary": mat_summary,
        "shape_summary": shape_summary,
        "color_distribution": color_counter,
        "top_10_niches": top_10_niches,
        "processed_products": processed_list
    }

def main():
    parser = argparse.ArgumentParser(description="Amazon Category Segmenter")
    parser.add_argument("--input", type=str, default="raw_products.json", help="Input raw JSON path")
    parser.add_argument("--rules", type=str, default="../references/segmentation_rules.json", help="Rules path")
    parser.add_argument("--currency", type=str, default="€", help="Currency symbol (€ or $)")
    parser.add_argument("--output", type=str, default="segmented_products.json", help="Output JSON path")
    args = parser.parse_args()

    in_file = Path(args.input)
    if not in_file.exists():
        logger.error(f"Input file not found: {in_file}")
        return

    with open(in_file, "r", encoding="utf-8") as f:
        raw_data = json.load(f)

    rules_path = Path(args.rules)
    if not rules_path.exists():
        alt_path = Path(__file__).parent.parent / "references" / "segmentation_rules.json"
        if alt_path.exists():
            rules_path = alt_path

    rules = load_rules(rules_path)
    logger.info(f"Loaded rules from {rules_path}. Processing {len(raw_data)} products...")

    segmented_result = segment_products(raw_data, rules, currency_sym=args.currency)

    out_file = Path(args.output)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(segmented_result, f, ensure_ascii=False, indent=2)

    logger.info(f"Segmentation complete. Top 10 niches identified. Saved to {out_file.resolve()}")

if __name__ == "__main__":
    main()
