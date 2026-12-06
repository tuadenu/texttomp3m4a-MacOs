"""HSKK 3.0 oral audio source parsing and validation.

This profile is intentionally separate from the HSK listening pipeline.  It
contains no fixed-asset guesses and never writes audio from unreviewed assets.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import tempfile
import unicodedata
import wave
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from openpyxl import load_workbook
from pydub import AudioSegment
from pydub.silence import detect_nonsilent

from pipelines.fish_audio_config import (
    FISH_AUDIO_ENGINE,
    FISH_AUDIO_LATENCY,
    FISH_AUDIO_MODEL,
    load_fish_audio_config,
)


BASE_DIR = Path(__file__).resolve().parents[1]
HSKK30_ROOT = BASE_DIR / "testdata" / "hskk" / "hskk3"
HSKK3_DEFAULT_EXAM_SOURCE = HSKK30_ROOT / unicodedata.normalize("NFD", "audio-de-thi-hskk3.xlsx")
HSKK3_DEFAULT_ANSWER_SOURCE = HSKK30_ROOT / unicodedata.normalize("NFD", "audio câu trả lời hskk 30.xlsx")
HSKK3_DEFAULT_ASSET_ZIP = BASE_DIR / "assets" / "hskk30" / "hskk3" / "hskk3_30_fixed_assets_review_v1.zip"
HSKK3_SAMPLE_ROOT = BASE_DIR / "assets" / "hskk30" / "hskk3"
HSKK3_DEFAULT_SAMPLE_AUDIO = next(HSKK3_SAMPLE_ROOT.rglob("*.mp3"), HSKK3_SAMPLE_ROOT / "sample.mp3")
HSKK3_DEFAULT_SAMPLE_PDF = next(HSKK3_SAMPLE_ROOT.rglob("*.pdf"), HSKK3_SAMPLE_ROOT / "sample.pdf")
HSKK3_DEFAULT_SAMPLE_TRANSCRIPT = next(HSKK3_SAMPLE_ROOT.rglob("*.docx"), HSKK3_SAMPLE_ROOT / "sample-transcript.docx")
HSKK3_REVIEWED_SAMPLE_PDF_SHA256 = "68d0dbb4597bf3283a979a8922dbec7eb27a0e6ee205125ab4526142851d1913"
HSKK3_REVIEWED_TRANSCRIPT_SHA256 = "762698e692759d72d60c3439241f688bf5ae9abb5c5dd29df20912ae0d147ff2"

HSKK3_GOOGLE_ENGINE = "Google Cloud TTS"
HSKK3_FEMALE_VOICE = "cmn-CN-Standard-A"
HSKK3_MALE_VOICE = "cmn-CN-Standard-C"
HSKK3_FISH_ENGINE = FISH_AUDIO_ENGINE
HSKK3_FISH_MODEL = FISH_AUDIO_MODEL
HSKK3_FISH_LATENCY = FISH_AUDIO_LATENCY
_FISH_AUDIO_CONFIG = load_fish_audio_config()
HSKK3_FISH_VOICE_BY_GENDER = dict(_FISH_AUDIO_CONFIG["voices_by_gender"])
HSKK3_QUESTION_SPEED = 0.7
HSKK_POLLY_ENGINE = "Amazon Polly"
HSKK_POLLY_VOICE = "Zhiyu"
HSKK3_POLLY_ANSWER_CACHE_PROFILE = "hskk3_polly_standard_zhiyu_pcm16_48k_v1"
HSKK_ANSWER_TTS_PROFILE_BY_LEVEL = {
    level: {
        "engine": HSKK_POLLY_ENGINE,
        "engine_model": "standard",
        "voice_id": HSKK_POLLY_VOICE,
        "voice_gender": "FEMALE",
        "speed": 1.0,
        "target_loudness_lufs": -20.0,
        "source_format": "PCM signed 16-bit little-endian, 16 kHz mono",
        "cache_profile": HSKK3_POLLY_ANSWER_CACHE_PROFILE,
    }
    for level in ("HSK3", "HSK4", "HSK5", "HSK6", "HSK7–9")
}
HSKK3_VOICE_BY_GENDER = {
    "FEMALE": HSKK3_FISH_VOICE_BY_GENDER["FEMALE"],
    "MALE": HSKK3_FISH_VOICE_BY_GENDER["MALE"],
}
HSKK3_ANSWER_NUMBER_TEXTS = tuple(
    f"第{number}题" for number in ("一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二", "十三", "十四", "十五")
)

HSKK3_AUDIO_PROFILE = {
    "level": "HSKK3",
    "engine": HSKK3_FISH_ENGINE,
    "engine_model": HSKK3_FISH_MODEL,
    "latency": HSKK3_FISH_LATENCY,
    "voice_by_gender": HSKK3_VOICE_BY_GENDER,
    "question_gender_rule": "odd=FEMALE, even=MALE",
    "container": "m4a",
    "codec": "aac_low",
    "bitrate_kbps": 96,
    "sample_rate_hz": 48000,
    "channels": 1,
    "speed": HSKK3_QUESTION_SPEED,
    "true_peak_dbtp_max": -1.0,
    "speech_to_beep_ms": 2200,
    "repeat_pause_ms": 10580,
    "repeat_pause_q8_ms": 11090,
    "number_to_content_ms": None,
    "part2_answer_pause_ms": 15190,
    "part3_q14_prepare_ms": 180660,
    "part3_q15_prepare_ms": 180610,
    "part3_q14_answer_ms": 90180,
    "part3_q15_answer_ms": 90190,
    "answer_number_to_content_ms": 600,
    "combined_answer_gap_ms": 1200,
    "tts_target_loudness_offset_lu": -1.0,
    "tts_pcm_peak_ceiling_dbfs": -2.5,
    # None means derive a voice-specific gain from the measured source reference.
    "exam_tts_gain_db_by_gender": {"FEMALE": None, "MALE": None},
    "answer_tts_gain_db_by_gender": {"FEMALE": None, "MALE": None},
    "answer_number_voice": HSKK3_FISH_VOICE_BY_GENDER["FEMALE"],
    "answer_number_gender": "FEMALE",
    "voice_reference_assets": tuple(
        [f"hskk3_q{question}_number.m4a" for question in range(2, 9)]
        + [
            "hskk3_q13_end_q14_prepare_REVIEW.m4a",
            "hskk3_q14_end_q15_prepare_REVIEW.m4a",
        ]
    ),
    "cache_profile": "hskk3_fish_s21profree_wav_linear16_48k_v1",
    "read_part3_questions": False,
    "production_batch_approved": False,
}

# HSKK3 uses the cloned Fish voices. Other levels retain their current answer
# profiles until their own source/audio setup is migrated.
HSKK_ANSWER_TTS_PROFILE_BY_LEVEL["HSK3"].update({
    "engine": HSKK3_FISH_ENGINE,
    "engine_model": HSKK3_FISH_MODEL,
    "voice_id": "gender_by_question_number",
    "voice_gender": "FEMALE_MALE_ALTERNATING",
    "source_format": "Fish Audio WAV decoded to PCM signed 16-bit, 48 kHz mono",
    "cache_profile": HSKK3_AUDIO_PROFILE["cache_profile"],
})

# This verification is tied to the exact provisional archive and MP3 hashes.
# A changed ZIP/source must be re-audited before it can be used for a golden.
HSKK3_REVIEWED_SOURCE_SHA256 = "844271e97474431fdf9bf77e3321c6891010a313f3466017d483f84ed55ab152"
HSKK3_REVIEWED_ASSET_ZIP_SHA256 = "9846170ec6966e84b384a4f3eefc929a3b8330ed734b16ae7b90f630bbf0dbb6"
HSKK3_REVIEWED_REVIEW_ASSETS = {
    "hskk3_q13_end_q14_prepare_REVIEW.m4a": "第13题结束，现在开始准备第14题，可以在试卷上写提纲，准备时间为三分钟。",
    "hskk3_q14_end_q15_prepare_REVIEW.m4a": "第十四题结束，现在开始准备第十五题，可以在试卷上写提纲，准备时间为三分钟。",
}
HSKK3_INTRO_ASR_TEXT = (
    "你叫什么名字？你是哪国人？你的准考证号码后五位是多少？"
)
HSKK3_REVIEW_METHOD = (
    "Local Whisper base ASR compared with the official sample PDF and transcript. "
    "Human listening has not been completed; fixed-asset boundary sign-off and production batch remain locked."
)
HSKK3_REQUIRED_ASSET_FILES = frozenset({
    "hskk3_intro_part1_q1.m4a",
    "hskk3_q2_number.m4a",
    "hskk3_q3_number.m4a",
    "hskk3_q4_number.m4a",
    "hskk3_q5_number.m4a",
    "hskk3_q6_number.m4a",
    "hskk3_q7_number.m4a",
    "hskk3_q8_number.m4a",
    "hskk3_repeat_beep.m4a",
    "hskk3_part2_q9_start.m4a",
    "hskk3_q9_end_q10_start.m4a",
    "hskk3_q10_end_q11_start.m4a",
    "hskk3_q11_end_q12_start.m4a",
    "hskk3_q12_end_q13_start.m4a",
    "hskk3_q13_end_q14_prepare_REVIEW.m4a",
    "hskk3_q14_answer_start.m4a",
    "hskk3_q14_end_q15_prepare_REVIEW.m4a",
    "hskk3_q15_answer_start.m4a",
    "hskk3_q15_end_outro.m4a",
})

HSKK3_LEVELS = ("HSK3", "HSK4", "HSK5", "HSK6", "HSK7–9")
HSKK3_ACTIVE_LEVELS = frozenset({"HSK3"})
HSKK3_PART_BY_QUESTION = {**{number: 1 for number in range(1, 9)},
                          **{number: 2 for number in range(9, 14)},
                          **{number: 3 for number in range(14, 16)}}
_AAC_ENCODER_CACHE: Optional[Tuple[str, List[str], str]] = None

_HEADER_ALIASES = {
    "exam_code": ("ma de", "exam code", "exam id", "ma bai thi"),
    "skill": ("ky nang", "skill"),
    "part": ("phan thi", "phan", "part"),
    "task_type": ("dang bai", "task type", "question type"),
    "question_number": ("so cau", "cau so", "question number", "question no"),
    "content": (
        "noi dung nghe", "dap an tham khao", "noi dung", "content",
        "reference answer", "answer text",
    ),
}
_EXPECTED_TASK_TYPES = {
    1: ("nghe va nhac lai", "听后重复"),
    2: ("nhin tranh noi", "看图说话"),
    3: ("tra loi cau hoi", "回答问题"),
}


def _plain(value: Any) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFC", str(value))
    text = text.replace("\u00a0", " ").replace("\u3000", " ")
    return re.sub(r"\s+", " ", text).strip()


def _header_key(value: Any) -> str:
    text = unicodedata.normalize("NFD", _plain(value).casefold().replace("đ", "d"))
    text = "".join(char for char in text if unicodedata.category(char) != "Mn")
    return re.sub(r"[^a-z0-9\u3400-\u9fff]+", " ", text).strip()


def _cell_key(value: Any) -> str:
    return re.sub(r"\s+", " ", _plain(value)).strip()


def _exam_key(value: Any) -> str:
    return re.sub(r"[\s\u00a0\u3000]+", "", _plain(value)).casefold()


def _question_number(value: Any) -> Optional[int]:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    match = re.search(r"(?<!\d)(\d{1,2})(?!\d)", _plain(value))
    return int(match.group(1)) if match else None


def _part_number(value: Any) -> Optional[int]:
    text = _plain(value).casefold()
    match = re.search(r"(?:part|phan|p)\s*([1-3])\b", text)
    if match:
        return int(match.group(1))
    match = re.search(r"(?:第\s*)?([一二三123])(?:\s*部分|\s*part)?", text)
    if not match:
        return None
    return {"一": 1, "二": 2, "三": 3, "1": 1, "2": 2, "3": 3}[match.group(1)]


def _find_header_row(rows: Iterable[Tuple[Any, ...]]) -> Tuple[int, Dict[str, int]]:
    for row_index, row in enumerate(rows):
        by_name: Dict[str, int] = {}
        normalized = [_header_key(value) for value in row]
        for field, aliases in _HEADER_ALIASES.items():
            alias_keys = tuple(_header_key(alias) for alias in aliases)
            for column_index, key in enumerate(normalized):
                if key and any(key == alias or key.startswith(alias + " ") for alias in alias_keys):
                    by_name[field] = column_index
                    break
        if len(by_name) == len(_HEADER_ALIASES):
            return row_index, by_name
        if row_index >= 20:
            break
    raise ValueError("Không tìm thấy header đủ 6 cột HSKK3 trong 21 dòng đầu.")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_workbook_rows(path: str | Path, kind: str) -> Dict[str, Any]:
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"Không tìm thấy Excel {kind}: {source}")
    workbook = load_workbook(source, read_only=True, data_only=True)
    try:
        chosen = None
        header_row_index = -1
        columns: Dict[str, int] = {}
        for sheet in workbook.worksheets:
            candidate_rows = sheet.iter_rows(values_only=True)
            preview = list()
            for _ in range(21):
                try:
                    preview.append(next(candidate_rows))
                except StopIteration:
                    break
            try:
                header_row_index, columns = _find_header_row(preview)
                chosen = sheet
                break
            except ValueError:
                continue
        if chosen is None:
            raise ValueError(f"Excel {kind} không có sheet chứa đúng header HSKK3.")

        rows: List[Dict[str, Any]] = []
        for row_number, values in enumerate(chosen.iter_rows(values_only=True), start=1):
            if row_number <= header_row_index + 1:
                continue
            values = tuple(values or ())
            selected = {
                field: _plain(values[index]) if index < len(values) else ""
                for field, index in columns.items()
            }
            if not any(selected.values()):
                continue
            question_number = _question_number(selected["question_number"])
            if question_number is None:
                rows.append({**selected, "row_number": row_number, "question_number_value": None})
                continue
            rows.append({**selected, "row_number": row_number, "question_number_value": question_number})
        return {
            "path": str(source.resolve()),
            "sha256": _sha256(source),
            "sheet": chosen.title,
            "header_row": header_row_index + 1,
            "columns": {field: index for field, index in columns.items()},
            "rows": rows,
        }
    finally:
        workbook.close()


def _validate_order_and_rows(dataset: Dict[str, Any], kind: str, issues: List[str]) -> Dict[str, Dict[int, Dict[str, Any]]]:
    rows = dataset["rows"]
    if len(rows) != 450:
        issues.append(f"{kind}: cần đúng 450 dòng dữ liệu, hiện có {len(rows)}.")
    by_exam: Dict[str, Dict[int, Dict[str, Any]]] = {}
    display_codes: Dict[str, str] = {}
    encountered: List[str] = []
    last_exam_key = None
    last_question = 0

    for row in rows:
        code = row["exam_code"]
        key = _exam_key(code)
        qnum = row["question_number_value"]
        if not code:
            issues.append(f"{kind}, dòng Excel {row['row_number']}: thiếu mã đề.")
            continue
        if not key:
            issues.append(f"{kind}, dòng Excel {row['row_number']}: mã đề không hợp lệ.")
            continue
        if key not in by_exam:
            by_exam[key] = {}
            display_codes[key] = code
            encountered.append(key)
        if qnum is None or qnum not in HSKK3_PART_BY_QUESTION:
            issues.append(f"{kind}, dòng Excel {row['row_number']}: số câu không thuộc Q1–15.")
            continue
        if qnum in by_exam[key]:
            issues.append(f"{kind}: trùng mã đề + số câu {code} / Q{qnum:02d}.")
            continue
        by_exam[key][qnum] = row

        if last_exam_key != key:
            if key in encountered[:-1]:
                issues.append(f"{kind}: mã đề {code} xuất hiện thành nhiều cụm dòng.")
            last_exam_key = key
            last_question = 0
        if qnum != last_question + 1:
            issues.append(
                f"{kind}, dòng Excel {row['row_number']}: sai thứ tự câu ở {code}; "
                f"cần Q{last_question + 1:02d}, gặp Q{qnum:02d}."
            )
        last_question = qnum

        expected_part = HSKK3_PART_BY_QUESTION[qnum]
        actual_part = _part_number(row["part"])
        if actual_part != expected_part:
            issues.append(
                f"{kind}, dòng Excel {row['row_number']}: Q{qnum:02d} phải thuộc Part {expected_part}, "
                f"giá trị header là {row['part']!r}."
            )
        expected_task_aliases = _EXPECTED_TASK_TYPES[expected_part]
        task_key = _header_key(row["task_type"])
        if not any(_header_key(alias) in task_key for alias in expected_task_aliases):
            issues.append(
                f"{kind}, dòng Excel {row['row_number']}: Q{qnum:02d} cần dạng bài "
                f"{expected_task_aliases[0]}/{expected_task_aliases[1]}, gặp {row['task_type']!r}."
            )
        skill_key = _header_key(row["skill"])
        if not any(token in skill_key for token in ("hskk3", "khau ngu", "口语", "noi")):
            issues.append(f"{kind}, dòng Excel {row['row_number']}: kỹ năng không phải khẩu ngữ HSKK3.")
        if kind == "đề thi" and qnum <= 8 and not row["content"]:
            issues.append(f"{kind}: thiếu nội dung câu Q{qnum:02d} của {code}.")
        if kind == "đáp án" and not row["content"]:
            issues.append(f"{kind}: thiếu nội dung Q{qnum:02d} của {code}.")

    if len(by_exam) != 30:
        issues.append(f"{kind}: cần đúng 30 mã đề, hiện có {len(by_exam)}.")
    expected_questions = list(range(1, 16))
    for key, questions in by_exam.items():
        display = display_codes[key]
        missing = sorted(set(expected_questions) - set(questions))
        extra = sorted(set(questions) - set(expected_questions))
        if len(questions) != 15 or missing or extra:
            issues.append(f"{kind}: {display} cần đủ 15 câu Q1–15; thiếu={missing}, thừa={extra}.")
    if encountered != sorted(encountered, key=lambda key: _exam_ordinal(display_codes[key])):
        issues.append(f"{kind}: thứ tự mã đề trong workbook không theo thứ tự 001–030.")
    ordinals = sorted(_exam_ordinal(display_codes[key]) for key in by_exam)
    if ordinals != list(range(1, 31)):
        issues.append(f"{kind}: mã đề phải có số thứ tự đủ 001–030; hiện có {ordinals}.")
    return by_exam


def _exam_ordinal(value: str) -> int:
    found = re.findall(r"\d+", _plain(value))
    return int(found[-1]) if found else 0


def hskk3_question_gender(question_number: int) -> str:
    number = int(question_number)
    if not 1 <= number <= 15:
        raise ValueError("Số câu HSKK3 phải từ 1 đến 15.")
    return "FEMALE" if number % 2 else "MALE"


def _hskk3_voice_map(engine: str, voices_by_gender: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    selected_engine = _plain(engine).casefold()
    if selected_engine == HSKK3_FISH_ENGINE.casefold():
        expected = dict(HSKK3_FISH_VOICE_BY_GENDER)
    elif selected_engine == HSKK3_GOOGLE_ENGINE.casefold():
        expected = {"FEMALE": HSKK3_FEMALE_VOICE, "MALE": HSKK3_MALE_VOICE}
    else:
        raise ValueError("HSKK3 chỉ hỗ trợ Fish Audio hoặc Google Cloud TTS; không fallback giữa engine.")
    voice_map = dict(expected)
    if voices_by_gender:
        voice_map.update({str(key).upper(): _plain(value) for key, value in voices_by_gender.items()})
    if set(voice_map) != {"FEMALE", "MALE"} or not all(voice_map.values()):
        raise ValueError("HSKK3 cần đủ reference_id giọng nam và nữ.")
    if selected_engine == HSKK3_GOOGLE_ENGINE.casefold() and voice_map != expected:
        raise ValueError("Google Cloud TTS giữ nguyên cặp giọng HSKK3 Standard-A/Standard-C đã cấu hình.")
    return voice_map


def _hskk3_answer_voice_map(engine: str, voices_by_gender: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Resolve the separately approved answer voice profile."""
    if _plain(engine).casefold() == HSKK_POLLY_ENGINE.casefold():
        expected = {"FEMALE": HSKK_POLLY_VOICE, "MALE": HSKK_POLLY_VOICE}
        selected = dict(expected)
        if voices_by_gender:
            selected.update({str(key).upper(): _plain(value) for key, value in voices_by_gender.items()})
        if selected != expected:
            raise ValueError("Audio đáp án HSKK dùng Amazon Polly Standard Zhiyu, giọng nữ, cho mọi câu.")
        return selected
    return _hskk3_voice_map(engine, voices_by_gender)


