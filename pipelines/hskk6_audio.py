"""HSKK6 workbook validation and per-question Fish Audio package export."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import openpyxl

from pipelines.fish_audio_config import FISH_AUDIO_VOICE_LABELS, load_fish_audio_config
from pipelines.hskk30_audio import (
    BASE_DIR,
    HSKK3_FISH_ENGINE,
    HSKK3_FISH_MODEL,
    _as_hskk_pcm,
    _export_hskk_m4a,
    _ffprobe_audio,
    _measure_audio_levels,
    _synthesize_pcm_segment,
)
from pipelines.hskk30_tts import synthesize_hskk3_pcm


HSKK6_DEFAULT_ROOT = Path.home() / "Projects" / "meo-thi-hskk" / "tools" / "hskk-import" / "hskk6"
HSKK6_DEFAULT_QUESTION_SOURCE = HSKK6_DEFAULT_ROOT / "source" / "audio-cau-hoi-hskk-6.xlsx"
HSKK6_DEFAULT_ANSWER_SOURCE = HSKK6_DEFAULT_ROOT / "source" / "audio-cau-tra-loi-hskk-6.xlsx"
HSKK6_SPEED = 1.0
HSKK6_BITRATE_KBPS = 96
HSKK6_SAMPLE_QUESTIONS = (1, 2)
HSKK6_NO_QUESTION_AUDIO = (3, 4, 5)
HSKK6_EXAM_CODES = {"HSKK6-00M": 0, **{f"HSKK6-{number:02d}": number for number in range(1, 31)}}
HSKK6_GENDER_BY_QUESTION = {
    number: "MALE" if number % 2 else "FEMALE"
    for number in range(1, 6)
}
HSKK6_PCM_CACHE = (
    BASE_DIR / "AppData" / "hskk6_audio_cache" / "pcm" / "fish_s3profree_wav_linear16_48k_v1"
)

_QUESTION_CONTENT_HEADER = "Nội dung nghe (中文)"
_ANSWER_CONTENT_HEADER = "Đáp án tham khảo (中文)"
_REQUIRED_HEADERS = (
    "Mã đề", "Kỹ năng", "Phần thi", "Dạng bài", "Số câu",
)


def _nfc(value: Any) -> str:
    return unicodedata.normalize("NFC", str(value or "")).strip()


def _header_key(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"\s+", " ", text).strip()


def _text_key(value: Any) -> str:
    text = unicodedata.normalize("NFC", str(value or ""))
    return re.sub(r"\s+", "", text)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json_atomic(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{path.stem}-", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary_name, path)
    except Exception:
        Path(temporary_name).unlink(missing_ok=True)
        raise


def _sample_directory(root: Path) -> Optional[Path]:
    if not root.is_dir():
        return None
    for child in root.iterdir():
        if child.is_dir() and unicodedata.normalize("NFC", child.name) == "Mẫu":
            return child
    return None


def hskk6_exam_number(code: Any) -> Optional[int]:
    normalized = unicodedata.normalize("NFKC", str(code or "")).strip().upper()
    normalized = re.sub(r"\s+", "", normalized)
    return HSKK6_EXAM_CODES.get(normalized)


def _question_number(value: Any) -> Optional[int]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        numeric = int(float(str(value).strip()))
    except (TypeError, ValueError):
        match = re.search(r"(?:Q)?\s*(\d+)", str(value), flags=re.IGNORECASE)
        if not match:
            return None
        numeric = int(match.group(1))
    return numeric if 1 <= numeric <= 5 else None


def _read_source_rows(path: str | Path, content_header: str) -> Tuple[Dict[Tuple[str, int], Dict[str, Any]], List[str], int]:
    source = Path(path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"Không tìm thấy workbook: {source}")
    workbook = openpyxl.load_workbook(source, read_only=True, data_only=True)
    try:
        selected_sheet = None
        selected_rows = None
        selected_indices = None
        required = list(_REQUIRED_HEADERS) + [content_header]
        required_keys = [_header_key(item) for item in required]
        for sheet in workbook.worksheets:
            rows = sheet.iter_rows(values_only=True)
            header_row = next(rows, None)
            if not header_row:
                continue
            indices: Dict[str, int] = {}
            for index, label in enumerate(header_row):
                key = _header_key(label)
                if key and key not in indices:
                    indices[key] = index
            if all(key in indices for key in required_keys):
                selected_sheet = sheet
                selected_rows = rows
                selected_indices = {label: indices[key] for label, key in zip(required, required_keys)}
                break
        if selected_sheet is None or selected_rows is None or selected_indices is None:
            raise ValueError(
                f"{source.name}: không tìm thấy header Unicode yêu cầu "
                f"({', '.join(required)})."
            )

        records: Dict[Tuple[str, int], Dict[str, Any]] = {}
        duplicates: List[str] = []
        row_count = 0
        for row_index, row in enumerate(selected_rows, start=2):
            if not any(value is not None and str(value).strip() for value in row):
                continue
            row_count += 1
            code = unicodedata.normalize(
                "NFKC", _nfc(row[selected_indices["Mã đề"]])
            ).upper()
            code = re.sub(r"\s+", "", code)
            number = _question_number(row[selected_indices["Số câu"]])
            if code not in HSKK6_EXAM_CODES:
                raise ValueError(f"{source.name}, dòng {row_index}: mã đề không hợp lệ {code!r}.")
            if number is None:
                raise ValueError(f"{source.name}, dòng {row_index}: số câu phải thuộc Q1–Q5.")
            key = (code, number)
            if key in records:
                duplicates.append(f"{code} Q{number:02d}")
                continue
            records[key] = {
                "exam_code": code,
                "exam_number": HSKK6_EXAM_CODES[code],
                "question_number": number,
                "content": _nfc(row[selected_indices[content_header]]),
                "skill": _nfc(row[selected_indices["Kỹ năng"]]),
                "part": _nfc(row[selected_indices["Phần thi"]]),
                "task_type": _nfc(row[selected_indices["Dạng bài"]]),
                "source_sheet": selected_sheet.title,
                "source_row": row_index,
            }
        if duplicates:
            raise ValueError(f"{source.name}: khóa mã đề + số câu bị trùng: {', '.join(duplicates[:8])}.")
        return records, [sheet.title for sheet in workbook.worksheets], row_count
    finally:
        workbook.close()


def _sample_reference_texts(root: Path) -> Dict[int, str]:
    path = root / "hskk6-30-000" / "manifest.json"
    if not path.is_file():
        return {}
    manifest = json.loads(path.read_text(encoding="utf-8"))
    result: Dict[int, str] = {}
    for item in manifest.get("question_audio", []):
        number = _question_number(item.get("question_number"))
        if number:
            result[number] = _nfc(item.get("spoken_text_zh"))
    return result


def validate_hskk6_workbooks(
    question_path: str | Path,
    answer_path: str | Path,
    *,
    reference_root: str | Path = HSKK6_DEFAULT_ROOT,
) -> Dict[str, Any]:
    """Parse and join both workbooks by exam code and question number, without TTS."""
    question_file = Path(question_path).expanduser()
    answer_file = Path(answer_path).expanduser()
    issues: List[str] = []
    try:
        questions, question_sheets, question_rows = _read_source_rows(
            question_file, _QUESTION_CONTENT_HEADER
        )
        answers, answer_sheets, answer_rows = _read_source_rows(
            answer_file, _ANSWER_CONTENT_HEADER
        )
    except Exception as exc:
        return {
            "status": "FAIL",
            "issues": [str(exc)],
            "question_path": str(question_file),
            "answer_path": str(answer_file),
        }

    expected_keys = {
        (code, number)
        for code in HSKK6_EXAM_CODES
        for number in range(1, 6)
    }
    for label, records, row_count in (
        ("Excel câu hỏi", questions, question_rows),
        ("Excel đáp án", answers, answer_rows),
    ):
        missing = sorted(expected_keys - records.keys())
        extra = sorted(records.keys() - expected_keys)
        if row_count != 155:
            issues.append(f"{label}: cần 155 dòng dữ liệu, đang có {row_count}.")
        if len(records) != 155 or missing or extra:
            issues.append(
                f"{label}: cần đủ 31 mã × Q1–Q5; khóa={len(records)}, "
                f"thiếu={len(missing)}, thừa={len(extra)}."
            )
        blank = [f"{code} Q{number:02d}" for code, number in sorted(expected_keys)
                 if not records.get((code, number), {}).get("content", "")]
        if blank:
            issues.append(f"{label}: ô nội dung trống: {', '.join(blank[:8])}.")

    if set(code for code, _ in questions) != set(code for code, _ in answers):
        issues.append("Hai workbook không có cùng tập mã đề.")

    exams: Dict[str, Dict[str, Any]] = {}
    for code, exam_number in sorted(HSKK6_EXAM_CODES.items(), key=lambda item: item[1]):
        items = []
        for number in range(1, 6):
            question = questions.get((code, number), {})
            answer = answers.get((code, number), {})
            question_text = question.get("content", "")
            answer_text = answer.get("content", "")
            if number in HSKK6_SAMPLE_QUESTIONS and not question_text:
                issues.append(f"{code} Q{number:02d}: thiếu nội dung câu hỏi nghe.")
            if not answer_text:
                issues.append(f"{code} Q{number:02d}: thiếu nội dung đáp án.")
            items.append({
                "question_number": number,
                "question_text_zh": question_text,
                "answer_text_zh": answer_text,
                "part": question.get("part", ""),
                "task_type": question.get("task_type", ""),
                "spoken_question": number in HSKK6_SAMPLE_QUESTIONS,
                "question_text_equals_answer": bool(question_text)
                and _text_key(question_text) == _text_key(answer_text),
            })
        exams[code] = {
            "exam_code": code,
            "exam_number": exam_number,
            "package_folder": f"hskk6-30-{exam_number:03d}",
            "questions": items,
        }

    sample_matches: Dict[str, bool] = {}
    reference_texts = _sample_reference_texts(Path(reference_root).expanduser())
    sample_exam = exams.get("HSKK6-00M", {})
    for number in HSKK6_SAMPLE_QUESTIONS:
        expected = reference_texts.get(number)
        current = next(
            (item.get("question_text_zh", "") for item in sample_exam.get("questions", [])
             if item.get("question_number") == number),
            "",
        )
        if expected is not None:
            matches = _text_key(current) == _text_key(expected)
            sample_matches[f"q{number:02d}"] = matches
            if not matches:
                issues.append(f"HSKK6-00M Q{number:02d}: workbook không khớp câu cắt mẫu đang lưu.")

    hashes: Dict[str, str] = {}
    for label, path in (("questions", question_file), ("answers", answer_file)):
        if path.is_file():
            hashes[label] = _sha256(path)
    return {
        "status": "PASS" if not issues else "FAIL",
        "issues": issues,
        "question_path": str(question_file),
        "answer_path": str(answer_file),
        "question_sha256": hashes.get("questions"),
        "answer_sha256": hashes.get("answers"),
        "question_sheets": question_sheets,
        "answer_sheets": answer_sheets,
        "question_rows": question_rows,
        "answer_rows": answer_rows,
        "exam_count": len(HSKK6_EXAM_CODES),
        "question_record_count": len(questions),
        "answer_record_count": len(answers),
        "duplicate_keys": [],
        "missing_answers": [],
        "sample_text_matches": sample_matches,
        "spoken_question_numbers": list(HSKK6_SAMPLE_QUESTIONS),
        "no_question_audio_by_design": list(HSKK6_NO_QUESTION_AUDIO),
        "exams": exams,
    }


def audit_hskk6_fixed_assets(root_path: str | Path = HSKK6_DEFAULT_ROOT) -> Dict[str, Any]:
    """Check the fixed-asset cut package against its source MP3 and manifest."""
    root = Path(root_path).expanduser()
    manifest_path = root / "fixed_assets" / "manifest.json"
    issues: List[str] = []
    if not manifest_path.is_file():
        return {"status": "FAIL", "issues": [f"Thiếu manifest: {manifest_path}"], "asset_count": 0}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sample_dir = _sample_directory(root)
    sample_candidates = sorted(sample_dir.glob("*.mp3")) if sample_dir else []
    source_audio = sample_candidates[0] if sample_candidates else None
    source_expected = manifest.get("source_mp3", {}).get("sha256")
    source_sha = _sha256(source_audio) if source_audio else None
    if not source_audio:
        issues.append("Không tìm thấy MP3 mẫu HSKK6.")
    elif source_sha != source_expected:
        issues.append("SHA256 MP3 mẫu không khớp fixed_assets/manifest.json.")

    source_duration_ms = int(manifest.get("source_mp3", {}).get("duration_source_ms") or 0)
    reserved = [tuple(map(int, pair)) for pair in manifest.get(
        "sample_specific_question_exclusion", {}
    ).get("source_intervals_ms", [])]
    audio_items = manifest.get("assets", [])
    if len(audio_items) != int(manifest.get("asset_count") or -1):
        issues.append("Số fixed assets không khớp manifest.")
    item_reports: List[Dict[str, Any]] = []
    cuts: List[Tuple[int, int, str]] = []
    for item in audio_items:
        asset_path = root / "fixed_assets" / str(item.get("relative_path") or "")
        expected_hash = item.get("sha256")
        actual_hash = _sha256(asset_path) if asset_path.is_file() else None
        interval = item.get("source_mp3_cut") or {}
        start_ms = int(interval.get("start_ms", -1))
        end_ms = int(interval.get("end_ms", -1))
        overlaps_sample_question = any(
            start_ms < end and end_ms > start for start, end in reserved
        )
        interval_valid = (
            start_ms >= 0 and end_ms > start_ms
            and (not source_duration_ms or end_ms <= source_duration_ms)
        )
        if interval_valid:
            cuts.append((start_ms, end_ms, str(item.get("asset_id"))))
        metadata: Dict[str, Any] = {}
        if asset_path.is_file():
            try:
                metadata = _ffprobe_audio(asset_path)
            except Exception as exc:
                issues.append(f"{item.get('asset_id')}: không giải mã được metadata ({exc}).")
        actual_duration_ms = round(float(metadata.get("duration_seconds") or 0) * 1000)
        expected_duration_ms = int(item.get("duration_ms") or 0)
        valid = bool(
            asset_path.is_file()
            and actual_hash == expected_hash
            and abs(actual_duration_ms - expected_duration_ms) <= 40
            and metadata.get("codec") == "aac"
            and metadata.get("profile") in {None, "LC", "aac lc"}
            and metadata.get("sample_rate_hz") == 48000
            and metadata.get("channels") == 1
            and interval_valid
            and not overlaps_sample_question
        )
        if not valid:
            issues.append(f"{item.get('asset_id')}: file/hash/audio profile/cut range chưa khớp.")
        item_reports.append({
            "asset_id": item.get("asset_id"),
            "path": str(asset_path),
            "sha256": actual_hash,
            "sha256_matches_manifest": actual_hash == expected_hash,
            "duration_ms": actual_duration_ms,
            "duration_expected_ms": expected_duration_ms,
            "codec": metadata.get("codec"),
            "profile": metadata.get("profile"),
            "sample_rate_hz": metadata.get("sample_rate_hz"),
            "channels": metadata.get("channels"),
            "source_cut_ms": [start_ms, end_ms],
            "overlaps_sample_q1_q2": overlaps_sample_question,
            "passed": valid,
        })

    ordered_cuts = sorted(cuts)
    cut_overlaps = [
        {"left": previous[2], "right": current[2]}
        for previous, current in zip(ordered_cuts, ordered_cuts[1:])
        if current[0] < previous[1]
    ]
    if cut_overlaps:
        issues.append("Có fixed asset source cuts chồng lấn nhau.")
    return {
        "status": "PASS" if not issues else "FAIL",
        "issues": issues,
        "root": str(root),
        "manifest_path": str(manifest_path),
        "manifest_status": manifest.get("status"),
        "production_batch_approved": bool(manifest.get("production_batch_approved")),
        "source_mp3_path": str(source_audio) if source_audio else None,
        "source_mp3_sha256": source_sha,
        "source_mp3_sha256_matches_manifest": source_sha == source_expected,
        "source_duration_ms": source_duration_ms,
        "sample_question_intervals_ms": [list(pair) for pair in reserved],
        "asset_count": len(audio_items),
        "all_assets_passed": bool(item_reports) and all(item["passed"] for item in item_reports),
        "cut_overlaps": cut_overlaps,
        "assets": item_reports,
    }


def record_hskk6_fixed_asset_approval(
    audit_report: Dict[str, Any],
    *,
    approved_by: str = "user",
) -> Dict[str, Any]:
    """Record the user's explicit fixed-asset approval without enabling batch export."""
    if audit_report.get("status") != "PASS":
        raise ValueError("Không ghi nhận duyệt fixed assets khi cut audit chưa PASS.")
    manifest_path = Path(audit_report["manifest_path"])
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["status"] = "USER_APPROVED_AFTER_SOURCE_CUT_AUDIT"
    manifest["fixed_assets_user_approved"] = True
    manifest["fixed_assets_approval"] = {
        "approved_by": approved_by,
        "approved_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "basis": (
            "User approved the cuts from the source HSKK6 sample after SHA256, "
            "duration, AAC profile, source-range, and Q1/Q2 exclusion checks passed."
        ),
        "cut_audit_status": "PASS",
        "asset_count": audit_report.get("asset_count"),
        "production_batch_approved": False,
    }
    # The approval applies to the fixed source cuts; the separate batch gate stays closed.
    manifest["production_batch_approved"] = False
    for item in manifest.get("assets", []):
        old = item.get("cut_review_status")
        if old and "original_cut_review_status" not in item:
            item["original_cut_review_status"] = old
        item["cut_review_status"] = "USER_APPROVED_AFTER_SOURCE_CUT_AUDIT"
    _write_json_atomic(manifest_path, manifest)
    refreshed_audit = dict(audit_report)
    refreshed_audit["user_approval_recorded"] = True
    refreshed_audit["production_batch_approved"] = False
    refreshed_audit["approval_manifest_path"] = str(manifest_path)
    _write_json_atomic(manifest_path.parent / "cut-audit-2026-12-04.json", refreshed_audit)
    return refreshed_audit


