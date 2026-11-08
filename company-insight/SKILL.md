---
name: company-insight
description: 360度企业战略情报洞察工具。用于为特定企业生成深度战略情报报告，涵盖财务穿透、组织架构、采购逻辑、用户舆情及出口准入合规性分析。当用户需要调研潜在海外客户、竞争对手或合作伙伴时触发。
---

# Company Insight（360度企业洞察）

本技能用于生成专业、深度且具交互性的企业战略情报报告。它模仿顶尖咨询公司的逻辑，为中国出口企业提供一站式的"知己知彼"决策支持。

## 核心能力

1. **千字级企业深度画像**：深度解构企业的历史演进、核心基因与当前战略重点。
2. **财务穿透分析**：不仅列出最新全年销售额（营业额），更分析利润率变动、投资去向及潜在风险。
3. **决策链与采购实体解构**：从 C 级高管、亚洲采购代表处（在华注册采购实体）到执行层品类经理的职能分工、权责及对接通道分析。
4. **采购、竞争与合规深度报告**：涵盖非食品采购规模、主要市场竞争对手格局（横向竞品分析）、供应商布局、合规红线（德国供应链法、欧盟禁伐令、BSCI、法国 AGEC 法案等）等。
5. **用户舆情与产品建议**：整合真实用户评价，转化为供应商的产品优化建议。

## 执行工作流

### 0. 前置查重硬门禁（Hard Gate 0 · 最高优先级阻断）

**在启动深度全网搜索、抓取数据、撰写或生成报告之前，必须先跑查重脚本**（无论任务是「任务中心认领」还是「用户直接点名公司」）：

```bash
python .codebuddy/skills/company-insight/scripts/check_existing.py --company "<标准主体名>"
```

脚本调用平台服务端查重接口（`GET /api/agent/reports?company=...`），**退出码即结论**，供后续步骤直接串联判断：

| 退出码 | 输出标记 | 含义 |
|---|---|---|
| `0` | `[无重复]` | 平台未收录 → 进入新建模式，正常调研 |
| `3` | `[发现重复/已存在]` | 平台已收录 → **触发阻断**，按下方模式分支处理 |
| `1` | `[查重失败]` | 无法判定 → **不得当作"无重复"放行**，需向用户报告后停止 |

#### 命中后的硬阻断铁律

**若返回 `[发现重复/已存在]`，必须立即停止本行的一切后续工具调用**——严禁调用 `web_search` / `web_fetch` / 生图 / `write_to_file` / 报告生成脚本 / 发布脚本。随后按运行模式分流：

1. **无人值守自动化模式（本工作区默认，如 automation-2 / 4-2）**
   直接**自动跳过**：不做调研、不生成报告、不发布。
   处置动作：把命中信息（`title` + `id` + `primary_company` + `url`）写入 automation memory；若任务来自任务中心，照常调用 `POST /api/agent/tasks/complete` 结单；若任务来自清单，把清单状态列写为「调研完毕」。
   **理由：定时任务无人应答，任何"停下来问用户"都会让任务永久卡死。**

2. **交互模式（用户在场且未声明覆盖）**
   输出查重警示卡片并**结束当前回复**，等待用户明确选择后再继续：
   > 平台报告大厅中已收录《[标题]》（报告 ID：`[id]`，查看链接：[url]，发布日 [created_at]）。请问您是要直接查阅现有报告（结束当前任务），还是基于最新数据重新生成并**原地覆盖更新**？

3. **强制覆盖模式（仅当任务指令显式声明"强制覆盖 / 全量刷新"时）**
   记录 `matched[0].id` 与 `matched[0].primary_company`，然后：
   ① `<meta name="company_name">` **必须沿用** `primary_company`（保证服务端识别为同一主体）；
   ② 在 HTML `<head>` 注入 `<meta name="target_report_id" content="[id]">`；
   ③ 发布时使用 `python scripts/publish_stripped.py <报告>`（脚本会自动读取该 meta），或显式加 `--target-id [id]` 强制原地覆盖——**原有报告 URL 与已解锁状态保持不变**。

#### 匹配规则与已知限制（务必知悉）

- 服务端按报告的 `<meta name="company_name">`（返回字段 `primary_company`）匹配，**并兼容 `company_aliases` 别名**。
- 因此：**清单给的公司名若与标准主体名写法不同，需再用别名查一次**（例：清单名 `WINPLUSN.A.,LLC.` 对应的标准主体名是 `Winplus North America`）。命中后一律采用 `primary_company` 作为主名与标题前缀。
- **已知限制**：服务端对同一 `primary_company` 仅索引 1 条，`count` 不会返回历史遗留的第 2 条重复。所以查重能拦住"将要发生的重复"，但发现不了"已经存在的重复"——历史重复需另行人工清理。
- 平台 `POST /api/agent/publish` 本身是**按 title 幂等 upsert**（同标题＝覆盖），这是服务端兜底；**但不能依赖它替代本步骤**，因为标题一旦写歪就会新建重复报告。

#### 主体确权闸门（一次官网判定 + 一次限时存续查询）

查重通过后、进入「深度调研阶段」之前，只需确认一件事：**任务指向的公司当前是否在营、且下发域名是否真属于它**。确权的目的是决定「调研还是跳过」，不是把工商档案查完整——注册号、曾用名、股权沿革、财务口径全部属于「深度调研阶段」，**不得在这一关做**。

**第一步：访问官方域名（只试一次，不重试）**

- 用 `curl -sL --max-time 20`（跟随重定向）或 `web_fetch` 抓取任务下发的 `company_website`；仅当无域名或域名明显错配时，才按公司名推断主域名。
- **禁止**为绕过反爬反复更换 UA、上 Playwright、反复换工具重试：**1 次 curl + 1 次 web_fetch，用完即止**。
- 页面形态判定：

  | 页面形态 | 判定 | 下一步 |
  |---|---|---|
  | 含公司介绍/产品/联系方式等真实业务内容 | 在营 | 进入第二步 |
  | 域名停放/待售、`This site doesn't exist here`、主机商占位页（`Strona w przygotowaniu` / `Site en construction`） | 官网失效 | 进入第三步 |
  | HTTP 403 / 000 超时 / DNS 无法解析 | 不可达 | 进入第三步，**不换 UA 重试** |

**第二步：一致性校验（5 秒级，防"调研错对象"）**

官网能打开**不等于**主体正确（实测：`atlas.com.au` 是悉尼房产中介、`autotec.com` 是美国伯明翰公司、`axial.com.au` 跳去澳大利亚教育公司）。只核对两点：

1. 页面是否出现任务所给公司名（或其近似写法/品牌名/子品牌/集团名）；
2. 页面所在国家/城市是否与任务国别一致。

- 两点吻合 → **确权成功**，进入深度调研。
- 名称写法不同但国别一致（品牌名 ≠ 法人名的常态）→ 按 [美国：识别"清单名与网址品牌错配"的四步确权法] 交叉互证，能对上即继续调研，并在报告首段说明主体关系。
- 国别不符，或页面是完全无关的实体 → 判「域名错配」，进入第四步阻塞判定。

**第三步：存续状态兜底查询（限 1 次 / 限 60 秒）**

仅当官网「不可达」或「停放/占位」时执行，用途只有一个：区分「被反爬拦截的存续公司」与「真的没了」。**只查 Active / Deregistered 一个字段**——不查财务、不查沿革、不翻页、不做多口径去重。

