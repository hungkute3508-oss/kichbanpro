import json
import os
import re
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Callable, Optional, Tuple

from playwright.sync_api import Page, sync_playwright

from core import DEFAULT_PROMPT, GeminiQuotaLimitError, parse_gemini_response


def is_port_open(port: int = 9222) -> bool:
    """Kiểm tra xem cổng remote debugging của Chrome có đang mở không."""
    try:
        req = urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1.5)
        return req.getcode() == 200
    except Exception:
        return False


def get_chrome_executable() -> Optional[str]:
    """Tìm đường dẫn chrome.exe trên máy tính Windows."""
    possible_paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    for p in possible_paths:
        if os.path.exists(p):
            return p
    return None


def launch_chrome_with_debug(port: int = 9222, log_cb: Optional[Callable[[str], None]] = None) -> bool:
    """Tự động khởi động Chrome ở chế độ Remote Debugging."""
    if is_port_open(port):
        if log_cb:
            log_cb(f"Chrome Debugging (Port {port}) đã sẵn sàng.")
        return True

    chrome_path = get_chrome_executable()
    if not chrome_path:
        if log_cb:
            log_cb("Không tìm thấy Chrome trên máy tính.")
        return False

    profile_name = "DebugProfile" if port == 9222 else f"DebugProfile_{port}"
    profile_dir = Path(os.path.expandvars(rf"%LOCALAPPDATA%\Google\Chrome\{profile_name}"))
    profile_dir.mkdir(parents=True, exist_ok=True)

    if log_cb:
        log_cb(f"Đang khởi động Chrome Debug tại cổng {port}...")

    cmd = [
        chrome_path,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={str(profile_dir)}",
        "https://gemini.google.com/app",
    ]
    subprocess.Popen(cmd)

    # Đợi cổng mở
    for _ in range(15):
        time.sleep(1)
        if is_port_open(port):
            if log_cb:
                log_cb("Khởi động Chrome Debug thành công!")
            return True

    return False


def get_gemini_base_url(current_url: str = "") -> str:
    """
    Giữ nguyên chỉ số tài khoản Google (/u/0/, /u/1/, /u/2/...) khi reload hoặc tạo chat mới,
    tránh bị Google tự đá về tài khoản mặc định (/u/0/) khi người dùng đổi tài khoản khác.
    """
    if current_url:
        m = re.search(r"gemini\.google\.com/u/(\d+)", current_url, re.IGNORECASE)
        if m:
            return f"https://gemini.google.com/u/{m.group(1)}/app"
    return "https://gemini.google.com/app"


def _pick_active_gemini_page(context) -> Optional[Page]:
    """
    Tìm tất cả tab Gemini đang mở và ưu tiên đúng tab người dùng đang chọn / hiển thị
    (hoặc tab mở sau cùng nếu Chrome đang thu nhỏ) để hỗ trợ đổi tài khoản (/u/1, /u/2...).
    """
    gemini_pages = []
    for page in list(context.pages):
        try:
            if page.is_closed():
                continue
            url = (page.url or "").lower()
            if "gemini.google.com" in url:
                gemini_pages.append(page)
        except Exception:
            continue

    if not gemini_pages:
        return None
    if len(gemini_pages) == 1:
        return gemini_pages[0]

    # Ưu tiên tab đang hiển thị (visible) mà người dùng đang xem
    for page in reversed(gemini_pages):
        try:
            if page.evaluate("() => document.visibilityState === 'visible'"):
                return page
        except Exception:
            continue

    # Nếu Chrome đang thu nhỏ, ưu tiên tab Gemini mới mở nhất (cuối cùng)
    return gemini_pages[-1]


def find_or_create_gemini_page(
    context,
    log_cb: Optional[Callable[[str], None]] = None,
    force_new: bool = False,
) -> Page:
    """
    Tìm tab Gemini đang mở (ưu tiên đúng tab/tài khoản Google người dùng đang chọn)
    hoặc mở tab mới giữ nguyên tài khoản (/u/N/app) khi cần giải phóng RAM.
    QUAN TRỌNG: Mở tab mới TRƯỚC rồi mới đóng tab cũ (nếu có),
    tuyệt đối không đóng hết tab trước vì Chrome trên Windows sẽ tự tắt khi hết tab!
    """
    active_page = _pick_active_gemini_page(context)
    target_base_url = get_gemini_base_url(active_page.url if active_page else "")

    if not force_new and active_page is not None:
        try:
            url = active_page.url
            acc_match = re.search(r"/u/(\d+)", url, re.IGNORECASE)
            acc_label = f" (Tài khoản /u/{acc_match.group(1)})" if acc_match else ""
            if log_cb:
                log_cb(f"Đã tìm thấy tab Gemini đang chọn{acc_label}: {active_page.title() or url}")
            active_page.bring_to_front()
            return active_page
        except Exception:
            pass

    # Cần mở tab mới (giữ nguyên đúng tài khoản Google /u/N/app nếu đang dùng tài khoản phụ)
    if log_cb:
        if force_new:
            log_cb(f"Đang giải phóng bộ nhớ RAM tab Chrome cũ và mở tab Gemini mới ({target_base_url})...")
        else:
            log_cb(f"Đang mở phiên làm việc mới tại {target_base_url}...")

    # Luôn mở new_page TRƯỚC để Chrome không bao giờ rơi vào trạng thái 0 tab
    new_page = context.new_page()
    try:
        new_page.goto(target_base_url, wait_until="domcontentloaded", timeout=25000)
    except Exception:
        pass

    # Nếu force_new thì BÂY GIỜ mới đóng an toàn các tab Gemini cũ khác (giữ nguyên tab khác nếu có)
    if force_new:
        for p in list(context.pages):
            if p != new_page:
                try:
                    if not p.is_closed() and "gemini.google.com" in (p.url or "").lower():
                        p.close()
                except Exception:
                    pass

    return new_page


