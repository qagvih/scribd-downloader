
"""
Module quản lý Playwright browser instance.
Xử lý:
- Khởi tạo browser với các options chống phát hiện
- Stealth mode (vô hiệu hóa các fingerprint của Playwright)
- Context với proxy, viewport, locale
"""

import asyncio
from typing import Optional, Tuple

from playwright.async_api import (
    async_playwright,
    Browser,
    BrowserContext,
    Page,
    Playwright,
)

from config import ScraperConfig
from utils.anti_bot import get_random_user_agent
from utils.logger import get_logger

logger = get_logger(__name__)

# ── Script inject để bypass Playwright detection ─────────────────────
# Xóa các dấu hiệu tố cáo đây là automated browser
STEALTH_SCRIPT = """
    () => {
        // Xóa webdriver flag
        Object.defineProperty(navigator, 'webdriver', {
            get: () => undefined,
        });

        // Giả lập plugins của Chrome thật
        Object.defineProperty(navigator, 'plugins', {
            get: () => [1, 2, 3, 4, 5],
        });

        // Giả lập ngôn ngữ
        Object.defineProperty(navigator, 'languages', {
            get: () => ['en-US', 'en', 'vi'],
        });

        // Override permission API
        const originalQuery = window.navigator.permissions.query;
        window.navigator.permissions.query = (parameters) => (
            parameters.name === 'notifications'
                ? Promise.resolve({ state: Notification.permission })
                : originalQuery(parameters)
        );

        // Xóa chrome automation extension
        window.chrome = {
            runtime: {},
        };
    }
"""


class BrowserManager:
    """
    Context manager quản lý vòng đời của Playwright browser.
    Sử dụng với 'async with' để đảm bảo đóng browser đúng cách.
    """

    def __init__(self, config: ScraperConfig):
        self.config = config
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None

    async def __aenter__(self) -> "BrowserManager":
        """Khởi tạo browser khi vào context."""
        await self._launch_browser()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Đóng tất cả resources khi thoát context."""
        await self._close()

    async def _launch_browser(self) -> None:
        """Khởi chạy browser với cấu hình chống phát hiện."""
        logger.info(
            f"🚀 Khởi động {self.config.BROWSER_TYPE} browser "
            f"(headless={self.config.BROWSER_HEADLESS})..."
        )

        self._playwright = await async_playwright().start()

        # ── Chọn loại browser ────────────────────────────────────────
        browser_launcher = getattr(
            self._playwright, self.config.BROWSER_TYPE
        )

        # ── Launch arguments chống phát hiện ────────────────────────
        launch_args = [
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-dev-shm-usage",
            "--disable-accelerated-2d-canvas",
            "--disable-gpu",
            "--disable-blink-features=AutomationControlled",  # Quan trọng!
            "--disable-extensions",
            "--disable-plugins-discovery",
            "--window-size=1920,1080",
        ]

        self._browser = await browser_launcher.launch(
            headless=self.config.BROWSER_HEADLESS,
            args=launch_args,
        )

        # ── Cấu hình proxy ───────────────────────────────────────────
        proxy_settings = None
        if self.config.PROXY:
            logger.info(f"🔀 Sử dụng proxy: {self.config.PROXY}")
            proxy_settings = {"server": self.config.PROXY}

        # ── Tạo browser context với user-agent và viewport ───────────
        self._context = await self._browser.new_context(
            user_agent=get_random_user_agent(),
            viewport={
                "width": self.config.VIEWPORT_WIDTH,
                "height": self.config.VIEWPORT_HEIGHT,
            },
            locale="en-US",
            timezone_id="America/New_York",
            proxy=proxy_settings,
            # Các permissions giống trình duyệt thật
            permissions=["geolocation"],
            java_script_enabled=True,
            # Tắt service workers (tránh cache issues)
            service_workers="block",
        )

        # ── Inject stealth script vào mọi trang mới ─────────────────
        await self._context.add_init_script(STEALTH_SCRIPT)

        logger.info("✅ Browser đã sẵn sàng")

    async def new_page(self) -> Page:
        """
        Tạo một tab mới trong browser context hiện tại.

        Returns:
            Playwright Page object
        """
        if not self._context:
            raise RuntimeError("Browser chưa được khởi tạo!")

        page = await self._context.new_page()

        # ── Chặn các resource không cần thiết để tăng tốc ───────────
        await page.route(
            "**/*.{woff,woff2,ttf,otf}",  # Fonts không cần thiết
            lambda route: route.abort()
        )

        # Cho phép load ảnh (quan trọng cho việc lấy src)
        # Nhưng chặn analytics và ads
        await page.route(
            "**/{analytics,gtm,doubleclick,facebook,hotjar}**",
            lambda route: route.abort()
        )

        return page

    async def _close(self) -> None:
        """Đóng browser và playwright instance."""
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        logger.info("🔒 Browser đã đóng")