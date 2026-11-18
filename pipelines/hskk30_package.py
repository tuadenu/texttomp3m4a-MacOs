"""HSKK3 package export for a question-by-question Speaking Engine.

This module packages the already-approved HSKK3 speech profile independently
from the HSK listening pipeline. Fixed-asset cuts are review candidates until
the user listens to this new event layout; production batch export stays locked.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from pydub import AudioSegment

from pipelines.hskk30_audio import (
    BASE_DIR,
    HSKK3_AUDIO_PROFILE,
    HSKK3_DEFAULT_ASSET_ZIP,
    HSKK3_DEFAULT_SAMPLE_AUDIO,
    HSKK3_GOOGLE_ENGINE,
    HSKK3_MALE_VOICE,
    HSKK3_FEMALE_VOICE,
    _as_hskk_pcm,
    _export_hskk_m4a,
    _ffprobe_audio,
    _measure_audio_levels,
    _pcm_cache_key,
    _resolve_hskk_ffmpeg,
    _synthesize_pcm_segment,
    _speech_edges_ms,
    build_hskk3_answers,
    hskk3_exam_output_name,
    hskk3_question_gender,
    inspect_hskk3_asset_archive,
)


PACKAGE_SCHEMA_VERSION = "1.0.0"
PACKAGE_LEVEL = "HSKK3"
APPROVED_GOLDEN_REPORT = (
    BASE_DIR / "output" / "hskk3" / "hskk3-golden-001-google-standard-ac" / "golden-report.json"
)
APPROVED_ANSWER_SPEED = 1.0
QUESTION_SPEED = 1.0
PACKAGE_BITRATE_KBPS = 96
SAMPLE_QUESTION_CUT_MS = (120271, 122363)

# Cuts are in milliseconds against the supplied 320 kbps MP3, never against
# the 32 kbps AAC review ZIP. Small 80 ms cushions preserve consonant onsets.
# Every newly separated clip remains explicitly review-required.
FIXED_ASSET_CUTS: Tuple[Dict[str, Any], ...] = (
    {
        "id": "intro.opening_music_or_lead_review",
        "category": "intro",
        "file": "intro/opening-music-or-lead-review.m4a",
        "start_ms": 983,
        "end_ms": 29122,
        "source_asset": "hskk3_intro_part1_q1.m4a",
        "spoken_text_zh": None,
        "function": "Opening music / opening lead-in; exact music-to-speech boundary needs listening review.",
        "review_reason": "MP3 first 29 seconds are not fully separable by the supplied transcript; preserve as one short opening candidate.",
    },
    {
        "id": "intro.opening_greeting_and_exam_overview_review",
        "category": "intro",
        "file": "intro/opening-greeting-and-overview-review.m4a",
        "start_ms": 30699,
        "end_ms": 60445,
        "source_asset": "hskk3_intro_part1_q1.m4a",
        "spoken_text_zh": "您好，欢迎参加HSK三级口语考试。HSK三级口语考试分三部分，共15题。请注意，口语考试现在开始。",
        "function": "Greeting and spoken exam overview before candidate checks.",
        "review_reason": "The source has several short pauses and ASR repeats part of the greeting; confirm no duplicate opening before approval.",
    },
    {
        "id": "intro.candidate_name_prompt",
        "category": "intro",
        "file": "intro/candidate-name-prompt.m4a",
        "start_ms": 61373,
        "end_ms": 63343,
        "source_asset": "hskk3_intro_part1_q1.m4a",
        "spoken_text_zh": "你叫什么名字？",
        "function": "Candidate information prompt; app controls microphone and wait.",
        "review_reason": "Candidate prompt cut is aligned to the silence after the question; listen for clean first and last syllables.",
    },
    {
        "id": "intro.candidate_nationality_prompt",
        "category": "intro",
        "file": "intro/candidate-nationality-prompt.m4a",
        "start_ms": 73342,
        "end_ms": 75196,
        "source_asset": "hskk3_intro_part1_q1.m4a",
        "spoken_text_zh": "你是哪国人？",
        "function": "Candidate information prompt; app controls microphone and wait.",
        "review_reason": "Candidate prompt cut is aligned to the silence after the question; listen for clean first and last syllables.",
    },
    {
        "id": "intro.candidate_admission_number_prompt",
        "category": "intro",
        "file": "intro/candidate-admission-number-prompt.m4a",
        "start_ms": 85123,
        "end_ms": 89177,
        "source_asset": "hskk3_intro_part1_q1.m4a",
        "spoken_text_zh": "你的准考证号码后五位是多少？",
        "function": "Candidate information prompt; app controls microphone and wait.",
        "review_reason": "Candidate prompt cut is aligned to the silence after the question; listen for clean first and last syllables.",
    },
    {
        "id": "part1.instructions_start_q01_to_q08",
        "category": "part1",
        "file": "part1/start-q01-to-q08.m4a",
        "start_ms": 99111,
        "end_ms": 103523,
        "source_asset": "hskk3_intro_part1_q1.m4a",
        "spoken_text_zh": "好，现在开始第一到八题。",
        "function": "Open Part 1 and identify the Q1-Q8 range.",
        "review_reason": "Cut follows the source pause; listen for the initial 好 and the final 题.",
    },
    {
        "id": "part1.instructions_each_sentence",
        "category": "part1",
        "file": "part1/each-question-one-sentence.m4a",
        "start_ms": 104286,
        "end_ms": 107446,
        "source_asset": "hskk3_intro_part1_q1.m4a",
        "spoken_text_zh": "每题你会听到一个句子。",
        "function": "Explain one spoken sentence per question.",
        "review_reason": "Cut follows the source pause; listen for clean consonant edges.",
    },
    {
        "id": "part1.instructions_repeat_after_listening",
        "category": "part1",
        "file": "part1/repeat-after-listening.m4a",
        "start_ms": 108201,
        "end_ms": 112016,
        "source_asset": "hskk3_intro_part1_q1.m4a",
        "spoken_text_zh": "请在听到句子后重复这个句子。",
        "function": "Explain the listen-and-repeat task.",
        "review_reason": "Transcript/ASR wording differs slightly; listen and confirm the exact spoken phrase.",
    },
    {
        "id": "part1.start_q01_instruction_review",
        "category": "part1",
        "file": "part1/start-q01-instruction-review.m4a",
        "start_ms": 112906,
        "end_ms": 120191,
        "source_asset": "hskk3_intro_part1_q1.m4a",
        "spoken_text_zh": "现在开始第一题。",
        "function": "Start Q1; includes the original short pause before the sample question, which is cut off before that question begins.",
        "review_reason": "Keep the cue intact rather than split inside the final spoken phrase; source sample Q1 speech begins after this cut and is excluded.",
    },
    {
        "id": "part1.question_number_q02",
        "category": "part1",
        "file": "part1/q02-number.m4a",
        "start_ms": 135727,
        "end_ms": 136249,
        "source_asset": "hskk3_q2_number.m4a",
        "spoken_text_zh": "第二题。",
        "function": "Question number cue for Q2.",
        "review_reason": "New shortened edge cut from the original MP3; listen for consonant onset and final vowel.",
    },
    {
        "id": "part1.question_number_q03",
        "category": "part1",
        "file": "part1/q03-number.m4a",
        "start_ms": 153268,
        "end_ms": 153944,
        "source_asset": "hskk3_q3_number.m4a",
        "spoken_text_zh": "第三题。",
        "function": "Question number cue for Q3.",
        "review_reason": "New shortened edge cut from the original MP3; listen for consonant onset and final vowel.",
    },
    {
        "id": "part1.question_number_q04",
        "category": "part1",
        "file": "part1/q04-number.m4a",
        "start_ms": 170862,
        "end_ms": 171532,
        "source_asset": "hskk3_q4_number.m4a",
        "spoken_text_zh": "第四题。",
        "function": "Question number cue for Q4.",
        "review_reason": "New shortened edge cut from the original MP3; listen for consonant onset and final vowel.",
    },
    {
        "id": "part1.question_number_q05",
        "category": "part1",
        "file": "part1/q05-number.m4a",
        "start_ms": 188919,
        "end_ms": 189599,
        "source_asset": "hskk3_q5_number.m4a",
        "spoken_text_zh": "第五题。",
        "function": "Question number cue for Q5.",
        "review_reason": "New shortened edge cut from the original MP3; listen for consonant onset and final vowel.",
    },
    {
        "id": "part1.question_number_q06",
        "category": "part1",
        "file": "part1/q06-number.m4a",
        "start_ms": 206858,
        "end_ms": 207487,
        "source_asset": "hskk3_q6_number.m4a",
        "spoken_text_zh": "第六题。",
        "function": "Question number cue for Q6.",
        "review_reason": "New shortened edge cut from the original MP3; listen for consonant onset and final vowel.",
    },
    {
        "id": "part1.question_number_q07",
        "category": "part1",
        "file": "part1/q07-number.m4a",
        "start_ms": 224648,
        "end_ms": 225279,
        "source_asset": "hskk3_q7_number.m4a",
        "spoken_text_zh": "第七题。",
        "function": "Question number cue for Q7.",
        "review_reason": "New shortened edge cut from the original MP3; listen for consonant onset and final vowel.",
    },
    {
        "id": "part1.question_number_q08",
        "category": "part1",
        "file": "part1/q08-number.m4a",
        "start_ms": 243086,
        "end_ms": 243553,
        "source_asset": "hskk3_q8_number.m4a",
        "spoken_text_zh": "第八题。",
        "function": "Question number cue for Q8.",
        "review_reason": "New shortened edge cut from the original MP3; listen for consonant onset and final vowel.",
    },
    {
        "id": "part1.repeat_beep_original",
        "category": "signals",
        "file": "signals/original-repeat-beep.m4a",
        "start_ms": 124513,
        "end_ms": 125319,
        "source_asset": "hskk3_repeat_beep.m4a",
        "spoken_text_zh": None,
        "function": "Original repeated 688 Hz beep, reused after each Q1-Q8 question.",
        "review_reason": "Source asset is kept; verify its natural head and tail in the new standalone encode.",
    },
    {
        "id": "part1.end_q01_to_q08",
        "category": "part1",
        "file": "part1/end-q01-to-q08.m4a",
        "start_ms": 261241,
        "end_ms": 263695,
        "source_asset": "hskk3_part2_q9_start.m4a",
        "spoken_text_zh": "第一到八题结束。",
        "function": "End Part 1.",
        "review_reason": "Split from the old Part 2 opening clip at a source silence.",
    },
    {
        "id": "part2.opening_instructions_start_q09_to_q13",
        "category": "part2",
        "file": "part2/start-q09-to-q13.m4a",
        "start_ms": 264714,
        "end_ms": 268495,
        "source_asset": "hskk3_part2_q9_start.m4a",
        "spoken_text_zh": "现在开始第九到十三题。",
        "function": "Open Part 2 and identify Q9-Q13.",
        "review_reason": "Split at a source pause; verify if the first words also include a section title.",
    },
    {
        "id": "part2.instructions_each_has_picture",
        "category": "part2",
        "file": "part2/each-question-has-picture.m4a",
        "start_ms": 269397,
        "end_ms": 272635,
        "source_asset": "hskk3_part2_q9_start.m4a",
        "spoken_text_zh": "每题你会看到一张图片。",
        "function": "Explain that a picture is shown for each question.",
        "review_reason": "Split at a source pause; listen for exact phrase and clean edges.",
    },
    {
        "id": "part2.instructions_speak_about_picture",
        "category": "part2",
        "file": "part2/speak-about-picture.m4a",
        "start_ms": 273513,
        "end_ms": 276364,
        "source_asset": "hskk3_part2_q9_start.m4a",
        "spoken_text_zh": "请根据图片说一句话。",
        "function": "Explain the picture speaking task.",
        "review_reason": "Split at a source pause; listen for exact phrase and clean edges.",
    },
    {
        "id": "part2.start_q09",
        "category": "part2",
        "file": "part2/start-q09.m4a",
        "start_ms": 277369,
        "end_ms": 279964,
        "source_asset": "hskk3_part2_q9_start.m4a",
        "spoken_text_zh": "现在开始第九题。",
        "function": "Start Q9 after the Part 2 instructions.",
        "review_reason": "Split at a source pause; keep in sequence after Part 2 instructions.",
    },
    {
        "id": "part2.end_q09",
        "category": "part2",
        "file": "part2/end-q09.m4a",
        "start_ms": 295097,
        "end_ms": 296770,
        "source_asset": "hskk3_q9_end_q10_start.m4a",
        "spoken_text_zh": "第九题结束。",
        "function": "End the Q9 response window.",
        "review_reason": "Split the old Q9/Q10 compound clip at a detected pause.",
    },
    {
        "id": "part2.start_q10",
        "category": "part2",
        "file": "part2/start-q10.m4a",
        "start_ms": 297461,
        "end_ms": 300210,
        "source_asset": "hskk3_q9_end_q10_start.m4a",
        "spoken_text_zh": "现在开始第十题。",
        "function": "Start Q10.",
        "review_reason": "Split the old Q9/Q10 compound clip at a detected pause.",
    },
    {
        "id": "part2.end_q10",
        "category": "part2",
        "file": "part2/end-q10.m4a",
        "start_ms": 315325,
        "end_ms": 317197,
        "source_asset": "hskk3_q10_end_q11_start.m4a",
        "spoken_text_zh": "第十题结束。",
        "function": "End the Q10 response window.",
        "review_reason": "Split the old Q10/Q11 compound clip at a detected pause.",
    },
    {
        "id": "part2.start_q11",
        "category": "part2",
        "file": "part2/start-q11.m4a",
        "start_ms": 317873,
        "end_ms": 320772,
        "source_asset": "hskk3_q10_end_q11_start.m4a",
        "spoken_text_zh": "现在开始第十一题。",
        "function": "Start Q11.",
        "review_reason": "Split the old Q10/Q11 compound clip at a detected pause.",
    },
    {
        "id": "part2.end_q11",
        "category": "part2",
        "file": "part2/end-q11.m4a",
        "start_ms": 335820,
        "end_ms": 337873,
        "source_asset": "hskk3_q11_end_q12_start.m4a",
        "spoken_text_zh": "第十一题结束。",
        "function": "End the Q11 response window.",
        "review_reason": "Split the old Q11/Q12 compound clip at a detected pause.",
    },
    {
        "id": "part2.start_q12",
        "category": "part2",
        "file": "part2/start-q12.m4a",
        "start_ms": 338628,
        "end_ms": 341609,
        "source_asset": "hskk3_q11_end_q12_start.m4a",
        "spoken_text_zh": "现在开始第十二题。",
        "function": "Start Q12.",
        "review_reason": "Split the old Q11/Q12 compound clip at a detected pause.",
    },
    {
        "id": "part2.end_q12",
        "category": "part2",
        "file": "part2/end-q12.m4a",
        "start_ms": 356734,
        "end_ms": 358708,
        "source_asset": "hskk3_q12_end_q13_start.m4a",
        "spoken_text_zh": "第十二题结束。",
        "function": "End the Q12 response window.",
        "review_reason": "Split the old Q12/Q13 compound clip at a detected pause.",
    },
    {
        "id": "part2.start_q13",
        "category": "part2",
        "file": "part2/start-q13.m4a",
        "start_ms": 359534,
        "end_ms": 362521,
        "source_asset": "hskk3_q12_end_q13_start.m4a",
        "spoken_text_zh": "现在开始第十三题。",
        "function": "Start Q13.",
        "review_reason": "Split the old Q12/Q13 compound clip at a detected pause.",
    },
    {
        "id": "part3.end_q13",
        "category": "part3",
        "file": "part3/end-q13.m4a",
        "start_ms": 377456,
        "end_ms": 379312,
        "source_asset": "hskk3_q13_end_q14_prepare_REVIEW.m4a",
        "spoken_text_zh": "第十三题结束。",
        "function": "End the Q13 response window.",
        "review_reason": "Split the old REVIEW compound clip at a detected pause; listen for clean phrase edges.",
    },
    {
        "id": "part3.prepare_q14_start",
        "category": "part3",
        "file": "part3/prepare-q14-start.m4a",
        "start_ms": 379885,
        "end_ms": 382873,
        "source_asset": "hskk3_q13_end_q14_prepare_REVIEW.m4a",
        "spoken_text_zh": "现在开始准备第十四题。",
        "function": "Start Q14 preparation.",
        "review_reason": "Split the old REVIEW compound clip at a detected pause; user listening still required.",
    },
    {
        "id": "part3.prepare_q14_paper_outline",
        "category": "part3",
        "file": "part3/prepare-q14-paper-outline.m4a",
        "start_ms": 383170,
        "end_ms": 386470,
        "source_asset": "hskk3_q13_end_q14_prepare_REVIEW.m4a",
        "spoken_text_zh": "可以在试卷上写提纲。",
        "function": "Tell the candidate they may write an outline on the test paper.",
        "review_reason": "Split at short source pauses; listen for exact phrase and clean edges.",
    },
    {
        "id": "part3.prepare_q14_three_minutes",
        "category": "part3",
        "file": "part3/prepare-q14-three-minutes.m4a",
        "start_ms": 386745,
        "end_ms": 389545,
        "source_asset": "hskk3_q13_end_q14_prepare_REVIEW.m4a",
        "spoken_text_zh": "准备时间为三分钟。",
        "function": "Announce the Q14 preparation duration.",
        "review_reason": "Split the old REVIEW compound clip at a detected pause; user listening still required.",
    },
    {
        "id": "part3.prepare_q14_end",
        "category": "part3",
        "file": "part3/prepare-q14-end.m4a",
        "start_ms": 570049,
        "end_ms": 571969,
        "source_asset": "hskk3_q14_answer_start.m4a",
        "spoken_text_zh": "准备时间结束。",
        "function": "Announce that Q14 preparation has ended.",
        "review_reason": "Split the old compound clip at a detected pause; listen for clean onset/tail.",
    },
    {
        "id": "part3.start_q14_answer",
        "category": "part3",
        "file": "part3/start-q14-answer.m4a",
        "start_ms": 572546,
        "end_ms": 575652,
        "source_asset": "hskk3_q14_answer_start.m4a",
        "spoken_text_zh": "现在开始回答第十四题。",
        "function": "Start the Q14 response window.",
        "review_reason": "Split the old compound clip at a detected pause; listen for clean onset/tail.",
    },
    {
        "id": "part3.end_q14",
        "category": "part3",
        "file": "part3/end-q14.m4a",
        "start_ms": 665672,
        "end_ms": 667609,
        "source_asset": "hskk3_q14_end_q15_prepare_REVIEW.m4a",
        "spoken_text_zh": "第十四题结束。",
        "function": "End the Q14 response window.",
        "review_reason": "Split the old REVIEW compound clip at a detected pause; confirm no sample-question audio.",
    },
    {
        "id": "part3.prepare_q15_start",
        "category": "part3",
        "file": "part3/prepare-q15-start.m4a",
        "start_ms": 668315,
        "end_ms": 671588,
        "source_asset": "hskk3_q14_end_q15_prepare_REVIEW.m4a",
        "spoken_text_zh": "现在开始准备第十五题。",
        "function": "Start Q15 preparation.",
        "review_reason": "Split the old REVIEW compound clip at a detected pause; confirm no sample-question audio.",
    },
    {
        "id": "part3.prepare_q15_paper_outline",
        "category": "part3",
        "file": "part3/prepare-q15-paper-outline.m4a",
        "start_ms": 672391,
        "end_ms": 675584,
        "source_asset": "hskk3_q14_end_q15_prepare_REVIEW.m4a",
        "spoken_text_zh": "可以在试卷上写提纲。",
        "function": "Tell the candidate they may write an outline on the test paper.",
        "review_reason": "Split at the source pause; confirm the combined phrase is complete.",
    },
    {
        "id": "part3.prepare_q15_three_minutes",
        "category": "part3",
        "file": "part3/prepare-q15-three-minutes.m4a",
        "start_ms": 675836,
        "end_ms": 678714,
        "source_asset": "hskk3_q14_end_q15_prepare_REVIEW.m4a",
        "spoken_text_zh": "准备时间为三分钟。",
        "function": "Announce the Q15 preparation duration.",
        "review_reason": "Split the old REVIEW compound clip at a detected pause; confirm no sample-question audio.",
    },
    {
        "id": "part3.prepare_q15_end",
        "category": "part3",
        "file": "part3/prepare-q15-end.m4a",
        "start_ms": 859166,
        "end_ms": 861193,
        "source_asset": "hskk3_q15_answer_start.m4a",
        "spoken_text_zh": "准备时间结束。",
        "function": "Announce that Q15 preparation has ended.",
        "review_reason": "Split the old compound clip at a detected pause; listen for clean onset/tail.",
    },
    {
        "id": "part3.start_q15_answer",
        "category": "part3",
        "file": "part3/start-q15-answer.m4a",
        "start_ms": 862065,
        "end_ms": 865350,
        "source_asset": "hskk3_q15_answer_start.m4a",
        "spoken_text_zh": "现在开始回答第十五题。",
        "function": "Start the Q15 response window.",
        "review_reason": "Split the old compound clip at a detected pause; listen for clean onset/tail.",
    },
    {
        "id": "outro.exam_end_and_thanks_review",
        "category": "outro",
        "file": "outro/exam-end-and-thanks-review.m4a",
        "start_ms": 955459,
        "end_ms": 960247,
        "source_asset": "hskk3_q15_end_outro.m4a",
        "spoken_text_zh": "好，考试现在结束。谢谢你！",
        "function": "End the exam and thank the candidate.",
        "review_reason": "The final clip may also include the Q15 end cue; no inner cut is made without clearer boundary evidence.",
    },
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path: Path, value: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp_path.replace(path)


def _load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _relative_posix(path: Path, root: Path) -> str:
    return PurePosixPath(path.relative_to(root).as_posix()).as_posix()


def _decode_source_pcm(source_path: Path) -> AudioSegment:
    ffmpeg = _resolve_hskk_ffmpeg()
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostats", "-i", str(source_path), "-f", "s16le",
         "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "1", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if result.returncode or not result.stdout:
        raise RuntimeError(f"Không decode được MP3 nguồn fixed assets: {result.stderr.decode(errors='replace')[-400:]}")
    return AudioSegment(data=result.stdout, sample_width=2, frame_rate=48000, channels=1)


def _natural_edges_ms(segment: AudioSegment) -> Tuple[int, int]:
    if not len(segment) or not segment.rms:
        return len(segment), 0
    from pydub.silence import detect_nonsilent

    regions = detect_nonsilent(segment, min_silence_len=80, silence_thresh=-45, seek_step=5)
    if not regions:
        return 0, 0
    return int(regions[0][0]), max(0, len(segment) - int(regions[-1][1]))


def _assert_audio_profile(metadata: Dict[str, Any], *, label: str) -> None:
    if metadata.get("codec") != "aac" or str(metadata.get("profile", "")).casefold() not in {"lc", "aac lc"}:
        raise RuntimeError(f"{label}: cần AAC-LC, nhận {metadata.get('codec')}/{metadata.get('profile')}.")
    if metadata.get("sample_rate_hz") != 48000 or metadata.get("channels") != 1:
        raise RuntimeError(f"{label}: cần 48 kHz mono, nhận {metadata.get('sample_rate_hz')} Hz/{metadata.get('channels')} ch.")
    bitrate = metadata.get("bitrate_bps")
    if bitrate is None or abs(int(bitrate) - PACKAGE_BITRATE_KBPS * 1000) > 8000:
        raise RuntimeError(f"{label}: bitrate không đạt xấp xỉ 96 kbps ({bitrate}).")


def _verified_copy(source: Path, destination: Path) -> Tuple[bool, str]:
    source_hash = _sha256(source)
    if destination.exists():
        if _sha256(destination) != source_hash:
            raise FileExistsError(f"Không ghi đè file khác nội dung: {destination}")
        return True, source_hash
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    if _sha256(destination) != source_hash:
        raise IOError(f"Hash sai sau khi copy đáp án: {destination}")
    return False, source_hash


def _fixed_manifest_path(root: Path) -> Path:
    return root / "fixed_assets" / "manifest.json"


def _emit_fixed_assets(
    package_root: Path,
    source_audio_path: Path,
    asset_zip_path: Path,
    *,
    progress_callback=None,
) -> Dict[str, Any]:
    fixed_root = package_root / "fixed_assets"
    manifest_path = fixed_root / "manifest.json"
    if manifest_path.is_file():
        prior = _load_json(manifest_path)
        source_hash = _sha256(source_audio_path)
        if prior.get("source_mp3", {}).get("sha256") == source_hash:
            file_records = prior.get("assets", [])
            if all((fixed_root / item["relative_path"]).is_file()
                   and _sha256(fixed_root / item["relative_path"]) == item.get("sha256")
                   for item in file_records):
                return {"manifest": prior, "manifest_file": _relative_posix(manifest_path, package_root), "skipped": True}
        raise FileExistsError(f"Fixed assets đã tồn tại nhưng khác nội dung/hash: {fixed_root}")
    if fixed_root.exists() and any(fixed_root.iterdir()):
        raise FileExistsError(f"Không ghi đè fixed assets chưa có manifest: {fixed_root}")

    archive_report = inspect_hskk3_asset_archive(asset_zip_path, source_audio_path)
    if not archive_report.get("inventory_ok") or archive_report.get("zip_test") != "PASS":
        raise ValueError("ZIP fixed assets REVIEW không qua CRC/inventory; không tạo bộ mới.")
    if not archive_report.get("source_audio_hash_matches_manifest"):
        raise ValueError("MP3 nguồn không khớp source hash của manifest REVIEW.")
    if not archive_report.get("asset_hashes_ok") or not archive_report.get("asset_durations_ok"):
        raise ValueError("Manifest/README cũ không qua kiểm tra hash/thời lượng.")
    if _sha256(source_audio_path) != archive_report.get("source_audio_sha256"):
        raise ValueError("Source MP3 hash khác với lần audit trước.")

    source_pcm = _decode_source_pcm(source_audio_path)
    if SAMPLE_QUESTION_CUT_MS[0] < SAMPLE_QUESTION_CUT_MS[1]:
        for cut in FIXED_ASSET_CUTS:
            if cut["start_ms"] < SAMPLE_QUESTION_CUT_MS[1] and cut["end_ms"] > SAMPLE_QUESTION_CUT_MS[0]:
                raise ValueError(f"Fixed asset {cut['id']} giao với câu Q1 riêng của MP3 mẫu.")

    assets: List[Dict[str, Any]] = []
    skipped = 0
    for index, cut in enumerate(FIXED_ASSET_CUTS, start=1):
        start_ms = int(cut["start_ms"])
        end_ms = int(cut["end_ms"])
        if start_ms < 0 or end_ms <= start_ms or end_ms > len(source_pcm):
            raise ValueError(f"Source cut không hợp lệ cho {cut['id']}: {start_ms}–{end_ms} ms.")
        relative_path = PurePosixPath(cut["file"])
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise ValueError(f"Fixed asset path phải relative: {cut['file']}")
        output_path = fixed_root.joinpath(*relative_path.parts)
        source_segment = _as_hskk_pcm(source_pcm[start_ms:end_ms])
        head_ms, tail_ms = _natural_edges_ms(source_segment)
        if output_path.exists():
            raise FileExistsError(f"Fixed asset tồn tại nhưng chưa có matching manifest: {output_path}")
        metadata = _export_hskk_m4a(source_segment, output_path, PACKAGE_BITRATE_KBPS)
        _assert_audio_profile(metadata, label=cut["id"])
        levels = _measure_audio_levels(output_path)
        if levels.get("true_peak_dbtp") is not None and float(levels["true_peak_dbtp"]) > -1.0:
            raise RuntimeError(f"Fixed asset true peak vượt -1 dBTP: {cut['id']} {levels['true_peak_dbtp']} dBTP")
        assets.append({
            "asset_id": cut["id"],
            "category": cut["category"],
            "relative_path": relative_path.as_posix(),
            "spoken_text_zh": cut["spoken_text_zh"],
            "function": cut["function"],
            "source_mp3_cut": {
                "source_asset_label": cut["source_asset"],
                "start_ms": start_ms,
                "end_ms": end_ms,
                "start_seconds": round(start_ms / 1000, 3),
                "end_seconds": round(end_ms / 1000, 3),
            },
            "duration_ms": int(metadata["duration_ms"]),
            "source_pcm_duration_ms": end_ms - start_ms,
            "natural_head_ms": head_ms,
            "natural_tail_ms": tail_ms,
            "codec": "AAC-LC",
            "bitrate_bps": metadata.get("bitrate_bps"),
            "sample_rate_hz": metadata.get("sample_rate_hz"),
            "channels": metadata.get("channels"),
            "true_peak_dbtp": levels.get("true_peak_dbtp"),
            "sha256": _sha256(output_path),
            "cut_review_status": "LISTENING_REQUIRED",
            "review_reason": cut["review_reason"],
        })
        if progress_callback:
            progress_callback(f"Fixed asset {index}/{len(FIXED_ASSET_CUTS)}: {cut['id']}")

    manifest = {
        "schema_version": PACKAGE_SCHEMA_VERSION,
        "level": PACKAGE_LEVEL,
        "package_role": "shared_fixed_assets",
        "status": "REVIEW_CANDIDATE_USER_LISTENING_REQUIRED",
        "production_batch_approved": False,
        "source_mp3": {
            "file_name": source_audio_path.name,
            "sha256": _sha256(source_audio_path),
            "duration_source_ms": len(source_pcm),
            "source_format": "MP3 320 kbps, 44.1 kHz stereo; decoded once to 48 kHz mono PCM for these cuts",
        },
        "review_zip": {
            "file_name": asset_zip_path.name,
            "sha256": _sha256(asset_zip_path),
            "readme_and_manifest_loaded": True,
            "archive_audio_used_as_cut_source": False,
        },
        "audio_profile": {
            "container": "m4a",
            "codec": "AAC-LC",
            "bitrate_kbps": PACKAGE_BITRATE_KBPS,
            "sample_rate_hz": 48000,
            "channels": 1,
            "source_transcode_count": 1,
        },
        "sample_specific_question_exclusion": {
            "source_interval_ms": list(SAMPLE_QUESTION_CUT_MS),
            "excluded_from_all_fixed_cuts": True,
            "reason": "Google speech recognition heard the sample-only Q1 sentence immediately after the old intro cut; that source interval is deliberately not packaged.",
        },
        "asset_count": len(assets),
        "assets": assets,
        "review_table": [
            {
                "old_asset": cut["source_asset"],
                "content_zh": cut["spoken_text_zh"],
                "source_start_ms": cut["start_ms"],
                "source_end_ms": cut["end_ms"],
                "new_asset_id": cut["id"],
                "new_relative_path": cut["file"],
                "function": cut["function"],
                "natural_head_ms": assets[index]["natural_head_ms"],
                "natural_tail_ms": assets[index]["natural_tail_ms"],
                "manual_review_required": True,
                "review_reason": cut["review_reason"],
            }
            for index, cut in enumerate(FIXED_ASSET_CUTS)
        ],
    }
    _write_json(manifest_path, manifest)
    return {"manifest": manifest, "manifest_file": _relative_posix(manifest_path, package_root), "skipped": skipped}


def _select_exam(validation_report: Dict[str, Any], exam_number: int) -> Tuple[str, Dict[str, Any]]:
    matches = [
        (code, data) for code, data in validation_report.get("exams", {}).items()
        if int(data.get("exam_number", 0)) == int(exam_number)
    ]
    if len(matches) != 1:
        raise ValueError(f"Không tìm thấy duy nhất đề HSKK3-{int(exam_number):03d} trong parser report.")
    code, data = matches[0]
    if len(data.get("questions", [])) != 15:
        raise ValueError("Mỗi đề HSKK3 cần đúng 15 câu.")
    return code, data


def available_hskk3_exam_numbers(validation_report: Dict[str, Any]) -> Tuple[int, ...]:
    """Return distinct validated exam ordinals for the single-exam UI selector."""
    numbers = sorted(
        int(data.get("exam_number", 0))
        for data in validation_report.get("exams", {}).values()
    )
    if not numbers or any(number < 1 or number > 30 for number in numbers):
        return ()
    if len(numbers) != len(set(numbers)):
        return ()
    return tuple(numbers)


def _approved_answer_sources(validation_report: Dict[str, Any]) -> Tuple[Dict[int, Dict[str, Any]], Dict[str, Any]]:
    if not APPROVED_GOLDEN_REPORT.is_file():
        raise FileNotFoundError(f"Không thấy report của audio đáp án đã duyệt: {APPROVED_GOLDEN_REPORT.name}")
    report = _load_json(APPROVED_GOLDEN_REPORT)
    answer_audio = report.get("answer_audio") or {}
    if report.get("status") != "GOLDEN_EXPERIMENTAL" or answer_audio.get("status") != "GOLDEN_EXPERIMENTAL":
        raise ValueError("Nguồn đáp án không phải golden HSKK3 hiện hành.")
    if answer_audio.get("exam_number") != 1 or float(answer_audio.get("speed", -1)) != APPROVED_ANSWER_SPEED:
        raise ValueError("Nguồn đáp án cá nhân không khớp tốc độ đã duyệt 1.00x.")
    if answer_audio.get("engine") != HSKK3_GOOGLE_ENGINE or answer_audio.get("bitrate_kbps") != PACKAGE_BITRATE_KBPS:
        raise ValueError("Profile nguồn đáp án đã thay đổi so với golden được duyệt.")
    if answer_audio.get("answer_source_sha256") != validation_report["answer_source"]["sha256"]:
        raise ValueError("Excel đáp án hiện tại khác nguồn đã dùng cho audio đáp án được duyệt.")
    items = answer_audio.get("individual_files") or []
    if len(items) != 15:
        raise ValueError("Golden đáp án cần đúng 15 file riêng từng câu.")
    by_question = {int(item["question_number"]): item for item in items}
    if set(by_question) != set(range(1, 16)):
        raise ValueError("Golden đáp án bị thiếu hoặc trùng số câu.")
    root = APPROVED_GOLDEN_REPORT.parent
    sources: Dict[int, Dict[str, Any]] = {}
    for number, item in by_question.items():
        source = BASE_DIR / item["output_file"]
        if not source.is_file():
            # Some older report entries are relative to the golden directory.
            source = root / "answers" / Path(item["output_file"]).name
        if not source.is_file():
            raise FileNotFoundError(f"Thiếu đáp án đã duyệt Q{number:02d}.")
        expected = next(
            row for row in answer_audio.get("question_voice_mapping", [])
            if int(row["question_number"]) == number
        )
        if item.get("voice") != expected.get("voice_id") or abs(float(item.get("gain_db", 0)) - float(expected.get("gain_db", 0))) > 0.01:
            raise ValueError(f"Voice/gain audio đáp án Q{number:02d} khác profile đã duyệt.")
        answer_text = _question_by_number(validation_report, 1, number).get("answer_text")
        if item.get("source_text") != answer_text:
            raise ValueError(f"Text audio đáp án Q{number:02d} không khớp Excel hiện tại.")
        expected_cache_name = f"{_pcm_cache_key(answer_text, engine=HSKK3_GOOGLE_ENGINE, voice=item['voice'], speed=APPROVED_ANSWER_SPEED)}.wav"
        if Path(str(item.get("cache_file") or "")).name != expected_cache_name:
            raise ValueError(f"PCM cache của đáp án Q{number:02d} không chứng minh tốc độ 1.00x.")
        metadata = _ffprobe_audio(source)
        _assert_audio_profile(metadata, label=f"Approved answer Q{number:02d}")
        levels = _measure_audio_levels(source)
        if levels.get("true_peak_dbtp") is not None and float(levels["true_peak_dbtp"]) > -1.0:
            raise ValueError(f"True peak đáp án Q{number:02d} vượt -1 dBTP.")
        sources[number] = {"path": source, "report": item, "metadata": metadata, "levels": levels}
    return sources, answer_audio


def _question_by_number(validation_report: Dict[str, Any], exam_number: int, question_number: int) -> Dict[str, Any]:
    _, exam = _select_exam(validation_report, exam_number)
    return next(item for item in exam["questions"] if int(item["question_number"]) == int(question_number))


def _load_exam_voice_gains() -> Dict[str, float]:
    report = _load_json(APPROVED_GOLDEN_REPORT)
    exam_audio = report.get("exam_audio") or {}
    calibration = exam_audio.get("voice_gain_calibration") or {}
    result = {}
    for gender in ("FEMALE", "MALE"):
        item = calibration.get(gender) or {}
        if item.get("voice_id") != (HSKK3_FEMALE_VOICE if gender == "FEMALE" else HSKK3_MALE_VOICE):
            raise ValueError(f"Gain HSKK3 {gender} không khớp voice profile đã duyệt.")
        result[gender] = float(item["applied_gain_db"])
    return result


def _make_question_audio(
    exam_data: Dict[str, Any],
    exam_dir: Path,
    *,
    tts_provider,
    progress_callback=None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    cache_dir = BASE_DIR / "AppData" / "hskk30_audio_cache" / "pcm" / HSKK3_AUDIO_PROFILE["cache_profile"]
    gains = _load_exam_voice_gains()
    records: List[Dict[str, Any]] = []
    counts = {"cache_reused": 0, "cache_new": 0, "unique_tts_calls": 0}
    questions_dir = exam_dir / "questions"
    questions_dir.mkdir(parents=True, exist_ok=True)
    for number in (*range(1, 9), 14, 15):
        item = next(q for q in exam_data["questions"] if int(q["question_number"]) == number)
        text = str(item.get("exam_text") or "").strip()
        if not text:
            raise ValueError(f"Thiếu nội dung câu hỏi trong Excel đề Q{number:02d}.")
        gender = hskk3_question_gender(number)
        voice = HSKK3_FEMALE_VOICE if gender == "FEMALE" else HSKK3_MALE_VOICE
        segment, reused, cache_file = _synthesize_pcm_segment(
            text,
            engine=HSKK3_GOOGLE_ENGINE,
            voice=voice,
            speed=QUESTION_SPEED,
            cache_dir=cache_dir,
            tts_provider=tts_provider,
        )
        counts["cache_reused" if reused else "cache_new"] += 1
        counts["unique_tts_calls"] += 0 if reused else 1
        segment = _as_hskk_pcm(segment).apply_gain(gains[gender])
        output_path = questions_dir / f"q{number:02d}.m4a"
        if output_path.exists():
            raise FileExistsError(f"Questions output đã tồn tại; không ghi đè: {output_path}")
        metadata = _export_hskk_m4a(segment, output_path, PACKAGE_BITRATE_KBPS)
        _assert_audio_profile(metadata, label=f"Question Q{number:02d}")
        levels = _measure_audio_levels(output_path)
        if levels.get("true_peak_dbtp") is not None and float(levels["true_peak_dbtp"]) > -1.0:
            raise RuntimeError(f"True peak question Q{number:02d} vượt -1 dBTP.")
        head_ms, tail_ms = _natural_edges_ms(segment)
        records.append({
            "question_number": number,
            "relative_path": f"questions/q{number:02d}.m4a",
            "source_text": text,
            "voice_id": voice,
            "gender": gender,
            "speed": QUESTION_SPEED,
            "gain_db": gains[gender],
            "engine": HSKK3_GOOGLE_ENGINE,
            "cache_profile": HSKK3_AUDIO_PROFILE["cache_profile"],
            "cache_reused": reused,
            "cache_file_sha256": _sha256(Path(cache_file)) if cache_file and Path(cache_file).is_file() else None,
            "duration_ms": int(metadata["duration_ms"]),
            "natural_head_ms": head_ms,
            "natural_tail_ms": tail_ms,
            "codec": "AAC-LC",
            "bitrate_bps": metadata.get("bitrate_bps"),
            "sample_rate_hz": metadata.get("sample_rate_hz"),
            "channels": metadata.get("channels"),
            "true_peak_dbtp": levels.get("true_peak_dbtp"),
            "sha256": _sha256(output_path),
            "play_in_mock_exam": number not in (14, 15),
            "use_in_practice": True,
        })
        if progress_callback:
            progress_callback(f"Question Q{number:02d}: {'PCM cache' if reused else 'Google TTS mới'}")
    return records, {"gain_db_by_gender": gains, **counts}


def _copy_answers(
    answer_sources: Dict[int, Dict[str, Any]],
    exam_dir: Path,
    *,
    progress_callback=None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    answer_dir = exam_dir / "answers"
    answer_dir.mkdir(parents=True, exist_ok=True)
    records: List[Dict[str, Any]] = []
    skipped = 0
    for number in range(1, 16):
        source_info = answer_sources[number]
        source = source_info["path"]
        destination = answer_dir / f"q{number:02d}.m4a"
        existed, digest = _verified_copy(source, destination)
        skipped += int(existed)
        report_item = source_info["report"]
        metadata = source_info["metadata"]
        records.append({
            "question_number": number,
            "relative_path": f"answers/q{number:02d}.m4a",
            "source_text": report_item["source_text"],
            "voice_id": report_item["voice"],
            "gender": report_item["gender"],
            "speed": APPROVED_ANSWER_SPEED,
            "gain_db": report_item["gain_db"],
            "engine": HSKK3_GOOGLE_ENGINE,
            "copied_without_reencode": True,
            "cache_reused": True,
            "duration_ms": round(float(metadata["duration_seconds"]) * 1000),
            "codec": "AAC-LC",
            "bitrate_bps": metadata.get("bitrate_bps"),
            "sample_rate_hz": metadata.get("sample_rate_hz"),
            "channels": metadata.get("channels"),
            "true_peak_dbtp": source_info["levels"].get("true_peak_dbtp"),
            "sha256": digest,
            "play_in_mock_exam": False,
        })
        if progress_callback:
            progress_callback(f"Answer Q{number:02d}: copy nguyên bản, không encode lại")
    return records, {"files_reused": skipped, "files_copied": len(records) - skipped, "source_speed": APPROVED_ANSWER_SPEED}


def _make_answer_audio(
    validation_report: Dict[str, Any],
    exam_number: int,
    exam_dir: Path,
    *,
    tts_provider,
    progress_callback=None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Synthesize one selected workbook's answers, retaining the approved AAC profile."""
    with tempfile.TemporaryDirectory(prefix=f"hskk3-{exam_number:03d}-answers-") as temporary:
        answer_report = build_hskk3_answers(
            validation_report,
            temporary,
            engine=HSKK3_GOOGLE_ENGINE,
            voice=HSKK3_FEMALE_VOICE,
            speed=APPROVED_ANSWER_SPEED,
            bitrate_kbps=PACKAGE_BITRATE_KBPS,
            tts_provider=tts_provider,
            export_combined=False,
            export_questions=True,
            exam_number=exam_number,
            progress_callback=progress_callback,
        )
        answers_dir = exam_dir / "answers"
        answers_dir.mkdir(parents=True, exist_ok=True)
        records: List[Dict[str, Any]] = []
        for item in answer_report.get("individual_files", []):
            number = int(item["question_number"])
            source = Path(item["output_file"])
            destination = answers_dir / f"q{number:02d}.m4a"
            if destination.exists():
                raise FileExistsError(f"Answers output đã tồn tại; không ghi đè: {destination}")
            shutil.copyfile(source, destination)
            report_question = _question_by_number(validation_report, exam_number, number)
            metadata = _ffprobe_audio(destination)
            _assert_audio_profile(metadata, label=f"Answer Q{number:02d}")
            levels = _measure_audio_levels(destination)
            if levels.get("true_peak_dbtp") is not None and float(levels["true_peak_dbtp"]) > -1.0:
                raise RuntimeError(f"True peak đáp án Q{number:02d} vượt -1 dBTP.")
            records.append({
                "question_number": number,
                "relative_path": f"answers/q{number:02d}.m4a",
                "source_text": report_question["answer_text"],
                "voice_id": item["voice"],
                "gender": item["gender"],
                "speed": APPROVED_ANSWER_SPEED,
                "gain_db": item["gain_db"],
                "engine": HSKK3_GOOGLE_ENGINE,
                "copied_without_reencode": True,
                "cache_reused": bool(item.get("cache_reused")),
                "duration_ms": round(float(metadata["duration_seconds"]) * 1000),
                "codec": "AAC-LC",
                "bitrate_bps": metadata.get("bitrate_bps"),
                "sample_rate_hz": metadata.get("sample_rate_hz"),
                "channels": metadata.get("channels"),
                "true_peak_dbtp": levels.get("true_peak_dbtp"),
                "sha256": _sha256(destination),
                "play_in_mock_exam": False,
            })
        if len(records) != 15 or sorted(item["question_number"] for item in records) != list(range(1, 16)):
            raise RuntimeError("Không tạo được đủ 15 audio đáp án cho đề đã chọn.")
        counts = answer_report.get("answer_cache") or {}
        return records, {
            "files_reused": 0,
            "files_copied": 0,
            "files_generated": len(records),
            "approved_files_copied": 0,
            "source_speed": APPROVED_ANSWER_SPEED,
            "tts_new_calls": int(answer_report.get("unique_tts_requests", 0)),
            "cache_reused": int(counts.get("reused_segments", 0)),
        }


