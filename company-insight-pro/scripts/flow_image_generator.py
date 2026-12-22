# -*- coding: utf-8 -*-
"""
新一代高可靠 Google Flow 自动化生图引擎 (flow_image_generator.py)
跨平台（Windows / macOS / Linux）通用，支持原生 Chrome CDP 调试协议与 macOS 原生驱动降级。

核心可靠性机制（吸收 GTAI-1/flow-mcp 与 miyakejima/google-flow-mcp 生产实践）：
1. 跨进程 CDP 文件锁：按调试端口互斥排队，彻底杜绝多自动化任务并发争抢同一 Chrome Tab；
2. 稳定资产 ID 快照：按 data-media-id > URL UUID > aria-label > 去签名路径标识卡片，
   彻底免疫 Google Flow 定期重签 /asb/ 链接导致的旧图误抓，并过滤合集/视频/渲染中卡片；
3. 前置空闲守卫 + Prompt 双向校验：提交前等待遗留渲染落位；成图后优先触发 Flow「Reuse prompt」
   反向比对提示词相似度，检测到张冠李戴立即拒收并继续等待真正的新图；
4. 精准错误分流与页内免费重试：仅扫描首个已知旧卡片之上的 <flow-error-tile>，
   策略拦截/配额耗尽快速失败不瞎重试，瞬态失败自动点击该卡片的免费 Retry 按钮；
5. 原子落盘与质量校验：浏览器内 fetch 无损原图流 -> PIL Lanczos 缩放压缩 -> 临时文件校验后原子替换。

接口支持：
- 命令行调用：python flow_image_generator.py "<prompt>" "<output_path>" [cdp_url]
- 异步 API：await generate_single_image(prompt, output_path, cdp_url="http://127.0.0.1:9222")
- 序列化生成：await generate_images_sequence(items, cdp_url="http://127.0.0.1:9222")
- 同步兼容：generate_single_image_sync(prompt, output_path, ...)
- 报告构建兼容：await generate_and_extract_flow_image(prompt, output_path, ...)
"""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from io import BytesIO
from typing import Any

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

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

logger = logging.getLogger("flow_image_generator")
if not logger.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
MAC_NATIVE_SCRIPT = os.path.join(CURRENT_DIR, "google_flow_native.js")
# macOS 下全选与提交使用 Command(Meta)，Windows/Linux 使用 Control
SELECT_ALL_SHORTCUT = "Meta+A" if sys.platform == "darwin" else "Control+A"
SUBMIT_SHORTCUT = "Meta+Enter" if sys.platform == "darwin" else "Control+Enter"

# Flow 页面错误分类正则（策略拦截与配额耗尽重试无效，必须快速失败）
POLICY_ERROR_PATTERN = re.compile(
    r"polic|violat|prominent|safety|not allowed|guideline|public figure|celebrit|违反|安全政策|政策",
    re.IGNORECASE,
)
QUOTA_ERROR_PATTERN = re.compile(
    r"quota|limit reached|too many requests|out of credits|insufficient credits|配额|额度|上限",
    re.IGNORECASE,
)
UNUSUAL_ACTIVITY_PATTERN = re.compile(
    r"unusual activity|Please visit the Help Center|异常活动",
    re.IGNORECASE,
)

# 提示词相似度比对时忽略的常见英文停用词与构图模板词，避免长模板淹没核心主体词
PROMPT_STOP_WORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "over", "under",
    "above", "below", "near", "around", "through", "featuring", "features", "modern",
    "high", "resolution", "professional", "photorealistic", "realistic", "photograph",
    "photo", "image", "lighting", "daytime", "natural", "clean", "clear", "details",
    "detailed", "style", "wide", "angle", "shot", "view", "scene", "studio", "ultra",
    "commercial", "product", "design", "background", "quality", "sharp", "focus",
    "cinematic", "soft", "bright", "authentic", "prominently", "displayed",
})


class FlowGenerationError(RuntimeError):
    """Google Flow 生图基础异常"""


class FlowPolicyError(FlowGenerationError):
    """触发 Flow 安全/内容策略拦截（重试同一提示词无意义）"""


class FlowQuotaError(FlowGenerationError):
    """触发 Flow 配额或频率上限"""


class FlowMismatchError(FlowGenerationError):
    """检测到图片与当前 Prompt 不匹配（防错配门禁触发）"""


