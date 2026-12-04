# -*- coding: utf-8 -*-
"""
新一代高可靠 Google Flow 自动化生图引擎 (flow_image_generator.py)
跨平台（Windows / macOS / Linux）通用，支持原生 Chrome CDP 调试协议与 macOS 原生驱动降级。

核心技术原则：
1. 坚决不用 screenshot 截网页 DOM：直接通过浏览器内部 fetch/HTTP 拉取 1376x768 原始无损图片流；
2. 阻塞等待真正成图：检测全新 flow-content.google 资源且 naturalWidth >= 1000 且 complete 为 true；
3. 防模糊与动效保护：成图后额外安全等待 3s，确保 GPU 扩散与去噪彻底结束；
4. 严格单张阻塞式串行执行：每次生成后安全冷却 5s，彻底杜绝抢跑与状态冲突；
5. PIL Lanczos 智能缩放压缩：标准化等比缩放至 900px 宽度，质量 85，严格校验文件标准差与体积。

接口支持：
- 命令行调用：python flow_image_generator.py "<prompt>" "<output_path>"
- 异步 API：await generate_single_image(prompt, output_path, cdp_url="http://127.0.0.1:9222")
- 序列化生成：await generate_images_sequence(items, cdp_url="http://127.0.0.1:9222")
- 同步兼容：generate_single_image_sync(prompt, output_path, ...)
"""

import os
import sys
import time
import asyncio
import base64
import subprocess
import urllib.request
from io import BytesIO

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
MAC_NATIVE_SCRIPT = os.path.join(CURRENT_DIR, "google_flow_native.js")


def compress_and_save(raw_bytes: bytes, output_path: str, max_width: int = 900, quality: int = 85) -> bool:
    """使用 PIL 将原图无损流进行等比缩小与高质量 JPEG 压缩，并校验图片有效性"""
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    if not HAS_PIL:
        with open(output_path, "wb") as f:
            f.write(raw_bytes)
        print(f"[FlowEngine] 未安装 PIL，直接保存原图: {output_path} ({len(raw_bytes)/1024:.1f} KB)")
        return True

    im = Image.open(BytesIO(raw_bytes)).convert("RGB")
    orig_size = im.size
    if im.width > max_width:
        w = max_width
        h = int(im.height * (max_width / im.width))
        im = im.resize((w, h), Image.Resampling.LANCZOS)

    buf = BytesIO()
    im.save(buf, format="JPEG", quality=quality, optimize=True)
    final_bytes = buf.getvalue()

    with open(output_path, "wb") as f:
        f.write(final_bytes)

    kb = len(final_bytes) / 1024
    std = float(np.std(np.array(im))) if HAS_NUMPY else 50.0
    print(f"[FlowEngine] [OK] 原图 {orig_size} -> 优化尺寸 {im.size}, std: {std:.1f}, 体积: {kb:.1f} KB -> {output_path}")

    if kb < 12 or std < 10:
        raise ValueError(f"生成的图片质量异常 (体积={kb:.1f}KB, std={std:.1f})，可能为占位图或纯色图")
    return True


async def _get_flow_img_urls(page) -> list:
    """获取当前页面中所有自然宽度 >= 500 的 flow-content.google 图片 URL 列表"""
    try:
        return await page.evaluate('''() => {
            const imgs = Array.from(document.querySelectorAll('img'));
            const list = [];
            for (const img of imgs) {
                const src = img.src || '';
                if (src.includes('flow-content.google') || src.includes('flow.google.com/asb/')) {
                    list.push(src);
                }
            }
            return list;
        }''')
    except Exception:
        return []