def _fixed_asset_lookup(manifest: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    return {item["asset_id"]: item for item in (manifest or {}).get("assets", [])}


def _build_exam_events(
    question_records: List[Dict[str, Any]],
    fixed_manifest: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    fixed = _fixed_asset_lookup(fixed_manifest)
    questions = {int(item["question_number"]): item for item in question_records}
    events: List[Dict[str, Any]] = []

    def asset_event(asset_id: str, event_id: str, *, question_number=None) -> None:
        record = fixed.get(asset_id)
        events.append({
            "event_id": event_id,
            "event_type": "play_fixed_asset",
            "asset_id": asset_id,
            "asset_path": f"../fixed_assets/{record['relative_path']}" if record else None,
            "duration_ms": record.get("duration_ms") if record else None,
            "question_number": question_number,
            "available": record is not None,
        })

    def timer(event_id: str, ms: int, *, question_number: int, timer_kind: str, reference_active_to_active_ms=None) -> None:
        events.append({
            "event_id": event_id,
            "event_type": "countdown",
            "question_number": question_number,
            "timer_kind": timer_kind,
            "display_countdown_ms": ms,
            "reference_active_to_active_ms": reference_active_to_active_ms,
            "audio_silence_asset": None,
        })

    for asset_id in (
        "intro.opening_music_or_lead_review",
        "intro.opening_greeting_and_exam_overview_review",
    ):
        asset_event(asset_id, f"intro.{asset_id.rsplit('.', 1)[-1]}")
    for prompt_id, capture_kind in (
        ("intro.candidate_name_prompt", "candidate_name"),
        ("intro.candidate_nationality_prompt", "candidate_nationality"),
        ("intro.candidate_admission_number_prompt", "candidate_admission_number_last_five"),
    ):
        asset_event(prompt_id, prompt_id)
        events.append({
            "event_id": f"{prompt_id}.record_response",
            "event_type": "record_candidate_information",
            "field": capture_kind,
            "duration_ms": None,
            "timer_owner": "speaking_app",
        })
    for asset_id in (
        "part1.instructions_start_q01_to_q08",
        "part1.instructions_each_sentence",
        "part1.instructions_repeat_after_listening",
        "part1.start_q01_instruction_review",
    ):
        asset_event(asset_id, asset_id)

    for number in range(1, 9):
        if number > 1:
            asset_event(f"part1.question_number_q{number:02d}", f"q{number:02d}.number", question_number=number)
        question = questions.get(number)
        if question is not None:
            events.append({
                "event_id": f"q{number:02d}.question_audio",
                "event_type": "play_question_audio",
                "question_number": number,
                "audio_path": question["relative_path"],
                "duration_ms": question["duration_ms"],
                "spoken_text": question["source_text"],
                "voice_id": question["voice_id"],
                "speed": question["speed"],
            })
        timer(f"q{number:02d}.speech_to_beep", 2200, question_number=number, timer_kind="speech_end_to_beep")
        asset_event("part1.repeat_beep_original", f"q{number:02d}.original_beep", question_number=number)
        timer(
            f"q{number:02d}.repeat_window",
            11090 if number == 8 else 10580,
            question_number=number,
            timer_kind="candidate_repeat_after_beep",
            reference_active_to_active_ms=11090 if number == 8 else 10580,
        )
    asset_event("part1.end_q01_to_q08", "part1.end")

    for asset_id in (
        "part2.opening_instructions_start_q09_to_q13",
        "part2.instructions_each_has_picture",
        "part2.instructions_speak_about_picture",
    ):
        asset_event(asset_id, asset_id)
    for number in range(9, 14):
        if number > 9:
            asset_event(f"part2.end_q{number - 1:02d}", f"q{number - 1:02d}.end", question_number=number - 1)
        events.append({
            "event_id": f"q{number:02d}.display_image",
            "event_type": "display_question_image",
            "question_number": number,
            "image_path": None,
            "image_source": "provided_by_speaking_app_or_exam_content",
        })
        asset_event(f"part2.start_q{number:02d}", f"q{number:02d}.start", question_number=number)
        timer(
            f"q{number:02d}.response_window",
            15000,
            question_number=number,
            timer_kind="picture_speaking_countdown",
            reference_active_to_active_ms=15190,
        )
    asset_event("part3.end_q13", "q13.end")

    # The workbook question audio is available for practice only. The paper
    # prompts are not spoken by the supplied sample; mock-exam playback stays off.
    for number in (14, 15):
        asset_event("part3.prepare_q%d_start" % number, f"q{number:02d}.prepare.start", question_number=number)
        asset_event("part3.prepare_q%d_paper_outline" % number, f"q{number:02d}.prepare.outline", question_number=number)
        asset_event("part3.prepare_q%d_three_minutes" % number, f"q{number:02d}.prepare.duration_cue", question_number=number)
        timer(
            f"q{number:02d}.prepare_countdown",
            180000,
            question_number=number,
            timer_kind="preparation_countdown",
            reference_active_to_active_ms=180660 if number == 14 else 180610,
        )
        asset_event("part3.prepare_q%d_end" % number, f"q{number:02d}.prepare.end", question_number=number)
        asset_event("part3.start_q%d_answer" % number, f"q{number:02d}.response.start", question_number=number)
        timer(
            f"q{number:02d}.response_countdown",
            90000,
            question_number=number,
            timer_kind="spoken_response_countdown",
            reference_active_to_active_ms=90180 if number == 14 else 90190,
        )
        if number == 14:
            asset_event("part3.end_q14", "q14.response.end", question_number=number)
        else:
            asset_event("outro.exam_end_and_thanks_review", "q15.response.end_and_exam_outro", question_number=number)
    return events


def replay_hskk3_package(exam_root: str | Path, manifest: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Rebuild the scheduled exam sequence from manifest references, without a full mix."""
    root = Path(exam_root)
    manifest_data = manifest or _load_json(root / "manifest.json")
    events = manifest_data.get("exam_event_order") or []
    cursor_ms = 0
    replay: List[Dict[str, Any]] = []
    missing_paths: List[str] = []
    for event in events:
        item = dict(event)
        duration = item.get("duration_ms")
        if item.get("event_type") == "countdown":
            duration = item.get("display_countdown_ms")
        path_value = item.get("audio_path") or item.get("asset_path")
        if path_value:
            resolved = (root / path_value).resolve()
            package_root = root.parent.resolve()
            if not resolved.is_relative_to(package_root) or not resolved.is_file():
                missing_paths.append(str(path_value))
        if duration is None:
            item["schedule_start_ms"] = None
            item["schedule_end_ms"] = None
            item["schedule_duration_ms"] = None
        else:
            item["schedule_start_ms"] = cursor_ms
            cursor_ms += int(duration)
            item["schedule_end_ms"] = cursor_ms
            item["schedule_duration_ms"] = int(duration)
        replay.append(item)
    return {
        "event_count": len(events),
        "scheduled_duration_ms": cursor_ms,
        "events": replay,
        "missing_audio_paths": missing_paths,
        "question_audio_q09_q13_absent": all(
            not (root / "questions" / f"q{number:02d}.m4a").exists() for number in range(9, 14)
        ),
        "part3_question_mock_audio_off": all(
            not manifest_data["questions"][number - 1].get("play_question_in_mock_exam", True)
            for number in (14, 15)
        ),
    }


def build_hskk3_package(
    validation_report: Dict[str, Any],
    output_root: str | Path,
    *,
    mode: str,
    tts_provider,
    asset_zip_path: str | Path = HSKK3_DEFAULT_ASSET_ZIP,
    source_audio_path: str | Path = HSKK3_DEFAULT_SAMPLE_AUDIO,
    exam_numbers: Sequence[int] = (1,),
    progress_callback=None,
) -> Dict[str, Any]:
    """Create shared assets or one selected HSKK3 exam package."""
    if validation_report.get("status") != "PASS":
        raise ValueError("Parser-only validation của hai workbook phải PASS trước khi xuất.")
    if mode not in {"fixed_assets", "questions", "answers", "package"}:
        raise ValueError("Mode phải là fixed_assets, questions, answers hoặc package.")
    selected_numbers = sorted({int(value) for value in exam_numbers})
    if len(selected_numbers) != 1 or not 1 <= selected_numbers[0] <= 30:
        raise ValueError("Mỗi lần chỉ xuất một đề HSKK3 hợp lệ; batch nhiều đề vẫn khóa.")
    exam_number = selected_numbers[0]
    _select_exam(validation_report, exam_number)
    if HSKK3_AUDIO_PROFILE["production_batch_approved"]:
        raise ValueError("Trạng thái batch approval không được bật bởi profile trong giai đoạn golden.")
    if mode != "fixed_assets" and (not 0.5 <= QUESTION_SPEED <= 2.0 or PACKAGE_BITRATE_KBPS != 96):
        raise ValueError("HSKK3 package profile không khớp thông số đã duyệt.")

    package_root = Path(output_root)
    package_root.mkdir(parents=True, exist_ok=True)
    fixed_result = None
    if mode in {"fixed_assets", "package"}:
        fixed_result = _emit_fixed_assets(
            package_root,
            Path(source_audio_path),
            Path(asset_zip_path),
            progress_callback=progress_callback,
        )
    fixed_manifest_path = _fixed_manifest_path(package_root)
    fixed_manifest = _load_json(fixed_manifest_path) if fixed_manifest_path.is_file() else None
    if mode in {"questions", "answers"} and fixed_manifest is None:
        raise FileNotFoundError("Hãy xuất shared fixed assets trước, hoặc chọn mode package để tạo cùng lúc.")

    if mode == "fixed_assets":
        return {
            "status": "FIXED_ASSETS_REVIEW_CANDIDATE",
            "fixed_asset_count": len((fixed_result or {}).get("manifest", {}).get("assets", [])),
            "fixed_assets_manifest": (fixed_result or {}).get("manifest_file"),
            "fixed_asset_skipped": bool((fixed_result or {}).get("skipped")),
            "production_batch_approved": False,
        }

    exam_code, exam_data = _select_exam(validation_report, exam_number)
    exam_name = hskk3_exam_output_name(exam_number).removesuffix(".m4a")
    exam_root = package_root / exam_name
    if exam_root.exists() and (exam_root / "manifest.json").exists():
        existing = _load_json(exam_root / "manifest.json")
        if existing.get("exam_id") != exam_code or existing.get("exam_number") != exam_number:
            raise FileExistsError(f"Exam package đã tồn tại nhưng không khớp đề đã chọn: {exam_root}")
        if (existing.get("sources", {}).get("exam_workbook_sha256") != validation_report["exam_source"]["sha256"]
                or existing.get("sources", {}).get("answer_workbook_sha256") != validation_report["answer_source"]["sha256"]):
            raise FileExistsError(
                f"Package {exam_name} đã được tạo từ workbook khác; chọn thư mục output mới để tránh ghi đè."
            )
        existing_files = [
            p for folder in (exam_root / "questions", exam_root / "answers")
            for p in folder.glob("*.m4a") if folder.exists()
        ]
        if len(existing_files) == 25 and mode == "package":
            qa_path = exam_root / "qa-report.json"
            qa = _load_json(qa_path) if qa_path.exists() else {}
            return {"status": existing.get("status"), "manifest_file": f"{exam_name}/manifest.json", "qa_report_file": f"{exam_name}/qa-report.json", "skipped": True, **qa.get("summary", {})}
        raise FileExistsError("Package đã xuất dở hoặc mode khác; không ghi đè file hiện có.")
    if exam_root.exists() and any(exam_root.iterdir()):
        raise FileExistsError(f"Không ghi đè package HSKK3 chưa có manifest: {exam_root}")

    exam_root.mkdir(parents=True, exist_ok=True)
    question_records: List[Dict[str, Any]] = []
    answer_records: List[Dict[str, Any]] = []
    question_counts: Dict[str, Any] = {"cache_reused": 0, "cache_new": 0, "unique_tts_calls": 0}
    answer_counts: Dict[str, Any] = {"files_reused": 0, "files_copied": 0, "source_speed": APPROVED_ANSWER_SPEED}

    if mode in {"questions", "package"}:
        question_records, question_counts = _make_question_audio(
            exam_data, exam_root, tts_provider=tts_provider, progress_callback=progress_callback,
        )
    if mode in {"answers", "package"}:
        approved_answer_hash = None
        if exam_number == 1 and APPROVED_GOLDEN_REPORT.is_file():
            approved_report = _load_json(APPROVED_GOLDEN_REPORT)
            approved_answer_hash = (approved_report.get("answer_audio") or {}).get("answer_source_sha256")
        if exam_number == 1 and approved_answer_hash == validation_report["answer_source"]["sha256"]:
            answer_sources, _ = _approved_answer_sources(validation_report)
            answer_records, answer_counts = _copy_answers(
                answer_sources, exam_root, progress_callback=progress_callback,
            )
            answer_counts.update({"tts_new_calls": 0, "cache_reused": 0, "files_generated": 0,
                                  "approved_files_copied": len(answer_records)})
        else:
            answer_records, answer_counts = _make_answer_audio(
                validation_report, exam_number, exam_root,
                tts_provider=tts_provider, progress_callback=progress_callback,
            )

    question_by_number = {int(item["question_number"]): item for item in question_records}
    answer_by_number = {int(item["question_number"]): item for item in answer_records}
    question_manifest: List[Dict[str, Any]] = []
    for source in exam_data["questions"]:
        number = int(source["question_number"])
        question_record = question_by_number.get(number)
        answer_record = answer_by_number.get(number)
        has_question_audio = question_record is not None
        question_manifest.append({
            "question_number": number,
            "task_type": {1: "听后重复", 2: "看图说话", 3: "回答问题"}[int(source["part"])],
            "part_number": int(source["part"]),
            "question_text_from_exam_workbook": source.get("exam_text") or None,
            "answer_text_from_answer_workbook": source.get("answer_text"),
            "question_audio_path": question_record["relative_path"] if question_record else None,
            "answer_audio_path": answer_record["relative_path"] if answer_record else None,
            "question_audio_duration_ms": question_record["duration_ms"] if question_record else None,
            "answer_audio_duration_ms": answer_record["duration_ms"] if answer_record else None,
            "voice_id": question_record["voice_id"] if question_record else None,
            "question_speed": question_record["speed"] if question_record else None,
            "question_gain_db": question_record["gain_db"] if question_record else None,
            "answer_voice_id": answer_record["voice_id"] if answer_record else None,
            "answer_speed": answer_record["speed"] if answer_record else None,
            "answer_gain_db": answer_record["gain_db"] if answer_record else None,
            "prepare_time_ms": (180000 if number in (14, 15) else None),
            "response_time_ms": (90000 if number in (14, 15) else (15000 if 9 <= number <= 13 else None)),
            "timing_reference": (
                {"prepare_active_to_active_ms": 180660 if number == 14 else 180610,
                 "response_active_to_active_ms": 90180 if number == 14 else 90190}
                if number in (14, 15) else
                ({"response_countdown_ms": 15000, "active_to_active_ms": 15190} if 9 <= number <= 13 else
                 {"speech_end_to_beep_ms": 2200, "repeat_after_beep_ms": 11090 if number == 8 else 10580})
            ),
            "play_question_in_mock_exam": False if number in (14, 15) else has_question_audio,
            "use_question_audio_in_practice": has_question_audio,
            "display_question_or_image": (
                {"type": "image", "source": "provided_by_speaking_app_or_exam_content", "path": None}
                if 9 <= number <= 13 else
                ({"type": "text_from_exam_workbook", "default_in_mock_exam": True} if number in (14, 15) else {"type": "none"})
            ),
            "play_answer_in_mock_exam": False,
            "fixed_asset_ids_before": _fixed_ids_before(number),
            "fixed_asset_ids_after": _fixed_ids_after(number),
        })

    event_order = _build_exam_events(question_records, fixed_manifest)
    source_pcm_report = validation_report
    has_questions = mode in {"questions", "package"}
    has_answers = mode in {"answers", "package"}
    if mode == "package":
        question_file_numbers = sorted(int(p.stem[1:]) for p in (exam_root / "questions").glob("*.m4a"))
        answer_file_numbers = sorted(int(p.stem[1:]) for p in (exam_root / "answers").glob("*.m4a"))
        if question_file_numbers != [*range(1, 9), 14, 15] or answer_file_numbers != list(range(1, 16)):
            raise RuntimeError(f"Package file inventory sai: questions={question_file_numbers}, answers={answer_file_numbers}")
        all_media = list(exam_root.rglob("*.m4a"))
        if len(all_media) != 25 or (exam_root / "full").exists():
            raise RuntimeError(f"Package golden phải có đúng 25 M4A và không có full/: {len(all_media)} files")

    status = "GOLDEN_STRUCTURE_REVIEW_REQUIRED" if exam_number == 1 else "EXAM_PACKAGE_REVIEW_REQUIRED"
    manifest = {
        "schema_version": PACKAGE_SCHEMA_VERSION,
        "level": PACKAGE_LEVEL,
        "exam_id": exam_code,
        "exam_number": exam_number,
        "status": status,
        "export_mode": mode,
        "production_batch_approved": False,
        "mock_exam_settings": {
            "read_part3_questions_in_mock_exam": False,
            "play_answers_in_mock_exam": False,
            "question_audio_for_q14_q15_is_practice_only": True,
        },
        "sources": {
            "exam_workbook_sha256": validation_report["exam_source"]["sha256"],
            "answer_workbook_sha256": validation_report["answer_source"]["sha256"],
            "sample_mp3_sha256": _sha256(Path(source_audio_path)),
            "fixed_assets_review_zip_sha256": _sha256(Path(asset_zip_path)),
        },
        "audio_profile": {
            "engine": HSKK3_GOOGLE_ENGINE,
            "container": "m4a",
            "codec": "AAC-LC",
            "bitrate_kbps": PACKAGE_BITRATE_KBPS,
            "sample_rate_hz": 48000,
            "channels": 1,
            "questions_speed": QUESTION_SPEED,
            "answers_individual_speed": APPROVED_ANSWER_SPEED,
            "voice_by_gender": {"FEMALE": HSKK3_FEMALE_VOICE, "MALE": HSKK3_MALE_VOICE},
            "question_gender_rule": "odd=FEMALE, even=MALE",
            "gain_db_by_gender": _load_exam_voice_gains(),
            "true_peak_target_dbtp_max": -1.0,
            "source_cache": HSKK3_AUDIO_PROFILE["cache_profile"],
        },
        "shared_fixed_assets_manifest": "../fixed_assets/manifest.json",
        "fixed_asset_ids": [item["asset_id"] for item in (fixed_manifest or {}).get("assets", [])],
        "parts": [
            {"part_number": 1, "task_type": "听后重复", "question_numbers": list(range(1, 9))},
            {"part_number": 2, "task_type": "看图说话", "question_numbers": list(range(9, 14))},
            {"part_number": 3, "task_type": "回答问题", "question_numbers": [14, 15]},
        ],
        "questions": question_manifest,
        "exam_event_order": event_order,
        "timing_profile": {
            "part1": {
                "speech_end_to_original_beep_ms": 2200,
                "original_beep_duration_ms": 646,
                "repeat_countdown_after_beep_q01_q07_ms": 10580,
                "repeat_countdown_after_beep_q08_ms": 11090,
            },
            "part2": {
                "candidate_response_countdown_ms": 15000,
                "active_to_active_reference_ms": 15190,
            },
            "part3": {
                "q14_prepare_countdown_ms": 180000,
                "q14_prepare_active_to_active_reference_ms": 180660,
                "q14_response_countdown_ms": 90000,
                "q14_response_active_to_active_reference_ms": 90180,
                "q15_prepare_countdown_ms": 180000,
                "q15_prepare_active_to_active_reference_ms": 180610,
                "q15_response_countdown_ms": 90000,
                "q15_response_active_to_active_reference_ms": 90190,
            },
            "timing_semantics": "Countdown time, measured active-to-active reference and each clip's natural head/tail are separate. Flutter should choose one timing model and subtract natural padding; do not add the reference interval and countdown together.",
        },
        "question_audio": question_records,
        "answer_audio": answer_records,
        "full_combined_audio": {"exported": False, "qa_only_default": False},
    }

    manifest_path = exam_root / "manifest.json"
    _write_json(manifest_path, manifest)
    replay = replay_hskk3_package(exam_root, manifest)
    qa = {
        "schema_version": PACKAGE_SCHEMA_VERSION,
        "level": PACKAGE_LEVEL,
        "exam_id": exam_code,
        "status": status,
        "checks": {
            "package_mode": mode == "package" if mode == "package" else None,
            "questions_exact_q01_q08_q14_q15": sorted(question_by_number) == [*range(1, 9), 14, 15] if has_questions else None,
            "questions_q09_q13_absent": replay["question_audio_q09_q13_absent"] if has_questions else None,
            "answers_exact_q01_q15": sorted(answer_by_number) == list(range(1, 16)) if has_answers else None,
            "exactly_25_m4a_files": len(list(exam_root.rglob("*.m4a"))) == 25 if mode == "package" else None,
            "no_full_directory": not (exam_root / "full").exists(),
            "all_fixed_ids_resolve": all(event.get("available") for event in event_order if event.get("event_type") == "play_fixed_asset") if fixed_manifest else False,
            "all_manifest_audio_paths_resolve": not replay["missing_audio_paths"],
            "part3_question_audio_mock_off": replay["part3_question_mock_audio_off"],
            "batch_locked": True,
        },
        "replay": replay,
        "fixed_asset_cut_status": "USER_LISTENING_REQUIRED",
        "source_question_q1_excluded_from_fixed_assets": True,
        "tts": {
            "new_calls": int(question_counts.get("unique_tts_calls", 0)) + int(answer_counts.get("tts_new_calls", 0)),
            "question_pcm_cache_reused": int(question_counts.get("cache_reused", 0)),
            "question_pcm_cache_new": int(question_counts.get("cache_new", 0)),
            "approved_answer_files_copied": int(answer_counts.get("approved_files_copied", 0)),
            "approved_answer_files_skipped": int(answer_counts.get("files_reused", 0)),
            "answer_files_generated": int(answer_counts.get("files_generated", 0)),
            "answer_pcm_cache_reused": int(answer_counts.get("cache_reused", 0)),
            "answer_tts_new_calls": int(answer_counts.get("tts_new_calls", 0)),
        },
        "audio_files": [
            {
                "path": _relative_posix(path, package_root),
                "bytes": path.stat().st_size,
                "sha256": _sha256(path),
            }
            for path in sorted(exam_root.rglob("*.m4a"))
        ],
        "summary": {
            "question_file_count": len(question_records),
            "answer_file_count": len(answer_records),
            "exam_m4a_count": len(list(exam_root.rglob("*.m4a"))),
            "fixed_asset_count": len((fixed_manifest or {}).get("assets", [])),
            "exam_m4a_bytes": sum(path.stat().st_size for path in exam_root.rglob("*.m4a")),
            "production_batch_approved": False,
        },
        "comparison_to_approved_full_golden": {
            "reference_report": "hskk3-golden-001-google-standard-ac/golden-report.json",
            "selected_exam_number": exam_number,
            "full_audio_created": False,
            "changed_behavior": [
                "Question text is a separate file; no question number/instruction/beep/wait is embedded in Q audio.",
                "Three candidate-check prompts are separate; original response waits are omitted for the Speaking Engine.",
                "Original 15-second picture response windows and 180/90-second Part 3 windows are manifest timers, not audio silence.",
                "Sample-only Q1 speech from MP3 source interval 120.271-122.363 seconds is excluded.",
                ("Per-question answer M4As are copied unchanged at 1.00x for the approved original 001 workbook; the approved 0.90x combined QA file is not packaged."
                 if answer_counts.get("tts_new_calls", 0) == 0 and exam_number == 1 else
                 "The selected workbook's 15 per-question answers are generated at 1.00x with the approved Google PCM/AAC profile; no combined answer is packaged."),
            ],
        },
    }
    _write_json(exam_root / "qa-report.json", qa)
    if not all(value is not False for value in qa["checks"].values()):
        # A review-required asset set is expected. Structural checks must still pass.
        failed = [name for name, value in qa["checks"].items() if value is False]
        raise RuntimeError(f"HSKK3 package QA failed: {failed}")
    return {
        "status": status,
        "exam_id": exam_code,
        "mode": mode,
        "exam_root": exam_name,
        "manifest_file": f"{exam_name}/manifest.json",
        "qa_report_file": f"{exam_name}/qa-report.json",
        "fixed_assets_manifest": "fixed_assets/manifest.json",
        "fixed_asset_count": len((fixed_manifest or {}).get("assets", [])),
        "question_file_count": len(question_records),
        "answer_file_count": len(answer_records),
        "exam_m4a_count": qa["summary"]["exam_m4a_count"],
        "tts_new_calls": qa["tts"]["new_calls"],
        "question_cache_reused": qa["tts"]["question_pcm_cache_reused"],
        "answer_files_reused": qa["tts"]["approved_answer_files_skipped"],
        "answer_files_generated": qa["tts"]["answer_files_generated"],
        "answer_cache_reused": qa["tts"]["answer_pcm_cache_reused"],
        "answer_tts_new_calls": qa["tts"]["answer_tts_new_calls"],
        "production_batch_approved": False,
    }


def copy_approved_full_to_qa_folder(output_root: str | Path) -> Dict[str, Any]:
    """Copy the approved full golden into a sibling QA-only folder, without encoding."""
    report_path = APPROVED_GOLDEN_REPORT
    if not report_path.is_file():
        raise FileNotFoundError("Không thấy golden full đã duyệt để sao chép sang QA.")
    report = _load_json(report_path)
    exam_audio = report.get("exam_audio") or {}
    answer_audio = report.get("answer_audio") or {}
    if float(exam_audio.get("speed", report.get("speed", 1.0))) != 1.0:
        raise ValueError("Full exam golden không khớp speed 1.00x.")
    combined = answer_audio.get("combined_file") or {}
    if float(combined.get("speech_speed", -1)) != 0.9:
        raise ValueError("Full answer golden không khớp tốc độ 0.90x đã được duyệt.")
    source_exam = Path(exam_audio["output_file"])
    if not source_exam.is_absolute():
        source_exam = BASE_DIR / source_exam
    source_answer = Path(combined["output_file"])
    if not source_answer.is_absolute():
        source_answer = BASE_DIR / source_answer
    if not source_exam.is_file() or not source_answer.is_file():
        raise FileNotFoundError("Thiếu một trong hai file full golden đã duyệt.")
    root = Path(output_root)
    qa_root = root.parent / f"{root.name}-qa-full"
    outputs = []
    for source, relative in (
        (source_exam, Path("exam") / "hskk3-30-001.m4a"),
        (source_answer, Path("answers") / "hskk3-30-001-answer.m4a"),
    ):
        destination = qa_root / relative
        reused, digest = _verified_copy(source, destination)
        metadata = _ffprobe_audio(destination)
        _assert_audio_profile(metadata, label=f"QA full {relative.name}")
        outputs.append({
            "relative_path": relative.as_posix(),
            "bytes": destination.stat().st_size,
            "duration_ms": round(float(metadata["duration_seconds"]) * 1000),
            "sha256": digest,
            "copied_without_reencode": True,
            "skipped_existing_identical": reused,
            "speech_speed": 0.9 if relative.parts[0] == "answers" else 1.0,
        })
    qa_report = {
        "schema_version": PACKAGE_SCHEMA_VERSION,
        "status": "QA_COPY_APPROVED_FULL_GOLDEN",
        "release_package_included": False,
        "production_batch_approved": False,
        "files": outputs,
    }
    _write_json(qa_root / "qa-full-report.json", qa_report)
    return {"qa_root": qa_root.name, "files": outputs, "report_file": "qa-full-report.json"}


def _fixed_ids_before(question_number: int) -> List[str]:
    if question_number == 1:
        return ["part1.start_q01_instruction_review"]
    if 2 <= question_number <= 8:
        return [f"part1.question_number_q{question_number:02d}"]
    if question_number == 9:
        return ["part2.start_q09"]
    if 10 <= question_number <= 13:
        return [f"part2.start_q{question_number:02d}"]
    if question_number == 14:
        return ["part3.prepare_q14_start", "part3.prepare_q14_paper_outline", "part3.prepare_q14_three_minutes"]
    return ["part3.prepare_q15_start", "part3.prepare_q15_paper_outline", "part3.prepare_q15_three_minutes"]


def _fixed_ids_after(question_number: int) -> List[str]:
    if 1 <= question_number <= 8:
        return ["part1.repeat_beep_original"]
    if question_number == 9:
        return ["part2.end_q09"]
    if question_number == 10:
        return ["part2.end_q10"]
    if question_number == 11:
        return ["part2.end_q11"]
    if question_number == 12:
        return ["part2.end_q12"]
    if question_number == 13:
        return ["part3.end_q13"]
    if question_number == 14:
        return ["part3.prepare_q14_end", "part3.start_q14_answer", "part3.end_q14"]
    return ["part3.prepare_q15_end", "part3.start_q15_answer", "outro.exam_end_and_thanks_review"]
