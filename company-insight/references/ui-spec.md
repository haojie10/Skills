# 市场图谱 App 视觉体验与 UI 规范

生成的所有 HTML 报告必须严格遵循以下 UI 规范，确保报告可直接上传至市场图谱 App 使用。

---

## 一、核心色彩体系（70-20-10 原则）

| CSS 变量名 | 色值 | 视觉权重 | 业务定位与设计意图 |
|------------|------|----------|-------------------|
| `--bg-main` | `#fdfbf7` | 70% | 主背景色：护眼极柔和暖乳白，作为报告网页的底色，传达高端纸张质感 |
| `--bg-sub` | `#f6f3ec` | 20% | 结构辅助色：无框容器承载色、输入框背景及二级卡片底色 |
| `--color-accent` | `#ff641e` | 10% | 焦点强调色：极富活力的暖阳橘（橘红），仅用于关键指标数据、高亮文字 |
| `--color-text` | `#3c3935` | - | 主要文字色：柔和石墨深灰，用于标题、段落正文 |
| `--color-muted` | `#7a756f` | - | 次要描述色：烟灰灰色，用于标注、表单 Label、辅助性提示文字 |

### 图谱关系与图例专用色

- **客户洞察 / 竞争 / 供销关系** 标识色：`#ff641e`（橘红色）
- **品类分析 / 经营 / 涉及关系** 标识色：`#7a756f`（烟灰色）

---

## 二、字体与排版规范

**字体系列：**
```css
font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
```

### 字号层级（Type Scale，2026-11-08 定档，唯一权威）

报告正文**只允许以下 4 个档位**。任何模块、任何组件都不得引入其他字号（禁止 `text-sm`/14px、`text-[11px]`、`text-lg`、`text-xl`、`text-2xl`、`text-[13px]` 等）：

| 层级 | 用途 | 字号 | Tailwind 类 | 字重 / 行高 |
|---|---|---|---|---|
| T1 封面 | 报告主标题、横幅标题 | **24px** | `text-[24px]` | 700 / 1.25 |
| T2 标题 | 章节标题（`h3`）、子模块标题（`h4`）、策略卡标题 | **16px** | `text-base` | 700 / 1.4 |
| T3 正文 | 段落 `p`、表格 `td`/`th`、卡片正文、卡片小标题 | **12px** | `text-xs` | 正文 400 / 1.75；卡片小标题 700 / 1.5 |
| T4 辅助 | 状态标签、来源链接、脚注、图表坐标与图例 | **10px** | `text-[10px]` | 500 / 1.4 |

**执行细则：**

- **正文与表格同为 12px**，是报告唯一的阅读字号；任何段落都不得写作 14px 或 13px。
- **卡片小标题与正文同尺寸（12px）**，层级只靠 `font-bold` 与颜色区分——不要再给卡片标题放大字号，否则会与 T2 撞车。
- **T2 同时承载章节标题与子模块标题**，二者层级靠「章节编号 + `mb-4` 间距 + 颜色」区分，不靠字号。
- **封面区**（横幅标题、报告主标题）统一 24px；`h1`/`h2` 标签本身不再单独设 `font-size`。
- **图表内部**：ECharts 的 `axisLabel`/`label`/`legend.textStyle`/`tooltip` 固定 `fontSize: 10`（T4）；图表标题若需呈现，用 12（T3）。
- 历史 CSS `.report-body-sm p{font-size:13px}` 仅为兼容存量报告保留，**新报告不得使用该类**。
- `scripts/validate_insight.py` 会扫描全文字号类，出现白名单 `{10, 12, 16, 24}` 以外的值即输出 `[WARN]`。

**信息脱敏原则：** 报告中的 ID、密钥、编码等敏感/技术字符串必须隐藏或脱敏（如仅截取前 8 位加 `...` 呈现）。

---

## 三、结构、圆角与阴影

- **大板块/主卡片圆角：** `22px`
- **子容器/二级卡片圆角：** `14px ~ 16px`
- **标签/徽章圆角：** `12px`
- **细边框：** `border: 1px solid rgba(160, 109, 68, 0.08)` 或 `1px solid rgba(15, 23, 42, 0.06)`
- **默认阴影：** `box-shadow: 0 4px 12px rgba(160, 109, 68, 0.03);`
- **浮动卡片阴影：** `box-shadow: 0 6px 20px rgba(160, 109, 68, 0.02);`
- **悬停阴影：** `box-shadow: 0 6px 16px rgba(160, 109, 68, 0.08);`

---

## 四、标签组件与多色纯净化

所有关联实体标签（关联公司、相关品类、涉及渠道）不得使用彩色胶囊标签，必须使用以下轻沙配色：

```css
.report-tag {
  background: rgba(160, 109, 68, 0.05);
  color: #3c3935;
  border: 1px solid rgba(160, 109, 68, 0.15);
  padding: 4px 10px;
  border-radius: 12px;
  font-size: 0.75rem;
  font-weight: 500;
  display: inline-block;
}
```

---

## 五、无 Emoji 净化规则

- **坚决禁用 Emoji：** 无论标题、按钮、警告提示还是正文开头，禁止出现任何 Emoji 图标。
- **矢量图标替代：** 如需点缀图标，必须使用单色极细线条 SVG 矢量图形（推荐 Feather Icons 风格，`stroke-width="1.1"` 或 `1.5`，颜色随文字或焦点色变化）。

---

## 六、按钮交互规范

按钮不使用深重纯色填充，利用背景色反差实现呼吸感：

```css
.sand-btn {
  background: #f6f3ec;
  border: none;
  border-radius: 22px;
  color: #ff641e;
  padding: 10px 24px;
  font-weight: 300;
  box-shadow: 0 4px 12px rgba(160, 109, 68, 0.03);
  transition: all 0.3s cubic-bezier(0.16, 1, 0.3, 1);
  cursor: pointer;
  font-size: 0.85rem;
}
.sand-btn:hover {
  background: #fdfbf7;
  box-shadow: 0 6px 16px rgba(160, 109, 68, 0.08);
  transform: translateY(-1px);
}
```

---

## 七、品牌标识与页脚官网链接规范

所有生成的 HTML 报告必须在以下两个位置完整展示 Market Graphic 品牌 Logo 与官方网址：

1. **吸顶导航栏 / 头部右上角 (Header)**：
   - 包含 `Powered by` 说明文字紧随官方品牌 Logo 图标（以 Base64 内嵌），保持排版轻量紧凑，无需重复堆叠文字。
2. **报告底部 (Footer)**：
   - 底部不放置 Logo，保持极简纯粹；在最下方居中附带官方主站超链接：`<a href="https://marketgraphic.cn" target="_blank">www.marketgraphic.cn</a>`，样式采用品牌橘色 `#ff641e`。
