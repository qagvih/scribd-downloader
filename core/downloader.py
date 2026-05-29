# core/downloader.py
"""
Module tải ảnh bất đồng bộ - FIXED VERSION.
Sửa lỗi: cannot identify image file
- Phát hiện format thật bằng magic bytes
- Xử lý WebP → convert sang JPEG
- Validate file sau khi tải
- Retry với URL fallback nếu file bị lỗi
"""

import asyncio
import os
from pathlib import Path
from typing import Optional

import httpx
from rich.progress import (
    Progress,
    BarColumn,
    TaskProgressColumn,
    TextColumn,
    TimeRemainingColumn,
    DownloadColumn,
    TransferSpeedColumn,
)

from config import ScraperConfig
from utils.anti_bot import get_realistic_headers, random_delay
from utils.logger import get_logger

logger = get_logger(__name__)


# ── Magic bytes để nhận diện format thật của file ────────────────────
MAGIC_BYTES = {
    b'\xFF\xD8\xFF': ('.jpg', 'JPEG'),
    b'\x89PNG\r\n\x1a\n': ('.png', 'PNG'),
    b'GIF87a': ('.gif', 'GIF'),
    b'GIF89a': ('.gif', 'GIF'),
    b'%PDF': ('.pdf', 'PDF'),
}


def detect_real_format(data: bytes) -> tuple[str, str]:
    """
    Phát hiện format thật của file qua magic bytes.
    
    Args:
        data: Bytes đầu của file (tối thiểu 12 bytes)
        
    Returns:
        Tuple (extension, format_name)
        Ví dụ: ('.jpg', 'JPEG') hoặc ('.webp', 'WEBP')
    """
    if len(data) < 4:
        return ('.bin', 'UNKNOWN')
    
    # Kiểm tra WEBP (RIFF....WEBP)
    if data[:4] == b'RIFF' and len(data) >= 12 and data[8:12] == b'WEBP':
        return ('.webp', 'WEBP')
    
    # Kiểm tra AVIF/HEIF (ftyp box)
    if len(data) >= 12 and data[4:8] == b'ftyp':
        ftype = data[8:12]
        if ftype in (b'avif', b'avis', b'heic', b'heif'):
            return ('.avif', 'AVIF')
    
    # Kiểm tra các magic bytes còn lại
    for magic, (ext, name) in MAGIC_BYTES.items():
        if data[:len(magic)] == magic:
            return (ext, name)
    
    # Kiểm tra nếu là HTML/JSON (error response từ Scribd)
    try:
        text_start = data[:20].decode('utf-8', errors='ignore').lower()
        if text_start.startswith(('<html', '<!doc', '<htm')):
            return ('.html', 'HTML_ERROR')
        if text_start.startswith(('{', '[')):
            return ('.json', 'JSON_ERROR')
    except Exception:
        pass
    
    return ('.bin', 'UNKNOWN')


