---
name: company-insight-pro
description: 360度企业战略情报洞察工具。用于为特定企业生成深度战略情报报告，涵盖财务穿透、组织架构、采购逻辑、用户舆情及出口准入合规性分析。当用户需要调研潜在海外客户、竞争对手或合作伙伴时触发。
---

# Company Insight Pro (360° 企业战略情报洞察)

本技能用于对全球任意企业（尤其是大型零售商、品牌商、供应链巨头）进行 360 度多维度的商业与战略情报穿透，并生成一份高颜值、高结构化、卡片式排版、交互式、自包含的 HTML 战略情报报告，并自动上传发布至 GlobalTradeBuddy 平台。

---

## 极简三步闭环工作流 (Three-Step Streamlined Workflow)

```
[步骤 0 & 1: 认领与查重] ──> [步骤 2: 深度穿透调研] ──> [步骤 3: 一键自愈构建、发布与回写]
```

### 1. 任务认领与前置查重门禁 (Claim & Check)

> **零配置免 API Key 说明**：普通成员调研指定企业并投稿至 GlobalTradeBuddy 平台时，**无需配置任何 `GTB_API_KEY` / `AGENT_API_KEY`，也无需认领任务或传 `--task-id`**。本技能 `scripts/` 下的 `check_report.py`、`build_report.py`、`publish_report.py` 均已内置共享投稿 Key，直接执行即可查重并提交至平台待审核队列；只有管理员执行云端任务认领/回写时才需要主 Key。

#### 模式 A：直接调研指定企业（默认，零配置免 API Key）
直接跳过云端认领，先运行下方查重门禁脚本（以本 `SKILL.md` 所在目录为 `<skill_dir>`）：
```bash
python <skill_dir>/scripts/check_report.py --company "目标公司名"
```

#### 模式 B：云端任务认领（仅限管理员主 Key；当用户明确指示“认领下一个任务”时）：
1. **禁止读取或修改本地静态清单文件**，直接向云端发起原子认领请求（需本机配置 `GTB_API_KEY` 或 `AGENT_API_KEY`）：
   ```python
   import os, urllib.request, json
   api_key = os.environ.get('GTB_API_KEY') or os.environ.get('AGENT_API_KEY', '')
   req = urllib.request.Request(
       'https://marketgraphic.cn/api/agent/tasks/claim',
       data=json.dumps({"worker_name": "antigravity", "tag": "antigravity"}).encode('utf-8'),
       headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {api_key}'}
   )
   res = json.loads(urllib.request.urlopen(req).read().decode('utf-8'))
   # 记录 task_id = res['task']['id'], company_name = res['task']['company_name']
   ```
2. **运行查重门禁脚本**：
   ```bash
   python <skill_dir>/scripts/check_report.py --company "目标公司名"
   ```
   * 🚨 **【品类报告与客户报告物理隔离铁律（严禁跨类别覆盖）】**：
     * 平台报告分为两大独立资产体系：**品类出海洞察报告（`category='product'`）** 与 **客户战略情报报告（`category='customer'`）**。
     * 渠道商/零售商往往既有针对其具体销售品类的专项洞察报告（如《英国 Argos 脱毛器品类研报》），也有全方位战略调研报告（《Argos 360° 企业战略情报报告》），二者属于并行互补资产，互不冲突！
     * **绝对严禁使用 `--target-id` 覆盖品类报告**！`--target-id` 仅且必须用于**同一家企业旧版 customer 报告的版本迭代升级**。平台后端已部署安全防御锁，任何试图跨类型篡改覆盖的行为都将被强制拦截。
   * **若退出码非 0（已存在，如退出码 1 或 10）**：
     * **强制前置门禁**：**绝对禁止直接盲从跳过或覆盖**！必须严格按下方 **【1.1 跨国实体消歧与批判性查重铁律】** 对待调研企业与已有报告的官网域名、国别和品类进行三要素二次核查。
     * **确认同源同一企业**：**严禁擅自使用 `--target-id` 覆盖已有报告**！在批量/自动化认领模式下，必须且只能停止调研并调用 `/api/agent/tasks/complete` 关联已有报告 ID 标记完成（跳过）；仅当用户明确指示需要覆盖升级某份特定旧报告时，方可使用 `--target-id`。
     * **确认独立同名企业或不同国家独立子公司**：若根域名、国别不同（巧合撞名，或同集团在不同国家独立运营的实体如 `Mercadona (Spain)` vs `Mercadona Portugal`），**一票否决重复判定**，必须在 `COMPANY_NAME` 和标题中显式加注国别区分，不带 `--target-id` 独立新建发布！
   * **若退出码为 0（无重复）**：立即进入下一步调研。

---

### 1.1 跨国实体消歧与批判性查重铁律 (Entity Disambiguation Rules)

🚨 **【严禁盲从查重工具的单一名称命中，严禁擅自覆盖已有报告】**
商业世界中存在大量跨大洲、跨行业但英文名称/缩写巧合重合的独立企业（如新西兰 `Mitre 10` 与印尼 `Mitra10`），也存在跨国集团在不同国家独立运营的子公司（如西班牙 `Mercadona` 与葡萄牙 `Mercadona Portugal`）。
当执行查重脚本 `check_report.py` 返回“发现重复”时，Agent **绝对禁止直接跳过或擅自覆盖**，必须提取待调研任务的 **【官网域名、所属国家、主营品类】** 与已有报告进行「三要素批判性二次核查」：

#### A. 判定为「同一企业 / 同国同源分支」（强制关联跳过，严禁覆盖）：
仅当同时满足**域名同源**且**属于同一国家/同一主营市场**时，认定为已有重复报告：
1. **域名同源**：待调研任务的官网与已有报告官网属于同一根域名或二级子域名（例如：`fencing.bekaert.com` 与 `bekaert.com`），且不涉及跨国独立子公司分报告。
* **执行动作**：**严禁擅自使用 `--target-id` 覆盖原报告**！直接停止调研，调用 `/api/agent/tasks/complete` 关联已有报告 ID 并标记完成（跳过）。