def validate_hskk3_workbooks(exam_path: str | Path, answer_path: str | Path) -> Dict[str, Any]:
    """Validate the paired HSKK3 exam and answer sheets without synthesizing audio."""
    exam = _load_workbook_rows(exam_path, "đề thi")
    answer = _load_workbook_rows(answer_path, "đáp án")
    issues: List[str] = []
    exam_index = _validate_order_and_rows(exam, "đề thi", issues)
    answer_index = _validate_order_and_rows(answer, "đáp án", issues)

    exam_keys = set(exam_index)
    answer_keys = set(answer_index)
    if exam_keys != answer_keys:
        missing_answers = sorted(exam_keys - answer_keys)
        missing_exams = sorted(answer_keys - exam_keys)
        issues.append(f"Mã đề không ghép được: thiếu đáp án={missing_answers}; thiếu đề thi={missing_exams}.")

    q1_q8_match_count = 0
    q1_q8_mismatches: List[Dict[str, Any]] = []
    for key in sorted(exam_keys & answer_keys, key=lambda item: _exam_ordinal(exam_index[item][1]["exam_code"])):
        for qnum in range(1, 9):
            exam_row = exam_index[key].get(qnum)
            answer_row = answer_index[key].get(qnum)
            if not exam_row or not answer_row:
                continue
            if _cell_key(exam_row["content"]) == _cell_key(answer_row["content"]):
                q1_q8_match_count += 1
            else:
                q1_q8_mismatches.append({
                    "exam_code": exam_row["exam_code"],
                    "question": qnum,
                    "exam_text": exam_row["content"],
                    "answer_text": answer_row["content"],
                })
    exam_blank_q9_q13 = sum(
        not row["content"]
        for questions in exam_index.values()
        for qnum, row in questions.items()
        if 9 <= qnum <= 13
    )
    if exam_blank_q9_q13 != 150:
        issues.append(
            f"Excel đề phải để trống đúng 150 ô Q9–13; hiện có {exam_blank_q9_q13}."
        )
    answer_content_count = sum(
        bool(row["content"])
        for questions in answer_index.values()
        for row in questions.values()
    )
    if answer_content_count != 450:
        issues.append(f"Excel đáp án có {answer_content_count}/450 nội dung không rỗng.")

    exams: Dict[str, Any] = {}
    for key in sorted(exam_keys & answer_keys, key=lambda item: _exam_ordinal(exam_index[item][1]["exam_code"])):
        exam_questions = exam_index[key]
        answer_questions = answer_index[key]
        code = exam_questions.get(1, {}).get("exam_code", answer_questions.get(1, {}).get("exam_code", key))
        number = _exam_ordinal(code)
        items = []
        for qnum in range(1, 16):
            exam_row = exam_questions.get(qnum, {})
            answer_row = answer_questions.get(qnum, {})
            items.append({
                "question_number": qnum,
                "part": HSKK3_PART_BY_QUESTION[qnum],
                "task_type": exam_row.get("task_type", ""),
                "exam_text": exam_row.get("content", ""),
                "answer_text": answer_row.get("content", ""),
            })
        exams[code] = {
            "exam_number": number,
            "output_stem": f"hskk3-30-{number:03d}",
            "questions": items,
        }

    return {
        "status": "PASS" if not issues else "FAIL",
        "level": "HSKK3",
        "exam_source": {key: value for key, value in exam.items() if key != "rows"},
        "answer_source": {key: value for key, value in answer.items() if key != "rows"},
        "exam_count": len(exam_index),
        "exam_rows": len(exam["rows"]),
        "answer_rows": len(answer["rows"]),
        "questions_per_exam": {key: len(value) for key, value in exam_index.items()},
        "q1_q8_match_count": q1_q8_match_count,
        "q1_q8_mismatches": q1_q8_mismatches,
        "q1_q8_text_match_required": False,
        "q1_q8_mismatch_policy": (
            "Allowed: question audio uses exam workbook text; answer audio uses answer workbook text."
        ),
        "exam_part2_blank_cells": exam_blank_q9_q13,
        "exam_part2_non_empty_cells": 150 - exam_blank_q9_q13,
        "answer_non_empty_content_count": answer_content_count,
        "part_counts": {1: 8, 2: 5, 3: 2},
        "exams": exams,
        "issues": issues,
        "tts_calls": 0,
        "production_batch_approved": False,
        "fixed_assets_reviewed": False,
        "read_part3_questions": False,
    }


def parse_hskk3_exam(exam_path: str | Path, answer_path: str | Path,
                     exam_code: Optional[str] = None) -> Dict[str, Any]:
    """Return validated paired source data for one exam; never calls TTS."""
    report = validate_hskk3_workbooks(exam_path, answer_path)
    if report["status"] != "PASS":
        return report
    if exam_code is None:
        selected = next(iter(report["exams"]))
    else:
        key = _exam_key(exam_code)
        selected = next((code for code in report["exams"] if _exam_key(code) == key), None)
        if selected is None:
            report["status"] = "FAIL"
            report["issues"].append(f"Không tìm thấy mã đề {exam_code!r} trong cặp Excel.")
            return report
    report["selected_exam"] = selected
    report["selected_exam_data"] = report["exams"][selected]
    return report


