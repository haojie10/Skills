# -*- coding: utf-8 -*-
"""
高质量交互式 HTML 决策大屏与结构化 Excel 选品报表生成器
整合品类细分结果、Top 10 细分排行榜、供应链打样 BOM 规范与线下零售商买手提案。
支持在 HTML 报表中将德文产品信息（标题、月销标签、多件装等）转换为标准英文表达。
"""

import argparse
import base64
import json
import logging
import re
import sys
from pathlib import Path
from typing import Any, Dict, List
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("report_generator")

def parse_sales_num(badge_text: str) -> int:
    """将亚马逊月销标签如 '5K+ bought in past month', '500+ bought' 解析为可排序的数值"""
    if not badge_text:
        return 0
    k_match = re.search(r"([0-9]+\.?[0-9]*)\s*k\b", str(badge_text), re.IGNORECASE)
    if k_match:
        return int(float(k_match.group(1)) * 1000)
    num_match = re.search(r"([0-9]+)", str(badge_text))
    if num_match:
        return int(num_match.group(1))
    return 0

def translate_german_to_english(text: str) -> str:
    """将德文标题、月销标签、常见参数智能转换为英文表达"""
    if not text:
        return ""
    replacements = [
        (r"Schminkspiegel mit Beleuchtung", "Lighted Makeup Vanity Mirror"),
        (r"Kosmetikspiegel beleuchtet", "Lighted Cosmetic Vanity Mirror"),
        (r"Schminkspiegel mit Licht", "Lighted Vanity Mirror"),
        (r"Kosmetikspiegel mit Beleuchtung", "Lighted Cosmetic Mirror"),
        (r"Schminkspiegel", "Makeup Vanity Mirror"),
        (r"Kosmetikspiegel", "Cosmetic Mirror"),
        (r"Spiegel mit Licht", "Lighted Mirror"),
        (r"Wandkosmetikspiegel", "Wall-Mounted Cosmetic Mirror"),
        (r"Wand-Schminkspiegel", "Wall-Mounted Makeup Mirror"),
        (r"Taschenspiegel", "Compact Pocket Mirror"),
        (r"Reisespiegel", "Travel Makeup Mirror"),
        (r"Standspiegel", "Tabletop Stand Mirror"),
        (r"Tischspiegel", "Tabletop Vanity Mirror"),
        (r"Wandspiegel", "Wall Mirror"),
        (r"Hollywood Spiegel", "Hollywood Vanity Mirror"),
        (r"mit Beleuchtung", "with LED Lights"),
        (r"mit Licht", "with Light"),
        (r"mit Fernbedienung", "with Remote Control"),
        (r"mit Timer", "with Timer"),
        (r"mit 3 Farbmodi", "with 3 Color Modes"),
        (r"3 Farbtemperaturen", "3 Color Temperatures"),
        (r"3 Lichtfarben", "3 Lighting Colors"),
        (r"3 Farben", "3 Colors"),
        (r"Dimmbar", "Dimmable"),
        (r"dimmbar", "dimmable"),
        (r"stufenlos dimmbar", "stepless dimmable"),
        (r"Touch-Steuerung", "Touch Control"),
        (r"Touch-Sensor", "Touch Sensor"),
        (r"Touch Schalter", "Touch Switch"),
        (r"Touchscreen", "Touchscreen"),
        (r"Wiederaufladbar", "Rechargeable"),
        (r"wiederaufladbar", "rechargeable"),
        (r"Aufladbar", "Rechargeable"),
        (r"aufladbar", "rechargeable"),
        (r"batteriebetrieben", "Battery Operated"),
        (r"Batteriebetrieben", "Battery Operated"),
        (r"10-facher Vergrößerung", "10X Magnification"),
        (r"10x Vergrößerung", "10X Magnification"),
        (r"5-facher Vergrößerung", "5X Magnification"),
        (r"5x Vergrößerung", "5X Magnification"),
        (r"3-facher Vergrößerung", "3X Magnification"),
        (r"3x Vergrößerung", "3X Magnification"),
        (r"2x 3x 10x Vergrößerung", "2X 3X 10X Magnification"),
        (r"Vergrößerung", "Magnification"),
        (r"vergrößerung", "magnification"),
        (r"3-fach", "Tri-Fold"),
        (r"dreifach", "Tri-Fold"),
        (r"klappbar", "Foldable"),
        (r"faltbar", "Foldable"),
        (r"schwenkbar", "Swivel Rotatable"),
        (r"drehbar", "Rotatable"),
        (r"360° Drehung", "360° Rotation"),
        (r"180° Drehung", "180° Rotation"),
        (r"für Schminktisch", "for Dressing Table"),
        (r"für Badezimmer", "for Bathroom"),
        (r"für Schlafzimmer", "for Bedroom"),
        (r"Geschenk für Frauen", "Gift for Women"),
        (r"Geschenk für Mädchen", "Gift for Girls"),
        (r"Weiß", "White"),
        (r"Schwarz", "Black"),
        (r"Rosa", "Pink"),
        (r"Silber", "Silver"),
        (r"Gold", "Gold"),
        (r"Rosegold", "Rose Gold"),
        (r"Roségold", "Rose Gold"),
        (r"Echtwachs", "Real Wax"),
        (r"Flammenlose Kerzen", "Flameless Candles"),
        (r"Stumpenkerzen", "Pillar Candles"),
        (r"Stabkerzen", "Taper Candles"),
        (r"Teelichter", "Tea Lights"),
        (r"Tischlampe", "Table Lamp"),
        (r"Tischleuchte", "Table Lamp"),
        (r"Kabellos", "Cordless"),
        (r"kabellos", "cordless"),
        (r"Akku", "Rechargeable Battery"),
        (r"Wasserdicht", "Waterproof"),
        (r"wasserdicht", "waterproof"),
        (r"Mal im letzten Monat gekauft", "bought in past month"),
        (r"im letzten Monat gekauft", "bought in past month")
    ]
    out = text
    for pat, rep in replacements:
        out = re.sub(pat, rep, out, flags=re.IGNORECASE)
    return out