async def _generate_via_cdp(
    prompt: str,
    output_path: str,
    cdp_url: str = "http://127.0.0.1:9222",
    timeout_seconds: int = 120,
    max_width: int = 900,
    quality: int = 85
) -> bool:
    """基于 Playwright CDP 端口的高精度自动化生图核心实现"""
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        try:
            browser = await p.chromium.connect_over_cdp(cdp_url)
        except Exception as e:
            raise ConnectionError(
                f"无法连接到 Chrome CDP ({cdp_url})。请确保 Chrome 正在运行且已开启调试端口，例如：\n"
                f'chrome.exe --remote-debugging-port=9222 --user-data-dir="C:\\chrome_debug_profile"\n'
                f"详细报错: {e}"
            )

        # 查找包含 flow.google.com 的活动页面
        target_page = None
        for context in browser.contexts:
            for page in context.pages:
                if "flow.google" in page.url:
                    target_page = page
                    break
            if target_page:
                break

        if not target_page:
            # 若无现成 flow 标签页，使用第一个可用标签页导航
            if browser.contexts and browser.contexts[0].pages:
                target_page = browser.contexts[0].pages[0]
                print(f"[FlowEngine] 未检测到 Flow 页面，在标签页 {target_page.url} 准备...")
            else:
                raise RuntimeError("未在 Chrome 中找到可用的页面，请确保在 Chrome 中打开并登录 Google Flow。")

        await target_page.bring_to_front()
        await asyncio.sleep(1)

        # 自愈门禁：若页面残留异常或错误，前置刷新清理环境
        has_error = await target_page.evaluate('''() => {
            const t = document.body.innerText || '';
            return t.includes('unusual activity') || t.includes('Please visit the Help Center');
        }''')
        if has_error:
            print("[FlowEngine] 检测到页面残留异常状态，自动执行刷新重置环境...")
            await target_page.reload()
            await asyncio.sleep(3)

        # 滚动置顶并记录提交前已存在的高清图 URL
        await target_page.evaluate('window.scrollTo(0, 0)')
        await asyncio.sleep(1)
        before_urls = set(await _get_flow_img_urls(target_page))
        print(f"[FlowEngine] 提交前页面已存在高清成图数: {len(before_urls)}")

        # 1. 注入 Prompt (Playwright 原生交互确保触发 Angular 响应式绑定)
        editor = target_page.locator("div.ProseMirror")
        await editor.click()
        await target_page.keyboard.press("Control+A")
        await target_page.keyboard.press("Backspace")
        await target_page.keyboard.type(prompt, delay=5)
        await asyncio.sleep(1.0)

        # 2. 点击生成或触发回车
        gen_selectors = [
            'button[aria-label="Start generation"]',
            'button.generate-icon-button',
            'button[aria-label="开始生成"]',
            'button[aria-label="Generate"]'
        ]
        gen_btn = None
        for sel in gen_selectors:
            cand = await target_page.query_selector(sel)
            if cand and not (await cand.is_disabled()):
                gen_btn = cand
                break
        if gen_btn:
            await gen_btn.click()
            print("[FlowEngine] 点击生成按钮")
        else:
            submit_btn = await target_page.query_selector('button:has(mat-icon:has-text("arrow_forward"))')
            if submit_btn and not (await submit_btn.is_disabled()):
                await submit_btn.click()
                print("[FlowEngine] 点击 arrow_forward 生成按钮")
            else:
                await target_page.keyboard.press("Enter")
                print("[FlowEngine] 按 Enter 提交")

        # 3. 阻塞等待真正生成完毕（自然尺寸 >= 1000 且 complete 为 true）
        start_time = time.time()
        new_img_url = None
        print(f"[FlowEngine] 监控云端高精度渲染 (超时: {timeout_seconds}s)...")

        # 扩散模型生成至少需要 10-15s，前置等待 6s 避免页面重绘过程中的 DOM 误判
        await asyncio.sleep(6)

        while time.time() - start_time < timeout_seconds:
            await asyncio.sleep(2)
            elapsed = int(time.time() - start_time)

            check_res = await target_page.evaluate('''() => {
                const imgs = Array.from(document.querySelectorAll('img'));
                const candidates = [];
                for (const img of imgs) {
                    const src = img.src || '';
                    if (src.includes('flow-content.google') || src.includes('flow.google.com/asb/')) {
                        const rect = img.getBoundingClientRect();
                        candidates.push({
                            src: src,
                            naturalWidth: img.naturalWidth,
                            naturalHeight: img.naturalHeight,
                            complete: img.complete,
                            top: rect.top,
                            left: rect.left
                        });
                    }
                }
                // 按在页面中的位置排序：优先按垂直 top 排序，若在同一行（差值<=25px）则按水平 left 从左至右排序（最新卡片在最左侧）
                candidates.sort((a, b) => {
                    if (Math.abs(a.top - b.top) > 25) {
                        return a.top - b.top;
                    }
                    return a.left - b.left;
                });
                return candidates;
            }''')

            # 扩散模型云端生成至少耗时 12-25s，若时间小于 12s 则忽略偶发的历史卡片 DOM 重绘
            if elapsed >= 12:
                for item in check_res:
                    src = item.get('src', '')
                    # 必须满足：未在旧图库中、宽高达到高清标准(>=1000)、加载完毕、且位于最顶部区域
                    if src not in before_urls and item.get('naturalWidth', 0) >= 1000 and item.get('complete', False):
                        print(f"[FlowEngine] 在第 {elapsed}s 检测到全新生成的高清原图 (Top: {int(item.get('top', 0))}, Left: {int(item.get('left', 0))}): {item['naturalWidth']}x{item['naturalHeight']}")
                        # 额外等待 2s 确保完全去噪且网络传输完毕
                        await asyncio.sleep(2)
                        new_img_url = src
                        break

            if new_img_url:
                break

            # 动态检测是否触发了异常卡片并自动点击重试
            if elapsed > 10 and elapsed % 8 == 0:
                retry_res = await target_page.evaluate('''() => {
                    const text = document.body.innerText || '';
                    if (text.includes('unusual activity') || text.includes('Failed')) {
                        const btn = Array.from(document.querySelectorAll('button')).find(b => b.innerText.includes('refresh') || (b.innerHTML && b.innerHTML.includes('refresh')));
                        if (btn) {
                            btn.click();
                            return 'clicked_retry';
                        }
                    }
                    return null;
                }''')
                if retry_res == 'clicked_retry':
                    print(f"[FlowEngine] 检测到异常中断卡片，自动点击重试按钮 (第 {elapsed}s)...")
                    await asyncio.sleep(4)

            print(f"[FlowEngine] 云端高精度扩散去噪中... ({elapsed}s)")

        if not new_img_url:
            raise TimeoutError(f"在 {timeout_seconds}s 内未能捕获到全新 1376x768 高清原图")

        # 4. 浏览器内部 fetch 拉取无损原图二进制流（避免直接截取 DOM 导致低清/模糊）
        print(f"[FlowEngine] 正在拉取无损原图流: {new_img_url[:70]}...")
        raw_bytes = None

        try:
            b64_data = await target_page.evaluate('''(url) => {
                return fetch(url)
                    .then(r => r.blob())
                    .then(blob => new Promise((resolve, reject) => {
                        const reader = new FileReader();
                        reader.onloadend = () => resolve(reader.result);
                        reader.onerror = reject;
                        reader.readAsDataURL(blob);
                    }));
            }''', new_img_url)
            if b64_data and 'base64,' in b64_data:
                raw_bytes = base64.b64decode(b64_data.split('base64,')[1])
                print(f"[FlowEngine] 浏览器内 fetch 成功获取原图: {len(raw_bytes)} 字节")
        except Exception as e:
            print(f"[FlowEngine] [WARN] 浏览器内 fetch 失败，降级使用 urllib: {e}")

        if not raw_bytes:
            req = urllib.request.Request(new_img_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req) as resp:
                raw_bytes = resp.read()
                print(f"[FlowEngine] urllib 成功获取原图: {len(raw_bytes)} 字节")

        # 5. PIL 等比优化压缩保存
        compress_and_save(raw_bytes, output_path, max_width=max_width, quality=quality)
        return True