QUOTA_LIMIT_KEYWORDS = [
    "đã đạt đến hạn mức",
    "đạt đến hạn mức sử dụng",
    "hạn mức sử dụng hiện tại",
    "hết hạn mức",
    "vượt quá hạn mức",
    "đặt lại lúc",
    "hết lượt sử dụng",
    "limit reached",
    "reached your current usage limit",
    "reached your limit",
    "usage limit",
    "quota exceeded",
    "resets at",
]


def _clean_quota_banner_text(raw_text: str) -> str:
    """Làm gọn nội dung thông báo hạn mức (loại bỏ chữ trên nút bấm phụ)."""
    ignore_lines = {
        "xem mức sử dụng", "nâng cấp", "view usage", "upgrade",
        "cuộc trò chuyện", "nhiệm vụ", "hydrogen", "tasks", "chat",
    }
    lines = []
    seen = set()
    for line in raw_text.splitlines():
        s = line.strip()
        if not s:
            continue
        low = s.lower()
        if low in ignore_lines:
            continue
        if low not in seen:
            seen.add(low)
            lines.append(s)
    return " — ".join(lines[:3]) if lines else raw_text.strip()[:200]


def check_gemini_quota_limit(page: Page) -> Optional[str]:
    """
    Kiểm tra xem tài khoản Google Gemini hiện tại có đang bị giới hạn hạn mức (Limit / Quota) không.
    Nhận diện cả banner `<gemini-quota-banner>`, thanh cảnh báo trong `.input-area-container` và toast.
    Trả về chuỗi mô tả chi tiết nếu bị limit, hoặc None nếu bình thường.
    """
    # 1. Kiểm tra trực tiếp các thẻ banner quota chính thức của Gemini Web
    quota_banner_selectors = [
        'gemini-quota-banner',
        'gem-banner[data-test-id*="quota" i]',
        '[data-test-id="gemini-quota-banner-lm"]',
        '[data-test-id*="quota-banner" i]',
        '[data-test-id*="limit-banner" i]',
    ]
    for sel in quota_banner_selectors:
        try:
            loc = page.locator(sel)
            for i in range(loc.count()):
                el = loc.nth(i)
                if el.is_visible():
                    txt = (el.inner_text() or "").strip()
                    if txt:
                        return _clean_quota_banner_text(txt)
                    return "Tài khoản Google Gemini đã đạt đến hạn mức sử dụng hiện tại."
        except Exception:
            pass

    # 2. Kiểm tra vùng khung nhập liệu, banner chung hoặc toast cảnh báo hạn mức
    area_selectors = [
        '.input-area-container',
        'gem-banner',
        'div[role="alert"]',
        'mat-snack-bar-container',
        'snack-bar-container',
    ]
    for sel in area_selectors:
        try:
            loc = page.locator(sel)
            for i in range(loc.count()):
                el = loc.nth(i)
                if el.is_visible():
                    txt = (el.inner_text() or "").strip()
                    low = txt.lower()
                    if any(k in low for k in QUOTA_LIMIT_KEYWORDS):
                        return _clean_quota_banner_text(txt)
        except Exception:
            pass

    return None


def ensure_not_quota_limited(
    page: Page,
    log_cb: Optional[Callable[[str], None]] = None,
):
    """Kiểm tra và lập tức ném GeminiQuotaLimitError nếu tài khoản đã đạt hạn mức."""
    limit_msg = check_gemini_quota_limit(page)
    if limit_msg:
        if log_cb:
            log_cb(f"🛑 PHÁT HIỆN GEMINI ĐẠT HẠN MỨC (LIMIT): {limit_msg}")
        raise GeminiQuotaLimitError(limit_msg)


def check_gemini_error_toasts(page: Page) -> Optional[str]:
    """Kiểm tra xem Gemini có đang hiển thị thông báo lỗi, giới hạn hoặc sự cố không."""
    error_selectors = [
        'div[role="alert"]',
        'mat-snack-bar-container',
        'snack-bar-container',
        '.error-message',
        '.toast',
        '[data-test-id="error-message"]',
    ]
    for sel in error_selectors:
        try:
            loc = page.locator(sel)
            cnt = loc.count()
            for i in range(cnt):
                el = loc.nth(i)
                if el.is_visible():
                    txt = el.inner_text().strip()
                    if txt and any(k in txt.lower() for k in [
                        "lỗi", "error", "sự cố", "thử lại", "giới hạn", "quá nhiều",
                        "không thể", "failed", "limit", "quota", "try again"
                    ]):
                        return txt
        except Exception:
            pass
    return None