#### B. 判定为「独立同名企业 / 不同国家独立实体」（加注国别，坚决新建）：
只要触发以下任一红线，**必须一票否决重复判定，坚决保留已有报告、独立新建本次报告**：
1. ❌ **根域名完全独立**（例如：新西兰 `mitre10.co.nz` vs 印尼 `mitra10.com`；法国 `beka-cookware.com` vs 智利 `beka.cl`）。
2. ❌ **所属 GTB 54 标准大类毫无交集**（例如：「餐厨器皿」 vs 「建筑及装饰材料」）。
3. ❌ **属于不同国家市场**（例如：即使同一跨国集团，西班牙总部 `Mercadona (Spain)` 与葡萄牙子公司 `Mercadona Portugal` 亦属不同国家独立市场）。
* **执行动作（防后端误覆盖必做）**：
  * **强制在 `COMPANY_NAME` 与标题中加注国别**：由于平台 `/api/agent/publish` 后端在不带 `--target-id` 时仍会按 `company_name` 相似名称自动匹配覆盖，**必须在 `report_data.json` 的 `COMPANY_NAME` 和报告标题中显式加上国别后缀**（如 `Mitra10 (Indonesia)`、`Mercadona (Spain)`、`Beka (Chile)`），确保不与已有报告名称重合！
  * **独立发布**：运行流水线时不带 `--target-id`，发布生成全新 Report ID 并回写任务中心。

---

### 1.2 破产/注销企业快速阻塞门禁 (Dead-Entity Fast-Fail)

在调研初期核查目标国官方商业登记系统（如德国 Handelsregister / North Data、英国 Companies House、法国 Pappers / Infogreffe、瑞典 Bolagsverket、比利时 KBO / BCE、澳大利亚 ASIC 等）时，若确认目标企业**已破产清算（Insolvency / Bankruptcy / Liquidation）或已正式注销停业（Dissolved / Löschung / Struck Off）**，且无任何接盘运营的活跃新主体：

* **立即熔断停止**：**直接停止深度调研，严禁生成并发布空壳报告**（避免污染平台报告库资产与浪费生图配额）。
* **一键标注阻塞**：直接调用流水线阻塞回写参数（或调用 `POST https://marketgraphic.cn/api/agent/tasks/fail`），将该任务标注为阻塞状态并记录明确核验原因：
  ```bash
  python <skill_dir>/scripts/build_report.py \
    --block-task "<task_id>" \
    --reason "经商业登记核验，目标企业已破产或正式注销（Dissolved/Löschung），无活跃运营主体"
  ```
* **例外情况**：若原主体虽更名、被并购或由集团新实体承接运营（如 `Gematronik` 并入 `LEONARDO Germany GmbH`、`Gelia` 作为 `Ahlsell` 事业部运营），则属于**正常活跃承接实体**，不得标注阻塞，应按承接实体完成深度调研。

---

### 2. 深度穿透调研 (Deep Research)

使用 `search_web` 穿透以下 8 大核心维度（每模块附带一手来源链接）：
1. **概览与历史（500-800字）**：创立与发展历程、所有权架构、最新财年营业收入（Turnover / Revenue）、门店数及业态分布、行业地位与核心优势、对华直采战略定位。
2. **财务与市场（【真实财报门禁（Truth-First）】）**：
   * **硬核财报优先原则**：目标国官方商业登记与审计系统（如英国 Companies House, 俄罗斯 Spark/Checko/Audit-it, 拉脱维亚 Lursoft/Firmas, 西班牙 BORME/Einforma, 德国 Bundesanzeiger, 美国 SEC 等）披露的历史净营业额（Turnover / Revenue）、毛利率与净利率，**必须逐年精准采用真实披露数据**，严禁人为平滑曲线或捏造历史趋势！
   * **实数与估算严格隔离**：仅在官方未公开具体年份数据时允许合理插值，且**未披露年份必须显式标注「(E)」或「(Est.)」**，严禁将估算包装为审计实数。
   * 📊 **【图表 1 可视化形态规范（严格实数优先双轨制）】**：
     * **场景 A：已公开披露损益表（上市公司或强制披露审计财报主体）**：必须采用 **双 Y 轴柱线混合图（Bar + Line）**，左轴展示年度销售额（柱状图，统一折算为 `$M` 或原币种并在标题注明），右轴展示**毛利率（%）**与**净利率（%）**两条平滑折线（若财报仅披露净利率或营业利润率而未单列毛利率，则如实绘制已披露的利润率折线）。
     * **场景 B：未公开损益表（私营/家族企业或仅披露营收的子公司）**：**严禁编造逐年毛利率与净利率曲线**！`CHART1_OPTION` 仅绘制年度销售额/营收趋势柱状图（估算年份标注 `(E)`），并在 `FINANCE_INSIGHTS_DATA` 卡片中注明行业参考毛利/净利区间。
3. **渠道与竞品**：门店网络区域分布、核心竞品（至少 3-5 家头部竞品）优劣势对比、消费人群画像。
   * 📊 **【图表 2 可视化形态规范（环形图优先原则）】**：
     * **默认首选：高保真环形饼图（Donut Pie Chart）**：
       * 适用场景：各销售渠道占比（如自营门市、工程直供、电商大盘）、各业务板块营收比重。
       * 美学要求：空心环形（`radius: ["40%", "70%"]`）、圆角平滑（`borderRadius: 8`）、带白色间隙描边。
       * 悬停标识：必须支持**美元金额与百分比双显**，格式如：`{b}: ${c}M ({d}%)`。
     * **灵活拓展：条形图/柱状图（Bar / Horizontal Bar）**：
       * 仅当信息维度更丰富时使用：例如涉及**「多国/多跨国大区销售对比（超过 5 个区域）」**、或包含**「多渠道与多年份复合增长」**时，允许自适应采用条形图或水平柱状图，确保标签清晰不挤压。
