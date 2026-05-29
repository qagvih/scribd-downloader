# core/scraper.py
"""
Scribd Scraper - FIXED VERSION
Vấn đề cũ: Lấy nhầm URL .jsonp (text layer) thay vì URL ảnh thật.

Scribd có 2 loại CDN:
  ❌ html.scribdassets.com/.../pages/N-xxxx.jsonp  → Text/SVG layer (JSON)
  ✅ imgv2-1.scribdassets.com/img/document/...      → Ảnh thật (JPEG/WebP)

Chiến lược mới (theo thứ tự ưu tiên):
  1. Intercept network: Bắt requests đến imgv2-*.scribdassets.com
  2. Parse window.__INITIAL_STATE__ / window.App từ JavaScript
  3. Parse inline JSON trong <script> tags
  4. Screenshot fallback: Chụp ảnh từng trang nếu không tìm được URL
"""

import json
import re
import asyncio
from typing import Optional
from urllib.parse import urlparse

from playwright.async_api import Page, Response, Request
from bs4 import BeautifulSoup

from config import ScraperConfig
from utils.anti_bot import random_delay, simulate_human_scroll
from utils.logger import get_logger

logger = get_logger(__name__)

# ── CDN Patterns ─────────────────────────────────────────────────────
# ✅ URL ảnh HỢP LỆ - chỉ từ imgv2 CDN
VALID_IMAGE_CDN_PATTERN = re.compile(
    r"https?://imgv2-[12]\.scribdassets\.com/"
    r"img/document/\d+/\d+/[a-zA-Z0-9_\-]+\."
    r"(?:jpg|jpeg|png|webp)",
    re.IGNORECASE,
)

# ❌ URL CẦN BỎ QUA - jsonp, text layer, html layer
INVALID_URL_PATTERNS = [
    re.compile(r"html\.scribdassets\.com"),      # Text/SVG layer
    re.compile(r"\.jsonp(\?|$)"),                # JSONP files
    re.compile(r"/pages/\d+-[a-f0-9]+\.jsonp"),  # Scribd page text
    re.compile(r"scribd\.com/analytics"),         # Analytics
    re.compile(r"scribd\.com/pixel"),             # Tracking pixel
]


def is_valid_image_url(url: str) -> bool:
    """
    Kiểm tra URL có phải là URL ảnh thật từ CDN imgv2 không.
    
    Args:
        url: URL cần kiểm tra
    Returns:
        True nếu là URL ảnh hợp lệ
    """
    # Phải match pattern imgv2
    if not VALID_IMAGE_CDN_PATTERN.search(url):
        return False
    
    # Không được match các pattern không hợp lệ
    for invalid in INVALID_URL_PATTERNS:
        if invalid.search(url):
            return False
    
    return True


def extract_page_number(url: str) -> int:
    """
    Trích xuất số trang từ CDN URL của Scribd.
    
    Pattern: /img/document/{doc_id}/{page_num}/{hash}.jpg
    
    Args:
        url: CDN URL
    Returns:
        Số trang (0 nếu không tìm thấy)
    """
    # Pattern chính: /document/12345/1/hash.jpg → page 1
    match = re.search(
        r"/img/document/\d+/(\d+)/",
        url
    )
    if match:
        return int(match.group(1))
    
    # Fallback patterns
    for pattern in [
        r"[_\-](\d+)[_\-]",
        r"/(\d+)\.",
        r"page[_\-]?(\d+)",
    ]:
        match = re.search(pattern, url, re.IGNORECASE)
        if match:
            return int(match.group(1))
    
    return 0


