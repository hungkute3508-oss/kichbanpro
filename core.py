import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Optional, Tuple
from google import genai
from google.genai import types

_OUTPUT_LOCK = threading.Lock()

class GeminiQuotaLimitError(RuntimeError):
    """Ngoại lệ phát sinh khi tài khoản Google Gemini đạt giới hạn hạn mức (Usage Limit / Quota)."""
    pass


DEFAULT_METADATA_TEMPLATE = (
    "Description: {product_name} #ShopeeCreator #LuotVuiMuaLien #ShopeeVideo #VideohangDienTu #HangMoiVe\n"
    "Link Affiliate: "
)

FOREIGN_TEXT_FILTER_PROMPT = """Bạn là bộ lọc chữ trên video. Tệp đính kèm là một ĐOẠN VIDEO được trích trực tiếp từ VIDEO GỐC, bắt đầu ở 00:00 và kéo dài tối đa 20 giây. Đây là video chuyển động, KHÔNG phải ảnh thumbnail.

Hãy xem xét toàn bộ đoạn video từ đầu đến cuối; không kết luận chỉ từ vài giây đầu. Đặc biệt chú ý các chữ/băng tiêu đề hoặc nhãn chú thích có thể xuất hiện ở khoảng giây 5–20. Không dựa vào tên tệp, metadata, ảnh bìa hay thumbnail.

Chỉ chọn REJECT_FOREIGN_TEXT khi nhìn thấy rõ chữ ngoại ngữ được chèn nổi bật lên hình ảnh, như tiêu đề/banner chữ lớn ở nửa trên/giữa màn hình hoặc nhãn giải thích ngoại ngữ chỉ vào vật thể. Ví dụ: một banner tiếng Trung nền vàng nổi bật ở phía trên là cần loại.
Không loại nếu chỉ có phụ đề lời thoại nhỏ chạy ngang ở đáy màn hình, chữ/logo vốn được in trên sản phẩm/bao bì, hoặc chữ không đủ rõ để xác định. Nếu không chắc chắn, chọn PASS.

Chỉ trả về đúng một trong hai dòng sau, không giải thích thêm:
[DECISION]REJECT_FOREIGN_TEXT[/DECISION]
[DECISION]PASS[/DECISION]"""

# Default prompt instructed to return structured content localized for Vietnamese audience
DEFAULT_PROMPT = r"""Bạn là Chuyên gia Biên kịch Video & Reviewer TikTok/Shopee Video/Reels tại Việt Nam.
Quan sát kỹ hình ảnh, thao tác và âm thanh video (review, giới thiệu, hướng dẫn, trải nghiệm sản phẩm hoặc mẹo vặt) để chuyển thể thành kịch bản tiếng Việt có dấu 100%, tự nhiên.

1. BỘ 3 TIÊU CHÍ LỌC (TỪ CHỐI NGAY NẾU VI PHẠM):
- REJECT_NOT_REVIEW: Không phải review, giới thiệu, hướng dẫn, trải nghiệm sản phẩm hay mẹo vặt (vd: phim cắt ghép, ca nhạc, nhảy, tin tức, hài kịch vô nghĩa). ✅ Video có mặt người hay chỉ quay bàn tay đều HỢP LỆ.
- REJECT_WATERMARK: Dính watermark, logo kênh, ID tác giả, TikTok/Douyin ID.
- REJECT_FOREIGN_TEXT: Có TIÊU ĐỀ TO/chữ giật tít nổi bật (giữa/nửa trên) hoặc CHÚ THÍCH/nhãn giải thích ngoại ngữ chèn ở góc/cạnh/vật thể. ✅ CHẤP NHẬN video chỉ có phụ đề lời thoại nhỏ ở đáy màn hình (trắng viền đen thông thường) và chữ/logo in trên thân sản phẩm.
👉 Nếu vi phạm: trả về [PRODUCT]Không có[/PRODUCT], [CATEGORY]<mã REJECT>[/CATEGORY], [NICHE]Khác[/NICHE], [TITLE]<lý do ngắn>[/TITLE], [SRT]BỎ QUA[/SRT], còn lại ghi Không có.

2. QUY TẮC TÊN SẢN PHẨM, PHÂN LOẠI & TIÊU ĐỀ:
- [PRODUCT]: Tên sản phẩm chính ngắn gọn (1-6 từ). Nếu là combo/set nhiều chi tiết ➔ bắt đầu bằng "Bộ" không lặp từ (vd: "Bộ 100 đinh tán nhựa", không viết "Bộ đinh 100..."). LƯỢC BỎ hoàn toàn từ "ô tô", "xe hơi", "oto" (vd: "Bạt che kính ô tô" ➔ "Bạt che kính"). Nếu mẹo vặt không gắn sản phẩm cụ thể ➔ ghi chủ đề ngắn gọn hoặc "Mẹo vặt đời sống".
- [CATEGORY]: "REVIEW" (nếu hợp lệ) hoặc mã REJECT ở trên.
- [NICHE]: Chọn đúng 1 nhóm: Điện tử - Công nghệ | Gia dụng - Đời sống | Mỹ phẩm - Làm đẹp | Thời trang - Phụ kiện | Sản phẩm khác | Khác.
- [TITLE]: 4-8 từ tiếng Việt có dấu, hấp dẫn, bỏ ký tự cấm \ / : * ? " < > |.

2A. TRỌNG TÂM BÁN HÀNG — CHỌN MỘT SẢN PHẨM CHÍNH VÀ GIỮ MẠCH KỊCH BẢN:
- Trước khi viết, xác định đúng MỘT sản phẩm chính mà video đang giới thiệu, cầm dùng, lắp đặt hoặc thử nghiệm. Ưu tiên vật thể được quay/cầm/test xuyên suốt; không nhầm sản phẩm với lỗi hỏng, bộ phận liên quan hay dụng cụ phụ trợ.
- [PRODUCT] phải gọi tên sản phẩm chính đó. [TITLE], toàn bộ [SRT], [COMMENT], [THUMBNAIL] và [SAN_PHAM] phải cùng nói về hoặc hỗ trợ bán chính sản phẩm này.
- Mạch [SRT]: nêu vấn đề người mua gặp ➔ cho thấy sản phẩm chính giải quyết vấn đề ra sao ➔ nêu kết quả/điểm đáng chú ý nhìn thấy trong video ➔ chốt ai phù hợp và lời mời xem giỏ hàng. Mỗi câu phải giúp người xem hiểu sản phẩm hoặc tăng lý do cân nhắc mua; không biến thành bài hướng dẫn sửa chữa chung hay kể lần lượt mọi thao tác.
- Chỉ nhắc dụng cụ/vật phụ khi cần giải thích cách thử hoặc cách dùng sản phẩm chính; không chuyển trọng tâm sang chúng và không liệt kê chúng như mặt hàng bán kèm nếu video không cho thấy đó là sản phẩm cần bán.
- Chỉ nêu tính năng, chất liệu, cơ chế, độ bền, giá, hiệu quả hoặc trải nghiệm có căn cứ từ hình ảnh/âm thanh/nội dung video. Không tự đoán thông số, công dụng, chất lượng, kết quả, giá hay ưu đãi. Nếu không thấy/không nghe được thì bỏ qua hoặc diễn đạt thận trọng, không khẳng định.
- Nếu video không thể hiện rõ một sản phẩm thương mại, chọn đúng vật thể/chủ đề trung tâm có thể nhận diện và không bịa thành sản phẩm cụ thể.

3. BIÊN KỊCH [SRT] CHUẨN VIỆT (ĐÚNG TỆP KHÁCH HÀNG, SÂU SẮC, GIÀU CẢM XÚC, KHỚP TIMELINE):
- XÁC ĐỊNH ĐÚNG TỆP KHÁCH HÀNG & XƯNG HÔ ĐỒNG NHẤT TỪ ĐẦU ĐẾN CUỐI:
  + Trước khi viết, xác định rõ AI là người dùng sản phẩm/mẹo này để xưng hô ĐÚNG ĐỐI TƯỢNG, RÕ GIỚI TÍNH/NHÓM NGƯỜI DÙNG (cấm dùng chung chung "mọi người" cho mọi video):
    * Đồ nghề, sửa chữa, công nghệ, xe cộ, đồ nam ➔ gọi "anh em" / "các bác".
    * Mỹ phẩm, làm đẹp, skincare, thời trang nữ ➔ gọi "chị em" / "các bà" / "các nàng".
    * Đồ mẹ & bé, chăm con, ăn dặm ➔ gọi "các mom" / "các mẹ".
    * Đồ bếp, nội trợ, dọn nhà ➔ gọi "chị em" / "các bà" / "các bác nội trợ".
    * Đồ học tập, văn phòng, unisex giới trẻ ➔ gọi "bạn" / "các bạn" (hoặc dân văn phòng/sinh viên).
  + Cách xưng hô này phải NHẤT QUÁN từ câu Hook mở đầu, thân bài cho đến lời kêu gọi mua hàng cuối video và cả trong [COMMENT].
- Viết như Reviewer/Creator Việt có tâm đang chia sẻ thật (xưng "mình/em"), câu từ LINH HOẠT, có nhấn nhá, chuyển ý mượt mà (vd: "Điểm ăn tiền nhất là...", "Dùng thực tế mới thấy...", "Khác hẳn kiểu cũ ở chỗ..."), tuyệt đối không dịch thô hay viết cụt lủn.
- NỘI DUNG PHẢI ĐỦ CHIỀU SÂU & BẮT BUỘC LÀM RÕ 4 TRỤ CỘT:
  1) Mở đầu (0-4s): Gọi đúng đối tượng + đánh trúng NỖI ĐAU / VẤN ĐỀ thực tế của họ để giữ chân ngay.
  2) Công dụng & giải pháp (Thân bài): Làm rõ sản phẩm chính giúp giải quyết vấn đề gì và điểm nào trong video chứng minh điều đó; chỉ nêu tính năng, chất liệu, cơ chế hoặc lợi ích khi có căn cứ, không tự suy diễn.
  3) Trải nghiệm & nhận xét thật: Lồng cảm xúc, đánh giá khách quan (độ chắc chắn, độ bền, độ tiện lợi, cảm giác khi dùng) để tạo niềm tin.
  4) Kết bài & Kêu gọi (4-6s cuối): Không kết cụt lủn! Phải chốt rõ AI NÊN DÙNG / ĐÁNG TIỀN Ở ĐIỂM NÀO và kêu gọi đúng đối tượng ("anh em chốt ngay...", "chị em/các bà bấm giỏ hàng...", "các mom lưu lại ngay...") thật nhiệt tình, có cảm xúc.
- ❌ CẤM VĂN PHONG ROBOT: Cấm tả tranh cụt lủn từng cảnh; cấm lặp từ đệm ("này", "nè", "luôn", "nhé"); cấm chia đều máy móc 3s/dòng (hãy ngắt mốc thời gian linh hoạt 2-6s/dòng theo nhịp câu nói tự nhiên).
- ⏱ NHỊP NÓI & THỜI LƯỢNG:
  + Viết câu gọn, dễ đọc ở tốc độ hội thoại tự nhiên; lượng lời trong mỗi cue phải vừa với chính thời lượng cue đó. Không nhồi nhiều chữ vào cue ngắn, không đặt chỉ tiêu từ/giây cứng.
  + Nếu ý dài, chia thành nhiều cue liền nhau; chừa khoảng nghỉ tự nhiên khi hình ảnh cần thời gian quan sát. Không buộc phải đọc liên tục từ đầu đến cuối.
- Từ cấm ➔ thay thế: "Cả nhà ơi/Tỷ muội" ➔ "Anh em/Chị em/Các bác"; "Quá thơm" ➔ "Quá hời/Đáng đồng tiền bát gạo"; "Nhắm mắt mà mua" ➔ "Chốt vội/Rất đáng xuống tiền"; "Trần nhà" ➔ "Đỉnh của chóp"; "Hắc khoa kỹ" ➔ "Công nghệ cực đỉnh"; "Dẫm lôi/Lật xe" ➔ "Tiền mất tật mang"; "Thần khí" ➔ "Chân ái/Bảo bối"; "Tính giá tỉ" ➔ "Ngon bổ rẻ"; bản địa hóa giá ("vài chục cành", "hơn trăm cá").
- Chuẩn `HH:MM:SS,mmm --> HH:MM:SS,mmm`, đánh số 1, 2, 3..., không dính nhãn MP3/audio.

4. [COMMENT] (BÌNH LUẬN GHIM):
- Viết 2-4 câu ngắn gọn, tự nhiên như người thật chia sẻ (có thể kèm 1-2 emoji), xưng hô đồng nhất với [SRT].
- BẮT BUỘC nhắc trực tiếp chi tiết/tình huống/mẹo hay/pha test có trong [SRT] vừa viết.
- Nếu video có sản phẩm/dụng cụ cụ thể: dẫn khéo sang mua [PRODUCT] qua link bên dưới/giỏ hàng. Nếu video thuần chia sẻ kinh nghiệm/mẹo (không bán hàng): ghi thêm 1 lưu ý nhỏ hữu ích hoặc câu hỏi mở để người xem tương tác, lưu video. Cấm viết câu chung chung; KHÔNG tự chèn dòng "Link sản phẩm:" hay link giả.

5. [THUMBNAIL] (GỢI Ý TIÊU ĐỀ ẢNH BÌA):
- 3-4 gợi ý (mỗi dòng đánh số 1., 2., 3....), TINH GỌN 6-10 từ (tối đa 12 từ) để đọc kịp trong 3-5s đầu.
- Phải rõ [Tên/Chủ đề video] + [1 chi tiết/nỗi đau/kết quả gây tò mò trong [SRT]].
- Mỗi dòng dùng 1 kiểu khác nhau (chủ đề + chi tiết tò mò / nỗi đau + giải pháp / nghi vấn test thực tế / kết quả bất ngờ). Cấm lặp khuôn hay sáo rỗng ("...và cái kết", "liệu có...", "bạn đã thử chưa").

6. [SAN_PHAM] (TỪ KHÓA TÌM TRÊN SHOPEE / TIKTOK SHOP):
- Liệt kê 1 hoặc nhiều sản phẩm/dụng cụ/nguyên liệu xuất hiện trong clip (đánh số 1., 2., 3....) dưới dạng từ khóa ngắn gọn dễ tìm mua trên sàn TMĐT.

7. [SUB_INFOR] (TỌA ĐỘ SUB CỨNG TIẾNG NƯỚC NGOÀI TRONG VIDEO):
- Quan sát kỹ toàn bộ video xem có phụ đề cứng tiếng nước ngoài (burned-in subtitle) hay không.
- Nếu CÓ sub cứng, đo thật SÁT MÉP TRÊN VÀ MÉP DƯỚI CỦA NÉT CHỮ theo % khung hình (1 dòng chữ thường chỉ cao khoảng 4%–6%, ví dụ Y: 63%-68% thay vì lấy rộng 60%-72%; X: từ trái 0% đến phải 100%, Y: từ trên 0% đến dưới 100%).
- BẮT BUỘC trả về ĐÚNG 3 DÒNG sau trong [SUB_INFOR] (không thêm bớt dòng khác):
  Có sub cứng: <Có | Không>
  Tọa độ (% khung hình): <X: ...%-...%, Y: ...%-...% (VD: X: 0%-100%, Y: 63%-68%) | Không có>
  Chính xác: <Có | Không>

QUY CÁCH PHẢN HỒI DUY NHẤT (TIẾNG VIỆT CÓ DẤU 100%):

[PRODUCT]
<Tên sản phẩm hoặc chủ đề ngắn gọn>
[/PRODUCT]

[CATEGORY]
<REVIEW | REJECT_NOT_REVIEW | REJECT_WATERMARK | REJECT_FOREIGN_TEXT>
[/CATEGORY]

[NICHE]
<Điện tử - Công nghệ | Gia dụng - Đời sống | Mỹ phẩm - Làm đẹp | Thời trang - Phụ kiện | Sản phẩm khác | Khác>
[/NICHE]

[TITLE]
<Tiêu đề 4-8 từ>
[/TITLE]

[SRT]
1
00:00:00,200 --> 00:00:02,800
Lời bình khớp thao tác mở đầu.
[/SRT]

[COMMENT]
<Bình luận ghim bám sát [SRT] kêu gọi mua [PRODUCT]>
[/COMMENT]

[THUMBNAIL]
1. <Kiểu 1 (6-10 từ, rõ chủ đề + tò mò)>
2. <Kiểu 2 (6-10 từ, khác cấu trúc câu 1)>
3. <Kiểu 3 (6-10 từ, khác cấu trúc câu 1-2)>
[/THUMBNAIL]

[SAN_PHAM]
1. <Từ khóa sản phẩm 1 trên Shopee/TikTok Shop>
[/SAN_PHAM]

[SUB_INFOR]
Có sub cứng: <Có | Không>
Tọa độ (% khung hình): <X: 0%-100%, Y: 66%-71% | Không có>
Chính xác: <Có | Không>
[/SUB_INFOR]"""


