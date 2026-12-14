import base64
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Callable, Optional, Tuple

from playwright.sync_api import Page, sync_playwright

from chrome_controller import (
    is_port_open,
    launch_chrome_with_debug,
)
from core import DEFAULT_PROMPT, GeminiQuotaLimitError, parse_gemini_response

MUSE_URL = "https://muse.ai/"

MUSE_THUMBNAIL_IMAGE_PROMPT = (
    "\n\n7. TẠO ẢNH THUMBNAIL CHUẨN SẢN PHẨM THẬT, SẠCH CHỮ NGOẠI NGỮ & ĐÚNG VÙNG AN TOÀN (CHỈ KHI [CATEGORY] LÀ REVIEW):\n"
    "- Nếu video hợp lệ (REVIEW), hãy tạo 1 ảnh Thumbnail dọc (tỷ lệ 9:16) thật SẮC NÉT (HD).\n"
    "- ⚠️ BẮT BUỘC ĐÚNG SẢN PHẨM THẬT: Giữ nguyên 100% hình dáng, màu sắc, thiết kế sản phẩm thực tế có trong ảnh khung hình HD đính kèm (và trong video). TUYỆT ĐỐI KHÔNG tự bịa hay thay thế bằng sản phẩm khác.\n"
    "- ⚠️ XÓA SẠCH 100% SUB / CHỮ NƯỚC NGOÀI: Nếu ảnh mẫu đính kèm có sẵn phụ đề tiếng Trung (hoặc chữ tiếng Anh, Hàn, Nhật...) ở phía dưới, góc hay giữa ảnh, BẮT BUỘC PHẢI TẨY XÓA SẠCH HOÀN TOÀN các dòng chữ đó (tái tạo lại nền tự nhiên chỗ chữ bị xóa). Ảnh Thumbnail thành phẩm PHẢI SẠCH SẼ 100%, KHÔNG ĐƯỢC SÓT BẤT KỲ CHỮ NƯỚC NGOẠI NÀO!\n"
    "- ⚠️ VỊ TRÍ & VÙNG AN TOÀN ĐẶT TIÊU ĐỀ TIẾNG VIỆT (TRÁNH ICON TIKTOK / SHOPEE VIDEO / REELS / SHORTS):\n"
    "  + ĐẶT TIÊU ĐỀ Ở GIỮA KHUNG HÌNH (căn giữa theo chiều ngang, nằm gọn trong vùng giữa ảnh khoảng Y: 35% - 58% tính từ mép trên xuống).\n"
    "  + TUÂN THỦ VÙNG AN TOÀN TUYỆT ĐỐI: Cách mép trên ít nhất 20%, cách mép dưới ít nhất 30% (tránh mô tả & giỏ hàng), cách mép phải ít nhất 18% (tránh cột icon Tim/Comment/Share) và cách mép trái ít nhất 12%.\n"
    "  + Ngắt thành 2-3 dòng cân đối, font chữ to đậm rõ nét, viền đen dày hoặc đổ bóng/nền nổi bật để đọc rõ trên mọi nền ảnh; ĐÚNG CHÍNH TẢ TIẾNG VIỆT CÓ DẤU 100% theo gợi ý số 1 trong mục [THUMBNAIL] bạn vừa viết.\n"
    "- Nếu video bị từ chối (REJECT_*), KHÔNG cần tạo ảnh."
)

DEFAULT_THUMBNAIL_FIX_PROMPT = (
    "Hãy chỉnh sửa lại ảnh Thumbnail đính kèm cho thật sắc nét (HD), sạch sẽ và đúng chuẩn:\n"
    "1. XÓA SẠCH 100% phụ đề tiếng Trung hoặc chữ nước ngoài thừa ở phía dưới, góc hoặc giữa ảnh (tái tạo lại nền tự nhiên chỗ chữ bị xóa, không để sót chữ ngoại ngữ nào).\n"
    "2. Giữ nguyên 100% hình dáng, màu sắc sản phẩm thật trong ảnh (tuyệt đối không tự bịa hay đổi sang sản phẩm khác).\n"
    "3. Đặt tiêu đề tiếng Việt thật nổi bật, rõ nét vào GIỮA khung hình trong vùng an toàn cho mọi nền tảng (Y: 35% - 58% từ trên xuống; cách mép trên >= 20%, mép dưới >= 30%, mép phải >= 18%, mép trái >= 12% để tránh bị icon TikTok/Shopee/Reels che mất), ngắt 2-3 dòng cân đối, font chữ to đậm viền đen dễ đọc, đúng chính tả tiếng Việt có dấu 100%."
)