def inspect_hskk3_asset_archive(zip_path: str | Path, source_audio_path: Optional[str | Path] = None) -> Dict[str, Any]:
    """Inspect ZIP inventory and expose manifest/README text without extracting it."""
    source = Path(zip_path)
    if not source.is_file():
        raise FileNotFoundError(f"Không tìm thấy ZIP fixed assets HSKK3: {source}")
    with zipfile.ZipFile(source, "r") as archive:
        damaged = archive.testzip()
        if damaged:
            raise ValueError(f"ZIP lỗi CRC tại {damaged}.")
        files = [item for item in archive.infolist() if not item.is_dir()]
        names = [item.filename for item in files]
        audio_names = [name for name in names if Path(name).suffix.casefold() in {".m4a", ".mp3", ".wav", ".aac"}]
        readmes = [name for name in names if Path(name).name.casefold().startswith("readme")]
        manifests = [name for name in names if "manifest" in Path(name).name.casefold()]
        documents: Dict[str, str] = {}
        for name in readmes + manifests:
            try:
                documents[name] = archive.read(name).decode("utf-8-sig")
            except UnicodeDecodeError:
                documents[name] = archive.read(name).decode("utf-8", errors="replace")
        review_names = [name for name in audio_names if "review" in Path(name).stem.casefold()]
        manifest = None
        for name in manifests:
            try:
                candidate = json.loads(documents[name])
            except Exception:
                continue
            if isinstance(candidate, dict) and isinstance(candidate.get("assets"), list):
                manifest = candidate
                break
        manifest_entries = {Path(item.get("file", "")).name: item for item in (manifest or {}).get("assets", [])}
        asset_hash_checks = []
        asset_duration_checks = []
        for name in audio_names:
            entry = manifest_entries.get(Path(name).name)
            if not entry:
                asset_hash_checks.append({"file": name, "ok": False, "reason": "missing manifest entry"})
                continue
            actual_hash = hashlib.sha256(archive.read(name)).hexdigest()
            asset_hash_checks.append({
                "file": name,
                "expected": entry.get("sha256"),
                "actual": actual_hash,
                "ok": actual_hash == entry.get("sha256"),
            })
            try:
                start = float(entry["start"])
                end = float(entry["end"])
                encoded = float(entry["encoded_duration"])
                asset_duration_checks.append({
                    "file": name,
                    "cut_duration_seconds": round(end - start, 6),
                    "encoded_duration_seconds": encoded,
                    "ok": abs((end - start) - encoded) <= 0.002,
                })
            except Exception:
                asset_duration_checks.append({"file": name, "ok": False, "reason": "invalid time range"})
        sample_hash = None
        sample_hash_matches = None
        if source_audio_path is not None:
            sample_path = Path(source_audio_path)
            if not sample_path.is_file():
                raise FileNotFoundError(f"Không tìm thấy MP3 mẫu HSKK3: {sample_path}")
            sample_hash = _sha256(sample_path)
            sample_hash_matches = sample_hash == (manifest or {}).get("source_sha256")
        return {
            "path": str(source.resolve()),
            "sha256": _sha256(source),
            "zip_test": "PASS",
            "files": names,
            "audio_count": len(audio_names),
            "audio_files": audio_names,
            "readme_files": readmes,
            "manifest_files": manifests,
            "documents": documents,
            "manifest": manifest,
            "manifest_status": (manifest or {}).get("status"),
            "review_audio_files": review_names,
            "asset_hash_checks": asset_hash_checks,
            "asset_hashes_ok": bool(asset_hash_checks) and all(item["ok"] for item in asset_hash_checks),
            "asset_duration_checks": asset_duration_checks,
            "asset_durations_ok": bool(asset_duration_checks) and all(item["ok"] for item in asset_duration_checks),
            "source_audio_path": str(Path(source_audio_path).resolve()) if source_audio_path is not None else None,
            "source_audio_sha256": sample_hash,
            "source_audio_hash_matches_manifest": sample_hash_matches,
            "expected_audio_count": 19,
            "inventory_ok": len(audio_names) == 19 and len(manifest_entries) == 19 and bool(readmes) and bool(manifests),
            "required_filenames_ok": {Path(name).name for name in audio_names} == HSKK3_REQUIRED_ASSET_FILES,
            "review_asset_content_verified": False,
            "production_batch_approved": False,
        }


def inspect_hskk3_reference_documents(pdf_path: str | Path, transcript_path: str | Path) -> Dict[str, Any]:
    """Extract sample-paper and transcript text for review-only boundary checks."""
    pdf_file = Path(pdf_path)
    transcript_file = Path(transcript_path)
    if not pdf_file.is_file():
        raise FileNotFoundError(f"Không tìm thấy PDF mẫu: {pdf_file}")
    if not transcript_file.is_file():
        raise FileNotFoundError(f"Không tìm thấy transcript DOCX: {transcript_file}")
    try:
        from PyPDF2 import PdfReader
    except ImportError:
        from pypdf import PdfReader

    pdf_reader = PdfReader(str(pdf_file))
    pdf_pages = [page.extract_text() or "" for page in pdf_reader.pages]
    with zipfile.ZipFile(transcript_file) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    word_namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    transcript_paragraphs = []
    for paragraph in root.findall(".//w:p", word_namespace):
        value = "".join(node.text or "" for node in paragraph.findall(".//w:t", word_namespace)).strip()
        if value:
            transcript_paragraphs.append(value)
    transcript_text = "\n".join(transcript_paragraphs)
    pdf_text = "\n".join(pdf_pages)
    return {
        "pdf_path": str(pdf_file.resolve()),
        "pdf_sha256": _sha256(pdf_file),
        "pdf_sha256_matches_reviewed": _sha256(pdf_file) == HSKK3_REVIEWED_SAMPLE_PDF_SHA256,
        "pdf_pages": len(pdf_pages),
        "pdf_text": pdf_text,
        "transcript_path": str(transcript_file.resolve()),
        "transcript_sha256": _sha256(transcript_file),
        "transcript_sha256_matches_reviewed": _sha256(transcript_file) == HSKK3_REVIEWED_TRANSCRIPT_SHA256,
        "transcript_text": transcript_text,
        "part3_question_texts_on_paper": [
            "请介绍一下你的一位家人。",
            "你喜欢做什么样的工作？为什么？",
        ],
        "part3_questions_read_in_sample_audio": False,
        "part3_audio_evidence": (
            "Local ASR on the two full transition windows and the two REVIEW clips contains only "
            "the question-number transition and three-minute preparation instructions."
        ),
    }


def hskk3_exam_output_name(exam_number: int) -> str:
    if not 1 <= int(exam_number) <= 30:
        raise ValueError("HSKK3 exam number must be between 1 and 30.")
    return f"hskk3-30-{int(exam_number):03d}.m4a"


def hskk3_answer_output_names(exam_number: int) -> Dict[str, Any]:
    if not 1 <= int(exam_number) <= 30:
        raise ValueError("HSKK3 exam number must be between 1 and 30.")
    stem = f"hskk3-30-{int(exam_number):03d}"
    return {
        "combined": f"{stem}-answer.m4a",
        "questions": [f"{stem}-q{question:02d}-answer.m4a" for question in range(1, 16)],
    }


def _speech_edges_ms(segment: AudioSegment) -> Tuple[int, int]:
    spans = detect_nonsilent(segment, min_silence_len=15, silence_thresh=-45.0, seek_step=5)
    if not spans:
        return len(segment), 0
    return int(spans[0][0]), int(len(segment) - spans[-1][1])


def _load_manifest_pcm_segments(source_audio_path: str | Path, asset_report: Dict[str, Any]) -> Dict[str, AudioSegment]:
    source_path = Path(source_audio_path)
    if (not asset_report.get("inventory_ok") or not asset_report.get("required_filenames_ok")
            or not asset_report.get("asset_hashes_ok") or not asset_report.get("asset_durations_ok")):
        raise ValueError("ZIP HSKK3 phải có đúng manifest, README, 19 audio và hash/range hợp lệ.")
    if not asset_report.get("source_audio_hash_matches_manifest"):
        raise ValueError("MP3 mẫu không khớp source_sha256 trong manifest HSKK3.")
    if not asset_report.get("source_audio_sha256") == HSKK3_REVIEWED_SOURCE_SHA256:
        raise ValueError("MP3 mẫu đã đổi so với nguồn đã audit ranh giới HSKK3.")
    if not asset_report.get("sha256") == HSKK3_REVIEWED_ASSET_ZIP_SHA256:
        raise ValueError("ZIP fixed assets đã đổi so với bộ REVIEW đã audit.")
    manifest = asset_report.get("manifest") or {}
    if manifest.get("source_sha256") != HSKK3_REVIEWED_SOURCE_SHA256:
        raise ValueError("Manifest không trỏ tới đúng MP3 HSKK3 đã audit.")
    if manifest.get("status") != "PROVISIONAL_AUDIT_ONLY_NOT_APPROVED_FOR_BATCH":
        raise ValueError(f"Trạng thái fixed assets không mong đợi: {manifest.get('status')!r}.")

    ffmpeg = _resolve_hskk_ffmpeg()
    decoded = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostats", "-i", str(source_path), "-f", "s16le",
         "-acodec", "pcm_s16le", "-ac", "1", "-ar", "48000", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if decoded.returncode or not decoded.stdout:
        raise RuntimeError("Không decode được MP3 mẫu sang PCM để cắt fixed assets.")
    source = AudioSegment(data=decoded.stdout, sample_width=2, frame_rate=48000, channels=1)
    segments: Dict[str, AudioSegment] = {}
    for item in manifest["assets"]:
        filename = Path(item["file"]).name
        start_ms = round(float(item["start"]) * 1000)
        end_ms = round(float(item["end"]) * 1000)
        if start_ms < 0 or end_ms <= start_ms or end_ms > len(source):
            raise ValueError(f"Manifest time range bất hợp lệ: {filename} {start_ms}–{end_ms}ms.")
        segment = source[start_ms:end_ms].set_frame_rate(48000).set_channels(1).set_sample_width(2)
        if abs(len(segment) - round(float(item["encoded_duration"]) * 1000)) > 3:
            raise ValueError(f"Thời lượng PCM từ MP3 không khớp manifest: {filename}.")
        segments[filename] = segment

    if set(HSKK3_REVIEWED_REVIEW_ASSETS) - set(segments):
        raise ValueError("Thiếu một trong hai asset REVIEW bắt buộc.")
    return segments