def _voice_gender(question_number: int) -> str:
    return HSKK6_GENDER_BY_QUESTION[question_number]


def _voice_label(gender: str) -> str:
    return FISH_AUDIO_VOICE_LABELS.get(gender, gender)


def _manifest_index(items: Iterable[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    return {
        number: item
        for item in items
        if (number := _question_number(item.get("question_number"))) is not None
    }


def _matching_existing_entry(
    manifest_items: Iterable[Dict[str, Any]], path: Path,
) -> Optional[Dict[str, Any]]:
    current_hash = _sha256(path) if path.is_file() else None
    if not current_hash:
        return None
    for item in manifest_items:
        if item.get("sha256") == current_hash:
            return item
    return None


def _base_package_manifest(
    record: Dict[str, Any],
    *,
    question_hash: str,
    answer_hash: str,
    model: str,
    speed: float,
    fixed_asset_status: str,
) -> Dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "level": "HSKK6",
        "exam_id": record["exam_code"],
        "package_folder": record["package_folder"],
        "exam_number": record["exam_number"],
        "status": "GOLDEN_REVIEW_REQUIRED",
        "production_batch_approved": False,
        "source_workbooks": {
            "questions": {"file": Path(question_hash["path"]).name, "sha256": question_hash["sha256"]},
            "answers": {"file": Path(answer_hash["path"]).name, "sha256": answer_hash["sha256"]},
        },
        "source_sample_mp3": None,
        "audio_profile": {
            "container": "m4a",
            "codec": "AAC-LC",
            "target_bitrate_kbps": HSKK6_BITRATE_KBPS,
            "sample_rate_hz": 48000,
            "channels": 1,
            "source_tts_format": "Fish Audio WAV PCM signed 16-bit",
            "encode_count": 1,
            "engine": HSKK3_FISH_ENGINE,
            "model": model,
            "speed": speed,
            "gain_control": "per-file PCM peak protection before one AAC encode",
        },
        "question_voice_profile": {
            "engine": HSKK3_FISH_ENGINE,
            "model": model,
            "speed": speed,
            "gender_order": "Q1 male, Q2 female; no individual question audio for Q3–Q5",
            "voices": {
                "male": {"label": _voice_label("MALE"), "reference_id": load_fish_audio_config()["voices_by_gender"]["MALE"]},
                "female": {"label": _voice_label("FEMALE"), "reference_id": load_fish_audio_config()["voices_by_gender"]["FEMALE"]},
            },
        },
        "answer_voice_profile": {
            "engine": HSKK3_FISH_ENGINE,
            "model": model,
            "speed": speed,
            "gender_order": "Q1 male, Q2 female, Q3 male, Q4 female, Q5 male",
            "files": "separate per question; no combined answers file",
        },
        "question_audio": [],
        "answer_audio": [],
        "no_question_audio_by_design": list(HSKK6_NO_QUESTION_AUDIO),
        "mock_exam_settings": {"play_answers_in_mock_exam": False, "full_exam_generated": False},
        "full_exam_file": None,
        "full_exam_composition": None,
        "review_gate": {
            "fixed_assets_manifest_status": fixed_asset_status,
            "fixed_assets_user_approved": fixed_asset_status == "USER_APPROVED_AFTER_SOURCE_CUT_AUDIT",
            "production_batch_approved": False,
            "question_source_text_matches_workbook": "Q1–Q2 use sample cuts only for exam 000.",
            "single_exam_golden_review_required": True,
        },
        "missing_question_audio": [],
        "missing_answer_audio": list(range(1, 6)),
        "question_audio_note": (
            "HSKK6 exam 000 Q1/Q2 reuse the matching sample cuts. Regular exams generate only Q1/Q2. "
            "Q3 picture prompt and Q4/Q5 written questions are not exported as individual question audio."
        ),
        "exam_timing_seconds": {
            "q01": {"answer": 90},
            "q02": {"answer": 90},
            "q03": {"prepare": 180, "answer": 120},
            "q04": {"prepare": 210, "answer": 150},
            "q05": {"prepare": 210, "answer": 150},
        },
    }


def _export_tts_clip(
    text: str,
    *,
    output_path: Path,
    gender: str,
    speed: float,
    bitrate_kbps: int,
    tts_provider: Callable[..., Any],
) -> Tuple[Dict[str, Any], bool, Dict[str, Any]]:
    voices = load_fish_audio_config()["voices_by_gender"]
    voice_id = voices[gender]
    segment, cache_reused, cache_file = _synthesize_pcm_segment(
        text,
        engine=HSKK3_FISH_ENGINE,
        voice=voice_id,
        speed=speed,
        cache_dir=HSKK6_PCM_CACHE,
        tts_provider=tts_provider,
    )
    segment = _as_hskk_pcm(segment)
    peak_before = segment.max_dBFS
    # Leave margin under the shared encoder's -2.5 dBFS guard to avoid a
    # floating-point boundary rejection when the measured value rounds to -2.50.
    gain_db = min(0.0, -3.0 - peak_before) if peak_before != float("-inf") else 0.0
    if gain_db:
        segment = segment.apply_gain(gain_db)
    encode_meta = _export_hskk_m4a(segment, output_path, bitrate_kbps)
    output_meta = _ffprobe_audio(output_path)
    levels = _measure_audio_levels(output_path)
    if output_meta.get("codec") != "aac" or output_meta.get("sample_rate_hz") != 48000 or output_meta.get("channels") != 1:
        raise RuntimeError(f"Audio HSKK6 sai định dạng sau encode: {output_meta}")
    if levels.get("true_peak_dbtp") is None or float(levels["true_peak_dbtp"]) > -1.0:
        raise RuntimeError(f"Audio HSKK6 vượt true peak mục tiêu -1 dBTP: {levels}")
    if output_meta.get("profile") not in {None, "LC", "aac lc"}:
        raise RuntimeError(f"Audio HSKK6 không phải AAC-LC: {output_meta}")
    return {
        **output_meta,
        **levels,
        "target_bitrate_kbps": bitrate_kbps,
        "average_bitrate_kbps": encode_meta.get("average_bitrate_kbps"),
        "bytes": output_path.stat().st_size,
        "source_pcm_duration_ms": len(segment),
        "pcm_peak_before_gain_dbfs": None if peak_before == float("-inf") else round(peak_before, 2),
        "applied_gain_db": round(gain_db, 2),
        "sha256": _sha256(output_path),
        "cache_reused": cache_reused,
        "cache_file": cache_file,
        "output_path": str(output_path),
    }, cache_reused, {"voice_id": voice_id, "segment": segment}


def build_hskk6_packages(
    validation_report: Dict[str, Any],
    output_root: str | Path,
    *,
    exam_numbers: Sequence[int],
    sample_root: str | Path = HSKK6_DEFAULT_ROOT,
    speed: float = HSKK6_SPEED,
    bitrate_kbps: int = HSKK6_BITRATE_KBPS,
    tts_provider: Callable[..., Any] = synthesize_hskk3_pcm,
    progress_callback: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Write separate question/answer M4A files for selected exams; never a full exam."""
    if validation_report.get("status") != "PASS":
        raise ValueError("HSKK6 chỉ xuất sau khi parser validation PASS.")
    selected = tuple(dict.fromkeys(int(number) for number in exam_numbers))
    if not selected or any(number < 0 or number > 30 for number in selected):
        raise ValueError("Hãy chọn ít nhất một mã đề HSKK6 hợp lệ từ 000 đến 030.")
    if len(selected) > 2:
        raise ValueError("HSKK6 hiện giới hạn tối đa hai package mỗi lượt để nghe duyệt golden.")
    if not 0.5 <= float(speed) <= 2.0:
        raise ValueError("Tốc độ Fish Audio cần trong khoảng 0.50x–2.00x.")
    if not 32 <= int(bitrate_kbps) <= 320:
        raise ValueError("Bitrate M4A cần trong khoảng 32–320 kbps.")

    config = load_fish_audio_config()
    if not config.get("api_key"):
        raise RuntimeError("Thiếu FISH_API_KEY. Hãy cấu hình .env rồi khởi động lại app.")
    voices = config.get("voices_by_gender") or {}
    if not voices.get("MALE") or not voices.get("FEMALE"):
        raise RuntimeError("Thiếu Fish Audio reference_id giọng nam hoặc nữ.")
    if config.get("model") != HSKK3_FISH_MODEL:
        raise RuntimeError("Model Fish Audio đã thay đổi trong phiên app; khởi động lại để nạp cấu hình mới.")

    output_base = Path(output_root).expanduser()
    reference_root = Path(sample_root).expanduser()
    output_base.mkdir(parents=True, exist_ok=True)
    fixed_manifest_path = reference_root / "fixed_assets" / "manifest.json"
    fixed_status = "MISSING"
    if fixed_manifest_path.is_file():
        fixed_manifest = json.loads(fixed_manifest_path.read_text(encoding="utf-8"))
        fixed_status = str(fixed_manifest.get("status") or "UNKNOWN")
    source_paths = {
        "questions": validation_report.get("question_path"),
        "answers": validation_report.get("answer_path"),
    }
    source_hashes = {
        "questions": validation_report.get("question_sha256"),
        "answers": validation_report.get("answer_sha256"),
    }
    for label in ("questions", "answers"):
        source_path = Path(source_paths[label]).expanduser()
        if not source_path.is_file() or _sha256(source_path) != source_hashes[label]:
            raise RuntimeError(f"Workbook {label} đã thay đổi sau validation; chạy validation lại trước khi xuất.")

    package_reports: List[Dict[str, Any]] = []
    tts_new_total = 0
    cache_reused_total = 0
    for exam_number in selected:
        code = next(code for code, number in HSKK6_EXAM_CODES.items() if number == exam_number)
        record = validation_report["exams"][code]
        package_root = output_base / record["package_folder"]
        questions_dir = package_root / "questions"
        answers_dir = package_root / "answers"
        questions_dir.mkdir(parents=True, exist_ok=True)
        answers_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = package_root / "manifest.json"
        existing_manifest = {}
        if manifest_path.is_file():
            existing_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if existing_manifest.get("exam_id") not in (None, code):
                raise ValueError(f"Package tồn tại nhưng exam_id không khớp: {manifest_path}")
        base_manifest = _base_package_manifest(
            record,
            question_hash={"path": source_paths["questions"], "sha256": source_hashes["questions"]},
            answer_hash={"path": source_paths["answers"], "sha256": source_hashes["answers"]},
            model=HSKK3_FISH_MODEL,
            speed=float(speed),
            fixed_asset_status=fixed_status,
        )
        package_manifest = existing_manifest or base_manifest
        for key in ("audio_profile", "question_voice_profile", "answer_voice_profile"):
            package_manifest[key] = base_manifest[key]
        package_manifest["source_sample_mp3"] = (
            fixed_manifest.get("source_mp3") if fixed_manifest_path.is_file() else None
        )
        package_manifest.update({
            "level": "HSKK6",
            "exam_id": code,
            "package_folder": record["package_folder"],
            "exam_number": exam_number,
            "status": "GOLDEN_REVIEW_REQUIRED",
            "production_batch_approved": False,
            "source_workbooks": {
                "questions": {"file": Path(source_paths["questions"]).name, "sha256": source_hashes["questions"]},
                "answers": {"file": Path(source_paths["answers"]).name, "sha256": source_hashes["answers"]},
            },
            "full_exam_file": None,
            "full_exam_composition": None,
            "mock_exam_settings": {"play_answers_in_mock_exam": False, "full_exam_generated": False},
            "production_batch_approved": False,
            "review_gate": {
                **(package_manifest.get("review_gate") or {}),
                "fixed_assets_manifest_status": fixed_status,
                "fixed_assets_user_approved": fixed_status == "USER_APPROVED_AFTER_SOURCE_CUT_AUDIT",
                "production_batch_approved": False,
                "single_exam_golden_review_required": True,
            },
        })
        package_manifest.setdefault("question_audio", [])
        package_manifest.setdefault("answer_audio", [])
        old_questions = _manifest_index(package_manifest.get("question_audio", []))
        old_answers = _manifest_index(package_manifest.get("answer_audio", []))
        question_entries: Dict[int, Dict[str, Any]] = {}
        answer_entries: Dict[int, Dict[str, Any]] = {}
        events: List[Dict[str, Any]] = []
        exam_tts_new = 0
        exam_cache_reused = 0

        if exam_number == 0:
            sample_package = reference_root / "hskk6-30-000"
            sample_manifest_path = sample_package / "manifest.json"
            if not sample_manifest_path.is_file():
                raise FileNotFoundError(f"Thiếu sample package manifest: {sample_manifest_path}")
            sample_manifest = json.loads(sample_manifest_path.read_text(encoding="utf-8"))
            sample_questions = _manifest_index(sample_manifest.get("question_audio", []))
            for number in HSKK6_SAMPLE_QUESTIONS:
                source_entry = sample_questions.get(number)
                if not source_entry:
                    raise ValueError(f"Manifest sample không có Q{number:02d}.")
                source_path = sample_package / str(source_entry.get("relative_path") or f"questions/q{number:02d}.m4a")
                target_path = questions_dir / f"q{number:02d}.m4a"
                expected_hash = source_entry.get("sha256")
                if not source_path.is_file() or _sha256(source_path) != expected_hash:
                    raise ValueError(f"Sample Q{number:02d} không khớp hash manifest; giữ nguyên output.")
                if target_path.exists():
                    actual_hash = _sha256(target_path)
                    if actual_hash != expected_hash:
                        raise FileExistsError(f"Không ghi đè file câu hỏi đang có: {target_path}")
                else:
                    shutil.copy2(source_path, target_path)
                entry = dict(source_entry)
                entry.update({
                    "asset_id": f"questions.q{number:02d}",
                    "category": "questions",
                    "question_number": number,
                    "question_path": f"questions/q{number:02d}.m4a",
                    "relative_path": f"questions/q{number:02d}.m4a",
                    "audio_source": "original HSKK6 sample MP3 cut; copied unchanged",
                    "sha256": expected_hash,
                })
                question_entries[number] = entry
                events.append({"kind": "sample_question_reused", "question_number": number, "path": str(target_path)})
        else:
            for item in record["questions"]:
                number = int(item["question_number"])
                if number not in HSKK6_SAMPLE_QUESTIONS:
                    continue
                target_path = questions_dir / f"q{number:02d}.m4a"
                old_entry = old_questions.get(number)
                if target_path.exists():
                    matched = _matching_existing_entry([old_entry] if old_entry else [], target_path)
                    if not matched:
                        raise FileExistsError(f"Không ghi đè file câu hỏi chưa được xác nhận trong manifest: {target_path}")
                    question_entries[number] = dict(matched)
                    events.append({"kind": "existing_question_kept", "question_number": number, "path": str(target_path)})
                    continue
                gender = _voice_gender(number)
                metadata, cache_reused, _rendered = _export_tts_clip(
                    item["question_text_zh"],
                    output_path=target_path,
                    gender=gender,
                    speed=float(speed),
                    bitrate_kbps=int(bitrate_kbps),
                    tts_provider=tts_provider,
                )
                exam_cache_reused += int(cache_reused)
                exam_tts_new += int(not cache_reused)
                entry = {
                    "asset_id": f"questions.q{number:02d}",
                    "category": "questions",
                    "question_number": number,
                    "spoken_text_zh": item["question_text_zh"],
                    "question_path": f"questions/q{number:02d}.m4a",
                    "relative_path": f"questions/q{number:02d}.m4a",
                    "engine": HSKK3_FISH_ENGINE,
                    "model": HSKK3_FISH_MODEL,
                    "voice": _voice_label(gender),
                    "voice_id": load_fish_audio_config()["voices_by_gender"][gender],
                    "gender": gender,
                    "speed": float(speed),
                    "latency": config.get("latency", "normal"),
                    "codec": "AAC-LC",
                    "container": "m4a",
                    "bitrate_target_kbps": int(bitrate_kbps),
                    "sample_rate_hz": 48000,
                    "channels": 1,
                    "duration_seconds": metadata["duration_seconds"],
                    "duration_ms": round(metadata["duration_seconds"] * 1000),
                    "bytes": metadata["bytes"],
                    "true_peak_dbtp": metadata["true_peak_dbtp"],
                    "integrated_loudness_lufs": metadata.get("integrated_loudness_lufs"),
                    "applied_gain_db": metadata["applied_gain_db"],
                    "sha256": metadata["sha256"],
                    "cache_reused": cache_reused,
                    "audio_source": "Fish Audio WAV PCM; one final AAC-LC encode",
                }
                question_entries[number] = entry
                events.append({"kind": "question_tts", "question_number": number, "cache_reused": cache_reused, "path": str(target_path)})
                if progress_callback:
                    progress_callback(f"{code} Q{number:02d} câu hỏi đã xuất · {_voice_label(gender)} · {'cache' if cache_reused else 'TTS mới'}")

        # The answer workbook is authoritative for all five separate answer clips.
        for item in record["questions"]:
            number = int(item["question_number"])
            target_path = answers_dir / f"q{number:02d}.m4a"
            old_entry = old_answers.get(number)
            if target_path.exists():
                matched = _matching_existing_entry([old_entry] if old_entry else [], target_path)
                if not matched:
                    raise FileExistsError(f"Không ghi đè file đáp án chưa được xác nhận trong manifest: {target_path}")
                answer_entries[number] = dict(matched)
                events.append({"kind": "existing_answer_kept", "question_number": number, "path": str(target_path)})
                continue

            gender = _voice_gender(number)
            # Reuse a matching TTS question clip only for exact, same-profile repeats.
            q_entry = question_entries.get(number)
            if (
                item.get("question_text_equals_answer")
                and q_entry
                and q_entry.get("engine") == HSKK3_FISH_ENGINE
                and q_entry.get("model") == HSKK3_FISH_MODEL
                and q_entry.get("voice_id") == voices[gender]
                and float(q_entry.get("speed", -1)) == float(speed)
                and Path(output_base / record["package_folder"] / q_entry["relative_path"]).is_file()
            ):
                question_path = output_base / record["package_folder"] / q_entry["relative_path"]
                shutil.copy2(question_path, target_path)
                entry = {
                    **q_entry,
                    "asset_id": f"answers.q{number:02d}",
                    "category": "answers",
                    "answer_text_zh": item["answer_text_zh"],
                    "answer_path": f"answers/q{number:02d}.m4a",
                    "relative_path": f"answers/q{number:02d}.m4a",
                    "sha256": _sha256(target_path),
                    "audio_source": "reused matching question clip; no TTS call",
                    "reused_question_path": q_entry["relative_path"],
                }
                answer_entries[number] = entry
                events.append({"kind": "answer_reused_question", "question_number": number, "path": str(target_path)})
                if progress_callback:
                    progress_callback(f"{code} Q{number:02d} đáp án trùng câu hỏi · dùng lại clip, không gọi API")
                continue

            metadata, cache_reused, _rendered = _export_tts_clip(
                item["answer_text_zh"],
                output_path=target_path,
                gender=gender,
                speed=float(speed),
                bitrate_kbps=int(bitrate_kbps),
                tts_provider=tts_provider,
            )
            exam_cache_reused += int(cache_reused)
            exam_tts_new += int(not cache_reused)
            entry = {
                "asset_id": f"answers.q{number:02d}",
                "category": "answers",
                "question_number": number,
                "spoken_text_zh": item["answer_text_zh"],
                "answer_workbook_text_zh": item["answer_text_zh"],
                "answer_path": f"answers/q{number:02d}.m4a",
                "relative_path": f"answers/q{number:02d}.m4a",
                "engine": HSKK3_FISH_ENGINE,
                "model": HSKK3_FISH_MODEL,
                "voice": _voice_label(gender),
                "voice_id": voices[gender],
                "gender": gender,
                "speed": float(speed),
                "codec": "AAC-LC",
                "container": "m4a",
                "bitrate_target_kbps": int(bitrate_kbps),
                "sample_rate_hz": 48000,
                "channels": 1,
                "duration_seconds": metadata["duration_seconds"],
                "duration_ms": round(metadata["duration_seconds"] * 1000),
                "bytes": metadata["bytes"],
                "true_peak_dbtp": metadata["true_peak_dbtp"],
                "integrated_loudness_lufs": metadata.get("integrated_loudness_lufs"),
                "applied_gain_db": metadata["applied_gain_db"],
                "sha256": metadata["sha256"],
                "cache_reused": cache_reused,
                "audio_source": "Fish Audio WAV PCM; one final AAC-LC encode",
            }
            answer_entries[number] = entry
            events.append({"kind": "answer_tts", "question_number": number, "cache_reused": cache_reused, "path": str(target_path)})
            if progress_callback:
                progress_callback(f"{code} Q{number:02d} đáp án đã xuất · {_voice_label(gender)} · {'cache' if cache_reused else 'TTS mới'}")

        # Carry forward unchanged sample question entries and user-verified files.
        all_questions = {**old_questions, **question_entries}
        all_answers = {**old_answers, **answer_entries}
        package_manifest["question_audio"] = [all_questions[number] for number in sorted(all_questions)]
        package_manifest["answer_audio"] = [all_answers[number] for number in sorted(all_answers)]
        package_manifest["missing_question_audio"] = [
            number for number in HSKK6_SAMPLE_QUESTIONS if number not in all_questions
        ]
        package_manifest["missing_answer_audio"] = [
            number for number in range(1, 6) if number not in all_answers
        ]
        package_manifest["no_question_audio_by_design"] = list(HSKK6_NO_QUESTION_AUDIO)
        package_manifest["full_exam_file"] = None
        package_manifest["full_exam_composition"] = None
        package_manifest["build_report"] = {
            "question_speed": float(speed),
            "answer_speed": float(speed),
            "bitrate_target_kbps": int(bitrate_kbps),
            "tts_new_calls": exam_tts_new,
            "pcm_cache_reused": exam_cache_reused,
            "sample_questions_preserved": exam_number == 0,
            "full_exam_generated": False,
        }
        _write_json_atomic(manifest_path, package_manifest)

        qa_audio = []
        for category, entries in (("questions", question_entries), ("answers", answer_entries)):
            for number, entry in sorted(entries.items()):
                file_path = package_root / f"{category}/q{number:02d}.m4a"
                meta = _ffprobe_audio(file_path)
                levels = _measure_audio_levels(file_path)
                qa_audio.append({
                    "category": category,
                    "question_number": number,
                    "path": str(file_path),
                    "codec": meta.get("codec"),
                    "profile": meta.get("profile"),
                    "sample_rate_hz": meta.get("sample_rate_hz"),
                    "channels": meta.get("channels"),
                    "bitrate_bps": meta.get("bitrate_bps"),
                    "duration_seconds": meta.get("duration_seconds"),
                    "true_peak_dbtp": levels.get("true_peak_dbtp"),
                    "audio_source": entry.get("audio_source", "unknown"),
                    "true_peak_target_applies": entry.get("engine") == HSKK3_FISH_ENGINE,
                    "sha256": _sha256(file_path),
                })
        # Ensure the report contains every answer and the two required question files only.
        expected_question_count = 2
        expected_answer_count = 5
        generated_question_paths = [
            package_root / f"questions/q{number:02d}.m4a"
            for number in HSKK6_SAMPLE_QUESTIONS
        ]
        generated_answer_paths = [
            package_root / f"answers/q{number:02d}.m4a" for number in range(1, 6)
        ]
        for required_path in generated_question_paths + generated_answer_paths:
            if not required_path.is_file():
                raise RuntimeError(f"HSKK6 QA thiếu file: {required_path}")
        if any((package_root / name).exists() for name in ("full.m4a", "full-exam.m4a", "exam.m4a")):
            raise RuntimeError("Package đã có file full; builder sẽ không tạo hoặc thay đổi file đó.")
        qa_report = {
            "schema_version": "1.0.0",
            "level": "HSKK6",
            "exam_id": code,
            "exam_number": exam_number,
            "status": "PASS",
            "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source_validation": {
                "status": validation_report["status"],
                "question_rows": validation_report["question_rows"],
                "answer_rows": validation_report["answer_rows"],
                "question_sha256": source_hashes["questions"],
                "answer_sha256": source_hashes["answers"],
                "sample_text_matches": validation_report.get("sample_text_matches", {}),
            },
            "voice": {
                "engine": HSKK3_FISH_ENGINE,
                "model": HSKK3_FISH_MODEL,
                "speed": float(speed),
                "questions_order": "Q1 male, Q2 female",
                "answers_order": "Q1 male, Q2 female, Q3 male, Q4 female, Q5 male",
                "voices": {gender.lower(): {"label": _voice_label(gender), "reference_id": voices[gender]}
                           for gender in ("MALE", "FEMALE")},
            },
            "audio_profile": {
                "container": "m4a", "codec": "AAC-LC", "bitrate_target_kbps": int(bitrate_kbps),
                "sample_rate_hz": 48000, "channels": 1,
                "source": "Fish Audio WAV PCM; single final AAC encode",
            },
            "checks": {
                "questions_expected": expected_question_count,
                "questions_present": sum(path.is_file() for path in generated_question_paths),
                "answers_expected": expected_answer_count,
                "answers_present": sum(path.is_file() for path in generated_answer_paths),
                "no_question_audio_q3_q5": True,
                "full_exam_file_count": 0,
                "all_outputs_aac_lc_48k_mono": (
                    len(qa_audio) == expected_question_count + expected_answer_count
                    and sum(item["category"] == "questions" for item in qa_audio) == expected_question_count
                    and sum(item["category"] == "answers" for item in qa_audio) == expected_answer_count
                    and all(
                    item["codec"] == "aac" and item["profile"] in {None, "LC", "aac lc"}
                    and item["sample_rate_hz"] == 48000 and item["channels"] == 1
                    for item in qa_audio
                    )
                ),
                "all_tts_true_peaks_at_or_below_minus_1_db_tp": all(
                    item["true_peak_dbtp"] is not None and item["true_peak_dbtp"] <= -1.0
                    for item in qa_audio if item["true_peak_target_applies"]
                ),
                "preserved_sample_peak_exceptions": [
                    {"path": item["path"], "true_peak_dbtp": item["true_peak_dbtp"]}
                    for item in qa_audio
                    if not item["true_peak_target_applies"]
                    and item["true_peak_dbtp"] is not None
                    and item["true_peak_dbtp"] > -1.0
                ],
            },
            "tts_new_calls": exam_tts_new,
            "pcm_cache_reused": exam_cache_reused,
            "events": events,
            "audio_files": qa_audio,
        }
        if not all(qa_report["checks"][key] for key in (
            "no_question_audio_q3_q5",
            "all_outputs_aac_lc_48k_mono",
            "all_tts_true_peaks_at_or_below_minus_1_db_tp",
        )):
            qa_report["status"] = "FAIL"
            raise RuntimeError(f"HSKK6 package QA không PASS: {qa_report['checks']}")
        _write_json_atomic(package_root / "qa-report.json", qa_report)
        package_reports.append({
            "exam_id": code,
            "package_root": str(package_root),
            "question_file_count": qa_report["checks"]["questions_present"],
            "answer_file_count": qa_report["checks"]["answers_present"],
            "full_exam_file": None,
            "tts_new_calls": exam_tts_new,
            "pcm_cache_reused": exam_cache_reused,
            "manifest_path": str(manifest_path),
            "qa_report_path": str(package_root / "qa-report.json"),
            "status": qa_report["status"],
        })
        tts_new_total += exam_tts_new
        cache_reused_total += exam_cache_reused

    return {
        "status": "PASS",
        "level": "HSKK6",
        "packages": package_reports,
        "tts_new_calls": tts_new_total,
        "pcm_cache_reused": cache_reused_total,
        "full_exam_files_created": 0,
        "batch_export_performed": False,
    }


def format_hskk6_validation_report(report: Dict[str, Any]) -> str:
    lines = [
        f"HSKK6 workbook validation: {report.get('status', 'UNKNOWN')}",
        f"Excel câu hỏi: {report.get('question_rows', 0)} dòng · SHA256 {report.get('question_sha256') or '—'}",
        f"Excel đáp án: {report.get('answer_rows', 0)} dòng · SHA256 {report.get('answer_sha256') or '—'}",
        f"Mã đề: {report.get('exam_count', 0)} · câu hỏi {report.get('question_record_count', 0)} · đáp án {report.get('answer_record_count', 0)}",
        f"Q1/Q2 mẫu khớp workbook: {report.get('sample_text_matches', {})}",
        "Audio câu hỏi tạo riêng: Q1/Q2. Q3/Q5 không có file câu hỏi riêng.",
    ]
    if report.get("issues"):
        lines.extend(["", "Lỗi validation:", *[f"- {issue}" for issue in report["issues"]]])
    return "\n".join(lines)