def prepare_fresh_gemini_chat(
    page: Page,
    log_cb: Optional[Callable[[str], None]] = None,
    force_reload: bool = False,
    is_cancelled: Optional[Callable[[], bool]] = None,
):
    """
    Đảm bảo tab Gemini luôn ở một phiên chat MỚI (New Chat):
    - DỌN DẸP TRIỆT ĐỂ: Xóa sạch toàn bộ video/file đính kèm còn sót lại từ lần trước (chống dồn nhiều video vào 1 prompt).
    - Làm mới phiên chat, đảm bảo ô nhập trống 100%.
    """
    if is_cancelled and is_cancelled():
        raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

    if log_cb:
        log_cb("Đang làm mới phiên chat Gemini & dọn dẹp file cũ...")

    # 1. Đóng mọi lightbox / dialog / menu đang mở
    try:
        back_btns = page.locator('button[aria-label*="Quay lại" i], button[aria-label*="Back" i], button[aria-label*="Đóng" i], button[aria-label*="Close" i]')
        for i in range(back_btns.count()):
            b = back_btns.nth(i)
            if b.is_visible():
                b.click()
                time.sleep(0.2)
    except Exception:
        pass
    try:
        page.keyboard.press("Escape")
        time.sleep(0.2)
    except Exception:
        pass

    # 2. Xóa sạch mọi thẻ file attachment card cũ nếu có
    has_chips = False
    try:
        if page.locator('uploader-file-preview').count() > 0:
            has_chips = True
            page.evaluate('''() => {
                document.querySelectorAll(
                    'uploader-file-preview button, ' +
                    'gem-media-attachment button, ' +
                    'button[aria-label*="đóng" i], ' +
                    'button[aria-label*="tệp đính kèm" i], ' +
                    'button[aria-label*="close" i], ' +
                    'button[aria-label*="remove" i], ' +
                    'button[aria-label*="delete" i]'
                ).forEach(b => b.click());
            }''')
            time.sleep(0.3)
    except Exception:
        pass

    # 3. Kiểm tra xem có cần chuyển sang phiên chat mới không
    current_url = ""
    try:
        current_url = page.url.lower()
    except Exception:
        pass

    has_history = False
    try:
        resp_count = page.locator('model-response, message-content, [data-test-id="model-response"]').count()
        if resp_count > 0:
            has_history = True
    except Exception:
        pass

    # Nếu vẫn còn chip sau khi bấm đóng, hoặc có lịch sử chat, hoặc force_reload
    remaining_chips = False
    try:
        if page.locator('uploader-file-preview').count() > 0:
            remaining_chips = True
    except Exception:
        pass

    need_reload = force_reload or has_history or remaining_chips or ("/app/" in current_url)

    if need_reload:
        try:
            base_url = get_gemini_base_url(current_url)
            page.goto(base_url, wait_until="domcontentloaded", timeout=20000)
            time.sleep(1)
        except Exception:
            pass
    else:
        # Thử bấm nút New Chat nếu không reload
        new_chat_selectors = [
            'a[aria-label*="Cuộc trò chuyện mới" i]',
            'button[aria-label*="Cuộc trò chuyện mới" i]',
            'a[aria-label*="Trò chuyện mới" i]',
            'button[aria-label*="Trò chuyện mới" i]',
            'a[aria-label*="New chat" i]',
            'button[aria-label*="New chat" i]',
            'button:has(mat-icon:has-text("add"))',
        ]
        for sel in new_chat_selectors:
            try:
                loc = page.locator(sel)
                for i in range(loc.count()):
                    btn = loc.nth(i)
                    if btn.is_visible():
                        btn.click()
                        time.sleep(0.5)
                        break
            except Exception:
                pass

    # 4. Đảm bảo dọn sạch chips lần cuối sau khi trang sẵn sàng
    try:
        if page.locator('uploader-file-preview').count() > 0:
            page.evaluate('''() => {
                document.querySelectorAll('uploader-file-preview button, gem-media-attachment button').forEach(b => b.click());
            }''')
            time.sleep(0.2)
    except Exception:
        pass

    # 5. Đợi ô nhập chat sẵn sàng (tối đa 10s)
    input_selectors = [
        'rich-textarea div[contenteditable="true"]',
        'div.ql-editor[contenteditable="true"]',
        'div[contenteditable="true"]',
        'textarea',
    ]

    input_ready = False
    for _ in range(20):
        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")
        for sel in input_selectors:
            try:
                loc = page.locator(sel).first
                if loc.is_visible():
                    input_ready = True
                    break
            except Exception:
                pass
        if input_ready:
            break
        time.sleep(0.5)

    # 6. Chuyển sang tab 'Nhiệm vụ' (Tasks) thay vì tab 'Cuộc trò chuyện' mặc định
    select_gemini_tasks_tab(page, log_cb=log_cb, is_cancelled=is_cancelled)

    # 7. Kiểm tra ngay xem tài khoản đã bị giới hạn hạn mức (Limit) chưa
    ensure_not_quota_limited(page, log_cb=log_cb)


