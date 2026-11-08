#!/usr/bin/env bash
# 构建「按需裁剪」的 ECharts，供报告内联使用。
#
# 为什么需要裁剪：公司洞察报告要把 ECharts 内联进 HTML 才能做到零外部请求，
# 但平台上传有 nginx 体积上限（实测 1MB / 1048576 字节，超限返回 413），
# 而 ECharts 完整包 minified 就有 1,024,740 字节，几乎占满全部配额。
# 按需只打包报告实际用到的图表类型与组件后约 528KB，可安全内联。
#
# 报告常用图表：pie（财务构成）、bar + line 双轴（渠道/供应链），
# 组件：tooltip / legend / grid；渲染器：Canvas。
# 若后续报告引入新图表类型（如 radar/scatter/gauge），须在本文件的 entry.mjs 里补上对应 import 并重新构建。
#
# 用法：bash build_echarts_slim.sh
# 产物：tmp/assets/echarts-slim.js
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="$SKILL_DIR/tmp/echarts-slim"
OUT="$SKILL_DIR/tmp/assets/echarts-slim.js"

# 优先使用 NODE_BIN 指定的 node bin 目录，未指定或无效时回退到 PATH
NODE_BIN="${NODE_BIN:-}"
if [ -n "$NODE_BIN" ] && [ -x "$NODE_BIN/npm" ]; then
  NPM="$NODE_BIN/npm"
  NPX="$NODE_BIN/npx"
else
  NPM="$(command -v npm)" || { echo "[ERR] 找不到 npm（可用 NODE_BIN 指定 node bin 目录）"; exit 1; }
  NPX="$(command -v npx)"
fi

mkdir -p "$BUILD_DIR" "$SKILL_DIR/tmp/assets"
cd "$BUILD_DIR"

[ -f package.json ] || printf '{"name":"echarts-slim","private":true,"type":"module"}\n' > package.json

cat > entry.mjs <<'EOF'
import * as echarts from 'echarts/core';
import { PieChart, BarChart, LineChart } from 'echarts/charts';
import { TooltipComponent, LegendComponent, GridComponent } from 'echarts/components';
import { LabelLayout } from 'echarts/features';
import { CanvasRenderer } from 'echarts/renderers';

echarts.use([PieChart, BarChart, LineChart, TooltipComponent, LegendComponent, GridComponent, LabelLayout, CanvasRenderer]);
window.echarts = echarts;
EOF

if [ ! -d node_modules/echarts ] || [ ! -d node_modules/esbuild ]; then
  echo "[INFO] 安装 echarts@5.4.3 与 esbuild ..."
  "$NPM" install --no-audit --no-fund --loglevel=error echarts@5.4.3 esbuild
fi

echo "[INFO] 打包 ..."
"$NPX" esbuild entry.mjs --bundle --minify --format=iife --target=es2020 \
  --outfile="$OUT" --log-level=error

SIZE=$(wc -c < "$OUT" | tr -d ' ')
echo "[OK] 产出 $OUT ($SIZE 字节 / $((SIZE/1024)) KB)"
if [ "$SIZE" -gt 700000 ]; then
  echo "[WARN] 体积偏大，内联后可能逼近平台 1MB 上限，建议检查是否引入了多余图表类型"
fi