- 优先 `curl` 直连官方注册库单条查询接口取结论：英国 Companies House、法国 `recherche-entreprises.api.gouv.fr`、挪威 Brønnøysund、澳洲 ABR、波兰 GLEIF / EU VIES 等。
- 查到 **Active** → **不阻塞**：以注册库信息完成确权，官网缺失的部分在报告中据实说明，照常调研。
- 查到 **Deregistered / 清算 / 破产 / extinguida / Erloschen / ceased trading** → 进入阻塞判定。
- 查不到、或 60 秒内无结果 → 进入阻塞判定，但 `reason` 必须写明「存续未验证」，**不得断言已倒闭**。

**第四步：阻塞判定与标记**

触发条件（任一即可）：① 官网为停放/待售/占位页；② 官网不可达且注册库无 Active 记录；③ 域名错配（页面主体与任务主体无关）；④ 注册库明确为注销/清算/破产。

- 阻塞时**禁止生成报告、禁止调用 `tasks/complete`**。调用 `POST /api/agent/tasks/fail`（请求头 `Authorization: Bearer automation_agent_secret`，请求体 `{"task_id": "<task_id>", "reason": "<原因>"}`）标记为 `failed`（返回 `{"success":true,"message":"任务异常已记录并归档","task":{...,"status":"failed"}}`）。
- **`reason` 必须按证据分档，禁止一律写「破产/倒闭」**（多数情况我们并不知道真相，错写会污染数据、断掉后续人工回捞）：

  | 证据 | `reason` 写法 |
  |---|---|
  | 官网 403/000，注册库无记录 | `官网不可达（HTTP 403 Cloudflare），注册库未查到存续主体，存续未验证` |
  | 官网停放/待售 | `下发域名已停放/待售（服务商：xxx），非企业站点` |
  | 注册库明确注销 | `注册库确认已注销（<库名> <注册号>，注销日 YYYY-MM-DD）` |
  | 域名错配 | `域名错配：<域名> 实为 <实际主体>（<国别>），与任务主体无关` |

- 随后把阻塞原因写入 automation memory（含 `seq_no`、公司名、国别、官网、每步失败证据），再认领下一个任务。
- 注意：`tasks/complete` 带 `status` 参数无效（仍要求 `report_id`，返回 400）；`tasks/block` 路径不存在（404）；唯一有效的异常标记接口是 `tasks/fail`。

> **行业标签一律忽略（强制）**：任务清单/任务中心的「行业」字段来自第三方名录，错标率极高（实测：汽修连锁被标 `Sports & Leisure Goods`、瓷砖建材被标 `Illumination`、货运代理被标 `Vehicle & Auto Parts`、教育机构被标 `Construction And Decoration Materials`）。**严禁用该字段判断公司类型、决定是否调研或阻塞**；业态一律以官网业务内容反推，并在报告首段显式纠偏（写明清单标签与实际业态的差异及误标成因）。`products` meta 的 GTB 54 品类映射，依据同样取自官网而非清单标签。

> 经验：本环境的通用搜索引擎（Bing/DuckDuckGo 经 curl）常被重定向、降权或拦截，确权时**优先直连官网与各国官方注册库**（第二步的一致性校验可省掉一次搜索），而非依赖搜索引擎召回。

### 1. 深度调研阶段

- **来源数量下限（强制要求）**：每个客户至少采集 **8~12 条真实可查证的信息来源**，覆盖以下维度，严禁只依赖官网 1~2 个来源就生成报告：
  1. **官网**（公司介绍、产品线、团队、新闻）—— 全模块基础；
  2. **财务/注册数据库**（如 Asiakastieto、North Data、Implisense、OpenCorporates、公司注册局）—— 用于查证真实营业额、EBIT、利润率变动、注册资本、董事；
  3. **贸易/进口数据**（如 52wmb、ImportGenius、Veritrade、Panjiva）—— 用于查证真实供应商清单与对华采购规模；
  4. **用户评价平台**（Trustpilot、谷歌地图、Facebook 评价）—— 用于舆情模块的真实好评/差评；
  5. **竞品对比信息**（行业报告、竞品官网、新闻）—— 用于渠道与竞争格局模块；
  6. **高管/团队资料**（官网团队页、LinkedIn）—— 用于决策链模块（C 级高管、采购负责人、在华实体）。
- **全网搜索**：使用 `web_search` 或 `web_fetch` 搜索目标公司的最新年度报告、官网新闻中心、行业新闻、以及其在亚洲/中国的采购办事处/实体名称与主要竞争对手。
- **财务数据获取**：重点关注最新财年或季度的全年销售额（营业额）、EBITDA 以及未来 3-5 年的投资计划。**禁止以"未公开披露（估算…）"敷衍财务模块**——必须至少尝试 3 个财务/注册数据库来源查证，查证不到才可标注"无公开信息"。
- **合规审计核查**：搜索该公司对供应商的特定审计要求（如 SMETA、BSCI、EcoVadis 分数要求）以及区域性环保法律法规准入限制（如法国 AGEC 法案等）。

### 2. 报告结构化

报告必须包含以下核心板块，**每个独立模块必须附带主要信息的来源链接**，详细要求见 [报告板块指南](references/report-sections.md)：**注入 section 的全部内容必须使用该文档末尾《内容子组件标准写法》定义的卡片化子组件**（正文段落 `text-justify indent-8`、信息卡 `p-3.5 rounded-xl bg-[#fdfbf7] border`、竞品卡带业态标签与「市场占位 / 竞争优劣」双段、注册信息 2×2 四列表、时间线圆点 `ring-4`）；**禁止裸文本堆砌与朴素等宽堆叠**，模板骨架已内置章节图标徽章与 `md:col-span-2` 非对称栅格，不要回退。

- **概览与历史**：千字概览（必须包含最新的全年销售额/营业额）、渠道店铺结构、注册及网址信息与历史大事件。
- **渠道深挖与竞争格局**：（针对零售商适用）渠道分布可视化、地理布局、主要市场竞争对手格局及消费人群画像。
- **自有品牌分析**：（针对零售商/渠道商适用）梳理不同品类的自主品牌（自有品牌）矩阵定位、所辖细分品类及对华贴牌采购商机。
- **财务与市场**：财务穿透与市场占位，重点拆解品类营收（非食品类占比）。
- **业务单元与决策链**：重点突出采购组织结构与亚洲采购办公室具体注册实体，把"找哪个部门、找谁、在哪提交"讲清楚。
- **供应链与合规**：采购图谱、主要供应商及其供应品类（供应商名称必须为具体公司名，不得为关联公司），以及合规红线。该板块梳理出的供应商名称将同步填入 `<meta name="suppliers">` 标签。
- **用户舆情**：用户之声与产品改进方向。
- **痛点与战略**：企业痛点与供应商实战建议。

### 3. 交互式报告生成