def select_gemini_tasks_tab(
    page: Page,
    log_cb: Optional[Callable[[str], None]] = None,
    timeout_sec: float = 8.0,
    is_cancelled: Optional[Callable[[], bool]] = None,
) -> bool:
    """
    Tự động chuyển sang tab 'Nhiệm vụ' (Tasks / Spark) thay vì tab 'Cuộc trò chuyện' mặc định trên Gemini Web.
    Trả về True nếu đang ở hoặc đã chuyển sang tab 'Nhiệm vụ' thành công, False nếu giao diện không có tab này.
    """
    start_time = time.time()

    task_seg_selectors = [
        'chat-spark-toggle gem-segmented-button[data-value="40"]',
        'gem-segmented-button[data-value="40"]',
        'chat-spark-toggle gem-segmented-button:has-text("Nhiệm vụ")',
        'gem-segmented-button:has-text("Nhiệm vụ")',
        'chat-spark-toggle gem-segmented-button:has-text("Tasks")',
        'gem-segmented-button:has-text("Tasks")',
    ]
    task_btn_fallback_selectors = [
        'chat-spark-toggle button[jslog^="370080"]',
        'button.gem-segmented-button-action:has-text("Nhiệm vụ")',
        'button.gem-segmented-button-action:has-text("Tasks")',
    ]

    while time.time() - start_time < timeout_sec:
        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

        for sel in task_seg_selectors:
            try:
                seg = page.locator(sel).first
                if seg.count() > 0 and seg.is_visible():
                    cls = seg.get_attribute("class") or ""
                    if "gem-segmented-button-selected" in cls:
                        if log_cb:
                            log_cb("✔ Đang ở tab Nhiệm vụ (Tasks) của Gemini.")
                        return True

                    btn = seg.locator("button").first
                    if btn.count() > 0 and btn.is_visible():
                        btn.click()
                    else:
                        seg.click()

                    wait_sel = time.time()
                    while time.time() - wait_sel < 3.0:
                        cls_now = seg.get_attribute("class") or ""
                        if "gem-segmented-button-selected" in cls_now:
                            break
                        time.sleep(0.2)

                    if log_cb:
                        log_cb("✔ Đã chuyển sang tab Nhiệm vụ (Tasks) thay cho Cuộc trò chuyện!")
                    return True
            except Exception:
                pass

        for sel in task_btn_fallback_selectors:
            try:
                btn = page.locator(sel).first
                if btn.count() > 0 and btn.is_visible():
                    btn.click()
                    time.sleep(0.6)
                    if log_cb:
                        log_cb("✔ Đã chuyển sang tab Nhiệm vụ (Tasks) trên Gemini!")
                    return True
            except Exception:
                pass

        time.sleep(0.3)

    if log_cb:
        log_cb("ℹ️ Không thấy nút chuyển tab 'Nhiệm vụ' trên giao diện hiện tại, tiếp tục dùng chế độ mặc định.")
    return False


