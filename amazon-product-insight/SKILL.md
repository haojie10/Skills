---
name: amazon-product-insight
description: |
  亚马逊品类热销分析与线下零售选品决策技能。以亚马逊全球站点（US/DE/UK/FR等）为市场风向标，
  进行品类多维深度向下细分（材质/造型/场景/供电等），输出 Top 10 细分赛道机会矩阵、
  买家心声（VoC）痛点提炼、供应链打样配置建议及面向线下零售商（Target/Home Depot/Costco/连锁餐饮买手）的渠道提案报告。
  触发条件：
  - 用户提到「亚马逊选品」「品类调研」「热销分析」「竞品分析」「VoC分析」「吧台灯调研」
  - 用户希望通过亚马逊数据指导产品开发、打样选型或线下大卖场/零售商提案
  - 用户需要导出特定品类的细分排行榜、交互式选品看板（HTML）或对比参数表（Excel）
---

# Amazon Product & Category Insight (亚马逊选品与品类趋势洞察)

## 一、 技能核心定位与商业逻辑

将亚马逊全球热销数据作为产品研发与消费需求的“温度计”，但**最终商业落地导向为海外线下大型零售商（Target, Home Depot, Costco, TJ Maxx）、连锁餐饮及工程集采买手**。
在方案设计与交付输出中，严格遵守以下业务准则：
1. **区分国家站点**：必须明确目标站点（US/DE/UK/FR/JP），不同站点的审美风格、定价带与合规认证要求存在显著差异；
2. **多维深度向下细分**：拒绝粗颗粒度泛品类分析，必须按**材质、造型形态、使用场景、供电方案**四维向下切片，找出真正具有高回报潜力的 Top 10 细分赛道；
3. **真实比较优势（Comparative Advantage）**：竞品卖点分析必须是**同细分类目内部 peers 的横向相对对比**，坚决剔除同质化的“门槛功能（如提手款标自带提手、双支装标成对礼盒）”，直接呈现价格击穿、超规续航、断层动销与评价壁垒等真正的比较优势标签；
4. **大卖场分销利润倒推（Target Costing）**：基于线下零售大卖场 **60% ~ 65% 的准入门槛毛利率**，结合集装箱 CBM 积载模型与美国海关 HTS 关税税率，严密推导从 **FOB 出厂价到到岸完税价 (LDP / Landed Cost)** 的完整财务账。

---

## 二、 完整标准化工作流 (SOP)

```
[步骤 1: 确定站点与品类词] ──> [步骤 2: Playwright 100+ 样本抗反爬并发采集]
                                                │
[步骤 4: 细分赛道内横向比较优势与排序] <── [步骤 3: 四维向下聚类与 Top10 赛道机会矩阵]
        │
[步骤 5: 供应链 BOM 打样避坑推导] ──> [步骤 6: 线下大卖场分销利润与 LDP 成本拆解]
                                                │
                                    [步骤 7: 生成双交付物 (HTML + Excel)]
```

### 第一步：明确调研参数与关联词矩阵
- 明确国家站点（默认 `US (Amazon.com)`）；
- 构建品类核心词与衍生场景词矩阵（如针对吧台灯：`cordless table lamp bar` + `rechargeable table lamp for restaurant` + `cordless bar lamp`），确保覆盖全景款式。

### 第二步：Playwright 真实指纹并发采集与数据清洗
- 调用 `scripts/amazon_crawler.py`；
- 采用真实 Chromium 浏览器内核注入 stealth 防检测脚本，绕过 TLS/JA3 指纹检测与验证码；
- **并发检索与去重**：通过多 Query 矩阵并发检索，按 ASIN 内存去重，**将样本容量稳定扩充至 100 款真实热销商品**；
- **数据字段清洗与校验规范**：
  - **月销标签 (Monthly Sales Badge)**：直接抓取亚马逊官方购买标签（如 `"5K+ bought in past month"`、`"2K+ bought"`）；
  - **评价总数 (Reviews Count)**：**必须严格支持 `K / M` 缩写换算**（如 `1.7K` 必须换算为整型 `1700`，`4.6K` 换算为 `4600`，杜绝正则只截取首位数字的缺陷）；
  - **包装规格与单支折算价**：识别是否为 2-pack / 4-pack，自动推导折合单支采购价格。