4. **自有品牌与贴牌**：私有品牌矩阵、覆盖品类、中国制造 OEM/ODM 合作契机。
5. **决策链与机构（【组织架构与亚洲办事处“真伪核验与静默门禁”】）**：
   * 采购组织架构与决策流程（C级高管、商业采购部、技术标准委员会等）。
   * 🚨 **【亚洲采购办 / 驻华办事处与专属贸易代理机构核验规范（Truth-First）】**：
     * **有效在华采购机构范畴（采信标准）**：
       * ✅ **外商直属法人 / 常驻代表处**：集团官网明确列出、企查查/天眼查/香港公司注册处登记的真实在华全资子公司、分公司或常驻代表处（Representative Office）。
       * ✅ **专属采购与出口贸易代理商（Buying Office / Trading Agent）**：经公开贸易提单、官方认证或行业常设渠道核实，长期专职代表该海外企业在华执行供应商开发、验厂、跟单与出口交割的**专属贸易代理商或在华采购中枢**（如 Dajar 之于 宁波嘉亮国际贸易、ALDI 之于 专属供应链服务商等），允许作为在华采购代表机构采信录入。
     * **红线警惕（严禁把代工厂或普通货代当成采购办）**：
       * ❌ 严禁把海外企业在中国的**代工生产供应商/外协工厂（OEM/ODM Factories）**当成它的代表处！
       * ❌ 严禁把普通国际货代、海运订舱代理或港口报关行（如仅负责订舱报关的物流公司）当成它的代表处！
       * ❌ 严禁从不可信的垃圾网页中拼接虚拟地址、私人电话或捏造假实体！
       * ❌ 严禁生成任何带有“无常设实体 • 总部协同/代理直采”等字样的占位卡片！
     * **静默隐藏铁律（若无真实实体，彻底不展示该模块）**：
       * 若经多方检索核实，该企业**未在亚洲设立真实常设采购实体或专属贸易代理商**，或者无法查实真实地址与全称，**`ASIA_OFFICE_DATA` 必须坚决设为 `null`**！
       * 此时底层流水线将**自动彻底隐藏该板块，不留任何痕迹（返回空字符串 `""`）**，在页面中完全不出现这个模块，坚决杜绝捏造数据！
6. **供应链与合规（【对华采购总盘硬约束与双轨比率模型 • 全球统一度量衡】）**：核心供应商名单、物流港口与分销中心（DC）、强制性准入认证（如 BSCI/SMETA、SABS、FDA、EAC、EPR）；**必须构建「对华大宗商品采购估值趋势图（ECharts 柱状/折线图）」**：
   * 🚨 **【全球统一度量衡原则（美金 USD 统一展示）】**：
     * **图表 2（渠道与网络分布 `CHART2_OPTION`）** 与 **图表 3（供应链与对华采购估值 `CHART3_OPTION`）** 中的所有**互动提示（Tooltip）、坐标轴标签、图例及数值标签，必须统一换算为美元（USD / $）呈现**！
     * 允许括号补充百分比，例如：`$14.5M (35.2%)` 或 `门店零售: $128.5M (68.0%)`。
     * 若企业财报原币种为欧元（EUR）、英镑（GBP）、卢布（RUB）、波兰兹罗提（PLN）等，必须按对应历史/当前平均汇率**折算为美金（$ / USD 百万）**，严禁卢布、兹罗提或欧元直接与美元混淆，确保国际买家与出海工厂跨国对比的一致性！
   * **① 采购成本总盘硬约束（Total Sourcing Cap Constraint）**：
     $$\text{采购总盘 (COGS)} = \text{企业总营收} \times \text{业态采购成本系数（实体零售 40%-50%, 专业批发 65%-75%, 工控B2B 70%-80%）}$$
     任何年份的对华直采金额，在物理上绝不可超过总采购预算！
   * **② 本土/欧美品牌采购 vs 对华源头直采双轨比率（严禁无视企业商业基因）**：
     * **[国际名牌独家/多品牌分销商]**（如名牌厨具、摄影器材、高端电气代理）：欧美/本土品牌提货采购必占 **55% ~ 75%**，对华直采主要为白牌平替、辅料配件，合理占比上限为 **25% ~ 40%**。其直采增速在渗透率达标后**必须收敛至与企业总营收增速（3%~6%）趋同**，严禁单边暴增击穿总盘！
     * **[全自营折扣/大卖场零售商]**（如 Dollarama, Action, TEDi）：轻工日百与通用消耗品对华直采可占 **60% ~ 80%**，出运规模随门店网络扩张同步增长。
     * **[源头制造工厂与装备集团]**（如大型造纸包装、重工）：对华直采集中在“重型设备、关键易损件、耗材网毯”，占其年均机修设备技改预算的 **30% ~ 50%**。
     * **[艺术奢华工坊]**（如意式古典水晶灯、定制艺术品）：核心贵金属与顶级水晶由欧洲垄断，对华采购集中于高精K9毛坯、智能调光模组，占比控制在 **20% ~ 35%**。
   * **③ 真实 FOB 离岸价与物理集装箱 (40HQ) 柜量闭环**：
     * 货值严格以 FOB 口径计算，结合品类单柜标准货值（轻工日百 3~5 万美元/柜；五金小家电 5~8 万美元/柜；机能纺织 8~15 万美元/柜），推算出年度 40HQ 总箱数与月均出运节奏，确保正文阐述与图表数字严密自洽。
7. **用户舆情与痛点**：消费者高频好评与差评吐槽、运营核心痛点（如极端环境失效、防损、物流拥堵）。
8. **供应商实战策略（必须提供 4 条建议卡片，呈 2×2 黄金网格排版）**：
   * ① **选品与产品定制策略**：针对该企业的采购痛点与热销品类，提炼具体的直采/代工产品型号及技术参数。
   * ② **价格带与包装规格建议**：明确目标市场的价格定位、起订量（MOQ）、彩盒包装及多语言标签/条码规范。
   * ③ **质量合规与认证门禁**：列明该企业及目标国强制要求的认证资质（如 CE、EAC、E-mark、RCM、RoHS、BSCI 等）。
   * ④ **渠道切入与对接路径**：指出联系采购办/技术委员会的最佳时机、打样送测流程及跨境物流与结算方案。

