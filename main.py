
"""
Entry point của Scribd Downloader.
Điều phối toàn bộ pipeline:
  URL → Scrape → Download → Convert PDF → Done

Sử dụng:
    python main.py <url> [options]
    python main.py https://www.scribd.com/document/123456/example
    python main.py https://www.scribd.com/document/123456/example --no-headless
"""

import asyncio
import argparse
import sys
import re
from pathlib import Path
from datetime import datetime

from config import ScraperConfig, config as default_config
from core.scraper import ScribdScraper
from core.downloader import ImageDownloader
from core.pdf_converter import PDFConverter
from utils.browser import BrowserManager
from utils.logger import get_logger, console

logger = get_logger(__name__)


def validate_scribd_url(url: str) -> bool:
    """
    Kiểm tra xem URL có phải là URL Scribd hợp lệ không.

    Args:
        url: URL cần kiểm tra

    Returns:
        True nếu hợp lệ
    """
    pattern = re.compile(
        r"https?://(www\.)?scribd\.com/"
        r"(document|doc|embeds|read)/\d+"
    )
    return bool(pattern.match(url))


async def run_pipeline(
    url: str,
    config: ScraperConfig,
) -> None:
    """
    Pipeline chính: Scrape → Download → Convert PDF.

    Args:
        url: URL tài liệu Scribd
        config: Cấu hình
    """
    start_time = datetime.now()

    console.rule("[bold cyan]🚀 Scribd Downloader bắt đầu")
    console.print(f"[cyan]📌 URL: {url}")
    console.print(f"[cyan]📁 Output: {config.OUTPUT_DIR}")

    # ── Bước 1: Khởi động browser và scrape ─────────────────────────
    async with BrowserManager(config) as browser_manager:
        page = await browser_manager.new_page()

        scraper = ScribdScraper(config)

        logger.info("🔍 [Bước 1/3] Phân tích trang Scribd...")
        image_urls, doc_title = await scraper.extract_document_pages(page, url)

        if not image_urls:
            logger.error(
                "❌ Không tìm thấy trang nào. "
                "Có thể tài liệu yêu cầu đăng nhập hoặc đã thay đổi cấu trúc."
            )
            console.print(
                "\n[yellow]💡 Gợi ý:\n"
                "  1. Thử chạy với --no-headless để xem browser thực tế\n"
                "  2. Kiểm tra URL có đúng định dạng không\n"
                "  3. Tài liệu có thể yêu cầu tài khoản premium\n"
                "  4. Cấu trúc DOM của Scribd có thể đã thay đổi"
            )
            return

    # ── Bước 2: Xử lý kết quả từ scraper ────────────────────────────
    output_dir = Path(config.OUTPUT_DIR)
    downloader = ImageDownloader(config, output_dir)

    # Kiểm tra PDF URL trực tiếp
    if len(image_urls) == 1 and image_urls[0].startswith("PDF::"):
        pdf_url = image_urls[0].replace("PDF::", "")
        logger.info("📄 [Bước 2/3] Tải PDF trực tiếp...")
        pdf_path = await downloader.download_pdf_direct(pdf_url, doc_title)
        if pdf_path:
            console.print(f"[green]✅ PDF: {pdf_path}")
        return

    # Kiểm tra Screenshot paths (FILE:: prefix)
    if image_urls and image_urls[0].startswith("FILE::"):
        logger.info("📸 Sử dụng screenshots đã chụp...")
        screenshot_paths = [
            Path(u.replace("FILE::", "")) for u in image_urls
        ]
        valid_paths = [p for p in screenshot_paths if p.exists()]
        
        if valid_paths:
            logger.info(f"📚 [Bước 3/3] Tạo PDF từ {len(valid_paths)} screenshots...")
            pdf_filename = f"{doc_title}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
            pdf_output_path = output_dir / pdf_filename
            converter = PDFConverter(config)
            pdf_path = converter.convert_images_to_pdf(
                image_paths=valid_paths,
                output_path=pdf_output_path,
                doc_title=doc_title,
            )
        return

    # Tải ảnh từ CDN URLs
    logger.info(f"📥 [Bước 2/3] Tải {len(image_urls)} trang...")
    downloaded_files = await downloader.download_all(image_urls, doc_title)
    
    # ── Bước 3: Convert sang PDF ─────────────────────────────────────
    logger.info("📚 [Bước 3/3] Tạo file PDF...")

    pdf_filename = f"{doc_title}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    pdf_output_path = output_dir / pdf_filename

    converter = PDFConverter(config)
    pdf_path = converter.convert_images_to_pdf(
        image_paths=downloaded_files,
        output_path=pdf_output_path,
        doc_title=doc_title,
    )

    # ── Dọn dẹp ảnh tạm nếu cần ─────────────────────────────────────
    if pdf_path and not config.KEEP_IMAGES:
        logger.info("🧹 Xóa thư mục ảnh tạm...")
        img_dir = output_dir / doc_title
        for f in downloaded_files:
            try:
                f.unlink()
            except Exception:
                pass
        try:
            img_dir.rmdir()
        except Exception:
            pass

    # ── Báo cáo tổng kết ────────────────────────────────────────────
    elapsed = (datetime.now() - start_time).total_seconds()
    console.rule("[bold green]🎉 Hoàn thành!")

    if pdf_path:
        size_mb = pdf_path.stat().st_size / (1024 * 1024)
        console.print(
            f"[bold green]"
            f"✅ PDF đã sẵn sàng!\n"
            f"   📄 File: {pdf_path}\n"
            f"   📊 Kích thước: {size_mb:.2f} MB\n"
            f"   📄 Tổng trang: {len(downloaded_files)}\n"
            f"   ⏱️  Thời gian: {elapsed:.1f}s"
        )
    else:
        console.print(
            f"[yellow]⚠️  PDF không được tạo, nhưng ảnh đã lưu tại: "
            f"{output_dir / doc_title}"
        )