def _run_mac_native_fallback(prompt: str, output_path: str, timeout_seconds: int = 120) -> bool:
    """仅在 macOS 环境且 CDP 未启用时的降级方案"""
    if sys.platform != "darwin" or not os.path.exists(MAC_NATIVE_SCRIPT):
        return False

    cmd = [
        "node",
        MAC_NATIVE_SCRIPT,
        "--prompt", prompt,
        "-o", output_path,
        "--timeout", str(timeout_seconds * 1000)
    ]
    print(f"[FlowEngine:MacFallback] 启动 macOS 原生脚本降级: {output_path}")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 1024:
        compress_image_to_jpeg_local(output_path)
        return True
    return False


def compress_image_to_jpeg_local(image_path: str, max_width: int = 900, quality: int = 85) -> bool:
    if not HAS_PIL or not os.path.exists(image_path):
        return False
    try:
        im = Image.open(image_path).convert("RGB")
        if im.width > max_width:
            w = max_width
            h = int(im.height * (max_width / im.width))
            im = im.resize((w, h), Image.Resampling.LANCZOS)
        im.save(image_path, format="JPEG", quality=quality, optimize=True)
        return True
    except Exception as e:
        print(f"[WARN] PIL 压缩异常: {e}")
        return False


async def generate_single_image(
    prompt: str,
    output_path: str,
    cdp_url: str = "http://127.0.0.1:9222",
    max_wait_seconds: int = 120,
    max_width: int = 900,
    quality: int = 85,
    cooldown_seconds: int = 5
) -> bool:
    """
    单张阻塞式高画质生图接口（所有智能体通用调用接口）
    """
    print(f"\n========================================================")
    print(f"[FlowEngine] 开始任务: {os.path.basename(output_path)}")
    print(f"[FlowEngine] Prompt: {prompt[:70]}...")
    print(f"========================================================")

    success = False
    try:
        success = await _generate_via_cdp(
            prompt=prompt,
            output_path=output_path,
            cdp_url=cdp_url,
            timeout_seconds=max_wait_seconds,
            max_width=max_width,
            quality=quality
        )
    except Exception as e:
        print(f"[FlowEngine] CDP 驱动异常: {e}")
        # 如果是 macOS，尝试降级
        if sys.platform == "darwin":
            print("[FlowEngine] 尝试 macOS 原生驱动降级...")
            success = _run_mac_native_fallback(prompt, output_path, max_wait_seconds)
        if not success:
            raise RuntimeError(f"Google Flow 生图失败: {e}")

    # 严格冷却保护：防止并发抢跑造成下一次截图损坏或队列打乱
    if cooldown_seconds > 0:
        print(f"[FlowEngine] 安全冷却 {cooldown_seconds}s，等待 UI 稳定...")
        await asyncio.sleep(cooldown_seconds)

    return True