---

### 2.5 实体门店判定与 Banner 提示词规范（彻底排除展厅）

> 🚨 **【Google Flow 生图提示词纯英文铁律】**：
> 无论是显式传入 `BANNER_PROMPT`，还是由流水线自动组装默认门店生图提示词，**提示词必须 100% 为纯英文，严禁包含任何中文国家名称或中文字符**（例如必须写 `in Germany` / `in Italy` / `in Poland`，严禁出现 `in 德国`）。Flow 模型对混杂中文国家名的 Prompt 极易触发渲染异常或生图失败。

> 🚨 **【品牌门头 Logo 显式注入铁律】**：
> 凡是开启实体门店生图（`HAS_PHYSICAL_STORE: true`），`BANNER_PROMPT` **必须显式包含目标企业的精确英文品牌名称与 Logo 招牌描述**（如 `prominent official "LIDL" logo signage on the building facade`，并去掉 `(Italy)` 等国别后缀），**严禁只写建筑配色或行业泛称**（如仅写 `discount supermarket`），否则生图模型极易渲染出 `SUPERMERCATO` 等通用假招牌！构建脚本亦会在检测到缺失品牌名时自动前置兜底注入。

在调研中，必须精准识别企业的**商业业态与真实经营场所**，非黑即白地设置 `HAS_PHYSICAL_STORE: true | false`：

#### A. 必须开启生图 & 横幅（`HAS_PHYSICAL_STORE: true`）：
**唯一核心准则**：该企业必须拥有**带自身独立品牌招牌、面向公众消费者或技工客户开放的自营实体商业店铺/门市（Storefront / Retail Shop / Trade Counter）**！

符合生图条件的业态清单：
1. **综合零售大卖场 / 超市 / 折扣杂货连锁**（如 Walmart, Costco, Aldi, Dollarama, Action, B&M, TEDi）
2. **专业建筑材料 / 木业卫浴 / DIY 仓储超市**（如 The Home Depot, Lowe's, Leroy Merlin）
3. **专业电气电工 / 工业 MRO / 五金工具实体批发门市**（如 Kristall-Elektro, Rexel, Sonepar, Fastenal, Würth 门市）
4. **汽配零件 / 轮胎快修连锁实体店**（如 AutoZone, O'Reilly, NAPA）
5. **水暖管道 / 暖通空调 (HVAC) 专业批发门市**（如 Ferguson, Wolseley）
6. **大型家居生活综合商场**（如 IKEA, JYSK）
7. **极少数拥有大量独立临街自营专卖店的知名品牌**（如 Apple Store, Nike 直营专卖店）

#### B. 绝对严禁生图 & 自动彻底移除横幅（`HAS_PHYSICAL_STORE: false`）：
**特别警戒线**：严禁把“展厅 (Showroom)”、办公室样品间或展会展位当成实体门店！以下所有企业**一律禁止生图，完全剥离横幅**：

1. **渠道代销型品牌商（Brand Owners - 进驻他人渠道卖货）**：
   * ❌ **鞋类 / 服装 / 箱包品牌商**：自身无独立专卖店，进驻百货商场、鞋城集合店、买手店代销的；
   * ❌ **餐厨用品 / 炊具餐具 / 厨用刀具品牌商**：自身无专卖大店，进驻商超、厨具集合店代销的；
   * ❌ **照明灯具 / 开关插座 / 低压电器品牌商**：自身无专营门市，进驻建材超市、电气分销商代销的；
   * ❌ **生活小家电 / 消费电子配件品牌商**：进驻电器卖场、超市货架代销的；
   * ❌ **个人护理 / 美妆工具 / 母婴用品品牌商**：进驻药妆店、母婴连锁代销的；
   * ❌ **文具办公 / 礼品玩具 / 运动健身器材品牌商**：进驻文具店、玩具城代销的；
   * ❌ **五金配件 / 紧固件制造品牌商**：通过各级分销代理商网络出货的。
2. **国际贸易与供应链分销商**：
   * ❌ 纯进口商 / 进出口贸易商（Importers / Traders）；
   * ❌ 全国性 / 区域性一级总代与保税批发商（Master Distributors / B2B Wholesalers）；
   * ❌ 跨境采购代表处 / 供应链服务公司。
3. **生产制造型企业**：
   * ❌ 源头实体制造工厂（Factories / Manufacturers）；
   * ❌ OEM / ODM 代工与零部件配套组装厂。
4. **纯线上电商与数字服务企业**：
   * ❌ 纯线上品牌 / 亚马逊大卖 / 跨境独立站卖家（D2C Brands）；
   * ❌ 软件、SaaS 平台与供应链管理服务商。
5. **绝对不算实体门店的“伪实体场景”（严禁以此为借口生图）**：
   * ❌ **公司总部办公大楼内部的样品间、陈列室（Showroom）** —— 算内部办公室，不算实体门市！
   * ❌ **广交会、法兰克福展等各类展会上的临时展位** —— 算短期展会，不算实体店铺！
   * ❌ **封闭式物流仓库、港口堆场、自动化配送中心 (DC)** —— 算仓储设施，不算对外门市！

* **流水线自动化行为**：当 `HAS_PHYSICAL_STORE: false` 时，流水线会自动跳过生图，并从 HTML 中**完全移除顶部店面横幅 DOM 区块**，使 Header 吸顶栏直接置顶展示，保持版面干净专业。

---

### 2.6 竞争对手（Competitors）4段式管道规范与平台裂变支撑

为了让报告发布后，平台能够精准自动裂变出高质量的**待调研新任务**（写入 `research_tasks` 任务池），并且让下一个 Agent 认领任务时能够立即获悉其**官网**和**公司形态**（提前判定是否需要实体店生图 Banner），`COMPETITORS` 必须严格遵循 **4 段式管道格式**：