def validate_and_convert_image(
    file_path: Path,
    content: bytes,
) -> Optional[Path]:
    """
    Validate dữ liệu ảnh và lưu với đúng extension.
    Nếu là WebP/AVIF → convert sang JPEG để tương thích PDF.
    
    Args:
        file_path: Đường dẫn file dự kiến (có thể thay đổi extension)
        content: Raw bytes của file
        
    Returns:
        Path file đã lưu (có thể khác extension) hoặc None nếu lỗi
    """
    from PIL import Image
    import io
    
    # Phát hiện format thật
    real_ext, real_format = detect_real_format(content)
    
    # Nếu là error response → bỏ qua
    if real_format in ('HTML_ERROR', 'JSON_ERROR', 'UNKNOWN', 'PDF'):
        logger.warning(
            f"⚠️  File không phải ảnh hợp lệ: {real_format} "
            f"({len(content)} bytes)"
        )
        logger.debug(f"   Nội dung: {content[:100]!r}")
        return None
    
    try:
        # Load ảnh để verify hợp lệ
        img = Image.open(io.BytesIO(content))
        img.verify()  # Kiểm tra integrity
        
        # Re-open sau verify (verify() làm hỏng object)
        img = Image.open(io.BytesIO(content))
        
        # Đặt lại extension đúng với format thật
        correct_path = file_path.with_suffix('.jpg')
        
        if real_format in ('JPEG',):
            # JPEG → lưu trực tiếp
            correct_path.write_bytes(content)
            
        elif real_format in ('PNG', 'GIF'):
            # PNG/GIF → convert sang JPEG (nền trắng)
            if img.mode in ('RGBA', 'LA', 'P'):
                background = Image.new('RGB', img.size, (255, 255, 255))
                if img.mode == 'P':
                    img = img.convert('RGBA')
                if img.mode in ('RGBA', 'LA'):
                    background.paste(img, mask=img.split()[-1])
                else:
                    background.paste(img)
                img = background
            elif img.mode != 'RGB':
                img = img.convert('RGB')
            
            img.save(str(correct_path), 'JPEG', quality=95, optimize=True)
            logger.debug(f"🔄 Convert {real_format} → JPEG: {correct_path.name}")
            
        elif real_format in ('WEBP', 'AVIF'):
            # WebP/AVIF → convert sang JPEG
            if img.mode != 'RGB':
                # Xử lý transparency
                background = Image.new('RGB', img.size, (255, 255, 255))
                if img.mode in ('RGBA', 'LA'):
                    background.paste(img, mask=img.split()[-1])
                else:
                    background.paste(img)
                img = background
            
            img.save(str(correct_path), 'JPEG', quality=95, optimize=True)
            logger.debug(f"🔄 Convert {real_format} → JPEG: {correct_path.name}")
        
        else:
            # Format không biết → thử load bằng Pillow và save lại
            if img.mode != 'RGB':
                img = img.convert('RGB')
            img.save(str(correct_path), 'JPEG', quality=95)
            logger.debug(f"🔄 Convert {real_format} → JPEG: {correct_path.name}")
        
        logger.debug(
            f"✅ Validated: {correct_path.name} "
            f"({img.width}x{img.height}, {real_format})"
        )
        return correct_path
        
    except Exception as e:
        logger.error(f"❌ Lỗi validate/convert ảnh ({real_format}): {e}")
        # Lưu file raw để debug
        debug_path = file_path.with_suffix(real_ext)
        debug_path.write_bytes(content)
        logger.debug(f"💾 Lưu file raw để debug: {debug_path}")
        return None