def generate_excel_report(
    segmented_data: Dict[str, Any],
    insights_data: Dict[str, Any],
    out_xlsx_path: Path,
    marketplace: str = "US"
):
    """生成结构精美的专业级选品 Excel 报表"""
    wb = openpyxl.Workbook()
    ws_top10 = wb.active
    ws_top10.title = "Top10细分赛道排行"

    is_de = "DE" in marketplace.upper()
    is_uk = "UK" in marketplace.upper()
    currency_sym = segmented_data.get("currency_symbol", "€" if is_de else ("£" if is_uk else "$"))
    domain = "https://www.amazon.de" if is_de else ("https://www.amazon.co.uk" if is_uk else "https://www.amazon.com")

    header_font = Font(name="微软雅黑", size=11, bold=True, color="FFFFFF")
    # HOWSTODAY VI：常规表头用商务炭黑，竞品主库表头用品牌活力橙 #EA5504
    header_fill = PatternFill(start_color="1A1A1A", end_color="1A1A1A", fill_type="solid")
    accent_fill = PatternFill(start_color="EA5504", end_color="EA5504", fill_type="solid")
    regular_font = Font(name="微软雅黑", size=10)
    bold_font = Font(name="微软雅黑", size=10, bold=True)
    align_center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    align_left = Alignment(horizontal="left", vertical="center", wrap_text=True)
    align_right = Alignment(horizontal="right", vertical="center")
    border_thin = Border(
        left=Side(style="thin", color="E2E8F0"),
        right=Side(style="thin", color="E2E8F0"),
        top=Side(style="thin", color="E2E8F0"),
        bottom=Side(style="thin", color="E2E8F0"),
    )

    # --- Sheet 1: Top10 细分赛道排行 ---
    top10_headers = ["排名", "细分赛道名称", "品类占比", f"平均售价({currency_sym})", "平均星级", "热度评分", "竞争饱和度", "战略开发建议"]
    ws_top10.append(top10_headers)
    for col_idx, h in enumerate(top10_headers, 1):
        cell = ws_top10.cell(row=1, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = align_center

    niches = segmented_data.get("top_10_niches", [])
    for n in niches:
        ws_top10.append([
            f"#{n.get('rank', '-')}",
            n.get("title_zh", n.get("niche_key", "")),
            f"{n.get('share_pct', 0)}%",
            f"{currency_sym}{n.get('avg_price', 0):.2f}",
            n.get("avg_rating", 0),
            n.get("heat_score", 0),
            n.get("competition", ""),
            n.get("verdict", "")
        ])

    for row in ws_top10.iter_rows(min_row=2, max_row=ws_top10.max_row, min_col=1, max_col=len(top10_headers)):
        for cell in row:
            cell.font = regular_font
            cell.border = border_thin
            if cell.column in [1, 3, 5, 6, 7]:
                cell.alignment = align_center
            elif cell.column == 4:
                cell.alignment = align_right
                cell.font = bold_font
            else:
                cell.alignment = align_left

    # --- Sheet 2: 竞品深度分析库 ---
    ws_prods = wb.create_sheet(title="竞品深度分析库")
    prod_headers = [
        "ASIN", "商品标题", f"当前价格({currency_sym})", f"原价({currency_sym})", 
        "包装规格", f"折合单支价({currency_sym})", "星级评分", "评价总数", 
        "月销预估标签", "同类横向比较优势标签", "材质细分", "造型细分", "场景定位", "主要颜色", "产品链接"
    ]
    ws_prods.append(prod_headers)
    for col_idx, h in enumerate(prod_headers, 1):
        cell = ws_prods.cell(row=1, column=col_idx)
        cell.font = header_font
        cell.fill = accent_fill
        cell.alignment = align_center

    all_prods = list(segmented_data.get("processed_products", []))
    all_prods.sort(
        key=lambda p: (
            parse_sales_num(p.get("monthly_sales_badge", "")),
            p.get("reviews_count", 0),
            p.get("rating", 0.0)
        ),
        reverse=True
    )

    for p in all_prods:
        asin = p.get("asin", "")
        link = f"{domain}/dp/{asin}"
        comp_tags_str = " | ".join(p.get("comparative_tags", []))
        pack_cnt = p.get("pack_count", 1)
        pack_str = f"{pack_cnt}支装" if pack_cnt > 1 else "单件/单支装"
        u_price = p.get("unit_price", p.get("price", 0.0))

        ws_prods.append([
            asin,
            p.get("title", ""),
            p.get("price", 0.0),
            p.get("original_price", 0.0),
            pack_str,
            u_price,
            p.get("rating", 0.0),
            p.get("reviews_count", 0),
            p.get("monthly_sales_badge", ""),
            comp_tags_str,
            p.get("material_seg", ""),
            p.get("shape_seg", ""),
            p.get("scene_seg", ""),
            ", ".join(p.get("colors_seg", [])),
            link
        ])

    for row in ws_prods.iter_rows(min_row=2, max_row=ws_prods.max_row, min_col=1, max_col=len(prod_headers)):
        for cell in row:
            cell.font = regular_font
            cell.border = border_thin
            if cell.column in [1, 5, 7, 8, 9, 11, 12, 13]:
                cell.alignment = align_center
            elif cell.column in [3, 4, 6]:
                cell.alignment = align_right
                cell.number_format = f"{currency_sym}#,##0.00"
            elif cell.column == 15:
                cell.hyperlink = cell.value
                cell.font = Font(name="微软雅黑", size=10, color="EA5504", underline="single")
                cell.alignment = align_left
            else:
                cell.alignment = align_left

    # --- Sheet 3: 供应链打样 BOM 配置规范 ---
    ws_bom = wb.create_sheet(title="供应链打样BOM配置")
    bom_headers = ["系统模块", "关键部件/参数项", "推荐工程规格 (Target Specs)", "品质验收标准 (QA Criteria)"]
    ws_bom.append(bom_headers)
    for col_idx, h in enumerate(bom_headers, 1):
        cell = ws_bom.cell(row=1, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = align_center

    bom_dict = insights_data.get("sampling_bom_guidelines", {})
    sec_names = {
        "mechanical_and_materials": "1. 结构与材质规范 (Mechanical & Materials)",
        "electrical_and_battery": "2. 电气与电池方案 (Electrical & Battery)",
        "optics_and_light": "3. 光学与显色要求 (Optics & CCT)",
        "environmental_rating": "4. 环境耐候与防护 (Reliability & IP Rating)"
    }
    for s_key, s_title in sec_names.items():
        items = bom_dict.get(s_key, [])
        for item in items:
            ws_bom.append([s_title, item.get("part", ""), item.get("spec", ""), item.get("standard", "")])

    for row in ws_bom.iter_rows(min_row=2, max_row=ws_bom.max_row, min_col=1, max_col=len(bom_headers)):
        for cell in row:
            cell.border = border_thin
            cell.alignment = align_center if cell.column in [1, 2] else align_left

    # --- Sheet 4: 线下买手分销利润测算与到岸完税成本拆解 ---
    ws_margin = wb.create_sheet(title="线下零售分销利润测算")
    sample_text = " ".join([p.get("title", "") for p in all_prods[:25]]).lower()
    xmas_storage_score = sum(1 for k in [
        "weihnachtsbaum", "aufbewahrung", "aufbewahrungstasche", "aufbewahrungsbox",
        "tannenbaum", "christbaum", "geschenkpapier", "weihnachtskugeln", "kranz", "lichterkette", 
        "tree bag", "christmas storage", "weihnachtsdeko", "christmas tree", "ornament storage", "wrapping paper"
    ] if k in sample_text)
    fabric_storage_score = sum(1 for k in [
        "storage cube", "storage bin", "storage box", "fabric storage", "closet organizer",
        "underbed", "dresser drawer", "cubes", "bins", "linen", "non-woven", "foldable storage",
        "rope basket", "drawer organizer", "fabric"
    ] if k in sample_text)
    lamp_score = sum(1 for k in ["table lamp", "bedside", "nightstand", "desk lamp", "touch lamp", "floor lamp", "living room", "tischlampe", "tischleuchte"] if k in sample_text)
    candle_score = sum(1 for k in ["flameless", "pillar candle", "taper candle", "votive", "tea light", "kerze", "wachs", "teelicht"] if k in sample_text)
    pillow_score = sum(1 for k in ["pillow", "kissen", "cushion", "pillow cover", "throw pillow", "pillow insert"] if k in sample_text)
    mirror_score = sum(1 for k in ["schminkspiegel", "kosmetikspiegel", "spiegel", "mirror", "kosmetik", "schmink", "makeup vanity"] if k in sample_text)
    ev_charger_score = sum(1 for k in ["ev charger", "type 2", "wallbox", "granny", "charging cable", "3 pin ev", "iec 62196", "electric vehicle"] if k in sample_text)

    is_ev_charger = ev_charger_score >= 2
    is_xmas_storage = xmas_storage_score >= 2 and not is_ev_charger
    is_fabric_storage = (fabric_storage_score >= 2 and not is_xmas_storage) or ("fabric" in sample_text and "storage" in sample_text and not is_xmas_storage)
    is_mirror = (mirror_score >= 2 and lamp_score == 0 and not is_xmas_storage and not is_fabric_storage) or ("mirror" in sample_text and lamp_score == 0 and not is_xmas_storage and not is_fabric_storage)
    is_pillow = (pillow_score >= 2 and lamp_score == 0 and not is_xmas_storage and not is_fabric_storage) or ("pillow" in sample_text and lamp_score == 0 and not is_xmas_storage and not is_fabric_storage)
    is_candle = candle_score >= 2 and lamp_score == 0 and not is_xmas_storage and not is_fabric_storage
    is_home_lamp = lamp_score >= 2 and not is_mirror and not is_pillow and not is_xmas_storage and not is_fabric_storage

    if is_de:
        margin_headers = [
            "渠道与产品定位", f"建议零售价(MSRP, {currency_sym})", f"预计FOB出厂价({currency_sym})", 
            "中欧海运与汉堡/鹿特丹拖车", "欧盟进口关税(TARIC 3.7%)", "目的港杂费与欧标打托", "清关代理与全险",
            f"预估到岸完税(LDP/DDP, {currency_sym})", f"大卖场毛利额({currency_sym})", "零售商毛利率", "主要商超渠道匹配"
        ]
        if is_mirror:
            sample_calcs = [
                [
                    "三折多倍率LED化妆镜 (走量主力款)", "€24.99", "€6.20", 
                    "€0.45", "€0.23", "€0.55", "€0.48", 
                    "€7.91", "€17.08", "68.3%", "dm-drogerie markt, Rossmann, Müller, Galeria Kaufhof, TK Maxx, Bauhaus"
                ],
                [
                    "好莱坞大灯泡台式梳妆镜 (专业影楼款)", "€49.99", "€13.50", 
                    "€1.10", "€0.50", "€1.15", "€0.85", 
                    "€17.10", "€32.89", "65.8%", "Douglas, Galeria Kaufhof, TK Maxx, 专业美妆沙龙"
                ],
                [
                    "壁挂双面伸缩摇臂防雾镜 (卫浴工装款)", "€34.99", "€8.80", 
                    "€0.65", "€0.33", "€0.75", "€0.60", 
                    "€11.13", "€23.86", "68.2%", "Bauhaus, OBI, Hornbach, 连锁精品酒店工程采购"
                ],
                [
                    "随身便携折叠补光镜 (轻巧自用款)", "€16.99", "€3.80", 
                    "€0.28", "€0.14", "€0.35", "€0.30", 
                    "€4.87", "€12.12", "71.3%", "dm, Rossmann, Müller, Action, Woolworth"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 dm-drogerie markt, Rossmann, Müller, Douglas 及 Galeria Kaufhof 等德国主流美妆百货渠道，LED 化妆镜类目准入毛利率硬性要求为 65% ~ 70%（覆盖个护端架陈列、试灯体验与损耗）。",
                "2. 建议零售价 (MSRP)：严格锚定德国亚马逊大盘热销第一梯队的实际走量价格带（三折款 €24.99 / 好莱坞大镜 €49.99 / 壁挂款 €34.99 / 便携款 €16.99）。",
                "3. 海运与内陆干线拖车费：按标准 40HQ 高柜测算。三折化妆镜单台体积约 0.0045 CBM，单柜可装约 14,000 台；中欧海运至汉堡港/鹿特丹港 + 德国本土内陆配送中心(DC)拖车合计约 €5,800/柜，单台分摊约 €0.45（好莱坞大镜分摊约 €1.10）。",
                "4. 欧盟进口关税：按欧盟海关商品编码 TARIC Code: 9405.21.40.00（LED灯具）或 7009.92.00.00（带框玻璃镜），关税税率为 3.7%。单台 €6.20 × 3.7% ≈ €0.23。",
                "5. 目的港杂费与欧标打托：包含汉堡港码头操作费(THC)、海关舱单申报，及进入德国大卖场 DC 仓必须的 1200×800 mm 标准欧标免熏蒸托盘(EPAL)打托缠膜费，单台分摊约 €0.55。",
                "6. 德国清关代理与货运险：包含德国 ATLAS 系统单票清关报关费、EORI 登记申报、仓至仓海运一切险(All Risks 110% CIF)及长途破损备品备件，单台合计约 €0.48。",
                "7. 德国准入合规保障：全套取得 CE 认证 (EMC 2014/30/EU + LVD 2014/35/EU)、RoHS 2.0 (2011/65/EU)、德国 ElektroG (WEEE) 废弃电子注册、BattG 电池法注册、VerpackG 包装法二元制绿点授权及 UN38.3 锂电池安全报告。",
                "8. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 中欧国际海运 + 欧盟关税 + 欧标打托 + 清关保险；零售商毛利率 = (MSRP - LDP) / MSRP。"
            ]
        elif is_pillow:
            sample_calcs = [
                [
                    "经典条纹灯芯绒靠垫套 (2件套主力装)", "€16.99", "€2.80", 
                    "€0.22", "€0.22", "€0.30", "€0.25", 
                    "€3.79", "€13.20", "77.7%", "IKEA, JYSK, Bauhaus, Depot, TK Maxx DE, Galeria"
                ],
                [
                    "经典条纹灯芯绒靠垫套 (4件套实惠装)", "€26.99", "€5.20", 
                    "€0.40", "€0.42", "€0.45", "€0.35", 
                    "€6.82", "€20.17", "74.7%", "IKEA, JYSK, XXXLutz, Bauhaus, Galeria"
                ],
                [
                    "OEKO-TEX认证微孔羽绒棉枕芯 (2件真空装)", "€19.99", "€4.20", 
                    "€0.45", "€0.34", "€0.40", "€0.32", 
                    "€5.71", "€14.28", "71.4%", "JYSK, IKEA, Dänisches Bettenlager, Bauhaus, Depot"
                ],
                [
                    "OEKO-TEX认证微孔羽绒棉枕芯 (4件真空装)", "€32.99", "€7.50", 
                    "€0.80", "€0.60", "€0.65", "€0.55", 
                    "€10.10", "€22.89", "69.4%", "XXXLutz, JYSK, IKEA, Metro DE, Galeria"
                ],
                [
                    "高端仿羊羔绒/雪尼尔沙发靠垫 (2件套成品)", "€27.99", "€5.80", 
                    "€0.55", "€0.46", "€0.48", "€0.40", 
                    "€7.69", "€20.30", "72.5%", "Depot, Butlers, Galeria Kaufhof, Zara Home DE, TK Maxx"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 IKEA, JYSK, Bauhaus, Depot, XXXLutz 及 Galeria Kaufhof 等德国主流家居建材与生活馆渠道，抱枕与家纺软装类目准入采购毛利率硬性要求为 70% ~ 78%（覆盖店内大面积展厅陈列、换季打折清仓及门店退换损耗）。",
                "2. 建议零售价 (MSRP)：严格锚定德国亚马逊大盘热销第一梯队的实际走量价格带（2件套枕套 €16.99 / 4件套枕套 €26.99 / 2件套枕芯 €19.99 / 4件套枕芯 €32.99 / 高端成品 €27.99）。",
                "3. 海运与内陆干线拖车费：按标准 40HQ 高柜测算。由于靠垫套与真空压缩枕芯具备极高积载率，单套枕套体积仅约 0.0015 CBM（单柜可装约 35,000 套！）；真空压缩枕芯单套约 0.0035 CBM（单柜可装约 17,000 套）。中欧海运至汉堡/鹿特丹 + 德国本土内陆配送中心(DC)拖车合计约 €5,800/柜，2件套枕套单套分摊仅约 €0.22，4件套分摊约 €0.40，真空枕芯分摊约 €0.45~€0.80。",
                "4. 欧盟进口关税：按欧盟海关商品编码 TARIC Code: 6304.93.00.00（化纤制靠垫/靠垫套，关税税率 8.0%）或 9404.90.80.00（填充枕头/靠垫芯，关税税率 8.0%）。2件套枕套 €2.80 × 8.0% ≈ €0.22。",
                "5. 目的港杂费与欧标打托：包含汉堡港码头操作费(THC)、海关舱单申报，及进入德国大卖场 DC 仓必须的 1200×800 mm 标准欧标免熏蒸托盘(EPAL)打托缠膜费，单套分摊约 €0.30 ~ €0.65。",
                "6. 德国清关代理与货运险：包含德国 ATLAS 系统单票清关报关费、EORI 登记申报、仓至仓海运一切险(All Risks 110% CIF)及长途运输损耗预留，单套合计约 €0.25 ~ €0.55。",
                "7. 德国准入合规保障：全套取得 OEKO-TEX Standard 100 欧盟环保纺织品认证（Class I/II 婴儿安全级）、欧盟 REACH 附录 XVII 偶氮染料(Azo Dyes)与甲醛无毒检测、德国 VerpackG 包装法二元制回收绿点授权，并严格缝制符合欧盟 Textilkennzeichnungsgesetz (纺织品标签法) 的德语洗水唛成分标。",
                "8. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 中欧国际海运 + 欧盟关税 + 欧标打托 + 清关保险；零售商毛利率 = (MSRP - LDP) / MSRP。"
            ]
        elif is_xmas_storage:
            sample_calcs = [
                [
                    "600D加厚牛津布圣诞树收纳袋 (9ft大树主力款)", "€17.99", "€3.50", 
                    "€0.35", "€0.23", "€0.35", "€0.28", 
                    "€4.71", "€13.28", "73.8%", "Bauhaus, OBI, Hornbach, Galeria Kaufhof, TK Maxx, Depot"
                ],
                [
                    "600D重磅节庆杂物折叠收纳箱 (带提手防压款)", "€29.99", "€6.80", 
                    "€0.65", "€0.44", "€0.55", "€0.45", 
                    "€8.89", "€21.10", "70.4%", "Bauhaus, OBI, Hornbach, XXXLutz, Galeria Kaufhof"
                ],
                [
                    "加固分格圣诞球挂件防碎收纳盒 (64格隔板款)", "€19.99", "€4.50", 
                    "€0.45", "€0.29", "€0.45", "€0.36", 
                    "€6.05", "€13.94", "69.7%", "Depot, Butlers, Galeria Kaufhof, TK Maxx, OBI"
                ],
                [
                    "长条节庆礼品包装纸与丝带收纳袋 (40英寸防折)", "€16.99", "€3.20", 
                    "€0.30", "€0.21", "€0.35", "€0.28", 
                    "€4.34", "€12.65", "74.5%", "Depot, Butlers, Galeria Kaufhof, Bauhaus, TK Maxx"
                ],
                [
                    "600D牛津布圆形圣诞花环收纳袋 (30英寸双提手)", "€18.99", "€3.60", 
                    "€0.32", "€0.23", "€0.35", "€0.30", 
                    "€4.80", "€14.19", "74.7%", "Bauhaus, OBI, Depot, Butlers, Galeria Kaufhof"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 Bauhaus 宝豪斯, OBI 欧倍德, Hornbach, Galeria Kaufhof, Depot 及 TK Maxx 等德国主流建材商超与节庆百货渠道，节庆收纳类目准入采购毛利率硬性要求为 68% ~ 75%（覆盖季末高坪效堆头陈列、促销清仓与物流损耗）。",
                "2. 建议零售价 (MSRP)：严格锚定德国亚马逊大盘热销第一梯队的实际走量价格带（9ft树袋 €17.99 / 折叠箱 €29.99 / 64格球盒 €19.99 / 包装纸袋 €16.99 / 花环袋 €18.99）。",
                "3. 海运与内陆干线拖车费：按标准 40HQ 高柜测算。由于织物收纳袋和折叠收纳盒采用扁平折叠包装，单柜可装载约 16,000 ~ 22,000 套；中欧海运至汉堡/鹿特丹 + 德国本土内陆配送中心(DC)拖车合计约 €5,800/柜，单件分摊仅约 €0.30 ~ €0.65。",
                "4. 欧盟进口关税：按欧盟海关商品编码 TARIC Code: 4202.92.98.90（纺织材料制储物袋/收纳包），关税税率为 6.5% 或 3.7%。单件 €3.50 × 6.5% ≈ €0.23。",
                "5. 目的港杂费与欧标打托：包含汉堡港码头操作费(THC)、海关舱单申报，及进入德国大卖场 DC 仓必须的 1200×800 mm 标准欧标免熏蒸托盘(EPAL)打托缠膜费，单件分摊约 €0.35 ~ €0.55。",
                "6. 德国清关代理与货运险：包含德国 ATLAS 系统单票清关报关费、EORI 登记申报、仓至仓海运一切险(All Risks 110% CIF)及长途运输损耗预留，单件合计约 €0.28 ~ €0.45。",
                "7. 德国准入合规保障：全套取得欧盟 REACH 附录 XVII 增塑剂/PAHs/偶氮无毒检测、德国 VerpackG 包装法二元制回收绿点授权、OEKO-TEX 面料安全认证及阻燃测试报告。",
                "8. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 中欧国际海运 + 欧盟关税 + 欧标打托 + 清关保险；零售商毛利率 = (MSRP - LDP) / MSRP。"
            ]
        elif is_candle:
            sample_calcs = [
                [
                    "经典天然石蜡3D摇摆柱蜡 (3支套盒主力装)", "€22.99", "€5.50", 
                    "€0.40", "€0.20", "€0.50", "€0.42", 
                    "€7.02", "€15.97", "69.5%", "Depot, Butlers, Nanu-Nana, Galeria Kaufhof, TK Maxx DE"
                ],
                [
                    "经典天然石蜡3D摇摆柱蜡 (5支全屋大礼盒)", "€36.99", "€8.80", 
                    "€0.65", "€0.33", "€0.70", "€0.60", 
                    "€11.08", "€25.91", "70.0%", "Metro DE, Galeria Kaufhof, XXXLutz, OBI, Bauhaus"
                ],
                [
                    "电镀烟熏/琥珀玻璃杯装香薰蜡 (3支轻奢款)", "€29.99", "€7.00", 
                    "€0.55", "€0.26", "€0.60", "€0.52", 
                    "€8.93", "€21.06", "70.2%", "Depot, Douglas, Galeria Kaufhof, Butlers, Zara Home DE"
                ],
                [
                    "万圣/节庆魔杖悬浮长杆蜡烛 (12/20支悬空装)", "€32.99", "€6.80", 
                    "€0.50", "€0.25", "€0.55", "€0.48", 
                    "€8.58", "€24.41", "74.0%", "Elbenwald, Depot, Galeria Kaufhof, TK Maxx, Müller"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 Depot, Butlers, Nanu-Nana, Galeria Kaufhof 及 OBI 等德国主流家居杂货与建材零售渠道，LED 蜡烛季节礼盒与家居软装类目准入采购毛利率硬性要求为 68% ~ 74%（覆盖节庆高坪效堆头陈列、试灯体验与损耗）。",
                "2. 建议零售价 (MSRP)：严格锚定德国亚马逊大盘热销第一梯队的实际走量价格带（3支装 €22.99 / 5支礼盒 €36.99 / 玻璃罩装 €29.99 / 魔杖悬空装 €32.99）。",
                "3. 海运与内陆干线拖车费：按标准 40HQ 高柜测算。3支彩盒装蜡烛单套体积约 0.0038 CBM，单柜可装约 17,000 套；中欧海运至汉堡/鹿特丹 + 德国本土内陆配送中心(DC)拖车合计约 €5,800/柜，单套分摊约 €0.40（5支装分摊约 €0.65）。",
                "4. 欧盟进口关税：按欧盟海关商品编码 TARIC Code: 9405.42.31.00（LED灯具/装饰蜡烛灯），关税税率为 3.7%。单套 €5.50 × 3.7% ≈ €0.20。",
                "5. 目的港杂费与欧标打托：包含汉堡港码头操作费(THC)、海关舱单申报，及进入德国大卖场 DC 仓必须的 1200×800 mm 标准欧标免熏蒸托盘(EPAL)打托缠膜费，单套分摊约 €0.50。",
                "6. 德国清关代理与货运险：包含德国 ATLAS 系统单票清关报关费、EORI 登记申报、仓至仓海运一切险(All Risks 110% CIF)及长途运输损耗预留，单套合计约 €0.42。",
                "7. 德国准入合规保障：全套取得 CE (EMC + LVD)、RoHS 2.0、德国 ElektroG (WEEE) 废弃电子注册、BattG 电池法注册、VerpackG 包装法二元制回收绿点授权及 UN38.3 MSDS 电池报告。",
                "8. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 中欧国际海运 + 欧盟关税 + 欧标打托 + 清关保险；零售商毛利率 = (MSRP - LDP) / MSRP。"
            ]
        else:
            sample_calcs = [
                [
                    "极简金属细杆吧台灯 (单支走量装)", "€27.99", "€6.80", 
                    "€0.50", "€0.25", "€0.65", "€0.55", 
                    "€8.75", "€19.24", "68.7%", "Bauhaus, OBI, Hornbach, Galeria Kaufhof, TK Maxx DE"
                ],
                [
                    "极简金属细杆吧台灯 (双支精装礼盒)", "€49.99", "€12.50", 
                    "€0.90", "€0.46", "€1.00", "€0.75", 
                    "€15.61", "€34.38", "68.8%", "Metro DE, Selgros, Galeria Kaufhof, 全欧精品酒店连锁"
                ],
                [
                    "北欧复古小蘑菇氛围灯 (床头书桌款)", "€32.99", "€7.80", 
                    "€0.55", "€0.29", "€0.70", "€0.60", 
                    "€9.94", "€23.05", "69.9%", "Depot, Butlers, Bauhaus, Galeria Kaufhof, TK Maxx DE"
                ],
                [
                    "璀璨水晶触控调光吧台灯 (浪漫西餐款)", "€36.99", "€8.50", 
                    "€0.60", "€0.31", "€0.75", "€0.65", 
                    "€10.81", "€26.18", "70.8%", "全欧米其林西餐厅, 精品酒吧, Galeria Kaufhof, TK Maxx DE"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 Bauhaus, OBI, Hornbach, Metro DE 及全欧精品连锁餐饮酒吧集采，德国与全欧线下渠道准入采购毛利率硬性要求为 65% ~ 70%（覆盖店内高坪效端架陈列、试灯体验与损耗）。",
                "2. 建议零售价 (MSRP)：严格锚定德国亚马逊大盘热销第一梯队的实际走量价格带（单支 €27.99 / 双支礼盒 €49.99 / 复古小蘑菇 €32.99 / 璀璨水晶 €36.99）。",
                "3. 中欧海运与汉堡/鹿特丹拖车费：按标准 40HQ 高柜测算。单支灯包装体积约 0.0055 CBM，单柜可装约 11,800 支；中欧远洋海运至汉堡港/鹿特丹港 + 德国本土内陆配送中心(DC)拖车合计约 €5,800/柜，单支分摊约 €0.50（双支装分摊约 €0.90）。",
                "4. 欧盟进口关税：按欧盟海关商品编码 TARIC Code: 9405.21.40.00（LED台灯），关税税率为 3.7%。单支 €6.80 × 3.7% ≈ €0.25。",
                "5. 目的港杂费与欧标打托：包含汉堡港码头操作费(THC)、海关舱单申报，及进入德国大卖场 DC 仓必须的 1200×800 mm 标准欧标免熏蒸托盘(EPAL)打托缠膜费，单支分摊约 €0.65。",
                "6. 德国清关代理与全险：包含德国 ATLAS 系统单票清关报关费、EORI 登记申报、仓至仓海运一切险(All Risks 110% CIF)及长途破损备品备件，单支合计约 €0.55。",
                "7. 德国准入合规保障：全套取得 CE 认证 (EMC 2014/30/EU + LVD 2014/35/EU)、RoHS 2.0 (2011/65/EU)、德国 ElektroG (WEEE) 废弃电子注册、BattG 电池法注册、VerpackG 包装法二元制绿点授权及 UN38.3 锂电池安全报告。",
                "8. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 中欧国际海运 + 欧盟关税 + 欧标打托 + 清关保险；零售商毛利率 = (MSRP - LDP) / MSRP。"
            ]
    elif is_uk:
        if is_ev_charger:
            margin_headers = [
                "渠道与产品定位", f"建议零售价(MSRP, {currency_sym})", f"预计FOB出厂价({currency_sym})", 
                "中英海运与费利克斯托拖车", "英国进口关税(3.5%)", "目的港杂费与英规打托", "清关代理与全险",
                f"预估到岸完税(LDP/DDP, {currency_sym})", f"大卖场毛利额({currency_sym})", "零售商毛利率", "主要商超渠道匹配"
            ]
            sample_calcs = [
                [
                    "便携式英标3针充电枪 (6m 10A-13A调流款)", "£129.99", "£36.00", 
                    "£2.40", "£1.26", "£1.80", "£1.50", 
                    "£42.96", "£87.03", "67.0%", "Halfords, B&Q, Costco UK, Argos, Amazon UK"
                ],
                [
                    "Type 2 公对母高柔TPU充电线 (7.5m 32A 7kW)", "£99.99", "£27.00", 
                    "£1.90", "£0.95", "£1.45", "£1.20", 
                    "£32.50", "£67.49", "67.5%", "Halfords, Screwfix, Toolstation, Euro Car Parts"
                ],
                [
                    "Type 2 公对母高柔TPU充电线 (10m 22kW 三相)", "£139.99", "£38.00", 
                    "£2.60", "£1.33", "£1.85", "£1.60", 
                    "£45.38", "£94.61", "67.6%", "Halfords, Costco UK, 车队及企业采购"
                ],
                [
                    "7kW 智能WiFi家用壁挂充电桩 (内置PEN保护)", "£349.99", "£98.00", 
                    "£4.50", "£3.43", "£2.80", "£3.20", 
                    "£111.93", "£238.06", "68.0%", "Screwfix, Toolstation, B&Q, CEF, Edmundson Electrical"
                ],
                [
                    "EV充电线硬壳收纳包与壁挂枪座套装", "£24.99", "£5.20", 
                    "£0.55", "£0.18", "£0.60", "£0.45", 
                    "£6.98", "£18.01", "72.1%", "Halfords, B&Q, Argos, 4S店随车赠品集采"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 Halfords、Screwfix、B&Q、Toolstation、Costco UK 及 Argos 等英国主流汽车后市场与建材五金零售商，EV 充电设备含税零售毛利率目标需达到 55% ~ 68%（注：若按英国 20% VAT 扣除后不含税净零售价测算，67% 毛利率对应税后净毛利率约 58.7%）。",
                "2. 建议零售价 (MSRP)：严格锚定亚马逊英国站大盘热销主力价格带（3针便携充 £129.99 / Type 2 7.5m线 £99.99 / 10m 22kW线 £139.99 / 7kW 智能壁挂桩 £349.99 / 收纳配件 £24.99）。",
                "3. 中英海运与内陆拖车费：按标准 40HQ 高柜测算。6m 便携充硬壳包彩盒约 0.018 CBM，单柜可装约 3,400 套；中英海运至费利克斯托(Felixstowe)/南安普顿港 + 英国 DC 仓拖车约 £5,800/柜，单套分摊约 £1.90 ~ £2.60（壁挂桩约 £4.50）。",
                "4. 英国海关进口关税：按英国海关商品编码 UK Global Tariff: 8504.40.95 / 8544.42.90（电动车充电器及带接头电缆），最惠国关税税率为 3.5%。便携充 £36.00 × 3.5% ≈ £1.26。",
                "5. 港口杂费与英规打托：包含英国目的港码头操作费(THC)、CDS 申报及进入英国大卖场 DC 仓必须的 1200×1000 mm 标准英规免熏蒸托盘打托缠膜费，单件分摊约 £1.45 ~ £2.80。",
                "6. 英国清关代理与货运险：包含英国 CDS 单票清关报关费、EORI 申报、仓至仓海运一切险(All Risks 110% CIF)及备品备件损耗，单件合计约 £1.20 ~ £3.20。",
                "7. 英国准入合规保障：全套取得 UKCA & CE 认证、BS 1363 (带NTC温控与13A保险丝)、IEC 62196-2 (Type 2)、IEC 62752 (Type A + 6mA DC RCD)、UK WEEE 电子废弃物注册及 UK Smart Charge Points Regulations 2021 合规。",
                "8. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 中英国际海运 + 英国关税 + 英规打托 + 清关保险；零售商毛利率 = (MSRP - LDP) / MSRP。"
            ]
        else:
            margin_headers = [
                "渠道与产品定位", f"建议零售价(MSRP, {currency_sym})", f"预计FOB出厂价({currency_sym})", 
                "中英海运与费利克斯托拖车", "英国进口关税(2.5%)", "目的港杂费与英规打托", "清关代理与全险",
                f"预估到岸完税(LDP/DDP, {currency_sym})", f"大卖场毛利额({currency_sym})", "零售商毛利率", "主要商超渠道匹配"
            ]
            sample_calcs = [
                [
                    "极简金属细杆吧台灯 (单支走量装)", "£24.99", "£6.20", 
                    "£0.48", "£0.16", "£0.65", "£0.50", 
                    "£7.99", "£17.00", "68.0%", "John Lewis, Dunelm, Next Home, B&Q, TK Maxx UK"
                ],
                [
                    "极简金属细杆吧台灯 (双支精装礼盒)", "£44.99", "£11.50", 
                    "£0.85", "£0.29", "£0.95", "£0.70", 
                    "£14.29", "£30.70", "68.2%", "Costco UK, Harrods, Selfridges, 连锁酒吧餐厅集团"
                ],
                [
                    "北欧复古小蘑菇氛围灯 (床头书桌款)", "£29.99", "£7.20", 
                    "£0.52", "£0.18", "£0.70", "£0.55", 
                    "£9.15", "£20.84", "69.5%", "Dunelm, John Lewis, Oliver Bonas, Urban Outfitters UK"
                ],
                [
                    "璀璨水晶触控调光吧台灯 (浪漫西餐款)", "£32.99", "£7.80", 
                    "£0.58", "£0.21", "£0.75", "£0.60", 
                    "£10.34", "£22.65", "68.7%", "精品酒店餐饮集采, Harrods, Selfridges, TK Maxx"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 John Lewis、Dunelm、Next Home、B&Q 及大型连锁餐饮酒吧集团（Mitchells & Butlers, Wetherspoon），英国线下渠道准入采购毛利率硬性要求为 65% ~ 70%（覆盖店内高坪效端架陈列、试灯体验与损耗）。",
                "2. 建议零售价 (MSRP)：严格锚定亚马逊英国站大盘热销第一梯队的实际走量价格带（单支 £24.99 / 双支礼盒 £44.99 / 复古小蘑菇 £29.99 / 璀璨水晶 £32.99）。",
                "3. 海运与内陆干线拖车费：按标准 40HQ 高柜测算。单支灯包装体积约 0.0055 CBM，单柜可装约 11,800 支；中英航线盐田/宁波至费利克斯托(Felixstowe)/南安普敦(Southampton)远洋海运 + 英国内陆配送中心(DC)拖车合计约 £5,600/柜，单支分摊约 £0.48（双支装分摊约 £0.85）。",
                "4. 英国海关进口关税：按英国海关商品编码 UK Global Tariff: 9405.21.40.00（LED台灯），关税税率为 2.5%。单支 £6.20 × 2.5% ≈ £0.16。",
                "5. 港口杂费与英规打托：包含英国目的港码头操作费(THC)、海关舱单申报，及进入英国大卖场 DC 仓必须的 1200×1000 mm 标准英规免熏蒸托盘打托缠膜费，单支分摊约 £0.65。",
                "6. 英国清关代理与货运险：包含英国 CDS 系统单票清关报关费、EORI 登记申报、仓至仓海运一切险(All Risks 110% CIF)及长途破损备品备件，单支合计约 £0.50。",
                "7. 英国准入合规保障：全套取得 UKCA 认证 (EMC 2016 + Electrical Equipment Safety 2016)、UK RoHS、UK WEEE 废弃电子注册、UK Battery Regulations 及 UN38.3 锂电池安全鉴定报告。",
                "8. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 中英国际海运 + 英国关税 + 英规打托 + 清关保险；零售商毛利率 = (MSRP - LDP) / MSRP。"
            ]
    else:
        margin_headers = [
            "渠道与产品定位", "建议零售价(MSRP)", "预计FOB出厂价", 
            "海运与干线拖车费", "美国海关关税(25.1%)" if is_xmas_storage else ("美国海关关税(14.8%)" if is_fabric_storage else "美国海关关税(11.87%)"), "港口杂费与美规打托", "清关代理与保险",
            "预估到岸完税(LDP/DDP)", "大卖场毛利额", "零售商毛利率", "主要商超渠道匹配"
        ]
        if is_fabric_storage:
            sample_calcs = [
                [
                    "11英寸折叠收纳方块盒 (6件超值装/适配Kallax)", "$21.99", "$4.20", 
                    "$0.35", "$0.62", "$0.45", "$0.38", 
                    "$6.00", "$15.99", "72.7%", "Target (Brightroom), Walmart (Mainstays), Costco, The Container Store, IKEA"
                ],
                [
                    "质感棉麻带盖防尘储物箱 (3件套盒/皮质提手/魔术贴)", "$29.99", "$6.20", 
                    "$0.50", "$0.92", "$0.55", "$0.45", 
                    "$8.62", "$21.37", "71.3%", "Target (Threshold), The Container Store, Walmart (Better Homes), HomeGoods"
                ],
                [
                    "床底扁平超薄防尘储物箱 (2件套/双拉链/透明视窗)", "$19.99", "$3.80", 
                    "$0.35", "$0.56", "$0.40", "$0.35", 
                    "$5.46", "$14.53", "72.7%", "Target, Walmart, Lowe's, The Home Depot, Bed Bath & Beyond"
                ],
                [
                    "加厚牛津布钢架堆叠储物箱 (3件套/正顶双门视窗/超强承重)", "$34.99", "$7.80", 
                    "$0.70", "$1.15", "$0.65", "$0.50", 
                    "$10.80", "$24.19", "69.1%", "The Home Depot, Lowe's, Costco, Target, The Container Store"
                ],
                [
                    "抽屉内衣袜子多格整理盒 (4件套/蜂窝多格/整洁分类)", "$16.99", "$3.00", 
                    "$0.25", "$0.44", "$0.35", "$0.30", 
                    "$4.34", "$12.65", "74.5%", "Target, Walmart, TJ Maxx, Kohl's, The Container Store"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 Target (Brightroom / Threshold)、Walmart (Mainstays / Better Homes & Gardens)、The Home Depot (Closet & Storage)、Lowe's、Costco 及 The Container Store 等北美主流零售商，布艺收纳盒与衣柜整理类目的准入采购毛利率硬性要求为 68% ~ 75%（覆盖走廊端架陈列、换季打折清仓及门店退货损耗）。",
                "2. 建议零售价 (MSRP)：严格锚定美国亚马逊大盘热销第一梯队的实际走量价格带（11寸方块6件套 $21.99 / 质感棉麻带盖3件套 $29.99 / 床底扁平2件套 $19.99 / 钢架堆叠3件套 $34.99 / 抽屉分格4件套 $16.99）。",
                "3. 海运与内陆干线拖车费：按标准 40HQ 高柜测算。由于织物折叠方块采用超薄扁平折叠包装（Flat-pack Folding），积载率极高，单柜可装载约 18,000 ~ 28,000 件（6件套折叠方块单柜可装约 4,500 大套！）；中美常态化海运费 + 码头提柜送大卖场 DC 仓拖车费合计约 $7,000/柜，单套分摊海运费仅约 $0.25 ~ $0.50（钢架款分摊约 $0.70）。",
                "4. 美国海关进口关税：按美国海关编码 HTS Code: 6307.90.98.89（其他纺织制成品）或 4202.92.31.31（纺织材料制收纳箱盒），基础最惠国关税 7.0% + 301条款对华关税 7.5% + 货物处理费(MPF 0.3464%)与港口维护费(HMF 0.125%)，综合关税税率合计约为 FOB 货值的 14.8%。11寸方块6件套 $4.20 × 14.8% ≈ $0.62。",
                "5. 港口杂费与美规打托：包含洛杉矶/长滩码头作业费(PierPass)、车架租赁费(Chassis $35/天)，及进入大卖场区域分发中心(DC)必须的 48×40 美规免熏蒸托盘打托缠膜费，单套装分摊约 $0.35 ~ $0.65。",
                "6. 清关代理、Bond 与货运险：包含美国单票报关行清关费(Entry Fee)、年度连续海关担保金(Continuous Bond)、仓至仓国际一切险(All Risks 110% CIF)及长途运输损耗预留，单套装合计约 $0.30 ~ $0.50。",
                "7. 北美准入合规保障：全套取得加州 Prop 65 (无铅无重金属、无邻苯二甲酸酯/无甲醛检测)、OEKO-TEX Standard 100 环保面料认证、加州 TB 117-2013 阻燃合规、EPA TSCA Title VI 甲醛无毒检测及 ASTM D2261 织物撕破拉力测试报告。",
                "8. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 国际运费 + 关税 + 港口打托 + 清关保险；大卖场毛利率 = (MSRP - LDP) / MSRP。"
            ]
        elif is_xmas_storage:
            sample_calcs = [
                [
                    "600D加厚牛津布圣诞树收纳袋 (9ft大树主力款)", "$19.99", "$3.80", 
                    "$0.40", "$0.95", "$0.45", "$0.38", 
                    "$5.98", "$14.01", "70.1%", "Target (Wondershop), The Home Depot (Holiday Living), Lowe's, Walmart (Holiday Time)"
                ],
                [
                    "600D重磅带静音滚轮圣诞树收纳袋 (9-12ft滚轮款)", "$39.99", "$8.50", 
                    "$0.75", "$2.13", "$0.65", "$0.55", 
                    "$12.58", "$27.41", "68.5%", "The Home Depot, Lowe's, Costco, Target, The Container Store"
                ],
                [
                    "加固抽屉式圣诞球挂件防碎收纳盒 (64格隔板防压款)", "$24.99", "$5.20", 
                    "$0.50", "$1.31", "$0.50", "$0.42", 
                    "$7.93", "$17.06", "68.3%", "Target, The Container Store, Hobby Lobby, Walmart, HomeGoods"
                ],
                [
                    "加长40英寸节庆礼品包装纸收纳袋 (内置丝带袋/双向拉链)", "$18.99", "$3.50", 
                    "$0.35", "$0.88", "$0.40", "$0.35", 
                    "$5.48", "$13.51", "71.1%", "Target, The Container Store, Walmart, Joann, Michaels"
                ],
                [
                    "600D牛津布防压定型圣诞花环收纳袋 (30-36英寸双把手)", "$16.99", "$3.20", 
                    "$0.30", "$0.80", "$0.35", "$0.30", 
                    "$4.95", "$12.04", "70.9%", "The Home Depot, Target, Lowe's, Hobby Lobby, Walmart"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 Target (Wondershop)、The Home Depot (Holiday Living)、Lowe's、Walmart (Holiday Time)、Costco 及 The Container Store 等北美主流零售商，圣诞节庆收纳与季末整理（After-Christmas Storage）类目的采购毛利率硬性要求为 68% ~ 75%（覆盖季末高坪效堆头陈列、促销季后库存清仓及门店退货损耗）。",
                "2. 建议零售价 (MSRP)：严格锚定美国亚马逊大盘热销第一梯队的实际走量价格带（9ft加厚树袋 $19.99 / 滚轮大树袋 $39.99 / 64格圣诞球盒 $24.99 / 40英寸包装纸袋 $18.99 / 30英寸花环袋 $16.99）。",
                "3. 海运与内陆干线拖车费：按标准 40HQ 高柜测算。由于织物收纳袋和折叠收纳盒采用扁平折叠包装（Flat-pack Folding），积载率极高，单箱可装多套，单柜可装载约 16,000 ~ 22,000 套；中美常态化海运费 + 码头提柜送大卖场 DC 仓拖车费合计约 $7,000/柜，单件收纳袋分摊海运费仅约 $0.30 ~ $0.50（带滚轮骨架款分摊约 $0.75）。",
                "4. 美国海关进口关税：按美国海关编码 HTS Code: 4202.92.31.31（纺织材料制收纳袋/旅行储物包），基础最惠国关税 17.6% + 301条款对华关税 7.5% + 货物处理费(MPF 0.3464%)与港口维护费(HMF 0.125%)，综合关税税率合计约为 FOB 货值的 25.1%。9ft树袋 $3.80 × 25.1% ≈ $0.95。",
                "5. 港口杂费与美规打托：包含洛杉矶/长滩码头作业费(PierPass)、车架租赁费(Chassis $35/天)，及进入大卖场区域分发中心(DC)必须的 48×40 美规免熏蒸托盘打托缠膜费，单件分摊约 $0.35 ~ $0.65。",
                "6. 清关代理、Bond 与货运险：包含美国单票报关行清关费(Entry Fee)、年度连续海关担保金(Continuous Bond)、仓至仓国际一切险(All Risks 110% CIF)及长途运输损耗预留，单件合计约 $0.30 ~ $0.55。",
                "7. 北美准入合规保障：全套取得加州 Prop 65 邻苯二甲酸盐/重金属无毒检测、CPSIA 消费品安全认证、ASTM F963（如有玩具/儿童接触标识）、阻燃合规测试及 REACH / OEKO-TEX 面料环保认证。",
                "8. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 国际运费 + 关税 + 港口打托 + 清关保险；大卖场毛利率 = (MSRP - LDP) / MSRP。"
            ]
        elif is_candle:
            sample_calcs = [
                [
                    "经典天然石蜡3D摇摆柱蜡 (3支套盒主力装)", "$24.99", "$6.20", 
                    "$0.48", "$0.74", "$0.65", "$0.53", 
                    "$8.60", "$16.39", "65.6%", "Target (Home & Seasonal), Home Depot, TJ Maxx, Walmart"
                ],
                [
                    "经典天然石蜡3D摇摆柱蜡 (5支全屋大礼盒)", "$39.99", "$9.80", 
                    "$0.75", "$1.16", "$0.85", "$0.74", 
                    "$13.30", "$26.69", "66.7%", "Costco, Sam's Club, BJ's, Target"
                ],
                [
                    "电镀烟熏/琥珀玻璃杯装香薰蜡 (3支轻奢款)", "$32.99", "$7.80", 
                    "$0.65", "$0.93", "$0.75", "$0.67", 
                    "$10.80", "$22.19", "67.3%", "Crate & Barrel, Pottery Barn, West Elm, Target"
                ],
                [
                    "万圣/节庆魔杖悬浮长杆蜡烛 (12/20支悬空装)", "$34.99", "$7.50", 
                    "$0.60", "$0.89", "$0.70", "$0.61", 
                    "$10.30", "$24.69", "70.6%", "Target (Seasonal/Halloween), Spirit Halloween, Party City, Walmart"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 Target、Home Depot、Costco、TJ Maxx / HomeGoods 及 Crate & Barrel 等北美主流零售商，LED 蜡烛季节礼盒与家居陈列类目的采购毛利率硬性要求为 65% ~ 70%（覆盖店内高坪效端架、试灯体验与损耗）。",
                "2. 建议零售价 (MSRP)：严格锚定美国亚马逊大盘热销第一梯队的实际走量价格带（3支装 $24.99 / 5支大礼盒 $39.99 / 玻璃罩装 $32.99 / 魔杖悬空装 $34.99）。",
                "3. 海运与内陆干线拖车费：按标准 40HQ 高柜测算。3支彩盒装蜡烛单套体积约 0.0038 CBM，单柜可装约 17,000 套；常态化中美美西海运费 + 码头提柜送大卖场 DC 仓拖车费合计约 $7,000/柜，单套分摊约 $0.48（5支装分摊约 $0.75）。",
                "4. 美国海关进口关税：按美国海关编码 HTS Code: 9405.42.84.00 或 9405.21.40.00（LED灯具），基础最惠国关税 3.9% + 301条款对华关税 7.5% + 货物处理费(MPF 0.3464%)与港口维护费(HMF 0.125%)，综合关税税率合计为 FOB 货值的 11.87%。单套 $6.20 × 11.87% = $0.74。",
                "5. 港口杂费与美规打托：包含洛杉矶/长滩码头作业费(PierPass)、车架租赁费(Chassis $35/天)，及进入大卖场区域分发中心(DC)必须的 48×40 美规免熏蒸托盘打托缠膜费，单套分摊约 $0.65。",
                "6. 清关代理、Bond 与货运险：包含美国单票报关行清关费(Entry Fee)、年度连续海关担保金(Continuous Bond)、仓至仓国际一切险(All Risks 110% CIF)及长途运输损耗预留，单套合计约 $0.53。",
                "7. 北美准入合规保障：全套取得 FCC Part 15B、RoHS、加州 Prop 65 无铅无毒检测、UL 认证与 UN38.3 MSDS 电池运输安全报告。",
                "8. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 国际运费 + 关税 + 港口打托 + 清关保险；大卖场毛利率 = (MSRP - LDP) / MSRP。"
            ]
        elif is_mirror:
            sample_calcs = [
                [
                    "三折多倍率LED化妆镜 (走量主力款)", "$29.99", "$7.20", 
                    "$0.55", "$0.85", "$0.70", "$0.60", 
                    "$9.90", "$20.09", "67.0%", "Target (Beauty), Ulta Beauty, Walmart, Bed Bath & Beyond"
                ],
                [
                    "台式双面旋转升降放大镜 (微距特写款)", "$39.99", "$9.50", 
                    "$0.70", "$1.13", "$0.80", "$0.67", 
                    "$12.80", "$27.19", "68.0%", "Ulta Beauty, Target (Beauty), Sephora, Kohl's"
                ],
                [
                    "好莱坞大灯泡台式梳妆镜 (专业影楼款)", "$59.99", "$15.50", 
                    "$1.35", "$1.84", "$1.35", "$1.05", 
                    "$21.09", "$38.90", "64.8%", "Sephora, Ulta Beauty, Nordstrom, Target"
                ],
                [
                    "随身便携差旅翻盖折叠镜 (轻巧自用款)", "$19.99", "$4.50", 
                    "$0.35", "$0.53", "$0.45", "$0.37", 
                    "$6.20", "$13.79", "69.0%", "Target, Walmart, TJ Maxx, CVS, Walgreens"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 Target Beauty、Ulta Beauty、Sephora 及 Nordstrom 等北美主流美妆个护渠道，LED 化妆镜类目准入毛利率硬性要求为 65% ~ 70%（覆盖个护端架陈列、试灯体验与损耗）。",
                "2. 建议零售价 (MSRP)：严格锚定美国亚马逊大盘热销第一梯队的实际走量价格带（三折款 $29.99 / 双面升降款 $39.99 / 好莱坞大镜 $59.99 / 便携翻盖款 $19.99）。",
                "3. 海运与内陆干线拖车费：按标准 40HQ 高柜测算。三折化妆镜单台体积约 0.0045 CBM，单柜可装约 14,000 台；中美常态化海运费 + 目的港拖车合计约 $7,000/柜，单台分摊约 $0.55（双面升降款分摊约 $0.70，好莱坞大镜分摊约 $1.35）。",
                "4. 美国海关进口关税：按美国海关编码 HTS Code: 9405.21.40.00 或 7009.92.50.00（带框架玻璃镜/LED镜），基础最惠国关税 3.9% + 301条款对华关税 7.5% + 货物处理费(MPF 0.3464%)与港口维护费(HMF 0.125%)，综合关税税率合计为 FOB 货值的 11.87%。单台 $7.20 × 11.87% = $0.85。",
                "5. 港口杂费与美规打托：包含洛杉矶/长滩码头作业费(PierPass)、车架租赁费(Chassis $35/天)，及进入大卖场区域分发中心(DC)必须的 48×40 美规免熏蒸托盘打托缠膜费，单台分摊约 $0.70。",
                "6. 清关代理、Bond 与货运险：包含美国单票报关行清关费(Entry Fee)、年度连续海关担保金(Continuous Bond)、仓至仓国际一切险(All Risks 110% CIF)及长途运输损耗预留，单台合计约 $0.60。",
                "7. 北美准入合规保障：全套取得 FCC Part 15B、RoHS、加州 Prop 65 无铅无毒检测、UL 认证与 UN38.3 MSDS 锂电池航空/海运安全报告。",
                "8. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 国际运费 + 关税 + 港口打托 + 清关保险；大卖场毛利率 = (MSRP - LDP) / MSRP。"
            ]
        elif is_pillow:
            sample_calcs = [
                [
                    "经典条纹灯芯绒靠垫套 (2件套主力装)", "$18.99", "$3.20", 
                    "$0.25", "$0.38", "$0.35", "$0.30", 
                    "$4.48", "$14.51", "76.4%", "Target (Home / Threshold), HomeGoods, TJ Maxx, Walmart"
                ],
                [
                    "经典条纹灯芯绒靠垫套 (4件套实惠装)", "$29.99", "$5.80", 
                    "$0.45", "$0.69", "$0.50", "$0.41", 
                    "$7.85", "$22.14", "73.8%", "Target, Costco, Sam's Club, HomeGoods"
                ],
                [
                    "7D高蓬松微孔羽绒棉枕芯 (2件真空装)", "$21.99", "$4.80", 
                    "$0.50", "$0.57", "$0.45", "$0.38", 
                    "$6.70", "$15.29", "69.5%", "Target Home, Walmart, HomeGoods, Bed Bath & Beyond"
                ],
                [
                    "7D高蓬松微孔羽绒棉枕芯 (4件真空装)", "$34.99", "$8.50", 
                    "$0.90", "$1.01", "$0.75", "$0.64", 
                    "$11.80", "$23.19", "66.3%", "Costco, Sam's Club, Target, Walmart"
                ],
                [
                    "独立含芯全包饱满沙发抱枕 (2件套成品)", "$29.99", "$6.50", 
                    "$0.65", "$0.77", "$0.55", "$0.48", 
                    "$8.95", "$21.04", "70.2%", "Target, Pottery Barn, HomeGoods, West Elm"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 Target Home、HomeGoods / TJ Maxx、Costco 及 Walmart 等北美主流家居零售商，抱枕与家纺软装类目准入采购毛利率硬性要求为 68% ~ 75%（覆盖高坪效陈列、季节性打折清仓与门店物流损耗）。",
                "2. 建议零售价 (MSRP)：严格锚定美国亚马逊大盘热销第一梯队的实际走量价格带（2件套枕套 $18.99 / 4件套枕套 $29.99 / 2件套枕芯 $21.99 / 4件套枕芯 $34.99 / 含芯成品 $29.99）。",
                "3. 海运与内陆干线拖车费：按标准 40HQ 高柜测算。由于靠垫套与真空压缩枕芯具备极高积载率，单套枕套体积仅约 0.0015 CBM（单柜可装约 35,000 套！）；真空压缩枕芯单套约 0.0035 CBM（单柜可装约 17,000 套）。中美常态化海运费 + 码头提柜送大卖场 DC 仓拖车费合计约 $7,000/柜，2件套枕套单套分摊仅约 $0.25，4件套分摊约 $0.45，真空枕芯分摊约 $0.50~$0.90。",
                "4. 美国海关进口关税：按美国海关税则 HTS Code: 6304.93.00.00（化纤制靠垫/靠垫套）或 9404.90.20.00（枕头/靠垫芯），基础最惠国关税 4.3% ~ 6.0% + 301条款对华关税 7.5% + 货物处理费(MPF 0.3464%)与港口维护费(HMF 0.125%)，综合关税税率合计约为 FOB 货值的 11.87% ~ 12.0%。单套 $3.20 × 11.87% = $0.38。",
                "5. 港口杂费与美规打托：包含洛杉矶/长滩码头作业费(PierPass)、车架租赁费(Chassis $35/天)，及进入大卖场区域分发中心(DC)必须的 48×40 美规免熏蒸托盘打托缠膜费，单套分摊约 $0.35 ~ $0.50。",
                "6. 清关代理、Bond 与货运险：包含美国单票报关行清关费(Entry Fee)、年度连续海关担保金(Continuous Bond)、仓至仓国际一切险(All Risks 110% CIF)及长途运输损耗预留，单套合计约 $0.30 ~ $0.45。",
                "7. 北美准入合规保障：全套取得 OEKO-TEX Standard 100 环保无毒纺织品认证、加州 TB 117-2013 阻燃测试、加州 Prop 65 无偶氮染料检测，并严格按美标缝制法律标签 (Law Label / URN 登记)。",
                "8. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 国际运费 + 关税 + 港口打托 + 清关保险；大卖场毛利率 = (MSRP - LDP) / MSRP。"
            ]
        elif is_home_lamp:
            sample_calcs = [
                [
                    "现代极简触控布艺台灯 (单支走量装)", "$19.99", "$5.50", 
                    "$0.55", "$0.65", "$0.50", "$0.45", 
                    "$7.65", "$12.34", "61.7%", "Target (Threshold), Walmart (Mainstays), Lowe's, Home Depot"
                ],
                [
                    "现代极简触控布艺台灯 (成对2件套盒)", "$39.99", "$10.50", 
                    "$1.10", "$1.25", "$0.80", "$0.65", 
                    "$14.30", "$25.69", "64.2%", "The Home Depot, Lowe's, Target, Costco, Sam's Club"
                ],
                [
                    "经典拉丝金属鼓形罩台灯 (双支装配快充)", "$49.99", "$13.20", 
                    "$1.30", "$1.57", "$0.95", "$0.78", 
                    "$17.80", "$32.19", "64.4%", "The Home Depot, Lowe's, Wayfair, TJ Maxx / HomeGoods"
                ],
                [
                    "美式复古粗陶花瓶台灯 (大平层双支礼盒)", "$74.99", "$18.50", 
                    "$2.20", "$2.20", "$1.30", "$1.00", 
                    "$25.20", "$49.79", "66.4%", "Pottery Barn, Crate & Barrel, HomeGoods, Target (Opalhouse)"
                ],
                [
                    "金属长臂夹子护眼学习台灯 (书房办公单支)", "$24.99", "$6.20", 
                    "$0.50", "$0.74", "$0.50", "$0.45", 
                    "$8.39", "$16.60", "66.4%", "Staples, Office Depot, Target, Walmart, Amazon Hub"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 The Home Depot、Lowe's、Target (Home / Threshold)、Walmart 及 Costco 等北美主流零售商，家居台灯照明类目准入采购毛利率硬性要求为 62% ~ 68%（覆盖走廊端架陈列、通电试灯体验与长途运输退货损耗）。",
                "2. 建议零售价 (MSRP)：严格锚定美国亚马逊大盘热销第一梯队的实际走量价格带（单支触控 $19.99 / 成对触控 $39.99 / 拉丝金属双支 $49.99 / 粗陶花瓶双支 $74.99 / 护眼工作台灯 $24.99）。",
                "3. 海运与内陆干线拖车费：按标准 40HQ 高柜测算。成对双支台灯采用创新 KD（Knock-Down）折叠魔术贴灯罩技术，单箱体积仅约 0.018~0.025 CBM（单柜可装载约 2,800~3,500 套双支彩盒！）。中美常态化海运费 + 码头提柜送大卖场 DC 仓拖车费合计约 $7,000/柜，单支装分摊约 $0.55，成对触控款分摊约 $1.10，重磅粗陶双支款分摊约 $2.20。",
                "4. 美国海关进口关税：按美国海关税则 HTS Code: 9405.21.40.00（LED电气台灯）或 9405.29.80.00（普通台灯），基础最惠国关税 3.9% + 301条款对华关税 7.5% + 货物处理费(MPF 0.3464%)与港口维护费(HMF 0.125%)，综合关税税率合计约为 FOB 货值的 11.87%。成对触控款 $10.50 × 11.87% ≈ $1.25。",
                "5. 港口杂费与美规打托：包含洛杉矶/长滩码头作业费(PierPass)、车架租赁费(Chassis $35/天)，及进入大卖场区域分发中心(DC)必须的 48×40 美规免熏蒸托盘打托缠膜费，单套装分摊约 $0.50 ~ $1.30。",
                "6. 清关代理、Bond 与货运险：包含美国单票报关行清关费(Entry Fee)、年度连续海关担保金(Continuous Bond)、仓至仓国际一切险(All Risks 110% CIF)及长途运输损耗预留，单套装合计约 $0.45 ~ $1.00。",
                "7. 北美准入合规保障：全灯取得 UL 153 / ETL 便携式灯具电气安全认证、FCC Part 15B 电磁兼容合规、加州 Prop 65 无铅无毒检测、加州 CEC Title 20 / DOE 能效合规、E26 陶瓷灯头 UL 496 认证。",
                "8. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 国际运费 + 关税 + 港口打托 + 清关保险；大卖场毛利率 = (MSRP - LDP) / MSRP。"
            ]
        else:
            sample_calcs = [
                [
                    "极简金属细杆吧台灯 (单支走量装)", "$29.99", "$7.50", 
                    "$0.60", "$0.89", "$0.80", "$0.71", 
                    "$10.50", "$19.49", "65.0%", "Target, Home Depot, TJ Maxx"
                ],
                [
                    "极简金属细杆吧台灯 (双支精装礼盒)", "$54.99", "$13.80", 
                    "$1.05", "$1.64", "$1.15", "$0.86", 
                    "$18.50", "$36.49", "66.4%", "Costco, Sam's Club, BJ's"
                ]
            ]
            methodology_notes = [
                "1. 测算基准目标：针对 Target、Home Depot 等欧美主流线下零售大卖场，其家居类目准入采购毛利率硬性要求为 60% ~ 65%。",
                "2. 利润核算公式：预估到岸价(LDP) = FOB出厂价 + 国际运费 + 关税 + 港口打托 + 清关保险；大卖场毛利率 = (MSRP - LDP) / MSRP。"
            ]

    ws_margin.append(margin_headers)
    for col_idx, h in enumerate(margin_headers, 1):
        cell = ws_margin.cell(row=1, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = align_center

    for row_vals in sample_calcs:
        ws_margin.append(row_vals)

    for row in ws_margin.iter_rows(min_row=2, max_row=ws_margin.max_row, min_col=1, max_col=len(margin_headers)):
        for cell in row:
            cell.font = regular_font
            cell.border = border_thin
            if cell.column in [2, 3, 8, 9]:
                cell.alignment = align_right
                cell.font = bold_font
            elif cell.column in [4, 5, 6, 7, 10]:
                cell.alignment = align_center
            else:
                cell.alignment = align_left

    # 附加财务拆解与合规说明
    ws_margin.append([])
    ws_margin.append(["【欧洲线下大卖场 LDP 到岸成本测算口径与参数说明】"])
    note_header_cell = ws_margin.cell(row=ws_margin.max_row, column=1)
    note_header_cell.font = bold_font

    for n_idx, note_text in enumerate(methodology_notes, 1):
        ws_margin.append([note_text])
        cell = ws_margin.cell(row=ws_margin.max_row, column=1)
        cell.font = regular_font

    # 自动调整所有 Sheet 的列宽
    for sheet in wb.worksheets:
        for col in sheet.columns:
            max_len = 0
            col_letter = get_column_letter(col[0].column)
            for cell in col:
                val_str = str(cell.value or "")
                if len(val_str) > max_len and not str(cell.value).startswith("http") and not str(cell.value).startswith("【"):
                    max_len = len(val_str)
            sheet.column_dimensions[col_letter].width = max(max_len + 3, 12)

    out_xlsx_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        wb.save(out_xlsx_path)
        logger.info(f"Excel report saved to {out_xlsx_path.resolve()}")
    except PermissionError:
        import time
        logger.warning(f"File {out_xlsx_path.name} is currently locked by Excel/WPS. Trying retry...")
        time.sleep(1)
        try:
            wb.save(out_xlsx_path)
            logger.info(f"Excel report saved on retry to {out_xlsx_path.resolve()}")
        except PermissionError:
            alt_path = out_xlsx_path.parent / f"{out_xlsx_path.stem}_最新.xlsx"
            wb.save(alt_path)
            logger.warning(f"Saved to alternative path: {alt_path.resolve()}")

def generate_html_report(
    segmented_data: Dict[str, Any],
    insights_data: Dict[str, Any],
    out_html_path: Path,
    category_name: str = "LED吧台灯",
    marketplace: str = "US (Amazon.com)"
):
    """生成完全自包含的昊特赛 (HOWSTODAY) 品牌 VI 规范 HTML 决策大屏看板"""
    total_analyzed = segmented_data.get("total_analyzed", 0)
    avg_price = segmented_data.get("overall_avg_price", 0.0)
    is_de = "DE" in marketplace.upper()
    is_uk = "UK" in marketplace.upper()
    currency_sym = segmented_data.get("currency_symbol", "€" if is_de else ("£" if is_uk else "$"))
    domain = "https://www.amazon.de" if is_de else ("https://www.amazon.co.uk" if is_uk else "https://www.amazon.com")
    market_site_label = "Amazon.de" if is_de else ("Amazon.co.uk" if is_uk else "Amazon.com")

    price_tiers = segmented_data.get("price_tier_stats", {})
    materials = segmented_data.get("material_summary", {})
    shapes = segmented_data.get("shape_summary", {})
    colors = segmented_data.get("color_distribution", {})
    top_niches = segmented_data.get("top_10_niches", [])
    products = segmented_data.get("processed_products", [])

    viability = insights_data.get("viability_assessment", {})
    roadmap = insights_data.get("product_development_roadmap", [])
    bom = insights_data.get("sampling_bom_guidelines", {})
    voc = insights_data.get("voc_avoidance_checklist", [])
    retail_pitch = insights_data.get("retail_buyer_pitch_strategy", {})

    # 图表数据提取
    mat_labels = list(materials.keys())
    mat_shares = [materials[k].get("share_pct", 0) for k in mat_labels]
    shape_labels = list(shapes.keys())
    shape_shares = [shapes[k].get("share_pct", 0) for k in shape_labels]
    tier_labels = list(price_tiers.keys())
    tier_counts = [price_tiers[k].get("count", 0) for k in tier_labels]
    top_colors = sorted(colors.items(), key=lambda x: x[1], reverse=True)[:6]
    color_labels = [c[0].split("/")[0].strip() for c in top_colors]
    color_counts = [c[1] for c in top_colors]

    # 读取内置压缩版 HOWSTODAY 官方透明底 PNG Logo (8.3KB)，以 Base64 内嵌确保单文件离线显示且零变形
    logo_path = Path(__file__).resolve().parent.parent / "references" / "howstoday_logo_orange.png"
    if logo_path.exists():
        logo_b64 = base64.b64encode(logo_path.read_bytes()).decode("ascii")
        logo_data_uri = f"data:image/png;base64,{logo_b64}"
        howstoday_logo_orange = f'<img src="{logo_data_uri}" alt="HOWSTODAY" class="h-7 w-auto object-contain shrink-0 block">'
        howstoday_logo_white = f'<img src="{logo_data_uri}" alt="HOWSTODAY" class="h-5 w-auto object-contain shrink-0 block" style="filter: brightness(0) invert(1);">'
    else:
        howstoday_logo_orange = '<span class="text-xl font-black tracking-tight text-[#EA5504]">HOWS<span class="font-light">TODAY</span></span>'
        howstoday_logo_white = '<span class="text-lg font-black tracking-tight text-white">HOWS<span class="font-light">TODAY</span></span>'

    # HTML 模版组装 (严格遵循昊特赛 HOWSTODAY 品牌 VI：主色 #EA5504，炭黑 #1A1A1A，纯净白/浅灰底)
    html_content = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>HOWSTODAY 昊特赛 | {category_name} - 亚马逊市场洞察与线下选品决策报告</title>
  <!-- Tailwind CSS & Chart.js CDN -->
  <script src="https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4"></script>
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800;900&display=swap" rel="stylesheet">
  <style>
    :root {{
      --ht-orange: #EA5504;
      --ht-orange-dark: #C94600;
      --ht-orange-soft: #FFF4ED;
      --ht-black: #1A1A1A;
      --ht-bg: #F5F6F8;
    }}
    body {{ font-family: 'Inter', 'PingFang SC', 'Microsoft YaHei', -apple-system, BlinkMacSystemFont, sans-serif; background-color: var(--ht-bg); }}
    .ht-section-title {{ border-left: 5px solid #EA5504; padding-left: 12px; }}
  </style>
</head>
<body class="text-[#1A1A1A] antialiased selection:bg-[#EA5504] selection:text-white">

  <!-- 顶部导航条 (HOWSTODAY 白底 + 4px 品牌橙底边) -->
  <header class="sticky top-0 z-50 bg-white border-b-4 border-[#EA5504] shadow-sm">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
      <div class="flex items-center gap-3">
        {howstoday_logo_orange}
        <div class="h-6 w-px bg-slate-300 hidden sm:block"></div>
        <div class="hidden sm:flex flex-col leading-tight">
          <span class="text-[11px] font-black tracking-widest text-[#1A1A1A] uppercase">Global Retail Intelligence</span>
          <span class="text-[9px] tracking-[0.18em] text-slate-400 uppercase">Extraordinary Experience of Home</span>
        </div>
      </div>
      <div class="flex items-center gap-4 text-xs">
        <span class="text-slate-500">Target Marketplace: <strong class="text-[#1A1A1A]">{marketplace}</strong></span>
        <span class="hidden sm:inline-block w-1 h-1 rounded-full bg-[#EA5504]"></span>
        <span class="text-slate-500">Sample Size: <strong class="text-[#1A1A1A]">{total_analyzed} Bestsellers</strong></span>
        <a href="#matrix-section" class="px-3.5 py-1.5 rounded bg-[#EA5504] hover:bg-[#1A1A1A] text-white font-bold uppercase tracking-wider text-[11px] transition-colors">
          View Niche Matrix
        </a>
      </div>
    </div>
  </header>

  <main class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">

    <!-- 报告头图 Banner (炭黑主视觉 + 左侧品牌橙竖条) -->
    <div class="relative overflow-hidden rounded-xl bg-[#1A1A1A] text-white p-8 sm:p-10 shadow-xl border-l-[10px] border-[#EA5504]">
      <div class="relative z-10 max-w-3xl space-y-4">
        <div class="inline-flex items-center gap-2 px-3 py-1 rounded bg-[#EA5504]/20 border border-[#EA5504]/50 text-[#FF8533] text-xs font-bold tracking-wider uppercase">
          <span class="w-2 h-2 rounded-full bg-[#EA5504]"></span> HOWSTODAY B2B Retail Pitch Deck &amp; Product Sourcing Matrix
        </div>
        <h1 class="text-2xl sm:text-4xl font-black tracking-tight text-white">
          {category_name} <span class="text-[#EA5504]">•</span> 亚马逊市场细分与买手决策报告
        </h1>
        <p class="text-sm sm:text-base text-slate-300 leading-relaxed">
          以亚马逊全球热销大盘数据为罗盘，纵向切片材质/形态/场景/功能，提炼真实买家心声（VoC），
          输出 Top 10 赛道机会矩阵、供应链工程打样标准与面向大型商超买手的渠道提案。
        </p>
      </div>
      <div class="absolute right-0 bottom-0 translate-x-12 translate-y-12 w-96 h-96 bg-[#EA5504]/15 rounded-full blur-3xl pointer-events-none"></div>
    </div>

    <!-- 核心大盘指标卡片 -->
    <section class="grid grid-cols-2 lg:grid-cols-4 gap-4 sm:gap-6">
      <div class="bg-white p-5 rounded-xl border border-slate-200 border-t-4 border-t-[#EA5504] shadow-xs hover:shadow-md transition-shadow">
        <span class="text-[11px] font-bold text-slate-500 uppercase tracking-wider">大盘有效分析样本</span>
        <div class="mt-2 flex items-baseline gap-2">
          <span class="text-2xl sm:text-3xl font-black text-[#1A1A1A]">{total_analyzed}</span>
          <span class="text-xs text-slate-500">款热销主力竞品</span>
        </div>
        <div class="mt-2 text-xs text-[#EA5504] font-semibold">覆盖头部高动销 ASIN 矩阵</div>
      </div>
      <div class="bg-white p-5 rounded-xl border border-slate-200 border-t-4 border-t-[#1A1A1A] shadow-xs hover:shadow-md transition-shadow">
        <span class="text-[11px] font-bold text-slate-500 uppercase tracking-wider">品类综合平均售价</span>
        <div class="mt-2 flex items-baseline gap-2">
          <span class="text-2xl sm:text-3xl font-black text-[#1A1A1A]">{currency_sym}{avg_price:.2f}</span>
          <span class="text-xs text-slate-500">走量中位数</span>
        </div>
        <div class="mt-2 text-xs text-slate-600 font-medium">高频出货价格带 {currency_sym}18 - {currency_sym}38</div>
      </div>
      <div class="bg-white p-5 rounded-xl border border-slate-200 border-t-4 border-t-[#1A1A1A] shadow-xs hover:shadow-md transition-shadow">
        <span class="text-[11px] font-bold text-slate-500 uppercase tracking-wider">细分机会赛道数量</span>
        <div class="mt-2 flex items-baseline gap-2">
          <span class="text-2xl sm:text-3xl font-black text-[#1A1A1A]">{len(top_niches)}</span>
          <span class="text-xs text-slate-500">个高潜力细分单元</span>
        </div>
        <div class="mt-2 text-xs text-slate-600 font-medium">涵盖多维形态与功能组合</div>
      </div>
      <div class="bg-[#1A1A1A] p-5 rounded-xl border border-[#1A1A1A] border-t-4 border-t-[#EA5504] shadow-xs hover:shadow-md transition-shadow text-white">
        <span class="text-[11px] font-bold text-slate-400 uppercase tracking-wider">品类战略投入评级</span>
        <div class="mt-2 flex items-baseline gap-2">
          <span class="text-xl sm:text-2xl font-black text-[#EA5504] tracking-wide">HIGH PRIORITY</span>
        </div>
        <div class="mt-2 text-xs text-slate-300">欧美长青家居与节庆高频刚需</div>
      </div>
    </section>

    <!-- Top 10 细分赛道机会矩阵表格 -->
    <section id="matrix-section" class="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
      <div class="p-6 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div class="ht-section-title">
          <div class="flex items-center gap-2">
            <span class="bg-[#EA5504] text-white px-2 py-0.5 text-[10px] font-black tracking-widest uppercase">Section 01</span>
            <h2 class="text-lg font-black text-[#1A1A1A]">
              Top 10 细分赛道机会矩阵 (Niche Opportunity Matrix)
            </h2>
          </div>
          <p class="text-xs text-slate-500 mt-1">按品类份额、动销热度分、均价与竞争饱和度综合测算</p>
        </div>
        <span class="text-xs px-3 py-1 rounded bg-[#FFF4ED] text-[#EA5504] border border-[#FBD2B8] font-mono font-bold">
          Total Analyzed: {len(top_niches)} Niches
        </span>
      </div>

      <div class="overflow-x-auto">
        <table class="w-full text-left text-sm text-slate-600 border-collapse">
          <thead class="bg-[#1A1A1A] text-white text-xs uppercase font-bold">
            <tr>
              <th class="py-3.5 px-4 text-center bg-[#EA5504]">Rank</th>
              <th class="py-3.5 px-4">细分赛道定位 (Material × Shape)</th>
              <th class="py-3.5 px-4 text-center">品类占比</th>
              <th class="py-3.5 px-4 text-right">均价 ({currency_sym})</th>
              <th class="py-3.5 px-4 text-center">平均评分</th>
              <th class="py-3.5 px-4 text-center">热度评分</th>
              <th class="py-3.5 px-4 text-center">竞争饱和度</th>
              <th class="py-3.5 px-4">战略开发建议</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-slate-100">"""

    for item in top_niches:
        rank = item.get("rank", 1)
        rank_badge = "bg-[#EA5504] text-white" if rank == 1 else ("bg-[#1A1A1A] text-white" if rank == 2 else ("bg-[#FF8533] text-white" if rank == 3 else "bg-slate-100 text-slate-700"))
        comp_badge = "bg-[#FFF4ED] text-[#EA5504] border-[#FBD2B8]" if "极高" in item.get("competition", "") else ("bg-white text-[#1A1A1A] border-[#1A1A1A]" if "健康" in item.get("competition", "") else "bg-slate-100 text-slate-700 border-slate-200")
        
        html_content += f"""
            <tr class="hover:bg-[#FFF4ED]/40 transition-colors">
              <td class="py-3.5 px-4 text-center">
                <span class="inline-flex items-center justify-center w-6 h-6 rounded text-xs font-black {rank_badge}">
                  {rank}
                </span>
              </td>
              <td class="py-3.5 px-4 font-bold text-[#1A1A1A]">
                {item.get('title_zh', item.get('niche_key'))}
                <div class="text-[11px] text-slate-400 font-mono font-normal mt-0.5">{item.get('niche_key')}</div>
              </td>
              <td class="py-3.5 px-4 text-center font-bold text-[#1A1A1A]">{item.get('share_pct')}%</td>
              <td class="py-3.5 px-4 text-right font-black text-[#1A1A1A]">{currency_sym}{item.get('avg_price', 0):.2f}</td>
              <td class="py-3.5 px-4 text-center">
                <span class="inline-flex items-center text-xs font-bold text-[#EA5504]">★ {item.get('avg_rating', 0)}</span>
              </td>
              <td class="py-3.5 px-4 text-center font-black text-[#EA5504]">{item.get('heat_score')}</td>
              <td class="py-3.5 px-4 text-center">
                <span class="text-xs px-2.5 py-0.5 rounded border {comp_badge} font-semibold">
                  {item.get('competition')}
                </span>
              </td>
              <td class="py-3.5 px-4 text-xs font-medium text-slate-700">{item.get('verdict')}</td>
            </tr>"""

    html_content += """
          </tbody>
        </table>
      </div>
    </section>

    <!-- 图表分析大屏 (2x2 Grid) -->
    <section class="grid grid-cols-1 md:grid-cols-2 gap-6">
      <div class="bg-white p-6 rounded-xl border border-slate-200 shadow-xs">
        <h3 class="text-sm font-black text-[#1A1A1A] mb-4 ht-section-title uppercase tracking-tight">
          材质大类占比分布 <span class="text-xs font-normal text-slate-400 ml-1">Material Share</span>
        </h3>
        <div class="h-64 flex items-center justify-center">
          <canvas id="matChart"></canvas>
        </div>
      </div>
      <div class="bg-white p-6 rounded-xl border border-slate-200 shadow-xs">
        <h3 class="text-sm font-black text-[#1A1A1A] mb-4 ht-section-title uppercase tracking-tight">
          形态与款式分布 <span class="text-xs font-normal text-slate-400 ml-1">Shape &amp; Style Share</span>
        </h3>
        <div class="h-64 flex items-center justify-center">
          <canvas id="shapeChart"></canvas>
        </div>
      </div>
      <div class="bg-white p-6 rounded-xl border border-slate-200 shadow-xs">
        <h3 class="text-sm font-black text-[#1A1A1A] mb-4 ht-section-title uppercase tracking-tight">
          价格梯度走量区间 <span class="text-xs font-normal text-slate-400 ml-1">Price Tier Distribution</span>
        </h3>
        <div class="h-64 flex items-center justify-center">
          <canvas id="tierChart"></canvas>
        </div>
      </div>
      <div class="bg-white p-6 rounded-xl border border-slate-200 shadow-xs">
        <h3 class="text-sm font-black text-[#1A1A1A] mb-4 ht-section-title uppercase tracking-tight">
          主流热销配色偏好 <span class="text-xs font-normal text-slate-400 ml-1">Top Color Distribution</span>
        </h3>
        <div class="h-64 flex items-center justify-center">
          <canvas id="colorChart"></canvas>
        </div>
      </div>
    </section>

    <!-- 战略建议与打样指南 -->
    <section class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <!-- 推荐开发产品组合 -->
      <div class="bg-white p-6 rounded-xl border border-slate-200 shadow-xs space-y-4">
        <div class="ht-section-title border-b border-slate-100 pb-3">
          <span class="bg-[#EA5504] text-white px-2 py-0.5 text-[10px] font-black tracking-widest uppercase">Section 02</span>
          <h3 class="text-base font-black text-[#1A1A1A] mt-1">
            重点产品开发路线 (Product Development Roadmap)
          </h3>
        </div>
        <div class="space-y-4">"""

    for r in roadmap:
        html_content += f"""
          <div class="p-4 rounded-lg bg-[#FAFAFA] border border-slate-200 border-l-4 border-l-[#EA5504] space-y-2">
            <div class="flex items-center justify-between">
              <span class="text-[11px] font-black px-2.5 py-0.5 rounded bg-[#EA5504] text-white uppercase tracking-wider">{r.get('priority')}</span>
              <span class="text-xs font-black text-[#1A1A1A]">MSRP: {r.get('target_msrp')}</span>
            </div>
            <h4 class="text-sm font-black text-[#1A1A1A]">{r.get('niche_name')}</h4>
            <p class="text-xs text-slate-600 leading-relaxed"><strong class="text-[#1A1A1A]">目标人群：</strong>{r.get('target_audience')}</p>
            <p class="text-xs text-slate-600 leading-relaxed"><strong class="text-[#1A1A1A]">核心规格：</strong>{r.get('key_specs')}</p>
            <p class="text-xs text-slate-600 leading-relaxed"><strong class="text-[#1A1A1A]">配色方案：</strong>{r.get('color_combo')}</p>
            <div class="pt-1 text-[11px] text-[#EA5504] font-semibold">💡 战略考量：{r.get('strategic_rationale')}</div>
          </div>"""

    html_content += """
        </div>
      </div>

      <!-- 真实买家痛点 (VoC) 与避坑清单 -->
      <div class="bg-white p-6 rounded-xl border border-slate-200 shadow-xs space-y-4">
        <div class="ht-section-title border-b border-slate-100 pb-3">
          <span class="bg-[#1A1A1A] text-white px-2 py-0.5 text-[10px] font-black tracking-widest uppercase">Section 03</span>
          <h3 class="text-base font-black text-[#1A1A1A] mt-1">
            真实买家心声 (VoC) 避坑与工程解决方案
          </h3>
        </div>
        <div class="space-y-3">"""

    for v in voc:
        html_content += f"""
          <div class="p-3.5 rounded-lg bg-[#FFF4ED]/60 border border-[#FBD2B8] space-y-1.5">
            <div class="text-xs font-black text-[#C94600] flex items-center gap-1.5">
              <span>■</span> {v.get('pain_point')}
            </div>
            <div class="text-xs text-slate-600"><strong class="text-[#1A1A1A]">根因分析：</strong>{v.get('root_cause')}</div>
            <div class="text-xs text-[#1A1A1A] bg-white p-2.5 rounded border border-slate-200 font-medium">
              <span class="text-[#EA5504] font-black">✓ 工程改善方案：</span>{v.get('engineering_fix')}
            </div>
          </div>"""

    html_content += """
        </div>
      </div>
    </section>

    <!-- 供应链工程打样 BOM 规范 -->
    <section class="bg-white p-6 rounded-xl border border-slate-200 shadow-xs space-y-6">
      <div class="border-b border-slate-100 pb-4 ht-section-title">
        <span class="bg-[#EA5504] text-white px-2 py-0.5 text-[10px] font-black tracking-widest uppercase">Section 04</span>
        <h3 class="text-base font-black text-[#1A1A1A] mt-1">
          供应链打样与工程验收 BOM 规范 (Engineering Sampling Guidelines)
        </h3>
        <p class="text-xs text-slate-500 mt-1">直接作为 HOWSTODAY 打样确认书（Sample Approval Sheet）技术附件向工厂下达</p>
      </div>

      <div class="grid grid-cols-1 md:grid-cols-2 gap-6">"""

    sec_labels = {
        "mechanical_and_materials": "1. 结构与材质规范 (Mechanical & Materials)",
        "electrical_and_battery": "2. 电气与电池方案 (Electrical & Battery)",
        "optics_and_light": "3. 光学与显色要求 (Optics & Lighting)",
        "environmental_rating": "4. 环境耐候与可靠性 (Reliability Testing)"
    }
    for sec_key, sec_title in sec_labels.items():
        items = bom.get(sec_key, [])
        html_content += f"""
        <div class="rounded-lg border border-slate-200 overflow-hidden">
          <div class="bg-[#1A1A1A] px-4 py-2.5 text-xs font-bold text-white border-b-2 border-[#EA5504]">
            {sec_title}
          </div>
          <div class="divide-y divide-slate-100">"""
        for itm in items:
            html_content += f"""
            <div class="p-3.5 text-xs space-y-1">
              <div class="font-bold text-[#1A1A1A]">{itm.get('part')}</div>
              <div class="text-slate-600"><span class="text-slate-400">推荐规格:</span> {itm.get('spec')}</div>
              <div class="text-[#EA5504] font-medium"><span class="text-slate-400 font-normal">验收标准:</span> {itm.get('standard')}</div>
            </div>"""
        html_content += """
          </div>
        </div>"""

    html_content += """
      </div>
    </section>"""

    target_region_title = "欧洲" if is_de else "北美"
    if "化妆镜" in category_name:
        target_channels_desc = "适用于向 dm, Rossmann, Müller, Douglas, Galeria 及 TK Maxx 渠道提案" if is_de else "适用于向 Target Beauty, Sephora, Ulta Beauty, Walmart 及精品买手渠道提案"
    elif "蜡烛" in category_name:
        target_channels_desc = "适用于向 Depot, Nanu-Nana, Butlers, Galeria 及 OBI 渠道提案" if is_de else "适用于向 Target Home, TJ Maxx, HomeGoods, Kirkland's 及节日礼品买手提案"
    elif "抱枕" in category_name:
        target_channels_desc = "适用于向 IKEA 宜家, JYSK, Bauhaus 宝豪斯, Galeria Kaufhof, XXXLutz, Depot 及 TK Maxx DE 渠道提案" if is_de else "适用于向 Target Home, HomeGoods, TJ Maxx, Costco, Walmart 及 Pottery Barn 渠道提案"
    elif "收纳" in category_name or "storage" in category_name.lower():
        target_channels_desc = "适用于向 Bauhaus 宝豪斯, OBI 欧倍德, Hornbach, Galeria Kaufhof, TK Maxx, Depot 及 Butlers 等欧洲建材商超与节庆百货渠道提案" if is_de else "适用于向 Target, Home Depot, Lowe's, Walmart, Costco 及 The Container Store 渠道提案"
    elif "台灯" in category_name:
        target_channels_desc = "适用于向 Bauhaus, OBI, Hornbach, Galeria 及全欧建材家居渠道提案" if is_de else "适用于向 The Home Depot, Lowe's, Target Home, Walmart, Costco 及 Pottery Barn 渠道提案"
    else:
        target_channels_desc = "适用于向 Bauhaus 宝豪斯, OBI 欧倍德, Hornbach, Metro 麦德龙, Galeria 及全欧连锁餐饮酒吧集采渠道提案" if is_de else "适用于向 Target, Home Depot, Costco, Walmart, TJ Maxx / HomeGoods 及北美餐饮集采渠道提案"

    html_content += f"""
    <!-- 线下零售商买手提案策略 (HOWSTODAY 炭黑商务模块) -->
    <section class="bg-[#1A1A1A] text-white p-6 sm:p-8 rounded-xl shadow-xl border-t-4 border-[#EA5504] space-y-6">
      <div class="border-b border-white/10 pb-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div>
          <span class="bg-[#EA5504] text-white px-2 py-0.5 text-[10px] font-black tracking-widest uppercase">Section 05</span>
          <h3 class="text-lg font-black mt-1.5 text-white">
            面向{target_region_title}主流线下零售大卖场买手提案 (Retail Buyer Pitch Strategy)
          </h3>
          <p class="text-xs text-slate-400 mt-1">{target_channels_desc}</p>
        </div>
      </div>

      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">"""

    for pillar in retail_pitch.get("pitch_pillars", []):
        html_content += f"""
        <div class="p-4 rounded-lg bg-white/5 border border-white/10 hover:border-[#EA5504]/60 transition-colors space-y-2">
          <h4 class="text-sm font-black text-[#EA5504]">{pillar.get('pillar')}</h4>
          <p class="text-xs text-slate-300 leading-relaxed whitespace-pre-line">{pillar.get('content')}</p>
        </div>"""

    html_content += f"""
      </div>
      <div class="p-4 rounded-lg bg-[#EA5504]/15 border border-[#EA5504]/40 text-xs text-orange-100">
        <strong class="text-[#FF8533]">■ 陈列与包装建议：</strong>{retail_pitch.get('merchandising_tips', '')}
      </div>
    </section>

    <!-- 竞品全景瀑布流卡片 (支持按细分赛道筛选) -->
    <section class="space-y-6">
      <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-4">
        <div class="ht-section-title">
          <span class="bg-[#EA5504] text-white px-2 py-0.5 text-[10px] font-black tracking-widest uppercase">Section 06</span>
          <h2 class="text-lg font-black text-[#1A1A1A] mt-1">
            全量竞品详情库 (Competitor Benchmark Gallery - {len(products)} Items)
          </h2>
          <p class="text-xs text-slate-500 mt-1">点击标签可快速筛选对应细分赛道，卡片直达 {marketplace} 真实详情页</p>
        </div>
        
        <!-- 细分筛选 Tab 栏 -->
        <div class="flex flex-wrap gap-1.5" id="niche-filter-tabs">
          <button onclick="filterNiche('all')" class="niche-tab-btn px-3 py-1.5 rounded text-xs font-bold bg-[#EA5504] text-white cursor-pointer transition-all" data-target="all">
            All ({len(products)})
          </button>"""

    for n_idx, n_item in enumerate(top_niches[:6], 1):
        n_id = f"niche-group-{n_idx}"
        n_title = n_item.get("title_zh", "").split("(")[0].strip()
        html_content += f"""
          <button onclick="filterNiche('{n_id}')" class="niche-tab-btn px-3 py-1.5 rounded text-xs font-semibold bg-white border border-slate-200 text-[#1A1A1A] hover:border-[#EA5504] hover:text-[#EA5504] cursor-pointer transition-all" data-target="{n_id}">
            #{n_idx} {n_title}
          </button>"""

    html_content += """
        </div>
      </div>

      <!-- 卡片网格列表 -->
      <div id="product-cards-container" class="space-y-10">"""

    for n_idx, n_item in enumerate(top_niches, 1):
        n_key = n_item.get("niche_key", "")
        n_title = n_item.get("title_zh", n_key)
        n_rank = n_item.get("rank", n_idx)
        n_share = n_item.get("share_pct", 0)
        n_avg_p = n_item.get("avg_price", 0)
        n_verdict = n_item.get("verdict", "")
        n_id = f"niche-group-{n_idx}"

        matched_prods = [
            p for p in products 
            if f"{p.get('material_seg', '')} - {p.get('shape_seg', '')}" == n_key
        ]

        if not matched_prods:
            continue

        matched_prods.sort(
            key=lambda p: (
                parse_sales_num(p.get("monthly_sales_badge", "")),
                p.get("reviews_count", 0),
                p.get("rating", 0.0)
            ),
            reverse=True
        )

        display_prods = matched_prods[:8]

        html_content += f"""
        <div class="niche-section-block" id="{n_id}">
          <div class="flex flex-col sm:flex-row sm:items-center justify-between pb-3 mb-4 border-b-2 border-[#1A1A1A] gap-2">
            <div class="flex items-center gap-2.5">
              <span class="w-7 h-7 rounded bg-[#EA5504] text-white font-black text-xs flex items-center justify-center shadow-xs">
                #{n_rank}
              </span>
              <div>
                <h3 class="text-base font-black text-[#1A1A1A]">{n_title}</h3>
                <span class="text-xs text-slate-400 font-mono">{n_key}</span>
              </div>
            </div>
            <div class="flex items-center gap-2.5 text-xs flex-wrap">
              <span class="px-2.5 py-1 rounded bg-white border border-slate-200 text-slate-700 font-medium">类目占比: <strong class="text-[#1A1A1A]">{n_share}%</strong></span>
              <span class="px-2.5 py-1 rounded bg-[#FFF4ED] border border-[#FBD2B8] text-[#EA5504] font-medium">均价: <strong>{currency_sym}{n_avg_p:.2f}</strong></span>
              <span class="px-2.5 py-1 rounded bg-[#1A1A1A] text-white font-semibold">{n_verdict}</span>
            </div>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">"""

        for p in display_prods:
            asin = p.get("asin", "")
            title = p.get("title", "")
            clean_title = translate_german_to_english(title)
            price = p.get("price", 0.0)
            orig_price = p.get("original_price", 0.0)
            rating = p.get("rating", 4.4)
            reviews = p.get("reviews_count", 0)
            badge = p.get("monthly_sales_badge", "")
            clean_badge = translate_german_to_english(badge)
            img_src = p.get("image_url") or "https://via.placeholder.com/200x200?text=Product"
            amz_url = f"{domain}/dp/{asin}"
            sales_badge_html = f"<span class='text-[10px] px-2 py-0.5 rounded font-bold bg-[#FFF4ED] text-[#EA5504] border border-[#FBD2B8] inline-flex items-center gap-1'>🔥 {clean_badge}</span>" if clean_badge else ""
            discount_html = f"<span class='text-[10px] line-through text-slate-400'>{currency_sym}{orig_price:.2f}</span>" if orig_price > price else ""
            multipack_badge = "<span class='text-[10px] px-1.5 py-0.5 rounded bg-[#1A1A1A] text-white font-semibold'>Multi-Pack</span>" if p.get("is_multipack") else ""

            # 比较优势标签 (统一收束到 HOWSTODAY 暖橙/炭黑/中性商务色板)
            comp_tags = p.get("comparative_tags", [])
            tags_html = ""
            for tag in comp_tags:
                if "5K+" in tag or "2K+" in tag or "Leader" in tag or "Top Seller" in tag:
                    tag_cls = "bg-[#EA5504] text-white border-[#EA5504]"
                elif "Value" in tag or "Below" in tag or "Killer" in tag or "折算" in tag:
                    tag_cls = "bg-[#FFF4ED] text-[#C94600] border-[#FBD2B8]"
                elif "Moat" in tag or "Trust" in tag or "Rating" in tag:
                    tag_cls = "bg-[#1A1A1A] text-white border-[#1A1A1A]"
                elif "Lithium" in tag or "Battery" in tag or "Rechargeable" in tag or "USB-C" in tag or "2000mAh" in tag:
                    tag_cls = "bg-white text-[#EA5504] border-[#EA5504]"
                elif "Premium" in tag or "Benchmark" in tag:
                    tag_cls = "bg-[#1A1A1A] text-[#FF8533] border-[#1A1A1A]"
                else:
                    tag_cls = "bg-slate-100 text-slate-700 border-slate-200"
                tags_html += f"<span class='inline-flex items-center text-[10px] px-2 py-0.5 rounded font-semibold border {tag_cls}'>{tag}</span>"

            comparative_tags_block = f"""
            <div class="mt-2 mb-2 flex flex-wrap gap-1.5 min-h-[46px] content-start">
              {tags_html}
            </div>"""

            pack_cnt = p.get("pack_count", 1)
            unit_price_info = f"<span class='text-[10px] font-medium text-slate-500'>({currency_sym}{p.get('unit_price', price):.2f} / unit)</span>" if pack_cnt > 1 else ""

            html_content += f"""
            <div class="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-2xs hover:shadow-md transition-all duration-200 flex flex-col justify-between p-3.5 hover:border-[#EA5504] group">
              <div>
                <!-- 产品主图超链接 -->
                <a href="{amz_url}" target="_blank" rel="noopener noreferrer" class="block h-48 bg-[#FAFAFA] rounded-lg overflow-hidden flex items-center justify-center p-2 mb-3 relative group/img">
                  <img src="{img_src}" alt="{clean_title[:40]}" class="max-h-full max-w-full object-contain group-hover/img:scale-105 transition-transform duration-300" loading="lazy">
                  <span class="absolute top-2 right-2 bg-[#1A1A1A]/85 hover:bg-[#EA5504] text-white text-[10px] font-bold px-2 py-0.5 rounded opacity-0 group-hover:opacity-100 transition-opacity">
                    View on {market_site_label} ↗
                  </span>
                </a>

                <!-- 价格与月销标签 -->
                <div class="flex items-center justify-between gap-1 mb-1.5">
                  <div class="flex items-baseline gap-1.5">
                    <span class="text-base font-black text-[#1A1A1A]">{currency_sym}{price:.2f}</span>
                    {discount_html}
                    {unit_price_info}
                  </div>
                  {multipack_badge}
                </div>

                {sales_badge_html}

                <!-- 产品标题链接 -->
                <h4 class="text-xs font-semibold text-slate-800 line-clamp-2 mt-2 mb-1.5 group-hover:text-[#EA5504] transition-colors">
                  <a href="{amz_url}" target="_blank" rel="noopener noreferrer" title="{title}">
                    {clean_title}
                  </a>
                </h4>

                <!-- 同类横向比较优势标签 -->
                {comparative_tags_block}
              </div>

              <div class="pt-2.5 border-t border-slate-100 space-y-2">
                <div class="flex items-center justify-between text-[11px] text-slate-500">
                  <span class="font-bold text-[#EA5504]">★ {rating} <span class="text-slate-400 font-normal">({reviews:,} reviews)</span></span>
                  <span class="font-mono text-[10px] text-slate-400">{asin}</span>
                </div>

                <!-- 直达亚马逊商品详情页按钮 -->
                <a href="{amz_url}" target="_blank" rel="noopener noreferrer" 
                   class="block w-full text-center py-1.5 px-2.5 bg-slate-100 hover:bg-[#EA5504] text-[#1A1A1A] hover:text-white rounded text-xs font-bold transition-colors">
                  View on {market_site_label} ↗
                </a>
              </div>
            </div>"""

        html_content += """
          </div>
        </div>"""

    html_content += """
      </div>
    </section>

    <!-- Tab 交互脚本 -->
    <script>
      function filterNiche(targetId) {
        document.querySelectorAll('.niche-tab-btn').forEach(btn => {
          if (btn.getAttribute('data-target') === targetId) {
            btn.classList.remove('bg-white', 'border', 'border-slate-200', 'text-[#1A1A1A]');
            btn.classList.add('bg-[#EA5504]', 'text-white');
          } else {
            btn.classList.remove('bg-[#EA5504]', 'text-white');
            btn.classList.add('bg-white', 'border', 'border-slate-200', 'text-[#1A1A1A]');
          }
        });

        const blocks = document.querySelectorAll('.niche-section-block');
        if (targetId === 'all') {
          blocks.forEach(b => b.style.display = 'block');
        } else {
          blocks.forEach(b => {
            if (b.id === targetId) {
              b.style.display = 'block';
            } else {
              b.style.display = 'none';
            }
          });
        }
      }
    </script>

  </main>

  <!-- 昊特赛 HOWSTODAY 品牌页脚 -->
  <footer class="bg-[#1A1A1A] text-slate-400 border-t-4 border-[#EA5504] mt-12">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs">
      <div class="flex items-center gap-3">
        """ + howstoday_logo_white + """
        <span class="h-4 w-px bg-white/20 hidden sm:inline-block"></span>
        <span class="text-slate-300 font-medium">宁波昊特赛进出口有限公司 · HOWSTODAY GLOBAL</span>
      </div>
      <div class="text-center sm:text-right space-y-1">
        <div class="text-[11px] tracking-widest uppercase text-[#FF8533] font-semibold">EXTRAORDINARY EXPERIENCE OF HOME</div>
        <div class="text-[11px] text-slate-500">Data Source: """ + market_site_label + """ Realtime Playwright Scraper • www.howstoday.com</div>
      </div>
    </div>
  </footer>
"""

    mat_labels_js = json.dumps(mat_labels, ensure_ascii=False)
    mat_shares_js = json.dumps(mat_shares)
    shape_labels_js = json.dumps(shape_labels, ensure_ascii=False)
    shape_shares_js = json.dumps(shape_shares)
    tier_labels_js = json.dumps(tier_labels, ensure_ascii=False)
    tier_counts_js = json.dumps(tier_counts)
    color_labels_js = json.dumps(color_labels, ensure_ascii=False)
    color_counts_js = json.dumps(color_counts)

    html_content += f"""
  <!-- 初始化图表 JS (HOWSTODAY 品牌色板) -->
  <script>
    document.addEventListener("DOMContentLoaded", function() {{
      var matCanvas = document.getElementById('matChart');
      if (matCanvas) {{
        new Chart(matCanvas, {{
          type: 'doughnut',
          data: {{
            labels: {mat_labels_js},
            datasets: [{{
              data: {mat_shares_js},
              backgroundColor: ['#EA5504', '#1A1A1A', '#FF8533', '#64748B', '#F59E0B', '#CBD5E1'],
              borderWidth: 2,
              borderColor: '#FFFFFF'
            }}]
          }},
          options: {{
            responsive: true,
            maintainAspectRatio: false,
            plugins: {{ legend: {{ position: 'bottom', labels: {{ boxWidth: 12, font: {{ size: 11 }} }} }} }}
          }}
        }});
      }}

      var shapeCanvas = document.getElementById('shapeChart');
      if (shapeCanvas) {{
        new Chart(shapeCanvas, {{
          type: 'doughnut',
          data: {{
            labels: {shape_labels_js},
            datasets: [{{
              data: {shape_shares_js},
              backgroundColor: ['#EA5504', '#1A1A1A', '#F97316', '#475569', '#D97706', '#94A3B8'],
              borderWidth: 2,
              borderColor: '#FFFFFF'
            }}]
          }},
          options: {{
            responsive: true,
            maintainAspectRatio: false,
            plugins: {{ legend: {{ position: 'bottom', labels: {{ boxWidth: 12, font: {{ size: 11 }} }} }} }}
          }}
        }});
      }}

      var tierCanvas = document.getElementById('tierChart');
      if (tierCanvas) {{
        new Chart(tierCanvas, {{
          type: 'bar',
          data: {{
            labels: {tier_labels_js},
            datasets: [{{
              label: '商品数量 (Count)',
              data: {tier_counts_js},
              backgroundColor: '#EA5504',
              hoverBackgroundColor: '#C94600',
              borderRadius: 4
            }}]
          }},
          options: {{
            responsive: true,
            maintainAspectRatio: false,
            plugins: {{ legend: {{ display: false }} }},
            scales: {{
              y: {{ beginAtZero: true, grid: {{ color: '#F1F5F9' }} }},
              x: {{ grid: {{ display: false }} }}
            }}
          }}
        }});
      }}

      var colorCanvas = document.getElementById('colorChart');
      if (colorCanvas) {{
        new Chart(colorCanvas, {{
          type: 'bar',
          data: {{
            labels: {color_labels_js},
            datasets: [{{
              label: '商品数 (Count)',
              data: {color_counts_js},
              backgroundColor: '#1A1A1A',
              hoverBackgroundColor: '#EA5504',
              borderRadius: 4
            }}]
          }},
          options: {{
            responsive: true,
            maintainAspectRatio: false,
            plugins: {{ legend: {{ display: false }} }},
            scales: {{
              y: {{ beginAtZero: true, grid: {{ color: '#F1F5F9' }} }},
              x: {{ grid: {{ display: false }} }}
            }}
          }}
        }});
      }}
    }});
  </script>
</body>
</html>
"""

    out_html_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_html_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    logger.info(f"HTML report generated at {out_html_path.resolve()}")

def main():
    parser = argparse.ArgumentParser(description="Report Generator for Amazon Insights")
    parser.add_argument("--segmented", type=str, default="segmented_products.json", help="Segmented products JSON")
    parser.add_argument("--insights", type=str, default="retail_insights.json", help="Retail insights JSON")
    parser.add_argument("--out-dir", type=str, default="d:/我的APP/临时文件", help="Output directory for reports")
    parser.add_argument("--name", type=str, default="LED化妆镜_德国站", help="Category name")
    parser.add_argument("--marketplace", type=str, default="DE (Amazon.de)", help="Marketplace")
    args = parser.parse_args()

    seg_file = Path(args.segmented)
    ins_file = Path(args.insights)
    out_dir = Path(args.out_dir)

    with open(seg_file, "r", encoding="utf-8") as f:
        seg_data = json.load(f)
    with open(ins_file, "r", encoding="utf-8") as f:
        ins_data = json.load(f)

    html_out = out_dir / f"{args.name}_品类细分与线下选品决策报告.html"
    excel_out = out_dir / f"{args.name}_竞品与打样参数矩阵.xlsx"

    generate_excel_report(seg_data, ins_data, excel_out, marketplace=args.marketplace)
    generate_html_report(seg_data, ins_data, html_out, category_name=args.name, marketplace=args.marketplace)

if __name__ == "__main__":
    main()