def upload_media_to_gemini(
    page: Page,
    media_path: str,
    log_cb: Optional[Callable[[str], None]] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
):
    """
    Tải file video hoặc âm thanh lên giao diện web Gemini một cách chính xác, dứt khoát và ổn định.
    QUAN TRỌNG: Gán file ĐÚNG 1 LẦN DUY NHẤT với timeout 30s (không bao giờ đặt timeout 8s gây nghẽn video nặng).
    """
    if is_cancelled and is_cancelled():
        raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

    abs_media = str(Path(media_path).resolve())
    if not os.path.exists(abs_media):
        raise FileNotFoundError(f"Không tìm thấy file media: {abs_media}")

    ext = Path(abs_media).suffix.lower()
    is_video = ext in [".mp4", ".mov", ".webm", ".avi", ".mkv"]
    media_type = "video" if is_video else "âm thanh"

    if log_cb:
        log_cb(f"Đang đính kèm file {media_type} ({Path(abs_media).name}) vào khung chat Gemini...")

    # 1. Đảm bảo dọn sạch mọi file cũ còn sót lại trước khi đính kèm file mới
    try:
        if page.locator('uploader-file-preview').count() > 0:
            page.evaluate('''() => {
                document.querySelectorAll(
                    'uploader-file-preview button, ' +
                    'gem-media-attachment button, ' +
                    'button[aria-label*="đóng" i], ' +
                    'button[aria-label*="close" i], ' +
                    'button[aria-label*="tệp đính kèm" i]'
                ).forEach(b => b.click());
            }''')
            time.sleep(0.4)
            # Nếu vẫn còn chip sau khi bấm nút đóng, reload thẳng trang (giữ nguyên đúng tài khoản /u/N)
            if page.locator('uploader-file-preview').count() > 0:
                base_url = get_gemini_base_url(page.url)
                page.goto(base_url, wait_until="domcontentloaded", timeout=20000)
                time.sleep(1)
                select_gemini_tasks_tab(page, log_cb=log_cb, is_cancelled=is_cancelled)
    except Exception:
        pass

    # 2. Đóng mọi lightbox / dialog nếu có
    try:
        back_btns = page.locator('button[aria-label*="Quay lại" i], button[aria-label*="Back" i], button[aria-label*="Đóng" i], button[aria-label*="Close" i]')
        for i in range(back_btns.count()):
            b = back_btns.nth(i)
            if b.is_visible():
                b.click()
                time.sleep(0.2)
    except Exception:
        pass

    # Đảm bảo đang ở đúng tab 'Nhiệm vụ' trước khi đính kèm file
    select_gemini_tasks_tab(page, log_cb=None, timeout_sec=2.0, is_cancelled=is_cancelled)

    # Kiểm tra ngay nếu tài khoản đã đạt hạn mức -> dừng lập tức (không đợi timeout 30s)
    ensure_not_quota_limited(page, log_cb=log_cb)

    # 3. Kích hoạt thẻ input[type="file"] vào DOM nếu chưa có
    plus_selectors = [
        'button[aria-label="Nội dung tải lên và công cụ"]',
        'button[aria-label*="Nội dung tải lên" i]',
        'button[aria-label*="Upload and tools" i]',
        'button[aria-label*="Upload files" i]',
        'button[aria-label*="Đính kèm tệp" i]',
        'button[data-test-id="upload-button"]',
    ]

    has_input = False
    try:
        if page.locator('input[type="file"]').count() > 0:
            has_input = True
    except Exception:
        pass

    if not has_input:
        for sel in plus_selectors:
            try:
                btn = page.locator(sel).first
                if btn.is_visible():
                    al = (btn.get_attribute('aria-label') or '').lower()
                    if 'hộp đèn' not in al and 'lightbox' not in al and 'preview' not in al:
                        btn.click()
                        time.sleep(0.5)
                        break
            except Exception:
                pass
        try:
            page.wait_for_selector('input[type="file"]', state="attached", timeout=8000)
            time.sleep(0.3)
        except Exception:
            pass

    # 4. Gán file ĐÚNG 1 LẦN DUY NHẤT với timeout 30s và cơ chế fallback vững chắc
    file_sel = 'input[type="file"][accept*="video"]' if is_video else 'input[type="file"]'
    target_inp = None
    try:
        if is_video and page.locator('input[type="file"][accept*="video"]').count() > 0:
            target_inp = page.locator('input[type="file"][accept*="video"]').first
        elif page.locator('input[type="file"]').count() > 0:
            target_inp = page.locator('input[type="file"]').first
    except Exception:
        pass

    if not target_inp or target_inp.count() == 0:
        # Nếu chưa thấy thẻ input, thử bấm nút cộng một lần nữa
        for sel in plus_selectors:
            try:
                btn = page.locator(sel).first
                if btn.is_visible():
                    btn.click()
                    time.sleep(0.5)
                    break
            except Exception:
                pass
        target_inp = page.locator(file_sel).first

    # Gán file với timeout 30 giây (tránh lỗi 8000ms khi xử lý video dung lượng lớn)
    try:
        target_inp.set_input_files(abs_media, timeout=30000)
    except Exception:
        ensure_not_quota_limited(page, log_cb=log_cb)
        try:
            # Fallback trực tiếp qua page selector
            page.set_input_files(file_sel, abs_media, timeout=30000)
        except Exception:
            ensure_not_quota_limited(page, log_cb=log_cb)
            raise

    # 5. Đợi thẻ xem trước (uploader-file-preview) xuất hiện (tối đa 35s cho video lớn)
    attached = False
    start_wait = time.time()
    while time.time() - start_wait < 35:
        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")
        if page.locator('uploader-file-preview').count() > 0:
            attached = True
            break
        time.sleep(0.5)

    if not attached:
        raise RuntimeError("File đã được tải lên nhưng không xuất hiện thẻ xem trước trên giao diện Gemini.")

    # Đóng popover menu nếu còn mở
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass

    # 6. BẢO VỆ CHỐNG NHÂN BẢN: Nếu có nhiều hơn 1 thẻ video, tự động đóng bớt chỉ giữ đúng 1 thẻ
    try:
        cnt = page.locator('uploader-file-preview').count()
        if cnt > 1:
            if log_cb:
                log_cb(f"⚠️ Phát hiện {cnt} thẻ video, đang tự động dọn dẹp chỉ giữ lại đúng 1 video...")
            page.evaluate('''() => {
                const previews = document.querySelectorAll('uploader-file-preview');
                for (let i = 0; i < previews.length - 1; i++) {
                    const btn = previews[i].querySelector('button');
                    if (btn) btn.click();
                }
            }''')
            time.sleep(0.4)
    except Exception:
        pass

    if log_cb:
        log_cb(f"✔ Đã đính kèm file {media_type} thành công.")


# Alias tương thích ngược
upload_audio_to_gemini = upload_media_to_gemini


def wait_for_file_upload_ready(
    page: Page,
    timeout_sec: int = 120,
    log_cb: Optional[Callable[[str], None]] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
):
    """
    Đợi file video/âm thanh tải lên hoàn tất trong giao diện Gemini:
    - Theo dõi biến mất của spinner / loading.
    - Phát hiện sớm lỗi tải lên nếu có.
    - Thoát khỏi chế độ xem toàn màn hình nếu vô tình bị kích hoạt.
    """
    if log_cb:
        log_cb("Đang đợi Gemini tải lên và xử lý xong file (video/âm thanh)...")

    start_time = time.time()
    seen_loading = False

    # Đảm bảo không bị kẹt ở màn hình xem video
    try:
        back_btns = page.locator('button[aria-label*="Quay lại" i], button[aria-label*="Back" i]')
        if back_btns.count() > 0 and back_btns.first.is_visible():
            back_btns.first.click()
            time.sleep(0.3)
    except Exception:
        pass

    while time.time() - start_time < timeout_sec:
        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

        # Kiểm tra giới hạn hạn mức & thông báo lỗi
        ensure_not_quota_limited(page, log_cb=log_cb)
        err = check_gemini_error_toasts(page)
        if err:
            if any(k in err.lower() for k in QUOTA_LIMIT_KEYWORDS):
                raise GeminiQuotaLimitError(err)
            raise RuntimeError(f"Lỗi tải file lên Gemini: {err}")

        # Kiểm tra spinner/loading
        spinners = page.locator('mat-spinner, mat-progress-spinner, mat-progress-bar, [role="progressbar"], .loading, [aria-busy="true"]')
        has_spinner = False
        try:
            for i in range(spinners.count()):
                if spinners.nth(i).is_visible():
                    has_spinner = True
                    seen_loading = True
                    break
        except Exception:
            pass

        if not has_spinner:
            # Nếu đã từng thấy loading hoặc đã đợi ít nhất 2.0s
            if seen_loading or (time.time() - start_time >= 2.0):
                if log_cb:
                    log_cb("✔ File đính kèm đã sẵn sàng gửi!")
                return

        time.sleep(0.5)

    if log_cb:
        log_cb("Hết thời gian chờ spinner, tiếp tục thử nhập prompt...")


