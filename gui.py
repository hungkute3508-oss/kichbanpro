import os
import queue
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import List, Optional

from PyQt6.QtCore import (
    QPoint,
    QRect,
    QSize,
    Qt,
    QThread,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import (
    QAction,
    QColor,
    QFont,
    QIcon,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from chrome_controller import is_port_open, launch_chrome_with_debug
from config import load_config, save_config
from core import (
    DEFAULT_METADATA_TEMPLATE,
    DEFAULT_PROMPT,
    PROMPT_PRESETS,
    GeminiQuotaLimitError,
    check_srt_issues,
    process_single_video,
    safe_delete_path,
    scan_and_fix_srt_directory,
)

SUPPORTED_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".wmv", ".ts", ".m4v"}

MODERN_STYLE = """
QMainWindow {
    background-color: #0f172a;
    color: #f8fafc;
    font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
}

QWidget {
    color: #e2e8f0;
    font-size: 13px;
}

QGroupBox {
    border: 1px solid #334155;
    border-radius: 8px;
    margin-top: 12px;
    padding-top: 12px;
    font-weight: 600;
    color: #94a3b8;
    background-color: #1e293b;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 8px;
    background-color: #1e293b;
    border-radius: 4px;
    color: #38bdf8;
}

QLineEdit, QComboBox, QTextEdit {
    background-color: #0f172a;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 7px 10px;
    color: #f8fafc;
    selection-background-color: #6366f1;
}

QLineEdit:focus, QComboBox:focus, QTextEdit:focus {
    border: 1px solid #6366f1;
    background-color: #131d38;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #1e293b;
    border: 1px solid #475569;
    selection-background-color: #4f46e5;
    color: #f8fafc;
}

QPushButton {
    background-color: #334155;
    color: #f8fafc;
    border: 1px solid #475569;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #475569;
    border-color: #64748b;
}

QPushButton:pressed {
    background-color: #1e293b;
}

QPushButton#primaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366f1, stop:1 #8b5cf6);
    color: white;
    font-weight: bold;
    border: none;
    padding: 10px 24px;
    font-size: 14px;
}

QPushButton#primaryBtn:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4f46e5, stop:1 #7c3aed);
}

QPushButton#primaryBtn:disabled {
    background: #334155;
    color: #64748b;
}

QPushButton#chromeBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284c7, stop:1 #0ea5e9);
    color: white;
    font-weight: 600;
    border: none;
}

QPushButton#chromeBtn:hover {
    background: #0369a1;
}

QPushButton#pauseBtn {
    background-color: #d97706;
    color: white;
    font-weight: bold;
    border: none;
    padding: 10px 18px;
}

QPushButton#pauseBtn:hover {
    background-color: #b45309;
}

QPushButton#pauseBtn:disabled {
    background-color: #334155;
    color: #64748b;
}

QPushButton#resumeBtn {
    background-color: #059669;
    color: white;
    font-weight: bold;
    border: none;
    padding: 10px 18px;
}

QPushButton#resumeBtn:hover {
    background-color: #047857;
}

QPushButton#resumeBtn:disabled {
    background-color: #334155;
    color: #64748b;
}

QPushButton#stopBtn {
    background-color: #dc2626;
    color: white;
    font-weight: bold;
    border: none;
    padding: 10px 20px;
}

QPushButton#stopBtn:hover {
    background-color: #b91c1c;
}

QPushButton#stopBtn:disabled {
    background-color: #334155;
    color: #64748b;
}

QPushButton#checkSrtBtn {
    background-color: #0f172a;
    color: #38bdf8;
    border: 1px solid #0284c7;
    padding: 8px 14px;
    border-radius: 6px;
    font-weight: 600;
}

QPushButton#checkSrtBtn:hover {
    background-color: #0284c7;
    color: #ffffff;
    border: 1px solid #38bdf8;
}

QPushButton#checkSrtBtn:disabled {
    background-color: #1e293b;
    color: #64748b;
    border: 1px solid #334155;
}

QPushButton#deleteKhacBtn {
    background-color: #1e293b;
    color: #f87171;
    border: 1px solid #7f1d1d;
    padding: 8px 14px;
    border-radius: 6px;
    font-weight: 600;
}

QPushButton#deleteKhacBtn:hover {
    background-color: #991b1b;
    color: #ffffff;
    border: 1px solid #ef4444;
}

QPushButton#deleteKhacBtn:disabled {
    background-color: #1e293b;
    color: #64748b;
    border: 1px solid #334155;
}

QPushButton#deleteReviewBtn {
    background-color: #1e293b;
    color: #fb923c;
    border: 1px solid #9a3412;
    padding: 8px 14px;
    border-radius: 6px;
    font-weight: 600;
}

QPushButton#deleteReviewBtn:hover {
    background-color: #c2410c;
    color: #ffffff;
    border: 1px solid #f97316;
}

QPushButton#deleteReviewBtn:disabled {
    background-color: #1e293b;
    color: #64748b;
    border: 1px solid #334155;
}

QTableWidget {
    background-color: #0f172a;
    border: 1px solid #334155;
    border-radius: 6px;
    gridline-color: #1e293b;
    color: #f8fafc;
}

QTableWidget::item {
    padding: 6px;
    border-bottom: 1px solid #1e293b;
}

QTableWidget::item:selected {
    background-color: #312e81;
    color: #ffffff;
}

QHeaderView::section {
    background-color: #1e293b;
    color: #94a3b8;
    padding: 8px;
    border: none;
    border-right: 1px solid #334155;
    font-weight: 600;
}

QTabWidget::pane {
    border: 1px solid #334155;
    border-radius: 6px;
    background-color: #1e293b;
}

QTabBar::tab {
    background-color: #0f172a;
    color: #94a3b8;
    padding: 8px 16px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 2px;
}

QTabBar::tab:selected {
    background-color: #1e293b;
    color: #38bdf8;
    font-weight: bold;
}

QProgressBar {
    border: 1px solid #334155;
    border-radius: 6px;
    text-align: center;
    background-color: #0f172a;
    color: #f8fafc;
    font-weight: 600;
}

QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #06b6d4, stop:1 #3b82f6);
    border-radius: 5px;
}

QRadioButton {
    spacing: 8px;
    font-weight: 600;
}

QRadioButton::indicator {
    width: 18px;
    height: 18px;
    border-radius: 9px;
    border: 2px solid #475569;
    background-color: #0f172a;
}

QRadioButton::indicator:checked {
    background-color: #38bdf8;
    border: 2px solid #0284c7;
}

QCheckBox {
    spacing: 8px;
}

QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border-radius: 4px;
    border: 1px solid #475569;
    background-color: #0f172a;
}

QCheckBox::indicator:checked {
    background-color: #6366f1;
    border: 1px solid #6366f1;
}

QScrollBar:vertical {
    border: none;
    background: #0f172a;
    width: 10px;
}

QScrollBar::handle:vertical {
    background: #334155;
    min-height: 20px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background: #475569;
}

QMenu {
    background-color: #1e293b;
    color: #f8fafc;
    border: 1px solid #475569;
    border-radius: 6px;
    padding: 4px;
}

QMenu::item {
    padding: 6px 20px;
    border-radius: 4px;
}

QMenu::item:selected {
    background-color: #4f46e5;
    color: #ffffff;
}

QMenu::separator {
    height: 1px;
    background-color: #334155;
    margin: 4px 8px;
}
"""


class WorkerThread(QThread):
    log_signal = pyqtSignal(str)
    item_updated = pyqtSignal(int, str, str, str, str, str, bool)  # row, status, title, srt_path, category, niche, auto_cleaned
    quota_limit_signal = pyqtSignal(str)
    finished_signal = pyqtSignal()

    def __init__(
        self,
        tasks: List[dict],
        mode: str,
        chrome_port: int,
        api_key: str,
        model_name: str,
        custom_prompt: str,
        rename_video: bool,
        create_subfolder: bool,
        create_metadata: bool,
        metadata_template: str,
        output_dir: Optional[str],
        keep_temp_audio: bool,
        media_mode: str = "video",
        subdivide_niche: bool = False,
        auto_clean_other: bool = False,
        filter_large_text: bool = True,
        chrome_ports: Optional[List[int]] = None,
    ):
        super().__init__()
        self.tasks = tasks
        self.mode = mode
        self.chrome_port = chrome_port
        self.chrome_ports = chrome_ports if chrome_ports else [chrome_port]
        self.api_key = api_key
        self.model_name = model_name
        self.media_mode = media_mode
        self.custom_prompt = custom_prompt
        self.rename_video = rename_video
        self.create_subfolder = create_subfolder
        self.create_metadata = create_metadata
        self.metadata_template = metadata_template
        self.output_dir = output_dir
        self.keep_temp_audio = keep_temp_audio
        self.subdivide_niche = subdivide_niche
        self.auto_clean_other = auto_clean_other
        self.filter_large_text = filter_large_text
        self.is_running = True
        self._pause_event = threading.Event()
        self._pause_event.set()
        self._is_paused = False
        self.stopped_by_quota = False

    def pause(self):
        self._is_paused = True
        self._pause_event.clear()

    def resume(self):
        self._is_paused = False
        self._pause_event.set()

    def is_paused(self) -> bool:
        return self._is_paused

    def stop(self):
        self.is_running = False
        self._is_paused = False
        self._pause_event.set()

    def _process_one_task(self, task_idx: int, task: dict, worker_mode: str, channel_label: str, port_override: Optional[int] = None) -> bool:
        """Xử lý 1 video trên kênh AI chỉ định. Trả về False nếu kênh cần dừng do hết hạn mức/hủy."""
        row = task["row"]
        video_path = task["video_path"]
        filename = os.path.basename(video_path)
        use_port = port_override or self.chrome_port

        self.log_signal.emit(f"\n=======================================================")
        self.log_signal.emit(f"🎬 [{channel_label}] BẮT ĐẦU XỬ LÝ [{task_idx + 1}/{len(self.tasks)}]: {filename}")
        self.log_signal.emit(f"=======================================================")
        self.item_updated.emit(row, f"⏳ [{channel_label}] Đang xử lý...", "", "", "", "", False)

        def log_callback(msg: str):
            self.log_signal.emit(f"[{channel_label} | {filename}] {msg}")

        try:
            need_fresh_tab = (task_idx > 0 and task_idx % 15 == 0)

            result = process_single_video(
                video_path=video_path,
                mode=worker_mode,
                chrome_port=use_port,
                api_key=self.api_key,
                model_name=self.model_name,
                media_mode=self.media_mode,
                custom_prompt=self.custom_prompt,
                rename_video=self.rename_video,
                create_subfolder=self.create_subfolder,
                create_metadata=self.create_metadata,
                metadata_template=self.metadata_template,
                output_dir=self.output_dir,
                keep_temp_audio=self.keep_temp_audio,
                subdivide_niche=self.subdivide_niche,
                auto_clean_other=self.auto_clean_other,
                filter_large_text=self.filter_large_text,
                force_fresh_tab=need_fresh_tab,
                is_cancelled=lambda: not self.is_running,
                log_cb=log_callback,
            )

            if result.get("rejected_reason"):
                r_reason = result["rejected_reason"]
                if "Watermark" in r_reason:
                    status_text = "🚫 Đã xóa (Watermark)"
                elif "ngoại ngữ" in r_reason.lower():
                    status_text = "🚫 Đã xóa (Tiêu đề ngoại ngữ)"
                elif "không phải" in r_reason.lower():
                    status_text = "🚫 Đã xóa (Không phải Review)"
                else:
                    status_text = f"🚫 Đã xóa ({r_reason[:15]})"
            elif result.get("skipped_large_text"):
                status_text = "🚫 Đã xóa (Chữ to)"
            elif result.get("auto_cleaned"):
                status_text = "🧹 Đã dọn dẹp"
            else:
                status_text = "✔ Hoàn thành"

            self.item_updated.emit(
                row,
                status_text,
                result["title"],
                result.get("srt_path", ""),
                result.get("category", "REVIEW"),
                result.get("niche", "Khác"),
                result.get("auto_cleaned", False),
            )
            self.log_signal.emit(f"✔ [{channel_label}] ĐÃ HOÀN TẤT: {result['title']}\n")
            return True

        except GeminiQuotaLimitError as e:
            self.item_updated.emit(row, "⏸ Hết hạn mức (Đổi TK)", "", "", "", "", False)
            self.log_signal.emit("\n" + "=" * 55)
            self.log_signal.emit(f"🛑 KÊNH [{channel_label}] ĐẠT HẠN MỨC (LIMIT)!")
            self.log_signal.emit(f"⚠️ Chi tiết: {e}")
            if self.mode == "parallel":
                self.log_signal.emit(f"👉 Kênh [{channel_label}] sẽ tạm nghỉ, kênh còn lại vẫn tiếp tục xử lý phần video còn lại!")
            else:
                self.stopped_by_quota = True
                self.is_running = False
                self.log_signal.emit(f"👉 Hãy đổi sang tài khoản khác trên Chrome, sau đó bấm '🚀 BẮT ĐẦU XỬ LÝ' để chạy tiếp từ video: {filename}")
                self.quota_limit_signal.emit(str(e))
            self.log_signal.emit("=" * 55 + "\n")
            return False
        except InterruptedError:
            self.item_updated.emit(row, "⏸ Đã dừng", "", "", "", "", False)
            self.log_signal.emit(f"⏹ [{channel_label}] ĐÃ DỪNG TIẾN TRÌNH THEO YÊU CẦU: {filename}\n")
            return False
        except Exception as e:
            self.item_updated.emit(row, f"✘ Lỗi: {e}", "", "", "", "", False)
            self.log_signal.emit(f"✘ [{channel_label}] LỖI VỚI {filename}: {str(e)}\n")
            return True

    def _wait_if_paused(self) -> bool:
        """Chờ nếu đang tạm dừng. Trả về False nếu bị hủy."""
        if not self._pause_event.is_set():
            self.log_signal.emit("⏸ ĐANG TẠM DỪNG: Tiến trình tạm dừng trước video kế tiếp. Đang chờ bạn nhấn '▶ Tiếp Tục'...")
            while not self._pause_event.is_set():
                if not self.is_running:
                    return False
                time.sleep(0.3)
        return self.is_running

    def run(self):
        ports = self.chrome_ports or [self.chrome_port]
        if self.mode in ("chrome", "muse", "parallel") and (self.mode == "parallel" or len(ports) > 1):
            task_queue: queue.Queue = queue.Queue()
            for task_idx, task in enumerate(self.tasks):
                task_queue.put((task_idx, task))

            def worker_loop(worker_mode: str, channel_label: str, port_num: int):
                while self.is_running:
                    if not self._wait_if_paused():
                        break
                    try:
                        task_idx, task = task_queue.get_nowait()
                    except queue.Empty:
                        break
                    try:
                        keep_going = self._process_one_task(task_idx, task, worker_mode, channel_label, port_override=port_num)
                        if not keep_going:
                            break
                    finally:
                        task_queue.task_done()

            workers = []
            for p_num in ports:
                if self.mode in ("chrome", "parallel"):
                    workers.append(("chrome", f"Gemini:{p_num}", p_num))
                if self.mode in ("muse", "parallel"):
                    workers.append(("muse", f"Muse:{p_num}", p_num))

            labels = ", ".join(w[1] for w in workers)
            self.log_signal.emit(f"⚡ KHỞI ĐỘNG {len(workers)} LUỒNG SONG SONG: [{labels}]...")
            threads = []
            for w_mode, w_label, p_num in workers:
                t = threading.Thread(target=worker_loop, args=(w_mode, w_label, p_num), daemon=True)
                t.start()
                threads.append(t)
            for t in threads:
                t.join()
        else:
            channel_label = {"chrome": "Gemini", "muse": "Muse AI", "api": "Gemini API"}.get(self.mode, self.mode)
            for task_idx, task in enumerate(self.tasks):
                if not self.is_running or not self._wait_if_paused():
                    break
                if not self._process_one_task(task_idx, task, self.mode, channel_label):
                    break

        self.finished_signal.emit()


class ThumbnailFixWorker(QThread):
    log_signal = pyqtSignal(str)
    item_updated = pyqtSignal(int, str)  # row, status
    finished_signal = pyqtSignal()

    def __init__(
        self,
        items: List[dict],
        chrome_port: int,
        custom_prompt: str,
        use_title_txt: bool = True,
    ):
        super().__init__()
        self.items = items
        self.chrome_port = chrome_port
        self.custom_prompt = custom_prompt
        self.use_title_txt = use_title_txt
        self.is_running = True

    def stop(self):
        self.is_running = False

    def run(self):
        from muse_controller import fix_thumbnail_via_muse

        for idx, item in enumerate(self.items):
            if not self.is_running:
                break
            row = item["row"]
            img_path = item["image_path"]
            title_hint = item.get("title_hint", "") if self.use_title_txt else ""
            name = os.path.basename(img_path)
            folder_name = os.path.basename(os.path.dirname(img_path))

            self.item_updated.emit(row, "⏳ Đang sửa...")
            self.log_signal.emit(f"\n🖼 [{idx + 1}/{len(self.items)}] Đang sửa ảnh: {folder_name}/{name}")

            def log_cb(msg: str):
                self.log_signal.emit(f"[{folder_name}] {msg}")

            try:
                need_fresh = (idx > 0 and idx % 15 == 0)
                new_path = fix_thumbnail_via_muse(
                    image_path=img_path,
                    port=self.chrome_port,
                    custom_prompt=self.custom_prompt,
                    title_hint=title_hint,
                    log_cb=log_cb,
                    force_fresh_tab=need_fresh,
                    is_cancelled=lambda: not self.is_running,
                )
                self.item_updated.emit(row, "✔ Đã thay thế")
                self.log_signal.emit(f"✔ Đã thay thế xong: {new_path}")
            except InterruptedError:
                self.item_updated.emit(row, "⏸ Đã dừng")
                self.log_signal.emit("⏹ Đã dừng tiến trình sửa thumbnail.")
                break
            except Exception as e:
                self.item_updated.emit(row, f"✘ Lỗi: {str(e)[:40]}")
                self.log_signal.emit(f"✘ Lỗi sửa ảnh {folder_name}/{name}: {e}")

        self.finished_signal.emit()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AI Video Transcriber & Subtitle Auto-Renamer")
        self.resize(1180, 780)
        self.setStyleSheet(MODERN_STYLE)

        self.config = load_config()
        self.worker: Optional[WorkerThread] = None
        self.thumb_worker: Optional[ThumbnailFixWorker] = None
        self.last_completed_dir: Optional[str] = None

        self.setup_ui()
        self.setAcceptDrops(True)
        self.check_chrome_status()

    def setup_ui(self):
        self.root_tabs = QTabWidget()
        self.setCentralWidget(self.root_tabs)

        video_tab = QWidget()
        self.root_tabs.addTab(video_tab, "🎬 Xử Lý Video & Kịch Bản")

        main_layout = QVBoxLayout(video_tab)
        main_layout.setContentsMargins(16, 14, 16, 14)
        main_layout.setSpacing(12)

        # 1. HEADER
        header_layout = QHBoxLayout()
        title_label = QLabel("🎬 AI Video Transcriber & Subtitle Auto-Renamer")
        title_font = QFont("Segoe UI", 16, QFont.Weight.Bold)
        title_label.setFont(title_font)
        title_label.setStyleSheet("color: #38bdf8;")
        header_layout.addWidget(title_label)
        header_layout.addStretch()

        main_layout.addLayout(header_layout)

        # 2. CHẾ ĐỘ XỬ LÝ (CHROME DEBUG vs MUSE AI vs SONG SONG vs GEMINI API)
        mode_group = QGroupBox("Chế Độ Kết Nối AI")
        mode_layout = QVBoxLayout(mode_group)
        mode_layout.setContentsMargins(14, 12, 14, 12)
        mode_layout.setSpacing(10)

        # Mode Selection Radios
        radio_layout = QHBoxLayout()
        self.radio_chrome = QRadioButton("🌐 Chrome Debug (Gemini)")
        self.radio_muse = QRadioButton("🤖 Chrome Debug (Muse AI)")
        self.radio_parallel = QRadioButton("⚡ Song Song (Gemini + Muse AI)")
        self.radio_parallel.setToolTip("Chạy song song 2 tab Gemini và Muse AI trên Chrome Debug để nhân đôi tốc độ xử lý hàng loạt")
        self.radio_api = QRadioButton("🔑 Gemini API Key")

        saved_mode = self.config.get("mode", "chrome")
        if saved_mode == "api":
            self.radio_api.setChecked(True)
        elif saved_mode == "muse":
            self.radio_muse.setChecked(True)
        elif saved_mode == "parallel":
            self.radio_parallel.setChecked(True)
        else:
            self.radio_chrome.setChecked(True)

        self.mode_group_btn = QButtonGroup()
        self.mode_group_btn.addButton(self.radio_chrome)
        self.mode_group_btn.addButton(self.radio_muse)
        self.mode_group_btn.addButton(self.radio_parallel)
        self.mode_group_btn.addButton(self.radio_api)
        self.radio_chrome.toggled.connect(self.on_mode_changed)
        self.radio_muse.toggled.connect(self.on_mode_changed)
        self.radio_parallel.toggled.connect(self.on_mode_changed)

        radio_layout.addWidget(self.radio_chrome)
        radio_layout.addSpacing(15)
        radio_layout.addWidget(self.radio_muse)
        radio_layout.addSpacing(15)
        radio_layout.addWidget(self.radio_parallel)
        radio_layout.addSpacing(15)
        radio_layout.addWidget(self.radio_api)
        radio_layout.addStretch()
        mode_layout.addLayout(radio_layout)

        # Media Mode Selection (Video AI Preview vs Audio MP3)
        media_mode_layout = QHBoxLayout()
        lbl_media_title = QLabel("Dữ liệu gửi AI:")
        lbl_media_title.setStyleSheet("font-weight: 600; color: #38bdf8;")
        self.radio_media_video = QRadioButton("🎬 Đẩy cả Video Preview (Hình ảnh + Âm thanh - Khớp 100% Timeline & Thao tác)")
        self.radio_media_video.setToolTip("Tự động nén video sang bản AI Preview siêu nhẹ (480p, ~8-15MB) để Gemini nhìn rõ thao tác và đọc chữ trên màn hình")
        self.radio_media_audio = QRadioButton("🎵 Chỉ MP3 (Chỉ âm thanh - Siêu tốc)")
        self.radio_media_audio.setToolTip("Chỉ trích xuất âm thanh MP3 nhẹ 1-2MB, không có hình ảnh")

        saved_media_mode = self.config.get("media_mode", "video")
        if saved_media_mode == "audio":
            self.radio_media_audio.setChecked(True)
        else:
            self.radio_media_video.setChecked(True)

        self.media_group_btn = QButtonGroup()
        self.media_group_btn.addButton(self.radio_media_video)
        self.media_group_btn.addButton(self.radio_media_audio)

        media_mode_layout.addWidget(lbl_media_title)
        media_mode_layout.addWidget(self.radio_media_video)
        media_mode_layout.addSpacing(15)
        media_mode_layout.addWidget(self.radio_media_audio)
        media_mode_layout.addStretch()
        mode_layout.addLayout(media_mode_layout)

        # Panel 1: Chrome Debug Options
        self.chrome_panel = QFrame()
        chrome_panel_layout = QHBoxLayout(self.chrome_panel)
        chrome_panel_layout.setContentsMargins(0, 4, 0, 0)
        chrome_panel_layout.setSpacing(10)

        lbl_port = QLabel("Cổng Debug:")
        saved_ports_str = self.config.get("chrome_ports") or str(self.config.get("chrome_port", 9222))
        self.port_input = QLineEdit(saved_ports_str)
        self.port_input.setFixedWidth(150)
        self.port_input.setPlaceholderText("9222, 9223, 9224")
        self.port_input.setToolTip("Nhập 1 hoặc nhiều cổng cách nhau bởi dấu phẩy (VD: 9222, 9223, 9224) để chạy song song nhiều cửa sổ Chrome")

        self.btn_launch_chrome = QPushButton("🚀 Mở Chrome Debug")
        self.btn_launch_chrome.setObjectName("chromeBtn")
        self.btn_launch_chrome.clicked.connect(self.launch_chrome_clicked)

        self.btn_check_chrome = QPushButton("🔌 Kiểm Tra Kết Nối")
        self.btn_check_chrome.clicked.connect(self.check_chrome_status)

        self.lbl_chrome_status = QLabel("Chưa kiểm tra")
        self.lbl_chrome_status.setStyleSheet("color: #94a3b8; font-weight: bold;")

        chrome_panel_layout.addWidget(lbl_port)
        chrome_panel_layout.addWidget(self.port_input)
        chrome_panel_layout.addWidget(self.btn_launch_chrome)
        chrome_panel_layout.addWidget(self.btn_check_chrome)
        chrome_panel_layout.addWidget(self.lbl_chrome_status)
        chrome_panel_layout.addStretch()
        mode_layout.addWidget(self.chrome_panel)

        # Panel 2: Gemini API Options
        self.api_panel = QFrame()
        api_panel_layout = QHBoxLayout(self.api_panel)
        api_panel_layout.setContentsMargins(0, 4, 0, 0)
        api_panel_layout.setSpacing(10)

        api_label = QLabel("API Key:")
        self.api_input = QLineEdit(self.config.get("api_key", ""))
        self.api_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_input.setPlaceholderText("Nhập Google Gemini API Key tại đây...")

        self.btn_toggle_key = QPushButton("👁")
        self.btn_toggle_key.setFixedWidth(40)
        self.btn_toggle_key.clicked.connect(self.toggle_api_visibility)

        self.btn_save_key = QPushButton("💾 Lưu Key")
        self.btn_save_key.clicked.connect(self.save_settings)

        model_label = QLabel("Model:")
        self.model_combo = QComboBox()
        self.model_combo.addItems([
            "gemini-2.5-flash",
            "gemini-2.0-flash",
            "gemini-2.5-pro",
            "gemini-1.5-flash",
        ])
        current_model = self.config.get("model", "gemini-2.5-flash")
        idx = self.model_combo.findText(current_model)
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)

        api_panel_layout.addWidget(api_label)
        api_panel_layout.addWidget(self.api_input, 2)
        api_panel_layout.addWidget(self.btn_toggle_key)
        api_panel_layout.addWidget(self.btn_save_key)
        api_panel_layout.addWidget(model_label)
        api_panel_layout.addWidget(self.model_combo, 1)
        mode_layout.addWidget(self.api_panel)

        main_layout.addWidget(mode_group)
        self.on_mode_changed()

        # 3. MIDDLE: SPLITTER (TABLE & LOGS / SRT PREVIEW)
        splitter = QSplitter(Qt.Orientation.Vertical)

        # File List Section
        top_container = QWidget()
        top_layout = QVBoxLayout(top_container)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(8)

        # Action Toolbar
        action_layout = QHBoxLayout()
        self.btn_add_files = QPushButton("➕ Thêm Video")
        self.btn_add_files.clicked.connect(self.add_video_files)

        self.btn_add_dir = QPushButton("📁 Thêm Cả Thư Mục")
        self.btn_add_dir.clicked.connect(self.add_directory)

        self.btn_clear_list = QPushButton("🗑 Xóa Danh Sách")
        self.btn_clear_list.clicked.connect(self.clear_file_list)

        action_layout.addWidget(self.btn_add_files)
        action_layout.addWidget(self.btn_add_dir)
        action_layout.addWidget(self.btn_clear_list)
        action_layout.addStretch()

        # Output dir selection
        self.chk_custom_out = QCheckBox("Xuất ra thư mục riêng:")
        self.chk_custom_out.setChecked(bool(self.config.get("output_dir")))
        self.chk_custom_out.toggled.connect(self.toggle_output_dir)

        self.output_dir_input = QLineEdit()
        self.output_dir_input.setText(self.config.get("output_dir", ""))
        self.output_dir_input.setEnabled(self.chk_custom_out.isChecked())
        self.output_dir_input.setPlaceholderText("Mặc định lưu cùng thư mục video gốc...")

        self.btn_browse_out = QPushButton("Chọn...")
        self.btn_browse_out.setEnabled(self.chk_custom_out.isChecked())
        self.btn_browse_out.clicked.connect(self.browse_output_dir)

        action_layout.addWidget(self.chk_custom_out)
        action_layout.addWidget(self.output_dir_input)
        action_layout.addWidget(self.btn_browse_out)

        top_layout.addLayout(action_layout)

        # Table List
        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels([
            "Tên File Gốc",
            "Kích Thước",
            "Trạng Thái",
            "Phân Loại",
            "Tiêu Đề Nội Dung (Tên Mới)",
            "Đường Dẫn SRT",
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(0, 220)
        self.table.setColumnWidth(3, 130)
        self.table.setColumnWidth(5, 180)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.show_table_context_menu)
        self.table.itemClicked.connect(self.on_table_item_clicked)
        top_layout.addWidget(self.table)

        # Bottom Area: Tabs (Log Console, SRT Preview, Custom Prompt)
        bottom_container = QWidget()
        bottom_layout = QVBoxLayout(bottom_container)
        bottom_layout.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()

        # Tab 1: Real-time Log
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setStyleSheet("font-family: Consolas, monospace; font-size: 12px; background-color: #090d16;")
        self.tabs.addTab(self.log_text, "📜 Nhật Ký Xử Lý (Log)")

        # Tab 2: SRT Preview
        self.srt_preview = QTextEdit()
        self.srt_preview.setReadOnly(True)
        self.srt_preview.setPlaceholderText("Nội dung kịch bản / file SRT sẽ hiển thị ở đây khi xử lý xong hoặc khi click vào dòng tương ứng trong bảng.")
        self.srt_preview.setStyleSheet("font-family: Consolas, monospace; font-size: 13px; background-color: #090d16; color: #a5f3fc;")
        self.tabs.addTab(self.srt_preview, "📄 Xem Trước Phụ Đề (.srt)")

        # Tab 3: Prompt Editor
        prompt_widget = QWidget()
        p_layout = QVBoxLayout(prompt_widget)

        preset_bar = QHBoxLayout()
        preset_lbl = QLabel("🎯 Chủ đề Prompt:")
        preset_lbl.setStyleSheet("font-weight: bold; color: #38bdf8;")
        self.prompt_preset_combo = QComboBox()
        self.prompt_preset_combo.setToolTip("Preset được lưu ngay khi chọn để Codex dùng cho kịch bản và thumbnail.")
        self._populate_preset_combo()
        self.prompt_preset_combo.currentTextChanged.connect(self.on_preset_changed)

        self.btn_save_preset = QPushButton("💾 Lưu Preset Mới")
        self.btn_save_preset.clicked.connect(self.save_new_preset)

        self.btn_delete_preset = QPushButton("🗑 Xóa Preset")
        self.btn_delete_preset.clicked.connect(self.delete_selected_preset)

        btn_reset_prompt = QPushButton("Khôi phục Mặc Định")
        btn_reset_prompt.clicked.connect(self.reset_current_preset_prompt)

        preset_bar.addWidget(preset_lbl)
        preset_bar.addWidget(self.prompt_preset_combo, 1)
        preset_bar.addWidget(self.btn_save_preset)
        preset_bar.addWidget(self.btn_delete_preset)
        preset_bar.addWidget(btn_reset_prompt)

        self.prompt_edit = QTextEdit()
        saved_preset = self.config.get("prompt_preset", "")
        if saved_preset in PROMPT_PRESETS:
            self.prompt_edit.setText(PROMPT_PRESETS[saved_preset])
        else:
            self.prompt_edit.setText(self.config.get("custom_prompt", DEFAULT_PROMPT))
        self.prompt_edit.setStyleSheet("font-family: Consolas, monospace; font-size: 12px;")

        p_layout.addLayout(preset_bar)
        p_layout.addWidget(self.prompt_edit)
        self.tabs.addTab(prompt_widget, "⚙ Cấu Hình Prompt")
        self._update_delete_preset_btn()

        # Tab 4: Metadata Template Editor
        meta_widget = QWidget()
        m_layout = QVBoxLayout(meta_widget)
        m_label = QLabel("Mẫu nội dung file metadata.txt (Dùng {product_name} để đại diện cho tên sản phẩm được nói đến):")
        self.metadata_edit = QTextEdit()
        self.metadata_edit.setText(self.config.get("metadata_template", DEFAULT_METADATA_TEMPLATE))
        self.metadata_edit.setStyleSheet("font-family: Consolas, monospace; font-size: 13px;")

        btn_reset_meta = QPushButton("Khôi phục Mẫu Mặc Định")
        btn_reset_meta.clicked.connect(lambda: self.metadata_edit.setText(DEFAULT_METADATA_TEMPLATE))

        m_layout.addWidget(m_label)
        m_layout.addWidget(self.metadata_edit)
        m_layout.addWidget(btn_reset_meta, alignment=Qt.AlignmentFlag.AlignRight)
        self.tabs.addTab(meta_widget, "📝 Mẫu File Metadata")

        bottom_layout.addWidget(self.tabs)

        splitter.addWidget(top_container)
        splitter.addWidget(bottom_container)
        splitter.setStretchFactor(0, 6)
        splitter.setStretchFactor(1, 4)

        main_layout.addWidget(splitter)

        # 4. BOTTOM CONTROLS & PROGRESS
        control_frame = QFrame()
        control_layout = QVBoxLayout(control_frame)
        control_layout.setContentsMargins(0, 4, 0, 0)
        control_layout.setSpacing(10)

        # Hàng 1: Các tùy chọn checkbox
        options_layout = QHBoxLayout()
        options_layout.setSpacing(16)

        self.chk_rename_video = QCheckBox("Đổi tên Video theo nội dung")
        self.chk_rename_video.setChecked(self.config.get("rename_video", True))
        self.chk_rename_video.setToolTip("Nếu bỏ tích, file video sẽ giữ nguyên tên cũ và chỉ tạo file SRT có tên mới")

        self.chk_subfolder = QCheckBox("📁 Đưa vào thư mục riêng")
        self.chk_subfolder.setChecked(self.config.get("create_subfolder", True))
        self.chk_subfolder.setToolTip("Tự động tạo thư mục mang tên tiêu đề video và đưa các file thành phẩm vào trong đó (nằm trong thư mục 'Video review' hoặc 'Khác')")

        self.chk_metadata = QCheckBox("📝 Lấy file metadata")
        self.chk_metadata.setChecked(self.config.get("create_metadata", True))
        self.chk_metadata.setToolTip("Tự động tạo file metadata.txt chứa thông tin sản phẩm và hashtag Shopee vào thư mục hoàn thành")

        self.chk_subniche = QCheckBox("🏷 Chia nhỏ theo ngành hàng")
        self.chk_subniche.setChecked(self.config.get("subdivide_niche", False))
        self.chk_subniche.setToolTip("Tự động phân loại Video Review vào các thư mục con theo ngành hàng (Điện tử - Công nghệ, Gia dụng - Đời sống, Mỹ phẩm - Làm đẹp...)")

        self.chk_auto_clean = QCheckBox("🧹 Tự dọn video 'Khác'")
        self.chk_auto_clean.setChecked(self.config.get("auto_clean_other", False))
        self.chk_auto_clean.setToolTip("Tự động chuyển các video phân loại 'Khác' vào Thùng rác (Recycle Bin) ngay sau khi xử lý để tiết kiệm dung lượng ổ cứng")

        self.chk_filter_large_text = QCheckBox("🚫 Lọc tiêu đề/chú thích ngoại ngữ")
        self.chk_filter_large_text.setChecked(self.config.get("filter_large_text", True))
        self.chk_filter_large_text.setToolTip("AI xem clip chuyển động 20 giây đầu trích từ video gốc (không dùng thumbnail), chú ý cả chữ xuất hiện từ giây 5–20. Chỉ chuyển video vào Thùng rác khi xác nhận rõ tiêu đề/banner hoặc chú thích ngoại ngữ nổi bật; phụ đề lời thoại nhỏ ở đáy màn hình vẫn được giữ.")

        self.chk_keep_audio = QCheckBox("Giữ lại mp3 tạm")
        self.chk_keep_audio.setChecked(self.config.get("keep_temp_audio", False))

        options_layout.addWidget(self.chk_rename_video)
        options_layout.addWidget(self.chk_subfolder)
        options_layout.addWidget(self.chk_metadata)
        options_layout.addWidget(self.chk_subniche)
        options_layout.addWidget(self.chk_auto_clean)
        options_layout.addWidget(self.chk_filter_large_text)
        options_layout.addWidget(self.chk_keep_audio)
        options_layout.addStretch()
        control_layout.addLayout(options_layout)

        # Hàng 2: Các nút hành động
        btns_layout = QHBoxLayout()
        btns_layout.setSpacing(10)

        self.btn_open_folder = QPushButton("📂 Mở Thư Mục Tổng")
        self.btn_open_folder.clicked.connect(self.open_output_folder)

        self.btn_check_srt = QPushButton("🔍 Kiểm Tra & Sửa Lỗi SRT")
        self.btn_check_srt.setObjectName("checkSrtBtn")
        self.btn_check_srt.setToolTip("Tự động rà soát tất cả file SRT trong các thư mục con của thư mục tổng để tìm và sửa sạch các file bị lỗi.")
        self.btn_check_srt.clicked.connect(self.check_and_fix_srt_action)

        self.btn_delete_khac = QPushButton("🗑 Xóa Thư Mục \"Khác\"")
        self.btn_delete_khac.setObjectName("deleteKhacBtn")
        self.btn_delete_khac.setToolTip("Chuyển toàn bộ thư mục 'Khác' vào Thùng rác Windows (Recycle Bin) để dọn dẹp các video không phải review sản phẩm")
        self.btn_delete_khac.clicked.connect(self.delete_khac_folder)

        self.btn_delete_review = QPushButton("🗑 Xóa Thư Mục \"Video review\"")
        self.btn_delete_review.setObjectName("deleteReviewBtn")
        self.btn_delete_review.setToolTip("Chuyển toàn bộ thư mục 'Video review' vào Thùng rác Windows (Recycle Bin)")
        self.btn_delete_review.clicked.connect(self.delete_review_folder)

        btns_layout.addWidget(self.btn_open_folder)
        btns_layout.addWidget(self.btn_check_srt)
        btns_layout.addWidget(self.btn_delete_khac)
        btns_layout.addWidget(self.btn_delete_review)
        btns_layout.addStretch()

        self.btn_pause = QPushButton("⏸ Tạm Dừng")
        self.btn_pause.setObjectName("pauseBtn")
        self.btn_pause.setEnabled(False)
        self.btn_pause.clicked.connect(self.toggle_pause)

        self.btn_stop = QPushButton("⛔ Dừng Lại")
        self.btn_stop.setObjectName("stopBtn")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_processing)

        self.btn_start = QPushButton("🚀 BẮT ĐẦU XỬ LÝ")
        self.btn_start.setObjectName("primaryBtn")
        self.btn_start.clicked.connect(self.start_processing)

        btns_layout.addWidget(self.btn_pause)
        btns_layout.addWidget(self.btn_stop)
        btns_layout.addWidget(self.btn_start)

        control_layout.addLayout(btns_layout)
        main_layout.addWidget(control_frame)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setValue(0)
        main_layout.addWidget(self.progress_bar)

        self._setup_thumbnail_fix_tab()

    def _setup_thumbnail_fix_tab(self):
        """Thiết lập tab riêng để quét và sửa hàng loạt ảnh Thumbnail bằng Muse AI."""
        from muse_controller import DEFAULT_THUMBNAIL_FIX_PROMPT

        thumb_tab = QWidget()
        self.root_tabs.addTab(thumb_tab, "🖼 Sửa Ảnh Thumbnail (Muse AI)")
        layout = QVBoxLayout(thumb_tab)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # 1. Chọn thư mục tổng
        dir_group = QGroupBox("Thư Mục Tổng Chứa Video / Ảnh Thumbnail")
        dir_layout = QHBoxLayout(dir_group)
        dir_layout.setSpacing(10)

        self.thumb_dir_input = QLineEdit()
        self.thumb_dir_input.setPlaceholderText("Chọn thư mục tổng (tool sẽ tự quét toàn bộ ảnh Thumbnail.* bên trong các thư mục con)...")

        self.btn_thumb_browse = QPushButton("📁 Chọn Thư Mục Tổng...")
        self.btn_thumb_browse.clicked.connect(self.browse_thumb_dir)

        self.btn_thumb_scan = QPushButton("🔍 Quét Ảnh Thumbnail")
        self.btn_thumb_scan.setObjectName("chromeBtn")
        self.btn_thumb_scan.clicked.connect(self.scan_thumb_dir)

        dir_layout.addWidget(self.thumb_dir_input, 1)
        dir_layout.addWidget(self.btn_thumb_browse)
        dir_layout.addWidget(self.btn_thumb_scan)
        layout.addWidget(dir_group)

        # 2. Bảng danh sách ảnh + Khung Prompt & Log
        splitter = QSplitter(Qt.Orientation.Vertical)

        self.thumb_table = QTableWidget()
        self.thumb_table.setColumnCount(4)
        self.thumb_table.setHorizontalHeaderLabels([
            "Thư Mục / Tên Ảnh",
            "Kích Thước",
            "Tiêu Đề Gợi Ý (Thumbnail.txt)",
            "Trạng Thái",
        ])
        self.thumb_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.thumb_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.thumb_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.thumb_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.thumb_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.thumb_table.itemDoubleClicked.connect(self.open_thumb_item_folder)
        splitter.addWidget(self.thumb_table)

        bottom_box = QWidget()
        bottom_l = QHBoxLayout(bottom_box)
        bottom_l.setContentsMargins(0, 0, 0, 0)
        bottom_l.setSpacing(10)

        # Prompt sửa ảnh
        prompt_box = QGroupBox("Prompt Sửa Ảnh Thumbnail (Muse AI)")
        p_l = QVBoxLayout(prompt_box)
        self.thumb_prompt_edit = QTextEdit()
        self.thumb_prompt_edit.setText(DEFAULT_THUMBNAIL_FIX_PROMPT)
        self.thumb_prompt_edit.setStyleSheet("font-family: Consolas, monospace; font-size: 12px;")

        p_btn_row = QHBoxLayout()
        self.chk_thumb_use_txt = QCheckBox("Tự đọc tiêu đề số 1 từ file Thumbnail.txt cùng thư mục (nếu có)")
        self.chk_thumb_use_txt.setChecked(True)
        btn_reset_thumb_prompt = QPushButton("Khôi phục Prompt Mặc Định")
        btn_reset_thumb_prompt.clicked.connect(lambda: self.thumb_prompt_edit.setText(DEFAULT_THUMBNAIL_FIX_PROMPT))
        p_btn_row.addWidget(self.chk_thumb_use_txt)
        p_btn_row.addStretch()
        p_btn_row.addWidget(btn_reset_thumb_prompt)

        p_l.addWidget(self.thumb_prompt_edit)
        p_l.addLayout(p_btn_row)

        # Log sửa ảnh
        log_box = QGroupBox("Nhật Ký Sửa Ảnh")
        l_l = QVBoxLayout(log_box)
        self.thumb_log = QTextEdit()
        self.thumb_log.setReadOnly(True)
        self.thumb_log.setStyleSheet("font-family: Consolas, monospace; font-size: 12px; background-color: #090d16;")
        l_l.addWidget(self.thumb_log)

        bottom_l.addWidget(prompt_box, 3)
        bottom_l.addWidget(log_box, 2)
        splitter.addWidget(bottom_box)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 5)
        layout.addWidget(splitter, 1)

        # 3. Nút điều khiển
        btn_row = QHBoxLayout()
        self.lbl_thumb_count = QLabel("Chưa quét ảnh nào.")
        self.lbl_thumb_count.setStyleSheet("color: #94a3b8; font-weight: bold;")

        self.btn_thumb_stop = QPushButton("⛔ Dừng Lại")
        self.btn_thumb_stop.setObjectName("stopBtn")
        self.btn_thumb_stop.setEnabled(False)
        self.btn_thumb_stop.clicked.connect(self.stop_thumb_fixing)

        self.btn_thumb_start = QPushButton("🚀 BẮT ĐẦU SỬA THUMBNAIL HÀNG LOẠT")
        self.btn_thumb_start.setObjectName("primaryBtn")
        self.btn_thumb_start.clicked.connect(self.start_thumb_fixing)

        btn_row.addWidget(self.lbl_thumb_count)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_thumb_stop)
        btn_row.addWidget(self.btn_thumb_start)
        layout.addLayout(btn_row)

    def browse_thumb_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Chọn Thư Mục Tổng Chứa Ảnh Thumbnail")
        if d:
            self.thumb_dir_input.setText(d)
            self.scan_thumb_dir()

    def _read_first_title_hint(self, folder: Path, img_stem: str) -> str:
        """Đọc gợi ý tiêu đề số 1 từ Thumbnail.txt (hoặc <stem>.txt) trong cùng thư mục."""
        candidates = [folder / "Thumbnail.txt", folder / f"{img_stem}.txt"]
        for cand in candidates:
            if cand.is_file():
                try:
                    lines = [ln.strip() for ln in cand.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
                    if lines:
                        first = lines[0]
                        if len(first) > 2 and first[0].isdigit() and first[1] in (".", ")"):
                            first = first[2:].strip()
                        return first
                except Exception:
                    pass
        return ""

    def scan_thumb_dir(self):
        root_str = self.thumb_dir_input.text().strip()
        if not root_str or not os.path.isdir(root_str):
            QMessageBox.warning(self, "Thư mục không hợp lệ", "Vui lòng chọn thư mục tổng hợp lệ trước khi quét!")
            return

        root_p = Path(root_str)
        img_exts = {".png", ".jpg", ".jpeg", ".webp"}
        found = []
        for p in sorted(root_p.rglob("*")):
            if p.is_file() and p.suffix.lower() in img_exts:
                stem_low = p.stem.lower()
                if stem_low == "thumbnail" or stem_low.endswith("_thumbnail"):
                    found.append(p)

        self.thumb_table.setRowCount(0)
        for p in found:
            row = self.thumb_table.rowCount()
            self.thumb_table.insertRow(row)
            rel_display = f"{p.parent.name}/{p.name}"
            size_kb = p.stat().st_size / 1024.0
            hint = self._read_first_title_hint(p.parent, p.stem)

            item_name = QTableWidgetItem(rel_display)
            item_name.setData(Qt.ItemDataRole.UserRole, str(p))
            item_name.setToolTip(str(p))

            item_size = QTableWidgetItem(f"{size_kb:.1f} KB")
            item_hint = QTableWidgetItem(hint or "(Không có)")
            item_status = QTableWidgetItem("Sẵn sàng")

            self.thumb_table.setItem(row, 0, item_name)
            self.thumb_table.setItem(row, 1, item_size)
            self.thumb_table.setItem(row, 2, item_hint)
            self.thumb_table.setItem(row, 3, item_status)

        self.lbl_thumb_count.setText(f"Tìm thấy {len(found)} ảnh Thumbnail.")
        self.thumb_log.append(f"🔍 Đã quét {root_p}: tìm thấy {len(found)} ảnh Thumbnail.")

    def open_thumb_item_folder(self, item):
        row = item.row()
        name_item = self.thumb_table.item(row, 0)
        if name_item:
            p = name_item.data(Qt.ItemDataRole.UserRole)
            if p and os.path.exists(p):
                os.startfile(os.path.dirname(p))

    def start_thumb_fixing(self):
        if self.thumb_table.rowCount() == 0:
            QMessageBox.information(self, "Danh sách trống", "Vui lòng chọn thư mục tổng và quét ảnh Thumbnail trước!")
            return

        try:
            chrome_port = int(self.port_input.text().strip() or "9222")
        except ValueError:
            chrome_port = 9222

        if not is_port_open(chrome_port):
            QMessageBox.warning(
                self,
                "Chrome Debug Chưa Mở",
                f"Cổng Chrome Debug ({chrome_port}) chưa mở.\nHãy mở Chrome Debug và đăng nhập sẵn https://muse.ai/ trước nhé!",
            )
            return

        items = []
        for r in range(self.thumb_table.rowCount()):
            status_txt = self.thumb_table.item(r, 3).text()
            if "Đã thay thế" in status_txt:
                continue
            img_path = self.thumb_table.item(r, 0).data(Qt.ItemDataRole.UserRole)
            hint = self.thumb_table.item(r, 2).text()
            if hint == "(Không có)":
                hint = ""
            items.append({"row": r, "image_path": img_path, "title_hint": hint})

        if not items:
            QMessageBox.information(self, "Hoàn tất", "Tất cả ảnh Thumbnail trong danh sách đã được sửa xong!")
            return

        self.btn_thumb_start.setEnabled(False)
        self.btn_thumb_stop.setEnabled(True)
        self.btn_thumb_browse.setEnabled(False)
        self.btn_thumb_scan.setEnabled(False)

        self.thumb_worker = ThumbnailFixWorker(
            items=items,
            chrome_port=chrome_port,
            custom_prompt=self.thumb_prompt_edit.toPlainText().strip(),
            use_title_txt=self.chk_thumb_use_txt.isChecked(),
        )
        self.thumb_worker.log_signal.connect(lambda m: self.thumb_log.append(m))
        self.thumb_worker.item_updated.connect(self.on_thumb_item_updated)
        self.thumb_worker.finished_signal.connect(self.on_thumb_finished)
        self.thumb_worker.start()

    def stop_thumb_fixing(self):
        if self.thumb_worker and self.thumb_worker.isRunning():
            self.thumb_worker.stop()
            self.btn_thumb_stop.setEnabled(False)
            self.thumb_log.append("⏳ Đang dừng sửa thumbnail...")

    @pyqtSlot(int, str)
    def on_thumb_item_updated(self, row: int, status: str):
        if row < self.thumb_table.rowCount():
            st_item = self.thumb_table.item(row, 3)
            if st_item:
                st_item.setText(status)
                if "Đã thay thế" in status:
                    st_item.setForeground(QColor("#4ade80"))
                elif "Lỗi" in status:
                    st_item.setForeground(QColor("#f87171"))
                elif "Đang sửa" in status:
                    st_item.setForeground(QColor("#38bdf8"))

    @pyqtSlot()
    def on_thumb_finished(self):
        self.btn_thumb_start.setEnabled(True)
        self.btn_thumb_stop.setEnabled(False)
        self.btn_thumb_browse.setEnabled(True)
        self.btn_thumb_scan.setEnabled(True)
        self.thumb_log.append("🎉 Đã hoàn tất phiên sửa ảnh Thumbnail!")

    def _selected_mode(self) -> str:
        if self.radio_muse.isChecked():
            return "muse"
        if self.radio_parallel.isChecked():
            return "parallel"
        if self.radio_api.isChecked():
            return "api"
        return "chrome"

    def on_mode_changed(self):
        uses_chrome = self._selected_mode() in ("chrome", "muse", "parallel")
        self.chrome_panel.setVisible(uses_chrome)
        self.api_panel.setVisible(not uses_chrome)

    def _parse_chrome_ports(self) -> List[int]:
        raw = (self.port_input.text() or "").strip()
        ports = []
        for part in raw.replace(";", ",").split(","):
            part = part.strip()
            if part.isdigit():
                p = int(part)
                if 1024 <= p <= 65535 and p not in ports:
                    ports.append(p)
        return ports or [9222]

    def check_chrome_status(self):
        ports = self._parse_chrome_ports()
        open_ports = [str(p) for p in ports if is_port_open(p)]
        if len(open_ports) == len(ports):
            self.lbl_chrome_status.setText(f"✔ Đã kết nối: {', '.join(open_ports)}")
            self.lbl_chrome_status.setStyleSheet("color: #4ade80; font-weight: bold;")
        elif open_ports:
            closed = [str(p) for p in ports if str(p) not in open_ports]
            self.lbl_chrome_status.setText(f"⚠ Mở: {', '.join(open_ports)} | Chưa mở: {', '.join(closed)}")
            self.lbl_chrome_status.setStyleSheet("color: #fbbf24; font-weight: bold;")
        else:
            self.lbl_chrome_status.setText(f"✘ Chưa kết nối Chrome ({', '.join(map(str, ports))})")
            self.lbl_chrome_status.setStyleSheet("color: #f87171; font-weight: bold;")

    def launch_chrome_clicked(self):
        ports = self._parse_chrome_ports()
        self.append_log(f"Đang mở Chrome Debug tại các cổng: {', '.join(map(str, ports))}...")

        def log_cb(m):
            self.append_log(m)

        opened = []
        failed = []
        for port in ports:
            if is_port_open(port):
                opened.append(str(port))
                continue
            if launch_chrome_with_debug(port=port, log_cb=log_cb):
                opened.append(str(port))
            else:
                failed.append(str(port))

        self.check_chrome_status()
        if not failed:
            QMessageBox.information(
                self,
                "Chrome Sẵn Sàng",
                f"Đã mở Chrome tại cổng: {', '.join(opened)}.\n"
                "Hãy đăng nhập sẵn Gemini / Muse AI trên các cửa sổ Chrome vừa mở nhé!",
            )
        else:
            QMessageBox.warning(
                self,
                "Không thể mở hết Chrome",
                f"Mở được: {', '.join(opened) or 'Không có'}\nKhông mở được: {', '.join(failed)}",
            )

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls()]
        for p in paths:
            path_obj = Path(p)
            if path_obj.is_file() and path_obj.suffix.lower() in SUPPORTED_EXTS:
                self.add_video_to_table(str(path_obj))
            elif path_obj.is_dir():
                self.add_directory_videos(str(path_obj))

    def toggle_api_visibility(self):
        if self.api_input.echoMode() == QLineEdit.EchoMode.Password:
            self.api_input.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_toggle_key.setText("🔒")
        else:
            self.api_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.btn_toggle_key.setText("👁")

    def toggle_output_dir(self, checked: bool):
        self.output_dir_input.setEnabled(checked)
        self.btn_browse_out.setEnabled(checked)

    def browse_output_dir(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Chọn thư mục xuất")
        if dir_path:
            self.output_dir_input.setText(dir_path)

    def save_settings(self):
        self.config["mode"] = self._selected_mode()
        ports = self._parse_chrome_ports()
        self.config["chrome_port"] = ports[0]
        self.config["chrome_ports"] = ", ".join(map(str, ports))
        self.config["api_key"] = self.api_input.text().strip()
        self.config["model"] = self.model_combo.currentText()
        self.config["media_mode"] = "video" if self.radio_media_video.isChecked() else "audio"
        self.config["rename_video"] = self.chk_rename_video.isChecked()
        self.config["create_subfolder"] = self.chk_subfolder.isChecked()
        self.config["create_metadata"] = self.chk_metadata.isChecked()
        self.config["subdivide_niche"] = self.chk_subniche.isChecked()
        self.config["auto_clean_other"] = self.chk_auto_clean.isChecked()
        self.config["filter_large_text"] = self.chk_filter_large_text.isChecked()
        self.config["keep_temp_audio"] = self.chk_keep_audio.isChecked()

        self.config["output_dir"] = self.output_dir_input.text().strip() if self.chk_custom_out.isChecked() else ""
        self.config["prompt_preset"] = self.prompt_preset_combo.currentText()
        self.config["custom_prompt"] = self.prompt_edit.toPlainText().strip()
        save_config(self.config)
        QMessageBox.information(self, "Thành Công", "Đã lưu cài đặt!")

    def _populate_preset_combo(self):
        self.prompt_preset_combo.blockSignals(True)
        self.prompt_preset_combo.clear()
        for name in PROMPT_PRESETS.keys():
            self.prompt_preset_combo.addItem(name)
        for name in (self.config.get("custom_presets") or {}).keys():
            if name not in PROMPT_PRESETS:
                self.prompt_preset_combo.addItem(name)
        saved_preset = self.config.get("prompt_preset", "🤖 Tự động nhận diện (Đa chủ đề)")
        idx = self.prompt_preset_combo.findText(saved_preset)
        if idx >= 0:
            self.prompt_preset_combo.setCurrentIndex(idx)
        self.prompt_preset_combo.blockSignals(False)

    def _update_delete_preset_btn(self):
        name = self.prompt_preset_combo.currentText()
        self.btn_delete_preset.setEnabled(name not in PROMPT_PRESETS and bool(name))

    def on_preset_changed(self, name: str):
        self._update_delete_preset_btn()
        if name in PROMPT_PRESETS:
            self.prompt_edit.setText(PROMPT_PRESETS[name])
        else:
            custom_map = self.config.get("custom_presets") or {}
            if name in custom_map:
                self.prompt_edit.setText(custom_map[name])
        self.config["prompt_preset"] = name
        self.config["custom_prompt"] = self.prompt_edit.toPlainText().strip()
        save_config(self.config)

    def reset_current_preset_prompt(self):
        name = self.prompt_preset_combo.currentText()
        if name in PROMPT_PRESETS:
            self.prompt_edit.setText(PROMPT_PRESETS[name])
        else:
            self.prompt_edit.setText(DEFAULT_PROMPT)
        self.config["prompt_preset"] = name
        self.config["custom_prompt"] = self.prompt_edit.toPlainText().strip()
        save_config(self.config)

    def save_new_preset(self):
        name, ok = QInputDialog.getText(self, "Lưu Preset Prompt Mới", "Nhập tên chủ đề Preset (vd: Thú cưng, Nấu ăn):")
        name = (name or "").strip()
        if not ok or not name:
            return
        if name in PROMPT_PRESETS:
            QMessageBox.warning(self, "Trùng tên mặc định", "Tên này trùng với Preset hệ thống, vui lòng chọn tên khác!")
            return
        custom_map = self.config.setdefault("custom_presets", {})
        custom_map[name] = self.prompt_edit.toPlainText().strip()
        self.config["prompt_preset"] = name
        self.config["custom_prompt"] = custom_map[name]
        save_config(self.config)
        self._populate_preset_combo()
        self._update_delete_preset_btn()
        QMessageBox.information(self, "Đã Lưu", f"Đã lưu Preset '{name}' thành công!")

    def delete_selected_preset(self):
        name = self.prompt_preset_combo.currentText()
        custom_map = self.config.get("custom_presets") or {}
        if name in custom_map:
            del custom_map[name]
            self.config["prompt_preset"] = "🤖 Tự động nhận diện (Đa chủ đề)"
            save_config(self.config)
            self._populate_preset_combo()
            self.on_preset_changed(self.prompt_preset_combo.currentText())

    def add_video_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Chọn file video",
            "",
            "Video Files (*.mp4 *.mkv *.mov *.avi *.webm *.flv *.wmv *.ts *.m4v);;All Files (*.*)",
        )
        for f in files:
            self.add_video_to_table(f)

    def add_directory(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Chọn thư mục chứa video")
        if dir_path:
            self.add_directory_videos(dir_path)

    def add_directory_videos(self, dir_path: str):
        count = 0
        for p in Path(dir_path).rglob("*"):
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS:
                self.add_video_to_table(str(p))
                count += 1
        if count == 0:
            QMessageBox.information(self, "Thông báo", f"Không tìm thấy video hợp lệ trong thư mục: {dir_path}")

    def add_video_to_table(self, video_path: str):
        for r in range(self.table.rowCount()):
            if self.table.item(r, 0).data(Qt.ItemDataRole.UserRole) == video_path:
                return

        row = self.table.rowCount()
        self.table.insertRow(row)

        p = Path(video_path)
        size_mb = p.stat().st_size / (1024 * 1024) if p.exists() else 0

        item_name = QTableWidgetItem(p.name)
        item_name.setData(Qt.ItemDataRole.UserRole, video_path)

        item_size = QTableWidgetItem(f"{size_mb:.1f} MB")
        item_size.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        item_status = QTableWidgetItem("Sẵn sàng")
        item_status.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item_status.setForeground(QColor("#94a3b8"))

        item_cat = QTableWidgetItem("Chờ xử lý")
        item_cat.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item_cat.setForeground(QColor("#64748b"))

        item_title = QTableWidgetItem("")
        item_srt = QTableWidgetItem("")

        self.table.setItem(row, 0, item_name)
        self.table.setItem(row, 1, item_size)
        self.table.setItem(row, 2, item_status)
        self.table.setItem(row, 3, item_cat)
        self.table.setItem(row, 4, item_title)
        self.table.setItem(row, 5, item_srt)

    def clear_file_list(self):
        if self.worker and self.worker.isRunning():
            QMessageBox.warning(self, "Cảnh báo", "Đang có tiến trình xử lý! Vui lòng dừng lại trước khi xóa.")
            return
        self.table.setRowCount(0)

    def on_table_item_clicked(self, item: QTableWidgetItem):
        row = item.row()
        srt_item = self.table.item(row, 5)
        if srt_item and srt_item.text():
            srt_path = srt_item.text()
            if os.path.exists(srt_path):
                try:
                    with open(srt_path, "r", encoding="utf-8-sig") as f:
                        self.srt_preview.setText(f.read())
                        self.tabs.setCurrentIndex(1)
                except Exception as e:
                    self.log_text.append(f"Lỗi đọc preview SRT: {e}")

    def start_processing(self):
        mode = self._selected_mode()
        ports = self._parse_chrome_ports()
        chrome_port = ports[0]

        api_key = self.api_input.text().strip()

        if mode == "api" and not api_key:
            QMessageBox.warning(self, "Thiếu API Key", "Vui lòng nhập Google Gemini API Key khi dùng chế độ API!")
            self.api_input.setFocus()
            return

        if mode in ("chrome", "muse", "parallel"):
            open_ports = [p for p in ports if is_port_open(p)]
            if not open_ports:
                reply = QMessageBox.question(
                    self,
                    "Chrome Chưa Mở Cổng Debug",
                    f"Các cổng Chrome ({', '.join(map(str, ports))}) chưa mở.\n"
                    "Bạn có muốn công cụ tự động khởi động Chrome ở chế độ debug ngay bây giờ không?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if reply == QMessageBox.StandardButton.Yes:
                    self.launch_chrome_clicked()
                else:
                    return
                open_ports = [p for p in ports if is_port_open(p)]
                if not open_ports:
                    return
            ports = open_ports
            chrome_port = ports[0]

        if self.table.rowCount() == 0:
            QMessageBox.information(self, "Danh sách rỗng", "Vui lòng thêm ít nhất 1 video để xử lý!")
            return

        # Lưu cài đặt
        self.config["mode"] = mode
        self.config["chrome_port"] = chrome_port
        self.config["chrome_ports"] = self.port_input.text().strip()
        self.config["api_key"] = api_key
        self.model_combo_text = self.model_combo.currentText()
        self.config["model"] = self.model_combo_text
        self.config["rename_video"] = self.chk_rename_video.isChecked()
        self.config["create_subfolder"] = self.chk_subfolder.isChecked()
        self.config["create_metadata"] = self.chk_metadata.isChecked()
        self.config["subdivide_niche"] = self.chk_subniche.isChecked()
        self.config["auto_clean_other"] = self.chk_auto_clean.isChecked()
        self.config["filter_large_text"] = self.chk_filter_large_text.isChecked()
        self.config["metadata_template"] = self.metadata_edit.toPlainText().strip()
        self.config["media_mode"] = "video" if self.radio_media_video.isChecked() else "audio"
        self.config["keep_temp_audio"] = self.chk_keep_audio.isChecked()
        self.config["output_dir"] = self.output_dir_input.text().strip() if self.chk_custom_out.isChecked() else ""
        self.config["prompt_preset"] = self.prompt_preset_combo.currentText()
        self.config["custom_prompt"] = self.prompt_edit.toPlainText().strip()
        save_config(self.config)

        # Danh sách task
        tasks = []
        for r in range(self.table.rowCount()):
            status_item = self.table.item(r, 2)
            if "Hoàn thành" not in status_item.text() and "Đã xóa" not in status_item.text() and "Đã dọn dẹp" not in status_item.text():
                video_path = self.table.item(r, 0).data(Qt.ItemDataRole.UserRole)
                tasks.append({"row": r, "video_path": video_path})

        if not tasks:
            QMessageBox.information(self, "Thông báo", "Tất cả các video trong danh sách đã được xử lý xong!")
            return

        out_dir = self.output_dir_input.text().strip() if self.chk_custom_out.isChecked() else None

        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.btn_pause.setEnabled(True)
        self.btn_pause.setText("⏸ Tạm Dừng")
        self.btn_pause.setObjectName("pauseBtn")
        self.btn_pause.setStyleSheet("")
        self.btn_add_files.setEnabled(False)
        self.btn_add_dir.setEnabled(False)
        self.btn_clear_list.setEnabled(False)
        self.btn_delete_khac.setEnabled(False)
        self.btn_delete_review.setEnabled(False)
        self.progress_bar.setRange(0, 0)

        self.worker = WorkerThread(
            tasks=tasks,
            mode=mode,
            chrome_port=chrome_port,
            api_key=api_key,
            model_name=self.model_combo.currentText(),
            custom_prompt=self.prompt_edit.toPlainText().strip(),
            rename_video=self.chk_rename_video.isChecked(),
            create_subfolder=self.chk_subfolder.isChecked(),
            create_metadata=self.chk_metadata.isChecked(),
            metadata_template=self.metadata_edit.toPlainText().strip(),
            output_dir=out_dir,
            keep_temp_audio=self.chk_keep_audio.isChecked(),
            media_mode="video" if self.radio_media_video.isChecked() else "audio",
            subdivide_niche=self.chk_subniche.isChecked(),
            auto_clean_other=self.chk_auto_clean.isChecked(),
            filter_large_text=self.chk_filter_large_text.isChecked(),
            chrome_ports=ports,
        )

        self.worker.log_signal.connect(self.append_log)
        self.worker.item_updated.connect(self.on_item_updated)
        self.worker.quota_limit_signal.connect(self.on_quota_limit_reached)
        self.worker.finished_signal.connect(self.on_processing_finished)
        self.worker.start()

    def toggle_pause(self):
        if not self.worker or not self.worker.isRunning():
            return

        if self.worker.is_paused():
            self.worker.resume()
            self.btn_pause.setText("⏸ Tạm Dừng")
            self.btn_pause.setObjectName("pauseBtn")
            self.btn_pause.setStyleSheet("")
            self.append_log("▶ ĐÃ TIẾP TỤC: Đang tiếp tục xử lý danh sách video...")
        else:
            self.worker.pause()
            self.btn_pause.setText("▶ Tiếp Tục")
            self.btn_pause.setObjectName("resumeBtn")
            self.btn_pause.setStyleSheet("")
            self.append_log("⏸ ĐÃ TẠM DỪNG: Tiến trình sẽ tạm dừng sau video hiện tại. Nhấn '▶ Tiếp Tục' để xử lý các video còn lại.")

    def stop_processing(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.append_log("⚠ Đang gửi tín hiệu dừng tiến trình...")
            self.btn_stop.setEnabled(False)
            self.btn_pause.setEnabled(False)

    @pyqtSlot(str)
    def append_log(self, message: str):
        self.log_text.append(message)
        sb = self.log_text.verticalScrollBar()
        sb.setValue(sb.maximum())

    @pyqtSlot(int, str, str, str, str, str, bool)
    def on_item_updated(
        self,
        row: int,
        status: str,
        title: str,
        srt_path: str,
        category: str,
        niche: str,
        auto_cleaned: bool,
    ):
        if row < self.table.rowCount():
            status_item = self.table.item(row, 2)
            if status_item:
                if auto_cleaned:
                    if "Chữ to" in status:
                        status_item.setText("🚫 Đã xóa (Chữ to)")
                        status_item.setForeground(QColor("#fbbf24"))
                        status_item.setToolTip("Video có tiêu đề/phụ đề chữ to tiếng Anh/tiếng Trung/ngoại ngữ trên màn hình và đã được tự động dọn dẹp vào Thùng rác.")
                    else:
                        status_item.setText("🧹 Đã dọn dẹp")
                        status_item.setForeground(QColor("#f87171"))
                        status_item.setToolTip("Video thuộc nhóm 'Khác' và đã được tự động dọn dẹp vào Thùng rác (Recycle Bin).")
                else:
                    status_item.setText(status)
                    if "Hoàn thành" in status:
                        status_item.setForeground(QColor("#4ade80"))
                    elif "Lỗi" in status:
                        status_item.setForeground(QColor("#f87171"))
                    elif "Chữ to" in status or "Hết hạn mức" in status:
                        status_item.setForeground(QColor("#fbbf24"))
                    else:
                        status_item.setForeground(QColor("#38bdf8"))

            if category:
                cat_item = self.table.item(row, 3)
                if cat_item:
                    cat_item.setData(Qt.ItemDataRole.UserRole, category)
                    cat_item.setData(Qt.ItemDataRole.UserRole + 1, niche)
                    if category == "REVIEW":
                        display_text = f"🛍 {niche}" if niche and niche != "Khác" else "🛍 Video Review"
                        cat_item.setText(display_text)
                        cat_item.setForeground(QColor("#4ade80"))
                        cat_item.setToolTip(f"Phân loại: Video Review\nNgành hàng: {niche or 'Chung'}")
                    else:
                        cat_item.setText("📁 Khác")
                        cat_item.setForeground(QColor("#fbbf24"))
                        cat_item.setToolTip("Phân loại: Video Khác (Không phải review sản phẩm)")

            if title:
                title_item = self.table.item(row, 4)
                if title_item:
                    title_item.setText(title)

            if srt_path:
                srt_item = self.table.item(row, 5)
                if srt_item:
                    srt_item.setText(srt_path)
                if os.path.exists(srt_path):
                    self.last_completed_dir = os.path.dirname(srt_path)
                    try:
                        with open(srt_path, "r", encoding="utf-8-sig") as f:
                            self.srt_preview.setText(f.read())
                    except Exception:
                        pass

    @pyqtSlot(str)
    def on_quota_limit_reached(self, detail: str):
        """Hiển thị cảnh báo nổi bật và phát âm thanh khi tài khoản Gemini chạm hạn mức."""
        try:
            QApplication.beep()
            if sys.platform.startswith("win"):
                import winsound
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass

        try:
            self.showNormal()
            self.raise_()
            self.activateWindow()
        except Exception:
            pass

        QMessageBox.warning(
            self,
            "⚠️ Hết Hạn Mức Gemini — Cần Đổi Tài Khoản Google",
            f"🛑 TÀI KHOẢN GOOGLE GEMINI HIỆN TẠI ĐÃ ĐẠT HẠN MỨC (LIMIT)!\n\n"
            f"📌 Thông báo từ Gemini:\n{detail}\n\n"
            f"Tool đã TỰ ĐỘNG DỪNG để tránh chạy lỗi hàng loạt các video còn lại.\n\n"
            f"👉 Cách tiếp tục cực nhanh:\n"
            f"1. Trên cửa sổ Chrome, bấm vào ảnh đại diện (góc dưới trái) để thêm/chuyển sang tài khoản Google khác (ví dụ /u/1/app, /u/2/app...).\n"
            f"2. Giữ tab Gemini của tài khoản mới đang hiển thị trên Chrome (Tool sẽ tự động bám đúng tài khoản mới này!).\n"
            f"3. Quay lại Tool và bấm nút '🚀 BẮT ĐẦU XỬ LÝ' — Tool sẽ tự động chạy tiếp từ đúng video đang dở (tự bỏ qua các video đã hoàn thành)!",
        )

    @pyqtSlot()
    def on_processing_finished(self):
        stopped_by_quota = bool(self.worker and getattr(self.worker, "stopped_by_quota", False))

        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.btn_pause.setEnabled(False)
        self.btn_pause.setText("⏸ Tạm Dừng")
        self.btn_pause.setObjectName("pauseBtn")
        self.btn_pause.setStyleSheet("")
        self.btn_add_files.setEnabled(True)
        self.btn_add_dir.setEnabled(True)
        self.btn_clear_list.setEnabled(True)
        self.btn_delete_khac.setEnabled(True)
        self.btn_delete_review.setEnabled(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0 if stopped_by_quota else 100)

        if stopped_by_quota:
            self.append_log("⏸ TIẾN TRÌNH ĐÃ TẠM DỪNG DO HẾT HẠN MỨC GEMINI. Đổi tài khoản Google xong hãy bấm '🚀 BẮT ĐẦU XỬ LÝ' để chạy tiếp!")
            return

        self.append_log("🏁 TẤT CẢ TIẾN TRÌNH ĐÃ KẾT THÚC.")

        # Tự động rà soát toàn bộ file SRT sau khi hoàn tất danh sách
        base_dir = self.get_base_output_dir()
        if base_dir and base_dir.exists():
            self.append_log(f"\n🔍 Đang tự động kiểm tra chất lượng file SRT sau khi hoàn thành ({base_dir.name})...")
            try:
                total, fixed, _ = scan_and_fix_srt_directory(base_dir, log_cb=self.append_log)
                if fixed > 0:
                    self.append_log(f"✔ Đã tự động phát hiện và sửa sạch {fixed}/{total} file SRT bị lỗi!")
                elif total > 0:
                    self.append_log(f"✔ Đã kiểm tra {total} file SRT: Toàn bộ đều đạt chuẩn 100%.")
            except Exception as e:
                self.append_log(f"⚠ Lỗi tự động kiểm tra SRT: {e}")

        QMessageBox.information(self, "Hoàn Tất", "Đã hoàn thành toàn bộ danh sách video!")

    def get_base_output_dir(self) -> Optional[Path]:
        """Xác định thư mục tổng làm việc hiện tại."""
        # 1. Thư mục xuất tùy chỉnh được chỉ định
        if self.chk_custom_out.isChecked():
            out_val = self.output_dir_input.text().strip()
            if out_val and os.path.exists(out_val):
                return Path(out_val).resolve()

        # 2. Suy từ đường dẫn vừa hoàn thành gần nhất
        if self.last_completed_dir and os.path.exists(self.last_completed_dir):
            p = Path(self.last_completed_dir).resolve()
            if p.parent.name in ["Video review", "Khác", "Video Review", "Video reivew"]:
                return p.parent.parent
            elif p.name in ["Video review", "Khác", "Video Review", "Video reivew"]:
                return p.parent
            return p

        # 3. Lấy từ video đầu tiên trong danh sách bảng
        if self.table.rowCount() > 0:
            first_path = self.table.item(0, 0).data(Qt.ItemDataRole.UserRole)
            if first_path and os.path.exists(first_path):
                return Path(first_path).resolve().parent

        return None

    def delete_khac_folder(self):
        if self.worker and self.worker.isRunning():
            QMessageBox.warning(self, "Cảnh Báo", "Tiến trình xử lý đang chạy! Vui lòng tạm dừng hoặc dừng hẳn trước khi xóa thư mục.")
            return

        base_dir = self.get_base_output_dir()
        if not base_dir or not base_dir.exists():
            base_dir_str = QFileDialog.getExistingDirectory(self, "Chọn thư mục tổng chứa thư mục 'Khác'")
            if not base_dir_str:
                return
            base_dir = Path(base_dir_str)

        target_dir = None
        for cand in [base_dir / "Khác", base_dir / "Khac"]:
            if cand.exists() and cand.is_dir():
                target_dir = cand
                break

        if not target_dir or not target_dir.exists():
            QMessageBox.information(
                self,
                "Không Tìm Thấy",
                f"Thư mục 'Khác' không tồn tại trong thư mục tổng:\n{base_dir}"
            )
            return

        files = [f for f in target_dir.rglob("*") if f.is_file()]
        total_files = len(files)
        total_size_mb = sum(f.stat().st_size for f in files) / (1024 * 1024)

        reply = QMessageBox.question(
            self,
            "Xác Nhận Xóa Thư Mục 'Khác'",
            f"Bạn có chắc chắn muốn chuyển toàn bộ thư mục 'Khác' vào Thùng rác (Recycle Bin) không?\n\n"
            f"📁 Đường dẫn: {target_dir}\n"
            f"📊 Số lượng: {total_files} file (~{total_size_mb:.1f} MB)\n\n"
            f"♻ Thư mục sẽ được chuyển an toàn vào Thùng rác của Windows, bạn có thể hoàn tác khôi phục lại bất kỳ lúc nào.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if reply == QMessageBox.StandardButton.Yes:
            try:
                ok = safe_delete_path(target_dir)
                if not ok:
                    raise RuntimeError("safe_delete_path thất bại")
                self.append_log(f"🗑 Đã chuyển toàn bộ thư mục 'Khác' vào Thùng rác ({total_files} file, {total_size_mb:.1f} MB): {target_dir}")
                QMessageBox.information(
                    self,
                    "Đã Chuyển Vào Thùng Rác",
                    f"Đã chuyển toàn bộ thư mục 'Khác' vào Thùng rác Windows (Recycle Bin)!\n"
                    f"Giải phóng {total_size_mb:.1f} MB ({total_files} file).\n"
                    f"(Bạn có thể mở Thùng rác trên Desktop để khôi phục lại bất cứ lúc nào nếu cần)."
                )
            except Exception as e:
                self.append_log(f"✘ Lỗi khi xóa thư mục 'Khác': {e}")
                QMessageBox.critical(self, "Lỗi Xóa", f"Không thể xóa thư mục:\n{e}\n\nVui lòng kiểm tra xem có file nào đang được mở bởi ứng dụng khác không.")

    def delete_review_folder(self):
        if self.worker and self.worker.isRunning():
            QMessageBox.warning(self, "Cảnh Báo", "Tiến trình xử lý đang chạy! Vui lòng tạm dừng hoặc dừng hẳn trước khi xóa thư mục.")
            return

        base_dir = self.get_base_output_dir()
        if not base_dir or not base_dir.exists():
            base_dir_str = QFileDialog.getExistingDirectory(self, "Chọn thư mục tổng chứa thư mục 'Video review'")
            if not base_dir_str:
                return
            base_dir = Path(base_dir_str)

        target_dir = None
        for cand in [base_dir / "Video review", base_dir / "Video Review", base_dir / "Video reivew"]:
            if cand.exists() and cand.is_dir():
                target_dir = cand
                break

        if not target_dir or not target_dir.exists():
            QMessageBox.information(
                self,
                "Không Tìm Thấy",
                f"Thư mục 'Video review' không tồn tại trong thư mục tổng:\n{base_dir}"
            )
            return

        files = [f for f in target_dir.rglob("*") if f.is_file()]
        total_files = len(files)
        total_size_mb = sum(f.stat().st_size for f in files) / (1024 * 1024)

        reply = QMessageBox.question(
            self,
            "Xác Nhận Xóa Thư Mục 'Video review'",
            f"Bạn có chắc chắn muốn chuyển toàn bộ thư mục 'Video review' vào Thùng rác (Recycle Bin) không?\n\n"
            f"📁 Đường dẫn: {target_dir}\n"
            f"📊 Số lượng: {total_files} file (~{total_size_mb:.1f} MB)\n\n"
            f"♻ Thư mục sẽ được chuyển an toàn vào Thùng rác của Windows, bạn có thể hoàn tác khôi phục lại bất kỳ lúc nào.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if reply == QMessageBox.StandardButton.Yes:
            try:
                ok = safe_delete_path(target_dir)
                if not ok:
                    raise RuntimeError("safe_delete_path thất bại")
                self.append_log(f"🗑 Đã chuyển toàn bộ thư mục 'Video review' vào Thùng rác ({total_files} file, {total_size_mb:.1f} MB): {target_dir}")
                QMessageBox.information(
                    self,
                    "Đã Chuyển Vào Thùng Rác",
                    f"Đã chuyển toàn bộ thư mục 'Video review' vào Thùng rác Windows (Recycle Bin)!\n"
                    f"Giải phóng {total_size_mb:.1f} MB ({total_files} file).\n"
                    f"(Bạn có thể mở Thùng rác trên Desktop để khôi phục lại bất cứ lúc nào nếu cần)."
                )
            except Exception as e:
                self.append_log(f"✘ Lỗi khi xóa thư mục 'Video review': {e}")
                QMessageBox.critical(self, "Lỗi Xóa", f"Không thể xóa thư mục:\n{e}\n\nVui lòng kiểm tra xem có file nào đang được mở bởi ứng dụng khác không.")

    def check_and_fix_srt_action(self):
        """Rà soát tất cả file SRT trong thư mục tổng và các thư mục con để tìm và sửa lỗi."""
        base_dir = self.get_base_output_dir()
        target_dir = None

        if base_dir and base_dir.exists():
            res = QMessageBox.question(
                self,
                "Xác Nhận Thư Mục Quét",
                f"Bạn có muốn rà soát và sửa file SRT trong thư mục hiện tại:\n\n📁 {base_dir}\n\n(Bấm 'Yes' để quét thư mục này, 'No' để chọn thư mục khác).",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Yes,
            )
            if res == QMessageBox.StandardButton.Yes:
                target_dir = base_dir
            elif res == QMessageBox.StandardButton.No:
                chosen = QFileDialog.getExistingDirectory(self, "Chọn Thư Mục Cần Kiểm Tra & Sửa Lỗi SRT", str(base_dir))
                if chosen:
                    target_dir = Path(chosen)
            else:
                return
        else:
            chosen = QFileDialog.getExistingDirectory(self, "Chọn Thư Mục Cần Kiểm Tra & Sửa Lỗi SRT")
            if chosen:
                target_dir = Path(chosen)

        if not target_dir or not target_dir.exists():
            return

        self.append_log("\n=======================================================")
        self.append_log("🔍 BẮT ĐẦU RÀ SOÁT & KIỂM TRA TOÀN BỘ FILE SRT")
        self.append_log(f"📁 Thư mục: {target_dir}")
        self.append_log("=======================================================")

        total, fixed, details = scan_and_fix_srt_directory(target_dir, log_cb=self.append_log)

        if total == 0:
            QMessageBox.information(self, "Thông Báo", f"Không tìm thấy file .srt nào trong thư mục:\n{target_dir}")
            return

        if fixed > 0:
            msg = (
                f"🎉 Đã hoàn tất rà soát & sửa lỗi!\n\n"
                f"- Tổng số file SRT đã quét: {total} file\n"
                f"- Số file phát hiện lỗi: {fixed} file\n"
                f"- Số file đã sửa sạch: {fixed} file\n\n"
                f"Tất cả các file phụ đề đã được chuẩn hóa đẹp đẽ!"
            )
            QMessageBox.information(self, "Sửa Lỗi Thành Công", msg)
        else:
            QMessageBox.information(
                self,
                "Kiểm Tra Hoàn Tất",
                f"✔ Tuyệt vời!\n\nĐã kiểm tra {total} file SRT trong thư mục.\nTất cả file đều đạt chuẩn 100%, không phát hiện bất kỳ lỗi nào.",
            )

    def open_output_folder(self):
        folder_to_open = self.get_base_output_dir()
        if not folder_to_open or not folder_to_open.exists():
            if self.last_completed_dir and os.path.exists(self.last_completed_dir):
                folder_to_open = Path(self.last_completed_dir)

        if folder_to_open and os.path.exists(folder_to_open):
            os.startfile(str(folder_to_open))
        else:
            QMessageBox.information(self, "Thông báo", "Chưa có thư mục nào để mở.")

    def show_table_context_menu(self, pos: QPoint):
        row = self.table.rowAt(pos.y())
        if row < 0:
            return

        self.table.selectRow(row)
        cat_item = self.table.item(row, 3)
        current_cat = cat_item.data(Qt.ItemDataRole.UserRole) if cat_item else ""
        if not current_cat:
            cat_text = cat_item.text() if cat_item else ""
            if "Review" in cat_text:
                current_cat = "REVIEW"
            elif "Khác" in cat_text:
                current_cat = "KHAC"

        status_item = self.table.item(row, 2)
        status_text = status_item.text() if status_item else ""
        is_done = "Hoàn thành" in status_text or "Đã dọn" in status_text

        menu = QMenu(self)

        # 1. Action: Chuyển sang Video review
        act_to_review = QAction("🛍 Chuyển sang 'Video review'", self)
        act_to_review.setEnabled(is_done and current_cat != "REVIEW")
        act_to_review.triggered.connect(lambda: self.change_item_category(row, "REVIEW"))
        menu.addAction(act_to_review)

        # 2. Action: Chuyển sang Khác
        act_to_khac = QAction("📁 Chuyển sang 'Khác'", self)
        act_to_khac.setEnabled(is_done and current_cat != "KHAC")
        act_to_khac.triggered.connect(lambda: self.change_item_category(row, "KHAC"))
        menu.addAction(act_to_khac)

        menu.addSeparator()

        # 3. Action: Mở thư mục chứa file
        act_open_folder = QAction("📂 Mở thư mục chứa file", self)
        act_open_folder.triggered.connect(lambda: self.open_item_folder(row))
        menu.addAction(act_open_folder)

        # 4. Action: Xem trước phụ đề
        srt_item = self.table.item(row, 5)
        has_srt = bool(srt_item and srt_item.text() and os.path.exists(srt_item.text()))
        act_view_srt = QAction("📄 Xem trước phụ đề (.srt)", self)
        act_view_srt.setEnabled(has_srt)
        act_view_srt.triggered.connect(lambda: self.preview_item_srt(row))
        menu.addAction(act_view_srt)

        menu.addSeparator()

        # 5. Action: Xóa video này (Recycle Bin)
        act_delete_item = QAction("🗑 Xóa video này (Chuyển vào Thùng rác)", self)
        act_delete_item.triggered.connect(lambda: self.delete_single_item(row))
        menu.addAction(act_delete_item)

        menu.exec(self.table.viewport().mapToGlobal(pos))

    def change_item_category(self, row: int, target_category: str):
        srt_item = self.table.item(row, 5)
        cat_item = self.table.item(row, 3)

        if not srt_item or not srt_item.text():
            QMessageBox.warning(self, "Không Thể Chuyển", "Video này chưa có file phụ đề/thành phẩm để chuyển.")
            return

        current_srt = Path(srt_item.text())
        if not current_srt.exists():
            QMessageBox.warning(self, "Không Tìm Thấy File", f"File phụ đề không còn tồn tại trên đĩa:\n{current_srt}")
            return

        current_dir = current_srt.parent
        is_subfolder_mode = current_dir.name not in ["Khác", "Khac", "Video review", "Video Review", "Video reivew"]

        # Tìm thư mục cha (base_dir)
        if is_subfolder_mode:
            parent = current_dir.parent
            if parent.name in ["Khác", "Khac", "Video review", "Video Review", "Video reivew"]:
                base_dir = parent.parent
            elif parent.parent.name in ["Video review", "Video Review", "Video reivew"]:
                base_dir = parent.parent.parent
            else:
                base_dir = parent
        else:
            base_dir = current_dir.parent

        niche = cat_item.data(Qt.ItemDataRole.UserRole + 1) or "Sản phẩm khác"
        if not niche or niche == "Khác":
            niche = "Sản phẩm khác"

        if target_category == "REVIEW":
            if self.chk_subniche.isChecked() and niche:
                target_group_dir = base_dir / "Video review" / niche
            else:
                target_group_dir = base_dir / "Video review"
        else:
            target_group_dir = base_dir / "Khác"

        target_group_dir.mkdir(parents=True, exist_ok=True)

        try:
            if is_subfolder_mode:
                dest_dir = target_group_dir / current_dir.name
                if dest_dir.exists() and dest_dir != current_dir:
                    dest_dir = target_group_dir / f"{current_dir.name}_{int(time.time())}"

                shutil.move(str(current_dir), str(dest_dir))
                new_srt_path = dest_dir / current_srt.name
                self.append_log(f"📦 Đã di chuyển thư mục sang '{target_group_dir.name}': {dest_dir}")
            else:
                stem = current_srt.stem
                new_srt_path = target_group_dir / current_srt.name
                for f in current_dir.glob(f"{stem}*"):
                    if f.is_file():
                        shutil.move(str(f), str(target_group_dir / f.name))
                self.append_log(f"📦 Đã di chuyển các file sang '{target_group_dir.name}': {target_group_dir}")

            srt_item.setText(str(new_srt_path))
            cat_item.setData(Qt.ItemDataRole.UserRole, target_category)
            if target_category == "REVIEW":
                display_text = f"🛍 {niche}" if niche and niche != "Khác" else "🛍 Video Review"
                cat_item.setText(display_text)
                cat_item.setForeground(QColor("#4ade80"))
                cat_item.setToolTip(f"Phân loại: Video Review (Thủ công)\nNgành hàng: {niche}")
            else:
                cat_item.setText("📁 Khác")
                cat_item.setForeground(QColor("#fbbf24"))
                cat_item.setToolTip("Phân loại: Video Khác (Thủ công)")

            self.last_completed_dir = str(new_srt_path.parent)
            QMessageBox.information(
                self,
                "Thành Công",
                f"Đã chuyển video sang nhóm: {'🛍 Video review' if target_category == 'REVIEW' else '📁 Khác'}\n"
                f"Vị trí mới: {new_srt_path.parent}"
            )
        except Exception as e:
            self.append_log(f"✘ Lỗi khi di chuyển thư mục/file: {e}")
            QMessageBox.critical(self, "Lỗi Di Chuyển", f"Không thể di chuyển file/thư mục:\n{e}")

    def delete_single_item(self, row: int):
        srt_item = self.table.item(row, 5)
        title_item = self.table.item(row, 4)
        name_item = self.table.item(row, 0)
        status_item = self.table.item(row, 2)

        video_name = title_item.text() if (title_item and title_item.text()) else (name_item.text() if name_item else "")
        srt_path_str = srt_item.text() if srt_item else ""

        reply = QMessageBox.question(
            self,
            "Xác Nhận Xóa Video Vào Thùng Rác",
            f"Bạn có chắc chắn muốn chuyển video '{video_name}' vào Thùng rác (Recycle Bin)?\n\n"
            f"♻ File/Thư mục sẽ được chuyển an toàn vào Thùng rác của Windows, bạn có thể khôi phục lại bất kỳ lúc nào.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        deleted_paths = []
        try:
            if srt_path_str and os.path.exists(srt_path_str):
                srt_path = Path(srt_path_str)
                parent_dir = srt_path.parent
                if parent_dir.name not in ["Khác", "Khac", "Video review", "Video Review", "Video reivew"]:
                    safe_delete_path(parent_dir)
                    deleted_paths.append(str(parent_dir))
                else:
                    stem = srt_path.stem
                    for f in parent_dir.glob(f"{stem}*"):
                        if f.is_file():
                            safe_delete_path(f)
                            deleted_paths.append(str(f))

            orig_path = name_item.data(Qt.ItemDataRole.UserRole) if name_item else None
            if orig_path and os.path.exists(orig_path):
                safe_delete_path(orig_path)
                deleted_paths.append(str(orig_path))

            if deleted_paths:
                self.append_log(f"🗑 Đã chuyển vào Thùng rác video '{video_name}':\n  " + "\n  ".join(deleted_paths))
                if status_item:
                    status_item.setText("🗑 Đã vào Thùng rác")
                    status_item.setForeground(QColor("#94a3b8"))
                if srt_item:
                    srt_item.setText("")
                QMessageBox.information(
                    self,
                    "Đã Xóa Vào Thùng Rác",
                    f"Đã chuyển video '{video_name}' và các file liên quan vào Thùng rác (Recycle Bin) thành công!"
                )
            else:
                QMessageBox.information(self, "Thông Báo", "Không tìm thấy file nào trên đĩa để xóa.")
        except Exception as e:
            self.append_log(f"✘ Lỗi khi xóa video '{video_name}': {e}")
            QMessageBox.critical(self, "Lỗi Xóa", f"Không thể xóa video:\n{e}")

    def open_item_folder(self, row: int):
        srt_item = self.table.item(row, 5)
        if srt_item and srt_item.text() and os.path.exists(srt_item.text()):
            folder = os.path.dirname(srt_item.text())
            if os.path.exists(folder):
                os.startfile(folder)
                return

        name_item = self.table.item(row, 0)
        if name_item:
            vpath = name_item.data(Qt.ItemDataRole.UserRole)
            if vpath and os.path.exists(vpath):
                os.startfile(os.path.dirname(vpath))
                return

        QMessageBox.information(self, "Thông Báo", "Chưa tìm thấy thư mục để mở.")

    def preview_item_srt(self, row: int):
        srt_item = self.table.item(row, 5)
        if srt_item and srt_item.text() and os.path.exists(srt_item.text()):
            try:
                with open(srt_item.text(), "r", encoding="utf-8-sig") as f:
                    self.srt_preview.setText(f.read())
                    self.tabs.setCurrentIndex(1)
            except Exception as e:
                self.append_log(f"Lỗi đọc preview SRT: {e}")


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
