# 数据结构说明（Agent 需要手写的 4 个 JSON）

所有文件放在 run-dir 下，UTF-8 编码。脚本生成的文件（listing / products / groups / segments / pain_points_verified）不要手改。

## 1. taxonomy.json — 分类体系

```json
{
  "category_name_zh": "台灯",
  "target_scope": "法国站家居台灯（床头/桌面/书桌），不含落地灯、吸顶灯",
  "dimension_logic": "一级按产品形态与用途划分；二级在各形态内按最影响购买决策的维度（灯罩造型/供电方式）划分",
  "segments": [
    {"id": "S01", "level1": "床头氛围台灯", "level2": "布艺灯罩·插电触控",
     "name_zh": "布艺灯罩触控床头灯", "definition": "有布艺/亚麻灯罩、底座或灯体触控调光、插电使用的床头灯",
     "in_scope": true},
    {"id": "S02", "level1": "床头氛围台灯", "level2": "无线充电便携",
     "name_zh": "无线充电便携台灯", "definition": "内置电池可脱离电源线使用的台灯（含蘑菇灯、餐厅灯）", "in_scope": true},
    {"id": "X01", "level1": "范围外", "level2": "儿童投影/玩具灯",
     "name_zh": "儿童投影玩具灯", "definition": "星空投影、卡通玩偶造型夜灯", "in_scope": false},
    {"id": "OTHER", "level1": "其他", "level2": "", "name_zh": "无法判断", "definition": "信息不足无法归类", "in_scope": true}
  ]
}
```
- `id` 用短编码（S01…、X01…），`OTHER` 必须存在。
- `definition` 要可操作：看标题/卖点就能判定，并写清与相邻细分的边界。

## 2. classification.json — 逐组归类

```json
{
  "G001": {"segment_id": "S01", "evidence_quote": "Lampe de Chevet Tactile", "reason_zh": "标题写明触控床头灯，卖点提到亚麻灯罩", "confidence": "high"},
  "G002": {"segment_id": "OTHER", "evidence_quote": "", "reason_zh": "标题只有品牌和型号，无形态信息", "confidence": "low"}
}
```
- 键 = groups.json 中的 `group_id`，必须覆盖全部产品组。
- `evidence_quote`：从该组标题/卖点/参数**原样复制**的片段（非 OTHER 必填，脚本校验）。
- `confidence`：high / medium / low。

## 3. pain_points.json — 痛点与认可点

```json
{
  "segments": {
    "S01": {
      "pain_points": [
        {"id": "S01-P1", "title_zh": "触控反应不灵敏/误触发",
         "description_zh": "多名用户反映需要多次触摸才响应，或夜间自行亮灯",
         "evidence": [
           {"review_id": "B0XXXXXXX1#3", "quote": "il faut toucher plusieurs fois", "quote_zh": "要摸好几次（才有反应）"},
           {"review_id": "B0XXXXXXX7#1", "quote": "s'allume toute seule la nuit", "quote_zh": "夜里自己会亮"}
         ]}
      ],
      "praises": [
        {"id": "S01-G1", "title_zh": "暖光柔和适合睡前", "description_zh": "…", "evidence": [ … ]}
      ]
    },
    "ALL": {"pain_points": [ … 跨细分共性痛点 … ], "praises": []}
  }
}
```
- `review_id` 取自 `reviews_input/*.md` 中方括号里的 ID（格式 `ASIN#序号`）。
- `quote` 必须是该评论标题或正文中**连续的原文片段**，≥8 个字符，保留原语言；不要翻译、改写、删字、拼接。
- 一条评论只计一次；提及数 = 通过校验的不同评论数。
- ID 规则：痛点 `<细分ID>-P<n>`，认可点 `<细分ID>-G<n>`，跨细分 `ALL-P<n>`。

## 4. insights.json — 结论与建议（推断）

```json
{
  "executive_summary": [
    {"text_zh": "无线充电便携台灯是唯一 S 级细分：上榜 18 组，需求指数 1.9，供不应求", "based_on": ["S02", "metric:demand_index"]}
  ],
  "segments": {
    "S01": {"verdict_zh": "供给最多但上榜占比低于供给占比，属于红海",
            "recommendations": [{"text_zh": "触控芯片选型优先抗干扰方案，解决误触发投诉", "based_on": ["S01-P1"]}]}
  },
  "development_priorities": [
    {"title_zh": "优先开发：带电量显示的无线充电蘑菇灯", "text_zh": "…", "based_on": ["S02", "S02-P2", "metric:sales_lb_sum"]}
  ]
}
```
- 每条都必须有 `based_on`；引用的痛点 ID 必须是通过校验保留下来的。
- `metric:` 后接 segments.json 中的字段名（如 demand_index、bs_count、sales_lb_sum、price_median）。
- 只写数据能支撑的结论；没有数据支撑的猜测不要写。