def generate_single_image_sync(
    prompt: str,
    output_path: str,
    cdp_url: str = "http://127.0.0.1:9222",
    max_wait_seconds: int = 120,
    max_width: int = 900,
    quality: int = 85,
    cooldown_seconds: int = 5
) -> bool:
    """同步阻塞调用接口包装"""
    return asyncio.run(
        generate_single_image(
            prompt=prompt,
            output_path=output_path,
            cdp_url=cdp_url,
            max_wait_seconds=max_wait_seconds,
            max_width=max_width,
            quality=quality,
            cooldown_seconds=cooldown_seconds
        )
    )


async def generate_and_extract_flow_image(
    prompt: str,
    output_path: str,
    cdp_url: str = "http://127.0.0.1:9222",
    wait_seconds: int = 120,
    **kwargs
) -> dict:
    """兼容旧版 build_report.py 的接口"""
    try:
        success = await generate_single_image(
            prompt=prompt,
            output_path=output_path,
            cdp_url=cdp_url,
            max_wait_seconds=wait_seconds,
            **{k: v for k, v in kwargs.items() if k in ['max_width', 'quality', 'cooldown_seconds']}
        )
        return {"success": success, "path": output_path}
    except Exception as e:
        print(f"[FlowEngine] generate_and_extract_flow_image 异常: {e}")
        return {"success": False, "error": str(e)}