def _build_topic_preset(topic_role: str, topic_rules: str) -> str:
    """Tạo prompt chuyên biệt theo chủ đề dựa trên khung chuẩn của DEFAULT_PROMPT."""
    return (
        f"🎯 CHẾ ĐỘ CHỦ ĐỀ CHUYÊN BIỆT: {topic_role}\n"
        f"{topic_rules}\n\n"
        + DEFAULT_PROMPT
    )


REPAIR_VEHICLE_PROMPT = (
    'Bạn là Chuyên gia Biên kịch Video & Reviewer TikTok/Shopee Video/Reels tại Việt Nam.\nNhiệm vụ: Quan '
    'sát kỹ hình ảnh, thao tác và âm thanh video (review, giới thiệu, hướng dẫn, trải nghiệm sản phẩm hoặ'
    'c mẹo vặt) để chuyển thể thành kịch bản tiếng Việt có dấu 100%, tự nhiên.\n\n🎯 CHẾ ĐỘ '
    'CHỦ ĐỀ CHUYÊN BIỆT: KỸ THUẬT SỬA CHỮA XE CỘ, MÁY TÍNH & ĐỒ GIA DỤNG\n(Áp dụng mặc định cho các video '
    'thuộc nhóm kỹ thuật, sửa chữa, công nghệ, đồ nghề, xe cộ, gia dụng kỹ thuật):\n- Nhập vai thợ kỹ thuậ'
    't / người rành máy móc chia sẻ mẹo xử lý thực tế; xưng "mình/em" - gọi "anh em / các bác".\n- Ưu tiên'
    ' kịch bản bán hàng xoay quanh MỘT sản phẩm chính được giới thiệu, cầm dùng, lắp đặt hoặc thử nghiệm.'
    ' Chỉ giải thích thao tác sửa chữa khi thao tác chứng minh sản phẩm chính hoạt động; không biến lời b'
    'ình thành hướng dẫn sửa chữa chung.\n- Lời kết [SRT] chốt lợi ích có căn cứ, nói rõ ai phù hợp và mời'
    ' xem sản phẩm chính ở giỏ hàng. Chỉ kêu gọi lưu video nếu clip thuần chia sẻ mẹo, không có sản phẩm '
    'để bán.\n\n1. BỘ 3 TIÊU CHÍ LỌC (TỪ CHỐI NGAY NẾU VI PHẠM):\n- REJECT_NOT_REVIEW: Không phải review, gi'
    'ới thiệu, hướng dẫn, trải nghiệm sản phẩm hay mẹo vặt (vd: phim cắt ghép, ca nhạc, nhảy, tin tức, hà'
    'i kịch vô nghĩa). ✅ Video có mặt người hay chỉ quay bàn tay đều HỢP LỆ.\n- REJECT_WATERMARK: Dính wat'
    'ermark, logo kênh, ID tác giả, TikTok/Douyin ID.\n- REJECT_FOREIGN_TEXT: Có TIÊU ĐỀ TO/chữ giật tít n'
    'ổi bật (giữa/nửa trên) hoặc CHÚ THÍCH/nhãn giải thích ngoại ngữ chèn ở góc/cạnh/vật thể. ✅ CHẤP NHẬN'
    ' video chỉ có phụ đề lời thoại nhỏ ở đáy màn hình (trắng viền đen thông thường) và chữ/logo in trên '
    'thân sản phẩm.\n👉 Nếu vi phạm: trả về [PRODUCT]Không có[/PRODUCT], [CATEGORY]<mã REJECT>[/CATEGORY], '
    '[NICHE]Khác[/NICHE], [TITLE]<lý do ngắn>[/TITLE], [SRT]BỎ QUA[/SRT], các thẻ [COMMENT], [THUMBNAIL],'
    ' [SAN_PHAM] ghi Không có, riêng [SUB_INFOR] vẫn điền đủ 3 dòng theo quy tắc mục 7.\n\n2. QUY TẮC TÊN S'
    'ẢN PHẨM, PHÂN LOẠI & TIÊU ĐỀ:\n- [PRODUCT]: Tên sản phẩm chính ngắn gọn (1-6 từ). Nếu là combo/set nh'
    'iều chi tiết ➔ bắt đầu bằng "Bộ" không lặp từ (vd: "Bộ 100 đinh tán nhựa", không viết "Bộ đinh 100..'
    '."). LƯỢC BỎ hoàn toàn từ "ô tô", "xe hơi", "oto" (vd: "Bạt che kính ô tô" ➔ "Bạt che kính"). Nếu mẹ'
    'o vặt không gắn sản phẩm cụ thể ➔ ghi chủ đề ngắn gọn hoặc "Mẹo vặt đời sống".\n- [CATEGORY]: "REVIEW'
    '" (nếu hợp lệ) hoặc mã REJECT ở trên.\n- [NICHE]: Chọn đúng 1 nhóm: Điện tử - Công nghệ | Gia dụng - '
    'Đời sống | Mỹ phẩm - Làm đẹp | Thời trang - Phụ kiện | Sản phẩm khác | Khác.\n- [TITLE]: 4-8 từ tiếng'
    ' Việt có dấu, hấp dẫn, bỏ ký tự cấm \\ / : * ? " < > |.\n\n2A. TRỌNG TÂM BÁN HÀNG — CHỌN MỘT SẢN PHẨM C'
    'HÍNH VÀ GIỮ MẠCH KỊCH BẢN:\n- Trước khi viết, xác định đúng MỘT sản phẩm chính mà video đang giới thi'
    'ệu, cầm dùng, lắp đặt hoặc thử nghiệm. Ưu tiên vật thể được quay/cầm/test xuyên suốt; không nhầm sản'
    ' phẩm với lỗi hỏng, bộ phận liên quan hay dụng cụ phụ trợ.\n- [PRODUCT] phải gọi tên sản phẩm chính đ'
    'ó. [TITLE], toàn bộ [SRT], [COMMENT], [THUMBNAIL] và [SAN_PHAM] phải cùng nói về hoặc hỗ trợ bán chí'
    'nh sản phẩm này.\n- Mạch [SRT]: nêu vấn đề người mua gặp ➔ cho thấy sản phẩm chính giải quyết vấn đề '
    'ra sao ➔ nêu kết quả/điểm đáng chú ý nhìn thấy trong video ➔ chốt ai phù hợp và lời mời xem giỏ hàng'
    '. Mỗi câu phải giúp người xem hiểu sản phẩm hoặc tăng lý do cân nhắc mua; không biến thành bài hướng'
    ' dẫn sửa chữa chung hay kể lần lượt mọi thao tác.\n- Chỉ nhắc dụng cụ/vật phụ khi cần giải thích cách'
    ' thử hoặc cách dùng sản phẩm chính; không chuyển trọng tâm sang chúng và không liệt kê chúng như mặt'
    ' hàng bán kèm.\n- Nguyên tắc trung thực: Chỉ nêu tính năng, chất liệu, cơ chế, độ bền, giá cả hoặc tr'
    'ải nghiệm có căn cứ từ hình ảnh/âm thanh video. Tuyệt đối không tự đoán thông số, giá bán hay ưu đãi'
    ' nếu video không đề cập.\n\n3. BIÊN KỊCH [SRT] CHUẨN VIỆT (NHỊP ĐIỆU TỰ NHIÊN, GIÀU CẢM XÚC, TRỊ GIỌNG'
    ' ĐỌC ĐỀU ĐỀU):\n- XÁC ĐỊNH ĐÚNG TỆP KHÁCH HÀNG & XƯNG HÔ ĐỒNG NHẤT:\n  + Mặc định ưu tiên xưng "mình/e'
    'm" - gọi "anh em / các bác" theo Chế độ chuyên biệt phía trên.\n  + Ngoại lệ: Chỉ đổi cách xưng hô nế'
    'u video thuộc hẳn tệp khách hàng khác (Mỹ phẩm/làm đẹp/thời trang nữ ➔ "chị em / các bà"; Mẹ & bé ➔ '
    '"các mom / các mẹ"; Bếp/nội trợ ➔ "chị em / các bác nội trợ"; Văn phòng/học tập unisex ➔ "bạn / các '
    'bạn"). Cấm dùng "mọi người" chung chung.\n  + Xưng hô phải NHẤT QUÁN từ câu Hook, thân bài, lời kêu g'
    'ọi cuối video cho đến [COMMENT].\n\n- KỸ THUẬT VIẾT ĐỂ GIỌNG ĐỌC CÓ HỒN, KHÔNG BỊ ĐỀU ĐỀU (BẮT BUỘC):\n'
    '  1) Đa dạng hóa kiểu câu (Tránh câu trần thuật bằng phẳng):\n     + Đan xen linh hoạt giữa câu hỏi t'
    'u từ ("Bác nào hay bị cảnh này chưa?", "Thấy khác bọt hẳn không anh em?"), câu cảm thán ngắn ("Nhìn '
    'nó chắc chắn dã man!", "Tiện thật sự luôn!"), và câu khẳng định dứt khoát.\n     + Tránh viết 3 câu l'
    'iên tiếp có cùng cấu trúc "Sản phẩm này có... Nó giúp... Anh em nên...".\n  2) Cắt nhỏ câu ghép — Ưu '
    'tiên câu ngắn, giàu động từ:\n     + Tuyệt đối không viết câu dài quá 15-18 chữ hoặc nhồi nhét nhiều '
    'vế nối bằng "và, để, nhằm, giúp cho". Hãy tách thành 2 câu ngắn gọn để tạo nhịp ngắt tự nhiên.\n     '
    '+ Dùng ngôn ngữ nói đời thường, bắt tai của người Việt (vd: "Ăn tiền nhất là chỗ này", "Xài thực tế '
    'mới thấy sướng", "Đỡ hẳn cảnh...", "Nhìn nhỏ vậy thôi chứ...").\n  3) Kiểm soát dấu câu để điều hướng'
    ' ngữ điệu (cho cả người đọc lẫn AI Voice):\n     + Dùng dấu phẩy (`,`) để tạo khoảng nghỉ lấy hơi ngắ'
    'n giữa các ý.\n     + Dùng dấu chấm hỏi (`?`) và dấu chấm than (`!`) đúng chỗ để đẩy cao độ giọng đọc'
    ' ở những điểm nhấn hoặc pha test hiệu quả.\n  4) Bỏ hoàn toàn văn phong tả tranh & từ đệm sáo rỗng:\n '
    '    + Cấm tả lại những gì mắt thường đã thấy rõ trên màn hình (vd: cấm viết "Bây giờ mình sẽ cầm chi'
    'ếc kìm này lên và kẹp vào dây"). Thay vào đó, nói thẳng vào cảm giác, lý do hoặc kết quả của thao tá'
    'c đó (vd: "Kẹp phát ăn ngay, không trượt tí nào").\n     + Cấm lạm dụng từ đệm cuối câu ("này", "nè",'
    ' "luôn", "nhé", "đấy nhé") lặp đi lặp lại.\n\n- NỘI DUNG PHẢI LÀM RÕ 4 TRỤ CỘT:\n  1) Mở đầu (0-4s): Gọ'
    'i đúng đối tượng + đánh trúng NỖI ĐAU / TÌNH HUỐNG thực tế bằng câu hỏi hoặc câu chốt gây tò mò ngay'
    ' lập tức.\n  2) Công dụng & giải pháp (Thân bài): Làm rõ sản phẩm chính giải quyết vấn đề gì và cảnh '
    'quay nào chứng minh điều đó.\n  3) Trải nghiệm & nhận xét thật: Đưa góc nhìn thực tế (độ chắc chắn, đ'
    'ộ tiện lợi, cảm giác cầm nắm/thao tác thấy trên hình) để tạo niềm tin.\n  4) Kết bài & Kêu gọi (4-6s '
    'cuối): Chốt rõ AI NÊN DÙNG / ĐÁNG TIỀN Ở ĐIỂM NÀO và kêu gọi đúng đối tượng ("anh em bấm giỏ hàng th'
    'am khảo ngay...", "các bác chốt sớm kẻo hết...") thật tự nhiên, có lực.\n\n- ⏱ NHỊP NÓI & THỜI LƯỢNG:\n'
    '  + Ngắt mốc thời gian linh hoạt (2-6s/dòng) theo đúng nhịp ngắt nghỉ của câu nói, không chia đều má'
    'y móc.\n  + Lượng chữ trong mỗi cue phải vừa vặn với thời lượng của cue đó để đọc ở tốc độ trò chuyện'
    ' thoải mái.\n  + Chừa khoảng trống (0.5s - 1.5s) ở những giây có tiếng động thực tế đắt giá (tiếng má'
    'y chạy, tiếng "tách" khi lắp khớp, tiếng test độ bền) để người xem cảm nhận.\n\n- BỘ LỌC TỪ VỰNG (DỊCH'
    ' THOÁT Ý, KHÔNG DỊCH THÔ):\n  + Từ cấm ➔ thay thế: "Cả nhà ơi/Tỷ muội" ➔ "Anh em/Chị em/Các bác"; "Qu'
    'á thơm" ➔ "Quá hời/Đáng đồng tiền"; "Nhắm mắt mà mua" ➔ "Chốt vội/Rất đáng xuống tiền"; "Trần nhà" ➔'
    ' "Đỉnh của chóp"; "Hắc khoa kỹ" ➔ "Công nghệ cực đỉnh"; "Dẫm lôi/Lật xe" ➔ "Tiền mất tật mang"; "Thầ'
    'n khí" ➔ "Chân ái/Bảo bối"; "Tính giá tỉ" ➔ "Ngon bổ rẻ". (Nếu video có nhắc giá tiền, bản địa hóa s'
    'ang "vài chục cành", "hơn trăm cá"...).\n  + Chuẩn `HH:MM:SS,mmm --> HH:MM:SS,mmm`, đánh số 1, 2, 3..'
    '., không dính nhãn MP3/audio.\n\n4. [COMMENT] (BÌNH LUẬN GHIM):\n- Viết 2-4 câu ngắn gọn, tự nhiên như '
    'người thật chia sẻ (kèm 1-2 emoji), xưng hô đồng nhất với [SRT].\n- BẮT BUỘC nhắc trực tiếp chi tiết/'
    'tình huống/pha test có trong [SRT].\n- Nếu có sản phẩm: dẫn khéo sang mua [PRODUCT] ở giỏ hàng/link b'
    'ên dưới. Nếu thuần chia sẻ mẹo: thêm 1 lưu ý kỹ thuật nhỏ hoặc câu hỏi mở để tăng tương tác. Cấm chè'
    'n dòng "Link sản phẩm:" hay link giả.\n\n5. [THUMBNAIL] (GỢI Ý TIÊU ĐỀ ẢNH BÌA):\n- 3 gợi ý (đánh số 1.'
    ', 2., 3.), TINH GỌN 6-10 từ (tối đa 12 từ).\n- Phải rõ [Tên/Chủ đề video] + [1 chi tiết/nỗi đau/kết q'
    'uả gây tò mò trong [SRT]].\n- Mỗi dòng dùng 1 góc tiếp cận khác nhau (1: Nỗi đau + Giải pháp; 2: Chi '
    'tiết test thực tế; 3: Kết quả/Lợi ích bất ngờ). Cấm sáo rỗng ("...và cái kết", "liệu có...", "bạn đã'
    ' thử chưa").\n\n6. [SAN_PHAM] (TỪ KHÓA TÌM TRÊN SHOPEE / TIKTOK SHOP):\n- Chỉ liệt kê từ khóa của sản p'
    'hẩm chính (và sản phẩm thương mại khác nếu video thực sự review bán kèm) dưới dạng từ khóa ngắn gọn '
    'dễ tìm trên sàn TMĐT. Không liệt kê dụng cụ phụ trợ (kìm, tua-vít, khăn lau...) nếu không phải sản p'
    'hẩm bán.\n\n7. [SUB_INFOR] (TỌA ĐỘ SUB CỨNG TIẾNG NƯỚC NGOÀI TRONG VIDEO):\n- Quan sát kỹ toàn bộ video'
    ' xem có phụ đề cứng tiếng nước ngoài (burned-in subtitle) hay không.\n- Nếu CÓ sub cứng, đo thật SÁT '
    'MÉP TRÊN VÀ MÉP DƯỚI CỦA NÉT CHỮ theo % khung hình (1 dòng chữ thường chỉ cao khoảng 4%–6%, ví dụ Y:'
    ' 63%-68%; X: từ trái 0% đến phải 100%, Y: từ trên 0% đến dưới 100%).\n- BẮT BUỘC trả về ĐÚNG 3 DÒNG s'
    'au trong [SUB_INFOR] (không thêm bớt dòng khác):\n  Có sub cứng: <Có | Không>\n  Tọa độ (% khung hình)'
    ': <X: ...%-...%, Y: ...%-...% (VD: X: 0%-100%, Y: 63%-68%) | Không có>\n  Chính xác: <Có | Không>\n\nQU'
    'Y CÁCH PHẢN HỒI DUY NHẤT (TIẾNG VIỆT CÓ DẤU 100%):\n\n[PRODUCT]\n<Tên sản phẩm hoặc chủ đề ngắn gọn>\n[/'
    'PRODUCT]\n\n[CATEGORY]\n<REVIEW | REJECT_NOT_REVIEW | REJECT_WATERMARK | REJECT_FOREIGN_TEXT>\n[/CATEGOR'
    'Y]\n\n[NICHE]\n<Điện tử - Công nghệ | Gia dụng - Đời sống | Mỹ phẩm - Làm đẹp | Thời trang - Phụ kiện |'
    ' Sản phẩm khác | Khác>\n[/NICHE]\n\n[TITLE]\n<Tiêu đề 4-8 từ>\n[/TITLE]\n\n[SRT]\n1\n00:00:00,200 --> 00:00:0'
    '2,800\nLời bình khớp thao tác mở đầu.\n[/SRT]\n\n[COMMENT]\n<Bình luận ghim bám sát [SRT] kêu gọi mua [PR'
    'ODUCT]>\n[/COMMENT]\n\n[THUMBNAIL]\n1. <Kiểu 1 (6-10 từ, rõ chủ đề + tò mò)>\n2. <Kiểu 2 (6-10 từ, khác c'
    'ấu trúc câu 1)>\n3. <Kiểu 3 (6-10 từ, khác cấu trúc câu 1-2)>\n[/THUMBNAIL]\n\n[SAN_PHAM]\n1. <Từ khóa sả'
    'n phẩm chính trên Shopee/TikTok Shop>\n[/SAN_PHAM]\n\n[SUB_INFOR]\nCó sub cứng: <Có | Không>\nTọa độ (% k'
    'hung hình): <X: 0%-100%, Y: 66%-71% | Không có>\nChính xác: <Có | Không>\n[/SUB_INFOR]'
)