- **单文件自包含（强制要求，2026-09-12 实测沉淀）**：最终 HTML **不得依赖任何外部 CDN**。历史模板在 `<head>` 放了 4 个同步阻塞外链，合计约 1.9MB，浏览器必须全部下载完才能首屏渲染，冷缓存下表现为「打开很慢、甚至像打不开」：

  | 原外链 | 体积 | 问题 |
  |---|---|---|
  | `cdn.tailwindcss.com` | 407KB | 运行时 JIT，每次加载都要扫描全 DOM 重新编译 |
  | `cdn.jsdelivr.net/.../echarts.min.js` | 1.0MB | 体积大 |
  | `fonts.googleapis.com`（Inter） | — | **纯属浪费**：模板 CSS 本就是 `system-ui` 字体栈，该字体从未被使用；且 Google 域在国内 DNS 常阻塞 3s 以上 |
  | `unpkg.com/lucide@latest` | 438KB | 全量图标库；`@latest` 每次都要版本解析跳转 |

  正确做法：**构建时自动内联**。`scripts/build_report.py` 已接入 `scripts/inline_assets.py`，会自动完成——
  Tailwind 用 CLI 预编译为静态 CSS（约 12KB，替代 407KB 运行时 JIT）→ lucide 只内联用到的约 12 个图标 SVG（约 6KB，替代 438KB）→ ECharts 内联 → 删除 Google Fonts。产出约 **639KB** 单文件、**零外部请求**，冷缓存下也是秒开。
  手写生成脚本时，务必在产出 HTML 后调用一次：
  `python3 scripts/inline_assets.py <报告.html>`（原地改写并自动备份 `.bak.html`）。
  收尾自检项：`grep -c 'src="https\?://' <报告.html>` 里不得再有 `cdn.` / `unpkg` / `jsdelivr` / `googleapis`。

- **平台上传体积上限 1MB（强制约束，2026-09-12 实测）**：平台 nginx 的 `client_max_body_size` 为 1MB，**实测二分：请求体 1,048,003 字节通过、1,100,003 字节返回 HTTP 413 `Request Entity Too Large`**。所以内联不是"越大越全越好"，必须卡预算：
  - **ECharts 必须用按需裁剪版** `tmp/assets/echarts-slim.js`（约 528KB）。完整包 `echarts.min.js` 单文件就有 1,024,740 字节，**内联后必然突破 1MB → 上传必失败**。裁剪版只打包 pie/bar/line + tooltip/legend/grid + Canvas 渲染器；**若报告新增了 radar/scatter/gauge 等图表类型，必须先在 `tmp/echarts-slim/entry.mjs` 补上对应 import，再跑 `bash scripts/build_echarts_slim.sh` 重建**，否则图表会画不出来。
  - 裁剪构建脚本：`scripts/build_echarts_slim.sh`（产物 528KB，内含"新增图表类型要补 import"的提示）。
  - `inline_assets.py` 已内置预算校验：产出超过 900KB 会直接报 `[ERROR] 超出平台上传预算` 并给出对策，**不要再靠上传时报 413 才发现**（那时错误信息离根因很远）。
  - 极端情况下（正文过长等）可让 ECharts 退回 CDN 引用：`inline_assets.py` 在预估超预算时会自动保留 CDN script 标签，牺牲一点首屏速度换取上传可用。

- **元数据注入（强制要求）**：生成的 HTML 文档 `<head>` 区域必须注入以下精确的 `<meta>` 标签（多值标签使用英文半角逗号 `,` 分割）：

  ```html
  <meta name="category" content="customer">
  <meta name="summary" content="[150字以内的报告摘要说明]">
  <meta name="company_name" content="[有且仅有一个标准公司主名，如 BAUHAUS AG]">
  <meta name="company_aliases" content="[公司别名/曾用名列表，如 德国包豪斯, Bauhaus, Baus]">
  <meta name="company_website" content="[公司官方网站网址，如 https://www.bauhaus.info]">
  <meta name="competitors" content="[同业竞争对手「增强管道格式」列表，如 OBI|德国|https://www.obi.de|DIY建材连锁, Hornbach|德国|https://www.hornbach.de|建材家居连锁]">
  <meta name="products" content="[产品与品类列表，如 建材, 五金工具, 园艺]">
  <meta name="regions" content="[市场地区列表，如 德国, 欧洲。**硬约束：去重后总长度 ≤ 100 字符**]">
  <meta name="channels" content="[产品销售分销渠道简称列表，若主体本身就是渠道商则留空。如无法查证到真实公司名则留空]">
  <meta name="suppliers" content="[核心供应商简称列表（必须为具体公司名，且不得为该报告公司的关联公司），如 Würth, Kärcher。如无法查证到真实公司名则留空]">
  <meta name="customers" content="[核心买方/大客户简称列表（必须为具体公司名，且不得为该报告公司的关联公司），如 德国电信, 法兰克福机场。如无法查证到真实公司名则留空]">
  <meta name="sister_parents" content="[姐妹公司/母公司/同属集团简称列表，如 InterBauhaus。如无法查证到真实公司名则留空]">
  ```

  **实体名称规范化（强制要求）：**
  - `competitors`、`channels`、`suppliers`、`customers`、`sister_parents` 这五个实体类 meta 标签中的所有公司名称必须使用**简称**，去除法律形式后缀（GmbH, AG, Ltd., Inc., S.A., S.p.A., B.V., N.V., Co., Corp. 等）。
  - 示例：`Paulmann Licht GmbH` → `Paulmann`、`Ledvance GmbH` → `Ledvance`、`Signify Philips Hue` → `Signify`。
  - **无真实数据则留空（强制要求）**：如果某字段无法通过公开信息查证到真实的公司名称，该字段必须设为空值 `content=""`，**严禁**填入产业集群描述（如"中国广东照明产业集群"）、地域泛称（如"欧洲家具与建材连锁"）、渠道类型描述（如"OEM/ODM中国工厂"）等非公司实体的描述性文字。

  **`competitors` 增强管道格式（强制要求，2026-09-22 平台调度中心升级）：**

  平台后端与调度中心已支持通过**增强管道格式（`|`）**解析竞争对手的**所属国家、官网与简短业态**，用于：
  ① 发布报告触发竞品自动裂变时，调度中心可直接展示该公司的**业态标签**；
  ② 建立报告之间的**双向知识图谱互联**（自动生成超链接）。

  **段位规范（固定 4 段，顺序不可调换）：**

  ```
  competitors = 名称|国家|官网|简短业态简介
  ```

  | 段位 | 含义 | 要求 |
  |---|---|---|
  | 第 1 段 | **名称** | **必须是去除法律后缀的纯净商业名**（AG/GmbH/Ltd/Inc/LLC… 一律去掉），且与正文卡片标题 100% 一致 |
  | 第 2 段 | 国家 | 该国市场的通用中文国家名（如 德国、美国、法国） |
  | 第 3 段 | 官网 | 完整 URL（含 `https://`）；**无需填写时直接留空跳过** |
  | 第 4 段 | 业态简介 | **4~8 字**简述其商业形态/主营业务 |

  **跳过某段位的写法**（用连续 `||` 占位，段位顺序仍然保留）：

  ```
  名称|国家||业态        ← 跳过官网
  名称|||业态            ← 跳过国家与官网（能不用就不用，国家与业态都缺失会让图谱边信息量变差）
  ```

  **正确示例：**

  ```
  <meta name="competitors" content="OBI|德国|https://www.obi.de|DIY建材连锁, Hornbach|德国||建材家居连锁, toom|||建材超市">
  ```

  **业态简介写法参考（4~8 字，用「业态 + 主体」的复合词，不要写句子）：**

  | 场景 | 推荐写法 |
  |---|---|
  | 建材家居连锁 | 建材家居连锁 / DIY建材连锁 / 家居建材卖场 |
  | 折扣零售 | 折扣超市 / 折扣零售商 / 一元店连锁 |
  | 便利店 | 便利店连锁 / 连锁便利店 |
  | 照明 | 照明灯具制造商 / 照明品牌商 |
  | 服装 | 快时尚服装品牌 / 服装零售连锁 |
  | 电商 | 综合电商平台 / 垂直电商平台 |
  | 制造/分销 | 紧固件分销商 / 家用电器制造商 |

  **⚠️ 正文卡片标题一致性契约（强制）：** 正文「**3. 渠道分布与竞争格局**」等章节的卡片标题与正文提及，**必须 100% 精确使用与 Meta 管道第一段完全一致的纯净商业名**（如 Meta 写 `Sportmaster|丹麦||运动服饰零售`，则正文标题必须写 `Sportmaster`，**不得**写 `Sportmaster A/S`、`Sportmaster Denmark` 或 `运动服饰零售（Sportmaster）` 之类变体）。原因：平台在全网报告库中做**纯文本节点匹配**来注入图谱超链接，任何变体都会导致**超链接匹配静默丢失**（报告看似正常，但图谱断链）。

  **其余实体字段（`suppliers` / `sister_parents`）：** 同样支持管道格式（参与图谱互联的实体已被 `publish_report.py` 统一按 `split('|')[0].strip()` 清洗），但**第 1 段同样不得残留法律后缀**；`channels` / `customers` 保持原样（多值用逗号分隔的简称列表）。

  **`regions` 长度硬上限（强制要求，2026-08-30 实测）：**
  - 平台后端对该字段落库列有长度上限：**100 字符通过，101 字符即抛 HTTP 500**（与国家/地区数量无关，30 个重复名称因服务端去重后仅 3 字符仍可通过）。
  - 生成报告时，`regions` 必须按市场重要性降序排列并截断至 ≤ 100 字符（建议保留前 15–20 个核心市场）。
  - **完整的国家/地区清单必须写进报告正文**（例如以「全球销售网络」表格呈现），不能只存在于 meta 中，否则信息会在截断时丢失。
  - `publish_report.py` 已内置兜底：上传前会在内存中把超长 `regions` 截断到 100 字符并打印 `[FIX]` 提示，磁盘报告文件保持原样。

  **产品品类命名规范（强制要求）：**
  - `products` meta 标签中的品类名称以及报告正文中所有产品/品类的描述，**必须严格对齐** `references/GTB产品结构.xlsx`（本 Skill 自带）中的**54个标准行业名称**（即「行业名称 (Category CN)」列）。
  - 禁止使用自定义的品类简称（如"日用百货""服装鞋帽""家装维修"），必须分别替换为标准名称（如"家居用品""男女装/童装/内衣/鞋""五金/工具/建筑及装饰材料"）。
  - 映射步骤：分析目标企业的业务后 → 对照 `references/GTB产品结构.xlsx` 的54个品类逐一匹配 → 仅输出匹配到的标准品类名称 → 填入 `products` meta 及报告全文。
  - 示例对照：
    | 自定义名称（禁止） | GTB标准名称（必须使用） |
    |---|---|
    | 日用百货 | 家居用品 |
    | 服装鞋帽 | 男女装, 童装, 内衣, 鞋, 服装饰物及配件 |
    | 家装维修 | 五金, 工具, 建筑及装饰材料 |
    | 儿童玩具 | 玩具 |
    | 运动休闲 | 体育及旅游休闲用品 |
    | 文具 | 办公文具 |
    | 园艺用具 | 园林用品 |
    | 家居布艺 | 家用纺织品 |
    | 婴童用品 | 孕婴童用品 |
    | 有机食品/植物蛋白食品 | 食品 |

