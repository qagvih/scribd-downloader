# repair_images.py
"""
Script sửa chữa các file ảnh đã tải về mà bị lỗi format.
Dùng khi: đã tải xong ảnh nhưng PDF converter báo lỗi.

Chạy: python repair_images.py "output/Tên_Tài_Liệu"
"""

import sys
import io
from pathlib import Path
from PIL import Image


def repair_image_folder(folder_path: str) -> None:
    """
    Quét và sửa chữa tất cả file ảnh trong thư mục.
    - Phát hiện WebP/AVIF bị đổi tên thành .jpg
    - Convert về JPEG thật sự
    - Xóa các file không phải ảnh (HTML/JSON error)
    """
    folder = Path(folder_path)
    
    if not folder.exists():
        print(f"❌ Thư mục không tồn tại: {folder_path}")
        sys.exit(1)
    
    files = sorted(
        list(folder.glob("*.jpg")) + 
        list(folder.glob("*.png")) + 
        list(folder.glob("*.webp"))
    )
    
    print(f"\n🔧 Sửa chữa {len(files)} file trong: {folder_path}\n")
    
    fixed = 0
    deleted = 0
    ok = 0
    
    for f in files:
        print(f"  Kiểm tra: {f.name} ({f.stat().st_size:,} bytes)... ", end="")
        
        try:
            # Đọc và thử load bằng Pillow
            with open(f, 'rb') as fp:
                data = fp.read()
            
            img = Image.open(io.BytesIO(data))
            img.load()
            
            original_mode = img.mode
            original_format = img.format
            
            # Convert về RGB nếu cần
            if img.mode == 'RGBA':
                bg = Image.new('RGB', img.size, (255, 255, 255))
                bg.paste(img, mask=img.split()[3])
                img = bg
            elif img.mode not in ('RGB',):
                img = img.convert('RGB')
            
            # Re-save dưới dạng JPEG chuẩn
            output_path = f.with_suffix('.jpg')
            img.save(str(output_path), 'JPEG', quality=95, optimize=True)
            
            # Xóa file gốc nếu đã đổi tên
            if output_path != f:
                f.unlink()
            
            print(f"✅ OK ({original_format}, {original_mode} → RGB JPEG)")
            fixed += 1
            
        except Exception as e:
            # Không phải ảnh hợp lệ
            print(f"❌ Lỗi: {e}")
            
            # Đọc header để chẩn đoán
            try:
                with open(f, 'rb') as fp:
                    header = fp.read(50)
                text = header.decode('utf-8', errors='replace')
                print(f"     Header: {text[:80]!r}")
            except Exception:
                pass
            
            # Xóa file không hợp lệ
            try:
                f.unlink()
                print(f"     🗑️  Đã xóa file không hợp lệ: {f.name}")
                deleted += 1
            except Exception as del_e:
                print(f"     ⚠️  Không thể xóa: {del_e}")
    
    print(f"\n{'='*50}")
    print(f"📊 Kết quả:")
    print(f"   ✅ Đã sửa/OK: {fixed} file")
    print(f"   🗑️  Đã xóa (không hợp lệ): {deleted} file")
    print(f"\n💡 Bây giờ bạn có thể chạy lại PDF converter!")
    
    # Tự động tạo PDF nếu còn đủ ảnh
    valid_files = sorted(folder.glob("*.jpg"))
    if valid_files:
        print(f"\n🚀 Tạo PDF từ {len(valid_files)} ảnh còn lại...")
        create_pdf_from_folder(folder, valid_files)


def create_pdf_from_folder(
    folder: Path, 
    image_files: list[Path]
) -> None:
    """Tạo PDF từ danh sách ảnh trong thư mục."""
    output_pdf = folder.parent / f"{folder.name}_repaired.pdf"
    
    images = []
    for f in image_files:
        try:
            with open(f, 'rb') as fp:
                data = fp.read()
            img = Image.open(io.BytesIO(data))
            img.load()
            if img.mode != 'RGB':
                img = img.convert('RGB')
            images.append(img)
        except Exception as e:
            print(f"  ⚠️  Bỏ qua {f.name}: {e}")
    
    if not images:
        print("❌ Không có ảnh nào để tạo PDF!")
        return
    
    try:
        images[0].save(
            str(output_pdf),
            format="PDF",
            save_all=True,
            append_images=images[1:],
            resolution=150,
        )
        size_mb = output_pdf.stat().st_size / (1024 * 1024)
        print(f"✅ PDF tạo thành công: {output_pdf} ({size_mb:.2f} MB)")
    except Exception as e:
        print(f"❌ Lỗi tạo PDF: {e}")
    finally:
        for img in images:
            try:
                img.close()
            except Exception:
                pass


if __name__ == "__main__":
    if len(sys.argv) < 2:
        # Tự tìm thư mục output mới nhất
        output_base = Path("output")
        subdirs = [d for d in output_base.iterdir() if d.is_dir()]
        
        if not subdirs:
            print("❌ Không tìm thấy thư mục output!")
            print("Cách dùng: python repair_images.py <đường_dẫn_thư_mục>")
            sys.exit(1)
        
        latest = max(subdirs, key=lambda x: x.stat().st_mtime)
        print(f"🔍 Tự động chọn thư mục mới nhất: {latest}")
        repair_image_folder(str(latest))
    else:
        repair_image_folder(sys.argv[1])