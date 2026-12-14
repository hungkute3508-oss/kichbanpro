# -*- coding: utf-8 -*-
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

# Đảm bảo in tiếng Việt chuẩn
if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

def main():
    base_dir = Path(__file__).resolve().parent
    build_dir = base_dir / "build"
    dist_dir = base_dir / "dist"
    app_name = "AI_Video_Transcriber"
    target_dist = dist_dir / app_name

    print("==================================================")
    print("   BẮT ĐẦU ĐÓNG GÓI PORTABLE PACKAGE HOÀN CHỈNH   ")
    print("==================================================")

    # 1. Dọn dẹp thư mục build & dist cũ
    print("\n1. Dọn dẹp bản build cũ...")
    if build_dir.exists():
        shutil.rmtree(build_dir, ignore_errors=True)
    if target_dist.exists():
        shutil.rmtree(target_dist, ignore_errors=True)

    # 2. Chạy PyInstaller (Bản siêu nhẹ: Đã loại bỏ hoàn toàn OpenCV & RapidOCR)
    print("\n2. Đang biên dịch ứng dụng siêu nhẹ bằng PyInstaller (PyQt6 + Playwright + Gemini)...")
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--name", app_name,
        "--onedir",
        "--windowed",
        "--clean",
        "--noconfirm",
        "--collect-all", "playwright",
        "--collect-all", "PyQt6",
        "--collect-all", "google.genai",
        "--hidden-import", "colorama",
        str(base_dir / "main.py"),
    ]

    print("Lệnh thực thi:", " ".join(cmd))
    res = subprocess.run(cmd, cwd=str(base_dir))
    if res.returncode != 0:
        print("✘ Lỗi: Quá trình PyInstaller thất bại!")
        sys.exit(res.returncode)

    if not target_dist.exists():
        print(f"✘ Lỗi: Không tìm thấy thư mục đầu ra {target_dist}")
        sys.exit(1)

    print(f"✔ Biên dịch PyInstaller thành công vào: {target_dist}")

    # 3. Tích hợp FFmpeg và FFprobe vào gói ứng dụng (đặt gọn trong thư mục _internal)
    print("\n3. Đang tích hợp FFmpeg & FFprobe portable vào thư mục _internal...")
    ffmpeg_source = r"C:\Users\Hung\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg.Essentials_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.1.1-essentials_build\bin"
    ff_bin = Path(ffmpeg_source)
    internal_dir = target_dist / "_internal"
    internal_dir.mkdir(parents=True, exist_ok=True)

    for bname in ["ffmpeg.exe", "ffprobe.exe"]:
        src_file = ff_bin / bname
        if not src_file.exists():
            found = shutil.which(bname.replace(".exe", ""))
            if found:
                src_file = Path(found)

        if src_file.exists():
            print(f"-> Sao chép {bname} vào _internal ({src_file.stat().st_size // (1024*1024)} MB)...")
            shutil.copy2(str(src_file), str(internal_dir / bname))
        else:
            print(f"⚠ Cảnh báo: Không tìm thấy {bname}!")

    # 4. Sao chép và làm sạch tệp cấu hình
    print("\n4. Chuẩn bị tệp cấu hình và script hỗ trợ...")
    src_cfg = base_dir / "config.json"
    if src_cfg.exists():
        try:
            with open(src_cfg, "r", encoding="utf-8") as f:
                cfg_data = json.load(f)
            # Xóa đường dẫn cứng máy hiện tại để người dùng máy khác không bị lỗi thư mục
            cfg_data["output_dir"] = ""
            with open(target_dist / "config.json", "w", encoding="utf-8") as f:
                json.dump(cfg_data, f, ensure_ascii=False, indent=2)
            print("-> Đã sao chép và chuẩn hóa: config.json (output_dir mặc định theo video)")
        except Exception as e:
            print(f"⚠ Lỗi sao chép config.json: {e}")
            shutil.copy2(str(src_cfg), str(target_dist / "config.json"))

    src_bat = base_dir / "start_chrome_debug.bat"
    if src_bat.exists():
        shutil.copy2(str(src_bat), str(target_dist / "start_chrome_debug.bat"))
        print("-> Đã sao chép: start_chrome_debug.bat")

    # 5. Tạo tệp Hướng dẫn sử dụng chi tiết
    readme_content = """================================================================================
🎬 AI VIDEO TRANSCRIBER & SUBTITLE AUTO-RENAMER (PORTABLE PACKAGE)
================================================================================

I. YÊU CẦU HỆ THỐNG:
   - Hệ điều hành: Windows 10 hoặc Windows 11 (64-bit).
   - Đã cài đặt trình duyệt Google Chrome (nếu dùng chế độ Chrome Remote Debug).
   - KHÔNG cần cài đặt Python, FFmpeg hay bất kỳ thư viện ngoài nào (Đã tích hợp trọn gói).

II. CÁCH KHỞI CHẠY CHƯƠNG TRÌNH:
   - Nhấp đúp vào file `AI_Video_Transcriber.exe` để mở giao diện chương trình.
   - Giao diện đồ họa (GUI) trực quan sẽ xuất hiện ngay lập tức.

III. CÁC TÍNH NĂNG MỚI ĐƯỢC TỐI ƯU SẴN:
   1. Đẩy cả Video Preview lên Gemini:
      - Tự động nén video sang bản AI Preview siêu nhẹ (480p, ~8-15MB), upload siêu tốc chỉ 1-2 giây.
      - Gemini nhìn rõ toàn bộ hình ảnh, diễn biến thao tác (mở hộp, test tính năng...) và đọc chữ trên màn hình.
      - Kịch bản phụ đề SRT khớp 100% với từng giây của video, câu văn chuẩn nhịp nói 2.5 - 3 từ/giây.
   2. Bộ 3 tiêu chí tự động lọc & xóa video khỏi thư mục tổng:
      - Tự động xóa video KHÔNG PHẢI nội dung review, giới thiệu, hướng dẫn, trải nghiệm sản phẩm hoặc mẹo vặt.
      - Tự động xóa video CÓ DÍNH WATERMARK, ID Douyin/TikTok, logo kênh của tác giả.
      - Khi bật bộ lọc, AI kiểm tra clip chuyển động 20 giây đầu trích từ video gốc (không dùng thumbnail), chú ý chữ xuất hiện từ giây 5–20; chỉ chuyển vào Thùng rác khi xác nhận rõ tiêu đề/banner hoặc chú thích ngoại ngữ nổi bật. Nếu không chắc chắn thì giữ video; phụ đề lời thoại nhỏ ở đáy màn hình vẫn hợp lệ.
      (Chấp nhận cả video có khuôn mặt người xuất hiện lẫn video chỉ quay bàn tay thao tác).
   3. Văn phong Reviewer TikTok / Shopee Video thuần Việt:
      - Xóa sạch mùi dịch thô cứng, dịch máy móc hoặc từ ngữ Hán Việt gượng gạo.
   4. Tự động dùng tab "Nhiệm vụ" (Tasks) trên Gemini Web & Kiểm tra sửa lỗi SRT:
      - Tự động chuyển sang tab "Nhiệm vụ" thay vì "Cuộc trò chuyện" sau mỗi lần làm mới phiên.
      - Tự động rà soát & có nút "Kiểm Tra & Sửa Lỗi SRT" để đảm bảo 100% file phụ đề chuẩn định dạng SubRip.
   5. Tự động tạo bộ file hỗ trợ đăng bài (khi bật "Tạo file metadata"):
      - `metadata.txt`: Mô tả + hashtag chuẩn SEO.
      - `Comment.txt`: Gồm 2 phần (Nội dung bình luận ghim bám sát kịch bản + mục Link sản phẩm để điền nhiều link).
      - `Thumbnail.txt`: Gợi ý 3-4 tiêu đề thumbnail tinh gọn (6-10 từ), bám sát kịch bản để đọc kịp trong 3-5 giây đầu.
      - `Sản phẩm.txt`: Gợi ý tên 1 hoặc nhiều sản phẩm trong video dưới dạng từ khóa dễ tìm trên Shopee / TikTok Shop.
      - `Subinfor.txt`: Nhận biết video có sub cứng hay không cùng vị trí, tọa độ % khung hình và kích thước ước lượng.

   6. Hỗ trợ đa kênh AI (Gemini, Muse AI, và Song Song x2 tốc độ):
      - Có thể chạy riêng Gemini, riêng Muse AI (https://muse.ai/), hoặc bật chế độ Song Song để 2 kênh tự động lấy video từ hàng đợi chung xử lý cùng lúc.

IV. HƯỚNG DẪN KẾT NỐI AI:
   ▶ Cách 1: Dùng Chrome Debug (Gemini / Muse AI / Song Song - KHÔNG CẦN API KEY):
      1. Bấm nút "Mở Chrome Debug (Port 9222)" trên giao diện tool (hoặc nhấp đúp file `start_chrome_debug.bat`).
      2. Đăng nhập sẵn https://gemini.google.com và/hoặc https://muse.ai/ trên trình duyệt Chrome vừa mở.
      3. Chọn chế độ mong muốn (Gemini / Muse AI / Song Song), thêm video rồi bấm "Bắt Đầu Xử Lý".
   
   ▶ Cách 2: Dùng Gemini API Key (Chạy ngầm tốc độ cao):
      1. Chọn chế độ "Dùng Gemini API Key".
      2. Nhập API Key Google Gemini của bạn và bấm "Lưu Key".
      3. Bấm "Bắt Đầu Xử Lý".

Chúc bạn sản xuất được nhiều video triệu view và chuyển đổi đơn hàng bùng nổ!
================================================================================
"""
    readme_path = target_dist / "HUONG_DAN_SU_DUNG.txt"
    with open(readme_path, "w", encoding="utf-8-sig") as f:
        f.write(readme_content)
    print("-> Đã tạo: HUONG_DAN_SU_DUNG.txt")

    # 6. Tạo file nén Portable ZIP để mang sang máy khác
    print("\n5. Đang nén toàn bộ thư mục thành tệp Portable ZIP (vui lòng đợi vài giây)...")
    zip_path = dist_dir / "AI_Video_Transcriber_Portable.zip"
    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(str(zip_path), "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(target_dist):
            for file in files:
                full_path = Path(root) / file
                rel_path = full_path.relative_to(dist_dir)
                zf.write(str(full_path), str(rel_path))

    zip_size_mb = zip_path.stat().st_size / (1024 * 1024)
    print(f"✔ Đã tạo file nén hoàn chỉnh: {zip_path.name} ({zip_size_mb:.1f} MB)")

    print("\n==================================================")
    print("🎉 ĐÓNG GÓI PORTABLE HOÀN TẤT!")
    print(f"📁 Thư mục ứng dụng đã giải nén: {target_dist}")
    print(f"📦 File ZIP để copy sang máy khác : {zip_path}")
    print("==================================================")

if __name__ == "__main__":
    main()