def build_hskk3_exam(
    validation_report: Dict[str, Any],
    asset_zip_path: str | Path,
    source_audio_path: str | Path,
    output_root: str | Path,
    *,
    engine: str,
    voice: str = HSKK3_FEMALE_VOICE,
    voices_by_gender: Optional[Dict[str, str]] = None,
    speed: float = HSKK3_QUESTION_SPEED,
    bitrate_kbps: int = 96,
    tts_provider,
    cache_dir: Optional[str | Path] = None,
    read_part3_questions: Optional[bool] = False,
    exam_number: int = 1,
    progress_callback=None,
) -> Dict[str, Any]:
    """Build one review-only HSKK3 exam from the verified source cuts and PCM TTS."""
    if validation_report.get("status") != "PASS":
        raise ValueError("Không build HSKK3 khi validation hai Excel chưa PASS.")
    voice_map = _hskk3_voice_map(engine, voices_by_gender)
    if int(exam_number) != 1:
        raise ValueError("Giai đoạn hiện tại chỉ cho xuất golden HSKK3-30-001.")
    if not 0.5 <= float(speed) <= 2.0:
        raise ValueError("Tốc độ đọc HSKK3 phải trong khoảng 0.50x–2.00x.")
    if read_part3_questions is not False:
        raise ValueError("MP3 mẫu đã xác nhận Q14–15 không được đọc thành tiếng; đặt read_part3_questions=False.")
    selected = next((item for item in validation_report["exams"].values() if item["exam_number"] == 1), None)
    if not selected or len(selected.get("questions", [])) != 15:
        raise ValueError("Không tìm thấy đủ 15 câu cho HSKK3-30-001.")
    if any(item.get("exam_text") for item in selected["questions"][8:13]):
        raise ValueError("Q9–13 Excel đề phải để trống; không được TTS mô tả tranh hoặc đáp án.")

    asset_report = inspect_hskk3_asset_archive(asset_zip_path, source_audio_path)
    pcm_assets = _load_manifest_pcm_segments(source_audio_path, asset_report)
    output_dir = Path(output_root) / "exam"
    output_path = output_dir / hskk3_exam_output_name(1)
    output_dir.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        raise FileExistsError(f"Không ghi đè golden đang có: {output_path}")

    cache_path = Path(cache_dir) if cache_dir else BASE_DIR / "AppData" / "hskk30_audio_cache" / "pcm" / HSKK3_AUDIO_PROFILE["cache_profile"]
    counters = {"cache_reused": 0, "cache_new": 0, "unique_tts_requests": 0}
    question_audio_raw: Dict[int, AudioSegment] = {}
    question_cache_info: Dict[int, Dict[str, Any]] = {}
    question_gender_by_number = {
        int(item["question_number"]): hskk3_question_gender(int(item["question_number"]))
        for item in selected["questions"][:8]
    }
    for item in selected["questions"][:8]:
        number = int(item["question_number"])
        gender = question_gender_by_number[number]
        selected_voice = voice_map[gender]
        segment, reused, cache_file = _synthesize_pcm_segment(
            item["exam_text"], engine=engine, voice=selected_voice, speed=float(speed),
            cache_dir=cache_path, tts_provider=tts_provider,
        )
        question_audio_raw[number] = segment
        question_cache_info[number] = {
            "cache_reused": reused,
            "cache_file": cache_file,
            "voice": selected_voice,
            "gender": gender,
        }
        if reused:
            counters["cache_reused"] += 1
        else:
            counters["cache_new"] += 1
            counters["unique_tts_requests"] += 1
        if progress_callback:
            request_label = "cache" if reused else f"{engine} + PCM cache"
            progress_callback(
                f"Exam Q{number:02d}/08 · {gender} · {selected_voice}: "
                f"{request_label}"
            )

    reference_loudness = _measure_fixed_voice_reference(pcm_assets)
    question_audio: Dict[int, AudioSegment] = {}
    exam_gain_report: Dict[str, Any] = {}
    for gender in ("FEMALE", "MALE"):
        question_numbers = [number for number in range(1, 9) if question_gender_by_number[number] == gender]
        raw_segments = [question_audio_raw[number] for number in question_numbers]
        adjusted, calibration = _calibrate_tts_gender_segments(
            raw_segments,
            gender=gender,
            reference_lufs=reference_loudness["median_lufs"],
            configured_gain_db=HSKK3_AUDIO_PROFILE["exam_tts_gain_db_by_gender"].get(gender),
        )
        calibration["question_numbers"] = question_numbers
        calibration["voice_id"] = voice_map[gender]
        exam_gain_report[gender] = calibration
        for number, segment, before, after in zip(
            question_numbers,
            adjusted,
            calibration["measurements_before"],
            calibration["measurements_after"],
        ):
            question_audio[number] = segment
            question_cache_info[number]["gain_db"] = calibration["applied_gain_db"]
            question_cache_info[number]["loudness_before"] = before
            question_cache_info[number]["loudness_after"] = after

    pieces: List[AudioSegment] = []
    timeline: List[Dict[str, Any]] = []
    cursor_ms = 0
    last_segment: Optional[AudioSegment] = None
    warnings: List[str] = []

    def append_segment(name: str, segment: AudioSegment, kind: str, **details: Any) -> None:
        nonlocal cursor_ms, last_segment
        segment = _as_hskk_pcm(segment)
        start_ms = cursor_ms
        pieces.append(segment)
        cursor_ms += len(segment)
        timeline.append({
            "kind": kind,
            "name": name,
            "start_ms": start_ms,
            "end_ms": cursor_ms,
            "duration_ms": len(segment),
            **details,
        })
        last_segment = segment

    def append_target_gap(next_segment: AudioSegment, target_ms: int, label: str) -> None:
        nonlocal cursor_ms
        next_segment = _as_hskk_pcm(next_segment)
        trailing_ms = _speech_edges_ms(last_segment)[1] if last_segment is not None else 0
        leading_ms = _speech_edges_ms(next_segment)[0]
        natural_ms = trailing_ms + leading_ms
        inserted_ms = max(0, int(target_ms) - natural_ms)
        actual_ms = natural_ms + inserted_ms
        if actual_ms > int(target_ms):
            warnings.append(f"{label}: silence tự nhiên {actual_ms}ms vượt mục tiêu {target_ms}ms; giữ nguyên, không trim asset.")
        if inserted_ms:
            start_ms = cursor_ms
            silence = AudioSegment.silent(duration=inserted_ms, frame_rate=48000).set_channels(1).set_sample_width(2)
            pieces.append(silence)
            cursor_ms += inserted_ms
            timeline.append({
                "kind": "silence_gap",
                "name": label,
                "start_ms": start_ms,
                "end_ms": cursor_ms,
                "duration_ms": inserted_ms,
                "target_active_to_active_ms": int(target_ms),
                "natural_tail_ms": trailing_ms,
                "natural_head_ms": leading_ms,
                "actual_active_to_active_ms": actual_ms,
            })
        else:
            timeline.append({
                "kind": "silence_gap",
                "name": label,
                "start_ms": cursor_ms,
                "end_ms": cursor_ms,
                "duration_ms": 0,
                "target_active_to_active_ms": int(target_ms),
                "natural_tail_ms": trailing_ms,
                "natural_head_ms": leading_ms,
                "actual_active_to_active_ms": actual_ms,
            })

    def add_fixed(filename: str) -> None:
        if filename not in pcm_assets:
            raise ValueError(f"Thiếu fixed asset trong manifest: {filename}")
        manifest_item = next(
            item for item in asset_report["manifest"]["assets"]
            if Path(item["file"]).name == filename
        )
        append_segment(
            filename,
            pcm_assets[filename],
            "fixed_asset_pcm_from_source_mp3",
            source_cut={"start": manifest_item["start"], "end": manifest_item["end"]},
        )

    def append_natural_gap(next_segment: AudioSegment, label: str) -> None:
        next_segment = _as_hskk_pcm(next_segment)
        trailing_ms = _speech_edges_ms(last_segment)[1] if last_segment is not None else 0
        leading_ms = _speech_edges_ms(next_segment)[0]
        timeline.append({
            "kind": "natural_gap",
            "name": label,
            "start_ms": cursor_ms,
            "end_ms": cursor_ms,
            "duration_ms": 0,
            "inserted_silence_ms": 0,
            "natural_tail_ms": trailing_ms,
            "natural_head_ms": leading_ms,
            "actual_active_to_active_ms": trailing_ms + leading_ms,
            "target_active_to_active_ms": None,
        })

    def add_question(number: int) -> None:
        details = question_cache_info[number]
        append_segment(
            f"Q{number:02d} stimulus TTS", question_audio[number], "tts_question",
            question_number=number,
            gender=details["gender"],
            voice=details["voice"],
            gain_db=details["gain_db"],
            loudness_before=details["loudness_before"],
            loudness_after=details["loudness_after"],
            cache_reused=details["cache_reused"],
            cache_file=details["cache_file"],
            source_text=selected["questions"][number - 1]["exam_text"],
            speed=float(speed),
            engine=engine,
            cache_profile=HSKK3_AUDIO_PROFILE["cache_profile"],
        )

    def pace_question(number: int, next_filename: str, repeat_ms: int) -> None:
        beep = pcm_assets["hskk3_repeat_beep.m4a"]
        append_target_gap(beep, HSKK3_AUDIO_PROFILE["speech_to_beep_ms"], f"Q{number:02d}: speech end to original beep")
        add_fixed("hskk3_repeat_beep.m4a")
        append_target_gap(pcm_assets[next_filename], repeat_ms, f"Q{number:02d}: repeat time to next cue")

    add_fixed("hskk3_intro_part1_q1.m4a")
    if progress_callback:
        progress_callback("Đã nạp intro, ba câu xác nhận thí sinh và hướng dẫn Part 1.")
    append_natural_gap(question_audio[1], "Q01 number to stimulus")
    add_question(1)
    pace_question(1, "hskk3_q2_number.m4a", HSKK3_AUDIO_PROFILE["repeat_pause_ms"])

    for number in range(2, 9):
        number_asset = f"hskk3_q{number}_number.m4a"
        add_fixed(number_asset)
        append_natural_gap(question_audio[number], f"Q{number:02d} number to stimulus")
        add_question(number)
        next_asset = f"hskk3_q{number + 1}_number.m4a" if number < 8 else "hskk3_part2_q9_start.m4a"
        pause_ms = HSKK3_AUDIO_PROFILE["repeat_pause_ms"] if number < 8 else HSKK3_AUDIO_PROFILE["repeat_pause_q8_ms"]
        pace_question(number, next_asset, pause_ms)

    # The Q1 number is spoken inside the intro asset, so its number-to-stimulus
    # spacing is measured from that asset's final speech edge, not reinserted.
    part2_blocks = [
        "hskk3_part2_q9_start.m4a",
        "hskk3_q9_end_q10_start.m4a",
        "hskk3_q10_end_q11_start.m4a",
        "hskk3_q11_end_q12_start.m4a",
        "hskk3_q12_end_q13_start.m4a",
        "hskk3_q13_end_q14_prepare_REVIEW.m4a",
    ]
    add_fixed(part2_blocks[0])
    for index, filename in enumerate(part2_blocks[1:], start=1):
        append_target_gap(pcm_assets[filename], HSKK3_AUDIO_PROFILE["part2_answer_pause_ms"], f"Part 2 answer window {index}/5")
        add_fixed(filename)

    append_target_gap(pcm_assets["hskk3_q14_answer_start.m4a"], HSKK3_AUDIO_PROFILE["part3_q14_prepare_ms"], "Q14 preparation")
    add_fixed("hskk3_q14_answer_start.m4a")
    append_target_gap(pcm_assets["hskk3_q14_end_q15_prepare_REVIEW.m4a"], HSKK3_AUDIO_PROFILE["part3_q14_answer_ms"], "Q14 answer window")
    add_fixed("hskk3_q14_end_q15_prepare_REVIEW.m4a")
    append_target_gap(pcm_assets["hskk3_q15_answer_start.m4a"], HSKK3_AUDIO_PROFILE["part3_q15_prepare_ms"], "Q15 preparation")
    add_fixed("hskk3_q15_answer_start.m4a")
    append_target_gap(pcm_assets["hskk3_q15_end_outro.m4a"], HSKK3_AUDIO_PROFILE["part3_q15_answer_ms"], "Q15 answer window")
    add_fixed("hskk3_q15_end_outro.m4a")

    combined_audio = sum(pieces, AudioSegment.silent(duration=0, frame_rate=48000).set_channels(1).set_sample_width(2))
    fixed_order = [
        item["name"] for item in timeline
        if item["kind"] == "fixed_asset_pcm_from_source_mp3"
    ]
    expected_fixed_order = [
        "hskk3_intro_part1_q1.m4a",
        "hskk3_repeat_beep.m4a",
        "hskk3_q2_number.m4a", "hskk3_repeat_beep.m4a",
        "hskk3_q3_number.m4a", "hskk3_repeat_beep.m4a",
        "hskk3_q4_number.m4a", "hskk3_repeat_beep.m4a",
        "hskk3_q5_number.m4a", "hskk3_repeat_beep.m4a",
        "hskk3_q6_number.m4a", "hskk3_repeat_beep.m4a",
        "hskk3_q7_number.m4a", "hskk3_repeat_beep.m4a",
        "hskk3_q8_number.m4a", "hskk3_repeat_beep.m4a",
        "hskk3_part2_q9_start.m4a",
        "hskk3_q9_end_q10_start.m4a",
        "hskk3_q10_end_q11_start.m4a",
        "hskk3_q11_end_q12_start.m4a",
        "hskk3_q12_end_q13_start.m4a",
        "hskk3_q13_end_q14_prepare_REVIEW.m4a",
        "hskk3_q14_answer_start.m4a",
        "hskk3_q14_end_q15_prepare_REVIEW.m4a",
        "hskk3_q15_answer_start.m4a",
        "hskk3_q15_end_outro.m4a",
    ]
    tts_items = [item for item in timeline if item["kind"] == "tts_question"]
    gap_items = [item for item in timeline if item["kind"] == "silence_gap"]
    natural_gaps = [item for item in timeline if item["kind"] == "natural_gap"]
    qa_checks = {
        "fixed_asset_order_ok": fixed_order == expected_fixed_order,
        "fixed_asset_inventory_count": asset_report["audio_count"],
        "fixed_asset_occurrences": len(fixed_order),
        "candidate_check_intro_count": 3,
        "candidate_check_intro_asr": HSKK3_INTRO_ASR_TEXT,
        "spoken_exam_questions_q1_q8": len(tts_items),
        "original_beeps": fixed_order.count("hskk3_repeat_beep.m4a"),
        "beep_count": fixed_order.count("hskk3_repeat_beep.m4a"),
        "question_gender_sequence_ok": all(
            question_cache_info[number]["gender"] == hskk3_question_gender(number)
            and question_cache_info[number]["voice"] == voice_map[hskk3_question_gender(number)]
            for number in range(1, 9)
        ),
        "polly_tts_segments": 0,
        "speech_to_beep_gaps": sum(item["name"].endswith("speech end to original beep") for item in gap_items),
        "repeat_intervals_q1_q8": sum(item["name"].endswith("repeat time to next cue") for item in gap_items),
        "question_number_to_content_gaps": sum(item["name"].endswith("number to stimulus") for item in natural_gaps),
        "part2_response_windows": sum(item["name"].startswith("Part 2 answer window") for item in gap_items),
        "part3_prepare_windows": sum("preparation" in item["name"].casefold() for item in gap_items),
        "part3_response_windows": sum(
            item["name"] in {"Q14 answer window", "Q15 answer window"}
            for item in gap_items
        ),
        "intro_count": fixed_order.count("hskk3_intro_part1_q1.m4a"),
        "outro_count": fixed_order.count("hskk3_q15_end_outro.m4a"),
        "spoken_q9_q15": sum(int(item.get("question_number", 0)) >= 9 for item in tts_items),
        "read_part3_questions": False,
    }
    if (
        not qa_checks["fixed_asset_order_ok"]
        or qa_checks["fixed_asset_inventory_count"] != 19
        or not qa_checks["question_gender_sequence_ok"]
        or qa_checks["spoken_exam_questions_q1_q8"] != 8
        or qa_checks["original_beeps"] != 8
        or qa_checks["speech_to_beep_gaps"] != 8
        or qa_checks["repeat_intervals_q1_q8"] != 8
        or qa_checks["question_number_to_content_gaps"] != 8
        or qa_checks["part2_response_windows"] != 5
        or qa_checks["part3_prepare_windows"] != 2
        or qa_checks["part3_response_windows"] != 2
        or qa_checks["intro_count"] != 1
        or qa_checks["outro_count"] != 1
        or qa_checks["spoken_q9_q15"] != 0
    ):
        raise RuntimeError(f"Golden timeline QA không PASS: {qa_checks}")
    output_metadata = _export_hskk_m4a(combined_audio, output_path, bitrate_kbps)
    join_quality = _audit_audio_joins(
        output_path, timeline, output_metadata["encoder_edge_guard_ms"]
    )
    if join_quality["clipping_detected"] or not join_quality["join_discontinuities_pass"]:
        raise RuntimeError(f"Final M4A clipping/join QA failed: {join_quality}")
    return {
        "status": "GOLDEN_EXPERIMENTAL",
        "exam": "HSKK3-01",
        "exam_number": 1,
        "output_file": str(output_path),
        "output_metadata": output_metadata,
        "timeline": timeline,
        "qa_checks": qa_checks,
        "join_quality": join_quality,
        "duration_ms": len(combined_audio),
        "source_excel_sha256": validation_report["exam_source"]["sha256"],
        "answer_excel_sha256": validation_report["answer_source"]["sha256"],
        "source_audio_sha256": asset_report["source_audio_sha256"],
        "asset_zip_sha256": asset_report["sha256"],
        "asset_review_asr": HSKK3_REVIEWED_REVIEW_ASSETS,
        "asset_review_method": HSKK3_REVIEW_METHOD,
        "fixed_asset_boundary_status": "ASR_ONLY_USER_LISTEN_REQUIRED",
        "production_gate_reason": (
            "The two REVIEW clips contain no recognized sample question, but all cut boundaries still require "
            "user listening approval before any production batch."
        ),
        "fixed_asset_review_sources": asset_report["documents"],
        "fixed_asset_manifest_status": asset_report["manifest_status"],
        "fixed_asset_hashes_ok": asset_report["asset_hashes_ok"],
        "fixed_asset_durations_ok": asset_report["asset_durations_ok"],
        "question_voice_mapping": [
            {
                "question_number": number,
                "gender": question_cache_info[number]["gender"],
                "voice_id": question_cache_info[number]["voice"],
                "gain_db": question_cache_info[number]["gain_db"],
                "loudness_before": question_cache_info[number]["loudness_before"],
                "loudness_after": question_cache_info[number]["loudness_after"],
            }
            for number in range(1, 9)
        ],
        "fixed_voice_reference_loudness": reference_loudness,
        "voice_gain_calibration": exam_gain_report,
        "part3_questions_read": False,
        "read_part3_questions": read_part3_questions,
        "engine": engine,
        "voice": voice_map["FEMALE"],
        "voices_by_gender": voice_map,
        "speed": float(speed),
        "bitrate_kbps": int(bitrate_kbps),
        "sample_rate_hz": 48000,
        "channels": 1,
        "tts_cache_profile": HSKK3_AUDIO_PROFILE["cache_profile"],
        "cache_new_segments": counters["cache_new"],
        "cache_reused_segments": counters["cache_reused"],
        "unique_tts_requests": counters["unique_tts_requests"],
        "fixed_asset_input": "Decoded from exact MP3 source cuts; ZIP 32 kbps AAC not used as PCM cache.",
        "added_common_hsk_music": False,
        "production_batch_approved": False,
        "warnings": warnings,
    }