class CdpProcessLock:
    """
    基于操作系统文件锁的跨进程 CDP 互斥锁。
    按调试端口号隔离锁文件；进程异常退出时内核会自动释放锁，不会产生死锁残留。
    """

    def __init__(self, cdp_url: str, timeout_seconds: float = 300.0) -> None:
        self.cdp_url = cdp_url
        self.timeout_seconds = timeout_seconds
        self.lock_path = self._resolve_lock_path(cdp_url)
        self._fd: int | None = None

    @staticmethod
    def _resolve_lock_path(cdp_url: str) -> str:
        parsed = urllib.parse.urlparse(cdp_url)
        port = parsed.port or 9222
        host = re.sub(r"[^a-zA-Z0-9_-]", "_", parsed.hostname or "localhost")
        return os.path.join(tempfile.gettempdir(), f"flow_engine_cdp_{host}_{port}.lock")

    def _try_lock_fd(self, fd: int) -> bool:
        try:
            if sys.platform == "win32":
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    async def acquire(self) -> None:
        """异步等待并获取跨进程 CDP 互斥锁"""
        deadline = time.monotonic() + self.timeout_seconds
        waited_logged = False

        while True:
            fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR)
            if self._try_lock_fd(fd):
                self._fd = fd
                try:
                    os.lseek(fd, 0, os.SEEK_SET)
                    os.ftruncate(fd, 0)
                    meta = f"pid={os.getpid()} cdp={self.cdp_url} time={int(time.time())}\n"
                    os.write(fd, meta.encode("utf-8"))
                except OSError:
                    # 写入锁元信息失败不影响已获取的操作系统级文件锁
                    pass
                return

            os.close(fd)
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"等待 CDP 互斥锁超时 ({self.timeout_seconds:.0f}s): {self.lock_path}"
                )
            if not waited_logged:
                logger.info(f"[FlowEngine] 检测到其他任务正在占用 {self.cdp_url}，排队等待释放...")
                waited_logged = True
            await asyncio.sleep(0.5)

    def release(self) -> None:
        """释放跨进程文件锁"""
        if self._fd is None:
            return
        fd = self._fd
        self._fd = None
        try:
            if sys.platform == "win32":
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            try:
                os.close(fd)
            except OSError:
                pass

    async def __aenter__(self) -> CdpProcessLock:
        await self.acquire()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.release()


def normalize_flow_url(url: str) -> str:
    """去除 Flow 签名链接的动态查询参数，防止周期性重签把旧图误判为新图"""
    if not url:
        return ""
    parsed = urllib.parse.urlsplit(url.strip())
    path = re.sub(r"=s\d+(?:-[a-z0-9]+)*$", "", parsed.path, flags=re.IGNORECASE)
    return f"{parsed.scheme}://{parsed.netloc}{path}"


def extract_stable_tile_id(
    media_id: str | None,
    src: str | None,
    aria_label: str | None,
) -> str | None:
    """
    提取卡片稳定唯一标识。
    优先级：data-media-id > src 中的 UUID > aria-label 标题 > 去除签名参数后的 URL 路径。
    """
    if media_id and media_id.strip():
        return media_id.strip()

    if src:
        uuid_match = re.search(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
            src,
            re.IGNORECASE,
        )
        if uuid_match:
            return uuid_match.group(0).lower()

    if aria_label and aria_label.strip():
        return f"title:{aria_label.strip()}"

    norm = normalize_flow_url(src or "")
    return f"url:{norm}" if norm else None