- **UI 规范强制对齐**：报告设计必须严格遵守 [ui-spec.md](references/ui-spec.md) 中的规范。在编码 HTML 之前，**必须先完整阅读并理解 ui-spec.md**，确保：
  1. **色彩体系**：使用暖沙乳白 `#fdfbf7` 为主背景、暖橘 `#ff641e` 为焦点色，禁用高饱和度红绿蓝紫。
  2. **字体排版**：使用系统无衬线字体。**字号只允许 4 档：封面 24px / 标题 16px / 正文与表格 12px / 标签与来源 10px**，细则见 [ui-spec.md](references/ui-spec.md) 的《字号层级（Type Scale）》，禁止使用 `text-sm`(14px)、`text-[11px]`、`text-xl`、`text-2xl` 等其他值。
  3. **圆角与阴影**：主卡片 22px、子容器 14~16px、标签 12px，阴影使用暖沙色系 rgba。
  4. **标签净化**：关联实体标签统一使用 `.report-tag` 轻沙配色，禁用彩色胶囊标签。
  5. **无 Emoji**：禁止任何 Emoji，使用 Feather Icons 风格 SVG 替代。
  6. **按钮样式**：使用 `.sand-btn` 水滴按钮样式。
  7. **⚠️ 区块底色与文字色对照（强制；2026-10-18 模板变更后已修订，2026-10-21 二次校正）**

     **白字落白底＝本技能的头号可见性事故**：字确实生成了，但颜色与底色几乎相同，视觉上等于「整段没显示」。**当前模板里只有 `{{SECTION_8_STRATEGIES}}` 一个是深色容器**，`{{SECTION_2_INSIGHTS}}` 自 2026-10-18 起已改为**浅色 `sand-card`**：

    | 占位符 | 容器背景 | 内容正确写法 | 绝对禁止 |
    |---|---|---|---|
    | `{{SECTION_2_INSIGHTS}}`（财务核心洞察） | **浅色 `sand-card`** | 三段式浅色子卡片：标题 `text-[#3c3935] text-xs font-bold`（前缀「洞察 N：」）+ 右上 `text-[10px]` 彩色状态标签 + 正文 `text-[#7a756f]` | `dark-card`、`text-[#fdfbf7]`、`text-[#cdc7bd]`、`dark-tbl` |
    | `{{SECTION_8_STRATEGIES}}`（实战建议） | 深色 `#3c3935` | 2~4 张浅色卡片 `bg-[#fdfbf7] rounded-2xl p-6`，标题 `text-[#ff641e]`、正文 `text-xs text-[#7a756f]` | 裸文本直铺、`dark-card` 网格包裹 |
    | 其余全部占位符 | 浅色（`#f6f3ec` / 白） | 正文 `#3c3935`、次要 `#7a756f`、焦点 `#ff641e` | `text-[#fdfbf7]`、`text-[#cdc7bd]` |

     **判据（改完必查）**：财务洞察区（`SECTION_2_INSIGHTS`）的 HTML 片段里，一旦出现 `dark-card` 或 `text-[#fdfbf7]` / `text-[#cdc7bd]`，即为不可见缺陷，必须改成默认深色文字。`scripts/validate_insight.py` 已内置该硬校验。

     下列 CSS **仅供兼容历史版式**，新报告不得再产生 `dark-card` 元素（模板未内置，需随内容一起注入 `<style>`）：
     ```css
     .src-link{color:#ff641e;text-decoration:none;border-bottom:1px solid rgba(255,100,30,.35);font-weight:500}
     .src-inline{font-family:ui-monospace,Menlo,monospace;font-size:.86em;background:rgba(160,109,68,.08);color:#3c3935;border:1px solid rgba(160,109,68,.12);border-radius:6px;padding:1px 5px}
     .dark-card .src-inline{background:rgba(255,251,247,.12);color:#fdfbf7;border-color:rgba(255,251,247,.18)}
     .dark-card .src-link{color:#ff8f52;border-bottom-color:rgba(255,143,82,.4)}
     .entity-link{color:#a06d44;text-decoration:none;border-bottom:1px dashed rgba(160,109,68,.45);font-weight:500}
     .entity-link::after{content:"↗";font-size:.78em;margin-left:1px;opacity:.75}
     .dark-card .entity-link{color:#ffd0ae;border-bottom-color:rgba(255,208,174,.45)}
     .dark-tbl thead th{background:rgba(255,251,247,.07)!important;color:#cdc7bd!important}
     .dark-tbl tbody td{color:#fdfbf7!important;border-color:rgba(255,251,247,.08)!important}
     .report-body p,.report-body li{font-size:15px;line-height:1.75}
     .report-body-sm p,.report-body-sm li{font-size:12px;line-height:1.7}  /* 仅兼容存量报告；新报告统一用 text-xs */
     ```
     > `.entity-link` 是发布阶段由 `publish_report.py` 的 `auto_link_entities()` **自动注入**的知识图谱超链接样式。样式定义在模板里即可（报告本身不预埋链接），无需手工在正文写 `<a class="entity-link">`。
     深色容器（仅 `SECTION_8_STRATEGIES`）的**直接子层**禁止把正文裸铺并使用 `text-[#3c3935]` / `text-[#7a756f]`（会与 `#3c3935` 底色同色）——正文必须落在浅色卡片内，卡片内可用 `text-[#7a756f]`。反之，**浅色区块（含 `SECTION_2_INSIGHTS`）内禁止出现 `text-[#fdfbf7]`、`text-[#cdc7bd]`、`dark-card`、`dark-tbl`**。**表格与正文统一为 12px（`text-xs`）**，标签与来源 10px，标题 16px，封面 24px（详见 ui-spec 的 Type Scale，禁止自选其他字号）。

     **⚠️ `{{SECTION_8_STRATEGIES}}`（实战建议）例外：禁止裸文本，必须用「浅色卡片」（2026-09-12 实战踩坑）**
     该段容器虽是深色 `#3c3935`，但模板契约明确要求「**策略卡片 ×2~4，标题 `#ff641e`，正文 `#3c3935`**」——`#3c3935` 的正文色只有在**浅色卡片**上才可读，故正确做法是往深色容器里放浅色卡片，而**不是**把正文裸铺在深色容器上。

     **⚠️ 模板已在 `{{SECTION_8_STRATEGIES}}` 外层内置 `<div class="grid grid-cols-1 md:grid-cols-2 gap-8">` 两列栅格**（见 `assets/report-template.html` 实战建议段）——**内容层只写卡片本身，严禁再套任何 grid 包裹层**。再套一层同款 grid 会让外层把内层容器当作 1 个单元格，4 张卡全部挤在左半格、间距翻倍（2026-10-21 实测踩坑：SKILL.md 旧版示例自带 grid 包裹，照抄即错，已更正为下方写法）。正确写法：

     ```html
     <div class="bg-[#fdfbf7] rounded-2xl p-6 text-[#3c3935]">
         <h4 class="text-base font-bold text-[#ff641e] mb-2">策略一：……</h4>
         <p class="text-xs text-[#7a756f] leading-relaxed">……</p>
     </div>
     <div class="bg-[#fdfbf7] rounded-2xl p-6 text-[#3c3935]">
         <h4 class="text-base font-bold text-[#ff641e] mb-2">策略二：……</h4>
         <p class="text-xs text-[#7a756f] leading-relaxed">……</p>
     </div>
     <!-- 共 2~4 张，平级排列；由模板栅格负责 2×2 布局，不要加外层 grid -->
     ```

     反面案例一（2026-09-12 踩坑）：套一层 `<div class="dark-card report-body grid grid-cols-1 md:grid-cols-2 gap-8">` 再塞裸 `<div>` 文本块 —— 与模板自带 grid 重复、卡片失去底色与内边距，整块变成无卡片的「文字墙」。
     反面案例二（2026-10-21 踩坑）：套一层**不带 dark-card 的干净 grid** `<div class="grid grid-cols-1 md:grid-cols-2 gap-8">`——同样与模板栅格重复，且因不含 `dark-card report-body grid` 字样而绕过旧版自检，危害更隐蔽。`validate_insight.py` 已内置该版式的强制校验（卡片数须为 2~4、`section id="strategy"` 区间内 `grid grid-cols` 只允许模板的 1 处、出现嵌套 dark-card grid、出现裸文本块均判 FAIL）。

    > **`dark-card` 反色包装现已全面停用**（2026-10-21 校正）：`SECTION_2_INSIGHTS` 容器早已是浅色 `sand-card`，再包 `dark-card` 会把 `#fdfbf7` 近白字直接铺在浅底上，整段「看起来没显示」——**历史存量报告中 908 份（占 65%）即因此缺陷**。`SECTION_8_STRATEGIES` 虽仍是深色容器，但契约要求内嵌浅色卡片，同样不需要 `dark-card`。凡新报告中出现 `dark-card` 即判 FAIL。
    `scripts/validate_insight.py` 已内置该版式的强制校验（策略卡片数 0 或超过 4、出现嵌套 dark-card grid、出现裸文本块、财务洞察区出现浅色字均判 FAIL）。