def _pcm_cache_key(text: str, *, engine: str, voice: str, speed: float) -> str:
    selected_engine = _plain(engine).casefold()
    if selected_engine == HSKK_POLLY_ENGINE.casefold():
        cache_profile = HSKK3_POLLY_ANSWER_CACHE_PROFILE
    elif selected_engine == HSKK3_GOOGLE_ENGINE.casefold():
        cache_profile = "hskk3_google_linear16_48k_v2"
    else:
        cache_profile = HSKK3_AUDIO_PROFILE["cache_profile"]
    key_data = "\n".join((
        cache_profile,
        "source_format=LINEAR16;sample_rate_hz=48000;channels=1",
        _plain(engine).casefold(),
        _plain(voice),
        f"{float(speed):.3f}",
        _cell_key(text),
    ))
    return hashlib.sha256(key_data.encode("utf-8")).hexdigest()


def _as_hskk_pcm(segment: AudioSegment) -> AudioSegment:
    if not isinstance(segment, AudioSegment):
        raise TypeError("HSKK3 TTS provider phải trả về AudioSegment PCM.")
    return segment.set_frame_rate(48000).set_channels(1).set_sample_width(2)


def _linear16_wav_to_audiosegment(wav_data: bytes) -> AudioSegment:
    with wave.open(io.BytesIO(wav_data), "rb") as source:
        channels = source.getnchannels()
        sample_width = source.getsampwidth()
        sample_rate = source.getframerate()
        pcm = source.readframes(source.getnframes())
    if sample_width != 2:
        raise ValueError(f"HSKK3 LINEAR16 WAV cần 16-bit PCM; nhận được {sample_width * 8}-bit.")
    return AudioSegment(data=pcm, sample_width=sample_width, frame_rate=sample_rate, channels=channels)


def _resolve_hskk_ffmpeg() -> str:
    candidates = [
        shutil.which("ffmpeg"),
        str(getattr(AudioSegment, "converter", "") or ""),
        str(BASE_DIR / "ffmpeg_bin" / "bin" / "ffmpeg"),
        str(BASE_DIR / "ffmpeg_bin" / "bin" / "ffmpeg.exe"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise RuntimeError("Không tìm thấy ffmpeg để xử lý HSKK3.")


def _configure_hskk_ffmpeg() -> str:
    ffmpeg = _resolve_hskk_ffmpeg()
    AudioSegment.converter = ffmpeg
    AudioSegment.ffmpeg = ffmpeg
    return ffmpeg


def _synthesize_pcm_segment(
    text: str,
    *,
    engine: str,
    voice: str,
    speed: float,
    cache_dir: Path,
    tts_provider,
) -> Tuple[AudioSegment, bool, str]:
    normalized_text = _plain(text)
    if not normalized_text:
        return AudioSegment.silent(duration=0, frame_rate=48000).set_channels(1), True, ""
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = _pcm_cache_key(normalized_text, engine=engine, voice=voice, speed=speed)
    wav_path = cache_dir / f"{key}.wav"
    if wav_path.is_file() and wav_path.stat().st_size:
        return _as_hskk_pcm(_linear16_wav_to_audiosegment(wav_path.read_bytes())), True, str(wav_path)
    segment = tts_provider(
        normalized_text,
        engine=engine,
        voice=voice,
        speed=float(speed),
        sample_rate_hz=48000,
        sample_format="LINEAR16",
    )
    segment = _as_hskk_pcm(segment)
    temp_wav = wav_path.with_suffix(".tmp.wav")
    try:
        segment.export(temp_wav, format="wav")
        os.replace(temp_wav, wav_path)
    finally:
        temp_wav.unlink(missing_ok=True)
    return segment, False, str(wav_path)


def _ffprobe_audio(path: Path) -> Dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries",
             "stream=codec_name,profile,bit_rate,sample_rate,channels,duration", "-of", "json", str(path)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False,
        )
        if result.returncode:
            raise RuntimeError(f"ffprobe lỗi: {result.stderr.strip()}")
        payload = json.loads(result.stdout or "{}")
        streams = payload.get("streams") or []
        if not streams:
            raise RuntimeError("M4A xuất ra không có audio stream.")
        stream = streams[0]
        return {
            "codec": stream.get("codec_name"),
            "profile": stream.get("profile"),
            "bitrate_bps": int(stream["bit_rate"]) if str(stream.get("bit_rate", "")).isdigit() else None,
            "sample_rate_hz": int(stream.get("sample_rate", 0) or 0),
            "channels": int(stream.get("channels", 0) or 0),
            "duration_seconds": float(stream.get("duration", 0) or 0),
        }

    # macOS ships afinfo but not ffprobe. Pair its packet-level metadata with
    # FFmpeg's stream description; this keeps the standalone app verifiable.
    afinfo = shutil.which("afinfo")
    ffmpeg = _resolve_hskk_ffmpeg()
    ff_result = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path), "-f", "null", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False,
    )
    ff_text = ff_result.stderr or ""
    stream_match = re.search(
        r"Audio:\s*([a-z0-9_]+)\s*\(([^)]+)\).*?(\d+)\s*Hz,\s*([^,]+),.*?(\d+)\s*kb/s",
        ff_text, flags=re.IGNORECASE,
    )
    if not stream_match:
        raise RuntimeError(f"Không đọc được audio stream bằng FFmpeg: {ff_text[-500:]}")
    codec, profile, sample_rate, channel_text, stream_bitrate = stream_match.groups()
    duration_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", ff_text)
    duration = (
        int(duration_match.group(1)) * 3600
        + int(duration_match.group(2)) * 60
        + float(duration_match.group(3))
    ) if duration_match else 0.0
    bitrate_bps = int(stream_bitrate) * 1000
    if afinfo:
        info = subprocess.run(
            [afinfo, str(path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, check=False,
        ).stdout
        exact_bitrate = re.search(r"^bit rate:\s*(\d+)\s*bits per second", info, re.I | re.M)
        exact_duration = re.search(r"^estimated duration:\s*([\d.]+)\s*sec", info, re.I | re.M)
        if exact_bitrate:
            bitrate_bps = int(exact_bitrate.group(1))
        if exact_duration:
            duration = float(exact_duration.group(1))
    channels_match = re.search(r"(\d+)\s*ch", channel_text, re.I)
    return {
        "codec": codec.casefold(),
        "profile": "LC" if "lc" in profile.casefold() else profile,
        "bitrate_bps": bitrate_bps,
        "sample_rate_hz": int(sample_rate),
        "channels": int(channels_match.group(1)) if channels_match else 1,
        "duration_seconds": duration,
    }


def _aac_encoder_config() -> Tuple[str, List[str], str]:
    """Prefer platform AAC CBR when available; otherwise use FFmpeg native AAC."""
    global _AAC_ENCODER_CACHE
    if _AAC_ENCODER_CACHE is not None:
        return _AAC_ENCODER_CACHE
    ffmpeg = _resolve_hskk_ffmpeg()
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-encoders"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
    )
    if result.returncode == 0 and re.search(r"\baac_at\b", result.stdout):
        _AAC_ENCODER_CACHE = ("aac_at", ["-aac_at_mode", "cbr"], "AudioToolbox CBR")
    else:
        _AAC_ENCODER_CACHE = ("aac", ["-profile:a", "aac_low"], "FFmpeg native AAC target bitrate")
    return _AAC_ENCODER_CACHE


def _measure_audio_levels(path: Path) -> Dict[str, Optional[float]]:
    ffmpeg = _resolve_hskk_ffmpeg()
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true",
         "-f", "null", "-"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, check=False,
    )
    text = result.stderr or ""
    summary = text.split("Summary:", 1)[-1]

    def measured(pattern: str) -> Optional[float]:
        match = re.search(pattern, summary, flags=re.IGNORECASE | re.MULTILINE)
        return float(match.group(1)) if match else None

    return {
        "true_peak_dbtp": measured(r"^\s*Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS"),
        "integrated_loudness_lufs": measured(r"^\s*I:\s*(-?\d+(?:\.\d+)?)\s*LUFS"),
        "loudness_range_lu": measured(r"^\s*LRA:\s*(-?\d+(?:\.\d+)?)\s*LU"),
    }