```text
名称 | 国家 | 官网 | 【形态标签】主营品类与市场定位
```

#### 1. 公司形态标签标准（必须显式标注其商业业态）：
* **`[实体连锁零售]`**：面向个人消费者的综合超市、大卖场、折扣店、百货（如 Walmart、Costco、Lidl）。
* **`[专业工程分销]`**：面向专业工匠/承包商的实体批发门市（如电气、汽配、五金工具、建材MRO门店）。
* **`[自营独立专卖店]`**：极少数自营专卖连锁（如 Apple Store、IKEA）。
* **`[纯工控B2B/进口商]`**：无实体门市的进口贸易商、全国性一级总代、供应链服务商。
* **`[源头工厂/OEM代工]`**：自建生产基地的设备制造商、零部件代工厂。
* **`[渠道品牌商]`**：无独立实体门市、进驻第三方商超/分销商销售的鞋服、餐厨、照明等品牌商。

#### 2. 规范示例：
```text
ETM|俄罗斯|https://etm.ru|[专业工程分销] 全俄电气与工控综合分销龙头,
Russky Svet|俄罗斯|https://russvet.ru|[专业工程分销] 跨国低压电气与照明工程分销巨头,
Leroy Merlin|俄罗斯|https://leroymerlin.ru|[实体连锁零售] 大型DIY五金建材连锁大卖场
```

---

### 3. 一键自愈构建、发布与回写流水线 (Pipeline)

调研数据存为临时 `report_data.json`，基于本 `SKILL.md` 所在目录（记为 `<skill_dir>`，如 `~/.gemini/config/skills/company-insight-pro`）运行统一流水线命令即可完成：**全量纯数据卡片渲染 + 门店形态自动识别与横幅裁剪 + 业态自适应生图 Prompt 注入 + 竞品 4 段式管道智能融合成型 + Emoji/法律后缀自愈清洗 + 本地 Google Flow 自动生图 + 门禁审计 + 知识图谱互联发布 + 任务中心自动回写**！

> **免 API Key 投稿铁律**：`build_report.py` 与 `publish_report.py` 均已内置默认共享投稿 Key。**普通成员投稿无需配置 `GTB_API_KEY` / `AGENT_API_KEY`**（严禁因为本机未设置环境变量而中止投稿或向用户索要 API Key）；未配置主 Key 时会自动投稿至平台待审核队列（返回 `Submission ID`），配置了管理员主 Key 时自动走直发上线通道。

```bash
# 1) 默认新建与零配置投稿模式（无需 API Key，无需 --task-id）
python <skill_dir>/scripts/build_report.py \
  --data report_data.json \
  --output "<输出目录>/<公司名>_战略情报报告.html" \
  --auto-flow \
  --validate \
  --publish

# 2) 仅发布已有 HTML 报告（已生成 HTML 文件时直接调用）
python <skill_dir>/scripts/publish_report.py "<输出目录>/<公司名>_战略情报报告.html"

# 3) 管理员任务回写模式（仅在云端认领任务取得 task_id 时追加 --task-id）
python <skill_dir>/scripts/build_report.py \
  --data report_data.json \
  --output "<输出目录>/<公司名>_战略情报报告.html" \
  --auto-flow \
  --validate \
  --publish \
  --task-id "<task_id>"

# 4) 覆盖更新模式（⚠️ 仅限管理员且用户明确要求覆盖升级特定旧报告时使用；批量认领模式下严禁擅自触发）
python <skill_dir>/scripts/build_report.py \
  --data report_data.json \
  --output "<输出目录>/<公司名>_战略情报报告.html" \
  --target-id "<已有报告ID>" \
  --auto-flow \
  --validate \
  --publish \
  --task-id "<task_id>"

# 5) 阻塞熔断模式（管理员认领任务遇到已破产或注销、无活跃运营主体的企业时直接标注阻塞）
python <skill_dir>/scripts/build_report.py \
  --block-task "<task_id>" \
  --reason "目标企业已破产或注销，无活跃运营主体"
```

---

## 🎨 全量纯数据标准契约 (100% Pure-Data Schema)

**严禁在 JSON 中手写粗糙无样式的 HTML**！底层流水线已内置高保真 Tailwind 卡片化渲染引擎，只需填入清晰的结构化字段：