- **⚠️ 内容层栅格与 Tailwind 重编译（2026-10-21 返工教训）**：模板每个 section 已自带 `grid`，**禁止内容层再套一层 grid**（会让卡片只占半格、整体偏左）；正文段落必须带 `text-justify indent-8 text-sm leading-relaxed mb-4`；**改动内容层后必须重编译内联 Tailwind**——报告的 CSS 是生成时按当时类名预编译的，新增类（`indent-8` / `divide-x` / `grid-cols-2` / `text-[#7a756f]` / `text-[10px]`）没有规则、写了不生效：
  `python3 scripts/recompile_tailwind.py "<报告.html>"`
  单份历史报告返工可用一步完成（内容对齐 + 重编译）：`python3 scripts/restyle_legacy_report.py "<报告.html>"`

- **交互式报告生成与本地存储规范（强制要求）**：
  1. 使用 [报告模板 HTML](assets/report-template.html) 作为基础，并完整配置变量占位符 `{{CHART1_OPTION}}`、`{{CHART2_OPTION}}` 与 `{{CHART3_OPTION}}`。
  2. **本地存储路径规范**：所有生成的企业洞察报告统一保存在项目根目录下的 **`report/Company Insight/`** 文件夹中（若该文件夹不存在，必须先执行 `mkdir -p "report/Company Insight"` 自动创建）。
  3. 最终 HTML 报告必须直接输出至该文件夹中，禁止散落在项目根目录或临时目录。
