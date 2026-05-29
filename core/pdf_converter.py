# core/pdf_converter.py
"""
Module gộp ảnh → PDF - FIXED VERSION.
- Bỏ img.verify() gây lỗi (verify() làm hỏng PIL object)
- Dùng try/except để load ảnh an toàn hơn
- Tự động convert mode ảnh về RGB
"""

import io
from pathlib import Path
from typing import Optional
from datetime import datetime

from PIL import Image
from rich.progress import (
    Progress, BarColumn, TaskProgressColumn, TextColumn
)

from config import ScraperConfig
from utils.logger import get_logger

logger = get_logger(__name__)


class PDFConverter:
    """Chuyển đổi danh sách ảnh thành file PDF."""

    def __init__(self, config: ScraperConfig):
        self.config = config

    def convert_images_to_pdf(
        self,
        image_paths: list[Path],
        output_path: Path,
        doc_title: str = "Document",
        author: str = "Scribd Downloader",
    ) -> Optional[Path]:
        """
        Gộp tất cả ảnh vào một file PDF.
        FIXED: Dùng load() thay vì verify(), xử lý mọi edge case.
        """
        if not image_paths:
            logger.error("❌ Không có ảnh để gộp PDF!")
            return None

        logger.info(
            f"📚 Đang tạo PDF từ {len(image_paths)} trang → {output_path}"
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)

        processed_images = []
        failed_pages = []

        with Progress(
            TextColumn("[bold green]{task.description}"),
            BarColumn(bar_width=40),
            TaskProgressColumn(),
        ) as progress:
            task = progress.add_task(
                "[green]Xử lý ảnh...",
                total=len(image_paths)
            )

            for idx, img_path in enumerate(image_paths):
                page_num = idx + 1
                try:
                    processed = self._load_image_safe(img_path, page_num)
                    if processed:
                        processed_images.append(processed)
                    else:
                        failed_pages.append(page_num)
                except Exception as e:
                    logger.error(f"❌ Lỗi trang {page_num}: {e}")
                    failed_pages.append(page_num)
                finally:
                    progress.advance(task)

        if not processed_images:
            logger.error("❌ Không có trang nào được xử lý thành công!")
            return None

        if failed_pages:
            logger.warning(f"⚠️  Bỏ qua các trang lỗi: {failed_pages}")

        return self._save_pdf(
            processed_images, output_path, doc_title, author
        )

    def _load_image_safe(
        self,
        img_path: Path,
        page_num: int,
    ) -> Optional[Image.Image]:
        """
        Load ảnh an toàn, tự động xử lý mọi format và mode.
        FIXED: Không dùng verify(), đọc toàn bộ data vào memory trước.
        """
        if not img_path.exists():
            logger.warning(
                f"⚠️  File không tồn tại trang {page_num}: {img_path}"
            )
            return None

        file_size = img_path.stat().st_size
        if file_size < 100:
            logger.warning(
                f"⚠️  File quá nhỏ trang {page_num}: {file_size} bytes"
            )
            return None

        try:
            # Đọc toàn bộ file vào memory để tránh file handle issues
            with open(img_path, 'rb') as f:
                img_data = f.read()

            # Load từ bytes buffer
            img = Image.open(io.BytesIO(img_data))
            
            # Load hoàn toàn vào memory (tránh lazy loading gây lỗi sau)
            img.load()
            
            # Fix EXIF rotation nếu có
            img = self._fix_rotation(img)
            
            # Convert về RGB (PDF chỉ hỗ trợ RGB)
            img = self._ensure_rgb(img)
            
            logger.debug(
                f"✅ Load OK trang {page_num}: "
                f"{img.width}x{img.height}, {img.mode}, "
                f"{file_size/1024:.1f}KB"
            )
            return img

        except Exception as e:
            logger.error(
                f"❌ Không thể load ảnh trang {page_num} "
                f"({img_path.name}): {e}"
            )
            return None

    @staticmethod
    def _ensure_rgb(img: Image.Image) -> Image.Image:
        """
        Đảm bảo ảnh ở chế độ RGB để tương thích với PDF.
        Xử lý: RGBA, P (palette), L (grayscale), LA, CMYK, etc.
        """
        if img.mode == 'RGB':
            return img
        
        if img.mode == 'RGBA':
            # Composite lên nền trắng
            background = Image.new('RGB', img.size, (255, 255, 255))
            background.paste(img, mask=img.split()[3])
            return background
        
        if img.mode == 'LA':
            background = Image.new('RGB', img.size, (255, 255, 255))
            background.paste(img.convert('RGBA'), mask=img.split()[1])
            return background
        
        if img.mode == 'P':
            # Palette mode — convert qua RGBA trước để giữ transparency
            converted = img.convert('RGBA')
            background = Image.new('RGB', img.size, (255, 255, 255))
            background.paste(converted, mask=converted.split()[3])
            return background
        
        if img.mode == 'CMYK':
            return img.convert('RGB')
        
        # Tất cả mode còn lại (L, I, F, etc.)
        return img.convert('RGB')

    @staticmethod
    def _fix_rotation(img: Image.Image) -> Image.Image:
        """Sửa rotation từ EXIF data."""
        try:
            exif = img._getexif()
            if exif:
                orientation = exif.get(274)
                rotation_map = {
                    3: Image.ROTATE_180,
                    6: Image.ROTATE_270,
                    8: Image.ROTATE_90,
                }
                if orientation in rotation_map:
                    img = img.transpose(rotation_map[orientation])
        except (AttributeError, Exception):
            pass
        return img

    def _save_pdf(
        self,
        images: list[Image.Image],
        output_path: Path,
        doc_title: str,
        author: str,
    ) -> Optional[Path]:
        """Lưu danh sách ảnh thành file PDF."""
        try:
            first = images[0]
            rest = images[1:]

            first.save(
                str(output_path),
                format="PDF",
                save_all=True,
                append_images=rest,
                resolution=self.config.PDF_DPI,
                title=doc_title,
                author=author,
            )

            # Đóng tất cả images
            for img in images:
                try:
                    img.close()
                except Exception:
                    pass

            if output_path.exists():
                size_mb = output_path.stat().st_size / (1024 * 1024)
                logger.info(
                    f"✅ PDF tạo thành công!\n"
                    f"   📁 {output_path}\n"
                    f"   📊 {size_mb:.2f} MB | {len(images)} trang"
                )
                return output_path

        except Exception as e:
            logger.error(f"❌ Lỗi save PDF: {e}", exc_info=True)
            return None