```json
{
  "CATEGORY": "customer",
  "SUMMARY": "150字以内的报告摘要...",
  "COMPANY_NAME": "企业标准主名（无法律后缀，如 Kristall-Elektro）",
  "COMPANY_ALIASES": "别名列表，如 Kristall Elektro, Кристалл-Электро",
  "COMPANY_WEBSITE": "https://kristall43.ru",
  "REGIONS": "俄罗斯,东欧,独联体",
  "COMPETITORS": "ETM|俄罗斯|https://etm.ru|[专业工程分销] 全俄电气与工控综合分销龙头, Russky Svet|俄罗斯|https://russvet.ru|[专业工程分销] 跨国低压电气与照明工程分销巨头, Leroy Merlin|俄罗斯|https://leroymerlin.ru|[实体连锁零售] 大型DIY五金建材连锁大卖场",
  "_COMPETITORS_COMMENT": "⚠️ COMPETITORS 必须使用 4 段式管道格式：名称|国家|官网|【形态标签】主营品类与市场定位，直接服务于平台任务裂变与下一轮自动化调研",
  "PRODUCTS": "电子电气产品-电线电缆与低压配电,照明产品-LED商业照明,电子电气产品-开关插座与配电箱柜",
  "_PRODUCTS_COMMENT": "⚠️ PRODUCTS 必须使用平台 54 个标准大类完整全称作为前缀（严禁简称，否则后台行业标签为空！）。54个标准大类全称：家用电器、电子消费品及信息产品、电子电气产品、照明产品、新能源汽车及智慧出行、车辆、汽车配件、摩托车、自行车、动力、电力设备、通用机械及机械基础件、加工机械设备、工程机械（室内/室外）、农业机械（室内/室外）、工业自动化及智能制造、五金、工具、新材料及化工产品、新能源、日用陶瓷、餐厨器皿、家居用品、玻璃工艺品、工艺陶瓷、礼品及赠品、节日用品、玩具、编织及藤铁工艺品、家居装饰品、园林用品、石材/铁艺制品（室外）、建筑及装饰材料、卫浴设备、家具、钟表眼镜、个人护理用具、宠物用品、男女装、童装、内衣、运动服及休闲服、裘革皮羽绒及制品、服装饰物及配件、纺织原料面料、家用纺织品、地毯及挂毯、鞋、箱包、办公文具、体育及旅游休闲用品、医药保健品及医疗器械、食品、乡村振兴特色产品、孕婴童用品",
  "CHANNELS": "专业电气连锁超商,工程与工业直供,数字化商城",
  "SUPPLIERS": "IEK, DKC, EKF, Gauss, TDM Electric",
  "CUSTOMERS": "区域建筑承包商,电力安装施工队,工业制造企业",
  "SISTER_PARENTS": "РАЭК, АО «Кристалл»",
  "TIER_LEVEL": "TIER 2 • 俄罗斯区域电气分销龙头",
  "REPORT_SUBTITLE": "深耕俄罗斯伏尔加-维亚特卡经济区30载的专业电气连锁分销与成套配电领军者",
  "HAS_PHYSICAL_STORE": true,
  "COMMERCIAL_TYPE": "industrial_mro",
  "_COMMERCIAL_TYPE_OPTIONS": "heavy_machinery | machine_tool | outdoor_gear | medical_device | industrial_mro | building_materials | auto_parts | retail_supermarket",
  "BANNER_PROMPT": "可选：显式覆盖的纯英文超写实生图提示词（必须包含精确英文品牌门头 Logo 描述，严禁包含中文国家名称或任何中文字符）...",
  "BANNER_ALT": "门店外景实拍",
  "BANNER_LOCATION": "Kirov, Russia",
  "BANNER_TITLE": "Kristall-Elektro 战略情报报告",

  "OVERVIEW_DATA": [
    "第一段（200-300字）：公司创立背景与历史演进、企业性质与所有权结构（如ESOP/上市/家族控股）、总部基地、实体网络规模及行业核心地位...",
    "第二段（200-300字）：主营业务与三大核心垂直领域、商业模式、技术服务特色及核心竞争优势...",
    "第三段（150-200字）：宏观经济与产业红利、战略并购与网络扩张路径、对华供应链合作与中国源头工厂直采战略定位..."
  ],

  "REGISTRATION_DATA": {
    "法定注册主体": "ООО «КРИСТАЛЛ-ЭЛЕКТРО»",
    "统一税号 (ИНН)": "4345462758 / ОГРН 1174350004058",
    "行业协会身份": "俄罗斯电气公司协会（РАЭК / RAEC）核心成员",
    "成立年份": "1994 年",
    "全球总部": "г. Киров, Россия",
    "核心管理层": "Алексей Анатольевич Фурсов (CEO)",
    "主实体营业额": "7.76 亿卢布 (YoY +12.3%)",
    "网络规模": "30+ 家直营大卖场 / 20万+活跃SKU"
  },

  "BRAND_MATRIX_DATA": {
    "title": "核心合作品牌与授权分销矩阵",
    "subtitle": "RAEC 联合采购目录",
    "brands": [
      {"name": "IEK", "desc": "俄本土低压电气龙头"},
      {"name": "DKC", "desc": "工业布线与配电柜体"},
      {"name": "EKF", "desc": "工控与低压配电"},
      {"name": "Gauss", "desc": "高端商业与家居照明"}
    ]
  },

  "TIMELINE_DATA": [
    {"year": "1994 年", "title": "品牌创立", "desc": "成立首家专业电工器材与灯饰门店。"},
    {"year": "2024 年", "title": "全渠道深化", "desc": "荣获全俄最佳客户忠诚度大奖。"}
  ],

  "FINANCE_CHART1_TITLE": "年度销售额与利润率趋势 (公开财报企业用双轴；未公开利润表企业仅展示营收)",
  "CHART1_OPTION": {
    "tooltip": {"trigger": "axis", "axisPointer": {"type": "cross"}},
    "legend": {"data": ["销售额 ($M)", "毛利率 (%)", "净利率 (%)"]},
    "grid": {"left": "3%", "right": "4%", "bottom": "3%", "containLabel": true},
    "xAxis": {"type": "category", "data": ["2021", "2022", "2023", "2024", "2025(E)"]},
    "yAxis": [
      {"type": "value", "name": "销售额 ($M)"},
      {"type": "value", "name": "利润率 (%)", "axisLabel": {"formatter": "{value}%"}}
    ],
    "series": [
      {"name": "销售额 ($M)", "type": "bar", "data": [110.0, 125.0, 138.0, 152.0, 165.0], "itemStyle": {"color": "#2563eb", "borderRadius": [6, 6, 0, 0]}},
      {"name": "毛利率 (%)", "type": "line", "yAxisIndex": 1, "smooth": true, "data": [31.2, 32.0, 32.5, 33.1, 33.4], "itemStyle": {"color": "#059669"}, "lineStyle": {"width": 3}},
      {"name": "净利率 (%)", "type": "line", "yAxisIndex": 1, "smooth": true, "data": [5.4, 5.8, 6.2, 6.7, 6.9], "itemStyle": {"color": "#f59e0b"}, "lineStyle": {"width": 3}}
    ]
  },
  "_CHART1_NOTE": "⚠️ 严格实数优先：仅当企业公开披露了真实毛利率/净利率时方使用上方双 Y 轴模板；未公开损益表的私营企业仅保留销售额单柱状图，严禁捏造逐年利润率曲线！",
  
  "FINANCE_INSIGHTS_DATA": [
    {"title": "洞察 1：营收逆势稳增", "tag": "韧性强劲", "color": "green", "desc": "主实体年营业额超7.7亿卢布..."},
    {"title": "洞察 2：高毛利业务对冲内卷", "tag": "结构优化", "color": "orange", "desc": "成套配电与商业照明毛利率保持在30%+..."}
  ],

  "CHANNEL_CHART_TITLE": "全渠道营收与业态结构分布 (USD 百万美元)",
  "CHART2_OPTION": {
    "tooltip": {
      "trigger": "item",
      "formatter": "{a} <br/>{b}: ${c}M ({d}%)"
    },
    "legend": {"bottom": "0%", "left": "center", "itemWidth": 12, "itemHeight": 12},
    "series": [
      {
        "name": "渠道结构",
        "type": "pie",
        "radius": ["42%", "70%"],
        "avoidLabelOverlap": true,
        "itemStyle": {"borderRadius": 8, "borderColor": "#fff", "borderWidth": 2},
        "label": {"show": true, "formatter": "{b}\n{d}%", "fontSize": 11},
        "data": [
          {"value": 85.0, "name": "线下直营大卖场"},
          {"value": 28.5, "name": "B2B工程集采直供"},
          {"value": 14.0, "name": "数字化电商平台"}
        ]
      }
    ]
  },
  "_CHART2_NOTE": "⚠️ CHART2 默认首选空心环形图（Pie/Donut）；当分析 5 个以上跨国大区或多维复合数据时，允许自适应为水平/垂直柱状图 (Bar)，但互动提示均须换算为美金 ($M) 和百分比！",

  "CHANNELS_GRID_DATA": [
    {"title": "30+ 实体直营大卖场", "icon": "map-pin", "desc": "覆盖基洛夫及毗邻共和国核心商圈..."},
    {"title": "B2B 工程集成与配电总装", "icon": "wrench", "desc": "自营总装车间直接承接工业配电柜定制..."}
  ],

  "COMPETITORS_DATA": [
    {
      "name": "ETM",
      "tag": "全俄电气分销巨头",
      "position": "俄罗斯最大电气综合分销商，拥有全国性物流枢纽与 iPRO 平台。",
      "pros_cons": "规模极大，但区域定制与本地工程师响应不及区域专营店灵活。"
    }
  ],

  "BRAND_TABLE_DATA": [
    {
      "category": "LED 商业与工业照明",
      "brands": "Gauss, ERA, IEK, Jazzway",
      "oem": "高光效 UFO 工矿灯、防爆三防灯、磁吸轨道灯 OEM/ODM 直采契机极佳。"
    }
  ],

  "OEM_OPPORTUNITY_DATA": {
    "title": "去欧美化后的中国源头工厂直采红利",
    "tag": "战略合作高地",
    "desc": "欧洲巨头撤离后出现巨大空白，急需质量过硬、具备 EAC 认证的中国源头工厂直采..."
  },

  "DECISION_CHAIN_DATA": [
    {"step": "01", "role": "RAEC 联合集采委员会", "desc": "大宗标准电气电缆统谈统采..."},
    {"step": "02", "role": "总部商业采购中心", "desc": "负责新增特色品类与海外对华采购框架协议..."}
  ],

  "CONTACT_PATH_DATA": {
    "官方采购商城": "https://kristall43.ru",
    "供应链热线": "8 (800) 201-68-50",
    "采购专线邮箱": "help@kristall43.ru"
  },

  "_ASIA_OFFICE_COMMENT": "⚠️ ASIA_OFFICE_DATA 必须严格遵循【真实可验证、严禁捏造】铁律：只有公开官方渠道可查实确凿常设实体（工商注册全称、确切物理地址）时方可填写。若确实没有代表处，必须直接设为 null，报告中彻底不出现这个模块，严禁拼接虚拟网络或占位符！",
  "ASIA_OFFICE_DATA": null,
  "_ASIA_OFFICE_DATA_EXAMPLE_WHEN_VERIFIED": {
    "has_office": true,
    "office_type": "常设驻华采购办公室 / 亚太直采中心",
    "entity_name": "真实注册全称（如：宜家供应链管理（上海）有限公司 / 某集团香港有限公司）",
    "address": "经官方查实的真实写字楼物理地址",
    "contact": {
      "email": "官方采购直联邮箱（可查证）",
      "phone": "官方办公座机（可查证）",
      "key_roles": ["亚太区采购总监", "资深品类买手", "SQE 质量审核专家"]
    },
    "core_functions": [
      {"title": "供应商准入与初审", "desc": "负责中国初选工厂的体系审计、BSCI 验厂与实际产能核实。"},
      {"title": "样品国内测试封样", "desc": "接收国内样件并进行安全及跌落测试，合格后封样报送海外总部。"},
      {"title": "商务核价与比价", "desc": "对接国内工厂 BOM 成本拆解，评估 FOB/CIF 离岸报价竞争力。"},
      {"title": "出运前验货与口岸集运", "desc": "严格执行出货前 AQL 抽检并在国内枢纽港统一拼箱集运。"}
    ],
    "supplier_action_guide": "国内供应商与该常设办事处接洽的实操建议与打样注意事项..."
  },

  "SUPPLY_CHART_TITLE": "对华大宗商品采购估值与品类趋势 (USD 百万美元)",
  "CHART3_OPTION": {
    "tooltip": {"trigger": "axis", "axisPointer": {"type": "cross"}},
    "legend": {"data": ["对华直采总金额 ($M)", "核心品类一", "核心品类二", "核心品类三"]},
    "grid": {"left": "3%", "right": "4%", "bottom": "3%", "containLabel": true},
    "xAxis": {"type": "category", "data": ["2020", "2021", "2022", "2023", "2024", "2025(E)", "2026(E)"]},
    "yAxis": {"type": "value", "name": "采购金额 (百万美元 $M)"},
    "series": [
      {
        "name": "对华直采总金额 (百万¥/€/$)",
        "type": "line",
        "smooth": true,
        "data": [6.5, 9.2, 13.0, 18.5, 24.0, 31.5, 39.0],
        "itemStyle": {"color": "#dc2626"},
        "lineStyle": {"width": 3}
      },
      {
        "name": "核心品类一",
        "type": "bar",
        "stack": "品类结构",
        "data": [3.0, 4.2, 6.0, 8.8, 11.5, 15.0, 19.0],
        "itemStyle": {"color": "#2563eb"}
      },
      {
        "name": "核心品类二",
        "type": "bar",
        "stack": "品类结构",
        "data": [2.2, 3.0, 4.2, 5.8, 7.5, 10.0, 12.5],
        "itemStyle": {"color": "#059669"}
      },
      {
        "name": "核心品类三",
        "type": "bar",
        "stack": "品类结构",
        "data": [1.3, 2.0, 2.8, 3.9, 5.0, 6.5, 7.5],
        "itemStyle": {"color": "#f59e0b"}
      }
    ]
  },

  "SUPPLY_FLOW_DATA": [
    {"title": "源头工厂直采", "desc": "RAEC集采 / 广东浙江电气产区"},
    {"title": "中欧班列清关", "desc": "口岸直通 ➔ 莫斯科/叶卡枢纽"},
    {"title": "中央总仓分拨", "desc": "全项性能抽检 / 配电车间领料"},
    {"title": "全境终端履约", "desc": "30+ 门店自提 / 专车配送"}
  ],

  "COMPLIANCE_DATA": [
    {"standard": "EAC TR CU 004/2011 (LVD)", "badge": "强制认证", "desc": "低电压电气设备安全指令，全系产品必备。"},
    {"standard": "EAC TR CU 020/2011 (EMC)", "badge": "强制认证", "desc": "电磁兼容性指令，LED驱动与智能开关必须达标。"}
  ],

  "SECTION_6_LOGISTICS_TIP": "跨境结算与物流建议：优先采用中俄跨境人民币（RMB / CIPS）直付通道，单票运输周期约 18-25 天。",

  "PAIN_POINTS_DATA": [
    {"title": "传统欧洲备件短缺与价格畸高", "level": "供应链缺口", "desc": "工业设备存量维保急需高兼容性中国元器件平替..."},
    {"title": "高寒环境（-35°C）驱动失效", "level": "工况环境痛点", "desc": "极寒环境下电容冻裂与漏水频发，要求 -40°C 宽温驱动..."}
  ],

  "SOCIAL_MEDIA_DATA": {
    "score": "Yandex / 2GIS 评分 4.6/5.0",
    "satisfaction": "电工好评率 92%",
    "pros": "配件极齐全、配电箱现场可配齐、积分返现划算",
    "cons": "智能家居配件偶有缺货、希望多增加极简轻奢面板",
    "source": "https://vk.com/kristall"
  },

  "IMPROVEMENTS_DATA": [
    {"title": "耐高寒超宽温驱动电源", "desc": "标配 -40°C~+50°C 宽温恒流隔离驱动，内置防雷抗浪涌保护。"},
    {"title": "俄标免零线单火智能开关", "desc": "针对老旧建筑无零线痛点，开发支持 220V 俄标底盒的 Tuya 单火触控面板。"}
  ],

  "STRATEGIES_DATA": [
    {
      "title": "选品与产品定制策略：主打全套 EAC 合规的耐高寒工商业 LED 照明与配电平替",
      "desc": "针对其工程客户高频采购品类，推出具备 TR CU 004/020 认证的高光效工矿灯与磁吸灯具，提供与标准 DIN 导轨兼容的断路器、浪涌保护器，综合降本 40%+。"
    },
    {
      "title": "价格带与包装规格策略：分级定价切入工程直供与零售分销，标配全俄文彩盒",
      "desc": "设置阶梯起订量（零售样单 MOQ 100-300 件，工程批量 MOQ 1000+ 件）；外包装采用高强度瓦楞纸箱及全俄文产品参数标签与 EAN-13 零售条码，适配终端货架直销。"
    },
    {
      "title": "质量合规与认证门禁：筑牢 EAC 准入与高寒可靠性背书，规避海关清关风险",
      "desc": "前置完备 EAC 证书及第三方俄标实验室耐低温（-40°C）检测报告；提供 3-5 年换新质保承诺，解决其核心客户对高寒工况故障的后顾之忧。"
    },
    {
      "title": "渠道切入与对接路径：切入 RAEC 联合集采与商业采购中心，提供快速打样试单",
      "desc": "首选对接总部商业采购中心及 RAEC 联合集采委员会，提供免费工程样品与测试报告；支持中俄跨境人民币（CIPS）直付通道，单票中欧班列 18-25 天快速交付。"
    }
  ]
}
```