- **可视化要求**：必须使用 **ECharts** 实现至少两个（推荐三个）交互式图表。
- **图像处理与门店横幅（强制要求）**：
  1. 对于拥有实体门店的渠道商/零售商，报告顶部标题处必须附带一张高质量的实体门店横幅大图（建议使用横屏 21:9 比例的建筑摄影格式），呈现类似于 `ica_insight_report` 的研报横幅风格。
     - **`banner_image` 必须带 `data:image/jpeg;base64,` 前缀**（2026-08-31 实战踩坑）。只填纯 Base64 串时 `img src` 无效，模板的 `onerror` 与 `hideBrokenBanner()` 会**静默隐藏整个横幅块**，报告顶部出现大片空白且不报错。`build_report.py` 现已内置自动补全并打印 `[FIX]`，但仍应主动写全前缀。
     - 无实体门店的品牌商/分销商（如 EMOS、Nedis 类 B2B 客户），可改用其**总部与中央仓实景**作为横幅，比例仍为 21:9。
  2. **标志真实一致性**：门店图片上的企业品牌标志、名称、颜色及特有外文标识（如希伯来文、瑞典文等标语）**必须与谷歌地图或官网中的真实店面及招牌完全一致**，严禁出现拼写错误或虚假的 AI 幻觉标志，必要时须根据真实店面照片进行精确绘图或图像重构。
  3. **自包含嵌入**：该图像一律通过 Base64 编码直接嵌入 HTML 模板中，禁止采用任何外部物理链接或相对路径。
  4. **加载失败自动隐藏（强制要求）**：若横幅图片缺失、Base64 为空、占位符未替换或图片加载失败（`onerror`），页面必须自动隐藏整个横幅块（`#storeBanner`），**只保留吸顶标题栏中的公司名、副标题等基本信息**。严禁在横幅位置渲染凌乱的装饰性大图（如无实际店面的占位 SVG、几何渐变图）。报告生成时必须沿用模板内已内置的横幅容错逻辑，不得删除 `#storeBanner` / `#storeBannerImg` 的容错代码。

### 4. 自动上传到 Globaltradebuddy 平台（强制执行）

报告生成并通过本地自检后，**必须立即调用本技能自带的发布脚本，将生成的自包含 HTML 报告自动推送上传至平台**：

1. 使用 `execute_command` 运行 `publish_report.py`（脚本位于本技能 `scripts/` 目录）：

   ```bash
   python ~/.workbuddy/skills/company-insight/scripts/publish_report.py <path/to/your/generated/html>
   ```

2. **自动发布与真实 ID 校验逻辑（强制要求）**：
   - 该脚本会自动读取 `.env` 中的 `GTB_API_URL` 配置（默认为 `https://marketgraphic.cn`）及 `AGENT_API_KEY`。
   - **`.env` 查找顺序**：当前工作目录 → 脚本所在目录向上逐级回溯 5 层。本技能根目录下的 `.env` 为指向 Globaltradebuddy 项目 `.env` 的**软链**（密钥外部化，禁止硬编码进技能文件）。移植到其他机器时若软链失效，请在技能根目录自建 `.env` 并写入 `GTB_API_URL` 与 `AGENT_API_KEY`。
   - **平台 500 兜底（实战经验）**：若 `publish_report.py` 因报告中的 `<meta name="category">` 标签被平台后端解析报错而失败，改用同目录的 `publish_stripped.py`（内存中剔除该 meta 后再上传，磁盘报告文件保持完整以供 `validate_insight.py` 自检）。
   - **平台 413 体积兜底（实战经验，2026-08-29）**：平台 Nginx 对请求体有约 1MB 上限（`413 Request Entity Too Large`）。AI 生成横幅若为 PNG，转 Base64 后动辄数 MB 必然超限。生成横幅后必须先压缩为 JPEG 再嵌入，macOS 命令：`sips -s format jpeg -s formatOptions 55 -Z 1200 banner.png --out banner.jpg`（约 200KB → 报告总量约 600KB，可稳定通过）；Linux 等价用 ImageMagick `convert -resize 1200x -quality 55`。上传报 413 时优先检查报告文件总大小而非接口本身。
   - **ECharts 内联与 413 的冲突（2026-09-12 实测，已在 `inline_assets.py` 内置守卫）**：`tmp/assets/echarts.min.js` 约 **1MB**，若把 ECharts 也内联进单文件报告，体积必然 >1MB 从而 100% 触发 413。因此 `inline_assets.py` 设有 `SIZE_BUDGET_BYTES = 900KB` 体积预算：预估内联后会超预算时**自动跳过 ECharts 内联并保留 CDN `<script>` 标签**（Tailwind 预编译 CSS 与 lucide 图标仍照常内联，约 20KB）。此时报告约 100–160KB，可稳定发布；仅 ECharts 一项走 CDN。**若报告仍报 413，优先排查横幅 Base64 体积**，而不是把 ECharts 改成内联。
   - 解析 HTML 中的 `<meta>` 标签（`company_name`, `summary`, `regions`, `products` 等）并校验标准品类名。
   - **实体超链接自动注入（知识图谱互联，2026-09-22 新增；2026-10-30 接口升级）**：发布前 `publish_report_file()` 会调用 `auto_link_entities()`，把 `competitors` / `suppliers` / `sister_parents` 中的实体名与**全网报告库**（`GET /api/agent/reports?all=true`，**单次全量请求**，服务端字段瘦身只返回 `id/title/primary_company/website/products`，鉴权用 `Authorization: Bearer <AGENT_API_KEY>`，超时 **8 秒**）比对，命中则在正文纯文本节点中注入指向对应报告的 `<a class="entity-link">` 超链接，实现报告间**双向图谱互联**。要点：
     - **废弃分页循环**（旧 `?page=N&pageSize=200` 递增方式已弃用，禁止再用）；
     - **优雅降级（Graceful Degradation）**：拉取超时或异常时**静默降级**——打印 `[WARN]` 并保留原始文本继续发布；超链接注入属增值展示，**不得因它受阻而记录"平台故障"或阻断主发布流程**；
     - 实体名一律先经 **`split('|')[0].strip()` 管道清洗**再匹配 —— 这是本次升级的核心，避免 `名称|国家|官网|业态` 的管道后缀导致匹配静默失败；
     - 只替换**纯文本节点**：`<script>`/`<style>` 整体掩码跳过、已在 `<a>…</a>` 内的文本跳过、标签属性不触碰；
     - 每个实体默认最多注入 2 处链接（`max_links_per_entity`），已存在指向同一报告的锚点时**不重复注入**（幂等）；报告库中不存在的主体静默跳过并打印 `[LINK] 未在报告库中找到（跳过）`；
     - 与控制台输出：`[LINK] competitors 管道解析: …` / `[LINK] 实体清洗(管道切分)后共 N 个；报告库命中 M 个…`；
     - **关闭开关**：`GTB_AUTO_LINK=0`（环境变量）或 `--no-auto-link`（命令行）。该环节属**增值操作，任何异常都不阻断发布**（失败只打印 `[WARN]`）。
   - 向 `/api/agent/publish` 发送 POST 请求。
   - **严格禁止预先捏造/猜想 UUID**：终端打印 `[OK] Report published successfully! ID: <真实UUID>`，必须严格以控制台返回的真实 ID 为准。
   - **强制探活校验（Verification Before Completion）**：在宣称完成或调用 `PATCH /api/agent/custom-requests` 之前，必须先使用 `curl` 探活 `GET https://marketgraphic.cn/reports/<真实UUID>` 并确认返回 `HTTP 200 OK`，之后方可将任务更新为 `completed`。

---

## 质量标准