def send_prompt_and_wait_response(
    page: Page,
    prompt: str,
    timeout_sec: int = 300,
    log_cb: Optional[Callable[[str], None]] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
) -> str:
    """
    Nhập prompt, nhấn gửi với cơ chế kiểm tra nút Enabled, chống treo 0 ký tự và tối ưu thời gian chờ.
    """
    # 0. Thoát khỏi màn hình xem thử video / dialog nếu có
    try:
        back_btns = page.locator('button[aria-label*="Quay lại" i], button[aria-label*="Back" i]')
        if back_btns.count() > 0 and back_btns.first.is_visible():
            back_btns.first.click()
            time.sleep(0.3)
    except Exception:
        pass

    # 1. Tìm ô nhập prompt
    input_selectors = [
        'rich-textarea div[contenteditable="true"]',
        'div.ql-editor[contenteditable="true"]',
        'div[contenteditable="true"]',
        'textarea[aria-label]',
        'textarea',
    ]

    input_elem = None
    for sel in input_selectors:
        try:
            loc = page.locator(sel).first
            if loc.is_visible():
                input_elem = loc
                break
        except Exception:
            pass

    if not input_elem:
        raise RuntimeError("Không tìm thấy khung nhập nội dung chat trên trang Gemini.")

    if log_cb:
        log_cb("Đang điền prompt vào khung chat...")

    input_elem.click()
    time.sleep(0.2)

    # Đảm bảo xóa văn bản cũ nếu có và điền nội dung mới
    try:
        page.keyboard.press("Control+A")
        page.keyboard.press("Backspace")
    except Exception:
        pass

    page.keyboard.insert_text(prompt)
    time.sleep(0.3)

    # Đếm số lượng phản hồi hiện tại trước khi gửi
    response_locators = page.locator('response-container, message-content, model-response, [data-test-id="model-response"], .model-response-text')
    initial_response_count = response_locators.count()

    # Bảo đảm an toàn tuyệt đối: Không bao giờ gửi nhiều hơn 1 video
    try:
        file_previews = page.locator('uploader-file-preview')
        if file_previews.count() > 1:
            if log_cb:
                log_cb(f"⚠️ Phát hiện {file_previews.count()} file đính kèm, đang tự động xóa các file cũ thừa...")
            page.evaluate('''() => {
                const previews = document.querySelectorAll('uploader-file-preview');
                for (let i = 0; i < previews.length - 1; i++) {
                    const btn = previews[i].querySelector('button');
                    if (btn) btn.click();
                }
            }''')
            time.sleep(0.5)
    except Exception:
        pass

    # 2. Đợi nút Gửi chuyển sang trạng thái SẴN SÀNG (Enabled)
    # Trong Gemini, khi audio đang tải lên, nút gửi sẽ bị Disabled. Nút chỉ Enabled khi audio sẵn sàng và có text.
    send_selectors = [
        'button[aria-label*="Gửi" i]',
        'button[aria-label*="Send" i]',
        'button.send-button',
        'button:has(mat-icon:has-text("send"))',
        'button[data-test-id="send-button"]',
    ]

    send_btn = None
    start_wait_send = time.time()
    while time.time() - start_wait_send < 25:
        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

        for sel in send_selectors:
            try:
                btn = page.locator(sel).first
                if btn.is_visible() and btn.is_enabled():
                    aria_dis = btn.get_attribute("aria-disabled")
                    if aria_dis != "true":
                        send_btn = btn
                        break
            except Exception:
                pass
        if send_btn:
            break
        time.sleep(0.5)

    sent = False
    if send_btn:
        try:
            send_btn.click()
            sent = True
            if log_cb:
                log_cb("Đã bấm nút Gửi!")
        except Exception:
            pass

    if not sent:
        # Fallback Enter
        if log_cb:
            log_cb("Bấm phím Enter để gửi prompt...")
        page.keyboard.press("Enter")

    # 3. Đợi phản hồi mới BẮT ĐẦU xuất hiện (Thời gian tối đa 35 giây, KHÔNG BAO GIỜ đợi 10 phút nếu 0 ký tự)
    if log_cb:
        log_cb("Đang đợi Gemini bắt đầu sinh kịch bản và phụ đề...")

    start_wait = time.time()
    started = False
    stop_selectors = 'button[aria-label*="Ngừng" i], button[aria-label*="Dừng" i], button[aria-label*="Stop" i], button[aria-label*="Cancel" i], button.stop-button, [data-test-id="stop-button"]'

    while time.time() - start_wait < 65:
        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

        # Kiểm tra giới hạn hạn mức & popup/toast lỗi từ Gemini
        ensure_not_quota_limited(page, log_cb=log_cb)
        err = check_gemini_error_toasts(page)
        if err:
            if any(k in err.lower() for k in QUOTA_LIMIT_KEYWORDS):
                raise GeminiQuotaLimitError(err)
            raise RuntimeError(f"Gemini báo sự cố: {err}")

        # Kiểm tra nút Dừng / Ngừng tạo câu trả lời xuất hiện (AI đang xử lý/sinh nội dung)
        try:
            stop_btn = page.locator(stop_selectors)
            if stop_btn.count() > 0 and stop_btn.first.is_visible():
                started = True
                break
        except Exception:
            pass

        # Kiểm tra animation loading/sparkle hoặc response container
        try:
            loading_indicators = page.locator('response-container, [class*="sparkle"], .sparkle-icon')
            if loading_indicators.count() > 0 and loading_indicators.first.is_visible():
                started = True
                break
        except Exception:
            pass

        # Kiểm tra số lượng block response tăng lên hoặc có nội dung mới
        try:
            cur_count = response_locators.count()
            if cur_count > initial_response_count:
                started = True
                break
            elif cur_count > 0:
                txt = response_locators.last.inner_text().strip()
                if len(txt) > 0:
                    started = True
                    break
        except Exception:
            pass

        # Nếu sau 5 giây vẫn chưa gửi được, thử click nút gửi thêm lần nữa
        if not started and (time.time() - start_wait >= 5) and (int(time.time() - start_wait) % 5 == 0):
            for sel in send_selectors:
                try:
                    btn = page.locator(sel).first
                    if btn.is_visible() and btn.is_enabled():
                        btn.click()
                        break
                except Exception:
                    pass

        time.sleep(1)

    if not started:
        raise TimeoutError("Gemini chưa phản hồi sau 35 giây (0 ký tự). Tự động làm mới phiên chat để thử lại ngay...")

    # 4. Đợi Gemini kết thúc quá trình sinh toàn bộ kịch bản và phụ đề SRT
    if log_cb:
        log_cb(f"Gemini đang bóc băng và viết kịch bản SRT... Đang theo dõi tiến trình...")

    last_text = ""
    stable_count = 0
    last_log_time = time.time()
    gen_start = time.time()

    while time.time() - gen_start < timeout_sec:
        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

        time.sleep(1)

        # Lấy nội dung phản hồi mới nhất
        try:
            current_count = response_locators.count()
            if current_count > 0:
                target_response = response_locators.last
                # Trích xuất nội dung văn bản trực tiếp từ DOM thật để giữ trọn vẹn layout và ngắt dòng
                current_text = target_response.inner_text().strip()
            else:
                current_text = ""
        except Exception:
            current_text = last_text

        # Kiểm tra trạng thái đang sinh qua nút Dừng
        is_generating = False
        try:
            stop_btn = page.locator(stop_selectors)
            is_generating = stop_btn.count() > 0 and stop_btn.first.is_visible()
        except Exception:
            pass

        text_len = len(current_text)
        has_srt_open = "[SRT]" in current_text.upper()
        has_srt_close = "[/SRT]" in current_text.upper()

        # Định kỳ thông báo tiến độ cứ mỗi 10 giây
        if log_cb and (time.time() - last_log_time >= 10):
            last_log_time = time.time()
            elapsed = int(time.time() - start_wait)
            if has_srt_close:
                status_info = "Đã có thẻ đóng [/SRT], đang hoàn tất"
            elif has_srt_open:
                status_info = "Đang viết khối phụ đề [SRT]..."
            else:
                status_info = "Đang sinh tiêu đề & chuẩn bị SRT..."
            log_cb(f"⏳ Tiến trình: {text_len} ký tự ({elapsed}s trôi qua) - {status_info}")

        if text_len > 30:
            if current_text == last_text:
                stable_count += 1

                # Trường hợp 1: ĐÃ CÓ thẻ đóng [/SRT] và nút Dừng đã tắt -> Gemini đã tạo trọn vẹn 100%!
                if has_srt_close and not is_generating:
                    if stable_count >= 1:  # Hoàn tất gần như lập tức, không delay thêm
                        if log_cb:
                            log_cb(f"✔ Gemini đã hoàn tất 100% kịch bản & phụ đề ({text_len} ký tự)!")
                        return current_text

                # Trường hợp 2: Đã mở [SRT] nhưng CHƯA CÓ [/SRT] và nút Dừng đã biến mất
                elif has_srt_open and not has_srt_close:
                    if not is_generating and stable_count >= 8:  # 8 giây không đổi sau khi nút dừng tắt
                        if log_cb:
                            log_cb(f"⚠️ Gemini dừng phản hồi sau khi viết một phần SRT ({text_len} ký tự).")
                        return current_text

                # Trường hợp 3: Phản hồi văn bản thường / từ chối
                elif not is_generating and stable_count >= 3:
                    if log_cb:
                        log_cb(f"Gemini đã hoàn tất tạo phản hồi ({text_len} ký tự)!")
                    return current_text
            else:
                stable_count = 0

        last_text = current_text

    if last_text and len(last_text) > 30:
        if log_cb:
            log_cb(f"Hết thời gian theo dõi, lấy kết quả hiện có ({len(last_text)} ký tự).")
        return last_text

    raise TimeoutError(f"Hết thời gian chờ Gemini trả về kết quả ({timeout_sec}s).")