def parse_args() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="🔍 Scribd Document Downloader",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ví dụ:
  python main.py https://www.scribd.com/document/123456/example
  python main.py https://www.scribd.com/document/123456/example --no-headless
  python main.py https://www.scribd.com/document/123456/example --proxy http://proxy:8080
  python main.py https://www.scribd.com/document/123456/example --output ./my_docs
        """,
    )

    parser.add_argument(
        "url",
        type=str,
        help="URL tài liệu Scribd (ví dụ: https://www.scribd.com/document/...)"
    )
    parser.add_argument(
        "--no-headless",
        action="store_true",
        default=False,
        help="Hiển thị cửa sổ browser (hữu ích để debug)"
    )
    parser.add_argument(
        "--proxy",
        type=str,
        default=None,
        help="Proxy URL (ví dụ: http://user:pass@host:port)"
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Thư mục lưu kết quả (mặc định: ./output)"
    )
    parser.add_argument(
        "--delay-min",
        type=float,
        default=None,
        help="Delay tối thiểu giữa requests (giây)"
    )
    parser.add_argument(
        "--delay-max",
        type=float,
        default=None,
        help="Delay tối đa giữa requests (giây)"
    )
    parser.add_argument(
        "--keep-images",
        action="store_true",
        default=True,
        help="Giữ lại thư mục ảnh sau khi tạo PDF"
    )
    parser.add_argument(
        "--no-keep-images",
        action="store_true",
        default=False,
        help="Xóa thư mục ảnh sau khi tạo PDF"
    )

    return parser.parse_args()


def main() -> None:
    """Hàm main: parse args, validate, chạy pipeline."""
    args = parse_args()

    # ── Validate URL ─────────────────────────────────────────────────
    if not validate_scribd_url(args.url):
        console.print(
            f"[red]❌ URL không hợp lệ: {args.url}\n"
            f"[yellow]URL phải có dạng: https://www.scribd.com/document/{{id}}/{{title}}"
        )
        sys.exit(1)

    # ── Tùy chỉnh config từ args ─────────────────────────────────────
    cfg = default_config

    if args.no_headless:
        cfg.BROWSER_HEADLESS = False

    if args.proxy:
        cfg.PROXY = args.proxy

    if args.output:
        cfg.OUTPUT_DIR = args.output

    if args.delay_min:
        cfg.DELAY_MIN = args.delay_min

    if args.delay_max:
        cfg.DELAY_MAX = args.delay_max

    if args.no_keep_images:
        cfg.KEEP_IMAGES = False

    # ── Chạy async pipeline ──────────────────────────────────────────
    try:
        asyncio.run(run_pipeline(url=args.url, config=cfg))
    except KeyboardInterrupt:
        console.print("\n[yellow]⚠️  Người dùng dừng chương trình (Ctrl+C)")
        sys.exit(0)
    except Exception as e:
        logger.error(f"❌ Lỗi không xử lý được: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()