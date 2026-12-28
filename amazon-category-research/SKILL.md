---
name: amazon-category-research
description: |
  亚马逊品类科学细分与热销分级研究技能（支持可见浏览器本地登录/验证复用）。以 Best Seller 榜单代表"卖得好"、关键词搜索结果代表"整体供给"，
  对去重后的产品做数据驱动的分类体系归纳，按"上榜占比 vs 供给占比 + 月销 + 评论"给细分品类分级（S/A/B/C），
  列出每个细分的代表产品与链接（合并变体与换链接同款），并基于真实评论原文提炼痛点（每条引用都逐字校验，禁止捏造），
  最终输出一份完整的 HTML 研究报告指导产品开发。
  触发条件：
  - 用户提到「品类研究」「品类细分」「细分品类分级」「哪些细分卖得好/卖得不好」「亚马逊痛点分析」「amazon-category-research」
  - 用户要求针对某站点某品类做科学分类、热销分级、真实评论痛点总结并输出 HTML 报告
---

# Amazon Category Research（亚马逊品类科学细分与热销分级）

## 核心原则（必须遵守）

1. **分类从数据里归纳，不套模板**：先读完全部产品清单，再设计分类体系；不确定的产品放 `OTHER`，绝不硬塞进某一类。
2. **每个归类都要有原文依据**：`evidence_quote` 必须是该产品标题/卖点/参数里的原文片段，脚本会校验。
3. **痛点只能来自真实评论原文**：每条痛点必须引用评论原文（`quote` 逐字摘录），脚本逐字比对，不通过的引用会被剔除。
   不得根据常识、行业经验或亚马逊 AI 摘要补写痛点；评论里没有的问题就不写。
4. **事实与推断分开**：开发建议写在 `insights.json`，每条必须带 `based_on`（痛点 ID / 细分 ID / `metric:指标名`），报告中以"推断"样式展示。
5. **遇到验证码立即停止，交由用户本人处理**：脚本在非交互/无头模式下检测到验证码会保存进度并退出（退出码 3），不得以任何方式绕过、破解或自动等待验证码；应引导用户先在本机终端运行 `crawl.py login --marketplace <站点>` 在可见浏览器中手动登录或完成验证，再续跑采集。
6. **数据局限必须在报告里如实说明**（脚本已内置）。

## 环境

- Python：`C:\Python314\python.exe`（需 playwright、Pillow、requests）
- 脚本目录：`C:\Users\066\.gemini\config\skills\amazon-category-research\scripts`（下文用 `$S` 表示）
- 研究目录（run-dir）：放在当前工作区，例如 `<工作区>\amazon_research\FR_台灯_20261228`（下文用 `$R` 表示）
- 数据结构说明见 `references/schemas.md`，**写 JSON 前先读它**。

## 标准流程

```
① 明确范围 → ② 找榜单节点 → ③ 采集榜单+搜索 → ④ 采集详情与评论 → ⑤ 去重
→ ⑥ AI 归纳分类体系并归类（脚本校验）→ ⑦ 细分分级 → ⑧ AI 提炼痛点（脚本逐字校验）→ ⑨ 写结论与建议 → ⑩ 生成 HTML
```

### ① 明确范围并准备本地浏览器会话（先问清楚再动手）
确认：站点（US/UK/DE/FR/IT/ES/JP）、品类、研究范围边界（例如"台灯"是否包含书桌灯/夹灯/小夜灯）、2~4 个当地语言的搜索关键词。
范围外的产品不删除，在分类体系中标 `in_scope: false`，报告附录中列出。

**准备本地浏览器会话（推荐，避免频繁触发人机验证）**：
- 若 `C:\Users\066\.gemini\config\skills\amazon-category-research\profiles\<站点>` 尚不存在，或采集遇到退出码 `3`（Captcha）：
  请用户自己在 PowerShell 终端运行一次：
  ```powershell
  C:\Python314\python.exe $S\crawl.py login --marketplace UK
  ```
  在弹出的可见浏览器窗口中由用户本人完成登录/验证并设置当地邮编，回到终端按回车关闭即可。
- 之后的 `discover` / `collect` / `details` 会**自动复用** `profiles\<站点>` 中的本地会话（也可用 `--headed` 可见窗口运行，或 `--no-profile` 强制匿名模式）。

### ② 找 Best Seller 榜单节点
```powershell
C:\Python314\python.exe $S\crawl.py discover --marketplace FR --keyword "lampe de chevet" --keyword "lampe de table" --run-dir $R
```
脚本打开头部商品详情页，汇总它们 BSR 所属的榜单类目及链接。选 1~3 个与研究范围最匹配的**细分节点**（不要选"Luminaires"这类大类），必要时与用户确认。

### ③ 采集榜单 + 搜索结果
```powershell
C:\Python314\python.exe $S\crawl.py collect --marketplace FR --run-dir $R `
  --bestseller-url "<节点1>" --bestseller-url "<节点2>" `
  --keyword "lampe de chevet" --keyword "lampe de table" --search-pages 3
```
每个节点采集 Top100（2 页），每个关键词采集前 N 页搜索结果。输出 `$R\listing.json`。

