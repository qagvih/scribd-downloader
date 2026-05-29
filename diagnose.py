# diagnose.py
"""
Script chẩn đoán: Kiểm tra các file ảnh đã tải để xác định vấn đề.
Chạy: python diagnose.py
"""

import os
from pathlib import Path

def diagnose_images(folder_path: str):
    """Kiểm tra magic bytes của từng file để xác định format thật."""
    
    # Magic bytes signatures
    SIGNATURES = {
        b'\xFF\xD8\xFF': 'JPEG',
        b'\x89PNG\r\n\x1a\n': 'PNG', 
        b'RIFF': 'WEBP (kiểm tra thêm)',
        b'GIF87a': 'GIF',
        b'GIF89a': 'GIF',
        b'\x00\x00\x00': 'AVIF/MP4 (có thể)',
        b'%PDF': 'PDF',
        b'<htm': 'HTML (Scribd block!)',
        b'<HTM': 'HTML (Scribd block!)',
        b'{"er': 'JSON Error Response',
        b'{"me': 'JSON Response',
    }
    
    folder = Path(folder_path)
    if not folder.exists():
        print(f"❌ Thư mục không tồn tại: {folder_path}")
        return
    
    files = sorted(folder.glob("*.jpg")) + \
            sorted(folder.glob("*.png")) + \
            sorted(folder.glob("*.webp"))
    
    if not files:
        print(f"❌ Không tìm thấy file ảnh trong: {folder_path}")
        return
    
    print(f"\n{'='*70}")
    print(f"📁 Thư mục: {folder_path}")
    print(f"📊 Tổng file: {len(files)}")
    print(f"{'='*70}\n")
    
    format_counts = {}
    problem_files = []
    
    for f in files:
        size = f.stat().st_size
        
        # Đọc 16 bytes đầu để kiểm tra magic bytes
        with open(f, 'rb') as fp:
            header = fp.read(16)
        
        detected = "UNKNOWN"
        for sig, name in SIGNATURES.items():
            if header[:len(sig)].upper() == sig.upper() or \
               header[:len(sig)] == sig:
                detected = name
                break
        
        # Kiểm tra WEBP cụ thể hơn
        if header[:4] == b'RIFF' and header[8:12] == b'WEBP':
            detected = 'WEBP'
        
        format_counts[detected] = format_counts.get(detected, 0) + 1
        
        status = "✅" if detected in ('JPEG', 'PNG', 'WEBP', 'GIF') else "❌"
        print(f"{status} {f.name:20s} | {size:8,d} bytes | Format thật: {detected}")
        print(f"   Header hex: {header[:12].hex(' ')}")
        
        # In nội dung nếu là text (JSON/HTML)
        if detected in ('HTML (Scribd block!)', 'JSON Error Response', 
                        'JSON Response', 'UNKNOWN'):
            try:
                text_preview = header.decode('utf-8', errors='replace')
                print(f"   Nội dung: {text_preview[:80]}")
            except Exception:
                pass
            problem_files.append(f)
        
        print()
    
    print(f"\n{'='*70}")
    print("📊 Tổng kết:")
    for fmt, count in format_counts.items():
        print(f"   {fmt}: {count} file")
    
    if problem_files:
        print(f"\n⚠️  {len(problem_files)} file có vấn đề:")
        for f in problem_files:
            print(f"   - {f.name}")
    else:
        print("\n✅ Tất cả file đều hợp lệ!")
    
    return problem_files


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        target_folder = sys.argv[1]
    else:
        # Tự tìm thư mục output
        output_base = Path("output")
        subdirs = [d for d in output_base.iterdir() if d.is_dir()]
        
        if not subdirs:
            print("❌ Không tìm thấy thư mục output!")
            sys.exit(1)
        
        # Lấy thư mục mới nhất
        target_folder = str(max(subdirs, key=lambda x: x.stat().st_mtime))
        print(f"🔍 Tự động chọn thư mục: {target_folder}")
    
    diagnose_images(target_folder)