def find_or_create_muse_page(
    context,
    log_cb: Optional[Callable[[str], None]] = None,
    force_new: bool = False,
) -> Page:
    """Tìm tab muse.ai đang mở (luôn giữ tối đa 1 tab duy nhất, tự đóng tab thừa)."""
    muse_pages = []
    for page in list(context.pages):
        if "muse.ai" in page.url:
            try:
                _ = page.title()
                muse_pages.append(page)
            except Exception:
                continue

    if muse_pages:
        primary = muse_pages[0]
        # Tự động đóng các tab Muse AI dư thừa nếu có nhiều hơn 1 tab
        for extra in muse_pages[1:]:
            try:
                extra.close()
            except Exception:
                pass
        if len(muse_pages) > 1 and log_cb:
            log_cb(f"Đã dọn {len(muse_pages) - 1} tab Muse AI thừa, giữ lại 1 tab chính.")

        if force_new:
            if log_cb:
                log_cb("Đang làm mới lại tab Muse AI hiện tại...")
            primary.goto(MUSE_URL, timeout=60000, wait_until="domcontentloaded")
            primary.wait_for_timeout(1500)
        elif log_cb:
            log_cb(f"Đã tìm thấy tab Muse AI đang mở: {primary.url}")
        return primary

    if log_cb:
        log_cb("Đang mở tab Muse AI mới (https://muse.ai/)...")
    page = context.new_page()
    page.goto(MUSE_URL, timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(1500)
    return page


def _find_muse_textarea(page: Page, timeout_ms: int = 15000):
    """Tìm ô nhập tin nhắn trên giao diện Muse AI."""
    selectors = [
        'textarea[placeholder="Message"]',
        'textarea[placeholder="Nhắn tin"]',
        'textarea',
    ]
    deadline = time.time() + timeout_ms / 1000.0
    while time.time() < deadline:
        for sel in selectors:
            loc = page.locator(sel)
            if loc.count() > 0:
                try:
                    if loc.first.is_visible():
                        return loc.first
                except Exception:
                    pass
        time.sleep(0.3)
    return None


def prepare_fresh_muse_chat(
    page: Page,
    log_cb: Optional[Callable[[str], None]] = None,
    force_reload: bool = False,
    is_cancelled: Optional[Callable[[], bool]] = None,
) -> None:
    """Đưa tab Muse AI về một cuộc trò chuyện mới sạch sẽ."""
    if is_cancelled and is_cancelled():
        raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

    if force_reload:
        if log_cb:
            log_cb("Đang tải lại trang Muse AI để làm mới phiên...")
        page.goto(MUSE_URL, timeout=60000, wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
    else:
        # Kiểm tra xem cuộc trò chuyện hiện tại đã có tin nhắn hoặc file đính kèm chưa
        has_messages = page.locator('[class*="group/msg"][class*="items-end"]').count() > 0
        if has_messages:
            if log_cb:
                log_cb("Đang tạo đoạn chat Muse AI mới...")
            nav_chat = page.locator('a[data-testid="hatch-nav-chat"], a[aria-label="Chat"]')
            if nav_chat.count() > 0:
                try:
                    nav_chat.first.click(timeout=5000)
                    page.wait_for_timeout(1000)
                except Exception:
                    page.goto(MUSE_URL, timeout=60000, wait_until="domcontentloaded")
            else:
                page.goto(MUSE_URL, timeout=60000, wait_until="domcontentloaded")

    textarea = _find_muse_textarea(page, timeout_ms=20000)
    if textarea is None:
        raise RuntimeError(
            "Không tìm thấy khung nhập chat trên Muse AI. "
            "Hãy đảm bảo bạn đã đăng nhập sẵn tài khoản trên https://muse.ai/."
        )

    # Dọn dẹp file đính kèm hoặc chữ còn sót lại trong ô nhập từ lần lỗi trước (nếu có)
    try:
        has_stale_media = page.evaluate("""() => {
            const ta = document.querySelector('textarea');
            if (!ta) return false;
            const form = ta.closest('form') || ta.parentElement?.parentElement;
            if (!form) return false;
            return !!form.querySelector('video, img[src^="blob:"], [data-testid*="attachment"]');
        }""")
        if has_stale_media:
            if log_cb:
                log_cb("Phát hiện video đính kèm còn sót từ lần trước, đang tải lại trang để làm sạch...")
            page.goto(MUSE_URL, timeout=60000, wait_until="domcontentloaded")
            page.wait_for_timeout(1200)
            textarea = _find_muse_textarea(page, timeout_ms=15000)
            if textarea is None:
                raise RuntimeError("Không tìm thấy khung nhập chat sau khi làm sạch Muse AI.")
        if (textarea.input_value() or "").strip():
            textarea.fill("")
    except Exception:
        pass


def upload_media_to_muse(
    page: Page,
    media_path: str,
    extra_files: Optional[list[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
) -> None:
    """Đính kèm file video/audio (và ảnh mẫu HD nếu có) lên Muse AI."""
    if is_cancelled and is_cancelled():
        raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

    abs_media = str(Path(media_path).resolve())
    if not os.path.exists(abs_media):
        raise FileNotFoundError(f"Không tìm thấy file media: {abs_media}")

    files_to_upload = [abs_media]
    if extra_files:
        for ef in extra_files:
            if ef and os.path.exists(ef):
                files_to_upload.append(str(Path(ef).resolve()))

    if log_cb:
        log_cb(f"Đang đính kèm {len(files_to_upload)} file lên Muse AI: {os.path.basename(abs_media)}...")

    file_input = page.locator('input[type="file"]')
    if file_input.count() > 0:
        file_input.first.set_input_files(files_to_upload)
    else:
        attach_btn = page.locator('button[aria-label="Attach file"], button[aria-label*="Đính kèm"]')
        if attach_btn.count() == 0:
            raise RuntimeError("Không tìm thấy nút đính kèm file (+) trên Muse AI.")
        with page.expect_file_chooser(timeout=10000) as fc_info:
            attach_btn.first.click()
        fc_info.value.set_files(files_to_upload)

    # Đợi file upload & hiển thị preview (tối đa 90s)
    wait_start = time.time()
    while time.time() - wait_start < 90:
        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

        ready = page.evaluate("""() => {
            const hasMedia = !!document.querySelector('video, img[src^="blob:"], img[src^="https://"], [data-testid*="attachment"]');
            const hasSpinner = !!document.querySelector('[role="progressbar"], [class*="animate-spin"]');
            return hasMedia && !hasSpinner;
        }""")
        if ready:
            break
        time.sleep(0.6)

    page.wait_for_timeout(800)
    if log_cb:
        log_cb("File đã được đính kèm lên Muse AI.")


def _extract_muse_generated_image(page: Page) -> Optional[Tuple[bytes, str]]:
    """
    Tìm ảnh mới do Muse AI tạo ra (chưa gắn data-muse-img-seen="1", không nằm trong tin nhắn user hoặc ô nhập)
    và tải dữ liệu ảnh bằng fetch() trong ngữ cảnh trình duyệt.
    Trả về (image_bytes, ext) hoặc None nếu chưa có.
    """
    data = page.evaluate("""async () => {
        const imgs = Array.from(document.querySelectorAll('img')).filter(img => {
            if (!img.src) return false;
            if (img.getAttribute('data-muse-img-seen') === '1') return false;
            if (img.closest('[class*="items-end"]')) return false;
            if (img.closest('form')) return false;
            return img.complete && img.naturalWidth >= 180 && img.naturalHeight >= 180;
        });
        for (let i = imgs.length - 1; i >= 0; i--) {
            const img = imgs[i];
            try {
                const resp = await fetch(img.src);
                const blob = await resp.blob();
                const mime = blob.type || 'image/png';
                const b64 = await new Promise((resolve, reject) => {
                    const reader = new FileReader();
                    reader.onloadend = () => {
                        const res = reader.result || '';
                        const idx = res.indexOf(',');
                        resolve(idx >= 0 ? res.slice(idx + 1) : res);
                    };
                    reader.onerror = reject;
                    reader.readAsDataURL(blob);
                });
                return { b64, mime };
            } catch (e) {
                // Thử tiếp ảnh khác nếu fetch lỗi
            }
        }
        return null;
    }""")
    if not data or not data.get("b64"):
        return None
    mime = (data.get("mime") or "image/png").lower()
    ext = ".jpg" if "jpeg" in mime or "jpg" in mime else (".webp" if "webp" in mime else ".png")
    return base64.b64decode(data["b64"]), ext


def send_prompt_and_wait_muse_response(
    page: Page,
    prompt: str,
    timeout_sec: int = 300,
    log_cb: Optional[Callable[[str], None]] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
    wait_for_image: bool = True,
) -> Tuple[str, Optional[str]]:
    """Nhập prompt vào Muse AI, nhấn gửi và đợi phản hồi văn bản + ảnh thumbnail (nếu có)."""
    textarea = _find_muse_textarea(page, timeout_ms=10000)
    if textarea is None:
        raise RuntimeError("Không tìm thấy ô nhập tin nhắn trên Muse AI.")

    # Đánh dấu toàn bộ tin nhắn và ảnh cũ trong DOM (tránh lấy nhầm ảnh/text của video trước)
    page.evaluate("""() => {
        document.querySelectorAll('[class*="group/msg"]').forEach(el => {
            el.setAttribute('data-muse-seen', '1');
        });
        document.querySelectorAll('img').forEach(img => {
            img.setAttribute('data-muse-img-seen', '1');
        });
    }""")

    prev_assistant_msgs = page.locator('[class*="group/msg"][class*="justify-start"]')
    prev_assistant_count = prev_assistant_msgs.count()
    prev_last_assistant_text = ""
    if prev_assistant_count > 0:
        try:
            prev_last_assistant_text = prev_assistant_msgs.nth(prev_assistant_count - 1).inner_text().strip()
        except Exception:
            prev_last_assistant_text = ""

    if log_cb:
        log_cb("Đang điền prompt và gửi lên Muse AI...")

    textarea.click()
    page.wait_for_timeout(200)
    textarea.fill(prompt)
    page.wait_for_timeout(300)

    # Đảm bảo text thực sự đã vào textarea (tránh React controlled input bỏ sót)
    if not (textarea.input_value() or "").strip():
        textarea.click()
        page.keyboard.insert_text(prompt)
        page.wait_for_timeout(300)

    def _trigger_send():
        send_btn = page.locator(
            'button[aria-label*="Send"], button[aria-label*="Gửi"], button[type="submit"]'
        )
        if send_btn.count() > 0:
            for i in range(send_btn.count()):
                btn = send_btn.nth(i)
                try:
                    if btn.is_visible() and btn.is_enabled():
                        btn.click()
                        return True
                except Exception:
                    pass
        textarea.press("Enter")
        return False

    _trigger_send()

    # Xác nhận trong tối đa 6 giây rằng tin nhắn user mới đã thực sự được gửi lên khung chat
    sent_confirmed = False
    for _ in range(12):
        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")
        sent_confirmed = page.evaluate("""() => {
            const unseenUser = Array.from(document.querySelectorAll('[class*="group/msg"][class*="items-end"]'))
                .filter(el => el.getAttribute('data-muse-seen') !== '1');
            return unseenUser.length > 0;
        }""")
        if sent_confirmed:
            break
        time.sleep(0.5)

    if not sent_confirmed:
        # Thử gửi lại 1 lần nữa nếu prompt vẫn còn nằm trong textarea hoặc chưa gửi đi
        if log_cb:
            log_cb("⚠ Chưa thấy tin nhắn gửi lên khung chat, đang kích hoạt gửi lại...")
        if not (textarea.input_value() or "").strip():
            textarea.click()
            textarea.fill(prompt)
            page.wait_for_timeout(200)
        _trigger_send()
        page.wait_for_timeout(1500)
        sent_confirmed = page.evaluate("""() => {
            const unseenUser = Array.from(document.querySelectorAll('[class*="group/msg"][class*="items-end"]'))
                .filter(el => el.getAttribute('data-muse-seen') !== '1');
            return unseenUser.length > 0;
        }""")
        if not sent_confirmed:
            raise RuntimeError("Muse AI chưa gửi được prompt (ô nhập không phản hồi). Sẽ tự động thử lại.")

    if log_cb:
        log_cb("Đã gửi yêu cầu! Đang chờ Muse AI xem video và viết kịch bản...")

    start_wait = time.time()
    last_text = ""
    stable_ticks = 0
    seen_reply_started = False
    last_heartbeat = 0.0
    text_ready_at: Optional[float] = None
    final_text = ""

    def _save_temp_img(img_res: Tuple[bytes, str]) -> str:
        img_bytes, ext = img_res
        fd, tmp_path = tempfile.mkstemp(prefix="muse_thumb_", suffix=ext)
        os.close(fd)
        with open(tmp_path, "wb") as f:
            f.write(img_bytes)
        return tmp_path

    while time.time() - start_wait < timeout_sec:
        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

        # Tìm bong bóng trả lời MỚI: ưu tiên phần tử chưa gắn data-muse-seen="1" nằm sau tin nhắn user mới gửi
        reply_info = page.evaluate("""() => {
            const all = Array.from(document.querySelectorAll('[class*="group/msg"]'));
            const unseenAssistant = all.filter(el => {
                const cls = (el.className || '').toString();
                return cls.includes('justify-start') && !cls.includes('items-end') && el.getAttribute('data-muse-seen') !== '1';
            });
            if (unseenAssistant.length > 0) {
                const combined = unseenAssistant.map(el => (el.innerText || '').trim()).filter(Boolean).join('\\n');
                return { found: true, text: combined, count: unseenAssistant.length };
            }
            // Fallback: nếu React gỡ attribute, kiểm tra tin nhắn cuối cùng trong DOM có phải assistant nằm sau tin nhắn user mới không
            if (all.length >= 2) {
                const last = all[all.length - 1];
                const prev = all[all.length - 2];
                const lastCls = (last.className || '').toString();
                const prevCls = (prev.className || '').toString();
                if (lastCls.includes('justify-start') && !lastCls.includes('items-end') &&
                    prevCls.includes('items-end') && prev.getAttribute('data-muse-seen') !== '1') {
                    return { found: true, text: (last.innerText || '').trim(), count: 1 };
                }
            }
            return { found: false, text: '', count: 0 };
        }""")

        curr_text = (reply_info.get("text") or "").strip()
        is_new_reply = bool(reply_info.get("found"))
        curr_count = page.locator('[class*="group/msg"][class*="justify-start"]').count()

        if not is_new_reply and curr_count > prev_assistant_count:
            is_new_reply = True
            try:
                curr_text = page.locator('[class*="group/msg"][class*="justify-start"]').nth(curr_count - 1).inner_text().strip()
            except Exception:
                curr_text = ""

        # Kiểm tra trạng thái đang sinh chữ/ảnh (nút Stop hoặc spinner)
        is_streaming = page.evaluate("""() => {
            const stopBtn = document.querySelector('button[aria-label*="Stop"], button[aria-label*="Dừng"]');
            return !!(stopBtn && stopBtn.offsetParent !== null);
        }""")

        if is_new_reply and curr_text:
            if not seen_reply_started:
                seen_reply_started = True
                if log_cb:
                    log_cb("Muse AI đang trả kết quả...")

            upper_tail = curr_text.upper().rstrip()
            has_final_end = upper_tail.endswith("[/SAN_PHAM]") or (
                "REJECT_" in upper_tail and ("[/SRT]" in upper_tail or "BỎ QUA" in upper_tail)
            )

            if curr_text == last_text and not is_streaming:
                stable_ticks += 1
                has_end_tag = any(
                    tag in upper_tail
                    for tag in ["[/SAN_PHAM]", "[/THUMBNAIL]", "[/COMMENT]", "[/SRT]"]
                )
                if (has_final_end and stable_ticks >= 1) or (has_end_tag and stable_ticks >= 2) or stable_ticks >= 5:
                    if text_ready_at is None:
                        text_ready_at = time.time()
                        final_text = curr_text
            else:
                last_text = curr_text
                stable_ticks = 0
                text_ready_at = None

        # Nếu phần text đã hoàn tất, kiểm tra ảnh thumbnail (nếu video không bị REJECT)
        if text_ready_at is not None and final_text:
            is_rejected_reply = bool(re.search(r"\[CATEGORY\]\s*REJECT_", final_text, re.IGNORECASE))
            if not wait_for_image or is_rejected_reply:
                if log_cb:
                    log_cb("✔ Muse AI đã trả về đầy đủ kết quả!")
                return final_text, None

            img_res = _extract_muse_generated_image(page)
            if img_res is not None:
                thumb_tmp = _save_temp_img(img_res)
                if log_cb:
                    log_cb("✔ Muse AI đã trả về đầy đủ kịch bản và ảnh Thumbnail!")
                return final_text, thumb_tmp

            # Nếu Muse AI vẫn đang render ảnh hoặc mới xong text, chờ tối đa 25s để ảnh xuất hiện
            img_wait_elapsed = time.time() - text_ready_at
            if not is_streaming and img_wait_elapsed >= 25:
                if log_cb:
                    log_cb("⚠ Muse AI đã trả xong kịch bản (không thấy ảnh thumbnail đính kèm), tiếp tục lưu kết quả...")
                return final_text, None

        elapsed = time.time() - start_wait
        if elapsed - last_heartbeat >= 20:
            last_heartbeat = elapsed
            if log_cb:
                log_cb(f"⏳ Đang chờ Muse AI... ({int(elapsed)}s, msgs={curr_count}/{prev_assistant_count}, len={len(curr_text)})")

        time.sleep(0.5)

    if last_text:
        img_res = _extract_muse_generated_image(page) if wait_for_image else None
        thumb_tmp = _save_temp_img(img_res) if img_res is not None else None
        if log_cb:
            log_cb("⚠ Hết thời gian chờ tối đa nhưng đã thu được phản hồi từ Muse AI.")
        return last_text, thumb_tmp

    raise TimeoutError(f"Quá thời gian chờ Muse AI phản hồi ({timeout_sec}s).")


def transcribe_via_muse(
    media_path: Optional[str] = None,
    audio_path: Optional[str] = None,
    port: int = 9222,
    custom_prompt: Optional[str] = None,
    log_cb: Optional[Callable[[str], None]] = None,
    max_retries: int = 2,
    force_fresh_tab: bool = False,
    generate_thumbnail_image: bool = True,
    ref_image_path: Optional[str] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
    return_raw_response: bool = False,
) -> Tuple[str, str, str, str, str, str, str, str, str, Optional[str]] | str:
    """
    Điều khiển Muse AI trên Chrome Debug để xử lý 1 video và trả về:
    (title, srt_content, product_name, category, niche, comment_text, thumbnail_text, products_search_text, thumb_image_temp_path)
    """
    if not is_port_open(port):
        if log_cb:
            log_cb(f"Cổng {port} chưa mở, đang thử khởi động Chrome...")
        launched = launch_chrome_with_debug(port=port, log_cb=log_cb)
        if not launched:
            raise ConnectionError(
                f"Không thể kết nối Chrome Debug tại cổng {port}.\n"
                "Vui lòng chạy 'start_chrome_debug.bat' và đăng nhập sẵn https://muse.ai/."
            )

    prompt = custom_prompt or DEFAULT_PROMPT
    if generate_thumbnail_image:
        prompt = prompt + MUSE_THUMBNAIL_IMAGE_PROMPT
    target_media = media_path or audio_path
    if not target_media:
        raise ValueError("Cần cung cấp media_path hoặc audio_path.")

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        context = browser.contexts[0] if browser.contexts else browser.new_context()

        last_error = None
        for attempt in range(1, max_retries + 1):
            if is_cancelled and is_cancelled():
                raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")
            try:
                need_fresh = force_fresh_tab or (attempt > 1)
                page = find_or_create_muse_page(context, log_cb=log_cb, force_new=need_fresh)
                prepare_fresh_muse_chat(
                    page,
                    log_cb=log_cb,
                    force_reload=(attempt > 1),
                    is_cancelled=is_cancelled,
                )
                extra_files = [ref_image_path] if ref_image_path else None
                upload_media_to_muse(page, target_media, extra_files=extra_files, log_cb=log_cb, is_cancelled=is_cancelled)
                response_text, thumb_tmp = send_prompt_and_wait_muse_response(
                    page=page,
                    prompt=prompt,
                    timeout_sec=300,
                    log_cb=log_cb,
                    is_cancelled=is_cancelled,
                    wait_for_image=generate_thumbnail_image,
                )
                if return_raw_response:
                    if not response_text or not response_text.strip():
                        raise RuntimeError("Muse AI không trả về kết luận cho bộ lọc chữ ngoại ngữ.")
                    return response_text
                media_name = Path(target_media).name
                parsed = parse_gemini_response(response_text, media_name=media_name)
                return (*parsed, thumb_tmp)
            except (InterruptedError, GeminiQuotaLimitError):
                raise
            except Exception as e:
                last_error = e
                if attempt < max_retries:
                    if log_cb:
                        log_cb(f"⚠️ Muse AI gặp sự cố: {e}. Đang thử lại (Lần {attempt + 1}/{max_retries})...")
                    time.sleep(2)
                else:
                    raise last_error


def _send_image_edit_and_wait(
    page: Page,
    prompt: str,
    timeout_sec: int = 180,
    log_cb: Optional[Callable[[str], None]] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
) -> Tuple[bytes, str]:
    """Gửi yêu cầu sửa ảnh lên Muse AI và đợi lấy ảnh kết quả mới."""
    textarea = _find_muse_textarea(page, timeout_ms=10000)
    if textarea is None:
        raise RuntimeError("Không tìm thấy ô nhập tin nhắn trên Muse AI.")

    page.evaluate("""() => {
        document.querySelectorAll('[class*="group/msg"]').forEach(el => {
            el.setAttribute('data-muse-seen', '1');
        });
        document.querySelectorAll('img').forEach(img => {
            img.setAttribute('data-muse-img-seen', '1');
        });
    }""")

    textarea.click()
    page.wait_for_timeout(200)
    textarea.fill(prompt)
    page.wait_for_timeout(300)
    if not (textarea.input_value() or "").strip():
        textarea.click()
        page.keyboard.insert_text(prompt)
        page.wait_for_timeout(300)

    send_btn = page.locator('button[aria-label*="Send"], button[aria-label*="Gửi"], button[type="submit"]')
    sent = False
    if send_btn.count() > 0:
        for i in range(send_btn.count()):
            btn = send_btn.nth(i)
            try:
                if btn.is_visible() and btn.is_enabled():
                    btn.click()
                    sent = True
                    break
            except Exception:
                pass
    if not sent:
        textarea.press("Enter")

    # Xác nhận đã gửi tin nhắn user
    sent_confirmed = False
    for _ in range(12):
        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")
        sent_confirmed = page.evaluate("""() => {
            return Array.from(document.querySelectorAll('[class*="group/msg"][class*="items-end"]'))
                .some(el => el.getAttribute('data-muse-seen') !== '1');
        }""")
        if sent_confirmed:
            break
        time.sleep(0.5)

    if not sent_confirmed:
        raise RuntimeError("Muse AI chưa nhận lệnh gửi sửa ảnh, sẽ thử lại.")

    if log_cb:
        log_cb("Đã gửi ảnh Thumbnail lên Muse AI, đang chờ AI chỉnh sửa...")

    start_wait = time.time()
    last_heartbeat = 0.0
    while time.time() - start_wait < timeout_sec:
        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

        img_res = _extract_muse_generated_image(page)
        if img_res is not None:
            return img_res

        elapsed = time.time() - start_wait
        if elapsed - last_heartbeat >= 20:
            last_heartbeat = elapsed
            if log_cb:
                log_cb(f"⏳ Đang chờ Muse AI xuất ảnh Thumbnail mới... ({int(elapsed)}s)")

        time.sleep(0.7)

    raise TimeoutError(f"Muse AI không trả về ảnh Thumbnail mới trong {timeout_sec}s.")


def fix_thumbnail_via_muse(
    image_path: str,
    port: int = 9222,
    custom_prompt: Optional[str] = None,
    title_hint: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
    max_retries: int = 2,
    force_fresh_tab: bool = False,
    is_cancelled: Optional[Callable[[], bool]] = None,
) -> str:
    """
    Tải 1 ảnh Thumbnail lên Muse AI để sửa (xóa sub ngoại ngữ, giữ sản phẩm thật, đặt tiêu đề vào vùng an toàn)
    và ghi đè thay thế ảnh cũ. Trả về đường dẫn ảnh đã thay thế.
    """
    img_p = Path(image_path).resolve()
    if not img_p.exists():
        raise FileNotFoundError(f"Không tìm thấy ảnh thumbnail: {image_path}")

    if not is_port_open(port):
        if log_cb:
            log_cb(f"Cổng {port} chưa mở, đang thử khởi động Chrome...")
        launched = launch_chrome_with_debug(port=port, log_cb=log_cb)
        if not launched:
            raise ConnectionError(f"Không thể kết nối Chrome Debug tại cổng {port}.")

    prompt = (custom_prompt or DEFAULT_THUMBNAIL_FIX_PROMPT).strip()
    if title_hint:
        prompt += f'\n\nTiêu đề tiếng Việt cần đặt lên ảnh: "{title_hint.strip()}"'

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        context = browser.contexts[0] if browser.contexts else browser.new_context()

        last_error = None
        for attempt in range(1, max_retries + 1):
            if is_cancelled and is_cancelled():
                raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")
            try:
                need_fresh = force_fresh_tab or (attempt > 1)
                page = find_or_create_muse_page(context, log_cb=log_cb, force_new=need_fresh)
                prepare_fresh_muse_chat(
                    page,
                    log_cb=log_cb,
                    force_reload=(attempt > 1),
                    is_cancelled=is_cancelled,
                )
                upload_media_to_muse(page, str(img_p), log_cb=log_cb, is_cancelled=is_cancelled)
                img_bytes, new_ext = _send_image_edit_and_wait(
                    page=page,
                    prompt=prompt,
                    timeout_sec=180,
                    log_cb=log_cb,
                    is_cancelled=is_cancelled,
                )

                # Ghi thay thế trực tiếp vào đường dẫn gốc (dùng PIL chuyển đúng định dạng gốc nếu khác đuôi)
                orig_ext = img_p.suffix.lower()
                if orig_ext == new_ext.lower():
                    img_p.write_bytes(img_bytes)
                    return str(img_p)

                try:
                    import io
                    from PIL import Image
                    with Image.open(io.BytesIO(img_bytes)) as im:
                        if orig_ext in (".jpg", ".jpeg"):
                            im = im.convert("RGB")
                        im.save(str(img_p))
                    return str(img_p)
                except Exception:
                    new_path = img_p.with_suffix(new_ext)
                    new_path.write_bytes(img_bytes)
                    if new_path != img_p and img_p.exists():
                        img_p.unlink()
                    return str(new_path)
            except (InterruptedError, GeminiQuotaLimitError):
                raise
            except Exception as e:
                last_error = e
                if attempt < max_retries:
                    if log_cb:
                        log_cb(f"⚠️ Sửa ảnh gặp sự cố: {e}. Đang thử lại (Lần {attempt + 1}/{max_retries})...")
                    time.sleep(2)
                else:
                    raise last_error