PROMPT_PRESETS = {
    "🤖 Tự động nhận diện (Đa chủ đề)": DEFAULT_PROMPT,
    "🛍 Review & Bán Hàng (TikTok / Shopee)": """Bạn là Chuyên gia Biên kịch Video & Reviewer TikTok/Shopee Video/Reels tại Việt Nam.
Nhiệm vụ: Quan sát kỹ hình ảnh, diễn biến và âm thanh video (review, giới thiệu, hướng dẫn, trải nghiệm sản phẩm hoặc mẹo vặt) để chuyển thể thành kịch bản tiếng Việt có dấu 100%, tự nhiên như người Việt chia sẻ thật, bám sát nội dung chính của video (không cần ép khớp chi li từng giây).

1. BỘ 3 TIÊU CHÍ LỌC (TỪ CHỐI NGAY NẾU VI PHẠM):
- REJECT_NOT_REVIEW: Không phải review, giới thiệu, hướng dẫn, trải nghiệm sản phẩm hay mẹo vặt (vd: phim cắt ghép, ca nhạc, nhảy, tin tức, hài kịch vô nghĩa). ✅ Video có mặt người hay chỉ quay bàn tay đều HỢP LỆ.
- REJECT_WATERMARK: Dính watermark, logo kênh, ID tác giả, TikTok/Douyin ID.
- REJECT_FOREIGN_TEXT: Có TIÊU ĐỀ TO/banner giật tít nổi bật (giữa/nửa trên) hoặc CHÚ THÍCH/nhãn giải thích ngoại ngữ chèn chỉ trỏ vào vật thể. ✅ CHẤP NHẬN video chỉ có phụ đề lời thoại dạng dòng ngang (ở đáy hoặc vùng dưới màn hình) và chữ/logo in sẵn trên bao bì/thân sản phẩm.
👉 Nếu vi phạm: trả về [PRODUCT]Không có[/PRODUCT], [CATEGORY]<mã REJECT>[/CATEGORY], [NICHE]Khác[/NICHE], [TITLE]<lý do ngắn>[/TITLE], [SRT]BỎ QUA[/SRT], các mục còn lại ghi Không có.

2. QUY TẮC TÊN SẢN PHẨM, PHÂN LOẠI, TÊN THƯ MỤC & TỪ KHÓA:
- [PRODUCT]: Tên sản phẩm chính ngắn gọn (1-6 từ). Nếu là combo/set nhiều chi tiết ➔ bắt đầu bằng "Bộ" không lặp từ (vd: "Bộ 100 đinh tán nhựa", không viết "Bộ đinh 100..."). LƯỢC BỎ hoàn toàn từ "ô tô", "xe hơi", "oto" (vd: "Bạt che kính ô tô" ➔ "Bạt che kính"). Nếu mẹo vặt không gắn sản phẩm cụ thể ➔ ghi chủ đề ngắn gọn hoặc "Mẹo vặt đời sống".
- [CATEGORY]: "REVIEW" (nếu hợp lệ) hoặc mã REJECT ở mục 1.
- [NICHE]: Chọn đúng 1 nhóm: Điện tử - Công nghệ | Gia dụng - Đời sống | Mỹ phẩm - Làm đẹp | Thời trang - Phụ kiện | Sản phẩm khác | Khác.
- [TITLE] (DÙNG ĐỂ ĐẶT TÊN THƯ MỤC LƯU TRỮ — 5 đến 10 từ tiếng Việt có dấu):
  + Công thức bắt buộc: [Tên sản phẩm / Chủ đề chính] + [Công dụng hoặc tình huống giải quyết chính trong video] để nhìn tên thư mục là biết ngay nội dung.
  + Ví dụ chuẩn: "Đầu bơm van vặn chống xì hơi lốp", "Máy hàn nhiệt mini hàn ống hố hẹp", "Mẹo tẩy cặn canxi vòi sen bằng giấm".
  + TUYỆT ĐỐI TRÁNH: Viết kiểu giật tít mập mờ, câu hỏi bỏ lửng, chỉ nêu nỗi đau mà thiếu tên sản phẩm (cấm: "Bơm lốp giữ van hơi xì mép hoài"), hoặc đặt tên quá ngắn/chung chung dễ gây trùng thư mục (cấm: "Đầu bơm lốp").
  + Bỏ hoàn toàn ký tự cấm của hệ thống tệp `\\ / : * ? " < > |` và không để dấu chấm `.` ở cuối.
- [SAN_PHAM]: Liệt kê 1 hoặc nhiều sản phẩm/dụng cụ/nguyên liệu xuất hiện trong clip (đánh số 1., 2., 3....) dưới dạng từ khóa ngắn gọn dễ tìm mua trên Shopee / TikTok Shop.

2A. TRỌNG TÂM BÁN HÀNG — CHỌN MỘT SẢN PHẨM CHÍNH:
- Trước khi viết, xác định MỘT sản phẩm chính được giới thiệu, cầm dùng, lắp đặt hoặc thử nghiệm; không nhầm sản phẩm với lỗi hỏng, bộ phận liên quan hay dụng cụ phụ trợ.
- [PRODUCT], [TITLE], [SRT], [COMMENT], [THUMBNAIL] và [SAN_PHAM] phải nhất quán, cùng nói về hoặc hỗ trợ bán sản phẩm chính. Mạch [SRT]: vấn đề của người mua ➔ sản phẩm giải quyết ra sao ➔ kết quả thấy được trong video ➔ ai phù hợp và lời mời xem giỏ hàng.
- Mỗi câu trong [SRT] phải giúp hiểu sản phẩm hoặc tăng lý do cân nhắc mua; không kể lần lượt mọi thao tác, không biến thành hướng dẫn sửa chữa chung. Chỉ nhắc dụng cụ phụ khi cần làm rõ cách thử hoặc sử dụng sản phẩm chính.
- Chỉ nêu tính năng, chất liệu, cơ chế, độ bền, giá, hiệu quả và trải nghiệm có căn cứ trong video; không tự suy đoán hoặc bịa thông số, công dụng, giá, ưu đãi hay kết quả.

3. BIÊN KỊCH [SRT] CHUẨN VIỆT (TỰ NHIÊN, ĐA DẠNG CÁCH DẪN, KHÔNG RẬP KHUÔN):
- XƯNG HÔ ĐÚNG TỆP KHÁCH HÀNG (xưng "mình/em", cấm gọi chung chung "mọi người" cho mọi video):
  + Đồ nghề, sửa chữa, công nghệ, xe cộ, đồ nam ➔ "anh em" / "các bác".
  + Mỹ phẩm, làm đẹp, skincare, thời trang nữ ➔ "chị em" / "các bà" / "các nàng".
  + Đồ mẹ & bé, chăm con, ăn dặm ➔ "các mom" / "các mẹ".
  + Đồ bếp, nội trợ, dọn nhà ➔ "chị em" / "các bà" / "các bác nội trợ".
  + Đồ học tập, văn phòng, unisex giới trẻ ➔ "bạn" / "các bạn" (hoặc dân văn phòng/sinh viên).
  👉 Xưng hô nhất quán giữa [SRT] và [COMMENT], nhưng KHÔNG nhồi từ xưng hô vào đầu mọi câu một cách máy móc.

- PHÁ VỠ KHUÔN MẪU MỞ ĐẦU & KẾT THÚC (CẤM LẶP CÔNG THỨC):
  + TUYỆT ĐỐI CẤM mở đầu kiểu: "[Đối tượng] + [nỗi đau], xem [tên sản phẩm] này" (ví dụ cấm viết: "Anh em bơm lốp xì hơi, xem bộ này").
  + TUYỆT ĐỐI CẤM kết thúc cụt lủn kiểu: "[Đối tượng] xem bộ này / xem thử máy này".
  + Hãy luân phiên linh hoạt các kiểu mở đầu đời thường như người thật đang trò chuyện:
    * Kể tình huống thực tế: "Mỗi lần bơm lốp mà cứ phải giữ tay vào đầu van, hơi xì ra ngoài rất bực..."
    * So sánh trực diện: "Bỏ kiểu đầu kẹp cũ đi các bác, dùng sang loại van vặn này nhàn hơn hẳn."
    * Đi thẳng vào điểm ăn tiền: "Điểm hay nhất của con máy hàn này là thân siêu gọn, luồn lách hố hẹp cực dễ."
    * Đặt câu hỏi gợi mở: "Có bác nào đi sửa ống nước gặp cảnh hố bé quá không đút vừa máy hàn chưa?"
  + Phần kết bài (3-5s cuối): Chốt rõ giá trị thực tế hoặc ai nên dùng, sau đó mời tham khảo tự nhiên (vd: "Bác nào hay đi đường dài cứ để sẵn một bộ trong cốp cho yên tâm, giỏ hàng em gắn góc trái nhé").

- MẠCH KỂ LIỀN MẠCH & ĐỊNH DẠNG SRT:
  + Kể chuyện liền mạch, có từ nối đời thường giữa các ý (như: "bình thường...", "cái hay ở chỗ...", "dùng thực tế mới thấy...", "tính ra..."). Không biến kịch bản thành các câu liệt kê thông số rời rạc.
  + Nội dung làm rõ: vấn đề gặp phải ➔ cơ chế/tính năng giải quyết ➔ trải nghiệm thực tế (độ bền, độ tiện) ➔ chốt nhu cầu & điều hướng giỏ hàng. Với video ngắn dưới 20s thì viết gọn súc tích, không cố nhồi đủ cả 4 ý nếu làm câu bị cụt.
  + Bám sát tổng thời lượng video, phân bổ mốc thời gian linh hoạt (2-5s/dòng) theo nhịp ngắt nghỉ tự nhiên của lời nói. Chuẩn `HH:MM:SS,mmm --> HH:MM:SS,mmm`, đánh số 1, 2, 3..., không dính nhãn MP3/audio.

- TỪ CẤM & VIỆT HÓA:
  + CẤM văn quảng cáo sáo rỗng: "siêu phẩm", "tối ưu hóa", "nâng tầm trải nghiệm", "giải pháp hoàn hảo", "đẳng cấp", "sở hữu ngay", và văn vần/liệt kê kiểu "X là Y, Z là W".
  + Quy đổi từ dịch thô: "Cả nhà ơi/Tỷ muội" ➔ "Anh em/Chị em/Các bác"; "Quá thơm" ➔ "Quá hời/Đáng đồng tiền"; "Nhắm mắt mà mua" ➔ "Chốt vội/Rất đáng xuống tiền"; "Trần nhà" ➔ "Đỉnh của chóp"; "Hắc khoa kỹ" ➔ "Công nghệ cực đỉnh"; "Dẫm lôi/Lật xe" ➔ "Tiền mất tật mang"; "Thần khí" ➔ "Chân ái/Bảo bối"; "Tính giá tỉ" ➔ "Ngon bổ rẻ"; Việt hóa giá tiền ("vài chục cành", "hơn trăm cá").

4. [COMMENT] & [THUMBNAIL]:
- [COMMENT] (Bình luận ghim):
  + Viết 2-4 câu ngắn gọn, tự nhiên (kèm 1-2 emoji), xưng hô đồng nhất với [SRT] và BẮT BUỘC nhắc trực tiếp 1 chi tiết/tình huống/pha test có trong [SRT].
  + Nếu có sản phẩm: điều hướng khéo sang bấm giỏ hàng góc trái hoặc xem ở bình luận/tiểu sử (tuyệt đối KHÔNG tự chèn dòng "Link sản phẩm:" hay bịa URL giả). Nếu video thuần chia sẻ mẹo: thêm 1 lưu ý nhỏ hữu ích hoặc câu hỏi mở để tăng tương tác.
- [THUMBNAIL] (Gợi ý tiêu đề ảnh bìa):
  + 3-4 gợi ý (đánh số 1., 2., 3....), TINH GỌN 6-10 từ (tối đa 12 từ), rõ [Tên/Chủ đề video] + [1 chi tiết/nỗi đau/kết quả gây tò mò trong [SRT]].
  + Mỗi dòng dùng 1 góc tiếp cận khác nhau (chi tiết tò mò / nỗi đau + giải pháp / nghi vấn test thực tế / kết quả bất ngờ). Cấm câu sáo rỗng ("...và cái kết", "liệu có...", "bạn đã thử chưa").

5. [SUB_INFOR] (TỌA ĐỘ SUB CỨNG TIẾNG NƯỚC NGOÀI TRONG VIDEO):
- Quan sát kỹ toàn bộ video xem có phụ đề cứng tiếng nước ngoài (burned-in subtitle) hay không.
- Nếu CÓ sub cứng, đo thật SÁT MÉP TRÊN VÀ MÉP DƯỚI CỦA NÉT CHỮ theo % khung hình (1 dòng chữ thường chỉ cao khoảng 4%–6%, ví dụ Y: 63%-68% thay vì lấy rộng 60%-72%; X: từ trái 0% đến phải 100%, Y: từ trên 0% đến dưới 100%).
- BẮT BUỘC trả về ĐÚNG 3 DÒNG sau trong [SUB_INFOR] (không thêm bớt dòng khác):
  Có sub cứng: <Có | Không>
  Tọa độ (% khung hình): <X: ...%-...%, Y: ...%-...% (VD: X: 0%-100%, Y: 63%-68%) | Không có>
  Chính xác: <Có | Không>

QUY CÁCH PHẢN HỒI DUY NHẤT (TIẾNG VIỆT CÓ DẤU 100%):

[PRODUCT]
<Tên sản phẩm hoặc chủ đề ngắn gọn>
[/PRODUCT]

[CATEGORY]
<REVIEW | REJECT_NOT_REVIEW | REJECT_WATERMARK | REJECT_FOREIGN_TEXT>
[/CATEGORY]

[NICHE]
<Điện tử - Công nghệ | Gia dụng - Đời sống | Mỹ phẩm - Làm đẹp | Thời trang - Phụ kiện | Sản phẩm khác | Khác>
[/NICHE]

[TITLE]
<Tên sản phẩm/chủ đề + công dụng hoặc tình huống chính (5-10 từ)>
[/TITLE]

[SRT]
1
00:00:00,200 --> 00:00:03,200
Lời bình mở đầu tự nhiên bám sát nội dung video.
[/SRT]

[COMMENT]
<Bình luận ghim bám sát [SRT] kêu gọi mua [PRODUCT]>
[/COMMENT]

[THUMBNAIL]
1. <Kiểu 1 (6-10 từ, rõ chủ đề + tò mò)>
2. <Kiểu 2 (6-10 từ, khác cấu trúc câu 1)>
3. <Kiểu 3 (6-10 từ, khác cấu trúc câu 1-2)>
[/THUMBNAIL]

[SAN_PHAM]
1. <Từ khóa sản phẩm 1 trên Shopee/TikTok Shop>
[/SAN_PHAM]

[SUB_INFOR]
Có sub cứng: <Có | Không>
Tọa độ (% khung hình): <X: 0%-100%, Y: 66%-71% | Không có>
Chính xác: <Có | Không>
[/SUB_INFOR]""",
    "🌱 Chăm Sóc Cây Cảnh, Hoa Cỏ & Làm Vườn": _build_topic_preset(
        "CHĂM SÓC CÂY CẢNH, HOA CỎ & LÀM VƯỜN",
        "- Nhập vai người có kinh nghiệm trồng và chăm sóc cây cảnh/hoa lan; xưng 'mình/em' - gọi 'các bác / anh chị em chơi cây'.\n"
        "- Tập trung phân tích kỹ thuật cắt tỉa, giá thể, tưới nước, kích rễ/kích hoa, phòng nấm bệnh và lưu ý thực tế.\n"
        "- Lời kết [SRT] kêu gọi lưu video để áp dụng và theo dõi kênh; KHÔNG ép bán hàng nếu video chỉ chia sẻ kinh nghiệm trồng cây.",
    ),
    "🔧 Sửa Chữa Ô Tô, Xe Máy, Máy Tính & Gia Dụng": REPAIR_VEHICLE_PROMPT,
    "💡 Mẹo Vặt & Hướng Dẫn Đời Sống": _build_topic_preset(
        "MẸO VẶT & HƯỚNG DẪN ĐỜI SỐNG",
        "- Nhập vai người chia sẻ mẹo hay đời thường gần gũi; xưng hô đúng tệp đối tượng (chị em / các bà / anh em / các bạn).\n"
        "- Nhấn mạnh sự tiện lợi, nhanh gọn, dễ làm ngay tại nhà, tiết kiệm thời gian và công sức.\n"
        "- Lời kết [SRT] kêu gọi lưu video lại áp dụng ngay và theo dõi kênh xem thêm mẹo hay.",
    ),
}