### ④ 采集详情页与评论（耗时最长，可断点续跑）
```powershell
C:\Python314\python.exe $S\crawl.py details --marketplace FR --run-dir $R --delay 2.5
```
- 每个商品约 5~10 秒；200 个商品约 30 分钟，用后台任务运行。
- 采集：品牌、卖点、参数、BSR、父 ASIN/变体、星级分布、详情页可见评论（约 8~13 条）、亚马逊 AI 摘要（仅参考）。
- 退出码 3 = 遇到验证码：如实告诉用户，稍后重跑同一命令会跳过已缓存的商品。
- 输出 `$R\products.json`。

### ⑤ 去重
```powershell
C:\Python314\python.exe $S\dedup.py --run-dir $R
```
合并同父 ASIN 变体、主图几乎一致、主图相似 + 标题相似、同品牌标题高度相似的链接。**抽查 `$R\dedup_report.md`**：
误合并写入 `dedup_overrides.json` 的 `split`，漏合并写入 `merge`，然后重跑。输出 `$R\groups.json`。

### ⑥ 归纳分类体系并逐个归类（AI 完成 + 脚本校验）
```powershell
C:\Python314\python.exe $S\classify.py export --run-dir $R
```
1. 逐批**完整阅读** `classify_input_*.md`（不要只看前几批）。
2. 设计分类体系写入 `$R\taxonomy.json`：
   - 一级 `level1` = 产品形态/用途（用户买它干什么，例如"床头氛围台灯""书桌护眼灯""儿童小夜灯"）；
   - 二级 `level2` = 该形态下最能区分购买决策的一个维度（造型/材质/供电/核心功能，按品类选最有区分度的那个）；
   - 细分之间互斥、定义可操作（看标题和卖点就能判断）；细分数量一般 6~15 个，每个至少 2 组；
   - 必须包含 `OTHER`（无法判断）；范围外的形态设 `in_scope: false`。
3. 逐个产品组归类写入 `$R\classification.json`，每条带 `evidence_quote`（原文片段）、`reason_zh`、`confidence`。
4. 校验，直到通过：
```powershell
C:\Python314\python.exe $S\classify.py validate --run-dir $R
```
`OTHER` 占比 > 15% 时要补充或调整细分，再重新归类。把分类体系的要点给用户过目（可边跑后续步骤边等反馈）。

### ⑦ 细分分级
```powershell
C:\Python314\python.exe $S\analyze.py --run-dir $R
```
输出 `$R\segments.json`：每个细分的上榜数、供给数、需求指数、月销下限、评论量、价格带、综合分、S/A/B/C 等级和提示（供不应求/供给过剩/样本不足/品牌集中）。公式写在脚本头部并会展示在报告里。

### ⑧ 提炼真实痛点（AI 完成 + 脚本逐字校验）
```powershell
C:\Python314\python.exe $S\reviews.py export --run-dir $R --top 10
```
1. 逐个阅读 `reviews_input\<细分ID>.md`。
2. 写 `$R\pain_points.json`：每个细分的 `pain_points` 与 `praises`；每条至少 1 条证据，**尽量列出所有提到该问题的评论**（提及数 = 证据条数）。
   - `quote` 从评论原文**逐字复制**一段（≥8 个字符，原语言，不翻译、不改写、不拼接两段），`quote_zh` 写中文翻译；
   - 痛点按"用户实际描述的问题"命名，不要上升为没有证据的工程原因；
   - 某细分评论很少时如实少写，可在 `ALL` 下写跨细分共性痛点。
3. 校验：
```powershell
C:\Python314\python.exe $S\reviews.py verify --run-dir $R
```
查看 `$R\verify_report.md`，被剔除的引用要修正（从原文重新复制），不要删掉校验逻辑或放宽规则。

### ⑨ 写结论与开发建议
写 `$R\insights.json`：`executive_summary`（5~8 条核心结论）、`segments.<ID>.verdict_zh / recommendations`、`development_priorities`。
每条必须带 `based_on`。写完再跑一次 `reviews.py verify`（同时校验 insights 引用）。

### ⑩ 生成报告
```powershell
C:\Python314\python.exe $S\report.py --run-dir $R --title "英国站台灯" --out "<工作区>\英国站台灯_品类研究报告.html"
```
报告采用「上半部分全局总览 + 下半部分细分筛选」双区结构，零外链 CDN 依赖：
- **上半部分（全宽占满屏幕）**：SECTION 01 核心结论 → SECTION 02 研究方法、通俗分级规则卡片与数据局限 → SECTION 03 分类体系树 → SECTION 04 分级总览（提示列平铺表 + 纯内联 SVG 供需气泡图与综合分柱状图，悬停看详情、点击跳转）→ SECTION 05 卖得好 vs 卖得不好 → SECTION 06 产品开发优先级。
- **下半部分（左详情 + 右侧吸顶筛选栏）**：SECTION 07 细分详情（指标、推断建议、痛点及原文引用、认可点、去重后的代表产品与橙色高亮月销标签）；右侧「细分品类筛选器」使用 `position: sticky` 随下半部分上拉并吸顶固定（无收起按钮），点击实时联动切换。
- 默认不渲染跨细分共性痛点区块及附录（SECTION 08）。

## 交付前自检
- [ ] `classify.py validate` 通过，`OTHER` ≤ 15%
- [ ] `reviews.py verify` 无 `[ERROR]`，被剔除的引用已处理
- [ ] 抽查 3 个细分的代表产品：图片/标题确实属于该细分
- [ ] 抽查 `dedup_report.md` 的合并是否合理
- [ ] 回复用户时说明样本量、评论数和未登录模式的局限，给出报告链接
