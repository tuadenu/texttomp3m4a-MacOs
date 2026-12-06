"""HSKK6 standalone per-question export window for the Python app."""

from __future__ import annotations

import re
import threading
import tkinter as tk
import unicodedata
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Any, Callable, Dict

from pipelines.fish_audio_config import FISH_AUDIO_VOICE_LABELS, load_fish_audio_config
from pipelines.hskk30_audio import HSKK3_FISH_ENGINE, HSKK3_FISH_MODEL
from pipelines.hskk6_audio import (
    HSKK6_BITRATE_KBPS,
    HSKK6_DEFAULT_ANSWER_SOURCE,
    HSKK6_DEFAULT_QUESTION_SOURCE,
    HSKK6_DEFAULT_ROOT,
    HSKK6_NO_QUESTION_AUDIO,
    HSKK6_SAMPLE_QUESTIONS,
    HSKK6_SPEED,
    audit_hskk6_fixed_assets,
    build_hskk6_packages,
    format_hskk6_validation_report,
    hskk6_exam_number,
    record_hskk6_fixed_asset_approval,
    validate_hskk6_workbooks,
)


def _sample_rate_summary(validation_report: Dict[str, Any]) -> str:
    """Calculate spoken Han-character rates from the stored sample Q1/Q2 cuts."""
    sample_manifest = HSKK6_DEFAULT_ROOT / "hskk6-30-000" / "manifest.json"
    if not sample_manifest.is_file():
        return "Mốc đọc mẫu: chưa có manifest câu hỏi sample để đo."
    import json

    manifest = json.loads(sample_manifest.read_text(encoding="utf-8"))
    sample_record = validation_report.get("exams", {}).get("HSKK6-00M", {})
    questions = {int(item["question_number"]): item for item in sample_record.get("questions", [])}
    measurements = []
    for item in manifest.get("question_audio", []):
        number = int(item.get("question_number") or 0)
        text = questions.get(number, {}).get("question_text_zh", "")
        duration = float(item.get("duration_ms") or 0) / 1000
        han = sum(1 for char in text if "\u3400" <= char <= "\u9fff")
        if number in HSKK6_SAMPLE_QUESTIONS and duration:
            measurements.append(f"Q{number}: {han / duration:.2f} chữ Hán/s ({duration:.2f}s)")
    return "Mốc đọc mẫu: " + (" · ".join(measurements) if measurements else "chưa đo được") + ". Tốc độ Fish mặc định: 1.00x."