def extract_prompt_tokens(text: str) -> set[str]:
    """提取提示词中的有效语义词集合（兼容英文与中文，过滤停用词与参数标记）"""
    if not text:
        return set()
    cleaned = re.sub(r"--ar\s+\d+:\d+", " ", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b\d+k\b", " ", cleaned, flags=re.IGNORECASE)
    en_tokens = {
        tok for tok in re.findall(r"[a-z0-9']{3,}", cleaned.lower())
        if tok not in PROMPT_STOP_WORDS and not tok.isdigit()
    }
    # 中文场景提取连续汉字及 2-gram，提升短中文提示词的匹配鲁棒性
    zh_chunks = re.findall(r"[\u4e00-\u9fff]{2,}", cleaned)
    zh_tokens: set[str] = set()
    for chunk in zh_chunks:
        if len(chunk) <= 4:
            zh_tokens.add(chunk)
        else:
            for idx in range(len(chunk) - 1):
                zh_tokens.add(chunk[idx:idx + 2])
    return en_tokens | zh_tokens


def compute_prompt_similarity(expected_prompt: str, candidate_prompt: str) -> float:
    """
    计算提交提示词与画板卡片存储提示词的语义重合度（0.0 ~ 1.0）。
    用于 Reuse prompt 双向校验，拦截前序超时遗留或并发导致的错配图片。
    """
    norm_exp = re.sub(r"\s+", " ", (expected_prompt or "").strip().lower())
    norm_cand = re.sub(r"\s+", " ", (candidate_prompt or "").strip().lower())
    if not norm_exp or not norm_cand:
        return 0.0

    # Flow 有时会裁掉 --ar 参数或末尾空白，直接包含关系视为高置信命中
    exp_core = re.sub(r"\s*--ar\s+\d+:\d+\s*$", "", norm_exp).strip()
    if len(exp_core) >= 20 and (exp_core in norm_cand or norm_cand in exp_core):
        return 1.0

    want = extract_prompt_tokens(expected_prompt)
    have = extract_prompt_tokens(candidate_prompt)
    if not want or not have:
        return 0.0

    hits = len(want & have)
    return hits / len(want)


def classify_flow_error(reason: str) -> str:
    """对 Flow 页面错误信息进行分流：policy / quota / transient"""
    text = (reason or "").strip()
    if POLICY_ERROR_PATTERN.search(text):
        return "policy"
    if QUOTA_ERROR_PATTERN.search(text):
        return "quota"
    return "transient"


def filter_fresh_image_tiles(
    tiles: list[dict[str, Any]],
    known_ids: set[str],
    rejected_ids: set[str] | None = None,
    min_width: int = 800,
) -> list[dict[str, Any]]:
    """
    从画板快照中筛选真正属于本次任务的全新高清图片卡片：
    - 排除合集、视频、场景、错误卡片与仍在渲染（含 NN%）的卡片
    - 排除稳定 ID 已在 known_ids / rejected_ids 中的卡片
    - 要求图片加载完成且自然宽度达标
    """
    rejected = rejected_ids or set()
    fresh: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for tile in tiles:
        if tile.get("isCollection") or tile.get("isError") or tile.get("busy"):
            continue
        if tile.get("kind") != "image":
            continue
        tile_id = extract_stable_tile_id(
            tile.get("mediaId"),
            tile.get("src"),
            tile.get("ariaLabel"),
        )
        if not tile_id or tile_id in known_ids or tile_id in rejected or tile_id in seen_ids:
            continue
        # 跳过上传作为参考图的临时资产（遵循 flow-mcp 约定）
        if str(tile.get("ariaLabel") or "").startswith("fm-"):
            continue
        if not tile.get("complete") or int(tile.get("naturalWidth") or 0) < min_width:
            continue

        enriched = dict(tile)
        enriched["stableId"] = tile_id
        fresh.append(enriched)
        seen_ids.add(tile_id)

    return fresh


def find_new_error_tiles_above_known(
    tiles: list[dict[str, Any]],
    known_ids: set[str],
) -> list[dict[str, Any]]:
    """
    仅收集位于首个已存在旧卡片之上的新错误卡片，
    避免把画板下方历史遗留的失败卡片误判为本次生图失败。
    """
    new_errors: list[dict[str, Any]] = []
    for tile in tiles:
        if tile.get("isCollection"):
            continue
        tile_id = extract_stable_tile_id(
            tile.get("mediaId"),
            tile.get("src"),
            tile.get("ariaLabel"),
        )
        if tile_id and tile_id in known_ids:
            break
        if tile.get("isError"):
            new_errors.append(tile)
    return new_errors


def compress_and_save(
    raw_bytes: bytes,
    output_path: str,
    max_width: int = 900,
    quality: int = 85,
) -> bool:
    """使用 PIL 将原图无损流进行等比缩小与高质量 JPEG 压缩，校验通过后原子落盘"""
    abs_output = os.path.abspath(output_path)
    os.makedirs(os.path.dirname(abs_output), exist_ok=True)
    tmp_path = f"{abs_output}.{os.getpid()}.tmp"

    try:
        if not HAS_PIL:
            if len(raw_bytes) < 12 * 1024:
                raise ValueError(f"原图体积过小 ({len(raw_bytes)/1024:.1f}KB)，可能为占位图")
            with open(tmp_path, "wb") as f:
                f.write(raw_bytes)
            os.replace(tmp_path, abs_output)
            logger.info(f"[FlowEngine] 未安装 PIL，直接保存原图: {output_path} ({len(raw_bytes)/1024:.1f} KB)")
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

        kb = len(final_bytes) / 1024
        std = float(np.std(np.array(im))) if HAS_NUMPY else 50.0
        if kb < 12 or std < 10:
            raise ValueError(f"生成的图片质量异常 (体积={kb:.1f}KB, std={std:.1f})，可能为占位图或纯色图")

        with open(tmp_path, "wb") as f:
            f.write(final_bytes)
        os.replace(tmp_path, abs_output)
        logger.info(
            f"[FlowEngine] [OK] 原图 {orig_size} -> 优化尺寸 {im.size}, "
            f"std: {std:.1f}, 体积: {kb:.1f} KB -> {output_path}"
        )
        return True
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


async def _scroll_flow_grid_to_top(page: Any) -> None:
    """将 Flow 虚拟滚动容器与窗口同时复位至顶部，确保最新卡片处于 DOM 视口内"""
    try:
        await page.evaluate(
            """() => {
                window.scrollTo(0, 0);
                document.querySelectorAll('.page-container, [class*="scroll"], main').forEach((el) => {
                    if (el && el.scrollTop > 0) el.scrollTop = 0;
                });
            }"""
        )
    except Exception as e:
        logger.debug(f"[FlowEngine] 滚动置顶忽略异常: {e}")


async def _snapshot_grid_tiles(page: Any) -> list[dict[str, Any]]:
    """
    提取画板所有卡片的结构化状态快照（兼容标准 flow-grid-tile-container 及降级 img 结构）。
    """
    try:
        return await page.evaluate(
            """() => {
                const containers = Array.from(
                    document.querySelectorAll('flow-grid-tile-container, flow-tile-container')
                );
                if (containers.length > 0) {
                    return containers.map((tile, index) => {
                        const isCollection = !!tile.querySelector('flow-collection-tile');
                        const errTile = tile.querySelector('flow-error-tile');
                        const isError = !!errTile;
                        const errTextEl = errTile ? (errTile.querySelector('.error-message-text') || errTile) : null;
                        const errorText = errTextEl ? (errTextEl.innerText || '').replace(/\\s+/g, ' ').trim() : '';

                        const isVideo = !!tile.querySelector('flow-video-tile, video');
                        const isScene = !!tile.querySelector('flow-scene-tile');
                        const img = tile.querySelector('img[data-media-id], img[src]');
                        const kind = isScene ? 'scene' : isVideo ? 'video' : (img || tile.querySelector('flow-image-tile')) ? 'image' : 'other';

                        const mediaEl = tile.querySelector('img[data-media-id], video[data-media-id]') || img;
                        const mediaId = mediaEl ? (mediaEl.getAttribute('data-media-id') || '') : '';
                        const src = img ? (img.currentSrc || img.src || '') : '';
                        const ariaLabel = tile.getAttribute('aria-label') || '';
                        const imgAlt = img ? (img.getAttribute('alt') || '') : '';
                        const innerText = (tile.innerText || '').replace(/\\s+/g, ' ').trim();
                        const busy = /\\d+%/.test(innerText);
                        const rect = tile.getBoundingClientRect();

                        return {
                            index,
                            isCollection,
                            isError,
                            errorText,
                            kind,
                            mediaId,
                            src,
                            ariaLabel,
                            imgAlt,
                            busy,
                            complete: img ? !!img.complete : false,
                            naturalWidth: img ? (img.naturalWidth || 0) : 0,
                            naturalHeight: img ? (img.naturalHeight || 0) : 0,
                            top: rect.top,
                            left: rect.left
                        };
                    });
                }

                // 降级路径：若 Flow 前端替换了 tile 容器标签，则回退扫描 Flow 域 img 元素
                const imgs = Array.from(document.querySelectorAll('img')).filter((img) => {
                    const src = img.currentSrc || img.src || '';
                    return src.includes('flow-content.google') || src.includes('/asb/');
                });
                const items = imgs.map((img, index) => {
                    const rect = img.getBoundingClientRect();
                    return {
                        index,
                        isCollection: false,
                        isError: false,
                        errorText: '',
                        kind: 'image',
                        mediaId: img.getAttribute('data-media-id') || '',
                        src: img.currentSrc || img.src || '',
                        ariaLabel: img.getAttribute('aria-label') || '',
                        imgAlt: img.getAttribute('alt') || '',
                        busy: false,
                        complete: !!img.complete,
                        naturalWidth: img.naturalWidth || 0,
                        naturalHeight: img.naturalHeight || 0,
                        top: rect.top,
                        left: rect.left
                    };
                });
                items.sort((a, b) => (Math.abs(a.top - b.top) > 25 ? a.top - b.top : a.left - b.left));
                return items;
            }"""
        )
    except Exception as e:
        logger.warning(f"[FlowEngine] 获取画板快照异常: {e}")
        return []


async def _wait_for_inflight_idle(page: Any, max_wait_seconds: int = 45) -> None:
    """
    提交前等待遗留的渲染中卡片（含 NN% 进度）结束，
    防止前一次超时任务的成图延迟到达后被本次任务误抓。
    """
    start = time.monotonic()
    logged = False
    while time.monotonic() - start < max_wait_seconds:
        tiles = await _snapshot_grid_tiles(page)
        busy_tiles = [t for t in tiles[:8] if t.get("busy") and not t.get("isCollection")]
        if not busy_tiles:
            return
        if not logged:
            logger.info(f"[FlowEngine] 检测到前序遗留渲染任务 ({len(busy_tiles)} 个)，等待其落位后再提交...")
            logged = True
        await asyncio.sleep(2.5)
    logger.warning("[FlowEngine] 前序渲染等待超时，将继续拍摄快照并依赖 Prompt 双向校验隔离错配。")


async def _inject_prompt_and_verify(page: Any, prompt: str) -> None:
    """向 ProseMirror 编辑器注入 Prompt 并校验写入成功，避免静默空提交"""
    prompt_clean = prompt.replace("\r", "").replace("\n", " ").strip()
    if not prompt_clean:
        raise ValueError("生图提示词不能为空")

    editor = page.locator("div.ProseMirror").first
    await editor.wait_for(state="visible", timeout=15000)
    await editor.click()
    await page.keyboard.press(SELECT_ALL_SHORTCUT)
    await page.keyboard.press("Backspace")
    await asyncio.sleep(0.2)

    # 优先使用剪贴板粘贴事件（速度快且不丢字符），若 Angular 未同步再降级逐字输入
    await page.evaluate(
        """(text) => {
            const el = document.querySelector('div.ProseMirror');
            if (!el) return;
            el.focus();
            const dt = new DataTransfer();
            dt.setData('text/plain', text);
            const evt = new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true });
            el.dispatchEvent(evt);
        }""",
        prompt_clean,
    )
    await asyncio.sleep(0.4)

    current_text = (await editor.inner_text()).strip()
    if compute_prompt_similarity(prompt_clean, current_text) < 0.6:
        await editor.click()
        await page.keyboard.press("Control+A")
        await page.keyboard.press("Backspace")
        await asyncio.sleep(0.2)
        await page.keyboard.type(prompt_clean, delay=5)
        await asyncio.sleep(0.6)
        current_text = (await editor.inner_text()).strip()

    if compute_prompt_similarity(prompt_clean, current_text) < 0.5:
        raise FlowGenerationError("未能将 Prompt 正确写入 Flow 输入框，请检查页面焦点或登录状态")


async def _submit_generation(page: Any) -> None:
    """点击 Flow 生成按钮，支持中英文 aria-label 与 arrow_forward 图标按钮"""
    gen_selectors = [
        'button[aria-label="Start generation"]',
        'button.generate-icon-button',
        'button[aria-label="开始生成"]',
        'button[aria-label="Generate"]',
        'button:has(mat-icon:has-text("arrow_forward"))',
    ]
    for sel in gen_selectors:
        cand = await page.query_selector(sel)
        if cand and not (await cand.is_disabled()):
            await cand.click()
            logger.info(f"[FlowEngine] 点击生成按钮 ({sel})")
            return

    await page.keyboard.press(SUBMIT_SHORTCUT)
    await asyncio.sleep(0.3)
    await page.keyboard.press("Enter")
    logger.info(f"[FlowEngine] 按 {SUBMIT_SHORTCUT} / Enter 提交")


async def _retry_first_new_error_tile(page: Any) -> bool:
    """悬停首个错误卡片并点击 Flow 内置免费 Retry 按钮"""
    err_container = page.locator("flow-grid-tile-container:has(flow-error-tile)").first
    if await err_container.count() == 0:
        return False

    try:
        await err_container.scroll_into_view_if_needed(timeout=5000)
        await err_container.hover(timeout=5000)
        await asyncio.sleep(0.6)

        retry_locators = [
            err_container.get_by_role("button", name=re.compile(r"retry|重试", re.IGNORECASE)),
            err_container.locator('button[aria-label*="Retry" i], button[aria-label*="重试"]'),
            err_container.locator('button:has(mat-icon:has-text("refresh"))'),
        ]
        for loc in retry_locators:
            if await loc.count() > 0:
                btn = loc.first
                if await btn.is_visible():
                    await btn.click(timeout=5000)
                    await asyncio.sleep(1.5)
                    await _scroll_flow_grid_to_top(page)
                    return True
    except Exception as e:
        logger.warning(f"[FlowEngine] 点击错误卡片 Retry 按钮异常: {e}")
    return False


async def _verify_tile_matches_prompt(
    page: Any,
    tile: dict[str, Any],
    expected_prompt: str,
    min_similarity: float = 0.30,
) -> tuple[bool, str]:
    """
    通过卡片元数据与 Flow「Reuse prompt」按钮反向核验成图是否真正属于当前 Prompt。
    返回 (是否通过校验, 校验说明)。
    """
    # 1. 若卡片自身的 alt / aria-label 已包含高相似度提示词，零交互直接放行
    inline_meta = " ".join(
        part for part in (tile.get("ariaLabel"), tile.get("imgAlt")) if part
    ).strip()
    if len(inline_meta) >= 20:
        inline_score = compute_prompt_similarity(expected_prompt, inline_meta)
        if inline_score >= min_similarity:
            return True, f"元数据直连匹配 (score={inline_score:.2f})"

    # 2. 定位该候选卡片并尝试点击 Flow 的「Reuse prompt」读取其云端存储的真实提示词
    stable_id = tile.get("stableId", "")
    media_id = tile.get("mediaId", "")
    tile_locator = None
    if media_id:
        tile_locator = page.locator(f'flow-grid-tile-container:has([data-media-id="{media_id}"])').first
    elif stable_id.startswith("title:"):
        safe_title = stable_id[6:].replace('"', '\\"')
        tile_locator = page.locator(f'flow-grid-tile-container[aria-label="{safe_title}"]').first
    elif isinstance(tile.get("index"), int):
        tile_locator = page.locator("flow-grid-tile-container").nth(tile["index"])

    if tile_locator is None or await tile_locator.count() == 0:
        return True, "未找到卡片 DOM 容器，沿用稳定 ID 增量匹配"

    try:
        await tile_locator.scroll_into_view_if_needed(timeout=4000)
        await tile_locator.hover(timeout=4000)
        await asyncio.sleep(0.5)

        reuse_locators = [
            tile_locator.get_by_role("button", name=re.compile(r"reuse prompt|重用提示词|复用提示词", re.IGNORECASE)),
            tile_locator.locator('button[aria-label*="Reuse prompt" i], button[aria-label*="提示词"]'),
        ]
        reuse_btn = None
        for loc in reuse_locators:
            if await loc.count() > 0 and await loc.first.is_visible():
                reuse_btn = loc.first
                break

        if reuse_btn is None:
            return True, "界面未暴露 Reuse prompt 按钮，沿用稳定 ID + 空闲守卫匹配"

        await reuse_btn.click(timeout=5000)
        await asyncio.sleep(0.8)
        composer = page.locator("div.ProseMirror").first
        reused_text = (await composer.inner_text()).strip()
        if not reused_text:
            return True, "Reuse prompt 返回空文本，沿用稳定 ID 匹配"

        score = compute_prompt_similarity(expected_prompt, reused_text)
        if score >= min_similarity:
            return True, f"Reuse prompt 双向校验通过 (score={score:.2f})"
        return False, f"Reuse prompt 严重不匹配 (score={score:.2f}, 实际='{reused_text[:60]}...')"
    except Exception as e:
        logger.debug(f"[FlowEngine] Reuse prompt 校验跳过 ({e})，沿用稳定 ID 匹配")
        return True, f"Reuse prompt 校验异常已降级 ({e})"


async def _fetch_original_image_bytes(page: Any, img_url: str) -> bytes:
    """优先通过已登录浏览器上下文 fetch 拉取无损原图流，失败则降级 urllib"""
    target_url = img_url
    if "=s" not in target_url and ("googleusercontent.com" in target_url or "flow-content.google" in target_url):
        target_url += "=s1600-rw"

    logger.info(f"[FlowEngine] 正在拉取无损原图流: {target_url[:75]}...")
    raw_bytes: bytes | None = None

    try:
        b64_data = await page.evaluate(
            """(url) => {
                return fetch(url)
                    .then((r) => {
                        if (!r.ok) throw new Error('HTTP ' + r.status);
                        return r.blob();
                    })
                    .then((blob) => new Promise((resolve, reject) => {
                        const reader = new FileReader();
                        reader.onloadend = () => resolve(reader.result);
                        reader.onerror = reject;
                        reader.readAsDataURL(blob);
                    }));
            }""",
            target_url,
        )
        if b64_data and "base64," in b64_data:
            raw_bytes = base64.b64decode(b64_data.split("base64,", 1)[1])
            logger.info(f"[FlowEngine] 浏览器内 fetch 成功获取原图: {len(raw_bytes)} 字节")
    except Exception as e:
        logger.warning(f"[FlowEngine] 浏览器内 fetch 失败，降级使用 urllib: {e}")

    if not raw_bytes:
        req = urllib.request.Request(target_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw_bytes = resp.read()
            logger.info(f"[FlowEngine] urllib 成功获取原图: {len(raw_bytes)} 字节")

    return raw_bytes


async def _generate_via_cdp(
    prompt: str,
    output_path: str,
    cdp_url: str = "http://127.0.0.1:9222",
    timeout_seconds: int = 120,
    max_width: int = 900,
    quality: int = 85,
    verify_prompt: bool = True,
    in_flow_retries: int = 2,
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
            ) from e

        target_page = None
        for context in browser.contexts:
            for page in context.pages:
                if "flow.google" in page.url or "labs.google/fx/tools/flow" in page.url:
                    target_page = page
                    break
            if target_page:
                break

        if not target_page:
            if browser.contexts and browser.contexts[0].pages:
                target_page = browser.contexts[0].pages[0]
                logger.warning(f"[FlowEngine] 未检测到 Flow 页面，暂用标签页 {target_page.url} ...")
            else:
                raise FlowGenerationError("未在 Chrome 中找到可用的页面，请确保在 Chrome 中打开并登录 Google Flow。")

        await target_page.bring_to_front()
        await asyncio.sleep(0.8)

        # 自愈门禁：若页面残留异常活动提示，先刷新恢复干净会话
        body_text = await target_page.evaluate("() => document.body ? document.body.innerText : ''")
        if UNUSUAL_ACTIVITY_PATTERN.search(body_text or ""):
            logger.warning("[FlowEngine] 检测到页面残留异常活动提示，自动刷新重置环境...")
            await target_page.reload(wait_until="domcontentloaded")
            await asyncio.sleep(3.5)

        await _scroll_flow_grid_to_top(target_page)
        await asyncio.sleep(0.6)

        # 0. 前置空闲守卫：避免前一次超时任务的成图落入本次任务窗口
        await _wait_for_inflight_idle(target_page, max_wait_seconds=45)
        await _scroll_flow_grid_to_top(target_page)

        # 拍摄提交前的稳定资产 ID 快照（免疫 /asb/ URL 周期重签）
        before_tiles = await _snapshot_grid_tiles(target_page)
        known_ids: set[str] = set()
        for t in before_tiles:
            if t.get("isCollection"):
                continue
            tid = extract_stable_tile_id(t.get("mediaId"), t.get("src"), t.get("ariaLabel"))
            if tid:
                known_ids.add(tid)
        logger.info(f"[FlowEngine] 提交前已锁定稳定资产数: {len(known_ids)}")

        # 1. 注入 Prompt 并核验写入成功
        await _inject_prompt_and_verify(target_page, prompt)
        await asyncio.sleep(0.4)

        # 2. 点击生成
        await _submit_generation(target_page)

        # 3. 阻塞等待：基于稳定 ID 增量 + Prompt 双向校验 + 错误分流与页内免费重试
        start_time = time.monotonic()
        retries_left = max(0, in_flow_retries)
        rejected_ids: set[str] = set()
        matched_tile: dict[str, Any] | None = None
        logger.info(f"[FlowEngine] 监控云端高精度渲染 (超时: {timeout_seconds}s)...")

        # 前置缓冲 5s，避免点击生成瞬间的 DOM 抖动
        await asyncio.sleep(5)

        while time.monotonic() - start_time < timeout_seconds:
            await asyncio.sleep(2.2)
            elapsed = int(time.monotonic() - start_time)

            await _scroll_flow_grid_to_top(target_page)
            cur_tiles = await _snapshot_grid_tiles(target_page)

            # 3a. 筛选全新高清图片卡片
            fresh_candidates = filter_fresh_image_tiles(
                cur_tiles,
                known_ids=known_ids,
                rejected_ids=rejected_ids,
                min_width=800,
            )
            for cand in fresh_candidates:
                stable_id = cand["stableId"]
                if verify_prompt:
                    ok, note = await _verify_tile_matches_prompt(target_page, cand, prompt)
                    if not ok:
                        logger.warning(f"[FlowEngine] [防错配拦截] 丢弃无关新图 {stable_id}: {note}")
                        rejected_ids.add(stable_id)
                        continue
                    logger.info(
                        f"[FlowEngine] 在第 {elapsed}s 捕获并验证新图 {stable_id} "
                        f"({cand['naturalWidth']}x{cand['naturalHeight']}) | {note}"
                    )
                else:
                    logger.info(
                        f"[FlowEngine] 在第 {elapsed}s 捕获新图 {stable_id} "
                        f"({cand['naturalWidth']}x{cand['naturalHeight']})"
                    )
                # 额外等待 2.5s 确保 GPU 扩散与去噪彻底结束
                await asyncio.sleep(2.5)
                matched_tile = cand
                break

            if matched_tile:
                break

            # 3b. 若仍有卡片处于渲染进度（NN%），继续耐心等待，不误判旧错误
            has_busy = any(t.get("busy") for t in cur_tiles[:8] if not t.get("isCollection"))
            if has_busy:
                logger.info(f"[FlowEngine] 云端高精度扩散去噪中... ({elapsed}s)")
                continue

            # 3c. 检查首个已知旧卡片之上是否出现新的 <flow-error-tile>
            new_errors = find_new_error_tiles_above_known(cur_tiles, known_ids)
            if new_errors:
                reason = new_errors[0].get("errorText") or "Flow 生成失败"
                err_kind = classify_flow_error(reason)
                if err_kind == "policy":
                    raise FlowPolicyError(f"Flow 策略拦截，已快速终止（不重复重试）: {reason}")
                if err_kind == "quota":
                    raise FlowQuotaError(f"Flow 配额或频率受限: {reason}")

                if retries_left > 0:
                    retries_left -= 1
                    logger.warning(
                        f"[FlowEngine] 检测到新错误卡片 ({reason})，尝试页内免费重试 "
                        f"(剩余 {retries_left} 次)..."
                    )
                    if await _retry_first_new_error_tile(target_page):
                        await asyncio.sleep(3)
                        continue
                raise FlowGenerationError(f"Flow 生图失败: {reason}")

            # 3d. 检查页面级异常活动提示
            if elapsed >= 12 and elapsed % 10 < 3:
                cur_body = await target_page.evaluate("() => document.body ? document.body.innerText : ''")
                if UNUSUAL_ACTIVITY_PATTERN.search(cur_body or ""):
                    raise FlowQuotaError("Google Flow 页面触发 unusual activity 风控提示，请稍后再试")

            logger.info(f"[FlowEngine] 云端高精度扩散去噪中... ({elapsed}s)")

        if not matched_tile:
            if rejected_ids:
                raise FlowMismatchError(
                    f"在 {timeout_seconds}s 内拦截了 {len(rejected_ids)} 张错配图片，未等到与当前 Prompt 一致的成图"
                )
            raise TimeoutError(f"在 {timeout_seconds}s 内未能捕获到全新高清原图")

        # 4. 拉取无损原图流并原子压缩落盘
        raw_bytes = await _fetch_original_image_bytes(target_page, matched_tile["src"])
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
        "--timeout", str(timeout_seconds * 1000),
    ]
    logger.info(f"[FlowEngine:MacFallback] 启动 macOS 原生脚本降级: {output_path}")
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 1024:
        compress_image_to_jpeg_local(output_path)
        return True
    return False


def compress_image_to_jpeg_local(image_path: str, max_width: int = 900, quality: int = 85) -> bool:
    """原地将本地图片缩放压缩为 JPEG"""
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
        logger.warning(f"[WARN] PIL 压缩异常: {e}")
        return False


async def generate_single_image(
    prompt: str,
    output_path: str,
    cdp_url: str = "http://127.0.0.1:9222",
    max_wait_seconds: int = 120,
    max_width: int = 900,
    quality: int = 85,
    cooldown_seconds: int = 5,
    verify_prompt: bool = True,
    in_flow_retries: int = 2,
    lock_timeout_seconds: float = 300.0,
) -> bool:
    """
    单张阻塞式高画质生图接口（全流程持跨进程 CDP 互斥锁执行）
    """
    logger.info("\n========================================================")
    logger.info(f"[FlowEngine] 开始任务: {os.path.basename(output_path)}")
    logger.info(f"[FlowEngine] Prompt: {prompt[:80]}...")
    logger.info("========================================================")

    async with CdpProcessLock(cdp_url=cdp_url, timeout_seconds=lock_timeout_seconds):
        success = False
        try:
            success = await _generate_via_cdp(
                prompt=prompt,
                output_path=output_path,
                cdp_url=cdp_url,
                timeout_seconds=max_wait_seconds,
                max_width=max_width,
                quality=quality,
                verify_prompt=verify_prompt,
                in_flow_retries=in_flow_retries,
            )
        except (FlowPolicyError, FlowQuotaError):
            raise
        except Exception as e:
            logger.error(f"[FlowEngine] CDP 驱动异常: {e}")
            if sys.platform == "darwin":
                logger.info("[FlowEngine] 尝试 macOS 原生驱动降级...")
                success = _run_mac_native_fallback(prompt, output_path, max_wait_seconds)
            if not success:
                if isinstance(e, FlowGenerationError):
                    raise
                raise FlowGenerationError(f"Google Flow 生图失败: {e}") from e

        # 带轻量随机抖动的安全冷却：降低连续生图触发隐形风控的概率，且在锁内保护队列串行
        if cooldown_seconds > 0:
            jitter = random.uniform(0.0, 2.5)
            actual_cooldown = cooldown_seconds + jitter
            logger.info(f"[FlowEngine] 安全冷却 {actual_cooldown:.1f}s，等待 UI 稳定...")
            await asyncio.sleep(actual_cooldown)

    return True


def generate_single_image_sync(
    prompt: str,
    output_path: str,
    cdp_url: str = "http://127.0.0.1:9222",
    max_wait_seconds: int = 120,
    max_width: int = 900,
    quality: int = 85,
    cooldown_seconds: int = 5,
    verify_prompt: bool = True,
    in_flow_retries: int = 2,
    lock_timeout_seconds: float = 300.0,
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
            cooldown_seconds=cooldown_seconds,
            verify_prompt=verify_prompt,
            in_flow_retries=in_flow_retries,
            lock_timeout_seconds=lock_timeout_seconds,
        )
    )