def _measure_pcm_segment(segment: AudioSegment) -> Dict[str, Optional[float]]:
    pcm = _as_hskk_pcm(segment)
    if not len(pcm) or not pcm.rms:
        return {
            "true_peak_dbtp": None,
            "integrated_loudness_lufs": None,
            "loudness_range_lu": None,
            "sample_peak_dbfs": None,
        }
    _configure_hskk_ffmpeg()
    with tempfile.TemporaryDirectory(prefix="hskk3-level-") as temp_dir:
        wav_path = Path(temp_dir) / "segment.wav"
        exported = pcm.export(str(wav_path), format="wav")
        exported.close()
        levels = _measure_audio_levels(wav_path)
    if levels["integrated_loudness_lufs"] is None:
        levels["integrated_loudness_lufs"] = round(pcm.dBFS, 2) if pcm.dBFS != float("-inf") else None
    levels["sample_peak_dbfs"] = round(pcm.max_dBFS, 2) if pcm.max_dBFS != float("-inf") else None
    return levels


def _calibrate_tts_gender_segments(
    segments: List[AudioSegment],
    *,
    gender: str,
    reference_lufs: float,
    configured_gain_db: Optional[float] = None,
    peak_safety_segments: Optional[List[AudioSegment]] = None,
) -> Tuple[List[AudioSegment], Dict[str, Any]]:
    if not segments:
        return [], {
            "gender": gender,
            "segment_count": 0,
            "raw_median_lufs": None,
            "target_lufs": None,
            "requested_gain_db": configured_gain_db,
            "applied_gain_db": 0.0,
            "after_median_lufs": None,
            "measurements_before": [],
            "measurements_after": [],
        }
    before = [_measure_pcm_segment(segment) for segment in segments]
    raw_values = [
        item["integrated_loudness_lufs"]
        for item in before if item["integrated_loudness_lufs"] is not None
    ]
    if not raw_values:
        raise RuntimeError(f"Không đo được loudness PCM cho voice {gender}.")
    raw_median = float(statistics.median(raw_values))
    target_lufs = reference_lufs + float(HSKK3_AUDIO_PROFILE["tts_target_loudness_offset_lu"])
    requested = (
        float(configured_gain_db)
        if configured_gain_db is not None
        else target_lufs - raw_median
    )
    safety_audio = peak_safety_segments or segments
    peak_values = [
        float(segment.max_dBFS)
        for segment in safety_audio
        if len(segment) and segment.rms and segment.max_dBFS != float("-inf")
    ]
    max_peak = max(peak_values, default=-120.0)
    max_safe_gain = float(HSKK3_AUDIO_PROFILE["tts_pcm_peak_ceiling_dbfs"]) - max_peak
    applied = min(requested, max_safe_gain)
    if abs(applied) < 0.005:
        applied = 0.0
    adjusted = [segment.apply_gain(applied) if len(segment) else segment for segment in segments]
    after = [_measure_pcm_segment(segment) for segment in adjusted]
    after_values = [
        item["integrated_loudness_lufs"]
        for item in after if item["integrated_loudness_lufs"] is not None
    ]
    return adjusted, {
        "gender": gender,
        "segment_count": len(segments),
        "raw_median_lufs": round(raw_median, 2),
        "target_lufs": round(target_lufs, 2),
        "requested_gain_db": round(requested, 2),
        "applied_gain_db": round(applied, 2),
        "peak_safety_cap_db": round(max_safe_gain, 2),
        "raw_max_sample_peak_dbfs": round(max_peak, 2),
        "after_median_lufs": round(float(statistics.median(after_values)), 2) if after_values else None,
        "measurements_before": before,
        "measurements_after": after,
    }


def _measure_fixed_voice_reference(pcm_assets: Dict[str, AudioSegment]) -> Dict[str, Any]:
    measurements = []
    for name in HSKK3_AUDIO_PROFILE["voice_reference_assets"]:
        if name not in pcm_assets:
            raise ValueError(f"Thiếu fixed voice-reference asset: {name}")
        levels = _measure_pcm_segment(pcm_assets[name])
        if levels["integrated_loudness_lufs"] is None:
            raise RuntimeError(f"Không đo được loudness fixed voice asset: {name}")
        measurements.append({"asset": name, **levels})
    values = [float(item["integrated_loudness_lufs"]) for item in measurements]
    return {
        "method": "FFmpeg EBU R128 on PCM decoded from exact original MP3 cuts; speech-only cue and instruction assets, excluding intro/outro music and beep",
        "assets": measurements,
        "median_lufs": round(float(statistics.median(values)), 2),
        "mean_lufs": round(float(statistics.mean(values)), 2),
        "asset_count": len(measurements),
        "beep_included": False,
        "music_included": False,
    }


def _audit_audio_joins(path: Path, timeline: List[Dict[str, Any]], edge_guard_ms: int) -> Dict[str, Any]:
    """Decode final AAC and inspect each fixed/TTS/silence boundary."""
    ffmpeg = _resolve_hskk_ffmpeg()
    decoded_result = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostats", "-i", str(path), "-f", "s16le",
         "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "1", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if decoded_result.returncode or not decoded_result.stdout:
        raise RuntimeError("Không decode được M4A để kiểm tra điểm nối.")
    decoded = AudioSegment(
        data=decoded_result.stdout, sample_width=2, frame_rate=48000, channels=1,
    )
    if decoded.frame_rate != 48000 or decoded.channels != 1:
        raise RuntimeError("Join audit expects final 48 kHz mono AAC decode.")
    samples = decoded.get_array_of_samples()
    segments = [
        item for item in timeline
        if item.get("duration_ms", 0) > 0
        and item.get("kind") in {
            "fixed_asset_pcm_from_source_mp3",
            "tts_question",
            "tts_answer",
            "tts_question_number",
            "silence_gap",
        }
    ]
    boundaries = []
    for left, right in zip(segments, segments[1:]):
        boundary_ms = int(right["start_ms"])
        sample_index = round((int(edge_guard_ms) + boundary_ms) * decoded.frame_rate / 1000)
        if sample_index <= 0 or sample_index >= len(samples):
            continue
        jump = abs(int(samples[sample_index]) - int(samples[sample_index - 1]))
        jump_dbfs = 20 * math.log10(max(jump, 1) / 32768)
        window = decoded[max(0, edge_guard_ms + boundary_ms - 10):edge_guard_ms + boundary_ms + 10]
        boundaries.append({
            "at_ms": boundary_ms,
            "from": left["name"],
            "to": right["name"],
            "sample_step_dbfs": round(jump_dbfs, 2),
            "local_20ms_peak_dbfs": round(window.max_dBFS, 2) if window.rms else None,
        })
    worst = max(boundaries, key=lambda item: item["sample_step_dbfs"], default=None)
    max_step = worst["sample_step_dbfs"] if worst else None
    return {
        "decoded_sample_rate_hz": decoded.frame_rate,
        "decoded_channels": decoded.channels,
        "max_sample_peak_dbfs": round(decoded.max_dBFS, 2),
        "clipping_detected": decoded.max_dBFS >= 0,
        "join_count": len(boundaries),
        "max_sample_step_dbfs": max_step,
        "worst_boundary": worst,
        "boundaries": boundaries,
        "join_discontinuities_pass": max_step is None or max_step <= -12.0,
    }