class ScribdScraper:
    """
    Phân tích và trích xuất URLs ảnh thật từ Scribd.
    FIXED: Lọc chính xác URL imgv2 CDN, bỏ qua JSONP.
    """

    def __init__(self, config: ScraperConfig):
        self.config = config
        # Chỉ lưu URL ảnh thật (imgv2 CDN)
        self._intercepted_image_urls: list[str] = []
        # Lưu tất cả request để debug
        self._all_intercepted_urls: list[str] = []

    async def extract_document_pages(
        self,
        page: Page,
        url: str,
    ) -> tuple[list[str], str]:
        """
        Pipeline chính: Điều phối trích xuất URLs ảnh từ Scribd.
        
        Returns:
            (danh sách URL ảnh theo thứ tự trang, tên tài liệu)
        """
        doc_title = "scribd_document"

        # ── Bước 1: Setup network interceptor ───────────────────────
        await self._setup_network_interceptor(page)

        # ── Bước 2: Navigate ─────────────────────────────────────────
        logger.info(f"🌐 Đang mở: {url}")
        try:
            await page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=self.config.PAGE_LOAD_TIMEOUT,
            )
        except Exception as e:
            logger.error(f"❌ Lỗi load trang: {e}")
            raise

        # ── Bước 3: Chờ JS render ────────────────────────────────────
        logger.info("⏳ Chờ JS render (5s)...")
        await asyncio.sleep(5)

        # ── Bước 4: Lấy tiêu đề ─────────────────────────────────────
        doc_title = await self._extract_title(page)
        logger.info(f"📄 Tài liệu: {doc_title}")

        # ── Bước 5: Đóng overlays ────────────────────────────────────
        await self._dismiss_overlays(page)

        # ── Bước 6: Cuộn trang để trigger lazy-load ──────────────────
        await simulate_human_scroll(page, self.config)
        await random_delay(2.0, 4.0)

        # ── Bước 7: Chờ thêm để network requests hoàn tất ───────────
        try:
            await page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        await asyncio.sleep(2)

        # ── Bước 8: Log debug các URL đã bắt ────────────────────────
        logger.info(
            f"🕸️  Network interceptor bắt được:\n"
            f"   - Tổng URLs: {len(self._all_intercepted_urls)}\n"
            f"   - URLs ảnh hợp lệ: {len(self._intercepted_image_urls)}"
        )

        # ── Bước 9: Thử từng chiến lược ─────────────────────────────
        image_urls = []

        # Chiến lược A: URLs bắt được từ network (đáng tin nhất)
        logger.info("🔍 [Strategy A] Network intercepted image URLs...")
        image_urls = self._get_valid_intercepted_urls()

        if len(image_urls) < 3:
            # Chiến lược B: Parse JavaScript window state
            logger.info("🔍 [Strategy B] Parse JS window state...")
            js_urls = await self._strategy_parse_js_state(page)
            if js_urls:
                # Merge và deduplicate
                all_urls = list(set(image_urls + js_urls))
                image_urls = all_urls

        if len(image_urls) < 3:
            # Chiến lược C: Parse script tags trong HTML
            logger.info("🔍 [Strategy C] Parse script tags HTML...")
            html_urls = await self._strategy_parse_html_scripts(page)
            if html_urls:
                all_urls = list(set(image_urls + html_urls))
                image_urls = all_urls

        if len(image_urls) < 3:
            # Chiến lược D: Tìm img tags trong DOM
            logger.info("🔍 [Strategy D] DOM img tags...")
            dom_urls = await self._strategy_dom_images(page)
            if dom_urls:
                all_urls = list(set(image_urls + dom_urls))
                image_urls = all_urls

        # Chiến lược E: Screenshot fallback (luôn available)
        if len(image_urls) == 0:
            logger.info(
                "🔍 [Strategy E] Screenshot fallback "
                "(chụp màn hình từng trang)..."
            )
            image_urls = await self._strategy_screenshot_pages(page)
            # Screenshot trả về paths, không phải URLs
            if image_urls:
                return image_urls, doc_title

        # ── Bước 10: Sort và trả về ───────────────────────────────────
        if image_urls:
            image_urls = self._sort_and_deduplicate(image_urls)
            logger.info(
                f"✅ Tổng cộng {len(image_urls)} trang tìm thấy"
            )
        else:
            logger.warning(
                "⚠️  Không tìm thấy URL ảnh nào!\n"
                "   → Tài liệu có thể cần subscription\n"
                "   → Hoặc Scribd đã thay đổi cấu trúc CDN"
            )

        return image_urls, doc_title

    async def _setup_network_interceptor(self, page: Page) -> None:
        """
        Bắt CHÍNH XÁC các request đến imgv2 CDN (URL ảnh thật).
        BỎ QUA hoàn toàn html.scribdassets.com (JSONP/text layer).
        """
        async def handle_response(response: Response) -> None:
            req_url = response.url
            self._all_intercepted_urls.append(req_url)

            # ── Chỉ quan tâm đến imgv2 CDN ───────────────────────────
            if not is_valid_image_url(req_url):
                return

            # Kiểm tra Content-Type
            content_type = response.headers.get("content-type", "")
            is_image_content = any(
                t in content_type
                for t in ["image/jpeg", "image/png",
                           "image/webp", "image/avif"]
            )

            # Chấp nhận nếu URL đúng pattern
            # (đôi khi Content-Type bị sai nhưng URL đúng)
            if is_valid_image_url(req_url):
                if req_url not in self._intercepted_image_urls:
                    self._intercepted_image_urls.append(req_url)
                    logger.debug(
                        f"✅ Bắt được URL ảnh: "
                        f"...{req_url[-60:]}"
                    )

        page.on("response", handle_response)
        logger.info("🔗 Network interceptor đã sẵn sàng (chỉ bắt imgv2 CDN)")

    def _get_valid_intercepted_urls(self) -> list[str]:
        """
        Trả về danh sách URLs ảnh hợp lệ đã bắt được.
        Filter lần nữa để chắc chắn.
        """
        valid = [
            url for url in self._intercepted_image_urls
            if is_valid_image_url(url)
        ]
        
        if valid:
            logger.info(
                f"✅ Intercepted {len(valid)} URL ảnh hợp lệ từ imgv2 CDN"
            )
        
        return valid

    async def _strategy_parse_js_state(self, page: Page) -> list[str]:
        """
        Parse window.__INITIAL_STATE__ hoặc window.App để lấy image URLs.
        Scribd lưu toàn bộ document data trong JS global variables.
        """
        urls = []

        js_extractors = [
            # ── Extract từ window.__INITIAL_STATE__ ──────────────────
            """
            (() => {
                const urls = [];
                const cdnPattern = /https?:\\/\\/imgv2-[12]\\.scribdassets\\.com\\/img\\/document\\/\\d+\\/\\d+\\/[^"'\\s]+/g;
                
                try {
                    // Serialize state và tìm CDN URLs
                    const stateStr = JSON.stringify(window.__INITIAL_STATE__ || {});
                    const matches = stateStr.match(cdnPattern) || [];
                    matches.forEach(u => {
                        // Bỏ ký tự escape
                        const clean = u.replace(/\\\\/g, '');
                        if (!urls.includes(clean)) urls.push(clean);
                    });
                } catch(e) {}
                
                return urls;
            })()
            """,

            # ── Extract từ window.Scribd hoặc window.App ─────────────
            """
            (() => {
                const urls = [];
                const sources = [
                    window.Scribd,
                    window.App, 
                    window.__APP__,
                    window.__NUXT__,
                    window.__scribd_doc__,
                ];
                
                const cdnPattern = /https?:\\/\\/imgv2-[12]\\.scribdassets\\.com\\/img\\/document\\/\\d+\\/\\d+\\/[^"'\\s,}\\]]+/g;
                
                sources.forEach(src => {
                    if (!src) return;
                    try {
                        const str = JSON.stringify(src);
                        const matches = str.match(cdnPattern) || [];
                        matches.forEach(u => {
                            const clean = u.replace(/\\\\/g, '');
                            if (!urls.includes(clean)) urls.push(clean);
                        });
                    } catch(e) {}
                });
                
                return urls;
            })()
            """,

            # ── Tìm trong tất cả script tags (DOM) ───────────────────
            """
            (() => {
                const urls = new Set();
                const cdnPattern = /https?:\\/\\/imgv2-[12]\\.scribdassets\\.com\\/img\\/document\\/\\d+\\/\\d+\\/[\\w\\-\\.]+\\.(?:jpg|jpeg|png|webp)/gi;
                
                document.querySelectorAll('script').forEach(script => {
                    try {
                        const text = script.textContent || '';
                        const matches = text.match(cdnPattern) || [];
                        matches.forEach(u => urls.add(u.replace(/\\\\/g, '')));
                    } catch(e) {}
                });
                
                return Array.from(urls);
            })()
            """,

            # ── Tìm image URLs từ React/Vue component state ───────────
            """
            (() => {
                const urls = new Set();
                const cdnPattern = /https?:\\/\\/imgv2-[12]\\.scribdassets\\.com\\/img\\/document\\/\\d+\\/\\d+\\/[\\w\\-\\.]+/gi;
                
                // Tìm trong data attributes của DOM elements
                document.querySelectorAll('[data-page-url], [data-image-url], [data-src]').forEach(el => {
                    ['data-page-url', 'data-image-url', 'data-src', 'src'].forEach(attr => {
                        const val = el.getAttribute(attr);
                        if (val && cdnPattern.test(val)) {
                            urls.add(val);
                            cdnPattern.lastIndex = 0; // Reset regex
                        }
                    });
                });
                
                return Array.from(urls);
            })()
            """,
        ]

        for i, js_code in enumerate(js_extractors):
            try:
                result = await page.evaluate(js_code)
                if isinstance(result, list) and result:
                    valid_urls = [
                        u for u in result
                        if isinstance(u, str) and is_valid_image_url(u)
                    ]
                    if valid_urls:
                        logger.info(
                            f"✅ JS extractor #{i+1}: "
                            f"{len(valid_urls)} URL ảnh hợp lệ"
                        )
                        urls.extend(valid_urls)
            except Exception as e:
                logger.debug(f"JS extractor #{i+1} lỗi: {e}")

        return urls

    async def _strategy_parse_html_scripts(self, page: Page) -> list[str]:
        """
        Parse trực tiếp HTML source để tìm imgv2 CDN URLs.
        """
        urls = []
        
        try:
            html_content = await page.content()
            
            # Pattern tìm imgv2 URLs trong HTML/JS
            patterns = [
                # URL đầy đủ trong JSON/JS
                re.compile(
                    r'https?://imgv2-[12]\.scribdassets\.com'
                    r'/img/document/\d+/\d+/[\w\-\.]+\.(?:jpg|jpeg|png|webp)',
                    re.IGNORECASE,
                ),
                # URL với unicode escape (\u002F = /)
                re.compile(
                    r'https?:\\u002F\\u002Fimgv2-[12]\.scribdassets\.com'
                    r'\\u002Fimg\\u002Fdocument\\u002F\d+',
                    re.IGNORECASE,
                ),
            ]
            
            for pattern in patterns:
                matches = pattern.findall(html_content)
                for match in matches:
                    # Decode unicode escapes
                    try:
                        clean = match.encode().decode('unicode_escape')
                        clean = clean.replace("\\/", "/")
                    except Exception:
                        clean = match.replace("\\/", "/")
                    
                    if is_valid_image_url(clean):
                        urls.append(clean)
            
            if urls:
                logger.info(
                    f"✅ HTML parse: {len(urls)} URL ảnh tìm thấy"
                )
                
        except Exception as e:
            logger.error(f"❌ HTML parse lỗi: {e}")
        
        return urls

    async def _strategy_dom_images(self, page: Page) -> list[str]:
        """
        Tìm img tags trong DOM.
        Chỉ lấy src từ imgv2 CDN.
        """
        urls = []
        
        try:
            result = await page.evaluate("""
            (() => {
                const urls = [];
                document.querySelectorAll('img').forEach(img => {
                    // Kiểm tra tất cả attributes có thể chứa URL
                    const candidates = [
                        img.src,
                        img.getAttribute('data-src'),
                        img.getAttribute('data-original'),
                        img.getAttribute('data-lazy-src'),
                    ].filter(Boolean);
                    
                    candidates.forEach(src => {
                        // Chỉ lấy từ imgv2 CDN
                        if (src && src.includes('imgv2') && 
                            src.includes('scribdassets.com') &&
                            !src.includes('jsonp')) {
                            urls.push(src);
                        }
                    });
                });
                return urls;
            })()
            """)
            
            if isinstance(result, list):
                urls = [
                    u for u in result
                    if isinstance(u, str) and is_valid_image_url(u)
                ]
                
                if urls:
                    logger.info(
                        f"✅ DOM scan: {len(urls)} img tags hợp lệ"
                    )
        except Exception as e:
            logger.error(f"❌ DOM scan lỗi: {e}")
        
        return urls

    async def _strategy_screenshot_pages(
        self, page: Page
    ) -> list[str]:
        """
        Fallback cuối cùng: Chụp screenshot từng trang tài liệu.
        Dùng khi không tìm được URL ảnh thật từ CDN.
        
        Returns:
            List đường dẫn file screenshot (dạng "FILE::/path/to/file.png")
        """
        logger.info(
            "📸 Sử dụng Screenshot fallback...\n"
            "   (Chất lượng thấp hơn nhưng đảm bảo lấy được nội dung)"
        )
        
        screenshot_paths = []
        
        try:
            # Tìm các page containers
            page_containers = await page.query_selector_all(
                ", ".join([
                    "div.document_page",
                    "div[class*='page_container']",
                    "div[class*='reader_page']",
                    "div[data-page-num]",
                    "section[class*='page']",
                ])
            )
            
            if not page_containers:
                logger.warning("⚠️  Không tìm thấy page containers!")
                return []
            
            logger.info(
                f"📄 Tìm thấy {len(page_containers)} page containers"
            )
            
            from pathlib import Path
            import tempfile
            
            # Tạo thư mục tạm cho screenshots
            screenshot_dir = Path("output") / "_screenshots_temp"
            screenshot_dir.mkdir(parents=True, exist_ok=True)
            
            for idx, container in enumerate(page_containers):
                page_num = idx + 1
                screenshot_path = screenshot_dir / f"page_{page_num:04d}.png"
                
                try:
                    # Scroll container vào viewport
                    await container.scroll_into_view_if_needed()
                    await asyncio.sleep(0.5)
                    
                    # Chụp screenshot element
                    await container.screenshot(
                        path=str(screenshot_path),
                        type="png",
                    )
                    
                    if screenshot_path.exists() and \
                       screenshot_path.stat().st_size > 1000:
                        screenshot_paths.append(
                            f"FILE::{screenshot_path}"
                        )
                        logger.debug(
                            f"📸 Screenshot trang {page_num}: OK"
                        )
                    
                except Exception as e:
                    logger.warning(
                        f"⚠️  Screenshot trang {page_num} lỗi: {e}"
                    )
            
            logger.info(
                f"✅ Screenshot {len(screenshot_paths)} trang thành công"
            )
            
        except Exception as e:
            logger.error(f"❌ Screenshot strategy lỗi: {e}")
        
        return screenshot_paths

    def _sort_and_deduplicate(self, urls: list[str]) -> list[str]:
        """
        Deduplicate và sort theo số trang.
        """
        # Deduplicate dựa trên normalized URL (bỏ query params)
        seen = {}
        for url in urls:
            base = url.split("?")[0]
            if base not in seen:
                seen[base] = url
        
        unique_urls = list(seen.values())
        
        # Sort theo page number
        unique_urls.sort(key=extract_page_number)
        
        logger.debug(
            f"📊 Sau sort: {len(unique_urls)} URLs "
            f"(từ {len(urls)} ban đầu)"
        )
        
        return unique_urls

    async def _extract_title(self, page: Page) -> str:
        """Trích xuất tiêu đề tài liệu."""
        title = "scribd_document"

        selectors = [
            ('meta[property="og:title"]', "content"),
            ('h1[class*="title"]', "innerText"),
            ("h1.book_title", "innerText"),
            ("title", "innerText"),
        ]

        for selector, prop in selectors:
            try:
                el = await page.query_selector(selector)
                if el:
                    if prop == "content":
                        val = await el.get_attribute("content")
                    else:
                        val = await el.inner_text()
                    if val and val.strip():
                        title = val.strip()
                        break
            except Exception:
                continue

        # Sanitize filename
        title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", title)
        title = re.sub(r"\s+", "_", title)
        title = title[:100]
        return title or "scribd_document"

    async def _dismiss_overlays(self, page: Page) -> None:
        """Đóng popup/overlay."""
        selectors = [
            'button[aria-label="Close"]',
            'button[class*="close"]',
            "#onetrust-accept-btn-handler",
            'button[class*="dismiss"]',
        ]
        for selector in selectors:
            try:
                el = await page.query_selector(selector)
                if el:
                    await el.click()
                    await asyncio.sleep(0.5)
            except Exception:
                pass