def sanitize_product_name(product_name: str, niche: str = "", title: str = "") -> str:
    """
    Chuẩn hóa tên sản phẩm cho metadata và hiển thị:
    - Nếu là sản phẩm / công cụ riêng lẻ: giữ tên sản phẩm chính.
    - Nếu là một bộ / combo / set: chuẩn hóa bắt đầu bằng chữ 'Bộ' (ví dụ 'Bộ đinh 100 đinh tán nhựa' -> 'Bộ 100 đinh tán nhựa').
    - Lĩnh vực ô tô: LƯỢC BỎ triệt để từ 'ô tô', 'xe hơi', 'oto' ra khỏi tên sản phẩm (ví dụ 'bạt che kính ô tô' -> 'bạt che kính').
    """
    name = (product_name or "").strip()
    # Loại bỏ ngoặc, dấu nháy, markdown thừa
    name = re.sub(r'^[\[\(\"\'\`\*\#]+|[\]\)\"\'\`\*\#]+$', '', name).strip()
    if not name or name.lower() in ["không có", "khong co", "none", "n/a", "reject"]:
        return "Không có" if name.lower() in ["không có", "khong co"] else name

    # 1. Chuyển combo / set / kit ở đầu thành 'Bộ'
    name = re.sub(r'(?i)^(combo|set)\s+', 'Bộ ', name)

    # 2. Xóa các từ đệm thừa sau chữ 'Bộ':
    # Ví dụ: 'Bộ sản phẩm 100...', 'Bộ combo 100...', 'Bộ set 100...'
    name = re.sub(r'(?i)^bộ\s+(?:sản\s+phẩm|combo|set)\s+', 'Bộ ', name)

    # Xử lý lặp từ sau chữ 'Bộ': Ví dụ 'Bộ đinh 100 đinh tán nhựa' hoặc 'Bộ đinh tán 100 đinh tán nhựa' -> 'Bộ 100 đinh tán nhựa'
    dup_match = re.match(r'(?i)^bộ\s+(.+?)\s+(\d+\s+.*)', name)
    if dup_match:
        prefix_phrase = dup_match.group(1).strip()
        remainder = dup_match.group(2).strip()
        # Tách các từ trong cụm đứng trước số lượng
        prefix_words = [w.lower() for w in prefix_phrase.split() if len(w) > 1]
        remainder_words = [w.lower() for w in remainder.split()]
        # Nếu bất kỳ từ nào của prefix lặp lại trong phần sau số lượng
        if any(w in remainder_words for w in prefix_words):
            name = f"Bộ {remainder}"

    # Nếu bắt đầu bằng số lượng > 1 (ví dụ '100 đinh tán nhựa', '50 móc treo') -> Thêm 'Bộ '
    num_match = re.match(r'^(\d+)\s+(.+)', name)
    if num_match:
        qty = int(num_match.group(1))
        if qty > 1:
            name = f"Bộ {name}"

    # 3. LƯỢC BỎ TỪ 'Ô TÔ', 'XE HƠI', 'OTO' TRONG TÊN SẢN PHẨM
    # Xóa các cụm giới từ: 'dành cho ô tô/xe hơi', 'cho ô tô/xe hơi', 'trên ô tô', 'trong ô tô', 'gắn ô tô', 'lắp ô tô', 'để ô tô'...
    car_phrase_regex = r'(?i)\b(?:dùng\s+)?(?:dành\s+cho|cho|trên|trong|gắn\s+trên|gắn|lắp\s+trên|lắp|vào|để)\s+(?:xe\s+)?(?:ô\s*tô|xe\s*hơi|oto|ô-tô)\b'
    name = re.sub(car_phrase_regex, '', name)

    # Xóa độc lập 'xe ô tô', 'ô tô', 'xe hơi', 'oto'
    car_word_regex = r'(?i)\b(?:xe\s+)?(?:ô\s*tô|xe\s*hơi|oto|ô-tô)\b'
    name = re.sub(car_word_regex, '', name)

    # Dọn dẹp ký tự thừa sau khi cắt từ (dấu gạch nối, phẩy, khoảng trắng)
    name = re.sub(r'\s*[-–—:,/]\s*$', '', name)
    name = re.sub(r'^\s*[-–—:,/]\s*', '', name)
    name = re.sub(r'\s{2,}', ' ', name).strip()

    # Viết hoa chữ cái đầu tiên chuẩn tiếng Việt
    if name:
        if name.lower().startswith('bộ '):
            name = 'Bộ ' + name[3:].strip()
        else:
            name = name[0].upper() + name[1:]

    return name




def sanitize_filename(name: str, max_length: int = 120) -> str:
    """Loại bỏ các ký tự không hợp lệ trên Windows và làm sạch tên file."""
    # Xóa khoảng trắng thừa
    name = name.strip()
    # Loại bỏ các ký tự cấm: \ / : * ? " < > |
    name = re.sub(r'[\\/*?:"<>|]', "", name)
    # Thay thế ký tự xuống dòng hoặc tab
    name = re.sub(r"[\r\n\t]+", " ", name)
    # Rút gọn khoảng trắng
    name = re.sub(r"\s+", " ", name).strip()

    if not name:
        name = "Video_Subtitled_" + time.strftime("%Y%m%d_%H%M%S")

    # Giới hạn độ dài tên file để tránh lỗi hệ điều hành
    if len(name) > max_length:
        name = name[:max_length].rstrip()

    return name


def find_binary(binary_name: str) -> str:
    """
    Tìm đường dẫn binary (ffmpeg, ffprobe) ưu tiên cạnh file .exe / thư mục cài đặt trước,
    sau đó fallback sang PATH hệ thống.
    """
    exe_name = f"{binary_name}.exe" if sys.platform.startswith("win") and not binary_name.endswith(".exe") else binary_name

    # 1. Kiểm tra sys._MEIPASS (PyInstaller runtime directory)
    if hasattr(sys, "_MEIPASS"):
        meipass = Path(sys._MEIPASS)
        for sub in [meipass, meipass / "_internal", meipass / "bin"]:
            p = sub / exe_name
            if p.is_file():
                return str(p)

    # 2. Kiểm tra cạnh sys.executable (khi chạy dưới dạng PyInstaller .exe)
    exe_dir = Path(sys.executable).parent
    for sub in [exe_dir, exe_dir / "_internal", exe_dir / "bin"]:
        p = sub / exe_name
        if p.is_file():
            return str(p)

    # 2. Kiểm tra cạnh file script hiện tại
    script_dir = Path(__file__).resolve().parent
    for sub in [script_dir, script_dir / "bin"]:
        p = sub / exe_name
        if p.is_file():
            return str(p)

    # 3. Fallback theo tên trong PATH
    return binary_name


