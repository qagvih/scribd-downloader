
"""
Cấu hình trung tâm cho Scribd Downloader.
Chỉnh sửa các tham số tại đây để tùy chỉnh hành vi của tool.
"""

import os
from dataclasses import dataclass, field
from typing import Optional

@dataclass
class ScraperConfig:
    # ── Thư mục đầu ra ──────────────────────────────────────────────
    OUTPUT_DIR: str = "output"
    IMAGES_SUBDIR: str = "pages"          # Thư mục con chứa ảnh từng trang

    # ── Kiểm soát tốc độ / Anti-bot ─────────────────────────────────
    DELAY_MIN: float = 1.5                # Giây delay tối thiểu giữa requests
    DELAY_MAX: float = 4.0                # Giây delay tối đa giữa requests
    PAGE_LOAD_TIMEOUT: int = 60000        # Timeout load trang (ms, dùng cho Playwright)
    REQUEST_TIMEOUT: int = 30             # Timeout HTTP request (giây, dùng cho httpx)

    # ── Retry Logic ──────────────────────────────────────────────────
    MAX_RETRIES: int = 3                  # Số lần thử lại khi gặp lỗi
    RETRY_DELAY: float = 5.0             # Delay cố định giữa các lần retry (giây)

    # ── Proxy (để trống nếu không dùng) ─────────────────────────────
    # Định dạng: "http://user:pass@host:port" hoặc "socks5://host:port"
    PROXY: Optional[str] = os.environ.get("SCRAPER_PROXY", None)

    # ── Playwright Browser Settings ──────────────────────────────────
    BROWSER_HEADLESS: bool = True         # False để xem trình duyệt hoạt động (debug)
    BROWSER_TYPE: str = "chromium"        # "chromium" | "firefox" | "webkit"
    VIEWPORT_WIDTH: int = 1920
    VIEWPORT_HEIGHT: int = 1080

    # ── PDF Output Quality ───────────────────────────────────────────
    PDF_DPI: int = 150                    # DPI khi render (ảnh → PDF)
    PDF_QUALITY: int = 95                 # JPEG quality (1-100, chỉ ảnh JPEG)
    KEEP_IMAGES: bool = True              # Giữ lại thư mục ảnh sau khi tạo PDF

    # ── Scroll Settings (để trigger lazy-load) ───────────────────────
    SCROLL_STEP: int = 800               # Pixels cuộn mỗi bước
    SCROLL_PAUSE: float = 0.8            # Giây chờ sau mỗi bước cuộn

    # ── Concurrent Downloads ─────────────────────────────────────────
    MAX_CONCURRENT_DOWNLOADS: int = 5    # Số ảnh tải đồng thời tối đa

    # ── Scribd-specific selectors (cập nhật nếu Scribd thay đổi DOM) ─
    PAGE_CONTAINER_SELECTORS: list = field(default_factory=lambda: [
        "div.document_page",
        "div[class*='page_container']",
        "div[class*='reader_page']",
        "div.text_layer",
    ])

    # Selectors tìm ảnh trong từng trang
    IMAGE_SELECTORS: list = field(default_factory=lambda: [
        "img.document_page_img",
        "img[class*='absimg']",
        "img[src*='scribd.com']",
        "img[data-src]",                 # Lazy-loaded images
        "img[src]",
    ])

# ── Instance mặc định để import ─────────────────────────────────────
config = ScraperConfig()