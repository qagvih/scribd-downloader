
"""
Module chống phát hiện bot:
- Quản lý User-Agent ngẫu nhiên
- Random delay giữa actions
- Cấu hình proxy
- Giả lập hành vi người dùng thật
"""

import asyncio
import random
from typing import Optional

from fake_useragent import UserAgent
from utils.logger import get_logger

logger = get_logger(__name__)

# ── Khởi tạo UserAgent pool ──────────────────────────────────────────
try:
    _ua = UserAgent(browsers=["chrome", "firefox", "edge"], os=["windows", "macos"])
except Exception:
    # Fallback nếu không fetch được UA database
    _ua = None
    logger.warning("Không thể tải UserAgent database, sử dụng UA mặc định.")

# ── Danh sách UA dự phòng ────────────────────────────────────────────
_FALLBACK_USER_AGENTS = [
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) "
        "Gecko/20100101 Firefox/126.0"
    ),
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) "
        "Version/17.4.1 Safari/605.1.15"
    ),
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36 Edg/125.0.0.0"
    ),
]


def get_random_user_agent() -> str:
    """
    Trả về một User-Agent ngẫu nhiên.
    Ưu tiên dùng fake_useragent, fallback về danh sách tĩnh.

    Returns:
        Chuỗi User-Agent
    """
    if _ua:
        try:
            return _ua.random
        except Exception:
            pass
    return random.choice(_FALLBACK_USER_AGENTS)


async def random_delay(min_sec: float = 1.5, max_sec: float = 4.0) -> None:
    """
    Dừng bất đồng bộ trong khoảng thời gian ngẫu nhiên.
    Giả lập thời gian phản ứng tự nhiên của người dùng.

    Args:
        min_sec: Thời gian tối thiểu (giây)
        max_sec: Thời gian tối đa (giây)
    """
    delay = random.uniform(min_sec, max_sec)
    logger.debug(f"💤 Delay {delay:.2f}s...")
    await asyncio.sleep(delay)


def get_realistic_headers(user_agent: Optional[str] = None) -> dict:
    """
    Tạo bộ HTTP headers giả lập trình duyệt thật.
    Bao gồm các header mà Chrome/Firefox thường gửi.

    Args:
        user_agent: UA tùy chỉnh, nếu None sẽ random

    Returns:
        Dict chứa các HTTP headers
    """
    ua = user_agent or get_random_user_agent()

    return {
        "User-Agent": ua,
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;"
            "q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8"
        ),
        "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
        "sec-ch-ua": (
            '"Google Chrome";v="125", "Chromium";v="125", "Not.A/Brand";v="24"'
        ),
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
        "Cache-Control": "max-age=0",
    }


async def simulate_human_scroll(page, config) -> None:
    """
    Giả lập hành vi cuộn trang của người dùng thật bằng Playwright.
    Kỹ thuật này trigger lazy-load images của Scribd.

    Args:
        page: Playwright Page object
        config: ScraperConfig instance
    """
    logger.info("🖱️  Đang giả lập cuộn trang để trigger lazy-load...")

    # Lấy chiều cao tổng của trang
    total_height = await page.evaluate("document.body.scrollHeight")
    current_pos = 0

    while current_pos < total_height:
        # Cuộn xuống một bước
        current_pos += config.SCROLL_STEP

        # Thêm chút ngẫu nhiên vào bước cuộn
        jitter = random.randint(-50, 50)
        scroll_to = min(current_pos + jitter, total_height)

        await page.evaluate(f"window.scrollTo(0, {scroll_to})")

        # Chờ để lazy-load trigger
        await asyncio.sleep(config.SCROLL_PAUSE + random.uniform(0, 0.3))

        # Cập nhật total_height vì DOM có thể thay đổi sau khi load thêm
        new_height = await page.evaluate("document.body.scrollHeight")
        if new_height > total_height:
            total_height = new_height
            logger.debug(f"📄 Trang mở rộng: {total_height}px")

    # Cuộn về đầu trang (giả lập review)
    await page.evaluate("window.scrollTo(0, 0)")
    await asyncio.sleep(0.5)

    logger.info("✅ Hoàn thành giả lập cuộn trang")