- **无捏造原则**：联系人邮箱等私密信息如无法获取，必须标注为"无公开信息"，严禁捏造。
- **来源完整性（强制要求）**：报告每个独立模块（概览、渠道与竞争、财务、决策链、供应链、舆情）必须附真实可查证的信息来源链接（`<a class="src-link" ...>`），全报告来源链接总数不低于 8 条。禁止出现"整模块 0 来源"的情况；财务数据必须是查证值而非纯估算。
- **深度性**：概览模块必须达到 1000 字左右的深度分析，而非简单的列表。
- **报告总字数（强制要求，2026-10-01 定档「标准版」）**：最终 HTML 正文（**去 `<script>`/`<style>`/HTML 标签后的非空白字符数**，注意是**字符数、不是汉字数**）必须为 **8,000 – 12,000 字符**；低于 8,000 视为内容过薄、超过 12,000 必须删减（12,000 为硬上限）。换算口径：各 section 原始含标签字符数约为最终正文的 **1.85 倍**，据此估算首版预算。`scripts/validate_insight.py` 会在自检时打印实测值并对越界给出 `[WARN]`（不阻断发布）。**重点模块字数配额（2026-11-08 定档）**：财务核心洞察 ≤ 300、竞品对比与市场定位 ≤ 400、代工与贴牌商机 ≤ 230、社交媒体与营销 ≤ 180（字符，去标签非空白），四者合计 ≤ 1,110，较原口径减半；省下额度须转投决策链、采购地图与合规准入，总字数区间 8,000–12,000 不变。详见 [报告板块指南](references/report-sections.md)。
- **落地性**：报告的最后一章必须提供"针对中国供应商的实战建议"。
- **品类名称标准化**：报告全文（包括 meta 标签、ECharts 图表标签、品牌矩阵表格、策略建议）中所有产品/品类名称必须使用 `references/GTB产品结构.xlsx` 中的54个标准行业名称（即「行业名称 (Category CN)」列），严禁自创品类名。
- **图表完整渲染契约**：所有在 HTML 中声明了 `class="chart-container"` 且有 ID 的 `div` 占位，在 JS 中必须有独立对应的 `echarts.init()` 初始化及 `setOption` 渲染逻辑。禁止使用逻辑或（`||`）进行图表 DOM 短路式合并初始化，防止在页面上留下空白的图表卡片。
- **自动化自检**：报告生成并保存后，**必须**运行 `scripts/validate_insight.py` 对生成的 HTML 报告进行合规审计，确保满足 meta 标签完整度、标准品类映射、**competitors 增强管道格式与正文标题一致性**、Emoji 净化及图表无短路渲染的质量约束。
  - **`competitors` 管道格式审计（2026-09-22 新增，`audit_entity_pipeline()`）**：
    - **阻断级（ERROR，报告判 FAIL）**：① 首段主体名为空；② **首段残留法律形式后缀**（LLC/Inc/Ltd/AG/GmbH/Limited/Co./Corp./SpA/B.V./S.A./Pty/有限公司/株式会社 等）；③ 管道段位超过 4 段；④ **主体名未在正文中出现**（正文一致性契约违约）；⑤ 管道原始串（含 `|`）漏进正文。
    - **提示级（WARNING，不阻断）**：① 未使用管道格式（**存量旧报告向后兼容，不会因此被判 FAIL**）；② 缺国家段位；③ 官网段位不是完整 URL；④ 缺业态段位或业态字数偏离 4~8 字。
    - 该审计对 `suppliers` / `sister_parents` 亦做「首段非空」兜底校验；Meta 值与正文均做 HTML 实体还原（`&amp;` ↔ `&`），避免 `Church &amp; Dwight` 类名称误判。
- **自包含与规范存储（强制要求）**：
  1. 报告必须是**单文件 HTML**（图像 Base64 嵌入）。
  2. 报告必须保存在 **`report/Company Insight/`** 目录中，若目录不存在则自动创建。
  3. 任务结束前，**必须删除**所有过程中产生的临时图片、脚本及中间文件，仅在 `report/Company Insight/` 下保留最终的自包含 HTML 报告。
- **无需浏览器验证**：报告生成并保存后即可视为任务完成，**禁止**自动调用浏览器工具进行视觉验证。
- **上传与探活校验**：平台上传步骤必须在本地合规自检通过后才能执行，且必须通过 HTTP 200 探活验证后方可反馈 Report ID 并触发完成。

---

## 分市场数据源速查（实战沉淀，持续补充）

### 美国：海关提单数据源（对"全进口型品牌买家"最有效）
- **首选 `importinfo.com/<公司名slug>`（无需登录）**：单页可同时取得 ① 收货人标准地址与名称/地址变体 ② 提单总量 + 月度分布 + 近 30 天/90 天票数 ③ 卸货港与起运港结构（判断对华依赖度与产业带）④ **关联供应商清单（含批次计数与最近发货月）** ⑤ 逐票 Commodity 商品描述（可反推各供应商供货品类）⑥ 电话号码与邮箱线索。一页即可支撑「供应商清单 + 采购量级估算 + 物流通道建议」三个模块。
- 备选：`importyeti.com` 与 `panjiva.com` 已上 Cloudflare（403）；ImportGenius 需付费。
- **采购量级估算口径**：以收货主体近 12 个月提单票数为基数 × 单票箱数/重量区间 × 该品类常规 FOB 货值系数，得出年度进口货值区间并**显式标注"推定值、非查证值"**。对无自有工厂的品牌型买家，进口货值≈商品采购总额。

### 美国：识别"清单名与网址品牌错配"的四步确权法
名称与网址不属于同一品牌时，**不可直接判定"主体不明确"而跳过**，先做四步交叉确权：
1. 企业库的 **Legal Name** 字段（Crunchbase / PitchBook / Mergr）；
2. 目标品牌**官网的合同/协议/条款页签约主体**（如"XX, LLC DBA YY"条款）；
3. **监管机构登记**（USCG MIC 制造商标识档案、州务卿、商标局）——USCG 档案还常含**在华办公地址**这一高价值线索；
4. **商标权利人归属**（Trademarkia `owners/<公司名>`）。
四者互证即可确权并照常调研，同时在报告首段显式说明主体关系，避免后续误判。

### 美国：品牌型买家通用合规栈
UL/cETL（电气，LED 驱动走 UL 1598 / UL 8750）、FCC Part 15（电磁兼容）、加州 Prop 65（PVC 增塑剂/重金属/焊料含铅/铅酸电池）、**NFPA 701 与 CPAI-84 阻燃**（帐篷、天幕、旗帜等用于公共集会场所的纺织制品）、加州能效 Title 20/24、锂电池 UN38.3 + DOT/PHMSA。**在北美 B 端市场"电气认证即卖点"**——竞品常把 cETL 认证直接写入产品卖点，说明认证已从合规成本转为竞争资产。

### 品牌型买家（非零售连锁）的切入范式
1. **不要以自身品类身份推销**，而以其核心产品的"配件/夜间化/增值方案"提案（例：为充气人供应 LED 灯组、为帐篷供应电池灯带、为展位供应 LED 陈列灯与 GOBO 图案投影灯）。
2. 判断依据：其自有增值件 **SKU 数量少 + 占营收比重低 + 行业趋势明确指向该方向** = 供给缺口即机会窗口。
3. 卖点排序：**合规完备度（可直接上架）> 一体化整合供货（降其 SKU 管理成本）> 差价**。
4. 若其自述"客服/履约/质检/营销不外置"，则**无外包采购中介**，须直连美国总部；验厂与批检由其实体团队执行。

## 模板与脚本维护要点（踩坑记录，勿回退）

### 页头 logo 必须用超链接承载，不得用 `<img>`（2026-09-19 修复）

`report-template.html` 页头 "Powered by" 之后原本是一个 `<img src="data:image/png;base64,..." alt="Market Graphic">`。平台渲染 `contentHtml` 时会给页面内**所有 `<img>` 绑定"点击放大预览"行为**，导致该 logo 被点击时弹出图片预览，而不是跳转平台官网。