async def generate_and_extract_flow_image(
    prompt: str,
    output_path: str,
    cdp_url: str = "http://127.0.0.1:9222",
    wait_seconds: int = 120,
    **kwargs: Any,
) -> dict[str, Any]:
    """兼容 build_report.py 的调用接口"""
    allowed_keys = {
        "max_width",
        "quality",
        "cooldown_seconds",
        "verify_prompt",
        "in_flow_retries",
        "lock_timeout_seconds",
    }
    filtered = {k: v for k, v in kwargs.items() if k in allowed_keys}
    try:
        success = await generate_single_image(
            prompt=prompt,
            output_path=output_path,
            cdp_url=cdp_url,
            max_wait_seconds=wait_seconds,
            **filtered,
        )
        return {"success": success, "path": output_path}
    except Exception as e:
        logger.error(f"[FlowEngine] generate_and_extract_flow_image 异常: {e}")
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


def build_default_storefront_prompt(
    company_name: str,
    country: str = "Global",
    archetype: str | None = None,
    context_text: str = "",
) -> str:
    """智能组装默认门店实景生图提示词（强制纯英文，不含中文国家名）"""
    _ = (archetype, context_text)
    en_country = _normalize_country_to_english(country)
    en_company = "".join(ch for ch in str(company_name) if ord(ch) < 128).strip() or "Retail Brand"
    return (
        f"A professional high-resolution wide-angle architectural photograph of a modern flagship {en_company} "
        f"retail store exterior in {en_country}. The contemporary building facade features clear authentic "
        f"'{en_company}' signage prominently displayed above the entrance. Clean paved plaza, street scene, "
        f"daytime lighting, photorealistic, 8k resolution, architectural details. --ar 16:9"
    )