### 第三步：四维向下深度细分与 Top 10 排行榜
- 调用 `scripts/category_segmenter.py`；
- 结合 `references/segmentation_rules.json` 进行四维切片：
  - **材质**：铝合金/金属阳极氧化、复古原木、水晶/透光亚克力、陶瓷/树脂微雕、ABS塑料；
  - **造型风格**：极简细杆柱灯、复古小蘑菇台灯、手提折叠吧台灯、复古煤油风灯造型、几何切面灯；
  - **使用场景**：商用清吧/西餐厅、露天庭院/户外野奢露营、居家床头氛围；
  - **供电方案**：高配大容量电芯 (5000mAh+)、标准电芯 (2000-4000mAh)、带磁吸快充底座。
- 计算 Top 10 细分赛道综合机会分：覆盖品类占比、均价、平均星级与战略开发建议。

### 第四步：细分赛道内横向比较优势算法 (Comparative Advantage Tagging)
- **严格在所属细分赛道内部横向比较**：
  1. **价格比较优势**：对比同赛道内部均价与单支折算价，输出如 `💰 单支折算仅$9.99 (击穿同类均价)`、`💰 低于同类均价44% (极致价格杀手)`、或 `👑 同类高溢价走量标杆`；
  2. **超规电芯优势**：仅当明确优于同类常规配置时呈现，如 `🔋 5000mAh (商用高续航电芯)`、`🔋 6000mAh (同类顶配大电芯)`；
  3. **动销统治力优势**：结合官方月销标签，输出 `🏆 月销5K+ (同类断层顶流)`、`🔥 月销2K+ (同类头牌动销)`；
  4. **历史评价壁垒**：结合真实评论总数，输出 `⭐ 3000+条评价壁垒`、`🛡️ 千条好评护城河`；
- **视觉陈列规范**：
  - 卡片上只呈现 2~3 个彩色胶囊标签（Pill Tags）；
  - **彻底剔除后方任何冗余复读的描述长句**。

### 第五步：线下分销利润测算与 LDP 到岸成本模型
- 调用 `scripts/retail_pitch_advisor.py`；
- 依据 `references/retail_buyer_framework.md` 中的五大固定成本模块，完成精确测算：
  1. **建议零售价 (MSRP)**：锚定大盘主流动销价格带（如单支 $29.99 / 双支 $54.99）；
  2. **大卖场门槛毛利**：锁定 **60% ~ 65%** 毛利率；
  3. **五大分摊成本明细**：
     - ① 海运与内陆干线拖车费（按 40HQ 柜容积 65 CBM 积载模型折算，单支约 $0.60）；
     - ② 美国海关综合关税（HTS 9405.21，基础关税 3.9% + 301条款 7.5% + MPF/HMF 0.47% = **11.87%**）；
     - ③ 目的港杂费与美规打托缠膜（PierPass、Chassis车架租赁、48×40 美规免熏蒸木托盘打托缠膜，单支约 $0.80）；
     - ④ 进口清关、Continuous Bond 与海运仓至仓一切险（单支约 $0.71）；
  4. **最终预估到岸完税价 (LDP)**：FOB $7.50 $\longrightarrow$ LDP $10.50（大卖场毛利率 65.0%）。