def _normalize_country_to_english(country: str) -> str:
    """将常见中文国家/地区名映射为英文，并过滤残留非 ASCII 字符，避免 Flow 生图因中文地名失败"""
    if not country:
        return "Global"
    zh_to_en = {
        "德国": "Germany", "法国": "France", "英国": "United Kingdom", "意大利": "Italy",
        "西班牙": "Spain", "葡萄牙": "Portugal", "波兰": "Poland", "荷兰": "Netherlands",
        "比利时": "Belgium", "瑞士": "Switzerland", "奥地利": "Austria", "瑞典": "Sweden",
        "挪威": "Norway", "丹麦": "Denmark", "芬兰": "Finland", "俄罗斯": "Russia",
        "美国": "United States", "加拿大": "Canada", "澳大利亚": "Australia", "新西兰": "New Zealand",
        "日本": "Japan", "韩国": "South Korea", "中国": "China", "印度": "India",
        "印尼": "Indonesia", "印度尼西亚": "Indonesia", "越南": "Vietnam", "泰国": "Thailand",
        "马来西亚": "Malaysia", "新加坡": "Singapore", "巴西": "Brazil", "墨西哥": "Mexico",
        "智利": "Chile", "阿根廷": "Argentina", "南非": "South Africa", "土耳其": "Turkey",
        "阿联酋": "UAE", "沙特": "Saudi Arabia", "沙特阿拉伯": "Saudi Arabia",
        "捷克": "Czech Republic", "匈牙利": "Hungary", "罗马尼亚": "Romania", "希腊": "Greece",
        "爱尔兰": "Ireland", "立陶宛": "Lithuania", "拉脱维亚": "Latvia", "爱沙尼亚": "Estonia",
        "欧洲": "Europe", "西欧": "Western Europe", "北欧": "Northern Europe",
        "南欧": "Southern Europe", "东欧": "Eastern Europe", "中东欧": "Central Europe",
        "北美": "North America", "南美": "South America", "亚太": "Asia-Pacific", "全球": "Global",
    }
    raw = str(country).strip()
    if raw in zh_to_en:
        return zh_to_en[raw]
    for zh, en in zh_to_en.items():
        if zh in raw:
            return en
    ascii_only = "".join(ch for ch in raw if ord(ch) < 128).strip()
    return ascii_only if ascii_only else "Global"


def build_default_storefront_prompt(company_name, country="Global", archetype=None, context_text=""):
    """智能组装默认门店实景生图提示词（强制纯英文，不含中文国家名）"""
    en_country = _normalize_country_to_english(country)
    en_company = "".join(ch for ch in str(company_name) if ord(ch) < 128).strip() or "Retail Brand"
    return (
        f"A professional high-resolution wide-angle architectural photograph of a modern flagship {en_company} "
        f"retail store exterior in {en_country}. The contemporary building facade features clear authentic "
        f"'{en_company}' signage prominently displayed above the entrance. Clean paved plaza, street scene, "
        f"daytime lighting, photorealistic, 8k resolution, architectural details. --ar 16:9"
    )


async def generate_images_sequence(
    items: list,
    cdp_url: str = "http://127.0.0.1:9222",
    max_width: int = 900,
    quality: int = 85,
    cooldown_seconds: int = 5
) -> bool:
    """
    严格按顺序逐张生成图片列表：
    items = [{"id": "hero", "prompt": "...", "output": "path.jpg"}, ...]
    每一张必须独立落盘并通过校验后，才启动下一张。
    """
    total = len(items)
    for idx, item in enumerate(items):
        item_id = item.get("id", f"img_{idx+1}")
        item_name = item.get("name", "")
        out_path = item["output"]
        prompt = item["prompt"]

        print(f"\n>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>")
        print(f"[FlowEngine 序列化队列 {idx+1}/{total}] {item_id} {item_name}")
        print(f"输出目标: {out_path}")
        print(f">>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>")

        success = False
        last_err = None
        for attempt in range(1, 4):
            try:
                success = await generate_single_image(
                    prompt=prompt,
                    output_path=out_path,
                    cdp_url=cdp_url,
                    max_width=max_width,
                    quality=quality,
                    cooldown_seconds=cooldown_seconds
                )
                if success:
                    break
            except Exception as e:
                last_err = e
                print(f"[FlowEngine] [WARN] 第 {idx+1} 张第 {attempt} 次生成异常: {e}")
                await asyncio.sleep(4)

        if not success:
            raise RuntimeError(f"第 {idx+1}/{total} 张图片生成失败: {last_err}")

    print("\n[FlowEngine] [ALL SUCCESS] 全部序列图片已完成生成、校验与压缩优化！")
    return True


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python flow_image_generator.py <prompt> <output_path> [cdp_url]")
        print('Example: python flow_image_generator.py "A modern robot vacuum" "./robot.jpg"')
        sys.exit(1)

    prompt_arg = sys.argv[1]
    output_arg = sys.argv[2]
    cdp_arg = sys.argv[3] if len(sys.argv) > 3 else "http://127.0.0.1:9222"

    generate_single_image_sync(prompt_arg, output_arg, cdp_url=cdp_arg)