async def generate_images_sequence(
    items: list[dict[str, Any]],
    cdp_url: str = "http://127.0.0.1:9222",
    max_width: int = 900,
    quality: int = 85,
    cooldown_seconds: int = 5,
    verify_prompt: bool = True,
) -> bool:
    """
    严格按顺序逐张生成图片列表：
    items = [{"id": "hero", "prompt": "...", "output": "path.jpg"}, ...]
    每一张必须独立落盘并通过校验后，才启动下一张；策略拦截不盲目重试。
    """
    total = len(items)
    for idx, item in enumerate(items):
        item_id = item.get("id", f"img_{idx + 1}")
        item_name = item.get("name", "")
        out_path = item["output"]
        prompt = item["prompt"]

        logger.info("\n>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>")
        logger.info(f"[FlowEngine 序列化队列 {idx + 1}/{total}] {item_id} {item_name}")
        logger.info(f"输出目标: {out_path}")
        logger.info(">>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>")

        success = False
        last_err: Exception | None = None
        for attempt in range(1, 4):
            try:
                success = await generate_single_image(
                    prompt=prompt,
                    output_path=out_path,
                    cdp_url=cdp_url,
                    max_width=max_width,
                    quality=quality,
                    cooldown_seconds=cooldown_seconds,
                    verify_prompt=verify_prompt,
                )
                if success:
                    break
            except FlowPolicyError as e:
                # 策略拦截重试相同 Prompt 必败，立即终止当前项并抛给上层改写 Prompt
                raise RuntimeError(f"第 {idx + 1}/{total} 张图片触发策略拦截: {e}") from e
            except Exception as e:
                last_err = e
                logger.warning(f"[FlowEngine] [WARN] 第 {idx + 1} 张第 {attempt} 次生成异常: {e}")
                await asyncio.sleep(5 + attempt * 2)

        if not success:
            raise RuntimeError(f"第 {idx + 1}/{total} 张图片生成失败: {last_err}")

    logger.info("\n[FlowEngine] [ALL SUCCESS] 全部序列图片已完成生成、校验与压缩优化！")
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