---

## 质量与美学审计门禁 (Visual Quality Gates)

1. **结构化卡片全覆盖**：所有文本板块均必须通过 `XXX_DATA` 纯数据结构注入，严禁任何大段无格式裸文本。
2. **自动净化与自愈**：自动剥离 Emoji、去除法律后缀、清洗非法 HTML。
3. **生图双轨自愈（--auto-flow ➔ 内置生图技能降级）**：未指定横幅时优先直连本地 CDP 9222 驱动 Google Flow 自动生成 16:9 现代店面实景图并优化嵌入；若 Google Flow 生图失败（如 CDP 未连接、配额受限或连续渲染异常），**立即降级调用内置 `imagen` 技能或 `image-generator` 子代理**（同样必须使用纯英文提示词，严禁含中文国家名）生成 16:9 店面图，并通过 `--banner "<图片路径>"` 传入 `build_report.py` 完成嵌入与清理。
4. **知识图谱互联与任务闭环**：自动互联站内关联企业超链接，发布后自动回写 `/api/agent/tasks/complete`。
5. **过程临时文件自动清理（仅保留 HTML 报告）**：HTML 报告内置高保真 CSS、JS 与 Base64 门店横幅图，属于完全自包含的独立文件。流水线完成发布与回写后，必须自动清理构建过程中产生的中间临时文件（`report_data.json`、生成的本地 `.jpg` 店面图、`scratch/` 脚本等），确保客户档案目录下**仅保留最终的 `.html` 报告文件**。