def safe_delete_path(path: Path | str) -> bool:
    """
    Xóa file hoặc thư mục một cách an toàn bằng cách đưa vào Thùng rác (Recycle Bin) của Windows.
    Nếu không thể đưa vào Recycle Bin (hoặc trên hệ điều hành khác), tự động fallback sang shutil.rmtree / os.remove.
    """
    p = Path(path).resolve()
    if not p.exists():
        return True

    # 1. Thử dùng Windows Shell API để chuyển vào Recycle Bin
    if sys.platform.startswith("win"):
        try:
            import ctypes
            from ctypes import wintypes

            FO_DELETE = 0x0003
            FOF_ALLOWUNDO = 0x0040
            FOF_NOCONFIRMATION = 0x0010
            FOF_SILENT = 0x0004

            class SHFILEOPSTRUCTW(ctypes.Structure):
                _fields_ = [
                    ('hwnd', wintypes.HWND),
                    ('wFunc', wintypes.UINT),
                    ('pFrom', wintypes.LPCWSTR),
                    ('pTo', wintypes.LPCWSTR),
                    ('fFlags', wintypes.WORD),
                    ('fAnyOperationsAborted', wintypes.BOOL),
                    ('hNameMappings', wintypes.LPVOID),
                    ('lpszProgressTitle', wintypes.LPCWSTR)
                ]

            abs_path = str(p) + '\0'
            fileop = SHFILEOPSTRUCTW()
            fileop.wFunc = FO_DELETE
            fileop.pFrom = abs_path
            fileop.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT
            res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(fileop))
            if res == 0 and not p.exists():
                return True
        except Exception:
            pass

    # 2. Fallback sang shutil.rmtree hoặc unlink nếu API thất bại
    try:
        if p.is_dir():
            shutil.rmtree(str(p))
        else:
            p.unlink()
    except Exception:
        pass

    return not p.exists()


CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform.startswith("win") else 0


def get_media_duration(file_path: str) -> Tuple[float, str]:
    """Lấy thời lượng chính xác của video hoặc audio bằng ffprobe."""
    try:
        cmd = [
            find_binary("ffprobe"),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(file_path),
        ]
        out = subprocess.check_output(
            cmd, text=True, stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW
        ).strip()
        sec = float(out)
        mins = int(sec // 60)
        s = int(sec % 60)
        return sec, f"{mins:02d}:{s:02d}"
    except Exception:
        return 0.0, "00:00"


def compress_video_for_ai(
    video_path: str,
    output_preview_path: Optional[str] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> str:
    """
    Nén video sang bản AI Preview siêu nhẹ (480p, 15fps, CRF 30, audio 64kbps mono)
    để Gemini có thể xem trọn vẹn cả hình ảnh lẫn âm thanh, đồng thời upload siêu tốc chỉ mất vài giây
    (Dung lượng giảm từ 100-250MB xuống chỉ còn khoảng 8-15MB cho video 3-5 phút).
    """
    if log_cb:
        log_cb(f"Đang tối ưu video thành bản AI Preview (480p siêu nhẹ): {os.path.basename(video_path)}...")

    video_p = Path(video_path)
    if not video_p.exists():
        raise FileNotFoundError(f"Không tìm thấy file video: {video_path}")

    if output_preview_path is None:
        temp_dir = video_p.parent / "_temp_media"
        temp_dir.mkdir(parents=True, exist_ok=True)
        output_preview_path = str(temp_dir / f"{video_p.stem}_ai_preview.mp4")

    # Scale an toàn: cạnh ngắn 480px, cạnh còn lại chia hết cho 2
    vf_filter = "scale='if(gt(iw,ih),-2,480)':'if(gt(iw,ih),480,-2)':force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2"

    cmd = [
        find_binary("ffmpeg"),
        "-y",
        "-i",
        str(video_p),
        "-vf",
        vf_filter,
        "-r",
        "15",
        "-vcodec",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "32",
        "-acodec",
        "aac",
        "-ar",
        "16000",
        "-ac",
        "1",
        "-b:a",
        "64k",
        "-movflags",
        "+faststart",
        str(output_preview_path),
    ]

    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
        creationflags=CREATE_NO_WINDOW,
    )

    if result.returncode != 0:
        if log_cb:
            log_cb(f"⚠️ Nén video preview thất bại, dùng trực tiếp video gốc...")
        return str(video_p)

    size_bytes = os.path.getsize(output_preview_path)
    orig_bytes = os.path.getsize(str(video_p))
    if size_bytes >= orig_bytes:
        try:
            os.remove(output_preview_path)
        except OSError:
            pass
        if log_cb:
            log_cb(f"Video gốc đã tối ưu ({orig_bytes / (1024 * 1024):.2f} MB), dùng trực tiếp để upload Gemini.")
        return str(video_p)

    if log_cb:
        size_mb = size_bytes / (1024 * 1024)
        orig_mb = orig_bytes / (1024 * 1024)
        log_cb(f"Tối ưu video thành công: {orig_mb:.1f} MB ➔ {size_mb:.2f} MB (sẵn sàng upload Gemini)")

    return output_preview_path


def extract_first_20_seconds_for_text_filter(
    video_path: str,
    log_cb: Optional[Callable[[str], None]] = None,
) -> str:
    """Trích đoạn chuyển động 0–20 giây từ video gốc để AI kiểm tra chữ, không dùng thumbnail."""
    video_p = Path(video_path).resolve()
    if not video_p.is_file():
        raise FileNotFoundError(f"Không tìm thấy video gốc: {video_p}")

    temp_dir = video_p.parent / "_temp_media"
    temp_dir.mkdir(parents=True, exist_ok=True)
    clip_path = temp_dir / f"filter20_{uuid.uuid4().hex}.mp4"

    if log_cb:
        log_cb("Đang trích 20 giây đầu từ video gốc để kiểm tra chữ ngoại ngữ (không dùng thumbnail)...")

    # Chỉ lấy luồng hình ảnh thật, bỏ audio và luồng ảnh bìa/thumbnail gắn trong container.
    vf_filter = "scale=1280:1280:force_original_aspect_ratio=decrease:force_divisible_by=2,fps=15"
    cmd = [
        find_binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(video_p), "-map", "0:V:0", "-t", "20",
        "-vf", vf_filter, "-an", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(clip_path),
    ]
    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
        creationflags=CREATE_NO_WINDOW,
    )
    if result.returncode != 0 or not clip_path.is_file() or clip_path.stat().st_size <= 1024:
        try:
            clip_path.unlink(missing_ok=True)
            if not any(temp_dir.iterdir()):
                temp_dir.rmdir()
        except Exception:
            pass
        detail = result.stderr.strip()[-500:] if result.stderr else "không tạo được đoạn video"
        raise RuntimeError(f"Không thể trích 20 giây đầu từ video gốc để lọc chữ: {detail}")

    duration, _ = get_media_duration(str(clip_path))
    if duration <= 0:
        clip_path.unlink(missing_ok=True)
        if not any(temp_dir.iterdir()):
            temp_dir.rmdir()
        raise RuntimeError("Đoạn video gốc dùng để lọc chữ không có thời lượng hợp lệ.")

    if log_cb:
        log_cb(f"Đã trích đoạn video gốc dài {duration:.1f} giây; AI sẽ kiểm tra toàn bộ đoạn này.")
    return str(clip_path)


def extract_audio(
    video_path: str,
    output_audio_path: Optional[str] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> str:

    """
    Trích xuất âm thanh từ video sang định dạng mp3 tối ưu cho Whisper/Gemini.
    Sử dụng bitrate 64k mono 16kHz để file cực nhẹ, upload siêu tốc.
    """
    if log_cb:
        log_cb(f"Đang trích xuất âm thanh từ: {os.path.basename(video_path)}...")

    video_p = Path(video_path)
    if not video_p.exists():
        raise FileNotFoundError(f"Không tìm thấy file video: {video_path}")

    if output_audio_path is None:
        temp_dir = video_p.parent / "_temp_audio"
        temp_dir.mkdir(parents=True, exist_ok=True)
        output_audio_path = str(temp_dir / f"{video_p.stem}_audio.mp3")

    cmd = [
        find_binary("ffmpeg"),
        "-y",
        "-i",
        str(video_p),
        "-vn",  # Bỏ hình ảnh
        "-acodec",
        "libmp3lame",
        "-ar",
        "16000",  # 16kHz chuẩn giọng nói
        "-ac",
        "1",  # Mono
        "-b:a",
        "64k",  # 64kbps siêu nhẹ
        str(output_audio_path),
    ]

    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
        creationflags=CREATE_NO_WINDOW,
    )

    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg trích xuất âm thanh thất bại: {result.stderr}")

    if log_cb:
        size_mb = os.path.getsize(output_audio_path) / (1024 * 1024)
        log_cb(f"Trích xuất âm thanh thành công ({size_mb:.2f} MB)")

    return output_audio_path


def extract_hd_thumbnail_frame(
    video_path: str,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Optional[str]:
    """
    Trích xuất 1 khung hình sắc nét từ video gốc (HD) làm ảnh tham chiếu sản phẩm thật cho Muse AI.
    """
    video_p = Path(video_path)
    if not video_p.exists():
        return None

    dur_sec, _ = get_media_duration(str(video_p))
    seek_sec = max(1.0, dur_sec * 0.25) if dur_sec > 4 else 0.5

    temp_dir = video_p.parent / "_temp_media"
    temp_dir.mkdir(parents=True, exist_ok=True)
    out_frame = str(temp_dir / f"{video_p.stem}_ref_frame.jpg")

    cmd = [
        find_binary("ffmpeg"),
        "-y",
        "-ss",
        f"{seek_sec:.2f}",
        "-i",
        str(video_p),
        "-vf",
        "thumbnail=n=24",
        "-frames:v",
        "1",
        "-q:v",
        "2",
        out_frame,
    ]
    res = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
        creationflags=CREATE_NO_WINDOW,
    )
    if res.returncode == 0 and os.path.exists(out_frame) and os.path.getsize(out_frame) > 1024:
        if log_cb:
            log_cb(f"Đã trích xuất ảnh khung hình gốc HD làm mẫu sản phẩm: {os.path.basename(out_frame)}")
        return out_frame
    return None


def clean_srt_content(srt_text: str, media_name: str = "") -> str:
    """
    Loại bỏ các nhãn định dạng âm thanh (như 'MP3', '[MP3]', 'audio', v.v.)
    và các tên file media/preview dính vào phụ đề do chip trích dẫn nguồn trên giao diện Gemini Web.
    Đồng thời chuẩn hóa định dạng phụ đề SubRip (.srt).
    """
    if not srt_text:
        return ""

    # 0. Tách số thứ tự nếu bị dính liền vào cuối câu thoại trước timestamp (ví dụ: "cơ mà!2\n00:00:02,500 -->")
    srt_text = re.sub(r"(\d+)\n(\d{1,2}:\d{2}:\d{2}[,\.]\d{3}\s*-->)", r"\n\n\1\n\2", srt_text)

    lines = srt_text.splitlines()
    cleaned_lines = []

    # 1. Danh sách nhãn định dạng / chip nguồn ngắn cần loại bỏ
    ARTIFACT_KEYWORDS = {
        "MP3", "[MP3]", "(MP3)", "AUDIO", "[AUDIO]", "(AUDIO)",
        "M4A", "[M4A]", "WAV", "[WAV]", "AAC", "[AAC]",
        "MP4", "[MP4]", "(MP4)", "ATTACHMENT", "NGUỒN", "[NGUỒN]",
        "SOURCES", "SOURCE", "FILE", "TẬP TIN",
    }

    # 2. Regex nhận diện cả dòng chỉ là tên file media / preview / chip trích dẫn
    # Ví dụ: 235_7601064166723737701_ai_preview_8afe84.mp4, video.mp4, audio.mp3...
    FILE_LINE_PATTERN = re.compile(
        r"^[\s\-_]*(?:[a-zA-Z0-9_\-\.]+\.(?:mp4|mp3|m4a|wav|aac|mov|mkv|webm|avi|flac|ogg)|.*_ai_preview_.*)[\s\-_]*$",
        re.IGNORECASE,
    )

    # 3. Regex xóa tên file media hoặc nhãn MP3 / Audio bị dính vào cuối câu thoại
    TRAILING_ARTIFACT_PATTERN = re.compile(
        r"\s+(?:[\w\-\.]+\.(?:mp4|mp3|m4a|wav|aac|mov|mkv|webm)|[\w\-]+_ai_preview_[\w\-]+(?:\.\w+)?|\[?(?:MP3|AUDIO|M4A|WAV|MP4)\]?)\s*$",
        re.IGNORECASE,
    )

    for line in lines:
        stripped = line.strip()

        # Giữ nguyên dòng rỗng (sẽ được re.sub thu gọn sau)
        if not stripped:
            cleaned_lines.append("")
            continue

        # Bỏ qua nếu dòng chỉ chứa nhãn artifact hoặc tên file media / preview
        if stripped.upper() in ARTIFACT_KEYWORDS:
            continue

        if FILE_LINE_PATTERN.match(stripped):
            continue

        if media_name:
            media_low = media_name.lower()
            stem_low = Path(media_name).stem.lower()
            if media_low in stripped.lower() or (len(stem_low) >= 6 and stripped.lower() == stem_low):
                continue

        # Xóa nhãn MP3 / Audio hoặc tên file ở cuối câu nếu bị dính vào dòng thoại
        line_clean = TRAILING_ARTIFACT_PATTERN.sub("", line).rstrip()

        cleaned_lines.append(line_clean)

    # Nối lại và chuẩn hóa khoảng trống giữa các khối phụ đề
    result = "\n".join(cleaned_lines)
    # Tách lại lần nữa nếu dòng index đứng sát dòng text trước mà không có dòng trống
    result = re.sub(r"([^\n])\n(\d+)\n(\d{1,2}:\d{2}:\d{2}[,\.]\d{3}\s*-->)", r"\1\n\n\2\n\3", result)
    # Loại bỏ nhiều dòng trống liên tiếp (giữ đúng 1 dòng trống phân cách giữa các block SRT)
    result = re.sub(r"\n{3,}", "\n\n", result).strip()

    return result


REFUSAL_KEYWORDS = [
    "mô hình ngôn ngữ",
    "trí tuệ nhân tạo dựa trên văn bản",
    "không thể giúp",
    "không thể trợ giúp",
    "không được thiết kế để",
    "không được lập trình",
    "nằm ngoài mục đích",
    "nằm ngoài khả năng",
    "không có khả năng hiểu",
    "không có thông tin hoặc khả năng",
    "as an ai",
    "language model",
    "i cannot help",
    "i am unable to",
    "không thể hỗ trợ",
    "chính sách an toàn",
    "điều đó nằm ngoài",
    "tôi chỉ là một",
]


def is_refusal_text(text: str) -> bool:
    """Kiểm tra xem nội dung văn bản có chứa câu từ chối phản hồi của AI không."""
    low = text.lower()
    return any(k in low for k in REFUSAL_KEYWORDS)


def has_valid_srt_timestamps(srt_text: str) -> bool:
    """Kiểm tra xem nội dung SRT có chứa ít nhất 1 mốc timestamp chuẩn không."""
    return bool(re.search(r"\d{1,2}:\d{2}:\d{2}[,\.]\d{3}\s*-->\s*\d{1,2}:\d{2}:\d{2}[,\.]\d{3}", srt_text))