class ImageDownloader:
    """
    Tải ảnh trang tài liệu bất đồng bộ với rate limiting và retry.
    FIXED: Validate format thật, convert WebP/AVIF → JPEG.
    """

    def __init__(self, config: ScraperConfig, output_dir: Path):
        self.config = config
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._semaphore = asyncio.Semaphore(
            config.MAX_CONCURRENT_DOWNLOADS
        )

    async def download_all(
        self,
        image_urls: list[str],
        doc_title: str = "document",
    ) -> list[Path]:
        """
        Tải tất cả ảnh với validation format thật.
        
        Returns:
            List Path các file ảnh hợp lệ (đã convert nếu cần)
        """
        doc_dir = self.output_dir / doc_title
        doc_dir.mkdir(parents=True, exist_ok=True)

        logger.info(
            f"📥 Bắt đầu tải {len(image_urls)} trang → {doc_dir}"
        )

        # Cấu hình httpx với proxy
        proxy_url = self.config.PROXY
        mounts = {}
        if proxy_url:
            mounts = {
                "http://": httpx.AsyncHTTPTransport(
                    proxy=httpx.Proxy(proxy_url)
                ),
                "https://": httpx.AsyncHTTPTransport(
                    proxy=httpx.Proxy(proxy_url)
                ),
            }

        async with httpx.AsyncClient(
            mounts=mounts if mounts else None,
            timeout=httpx.Timeout(self.config.REQUEST_TIMEOUT),
            follow_redirects=True,
            verify=True,
        ) as client:
            with Progress(
                TextColumn("[bold blue]{task.description}"),
                BarColumn(bar_width=40),
                TaskProgressColumn(),
                TextColumn("•"),
                DownloadColumn(),
                TextColumn("•"),
                TransferSpeedColumn(),
                TextColumn("•"),
                TimeRemainingColumn(),
            ) as progress:
                task = progress.add_task(
                    "[cyan]Tải trang...",
                    total=len(image_urls)
                )

                download_tasks = [
                    self._download_single_with_semaphore(
                        client=client,
                        url=url,
                        page_num=idx + 1,
                        doc_dir=doc_dir,
                        progress=progress,
                        task_id=task,
                    )
                    for idx, url in enumerate(image_urls)
                ]

                results = await asyncio.gather(
                    *download_tasks,
                    return_exceptions=True,
                )

        # Lọc và sort kết quả
        downloaded_files = []
        failed_pages = []

        for idx, result in enumerate(results):
            if isinstance(result, Exception):
                failed_pages.append(idx + 1)
                logger.error(f"❌ Trang {idx + 1} exception: {result}")
            elif result is not None:
                downloaded_files.append((idx + 1, result))
            else:
                failed_pages.append(idx + 1)

        downloaded_files.sort(key=lambda x: x[0])
        sorted_paths = [path for _, path in downloaded_files]

        logger.info(
            f"✅ Tải thành công: {len(sorted_paths)}/{len(image_urls)} trang"
        )
        if failed_pages:
            logger.warning(f"⚠️  Trang thất bại: {failed_pages}")

        return sorted_paths

    async def _download_single_with_semaphore(
        self,
        client: httpx.AsyncClient,
        url: str,
        page_num: int,
        doc_dir: Path,
        progress,
        task_id,
    ) -> Optional[Path]:
        """Wrapper với semaphore và delay."""
        async with self._semaphore:
            result = await self._download_single_with_retry(
                client=client,
                url=url,
                page_num=page_num,
                doc_dir=doc_dir,
            )
            progress.advance(task_id)
            await random_delay(
                self.config.DELAY_MIN * 0.3,
                self.config.DELAY_MAX * 0.3,
            )
            return result

    async def _download_single_with_retry(
        self,
        client: httpx.AsyncClient,
        url: str,
        page_num: int,
        doc_dir: Path,
    ) -> Optional[Path]:
        """
        Tải một ảnh với retry + validation format thật.
        
        FIXED:
        1. Kiểm tra magic bytes thay vì tin vào URL extension
        2. Convert WebP/AVIF/PNG → JPEG nếu cần
        3. Detect error response (HTML/JSON) và retry
        """
        # File tạm để tải về
        temp_path = doc_dir / f"page_{page_num:04d}.jpg"
        
        # Bỏ qua nếu file hợp lệ đã tồn tại
        if temp_path.exists() and temp_path.stat().st_size > 5000:
            # Verify file hiện tại có hợp lệ không
            try:
                from PIL import Image
                with Image.open(temp_path) as img:
                    img.verify()
                logger.debug(f"⏭️  Bỏ qua trang {page_num} (đã tồn tại và hợp lệ)")
                return temp_path
            except Exception:
                # File tồn tại nhưng corrupt → xóa và tải lại
                temp_path.unlink(missing_ok=True)
                logger.debug(f"🗑️  Xóa file corrupt, tải lại trang {page_num}")

        last_error = None
        
        for attempt in range(1, self.config.MAX_RETRIES + 1):
            try:
                headers = get_realistic_headers()
                headers["Referer"] = "https://www.scribd.com/"
                # Chấp nhận mọi format ảnh
                headers["Accept"] = (
                    "image/avif,image/webp,image/apng,"
                    "image/jpeg,image/png,image/*,*/*;q=0.8"
                )

                logger.debug(
                    f"📥 Tải trang {page_num} "
                    f"(lần {attempt}/{self.config.MAX_RETRIES})..."
                )

                response = await client.get(url, headers=headers)

                if response.status_code == 200:
                    content = response.content
                    
                    # ── Kiểm tra kích thước tối thiểu ────────────────
                    if len(content) < 1000:
                        logger.warning(
                            f"⚠️  Trang {page_num}: File quá nhỏ "
                            f"({len(content)} bytes), có thể là error response"
                        )
                        logger.debug(f"   Content: {content[:200]!r}")
                        if attempt < self.config.MAX_RETRIES:
                            await asyncio.sleep(self.config.RETRY_DELAY)
                            continue
                        return None
                    
                    # ── Phát hiện format thật và validate ────────────
                    result_path = validate_and_convert_image(
                        temp_path, content
                    )
                    
                    if result_path is not None:
                        size_kb = result_path.stat().st_size / 1024
                        logger.debug(
                            f"✅ Trang {page_num}: "
                            f"{size_kb:.1f} KB → {result_path.name}"
                        )
                        return result_path
                    else:
                        # File không phải ảnh hợp lệ → retry
                        logger.warning(
                            f"⚠️  Trang {page_num}: "
                            f"Không phải ảnh hợp lệ (lần {attempt})"
                        )
                        if attempt < self.config.MAX_RETRIES:
                            await asyncio.sleep(self.config.RETRY_DELAY)
                            continue
                        return None

                elif response.status_code == 403:
                    logger.warning(
                        f"🚫 Trang {page_num}: 403 Forbidden. "
                        f"URL CDN đã hết hạn."
                    )
                    return None

                elif response.status_code == 429:
                    wait_time = self.config.RETRY_DELAY * attempt * 2
                    logger.warning(
                        f"⏳ Rate limited! Chờ {wait_time}s..."
                    )
                    await asyncio.sleep(wait_time)

                else:
                    raise httpx.HTTPStatusError(
                        f"HTTP {response.status_code}",
                        request=response.request,
                        response=response,
                    )

            except (httpx.TimeoutException, httpx.NetworkError) as e:
                last_error = e
                wait_time = self.config.RETRY_DELAY * attempt
                logger.warning(
                    f"⚠️  Trang {page_num} network error "
                    f"(lần {attempt}): {type(e).__name__}. "
                    f"Retry sau {wait_time}s..."
                )
                await asyncio.sleep(wait_time)

            except Exception as e:
                last_error = e
                logger.warning(
                    f"⚠️  Trang {page_num} lỗi (lần {attempt}): {e}"
                )
                if attempt < self.config.MAX_RETRIES:
                    await asyncio.sleep(self.config.RETRY_DELAY)

        logger.error(
            f"❌ Trang {page_num} thất bại sau "
            f"{self.config.MAX_RETRIES} lần: {last_error}"
        )
        return None

    async def download_pdf_direct(
        self,
        pdf_url: str,
        doc_title: str,
    ) -> Optional[Path]:
        """Tải trực tiếp file PDF."""
        filename = f"{doc_title}.pdf"
        file_path = self.output_dir / filename

        logger.info(f"📄 Đang tải PDF trực tiếp: {pdf_url}")

        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(120),
                follow_redirects=True,
            ) as client:
                headers = get_realistic_headers()
                headers["Referer"] = "https://www.scribd.com/"

                async with client.stream(
                    "GET", pdf_url, headers=headers
                ) as response:
                    if response.status_code == 200:
                        with open(file_path, "wb") as f:
                            async for chunk in response.aiter_bytes(8192):
                                f.write(chunk)
                        size_mb = file_path.stat().st_size / (1024 * 1024)
                        logger.info(
                            f"✅ PDF đã tải: {file_path} ({size_mb:.1f} MB)"
                        )
                        return file_path
                    else:
                        logger.error(
                            f"❌ HTTP {response.status_code}"
                        )
                        return None
        except Exception as e:
            logger.error(f"❌ Lỗi tải PDF: {e}")
            return None