def transcribe_via_chrome(
    media_path: Optional[str] = None,
    audio_path: Optional[str] = None,
    port: int = 9222,
    custom_prompt: Optional[str] = None,
    log_cb: Optional[Callable[[str], None]] = None,
    max_retries: int = 2,
    force_fresh_tab: bool = False,
    is_cancelled: Optional[Callable[[], bool]] = None,
    return_raw_response: bool = False,
) -> Tuple[str, str, str, str, str, str, str, str, str] | str:
    """
    Toàn bộ quy trình điều khiển Chrome:
    1. Kết nối qua Playwright CDP tới port 9222
    2. Tự phục hồi nếu tab bị đóng/crash (OOM), giải phóng RAM theo chu kỳ
    3. Đính kèm audio, gửi prompt với cơ chế timeout thông minh
    4. Bóc tách Title, SRT, Tên sản phẩm, Phân loại (REVIEW/KHAC) và Ngành hàng (NICHE)
    """
    if not is_port_open(port):
        if log_cb:
            log_cb(f"Cổng {port} chưa mở, đang thử khởi động Chrome...")
        launched = launch_chrome_with_debug(port=port, log_cb=log_cb)
        if not launched:
            raise ConnectionError(
                f"Không thể kết nối Chrome Debug tại cổng {port}.\n"
                "Vui lòng chạy file 'start_chrome_debug.bat' hoặc mở Chrome với cờ: --remote-debugging-port=9222"
            )

    prompt = custom_prompt or DEFAULT_PROMPT

    if log_cb:
        log_cb(f"Đang kết nối Chrome qua Remote Debugging Port {port}...")

    with sync_playwright() as p:
        browser = None
        try:
            browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        except Exception as e:
            if log_cb:
                log_cb(f"Kết nối CDP bị lỗi ({e}), đang khởi động lại Chrome...")
            launch_chrome_with_debug(port=port, log_cb=log_cb)
            browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")

        context = browser.contexts[0] if browser.contexts else browser.new_context()

        page: Optional[Page] = None
        last_error = None

        for attempt in range(1, max_retries + 1):
            if is_cancelled and is_cancelled():
                raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

            try:
                # Nếu attempt > 1 hoặc force_fresh_tab, yêu cầu mở tab mới hoàn toàn
                need_fresh = force_fresh_tab or (attempt > 1)
                page = find_or_create_gemini_page(context, log_cb=log_cb, force_new=need_fresh)

                # 1. Đưa tab về phiên chat mới
                prepare_fresh_gemini_chat(
                    page,
                    log_cb=log_cb,
                    force_reload=(attempt > 1),
                    is_cancelled=is_cancelled,
                )

                target_media = media_path or audio_path
                if not target_media:
                    raise ValueError("Cần cung cấp media_path hoặc audio_path.")

                # 2. Đính kèm file media (video preview hoặc audio)
                upload_media_to_gemini(page, target_media, log_cb=log_cb, is_cancelled=is_cancelled)

                # 3. Đợi tải và xử lý xong file (timeout 120s)
                wait_for_file_upload_ready(page, timeout_sec=120, log_cb=log_cb, is_cancelled=is_cancelled)

                # 4. Gửi prompt và nhận câu trả lời (timeout tối ưu 300s)
                response_text = send_prompt_and_wait_response(
                    page=page,
                    prompt=prompt,
                    timeout_sec=300,
                    log_cb=log_cb,
                    is_cancelled=is_cancelled,
                )

                if return_raw_response:
                    if not response_text or not response_text.strip():
                        raise RuntimeError("Gemini không trả về kết luận cho bộ lọc chữ ngoại ngữ.")
                    return response_text

                if log_cb:
                    log_cb("Đang phân tích cú pháp tiêu đề và nội dung SRT...")

                # 5. Phân tích kết quả
                media_name = Path(media_path or audio_path or "").name
                title, srt, product_name, category, niche, comment_text, thumbnail_text, products_search_text, sub_infor_text = parse_gemini_response(response_text, media_name=media_name)
                return title, srt, product_name, category, niche, comment_text, thumbnail_text, products_search_text, sub_infor_text

            except (InterruptedError, GeminiQuotaLimitError):
                raise
            except Exception as e:
                last_error = e
                err_msg = str(e)
                # Tự phát hiện lỗi đóng tab / crash bộ nhớ để mở tab mới ở lần thử tiếp theo
                is_closed_err = any(k in err_msg.lower() for k in [
                    "closed", "target page", "context or browser has been closed",
                    "crashed", "navigation failed", "failed to open a new tab"
                ])
                if is_closed_err:
                    page = None
                    force_fresh_tab = True
                    # Nếu browser hoặc port bị mất kết nối, tự khởi động lại và kết nối lại
                    try:
                        if not is_port_open(port):
                            launch_chrome_with_debug(port=port, log_cb=log_cb)
                        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                        context = browser.contexts[0] if browser.contexts else browser.new_context()
                    except Exception:
                        pass

                if attempt < max_retries:
                    if log_cb:
                        log_cb(f"⚠️ Gặp sự cố: {e}. Đang tự động làm mới tab và thử lại (Lần {attempt + 1}/{max_retries})...")
                    time.sleep(2)
                else:
                    raise last_error