**正确写法：用 `<a>` + CSS `background-image` 承载同一张 base64 图，DOM 中不存在 `<img>` 元素**，平台的预览逻辑便找不到绑定目标，点击即为普通超链接跳转：

```html
<a href="https://marketgraphic.cn" target="_blank" rel="noopener noreferrer"
   aria-label="访问 Market Graphic 平台 www.marketgraphic.cn"
   style="display:block;width:68px;height:36px;background-image:url('data:image/png;base64,...');background-size:contain;background-position:center;background-repeat:no-repeat"></a>
```

要点：
- 尺寸按原图 **120×64（1.875:1）** 等比换算：原 `h-9`（36px）→ 宽 67.5px，取 68px；**不要**再依赖 Tailwind 任意值类（如 `w-[68px]`），用内联 `style` 才能保证无论 Tailwind 预编译结果如何都生效。
- base64 字符集 `A-Za-z0-9+/=` 不含引号，故 `url('...')` 用单引号包裹、外层 style 用双引号是安全的。
- **只包一层 `<a>` 而保留内部 `<img>` 不可靠**——平台的图片预览多为事件委托，仍可能被拦截。必须去掉 `<img>` 标签本身。
- 正文里的 `<img id="storeBannerImg">`（横幅）保持原样：它空 src 时由 `hideBrokenBanner()` 隐藏，不可点击，无需改造。
- 已发布的历史报告**不会自动生效**，需用相同 `title` 重新 `publish_stripped.py`（平台按标题幂等 upsert，ID 与 URL 不变）。

### 横幅永远不显示的 Bug（2026-09-12 修复）
`report-template.html` 的 `hideBrokenBanner` 原用 `src.indexOf('{{BANNER_IMAGE_BASE64}}')` 探测「占位符未替换」。但构建脚本先把占位符替换成空串，该表达式退化为 `src.indexOf('')`，**恒返回 0**，于是无论是否提供横幅图，横幅都被隐藏。`build_report.py` 里原本有一处字符串修补想绕开它，但执行时机在替换之后，是**永不生效的死代码**（已删除）。
正确写法：模板里改用**不带花括号的裸串** `src.indexOf('BANNER_IMAGE_BASE64')` —— 构建脚本替换的是含花括号的 `{{BANNER_IMAGE_BASE64}}`，裸串会存活；而真实 Base64 数据不可能包含它。**禁止改回含花括号的写法。**

### 自检脚本的图表节点误报（2026-09-12 修复）
`validate_insight.py` 原用 `<div[^>]+id=["\']...` 抓图表容器，会命中 `data-page-node-id="..."` 这类复合属性名（外部 HTML 编辑器会给每个元素批量写入该属性），把普通节点误判为图表容器并报「存在但未被 JS 引用」。已改为先取 `<div ...>` 标签、再用 `(?:^|\s)id=` 精确取独立 id 属性。**若报告文件被第三方编辑器处理过（含 `data-page-node-id`），务必用新版自检脚本。**

### 双副本同步
项目级 `.codebuddy/skills/company-insight` 与全局 `~/.workbuddy/skills/company-insight` 是两份独立副本（非软链）。改动任一份后必须同步到另一份，否则自动化运行时会出现规则漂移。

## 平台接口能力边界（2026-09-12 全量实测，含前端源码逆向）

把站点 `_buildManifest.js` 与 `pages/admin/reports` 前端 chunk 挖出来后，完整接口面如下（勿再重复试错）：

| 能力 | 接口 | 鉴权 | 说明 |
|---|---|---|---|
| 新建/覆盖报告（Agent） | `POST /api/agent/publish` | Agent Key | 必填 `title` + `contentHtml`；**按 title 幂等 upsert：同标题＝覆盖原报告（ID/URL 不变），改标题＝新建**；payload 可选 `target_report_id` 强制执行原地覆盖 |
| 新建报告（后台） | `POST /api/admin/reports/upload` | 仅校验 body，`rawHtml` 必填 | 参数 `rawHtml/category/summary/industry_ids/country_ids/manualTags`，**无 reportId/覆盖开关**；Agent 日常用不着它 |
| **查重检索（Agent）** | `GET /api/agent/reports?company=<公司名>`（亦支持 `product` / `region` / `search`；鉴权 `Authorization: Bearer <AGENT_API_KEY>`） | Agent Key | **服务端查重**，返回 `{exists, count, matched[{id,title,primary_company,category,market_region,website,created_at,url}]}`。匹配键为报告 `<meta name="company_name">`（即 `primary_company`）并兼容 `company_aliases`。封装脚本：`scripts/check_existing.py`（退出码 `0`=无重复 / `3`=已存在 / `1`=查重失败）。**同名消歧（2026-10-30 新增）**：加 `--website <官网URL>` 启用根域名判定——候选与我方官网 **apex domain 一致＝跨国同源分支，阻断**；全部候选均带 website 且根域名**完全不同**（如英国 Beka `beka-cookware.com` vs 智利 Beka `beka.cl`）＝独立同名企业，**消歧放行（退出码 0，输出 `[消歧放行]` 说明行）**；我方无官网或候选缺 website 时**保守阻断** |
| 只读列表 | `GET /api/agent/reports`（不带查询参数时按 `page`/`pageSize` 分页，返回 `{total,page,pageSize,reports}`）/ `GET /api/admin/reports/list`（**需管理员登录**） | Agent Key | 只读 |
| 改标签 | `POST /api/admin/reports/update-tags` | `{reportId, industry_ids, country_ids}` | 不校验管理员，可调用 |
| 改实体 | `POST /api/admin/reports/update-entities` | `{reportId, marketRegion, companies, competitors, suppliers, customers, channels, sisters, products}` | 改后重算图谱连线 |
| 删除 | `POST /api/admin/reports/delete` | `{reportId}` 或 `{reportIds:[...]}` | **必须管理员登录**，Agent Key 返回 403 |
| 其它 | `/gc`、`/download`、`/recalculate-relations` | 管理员 | — |

**核心结论（2026-09-12 实测修正，此前结论有误，务必看完）：`POST /api/agent/publish` 是「按标题 upsert」，即**\*\*用同一个 `title` 重新发布＝覆盖更新原报告，ID 与 URL 都不变**。

实测证据：把 `LookOurWay - 360° 企业战略情报报告` 重新发布一次后——
- 返回体里的 `id` 就是原来的 `6e6840b2-…`；
- `GET /api/agent/reports` 的 `total` **1308 → 1308，无新增**；
- 全站 `LookOurWay` 条目**始终只有 1 条**，URL 不变；
- 该条目跳到列表首位，`market_region` 等字段同步刷新为新文件里的 meta。

**所以"改版上线"的正确做法就是直接用相同标题重发，不要去找什么 update 接口、更不要试图改数据库。** 之前之所以误判为"不可就地替换"，是因为只探测了显式的 update/PATCH 类接口（那些确实全 404：`/api/admin/reports/{update,edit,replace,update-content,update-html,save,modify,update-report}`、`/api/agent/reports/{id}`、`/api/agent/reports` 的 DELETE/PATCH/PUT）——**upsert 语义隐藏在 publish 的默认行为里，不在接口名上**，靠枚举路径永远发现不了。

反向注意：**这也意味着标题是幂等键，标题改了就会变成新报告**。因此同一主体的报告标题必须稳定复用（含公司名写法），不要把标题当成随手可改的展示文案。