def _export_hskk_m4a(audio: AudioSegment, output_path: Path, bitrate_kbps: int) -> Dict[str, Any]:
    if bitrate_kbps < 32 or bitrate_kbps > 320:
        raise ValueError("Bitrate AAC phải nằm trong khoảng 32–320 kbps.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _configure_hskk_ffmpeg()
    source_duration_ms = len(audio)
    pcm = _as_hskk_pcm(audio)
    # Keep a full AAC frame of edge room so encoder priming/padding cannot create
    # a decoder pop at the beginning or end of a standalone file.
    edge_guard_ms = 25
    guard = AudioSegment.silent(duration=edge_guard_ms, frame_rate=48000).set_channels(1).set_sample_width(2)
    pcm = guard + pcm + guard
    # Leave headroom for AAC inter-sample peaks, then verify the encoded file.
    pcm_peak_ceiling_dbfs = float(HSKK3_AUDIO_PROFILE["tts_pcm_peak_ceiling_dbfs"])
    if pcm.max_dBFS > pcm_peak_ceiling_dbfs:
        raise RuntimeError(
            f"PCM peak {pcm.max_dBFS:.2f} dBFS vượt trần {pcm_peak_ceiling_dbfs:.2f}; "
            "không tự giảm âm lượng toàn chương trình vì sẽ đổi mức fixed assets."
        )
    fd, temp_name = tempfile.mkstemp(prefix=f".{output_path.stem}-", suffix=".tmp.m4a", dir=output_path.parent)
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        encoder_name, encoder_parameters, encoder_label = _aac_encoder_config()
        parameters = [
            "-ar", "48000", "-ac", "1",
            *encoder_parameters,
            "-map_metadata", "-1", "-movflags", "+faststart",
        ]
        encoded = pcm.export(
            str(temp_path), format="mp4", codec=encoder_name, bitrate=f"{int(bitrate_kbps)}k",
            parameters=parameters,
        )
        encoded.close()
        metadata = _ffprobe_audio(temp_path)
        if metadata["codec"] != "aac" or metadata["sample_rate_hz"] != 48000 or metadata["channels"] != 1:
            raise RuntimeError(f"Thông số M4A HSKK3 không đúng: {metadata}")
        if metadata["profile"] and str(metadata["profile"]).casefold() not in {"lc", "aac lc"}:
            raise RuntimeError(f"Profile AAC không phải AAC-LC: {metadata['profile']}")
        levels = _measure_audio_levels(temp_path)
        peak = levels["true_peak_dbtp"]
        if peak is None:
            raise RuntimeError("Không đo được true peak bằng FFmpeg ebur128.")
        if peak > -1.0:
            raise RuntimeError(f"True peak {peak:.2f} dBTP vượt mục tiêu -1 dBTP.")
        os.replace(temp_path, output_path)
        return {
            **metadata,
            **levels,
            "encoder": encoder_name,
            "encoder_mode": encoder_label,
            "target_bitrate_kbps": int(bitrate_kbps),
            "average_bitrate_kbps": round((metadata["bitrate_bps"] or 0) / 1000, 2),
            "bytes": output_path.stat().st_size,
            "duration_ms": len(pcm),
            "source_pcm_duration_ms": source_duration_ms,
            "encoder_edge_guard_ms": edge_guard_ms,
            "pcm_peak_ceiling_dbfs": pcm_peak_ceiling_dbfs,
            "output_file": str(output_path),
        }
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise


def build_hskk3_answers(
    validation_report: Dict[str, Any],
    output_root: str | Path,
    *,
    engine: str,
    voice: str = HSKK3_FEMALE_VOICE,
    voices_by_gender: Optional[Dict[str, str]] = None,
    reference_loudness: Optional[Dict[str, Any]] = None,
    speed: float = 1.0,
    bitrate_kbps: int = 96,
    tts_provider,
    cache_dir: Optional[str | Path] = None,
    export_combined: bool = False,
    export_questions: bool = True,
    exam_number: Optional[int] = None,
    progress_callback=None,
) -> Dict[str, Any]:
    """Build one exam's answer audio from paired Excel data, using PCM cache."""
    if validation_report.get("status") != "PASS":
        raise ValueError("Không xuất đáp án HSKK3 khi validation hai Excel chưa PASS.")
    if not export_questions:
        raise ValueError("Audio đáp án HSKK chỉ xuất file riêng từng câu.")
    if not 0.5 <= float(speed) <= 2.0:
        raise ValueError("Tốc độ đọc HSKK3 phải trong khoảng 0.50x–2.00x.")
    is_polly = _plain(engine).casefold() == HSKK_POLLY_ENGINE.casefold()
    is_fish = _plain(engine).casefold() == HSKK3_FISH_ENGINE.casefold()
    voice_map = _hskk3_answer_voice_map(engine, voices_by_gender)
    if export_combined:
        raise ValueError("Audio đáp án HSKK không xuất file M4A tổng hợp; chỉ xuất từng câu.")
    selected_code = validation_report.get("selected_exam")
    if exam_number is not None:
        selected_code = next((
            code for code, item in validation_report["exams"].items()
            if item["exam_number"] == int(exam_number)
        ), None)
    if not selected_code or selected_code not in validation_report.get("exams", {}):
        raise ValueError("Chưa chọn mã đề hợp lệ trong kết quả parser-only HSKK3.")
    exam_data = validation_report["exams"][selected_code]

    output_root = Path(output_root)
    answer_dir = output_root / "answers"
    answer_dir.mkdir(parents=True, exist_ok=True)
    cache_profile = (
        HSKK3_POLLY_ANSWER_CACHE_PROFILE if is_polly
        else HSKK3_AUDIO_PROFILE["cache_profile"]
    )
    cache_path = Path(cache_dir) if cache_dir else BASE_DIR / "AppData" / "hskk30_audio_cache" / "pcm" / cache_profile
    counts = {
        "answer_reused": 0, "answer_generated": 0,
        "number_reused": 0, "number_generated": 0,
        "unique_tts_requests": 0,
    }
    raw_answers: Dict[int, AudioSegment] = {}
    answer_cache_info: Dict[int, Dict[str, Any]] = {}
    raw_number_cues: Dict[int, AudioSegment] = {}
    number_cache_info: Dict[int, Dict[str, Any]] = {}
    selected_items = exam_data["questions"]
    if len(selected_items) != 15:
        raise ValueError("Audio đáp án HSKK3 cần đủ đúng 15 nội dung.")
    for item in selected_items:
        number = int(item["question_number"])
        gender = "FEMALE" if is_polly else hskk3_question_gender(number)
        selected_voice = voice_map[gender]
        text = item["answer_text"]
        segment, reused, cache_file = _synthesize_pcm_segment(
            text, engine=engine, voice=selected_voice, speed=float(speed), cache_dir=cache_path,
            tts_provider=tts_provider,
        )
        raw_answers[number] = segment
        answer_cache_info[number] = {
            "gender": gender,
            "voice": selected_voice,
            "cache_reused": reused,
            "cache_file": cache_file,
        }
        if text.strip():
            counts["answer_reused" if reused else "answer_generated"] += 1
            if not reused:
                counts["unique_tts_requests"] += 1
        if progress_callback:
            request_label = "cache" if reused else f"{engine} + PCM cache"
            progress_callback(
                f"Đáp án Q{number:02d}/15 · {gender} · {selected_voice}: "
                f"{request_label}"
            )

    if export_combined:
        for number, spoken_text in enumerate(HSKK3_ANSWER_NUMBER_TEXTS, start=1):
            segment, reused, cache_file = _synthesize_pcm_segment(
                spoken_text,
                engine=engine,
                voice=HSKK3_AUDIO_PROFILE["answer_number_voice"],
                speed=float(speed),
                cache_dir=cache_path,
                tts_provider=tts_provider,
            )
            raw_number_cues[number] = segment
            number_cache_info[number] = {
                "text": spoken_text,
                "gender": HSKK3_AUDIO_PROFILE["answer_number_gender"],
                "voice": HSKK3_AUDIO_PROFILE["answer_number_voice"],
                "cache_reused": reused,
                "cache_file": cache_file,
            }
            if spoken_text.strip():
                counts["number_reused" if reused else "number_generated"] += 1
                if not reused:
                    counts["unique_tts_requests"] += 1
            if progress_callback:
                request_label = "cache" if reused else f"{engine} + PCM cache"
                progress_callback(
                    f"Lời dẫn {spoken_text} · {HSKK3_AUDIO_PROFILE['answer_number_voice']}: "
                    f"{request_label}"
                )

    if is_polly:
        target_reference_lufs = float(HSKK_ANSWER_TTS_PROFILE_BY_LEVEL["HSK3"]["target_loudness_lufs"]) + abs(
            float(HSKK3_AUDIO_PROFILE["tts_target_loudness_offset_lu"])
        )
        target_reference_method = "Amazon Polly Standard Zhiyu approved answer target"
    elif reference_loudness and reference_loudness.get("median_lufs") is not None:
        target_reference_lufs = float(reference_loudness["median_lufs"])
        target_reference_method = "fixed voice assets measured in exam build"
    else:
        raw_answer_levels = [
            _measure_pcm_segment(raw_answers[number])["integrated_loudness_lufs"]
            for number in range(1, 16)
        ]
        raw_answer_levels = [value for value in raw_answer_levels if value is not None]
        if not raw_answer_levels:
            raise RuntimeError("Không đo được loudness để cân bằng giọng audio đáp án.")
        target_reference_lufs = float(statistics.median(raw_answer_levels)) + abs(
            float(HSKK3_AUDIO_PROFILE["tts_target_loudness_offset_lu"])
        )
        target_reference_method = "median of raw answer voices; answer-only mode balances male/female"

    answer_segments: Dict[int, AudioSegment] = {}
    answer_gain_report: Dict[str, Any] = {}
    for gender in ("FEMALE", "MALE"):
        question_numbers = [
            number for number in range(1, 16)
            if ("FEMALE" if is_polly else hskk3_question_gender(number)) == gender
        ]
        safety_segments = [raw_answers[number] for number in question_numbers]
        if gender == HSKK3_AUDIO_PROFILE["answer_number_gender"]:
            safety_segments += list(raw_number_cues.values())
        adjusted, calibration = _calibrate_tts_gender_segments(
            [raw_answers[number] for number in question_numbers],
            gender=gender,
            reference_lufs=target_reference_lufs,
            configured_gain_db=HSKK3_AUDIO_PROFILE["answer_tts_gain_db_by_gender"].get(gender),
            peak_safety_segments=safety_segments,
        )
        calibration["question_numbers"] = question_numbers
        calibration["voice_id"] = voice_map[gender]
        answer_gain_report[gender] = calibration
        for number, adjusted_segment, before, after in zip(
            question_numbers,
            adjusted,
            calibration["measurements_before"],
            calibration["measurements_after"],
        ):
            answer_segments[number] = adjusted_segment
            answer_cache_info[number]["gain_db"] = calibration["applied_gain_db"]
            answer_cache_info[number]["loudness_before"] = before
            answer_cache_info[number]["loudness_after"] = after

    number_cues: Dict[int, AudioSegment] = {}
    number_gain_db = answer_gain_report[HSKK3_AUDIO_PROFILE["answer_number_gender"]]["applied_gain_db"]
    for number, segment in raw_number_cues.items():
        adjusted = segment.apply_gain(number_gain_db) if len(segment) else segment
        number_cues[number] = adjusted
        number_cache_info[number]["gain_db"] = number_gain_db
        number_cache_info[number]["loudness_before"] = _measure_pcm_segment(segment)
        number_cache_info[number]["loudness_after"] = _measure_pcm_segment(adjusted)

    individual: List[Dict[str, Any]] = []
    output_names = hskk3_answer_output_names(exam_data["exam_number"])
    if export_questions:
        for number in range(1, 16):
            question_path = answer_dir / output_names["questions"][number - 1]
            info = answer_cache_info[number]
            individual.append({
                **_export_hskk_m4a(answer_segments[number], question_path, bitrate_kbps),
                "question_number": number,
                "gender": info["gender"],
                "voice": info["voice"],
                "engine": engine,
                "engine_model": "standard" if is_polly else (HSKK3_FISH_MODEL if is_fish else None),
                "source_format": (
                    "PCM signed 16-bit little-endian, 16 kHz mono" if is_polly
                    else ("Fish Audio WAV decoded to PCM signed 16-bit, 48 kHz mono" if is_fish else "LINEAR16 48 kHz mono")
                ),
                "gain_db": info["gain_db"],
                "loudness_before": info["loudness_before"],
                "loudness_after": info["loudness_after"],
                "cache_reused": info["cache_reused"],
                "cache_file": info["cache_file"],
                "contains_question_number_cue": False,
                "source_text": selected_items[number - 1]["answer_text"],
            })

    combined_metadata = None
    combined_timeline: List[Dict[str, Any]] = []
    combined_qa = None
    combined_join_quality = None
    if export_combined:
        pieces: List[AudioSegment] = []
        cursor_ms = 0
        last_segment: Optional[AudioSegment] = None

        def append_segment(name: str, segment: AudioSegment, kind: str, **details: Any) -> None:
            nonlocal cursor_ms, last_segment
            segment = _as_hskk_pcm(segment)
            start_ms = cursor_ms
            pieces.append(segment)
            cursor_ms += len(segment)
            combined_timeline.append({
                "kind": kind,
                "name": name,
                "start_ms": start_ms,
                "end_ms": cursor_ms,
                "duration_ms": len(segment),
                **details,
            })
            last_segment = segment

        def append_target_gap(next_segment: AudioSegment, target_ms: int, label: str) -> None:
            nonlocal cursor_ms
            next_segment = _as_hskk_pcm(next_segment)
            trailing_ms = _speech_edges_ms(last_segment)[1] if last_segment is not None else 0
            leading_ms = _speech_edges_ms(next_segment)[0]
            natural_ms = trailing_ms + leading_ms
            inserted_ms = max(0, int(target_ms) - natural_ms)
            actual_ms = natural_ms + inserted_ms
            start_ms = cursor_ms
            if inserted_ms:
                silence = AudioSegment.silent(duration=inserted_ms, frame_rate=48000).set_channels(1).set_sample_width(2)
                pieces.append(silence)
                cursor_ms += inserted_ms
            combined_timeline.append({
                "kind": "silence_gap",
                "name": label,
                "start_ms": start_ms,
                "end_ms": cursor_ms,
                "duration_ms": inserted_ms,
                "target_active_to_active_ms": int(target_ms),
                "natural_tail_ms": trailing_ms,
                "natural_head_ms": leading_ms,
                "actual_active_to_active_ms": actual_ms,
            })

        for number in range(1, 16):
            cue_info = number_cache_info[number]
            append_segment(
                f"{HSKK3_ANSWER_NUMBER_TEXTS[number - 1]} question-number cue",
                number_cues[number],
                "tts_question_number",
                question_number=number,
                spoken_text=cue_info["text"],
                gender=cue_info["gender"],
                voice=cue_info["voice"],
                gain_db=cue_info["gain_db"],
                loudness_before=cue_info["loudness_before"],
                loudness_after=cue_info["loudness_after"],
                cache_reused=cue_info["cache_reused"],
                cache_file=cue_info["cache_file"],
                engine=engine,
                speed=float(speed),
            )
            append_target_gap(
                answer_segments[number],
                HSKK3_AUDIO_PROFILE["answer_number_to_content_ms"],
                f"Q{number:02d}: number cue to answer",
            )
            answer_info = answer_cache_info[number]
            append_segment(
                f"Q{number:02d} reference answer",
                answer_segments[number],
                "tts_answer",
                question_number=number,
                source_text=selected_items[number - 1]["answer_text"],
                gender=answer_info["gender"],
                voice=answer_info["voice"],
                gain_db=answer_info["gain_db"],
                loudness_before=answer_info["loudness_before"],
                loudness_after=answer_info["loudness_after"],
                cache_reused=answer_info["cache_reused"],
                cache_file=answer_info["cache_file"],
                engine=engine,
                speed=float(speed),
            )
            if number < 15:
                append_target_gap(
                    number_cues[number + 1],
                    HSKK3_AUDIO_PROFILE["combined_answer_gap_ms"],
                    f"Q{number:02d} answer to next question number",
                )

        combined = sum(pieces, AudioSegment.silent(duration=0, frame_rate=48000).set_channels(1).set_sample_width(2))
        combined_path = answer_dir / output_names["combined"]
        combined_metadata = _export_hskk_m4a(combined, combined_path, bitrate_kbps)
        combined_join_quality = _audit_audio_joins(combined_path, combined_timeline, 25)
        if combined_join_quality["clipping_detected"] or not combined_join_quality["join_discontinuities_pass"]:
            raise RuntimeError(f"Combined answer clipping/join QA failed: {combined_join_quality}")
        cue_events = [item for item in combined_timeline if item["kind"] == "tts_question_number"]
        answer_events = [item for item in combined_timeline if item["kind"] == "tts_answer"]
        cue_to_answer_gaps = [item for item in combined_timeline if item["name"].endswith("number cue to answer")]
        answer_to_next_gaps = [item for item in combined_timeline if item["name"].endswith("answer to next question number")]
        combined_qa = {
            "question_number_cues": len(cue_events),
            "question_number_texts": [item["spoken_text"] for item in cue_events],
            "answer_segments": len(answer_events),
            "answer_question_numbers_unique": len({item["question_number"] for item in answer_events}) == 15,
            "answer_text_order_matches_source": [item["source_text"] for item in answer_events]
            == [item["answer_text"] for item in selected_items],
            "polly_tts_segments": 0,
            "cue_to_answer_gap_count": len(cue_to_answer_gaps),
            "cue_to_answer_target_ms": HSKK3_AUDIO_PROFILE["answer_number_to_content_ms"],
            "answer_to_next_gap_count": len(answer_to_next_gaps),
            "answer_to_next_target_ms": HSKK3_AUDIO_PROFILE["combined_answer_gap_ms"],
            "last_answer_has_trailing_gap": bool(combined_timeline[-1]["kind"] == "silence_gap"),
            "individual_files_have_number_cue": False,
        }
        if (
            combined_qa["question_number_cues"] != 15
            or [item["spoken_text"] for item in cue_events] != list(HSKK3_ANSWER_NUMBER_TEXTS)
            or combined_qa["answer_segments"] != 15
            or not combined_qa["answer_question_numbers_unique"]
            or not combined_qa["answer_text_order_matches_source"]
            or combined_qa["cue_to_answer_gap_count"] != 15
            or combined_qa["answer_to_next_gap_count"] != 14
            or combined_qa["last_answer_has_trailing_gap"]
        ):
            raise RuntimeError(f"Golden answer timeline QA failed: {combined_qa}")

    return {
        "status": "GOLDEN_EXPERIMENTAL",
        "exam": selected_code,
        "exam_number": exam_data["exam_number"],
        "output_files": [item["output_file"] for item in individual] + ([combined_metadata["output_file"]] if combined_metadata else []),
        "individual_files": individual,
        "combined_file": combined_metadata,
        "answer_count": len(selected_items),
        "engine": engine,
        "engine_model": "standard" if is_polly else (HSKK3_FISH_MODEL if is_fish else None),
        "source_format": (
            "PCM signed 16-bit little-endian, 16 kHz mono" if is_polly
            else ("Fish Audio WAV decoded to PCM signed 16-bit, 48 kHz mono" if is_fish else "LINEAR16 48 kHz mono")
        ),
        "voice": voice_map["FEMALE"],
        "voices_by_gender": voice_map,
        "speed": float(speed),
        "bitrate_kbps": int(bitrate_kbps),
        "sample_rate_hz": 48000,
        "channels": 1,
        "cache_profile": cache_profile,
        "cache_reused_segments": counts["answer_reused"] + counts["number_reused"],
        "cache_generated_segments": counts["answer_generated"] + counts["number_generated"],
        "answer_cache": {
            "reused_segments": counts["answer_reused"],
            "generated_segments": counts["answer_generated"],
            "question_number_reused_segments": counts["number_reused"],
            "question_number_generated_segments": counts["number_generated"],
        },
        "unique_tts_requests": counts["unique_tts_requests"],
        "question_voice_mapping": [
            {
                "question_number": number,
                "gender": answer_cache_info[number]["gender"],
                "voice_id": answer_cache_info[number]["voice"],
                "gain_db": answer_cache_info[number]["gain_db"],
                "loudness_before": answer_cache_info[number]["loudness_before"],
                "loudness_after": answer_cache_info[number]["loudness_after"],
            }
            for number in range(1, 16)
        ],
        "number_cue_voice": HSKK3_AUDIO_PROFILE["answer_number_voice"],
        "number_cues": (
            [number_cache_info[number] for number in range(1, 16)]
            if export_combined else []
        ),
        "combined_timeline": combined_timeline,
        "combined_qa_checks": combined_qa,
        "combined_join_quality": combined_join_quality,
        "fixed_voice_reference_loudness": reference_loudness,
        "target_reference_lufs": round(target_reference_lufs, 2),
        "target_reference_method": target_reference_method,
        "voice_gain_calibration": answer_gain_report,
        "exam_source_sha256": validation_report["exam_source"]["sha256"],
        "answer_source_sha256": validation_report["answer_source"]["sha256"],
        "production_batch_approved": False,
    }


def build_hskk3_golden(
    validation_report: Dict[str, Any],
    asset_zip_path: str | Path,
    source_audio_path: str | Path,
    output_parent: str | Path,
    *,
    engine: str,
    voice: str = HSKK3_FEMALE_VOICE,
    voices_by_gender: Optional[Dict[str, str]] = None,
    golden_dir_name: str = "hskk3-golden-001-fish-s21pro-free",
    speed: float = HSKK3_QUESTION_SPEED,
    answer_speed: float = HSKK_ANSWER_TTS_PROFILE_BY_LEVEL["HSK3"]["speed"],
    bitrate_kbps: int = 96,
    tts_provider,
    cache_dir: Optional[str | Path] = None,
    export_exam: bool = True,
    export_answers: bool = True,
    read_part3_questions: Optional[bool] = False,
    sample_pdf_path: str | Path = HSKK3_DEFAULT_SAMPLE_PDF,
    sample_transcript_path: str | Path = HSKK3_DEFAULT_SAMPLE_TRANSCRIPT,
    progress_callback=None,
) -> Dict[str, Any]:
    """Atomically publish the selected golden-001 files after all exports pass."""
    if not export_exam and not export_answers:
        raise ValueError("Chọn ít nhất audio đề hoặc audio đáp án.")
    if validation_report.get("status") != "PASS":
        raise ValueError("Golden HSKK3 chỉ chạy sau khi parser-only validation PASS.")
    voice_map = _hskk3_voice_map(engine, voices_by_gender)
    reference_report = inspect_hskk3_reference_documents(sample_pdf_path, sample_transcript_path)
    if not reference_report["pdf_sha256_matches_reviewed"] or not reference_report["transcript_sha256_matches_reviewed"]:
        raise ValueError("PDF mẫu hoặc transcript đã đổi so với tài liệu dùng để audit read_part3_questions.")
    if read_part3_questions is not False or reference_report["part3_questions_read_in_sample_audio"]:
        raise ValueError("Cần bằng chứng đối chiếu rõ ràng cho read_part3_questions trước golden.")
    output_parent = Path(output_parent)
    output_parent.mkdir(parents=True, exist_ok=True)
    if not golden_dir_name or Path(golden_dir_name).name != golden_dir_name:
        raise ValueError("Tên thư mục golden không hợp lệ.")
    final_dir = output_parent / golden_dir_name
    if final_dir.exists():
        raise FileExistsError(f"Không ghi đè golden đang có: {final_dir}")
    staging_dir = Path(tempfile.mkdtemp(prefix=".hskk3-001-", suffix=".tmp", dir=output_parent))
    try:
        exam_report = None
        answer_report = None
        fixed_voice_reference = None
        if export_exam:
            exam_report = build_hskk3_exam(
                validation_report, asset_zip_path, source_audio_path, staging_dir,
                engine=engine, voice=voice_map["FEMALE"], voices_by_gender=voice_map,
                speed=speed, bitrate_kbps=bitrate_kbps,
                tts_provider=tts_provider, cache_dir=cache_dir,
                read_part3_questions=read_part3_questions, exam_number=1,
                progress_callback=progress_callback,
            )
            fixed_voice_reference = exam_report["fixed_voice_reference_loudness"]
        elif export_answers:
            reference_assets = inspect_hskk3_asset_archive(asset_zip_path, source_audio_path)
            pcm_assets = _load_manifest_pcm_segments(source_audio_path, reference_assets)
            fixed_voice_reference = _measure_fixed_voice_reference(pcm_assets)
        if export_answers:
            answer_report = build_hskk3_answers(
                validation_report, staging_dir,
                engine=HSKK3_FISH_ENGINE, voice=HSKK3_FISH_VOICE_BY_GENDER["FEMALE"],
                voices_by_gender=HSKK3_FISH_VOICE_BY_GENDER,
                reference_loudness=fixed_voice_reference,
                speed=answer_speed, bitrate_kbps=bitrate_kbps,
                tts_provider=tts_provider, cache_dir=cache_dir,
                export_combined=False, export_questions=True, exam_number=1,
                progress_callback=progress_callback,
            )

        report: Dict[str, Any] = {
            "status": "GOLDEN_EXPERIMENTAL",
            "exam": "HSKK3-01",
            "output_root": str(final_dir.resolve()),
            "export_exam": bool(export_exam),
            "export_answers": bool(export_answers),
            "exam_audio": exam_report,
            "answer_audio": answer_report,
            "source_validation": {
                "status": validation_report["status"],
                "exam_source": validation_report["exam_source"],
                "answer_source": validation_report["answer_source"],
                "exam_count": validation_report["exam_count"],
                "exam_rows": validation_report["exam_rows"],
                "answer_rows": validation_report["answer_rows"],
                "q1_q8_match_count": validation_report["q1_q8_match_count"],
                "exam_part2_blank_cells": validation_report["exam_part2_blank_cells"],
                "answer_non_empty_content_count": validation_report["answer_non_empty_content_count"],
            },
            "reference_review": {
                key: value for key, value in reference_report.items()
                if key not in {"pdf_text", "transcript_text"}
            },
            "engine": engine,
            "answers_engine": HSKK3_FISH_ENGINE,
            "answers_engine_model": HSKK3_FISH_MODEL,
            "answers_voice_id": "gender_by_question_number",
            "answers_voice_gender": "FEMALE_MALE_ALTERNATING",
            "answers_speed": float(answer_speed),
            "full_answer_audio_exported": False,
            "question_voice": voice_map["FEMALE"],
            "voices_by_gender": voice_map,
            "question_voice_rule": HSKK3_AUDIO_PROFILE["question_gender_rule"],
            "cache_profile": HSKK3_AUDIO_PROFILE["cache_profile"],
            "question_speed": float(speed),
            "speed": float(speed),
            "bitrate_kbps": int(bitrate_kbps),
            "sample_rate_hz": 48000,
            "channels": 1,
            "aac_profile": "AAC-LC",
            "fixed_assets_source": "decoded from exact cuts in supplied original MP3; ZIP 32 kbps audio not used",
            "fixed_asset_boundary_status": (
                exam_report.get("fixed_asset_boundary_status") if exam_report
                else "REFERENCE_SOURCE_ONLY"
            ),
            "production_gate_reason": exam_report.get("production_gate_reason") if exam_report else (
                "Audio answer only; exam fixed-asset boundary approval is not represented."
            ),
            "fixed_asset_review": exam_report.get("fixed_asset_review_sources") if exam_report else None,
            "fixed_asset_manifest_status": exam_report.get("fixed_asset_manifest_status") if exam_report else None,
            "fixed_asset_hashes_ok": exam_report.get("fixed_asset_hashes_ok") if exam_report else None,
            "fixed_asset_durations_ok": exam_report.get("fixed_asset_durations_ok") if exam_report else None,
            "read_part3_questions": read_part3_questions,
            "production_batch_approved": False,
        }
        report_path = staging_dir / "golden-report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        if exam_report is not None:
            import csv

            with (staging_dir / "exam-timeline.csv").open("w", encoding="utf-8-sig", newline="") as timeline_file:
                fieldnames = ("kind", "name", "start_ms", "end_ms", "duration_ms", "details")
                writer = csv.DictWriter(timeline_file, fieldnames=fieldnames)
                writer.writeheader()
                for item in exam_report["timeline"]:
                    writer.writerow({
                        **{key: item.get(key, "") for key in fieldnames[:-1]},
                        "details": json.dumps(
                            {key: value for key, value in item.items() if key not in fieldnames[:-1]},
                            ensure_ascii=False,
                        ),
                    })
        if answer_report is not None and answer_report.get("combined_timeline"):
            import csv

            with (staging_dir / "answer-timeline.csv").open("w", encoding="utf-8-sig", newline="") as timeline_file:
                fieldnames = ("kind", "name", "start_ms", "end_ms", "duration_ms", "details")
                writer = csv.DictWriter(timeline_file, fieldnames=fieldnames)
                writer.writeheader()
                for item in answer_report["combined_timeline"]:
                    writer.writerow({
                        **{key: item.get(key, "") for key in fieldnames[:-1]},
                        "details": json.dumps(
                            {key: value for key, value in item.items() if key not in fieldnames[:-1]},
                            ensure_ascii=False,
                        ),
                    })
        os.replace(staging_dir, final_dir)

        def remap_outputs(value: Any) -> Any:
            if isinstance(value, dict):
                return {key: remap_outputs(item) for key, item in value.items()}
            if isinstance(value, list):
                return [remap_outputs(item) for item in value]
            if isinstance(value, str) and value.startswith(str(staging_dir)):
                return str(final_dir) + value[len(str(staging_dir)):]
            return value

        report = remap_outputs(report)
        (final_dir / "golden-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        report["report_file"] = str(final_dir / "golden-report.json")
        if progress_callback:
            progress_callback(f"Golden 001 hoàn tất: {final_dir}")
        return report
    except Exception:
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise


def format_hskk3_validation_report(report: Dict[str, Any]) -> str:
    lines = [
        f"HSKK 3.0 source validation: {report.get('status', 'UNKNOWN')}",
        f"Exam rows: {report.get('exam_rows', 0)} / 450",
        f"Answer rows: {report.get('answer_rows', 0)} / 450",
        f"Exams: {report.get('exam_count', 0)} / 30",
        f"Q1–8 exact text matches: {report.get('q1_q8_match_count', 0)} / 240 "
        "(differences allowed; each audio uses its own workbook)",
        f"Exam Q9–13 blank cells: {report.get('exam_part2_blank_cells', 0)} / 150",
        f"Non-empty answer content: {report.get('answer_non_empty_content_count', 0)} / 450",
        f"TTS requests: {report.get('tts_calls', 0)} (parser-only)",
    ]
    for name in ("exam_source", "answer_source"):
        source = report.get(name, {})
        lines.append(f"{name}: {source.get('path', '—')} · SHA256 {source.get('sha256', '—')}")
    if report.get("issues"):
        lines.append("Issues:")
        lines.extend(f"- {issue}" for issue in report["issues"])
    selected = report.get("selected_exam_data")
    if selected:
        lines.extend(["", f"Preview {report.get('selected_exam')}: {selected['output_stem']}"])
        for item in selected["questions"]:
            lines.append(
                f"Q{item['question_number']:02d} · Part {item['part']} · "
                f"exam={item['exam_text'] or '[trống]'} · answer={item['answer_text'] or '[trống]'}"
            )
    return "\n".join(lines)