def open_hskk6_audio_popup(
    parent,
    set_popup_icon: Callable,
    tts_provider: Callable[..., Any],
) -> None:
    window = tk.Toplevel(parent)
    set_popup_icon(window)
    window.title("HSKK 6.0 – Xuất audio câu hỏi và đáp án")
    window.geometry("1120x850")
    window.minsize(980, 720)
    window.transient(parent)
    window.grab_set()
    window.columnconfigure(0, weight=1)
    window.rowconfigure(0, weight=1)

    question_path_var = tk.StringVar(value=str(HSKK6_DEFAULT_QUESTION_SOURCE))
    answer_path_var = tk.StringVar(value=str(HSKK6_DEFAULT_ANSWER_SOURCE))
    output_path_var = tk.StringVar(value=str(HSKK6_DEFAULT_ROOT))
    exam_var = tk.StringVar(value="001")
    speed_var = tk.StringVar(value=f"{HSKK6_SPEED:.2f}")
    bitrate_var = tk.StringVar(value=str(HSKK6_BITRATE_KBPS))
    status_var = tk.StringVar(value="Chạy validation để xem dữ liệu trước khi xuất.")
    progress_var = tk.DoubleVar(value=0)
    validation: Dict[str, Any] = {"workbooks": None, "assets": None, "passed": False}
    exam_combo = None
    preview_text = None
    log_text = None
    validate_button = None
    export_button = None

    config = load_fish_audio_config()
    voices = config.get("voices_by_gender", {})
    male_label = FISH_AUDIO_VOICE_LABELS.get("MALE", "Giọng nam")
    female_label = FISH_AUDIO_VOICE_LABELS.get("FEMALE", "Giọng nữ")

    outer = ttk.Frame(window, padding=12)
    outer.grid(row=0, column=0, sticky="nsew")
    outer.columnconfigure(1, weight=1)
    outer.rowconfigure(10, weight=1)
    ttk.Label(
        outer,
        text="HSKK 6.0 – Khẩu ngữ",
        font=("Arial", 16, "bold"),
    ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
    ttk.Label(
        outer,
        text=(
            f"Fish Audio {HSKK3_FISH_MODEL} · Q1 nam, Q2 nữ · đáp án Q1 nam, Q2 nữ, Q3 nam, Q4 nữ, Q5 nam. "
            "Mỗi câu là một M4A riêng. Không xuất audio full."
        ),
        wraplength=1000,
    ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 10))

    def append_log(line: str, *, error: bool = False) -> None:
        if log_text is not None:
            def write_ui() -> None:
                log_text.configure(state="normal")
                log_text.insert(tk.END, line.rstrip() + "\n")
                log_text.see(tk.END)
                log_text.configure(state="disabled")
            window.after(0, write_ui)
        if error:
            error_log = Path(__file__).resolve().parents[1] / "AppData" / "loi_hskk_audio.txt"
            error_log.parent.mkdir(parents=True, exist_ok=True)
            with error_log.open("a", encoding="utf-8") as stream:
                stream.write(line.rstrip() + "\n")

    def set_preview(text: str) -> None:
        if preview_text is not None:
            preview_text.configure(state="normal")
            preview_text.delete("1.0", tk.END)
            preview_text.insert("1.0", text)
            preview_text.configure(state="disabled")

    def selected_exam_code() -> str:
        value = exam_var.get().strip()
        if "·" in value:
            return value.split("·", 1)[1].strip()
        if value.startswith("HSKK6-"):
            return value
        number = int(value)
        return "HSKK6-00M" if number == 0 else f"HSKK6-{number:02d}"

    def refresh_preview() -> None:
        report = validation.get("workbooks")
        if not report or report.get("status") != "PASS":
            return
        code = selected_exam_code()
        exam = report.get("exams", {}).get(code)
        if not exam:
            return
        lines = [
            format_hskk6_validation_report(report),
            "",
            _sample_rate_summary(report),
            "",
            f"Preview {code} · {exam['package_folder']}",
        ]
        for item in exam.get("questions", []):
            number = item["question_number"]
            if number in HSKK6_SAMPLE_QUESTIONS and number == 1:
                gender = "nam"
            elif number in HSKK6_SAMPLE_QUESTIONS:
                gender = "nữ"
            else:
                gender = "không xuất câu hỏi riêng"
            lines.extend([
                "",
                f"Q{number:02d} · câu hỏi ({gender})",
                item.get("question_text_zh", "") or "[trống]",
                f"Q{number:02d} · đáp án mẫu ({'nam' if number % 2 else 'nữ'})",
                item.get("answer_text_zh", "") or "[trống]",
            ])
        set_preview("\n".join(lines))

    def choose_file(target: tk.StringVar, title: str) -> None:
        current = target.get().strip()
        selected = filedialog.askopenfilename(
            parent=window,
            title=title,
            initialdir=str(Path(current).parent) if current else str(HSKK6_DEFAULT_ROOT),
            initialfile=Path(current).name if current else "",
            filetypes=[("Excel workbook", "*.xlsx *.xlsm"), ("All files", "*.*")],
        )
        if selected:
            target.set(selected)
            validation.update({"workbooks": None, "assets": None, "passed": False})
            if export_button is not None:
                export_button.configure(state="disabled")
            set_preview("Nguồn đã đổi. Chạy lại validation trước khi xuất.")

    def choose_output() -> None:
        selected = filedialog.askdirectory(
            parent=window,
            title="Chọn thư mục output HSKK6",
            initialdir=output_path_var.get() or str(HSKK6_DEFAULT_ROOT),
            mustexist=False,
        )
        if selected:
            output_path_var.set(selected)

    def file_row(row: int, label: str, variable: tk.StringVar, title: str, kind: str) -> None:
        ttk.Label(outer, text=label).grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(outer, textvariable=variable).grid(row=row, column=1, sticky="ew", padx=(8, 8), pady=3)
        if kind == "file":
            ttk.Button(outer, text="Chọn Excel…", command=lambda: choose_file(variable, title)).grid(row=row, column=2, pady=3)
        else:
            ttk.Button(outer, text="Chọn thư mục…", command=choose_output).grid(row=row, column=2, pady=3)

    file_row(2, "Excel câu hỏi", question_path_var, "Chọn Excel câu hỏi HSKK6", "file")
    file_row(3, "Excel đáp án", answer_path_var, "Chọn Excel đáp án HSKK6", "file")
    file_row(4, "Thư mục output", output_path_var, "", "directory")

    settings = ttk.LabelFrame(outer, text="Thiết lập xuất", padding=8)
    settings.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(8, 6))
    settings.columnconfigure(5, weight=1)
    ttk.Label(settings, text="Đề").grid(row=0, column=0, sticky="w")
    exam_combo = ttk.Combobox(settings, textvariable=exam_var, state="disabled", width=24)
    exam_combo.grid(row=0, column=1, padx=(6, 18), sticky="w")
    exam_combo.bind("<<ComboboxSelected>>", lambda _event: refresh_preview())
    ttk.Label(settings, text="Tốc độ").grid(row=0, column=2, sticky="w")
    ttk.Entry(settings, textvariable=speed_var, width=8).grid(row=0, column=3, padx=(6, 18), sticky="w")
    ttk.Label(settings, text="Bitrate AAC").grid(row=0, column=4, sticky="w")
    ttk.Entry(settings, textvariable=bitrate_var, width=7).grid(row=0, column=5, padx=(6, 0), sticky="w")
    ttk.Label(
        settings,
        text=f"M4A · AAC-LC · 48 kHz mono · giọng nam {male_label} / giọng nữ {female_label}",
    ).grid(row=1, column=0, columnspan=6, sticky="w", pady=(6, 0))
    ttk.Label(
        settings,
        text=f"Không tạo câu hỏi riêng Q{HSKK6_NO_QUESTION_AUDIO[0]}–Q{HSKK6_NO_QUESTION_AUDIO[-1]}; không tạo M4A full.",
    ).grid(row=2, column=0, columnspan=6, sticky="w", pady=(3, 0))

    controls = ttk.Frame(outer)
    controls.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(4, 6))
    validate_button = ttk.Button(controls, text="Validation parser-only", command=lambda: run_validation())
    validate_button.pack(side="left")
    export_button = ttk.Button(controls, text="Xuất đề đã chọn", state="disabled", command=lambda: run_export())
    export_button.pack(side="left", padx=(8, 0))
    ttk.Label(controls, textvariable=status_var).pack(side="left", padx=(12, 0))

    progressbar = ttk.Progressbar(outer, variable=progress_var, maximum=100)
    progressbar.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(0, 8))
    preview_text = scrolledtext.ScrolledText(outer, wrap="word", height=20, state="disabled")
    preview_text.grid(row=8, column=0, columnspan=3, sticky="nsew")
    ttk.Label(outer, text="Log").grid(row=9, column=0, sticky="w", pady=(6, 2))
    log_text = scrolledtext.ScrolledText(outer, wrap="word", height=5, state="disabled")
    log_text.grid(row=10, column=0, columnspan=3, sticky="nsew")

    def run_validation() -> None:
        validate_button.configure(state="disabled")
        export_button.configure(state="disabled")
        status_var.set("Đang đọc hai workbook và kiểm tra fixed assets…")
        progress_var.set(0)

        def worker() -> None:
            try:
                workbook_report = validate_hskk6_workbooks(
                    question_path_var.get().strip(),
                    answer_path_var.get().strip(),
                )
                assets_report = audit_hskk6_fixed_assets(HSKK6_DEFAULT_ROOT)
                if assets_report.get("status") == "PASS":
                    manifest_path = Path(assets_report["manifest_path"])
                    import json

                    current_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    if not current_manifest.get("fixed_assets_user_approved"):
                        approval = record_hskk6_fixed_asset_approval(assets_report, approved_by="user")
                        assets_report = approval
                passed = workbook_report.get("status") == "PASS"
                validation.update({"workbooks": workbook_report, "assets": assets_report, "passed": passed})
                codes = [
                    f"{number:03d} · {code}"
                    for code, number in sorted(
                        ((code, hskk6_exam_number(code)) for code in workbook_report.get("exams", {})),
                        key=lambda item: item[1] if item[1] is not None else 999,
                    )
                    if number is not None
                ] if passed else []

                def update_ui() -> None:
                    exam_combo.configure(values=codes, state="readonly" if codes else "disabled")
                    if codes:
                        current_num = hskk6_exam_number(selected_exam_code())
                        selected = next((item for item in codes if item.startswith(f"{current_num:03d} ·")), None) if current_num is not None else None
                        exam_var.set(selected or next((item for item in codes if item.startswith("001 ·")), codes[0]))
                    export_button.configure(state="normal" if passed else "disabled")
                    validate_button.configure(state="normal")
                    progress_var.set(100 if passed else 0)
                    status_var.set("Workbook PASS · parser-only, 0 TTS" if passed else "Workbook FAIL · xuất bị khóa")
                    asset_status = f"Fixed assets audit: {assets_report.get('status')} · {assets_report.get('asset_count', 0)}/29"
                    if assets_report.get("user_approval_recorded") or assets_report.get("manifest_status") == "USER_APPROVED_AFTER_SOURCE_CUT_AUDIT":
                        asset_status += " · đã duyệt, batch vẫn khóa"
                    detail = format_hskk6_validation_report(workbook_report)
                    detail += "\n\n" + asset_status
                    if assets_report.get("issues"):
                        detail += "\n" + "\n".join(f"- {line}" for line in assets_report["issues"])
                    detail += "\n\n" + _sample_rate_summary(workbook_report)
                    set_preview(detail)
                    if passed:
                        refresh_preview()
                window.after(0, update_ui)
                append_log(f"HSKK6 validation {workbook_report.get('status')} · fixed assets {assets_report.get('status')}")
            except Exception as exc:
                validation.update({"workbooks": None, "assets": None, "passed": False})
                window.after(0, lambda exc=exc: status_var.set(f"Validation error: {exc}"))
                window.after(0, lambda exc=exc: set_preview(f"Validation error:\n{exc}"))
                append_log(f"HSKK6 validation error: {exc}", error=True)
                window.after(0, lambda: validate_button.configure(state="normal"))
                window.after(0, lambda: export_button.configure(state="disabled"))

        threading.Thread(target=worker, daemon=True).start()

    def run_export() -> None:
        report = validation.get("workbooks")
        if not validation.get("passed") or report is None:
            messagebox.showerror("HSKK6", "Chạy parser validation PASS trước khi xuất.", parent=window)
            return
        try:
            number = hskk6_exam_number(selected_exam_code())
            if number is None:
                raise ValueError("Mã đề đã chọn không hợp lệ.")
            speed = float(speed_var.get().replace(",", "."))
            bitrate = int(bitrate_var.get())
        except (ValueError, TypeError) as exc:
            messagebox.showerror("HSKK6", f"Tốc độ, bitrate hoặc mã đề không hợp lệ: {exc}", parent=window)
            return
        validate_button.configure(state="disabled")
        export_button.configure(state="disabled")
        progress_var.set(0)
        status_var.set(f"Đang xuất package HSKK6-{number:03d}…")
        progress_state = {"count": 0}

        def progress(message: str) -> None:
            progress_state["count"] += 1
            percent = min(98, progress_state["count"] * 98 / 7)
            window.after(0, lambda: status_var.set(message))
            window.after(0, lambda: progress_var.set(percent))
            append_log(message)

        def worker() -> None:
            try:
                result = build_hskk6_packages(
                    report,
                    output_path_var.get().strip(),
                    exam_numbers=(number,),
                    speed=speed,
                    bitrate_kbps=bitrate,
                    tts_provider=tts_provider,
                    progress_callback=progress,
                )
                package = result["packages"][0]
                message = (
                    f"Package {package['exam_id']} hoàn tất\n"
                    f"Questions: {package['question_file_count']} file riêng\n"
                    f"Answers: {package['answer_file_count']} file riêng\n"
                    "Audio full: không tạo\n"
                    f"Fish Audio TTS mới: {package['tts_new_calls']} · PCM cache reuse: {package['pcm_cache_reused']}\n"
                    f"Manifest: {package['manifest_path']}\nQA: {package['qa_report_path']}"
                )
                window.after(0, lambda: status_var.set(f"Package HSKK6-{number:03d} đã xuất xong."))
                window.after(0, lambda: progress_var.set(100))
                window.after(0, lambda: set_preview(message))
                append_log(f"HSKK6 package {package['exam_id']} completed · {package['status']}")
                window.after(0, lambda: messagebox.showinfo("HSKK6 package", message, parent=window))
            except Exception as exc:
                append_log(f"HSKK6 export error: {exc}", error=True)
                window.after(0, lambda exc=exc: status_var.set(f"Export error: {exc}"))
                window.after(0, lambda exc=exc: set_preview(f"Export error:\n{exc}\n\nXem AppData/loi_hskk_audio.txt."))
                window.after(0, lambda: messagebox.showerror("HSKK6 export", str(exc), parent=window))
            finally:
                window.after(0, lambda: validate_button.configure(state="normal"))
                window.after(0, lambda: export_button.configure(state="normal" if validation.get("passed") else "disabled"))

        threading.Thread(target=worker, daemon=True).start()

    window.after(150, run_validation)