### 第六步：双交付物生成与交付（严格遵循昊特赛 HOWSTODAY 品牌 VI）
- 调用 `scripts/report_generator.py`；
- **昊特赛（HOWSTODAY）品牌 VI 视觉规范（强制默认）**：
  - **品牌主色**：HOWSTODAY 活力橙 `#EA5504`（CMYK 0 80 100 0 / RGB 234, 85, 4；深橙悬停 `#C94600`；浅橙底 `#FFF4ED`；浅橙边框 `#FBD2B8`）；
  - **品牌辅助色**：商务炭黑 `#1A1A1A`（顶部主视觉 Banner、表头、深色买手提案模块、页脚）、纯白 `#FFFFFF` 卡片与极浅灰 `#F5F6F8` 画布；
  - **品牌标识与署名**：顶部导航白底配 4px 品牌橙底边，内嵌官方压缩透明 PNG 徽标（`references/howstoday_logo_orange.png`，约 8KB，Base64 单文件内嵌，零变形）与标语 *EXTRAORDINARY EXPERIENCE OF HOME*；页脚采用纯白反白滤镜版官方徽标，统一标注 `宁波昊特赛进出口有限公司 · HOWSTODAY GLOBAL` 与 `www.howstoday.com`；
  - **版式与图表色板**：模块标题统一使用左侧 5px 品牌橙竖条 + `SECTION` 编号徽章；表格表头采用炭黑底配首列 `#EA5504` 高亮；Chart.js 图表主色板锁定 `['#EA5504', '#1A1A1A', '#FF8533', '#64748B', '#F59E0B']`，严禁回退至通用蓝紫渐变；比较优势胶囊、竞争度徽章仅允许使用品牌橙/炭黑/白/中性灰组合，禁止绿色、琥珀、蓝色等非 VI 色；
  - **Excel 品牌化**：常规 Sheet 表头炭黑 `1A1A1A` 白字，竞品深度库表头品牌橙 `EA5504` 白字，产品超链接字色 `EA5504`；
  - **VI 源文件**：`D:\我的APP\品牌VI\Howstoday\HOWSTODAY LOGO 最终.pdf`（橙底反白 / 白底橙字两版标准字 Logo，主色 `#EA5504`），Logo 不得拉伸、改色（除页脚反白版）或重绘；
- **HTML 交互式决策大屏**：
  - 模块三：4 个基于合法原生 JSON 数据序列化的动态图表（材质占比、造型风格、价格带分布、出货颜色条形图）；
  - 模块六：**完全按第二部分向下细分赛道独立分组陈列**，顶部提供分类 Tab 快速切换，每个赛道严格按【月销数量倒序 $\to$ 真实评价总数倒序 $\to$ 评分倒序】展示前 8 款标杆竞品，每张卡片均带有产品主图超链接、折合单支价、比较优势胶囊与直达对应亚马逊站点详情页专属按钮 (`target="_blank"`)；
- **结构化 Excel 选品表**：
  - Sheet 1：Top 10 细分赛道综合机会排行；
  - Sheet 2：100 款全量竞品深度库（含包装规格、折合单支价、同类比较优势标签专列）；
  - Sheet 3：供应链打样工程 BOM 避坑指南；
  - Sheet 4：线下零售分销利润测算表（含 FOB、海运、关税、港口打托、清关保险、LDP 到岸价及详细测算依据备忘录）。

---

## 三、 命令行调用指南

```bash
# 1. 采集 100 款竞品数据 (以美国站 LED 吧台灯为例)
C:\Python314\python.exe scripts/amazon_crawler.py --marketplace US --keyword "cordless table lamp bar" --limit 100 --output data/raw_lamps_100.json

# 2. 运行四维向下细分、同类横向比较优势算法与聚类
C:\Python314\python.exe scripts/category_segmenter.py --input data/raw_lamps_100.json --rules references/segmentation_rules.json --output data/segmented_lamps_100.json

# 3. 推导买手提案策略、打样 BOM 与 LDP 财务模型
C:\Python314\python.exe scripts/retail_pitch_advisor.py --segmented data/segmented_lamps_100.json --output data/retail_insights_100.json

# 4. 生成交互式 HTML 大屏与 Excel 报表
C:\Python314\python.exe scripts/report_generator.py --segmented data/segmented_lamps_100.json --insights data/retail_insights_100.json --out-dir "d:/我的APP/临时文件" --name "LED吧台灯" --marketplace "US (Amazon.com)"
```