def check_srt_issues(content: str, media_name: str = "") -> list[str]:
    """
    Kiểm tra xem nội dung file SRT có chứa các lỗi hay artifact bất thường không.
    Trả về danh sách các lỗi phát hiện được (rỗng nếu file hoàn toàn chuẩn).
    """
    issues = []
    if not content or not content.strip():
        issues.append("File SRT rỗng")
        return issues
    lines = content.splitlines()
    has_ts = False
    has_preview = False
    has_artifact = False
    FILE_LINE_PATTERN = re.compile(
        r"^[\s\-_]*(?:[a-zA-Z0-9_\-\.]+\.(?:mp4|mp3|m4a|wav|aac|mov|mkv|webm|avi|flac|ogg)|.*_ai_preview_.*)[\s\-_]*$",
        re.IGNORECASE,
    )
    TRAILING_ARTIFACT_PATTERN = re.compile(
        r"\s+(?:[\w\-\.]+\.(?:mp4|mp3|m4a|wav|aac|mov|mkv|webm)|[\w\-]+_ai_preview_[\w\-]+(?:\.\w+)?|\[?(?:MP3|AUDIO|M4A|WAV|MP4)\]?)\s*$",
        re.IGNORECASE,
    )
    TIMESTAMP_PATTERN = re.compile(r"\d{1,2}:\d{2}:\d{2}[,\.]\d{3}\s*-->\s*\d{1,2}:\d{2}:\d{2}[,\.]\d{3}")
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if TIMESTAMP_PATTERN.search(stripped):
            has_ts = True
            continue
        if stripped.isdigit():
            continue
        if FILE_LINE_PATTERN.match(stripped) or "_ai_preview_" in stripped.lower():
            has_preview = True
        if TRAILING_ARTIFACT_PATTERN.search(line):
            has_artifact = True
    if not has_ts:
        issues.append("Thiếu mốc thời gian timestamp")
    if has_preview:
        issues.append("Dính tên file preview video")
    if has_artifact:
        issues.append("Dính nhãn đuôi artifact media")
    return issues

def scan_and_fix_srt_directory(
    root_dir: Path | str,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[int, int, list[dict]]:
    """
    Rà soát toàn bộ file .srt trong root_dir và tất cả các thư mục con.
    Tự động phát hiện lỗi và sửa lại bằng clean_srt_content.
    Trả về: (total_scanned, fixed_count, details_list)
    """
    root = Path(root_dir).resolve()
    if not root.exists() or not root.is_dir():
        if log_cb:
            log_cb(f"⚠ Thư mục không tồn tại: {root}")
        return 0, 0, []
    srt_files = list(root.rglob("*.srt"))
    total_scanned = len(srt_files)
    fixed_count = 0
    details = []
    if log_cb:
        log_cb(f"🔍 Bắt đầu rà soát {total_scanned} file SRT trong: {root.name}...")
    for idx, srt_path in enumerate(srt_files, start=1):
        try:
            content = srt_path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            try:
                content = srt_path.read_text(encoding="utf-8", errors="ignore")
            except Exception as e:
                if log_cb:
                    log_cb(f"[{idx}/{total_scanned}] ✘ Không đọc được: {srt_path.name} ({e})")
                continue
        issues = check_srt_issues(content, media_name=srt_path.stem)
        if issues:
            cleaned = clean_srt_content(content, media_name=srt_path.stem)
            try:
                srt_path.write_text(cleaned, encoding="utf-8-sig")
                fixed_count += 1
                issue_str = ", ".join(issues)
                if log_cb:
                    log_cb(f"[{idx}/{total_scanned}] ⚠️ {srt_path.name}: {issue_str} ➔ ✔ Đã sửa xong!")
                details.append({
                    "path": str(srt_path),
                    "name": srt_path.name,
                    "issues": issues,
                    "status": "fixed"
                })
            except Exception as e:
                if log_cb:
                    log_cb(f"[{idx}/{total_scanned}] ✘ Lỗi ghi {srt_path.name}: {e}")
        else:
            details.append({
                "path": str(srt_path),
                "name": srt_path.name,
                "issues": [],
                "status": "ok"
            })
    if log_cb:
        if fixed_count > 0:
            log_cb(f"🎉 Hoàn tất rà soát: Đã phát hiện và sửa sạch {fixed_count}/{total_scanned} file SRT bị lỗi.")
        else:
            log_cb(f"✔ Hoàn tất rà soát: Tất cả {total_scanned} file SRT đều chuẩn đẹp, không có lỗi.")
    return total_scanned, fixed_count, details

def detect_has_hard_sub(sub_infor_text: str) -> bool:
    """Xác định video có sub cứng hay không dựa trên nội dung [SUB_INFOR]."""
    if not sub_infor_text:
        return False
    for line in sub_infor_text.splitlines():
        low = line.strip().lower()
        if "có sub cứng" in low or low.startswith("sub cứng"):
            val = low.split(":", 1)[1].strip() if ":" in low else low
            if any(neg in val for neg in ["không", "khong", "chưa", "chua", "no"]):
                return False
            if any(pos in val for pos in ["có", "yes", "true"]):
                return True
    return False


def parse_gemini_response(text: str, media_name: str = "") -> Tuple[str, str, str, str, str, str, str, str, str]:
    """
    Bóc tách Tiêu đề, Nội dung SRT, Tên sản phẩm, Phân loại (REVIEW/KHAC), Ngành hàng (NICHE), Bình luận (COMMENT), Tiêu đề Thumbnail (THUMBNAIL), Danh sách sản phẩm tìm kiếm (SAN_PHAM) và Thông tin sub cứng (SUB_INFOR).
    Đồng thời kiểm tra tính hợp lệ: phát hiện câu từ chối (refusal) và đảm bảo có timestamp SRT.
    Trả về: (title, srt_content, product_name, category, niche, comment_text, thumbnail_text, products_search_text, sub_infor_text)
    """
    if not text or not text.strip():
        raise RuntimeError("Gemini trả về kết quả rỗng.")

    # 1. Kiểm tra nếu toàn bộ câu trả lời là câu từ chối của AI
    if is_refusal_text(text) and not re.search(r"\d{1,2}:\d{2}:\d{2}[,\.]\d{3}\s*-->", text):
        clean_snippet = text.strip().replace("\n", " ")[:120]
        raise RuntimeError(f"Gemini từ chối xử lý âm thanh này: \"{clean_snippet}...\"")

    product_name = ""
    category = ""
    niche = ""
    title = ""
    comment_text = ""
    thumbnail_text = ""
    products_search_text = ""
    sub_infor_text = ""
    srt_content = ""

    # Tìm [PRODUCT]...[/PRODUCT]
    product_match = re.search(r"\[PRODUCT\]\s*(.*?)\s*\[/PRODUCT\]", text, re.DOTALL | re.IGNORECASE)
    if product_match:
        product_name = product_match.group(1).strip()
        product_name = re.sub(r"[\r\n\t]+", " ", product_name).strip()

    # Tìm [CATEGORY]...[/CATEGORY]
    cat_match = re.search(r"\[CATEGORY\]\s*(.*?)\s*\[/CATEGORY\]", text, re.DOTALL | re.IGNORECASE)
    if cat_match:
        cat_val = cat_match.group(1).strip().upper()
        if any(k in cat_val for k in ["REJECT_WATERMARK", "WATERMARK"]):
            category = "REJECT_WATERMARK"
        elif any(k in cat_val for k in ["REJECT_NOT_REVIEW", "NOT_REVIEW", "NON_REVIEW"]):
            category = "REJECT_NOT_REVIEW"
        elif any(k in cat_val for k in ["REJECT_FOREIGN", "FOREIGN", "NGOẠI NGỮ", "TIẾNG TRUNG"]):
            category = "REJECT_FOREIGN_TEXT"
        elif any(k in cat_val for k in ["REJECT", "LOAI_BO", "LOẠI BỎ"]):
            category = "REJECT_OTHER"
        elif "REVIEW" in cat_val:
            category = "REVIEW"
        elif any(k in cat_val for k in ["KHAC", "KHÁC", "OTHER"]):
            category = "KHAC"
        elif any(w in cat_val.lower() for w in ["sản phẩm", "đánh giá", "giới thiệu", "hướng dẫn", "trải nghiệm", "mẹo vặt", "unbox", "đập hộp"]):
            category = "REVIEW"

    # Tìm [NICHE]...[/NICHE]
    niche_match = re.search(r"\[NICHE\]\s*(.*?)\s*\[/NICHE\]", text, re.DOTALL | re.IGNORECASE)
    if niche_match:
        raw_niche = niche_match.group(1).strip()
        raw_niche_clean = re.sub(r'[\\/*?:"<>|]', "", raw_niche)
        for valid_niche in [
            "Điện tử - Công nghệ", "Gia dụng - Đời sống", "Mỹ phẩm - Làm đẹp",
            "Thời trang - Phụ kiện", "Sản phẩm khác", "Khác"
        ]:
            if valid_niche.lower() in raw_niche_clean.lower():
                niche = valid_niche
                break
        if not niche and len(raw_niche_clean) > 0:
            niche = raw_niche_clean[:30].strip()

    # Tìm [TITLE]...[/TITLE]
    title_match = re.search(r"\[TITLE\]\s*(.*?)\s*\[/TITLE\]", text, re.DOTALL | re.IGNORECASE)
    if title_match:
        title = title_match.group(1).strip()

    # Tìm [COMMENT]...[/COMMENT]
    comment_match = re.search(r"\[COMMENT\]\s*(.*?)\s*\[/COMMENT\]", text, re.DOTALL | re.IGNORECASE)
    if comment_match:
        comment_text = comment_match.group(1).strip()

    # Tìm [THUMBNAIL]...[/THUMBNAIL]
    thumb_match = re.search(r"\[THUMBNAIL\]\s*(.*?)\s*\[/THUMBNAIL\]", text, re.DOTALL | re.IGNORECASE)
    if thumb_match:
        thumbnail_text = thumb_match.group(1).strip()

    # Tìm [SAN_PHAM]...[/SAN_PHAM]
    sp_match = re.search(r"\[SAN_PHAM\]\s*(.*?)\s*\[/SAN_PHAM\]", text, re.DOTALL | re.IGNORECASE)
    if sp_match:
        products_search_text = sp_match.group(1).strip()

    # Tìm [SUB_INFOR]...[/SUB_INFOR]
    sub_match = re.search(r"\[SUB_INFOR\]\s*(.*?)\s*\[/SUB_INFOR\]", text, re.DOTALL | re.IGNORECASE)
    if sub_match:
        sub_infor_text = sub_match.group(1).strip()

    # Tìm [SRT]...[/SRT]
    srt_match = re.search(r"\[SRT\]\s*(.*?)\s*\[/SRT\]", text, re.DOTALL | re.IGNORECASE)
    if srt_match:
        srt_content = srt_match.group(1).strip()
    else:
        # Nếu model không đặt trong tag, thử tìm khối ```srt ... ``` hoặc tìm block có timestamp
        code_block = re.search(r"```(?:srt)?\s*(.*?)\s*```", text, re.DOTALL | re.IGNORECASE)
        if code_block:
            srt_content = code_block.group(1).strip()
        else:
            # Fallback: tìm từ vị trí xuất hiện timestamp đầu tiên
            ts_pos = re.search(r"\d{1,2}:\d{2}:\d{2}[,\.]\d{3}\s*-->", text)
            if ts_pos:
                start_idx = ts_pos.start()
                line_start = text.rfind("\n", 0, start_idx)
                if line_start != -1:
                    srt_content = text[line_start:].strip()
                else:
                    srt_content = text[start_idx:].strip()
            else:
                # Không tìm thấy bất kỳ timestamp nào
                srt_content = text.strip()

    # Nếu Gemini từ chối vì vi phạm tiêu chí (chỉ từ chối khi [CATEGORY] là REJECT_*, hoặc chưa có CATEGORY và không có SRT hợp lệ)
    has_srt_ts = has_valid_srt_timestamps(srt_content)
    is_rejected = category.startswith("REJECT_") or (
        not category and not has_srt_ts and any(k in text.upper() for k in ["REJECT_WATERMARK", "REJECT_FOREIGN_TEXT", "REJECT_NOT_REVIEW"])
    )
    if is_rejected:
        if not category.startswith("REJECT_"):
            if "REJECT_WATERMARK" in text.upper():
                category = "REJECT_WATERMARK"
            elif "REJECT_FOREIGN_TEXT" in text.upper():
                category = "REJECT_FOREIGN_TEXT"
            else:
                category = "REJECT_NOT_REVIEW"
        if not title:
            if category == "REJECT_WATERMARK":
                title = "Phát hiện watermark tác giả trên video"
            elif category == "REJECT_NOT_REVIEW":
                title = "Video không phải review, giới thiệu, hướng dẫn hay mẹo vặt"
            elif category == "REJECT_FOREIGN_TEXT":
                title = "Phát hiện tiêu đề hoặc chú thích ngoại ngữ trên video"
            else:
                title = "Video không đạt yêu cầu"
        title = sanitize_filename(title)
        return title, "", "Không có", category, "Khác", "", "", "", ""

    # Làm sạch nội dung SRT, loại bỏ các nhãn MP3 / Audio artifacts
    srt_content = clean_srt_content(srt_content, media_name=media_name)

    # 2. Kiểm tra tính hợp lệ của SRT: Bắt buộc phải có mốc thời gian timestamp!
    if not has_valid_srt_timestamps(srt_content):
        clean_snippet = text.strip().replace("\n", " ")[:120]
        raise RuntimeError(
            f"Gemini không tạo được phụ đề SRT hợp lệ (thiếu mốc thời gian timestamp).\n"
            f"Nội dung nhận được: \"{clean_snippet}...\""
        )

    # Nếu không tìm thấy title từ tag, lấy dòng đầu tiên hoặc tóm tắt ngắn (trừ các dòng SRT & từ chối)
    if not title:
        lines = [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("[")]
        for line in lines:
            if not re.search(r"\d{2}:\d{2}:\d{2}", line) and not line.isdigit() and not is_refusal_text(line):
                title = line
                break
        if not title:
            title = "Video_Subtitled"

    # 3. Kiểm tra xem title có bị dính câu từ chối không
    if is_refusal_text(title) or len(title) > 100:
        clean_snip = title.strip().replace("\n", " ")[:80]
        raise RuntimeError(f"Tiêu đề không hợp lệ do phản hồi từ chối: \"{clean_snip}...\"")

    # Nếu Gemini đã tạo SRT hợp lệ và không từ chối nhưng thiếu tag [CATEGORY], mặc định là REVIEW
    if not category:
        category = "REVIEW"

    # Làm sạch title
    title = sanitize_filename(title)

    # Heuristic phân loại thông minh nếu chưa có [CATEGORY] từ tag
    if not category:
        no_prod_tokens = {"không có", "không", "none", "n/a", "no", "không rõ", "k có", "ko có", "null", ""}
        is_no_product = not product_name or product_name.strip().lower() in no_prod_tokens
        if not is_no_product and product_name != title:
            category = "REVIEW"
        else:
            review_keywords = [
                "sản phẩm", "trên tay", "đập hộp", "unbox", "đánh giá", "review",
                "giá tiền", "cửa hàng", "mua ở", "link mua", "giỏ hàng", "đặt hàng",
                "trải nghiệm thực tế", "ưu điểm", "nhược điểm", "chất liệu", "thương hiệu",
                "hướng dẫn sử dụng", "công dụng", "chức năng", "bảo hành"
            ]
            text_to_check = (title + " " + srt_content[:500]).lower()
            if any(k in text_to_check for k in review_keywords):
                category = "REVIEW"
            else:
                category = "KHAC"

    # Heuristic xác định niche nếu chưa có
    if not niche:
        if category == "REVIEW":
            check_str = (product_name + " " + title + " " + srt_content[:500]).lower()
            if any(w in check_str for w in ["điện thoại", "tai nghe", "sạc", "laptop", "bàn phím", "chuột", "cáp", "màn hình", "pin", "công nghệ", "camera", "máy ảnh", "ipad", "iphone", "loa", "smartwatch"]):
                niche = "Điện tử - Công nghệ"
            elif any(w in check_str for w in ["bếp", "nồi", "chảo", "hút bụi", "máy xay", "lọc", "gia dụng", "nhà cửa", "đèn", "vệ sinh", "bình giữ nhiệt"]):
                niche = "Gia dụng - Đời sống"
            elif any(w in check_str for w in ["son", "kem", "da", "serum", "mỹ phẩm", "trang điểm", "nước hoa", "chống nắng", "sữa rửa mặt", "skincare"]):
                niche = "Mỹ phẩm - Làm đẹp"
            elif any(w in check_str for w in ["áo", "quần", "giày", "dép", "túi", "balo", "thời trang", "váy", "đồng hồ", "nón", "mũ"]):
                niche = "Thời trang - Phụ kiện"
            else:
                niche = "Sản phẩm khác"
        else:
            niche = "Khác"

    # Nếu chưa có product_name thì lấy theo title (trừ khi là 'Không có')
    if not product_name or is_refusal_text(product_name):
        product_name = title

    # Chuẩn hóa tên sản phẩm chuẩn chính tả, xử lý bộ/set và loại bỏ từ ô tô/xe hơi
    product_name = sanitize_product_name(product_name, niche=niche, title=title)

    if not comment_text or comment_text.lower() in ["không có", "khong co", "none", "n/a"] or is_refusal_text(comment_text):
        comment_text = (
            f"Xem xong clip \"{title}\" thấy tiện thực sự luôn! "
            f"Bác nào đang cần {product_name} dùng chuẩn như trong video thì tham khảo ngay link sản phẩm bên dưới nhé."
        )

    if not thumbnail_text or thumbnail_text.lower() in ["không có", "khong co", "none", "n/a"] or is_refusal_text(thumbnail_text):
        thumbnail_text = (
            f"1. {title}\n"
            f"2. {product_name}: dùng thực tế có ổn không?\n"
            f"3. Mẹo hay với {product_name} ít ai biết"
        )

    if not products_search_text or products_search_text.lower() in ["không có", "khong co", "none", "n/a"] or is_refusal_text(products_search_text):
        products_search_text = f"1. {product_name}"

    if not sub_infor_text or is_refusal_text(sub_infor_text):
        sub_infor_text = (
            "Có sub cứng: Chưa xác định\n"
            "Tọa độ (% khung hình): Không có\n"
            "Chính xác: Không"
        )

    return title, srt_content, product_name, category, niche, comment_text, thumbnail_text, products_search_text, sub_infor_text



def transcribe_and_title(
    api_key: str,
    media_path: str,
    model_name: str = "gemini-2.5-flash",
    custom_prompt: Optional[str] = None,
    log_cb: Optional[Callable[[str], None]] = None,
    return_raw_response: bool = False,
) -> Tuple[str, str, str, str, str, str, str, str, str] | str:
    """
    Gửi file đa phương tiện (video preview hoặc audio) lên Gemini API,
    chờ xử lý hoàn tất và nhận về tiêu đề, nội dung SRT, tên sản phẩm, phân loại và ngành hàng.
    """
    if log_cb:
        log_cb(f"Khởi tạo kết nối Gemini API (Model: {model_name})...")

    client = genai.Client(api_key=api_key, http_options={"timeout": 600000})
    prompt = custom_prompt or DEFAULT_PROMPT

    media_name = os.path.basename(media_path)
    if log_cb:
        log_cb(f"Đang tải file lên Google Files API ({media_name})...")

    uploaded_file = client.files.upload(file=media_path)

    try:
        # Nếu là file video, Google Files API cần vài giây để trích xuất frame từ PROCESSING -> ACTIVE
        file_state_str = getattr(uploaded_file.state, "name", str(uploaded_file.state or "")).upper()
        if "ACTIVE" not in file_state_str:
            if log_cb:
                log_cb(f"Đang đợi Google Gemini xử lý khung hình video (trạng thái: {file_state_str})...")
            wait_start = time.time()
            while "PROCESSING" in file_state_str or "UNSPECIFIED" in file_state_str:
                time.sleep(2)
                uploaded_file = client.files.get(name=uploaded_file.name)
                file_state_str = getattr(uploaded_file.state, "name", str(uploaded_file.state or "")).upper()
                if time.time() - wait_start > 180:
                    raise TimeoutError("Hết thời gian chờ Google Gemini xử lý video (quá 3 phút).")

            if "FAILED" in file_state_str:
                err_detail = getattr(uploaded_file, "error", "Lỗi không xác định từ Google Files API")
                raise RuntimeError(f"Google Gemini xử lý video thất bại: {err_detail}")

        if log_cb:
            log_cb(f"File đã sẵn sàng (ACTIVE). Đang gửi yêu cầu sinh kịch bản và tiêu đề...")

        try:
            response = client.models.generate_content(
                model=model_name,
                contents=[uploaded_file, prompt],
            )
        except Exception as api_err:
            err_low = str(api_err).lower()
            if any(k in err_low for k in ["429", "resource_exhausted", "quota", "rate limit", "too many requests"]):
                raise GeminiQuotaLimitError(f"Gemini API đã đạt giới hạn hạn mức (Quota/Rate Limit): {api_err}") from api_err
            raise

        response_text = response.text or ""
        if not response_text:
            raise RuntimeError("Gemini không trả về nội dung nào.")

        if return_raw_response:
            return response_text

        if log_cb:
            log_cb("Nhận kết quả thành công từ Gemini. Đang xử lý bóc tách...")

        title, srt, product_name, category, niche, comment_text, thumbnail_text, products_search_text, sub_infor_text = parse_gemini_response(response_text)
        return title, srt, product_name, category, niche, comment_text, thumbnail_text, products_search_text, sub_infor_text

    finally:
        # Xóa file đã upload trên Google Cloud để dọn dẹp
        try:
            client.files.delete(name=uploaded_file.name)
            if log_cb:
                log_cb("Đã dọn dẹp file tạm trên Google Gemini Cloud.")
        except Exception:
            pass


def _parse_foreign_text_filter_decision(response_text: str) -> bool:
    """Trả True nếu phản hồi bộ lọc kết luận có tiêu đề/chú thích ngoại ngữ nổi bật."""
    match = re.search(
        r"\[DECISION\]\s*(REJECT_FOREIGN_TEXT|PASS)\s*\[/DECISION\]",
        response_text or "",
        re.IGNORECASE,
    )
    if match:
        return match.group(1).upper() == "REJECT_FOREIGN_TEXT"

    normalized = re.sub(r"[\s`*_]+", "", response_text or "").upper()
    if normalized == "REJECT_FOREIGN_TEXT":
        return True
    if normalized == "PASS":
        return False
    raise RuntimeError(
        "AI lọc tiêu đề ngoại ngữ không trả về kết luận rõ ràng; video được giữ nguyên để tránh xóa nhầm."
    )


def inspect_foreign_text_in_first_20_seconds(
    video_path: str,
    mode: str,
    api_key: Optional[str] = None,
    chrome_port: int = 9222,
    model_name: str = "gemini-2.5-flash",
    force_fresh_tab: bool = False,
    is_cancelled: Optional[Callable[[], bool]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> bool:
    """Dùng kênh AI đang chọn để phân loại riêng video gốc đoạn 0–20 giây, không gửi thumbnail."""
    clip_path = extract_first_20_seconds_for_text_filter(video_path, log_cb=log_cb)
    try:
        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

        if log_cb:
            log_cb("Đang gửi riêng đoạn video gốc cho AI; bộ lọc không đính kèm ảnh thumbnail.")

        if mode == "chrome":
            from chrome_controller import transcribe_via_chrome

            response_text = transcribe_via_chrome(
                media_path=clip_path,
                port=chrome_port,
                custom_prompt=FOREIGN_TEXT_FILTER_PROMPT,
                force_fresh_tab=force_fresh_tab,
                is_cancelled=is_cancelled,
                log_cb=log_cb,
                return_raw_response=True,
            )
        elif mode == "muse":
            from muse_controller import transcribe_via_muse

            response_text = transcribe_via_muse(
                media_path=clip_path,
                port=chrome_port,
                custom_prompt=FOREIGN_TEXT_FILTER_PROMPT,
                force_fresh_tab=force_fresh_tab,
                generate_thumbnail_image=False,
                ref_image_path=None,
                is_cancelled=is_cancelled,
                log_cb=log_cb,
                return_raw_response=True,
            )
        elif mode == "api":
            if not api_key:
                raise ValueError("Cần cung cấp Gemini API Key để lọc tiêu đề ngoại ngữ.")
            response_text = transcribe_and_title(
                api_key=api_key,
                media_path=clip_path,
                model_name=model_name,
                custom_prompt=FOREIGN_TEXT_FILTER_PROMPT,
                log_cb=log_cb,
                return_raw_response=True,
            )
        else:
            raise ValueError(f"Chế độ AI không hỗ trợ lọc chữ ngoại ngữ: {mode}")

        if is_cancelled and is_cancelled():
            raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

        return _parse_foreign_text_filter_decision(str(response_text or ""))
    finally:
        try:
            Path(clip_path).unlink(missing_ok=True)
            temp_dir = Path(clip_path).parent
            if temp_dir.name == "_temp_media" and not any(temp_dir.iterdir()):
                temp_dir.rmdir()
        except Exception:
            pass


def process_single_video(
    video_path: str,
    api_key: Optional[str] = None,
    mode: str = "chrome",
    chrome_port: int = 9222,
    model_name: str = "gemini-2.5-flash",
    media_mode: str = "video",
    custom_prompt: Optional[str] = None,
    rename_video: bool = True,
    create_subfolder: bool = True,
    create_metadata: bool = True,
    metadata_template: Optional[str] = None,
    output_dir: Optional[str] = None,
    keep_temp_audio: bool = False,
    force_fresh_tab: bool = False,
    subdivide_niche: bool = False,
    auto_clean_other: bool = False,
    filter_large_text: bool = True,
    is_cancelled: Optional[Callable[[], bool]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> dict:
    """
    Quy trình hoàn chỉnh cho 1 video:
    0. Nếu bật filter_large_text, AI xem clip gốc 0–20 giây (không dùng thumbnail); chỉ khi kết luận rõ ràng mới đưa video vào Thùng rác và bỏ qua
    1. Trích xuất audio
    2. Gửi qua Chrome Debugging (tab Gemini) hoặc Gemini API để nhận title, srt, tên sản phẩm, phân loại và ngành hàng
    3. Nhận diện nội dung & ngành hàng (nếu subdivide_niche: chia nhỏ theo ngành hàng trong 'Video review')
    4. Tự động xóa dọn dẹp nếu auto_clean_other=True và video là 'Khác'
    5. Tạo thư mục riêng theo title (nếu create_subfolder=True) nằm trong thư mục phân loại
    6. Đổi tên video và di chuyển vào thư mục riêng
    7. Ghi file .srt vào thư mục riêng
    8. Ghi file metadata.txt vào thư mục riêng (nếu create_metadata=True)
    9. Xóa audio tạm
    """
    if is_cancelled and is_cancelled():
        raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

    video_p = Path(video_path).resolve()
    if not video_p.exists():
        raise FileNotFoundError(f"Không tìm thấy file: {video_path}")

    foreign_text_filter_passed = False
    if filter_large_text:
        has_foreign_overlay = inspect_foreign_text_in_first_20_seconds(
            video_path=str(video_p),
            mode=mode,
            api_key=api_key,
            chrome_port=chrome_port,
            model_name=model_name,
            force_fresh_tab=force_fresh_tab,
            is_cancelled=is_cancelled,
            log_cb=log_cb,
        )
        if has_foreign_overlay:
            reason = "Phát hiện tiêu đề hoặc chú thích ngoại ngữ nổi bật trong 20 giây đầu"
            if log_cb:
                log_cb(f"🚫 {reason}: {video_p.name}")
                log_cb("🧹 Đang chuyển video vào Thùng rác và bỏ qua phần tạo kịch bản...")
            safe_delete_path(video_p)
            if video_p.exists():
                raise OSError(f"Không thể chuyển video bị lọc vào Thùng rác; đã dừng để không xử lý nhầm: {video_p}")
            if log_cb:
                log_cb(f"✔ Đã chuyển '{video_p.name}' vào Thùng rác.")
            return {
                "success": True,
                "title": f"[Đã xóa] {video_p.stem}",
                "category": "REJECT_FOREIGN_TEXT",
                "niche": "Khác",
                "category_name": "Đã xóa (Chữ to)",
                "category_dir_name": "Đã tự động xóa",
                "product_name": "Không có",
                "folder_path": "",
                "video_path": "",
                "srt_path": "",
                "metadata_path": "",
                "comment_path": "",
                "thumbnail_path": "",
                "products_path": "",
                "sub_infor_path": "",
                "srt_content": "",
                "auto_cleaned": True,
                "rejected": True,
                "skipped_large_text": True,
            }
        foreign_text_filter_passed = True
    # 1. Chuẩn bị media gửi lên Gemini (Video AI Preview hoặc Audio MP3)
    temp_media = ""
    is_video_media = (media_mode.lower() == "video")
    if is_video_media:
        temp_media = compress_video_for_ai(str(video_p), log_cb=log_cb)
    else:
        temp_media = extract_audio(str(video_p), log_cb=log_cb)

    if is_cancelled and is_cancelled():
        raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")

    # Đo thời lượng thực tế của video / media bằng ffprobe
    dur_sec, dur_str = get_media_duration(temp_media)
    if dur_sec <= 0:
        dur_sec, dur_str = get_media_duration(str(video_p))

    base_prompt = custom_prompt or DEFAULT_PROMPT
    if filter_large_text:
        foreign_filter_context = (
            "BỘ LỌC TIÊU ĐỀ NGOẠI NGỮ: AI đã kiểm tra riêng toàn bộ clip chuyển động 0–20 giây trích từ video gốc, "
            "không dùng thumbnail, và kết luận PASS. Không tự đánh giá lại hay trả REJECT_FOREIGN_TEXT; hãy tiếp tục "
            "phân tích nội dung theo các tiêu chí còn lại.\n\n"
        )
    else:
        foreign_filter_context = (
            "BỘ LỌC TIÊU ĐỀ NGOẠI NGỮ ĐANG TẮT: Không phân loại hoặc từ chối video bằng REJECT_FOREIGN_TEXT. "
            "Chỉ áp dụng các tiêu chí phân loại khác.\n\n"
        )
    if dur_sec > 0:
        is_review_fast_pace = ("REVIEW & BÁN HÀNG" in base_prompt)
        filter_note = (
            " (bộ lọc riêng đã xem clip gốc 0–20 giây và kết luận PASS)."
            if filter_large_text
            else " (bộ lọc chữ ngoại ngữ đang tắt)."
        )
        if is_review_fast_pace:
            duration_header = (
                f"⏱ THỜI LƯỢNG VIDEO: {dur_str} ({int(dur_sec)} giây). "
                f"Viết [SRT] tự nhiên, khớp nhịp hình ảnh từ 00:00:00 đến ~{dur_str}, không khóa cứng số từ hay tốc độ đọc.{filter_note}\n\n"
            )
        else:
            duration_header = (
                f"⏱ THỜI LƯỢNG VIDEO: {dur_str} ({int(dur_sec)} giây). "
                f"KHÔNG cần ép đọc liên tục từ đầu đến cuối; hãy ngắt nghỉ tự nhiên theo từng bước hướng dẫn/thao tác để người xem kịp quan sát hình ảnh.{filter_note}\n\n"
            )
        prompt_to_send = foreign_filter_context + duration_header + base_prompt
        if log_cb:
            log_cb(f"Thời lượng video: {dur_str} ({int(dur_sec)} giây). Đã truyền mốc thời lượng & bộ lọc kiểm tra vào Prompt.")
    else:
        prompt_to_send = foreign_filter_context + base_prompt

    thumb_image_temp_path: Optional[str] = None
    ref_frame_path: Optional[str] = None
    try:
        # 2. Xử lý nhận kịch bản theo mode
        if mode == "chrome":
            from chrome_controller import transcribe_via_chrome
            title, srt_content, product_name, category, niche, comment_text, thumbnail_text, products_search_text, sub_infor_text = transcribe_via_chrome(
                media_path=temp_media,
                port=chrome_port,
                custom_prompt=prompt_to_send,
                force_fresh_tab=force_fresh_tab,
                is_cancelled=is_cancelled,
                log_cb=log_cb,
            )
        elif mode == "muse":
            from muse_controller import transcribe_via_muse
            if create_metadata and is_video_media:
                ref_frame_path = extract_hd_thumbnail_frame(str(video_p), log_cb=log_cb)
            title, srt_content, product_name, category, niche, comment_text, thumbnail_text, products_search_text, sub_infor_text, thumb_image_temp_path = transcribe_via_muse(
                media_path=temp_media,
                port=chrome_port,
                custom_prompt=prompt_to_send,
                force_fresh_tab=force_fresh_tab,
                generate_thumbnail_image=create_metadata,
                ref_image_path=ref_frame_path,
                is_cancelled=is_cancelled,
                log_cb=log_cb,
            )
        else:
            if not api_key:
                raise ValueError("Cần cung cấp API Key khi sử dụng chế độ Gemini API.")
            title, srt_content, product_name, category, niche, comment_text, thumbnail_text, products_search_text, sub_infor_text = transcribe_and_title(
                api_key=api_key,
                media_path=temp_media,
                model_name=model_name,
                custom_prompt=prompt_to_send,
                log_cb=log_cb,
            )

        # XỬ LÝ LOẠI BỎ VÀ XÓA VIDEO KHÔNG ĐẠT YÊU CẦU:
        # 1. Bị từ chối do Watermark, Tiêu đề ngoại ngữ, hoặc Không phải nội dung Review
        # 2. Hoặc phân loại là "KHAC" (không phải review/trải nghiệm sản phẩm)
        if category == "REJECT_FOREIGN_TEXT" and (not filter_large_text or foreign_text_filter_passed):
            raise RuntimeError(
                "Kết quả phân tích kịch bản mâu thuẫn với bộ lọc tiêu đề ngoại ngữ (đang tắt hoặc đã PASS). "
                "Video được giữ nguyên để tránh xóa nhầm; hãy chạy lại hoặc kiểm tra thủ công."
            )

        is_rejected = category.startswith("REJECT_")
        if is_rejected or (category == "KHAC" and auto_clean_other):
            reason_map = {
                "REJECT_WATERMARK": "Phát hiện Watermark / Logo tác giả trên video",
                "REJECT_FOREIGN_TEXT": "Phát hiện tiêu đề hoặc chú thích ngoại ngữ nổi bật trên video",
                "REJECT_NOT_REVIEW": "Nội dung không phải review, giới thiệu, hướng dẫn, trải nghiệm sản phẩm hoặc mẹo vặt",
                "REJECT_OTHER": "Video không đạt tiêu chuẩn yêu cầu",
                "KHAC": "Nội dung không phải review, giới thiệu, hướng dẫn hay mẹo vặt",
            }
            reason = reason_map.get(category, "Video không đạt yêu cầu review")
            if log_cb:
                log_cb(f"🚫 {reason}: {title}")
                log_cb(f"🧹 Đang xóa video '{video_p.name}' khỏi thư mục gốc...")
            safe_delete_path(video_p)
            if log_cb:
                log_cb(f"✔ Đã xóa video '{video_p.name}' thành công!")

            return {
                "success": True,
                "title": f"[Đã xóa] {video_p.stem}",
                "category": category,
                "niche": "Khác",
                "category_name": f"Đã xóa ({reason})",
                "category_dir_name": "Đã tự động xóa",
                "product_name": "Không có",
                "folder_path": "",
                "video_path": "",
                "srt_path": "",
                "metadata_path": "",
                "comment_path": "",
                "thumbnail_path": "",
                "products_path": "",
                "sub_infor_path": "",
                "srt_content": "",
                "auto_cleaned": True,
                "rejected": True,
                "rejected_reason": reason,
            }

        has_hard_sub = detect_has_hard_sub(sub_infor_text)
        sub_folder_name = "Có sub" if has_hard_sub else "Không sub"

        cat_display = f"Review ({sub_folder_name})"
        if log_cb:
            log_cb(f"🏷 Nhận diện nội dung: [{cat_display}] - Ngành hàng: [{niche}] - Sub cứng: [{sub_folder_name}]")

        base_dir = Path(output_dir).resolve() if output_dir else video_p.parent

        if category == "REVIEW":
            if subdivide_niche and niche and niche != "Khác":
                category_dir = base_dir / sub_folder_name / niche
                category_dir_name = f"{sub_folder_name}/{niche}"
            else:
                category_dir = base_dir / sub_folder_name
                category_dir_name = sub_folder_name
        else:
            category_dir = base_dir / "Khác"
            category_dir_name = "Khác"

        with _OUTPUT_LOCK:
            category_dir.mkdir(parents=True, exist_ok=True)

            if log_cb:
                log_cb(f"📁 Chuyển vào thư mục phân loại: '{category_dir_name}'")

            # 3. Tạo thư mục riêng cùng tên với tiêu đề nếu bật create_subfolder
            if create_subfolder:
                item_folder = category_dir / title
                # Tránh trùng lặp tên thư mục nếu đã tồn tại và không phải thư mục gốc
                counter = 1
                while item_folder.exists() and not (item_folder.is_dir() and video_p.parent == item_folder):
                    # Kiểm tra nếu thư mục đã có sẵn file của chính video này
                    if (item_folder / f"{title}{video_p.suffix}").exists() and (item_folder / f"{title}{video_p.suffix}") == video_p:
                        break
                    item_folder = category_dir / f"{title}_{counter}"
                    counter += 1
                item_folder.mkdir(parents=True, exist_ok=True)
                target_dir = item_folder
            else:
                target_dir = category_dir

            ext = video_p.suffix
            base_stem = title if rename_video else video_p.stem
            new_video_name = f"{base_stem}{ext}"
            new_srt_name = f"{base_stem}.srt"

            final_video_path = target_dir / new_video_name
            final_srt_path = target_dir / new_srt_name

            # Tránh trùng lặp tên nếu file đã tồn tại và khác file nguồn
            counter = 1
            while final_video_path.exists() and final_video_path != video_p:
                final_video_path = target_dir / f"{base_stem}_{counter}{ext}"
                final_srt_path = target_dir / f"{base_stem}_{counter}.srt"
                counter += 1

            # Tạo file giữ chỗ để worker song song khác không chọn trùng tên
            final_srt_path.touch()

        # 4. Ghi file SRT (mã hóa utf-8 có BOM để tương thích tốt mọi phần mềm)
        if log_cb:
            log_cb(f"Đang ghi file phụ đề: {final_srt_path.name}...")

        # Làm sạch triệt để lần cuối trước khi ghi đĩa
        srt_content = clean_srt_content(srt_content, media_name=video_p.name)
        with open(final_srt_path, "w", encoding="utf-8-sig") as f:
            f.write(srt_content)

        # 5. Luôn di chuyển video đã xử lý sang thư mục thành phẩm (không để lại ở thư mục gốc)
        if video_p != final_video_path:
            if log_cb:
                log_cb(f"Đang di chuyển video vào thư mục: '{category_dir_name}/{target_dir.name}/{final_video_path.name}'...")
            shutil.move(str(video_p), str(final_video_path))
        else:
            final_video_path = video_p

        # 6. Ghi file metadata.txt, Comment.txt, Thumbnail.txt, Sản phẩm.txt & Subinfor.txt (nếu bật create_metadata)
        metadata_path = None
        comment_path = None
        thumbnail_path = None
        products_path = None
        sub_infor_path = None
        if create_metadata:
            meta_filename = "metadata.txt" if create_subfolder else f"{final_video_path.stem}_metadata.txt"
            meta_file_path = target_dir / meta_filename
            tpl = metadata_template or DEFAULT_METADATA_TEMPLATE
            product_name = sanitize_product_name(product_name, niche=niche, title=title)
            meta_content = tpl.replace("{product_name}", product_name).replace("{title}", title)
            if log_cb:
                log_cb(f"Đang tạo file metadata: {meta_filename} (Sản phẩm: {product_name})...")
            with open(meta_file_path, "w", encoding="utf-8-sig") as f:
                f.write(meta_content)
            metadata_path = str(meta_file_path)

            comment_filename = "Comment.txt" if create_subfolder else f"{final_video_path.stem}_Comment.txt"
            comment_file_path = target_dir / comment_filename
            comment_file_content = (
                f"{comment_text.strip()}\n\n"
                f"Link sản phẩm:\n"
                f"- \n"
                f"- \n"
                f"- "
            )
            if log_cb:
                log_cb(f"Đang tạo file bình luận kêu gọi mua hàng: {comment_filename}...")
            with open(comment_file_path, "w", encoding="utf-8-sig") as f:
                f.write(comment_file_content)
            comment_path = str(comment_file_path)

            thumb_filename = "Thumbnail.txt" if create_subfolder else f"{final_video_path.stem}_Thumbnail.txt"
            thumb_file_path = target_dir / thumb_filename
            if log_cb:
                log_cb(f"Đang tạo file gợi ý tiêu đề thumbnail: {thumb_filename}...")
            with open(thumb_file_path, "w", encoding="utf-8-sig") as f:
                f.write(thumbnail_text)
            thumbnail_path = str(thumb_file_path)

            sp_filename = "Sản phẩm.txt" if create_subfolder else f"{final_video_path.stem}_Sản phẩm.txt"
            sp_file_path = target_dir / sp_filename
            if log_cb:
                log_cb(f"Đang tạo file gợi ý sản phẩm tìm kiếm: {sp_filename}...")
            with open(sp_file_path, "w", encoding="utf-8-sig") as f:
                f.write(products_search_text)
            products_path = str(sp_file_path)

            sub_filename = "Subinfor.txt" if create_subfolder else f"{final_video_path.stem}_Subinfor.txt"
            sub_file_path = target_dir / sub_filename
            if log_cb:
                log_cb(f"Đang tạo file thông tin sub cứng: {sub_filename}...")
            with open(sub_file_path, "w", encoding="utf-8-sig") as f:
                f.write(sub_infor_text)
            sub_infor_path = str(sub_file_path)

        # 7. Lưu ảnh Thumbnail do Muse AI tạo (nếu có)
        thumbnail_image_path = None
        if thumb_image_temp_path and os.path.exists(thumb_image_temp_path):
            img_ext = Path(thumb_image_temp_path).suffix or ".png"
            thumb_img_name = f"Thumbnail{img_ext}" if create_subfolder else f"{final_video_path.stem}_Thumbnail{img_ext}"
            thumb_img_dest = target_dir / thumb_img_name
            shutil.move(str(thumb_image_temp_path), str(thumb_img_dest))
            thumb_image_temp_path = None
            thumbnail_image_path = str(thumb_img_dest)
            if log_cb:
                log_cb(f"🖼 Đã lưu ảnh Thumbnail: {thumb_img_name}")

        if log_cb:
            file_count = (7 if create_metadata else 2) + (1 if thumbnail_image_path else 0)
            log_cb(f"HOÀN THÀNH: Đã lưu {file_count} file vào thư mục '{category_dir_name}/{target_dir.name}'")

        return {
            "success": True,
            "title": title,
            "category": category,
            "niche": niche,
            "category_name": cat_display,
            "category_dir_name": category_dir_name,
            "product_name": product_name,
            "folder_path": str(target_dir),
            "video_path": str(final_video_path),
            "srt_path": str(final_srt_path),
            "metadata_path": metadata_path,
            "comment_path": comment_path,
            "thumbnail_path": thumbnail_path,
            "thumbnail_image_path": thumbnail_image_path,
            "products_path": products_path,
            "sub_infor_path": sub_infor_path,
            "has_hard_sub": has_hard_sub,
            "srt_content": srt_content,
            "auto_cleaned": False,
        }


    finally:
        for tmp_p in (thumb_image_temp_path, ref_frame_path):
            if tmp_p and os.path.exists(tmp_p):
                try:
                    os.remove(tmp_p)
                except Exception:
                    pass
        # Xóa media tạm (chỉ xóa nếu khác video gốc và không bật keep_temp_audio)
        if temp_media and os.path.exists(temp_media) and Path(temp_media).resolve() != video_p:
            if not keep_temp_audio:
                try:
                    os.remove(temp_media)
                    parent_temp = Path(temp_media).parent
                    if parent_temp.name in ["_temp_audio", "_temp_media"] and not any(parent_temp.iterdir()):
                        parent_temp.rmdir()
                except Exception:
                    pass
