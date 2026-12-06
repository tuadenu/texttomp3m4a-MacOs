import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook, load_workbook

from pipelines.hskk30_audio import (
    HSKK3_AUDIO_PROFILE,
    HSKK3_ANSWER_NUMBER_TEXTS,
    HSKK3_FEMALE_VOICE,
    HSKK3_FISH_ENGINE,
    HSKK3_FISH_MODEL,
    HSKK3_FISH_VOICE_BY_GENDER,
    HSKK3_GOOGLE_ENGINE,
    HSKK3_LEVELS,
    HSKK3_MALE_VOICE,
    HSKK3_PART_BY_QUESTION,
    _hskk3_voice_map,
    _pcm_cache_key,
    hskk3_question_gender,
    parse_hskk3_exam,
    validate_hskk3_workbooks,
)
from pipelines.hskk30_tts import synthesize_hskk3_pcm


HEADERS = ["Mã đề", "Kỹ năng", "Phần thi", "Dạng bài", "Số câu", "Nội dung nghe (中文)"]
ANSWER_HEADERS = ["Mã đề", "Kỹ năng", "Phần thi", "Dạng bài", "Số câu", "Đáp án tham khảo (中文)"]


def _part_label(question):
    return f"Part {HSKK3_PART_BY_QUESTION[question]}"


def _write_pair(folder: Path):
    exam_path = folder / "audio đề thi hsk 3 30.xlsx"
    answer_path = folder / "audio đáp án hskk 3-30.xlsx"
    for path, headers, is_answer in (
        (exam_path, HEADERS, False),
        (answer_path, ANSWER_HEADERS, True),
    ):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Dữ liệu HSKK3"
        sheet.append(headers)
        for exam_number in range(1, 31):
            exam_code = f"HSKK3-30-{exam_number:03d}"
            for question in range(1, 16):
                if is_answer:
                    content = f"参考答案{exam_number:03d}第{question}题。"
                    if question <= 8:
                        content = f"听力句子{exam_number:03d}第{question}题。"
                else:
                    content = f"听力句子{exam_number:03d}第{question}题。" if question <= 8 else ""
                sheet.append([
                    exam_code,
                    "口语",
                    _part_label(question),
                    "听后重复" if question <= 8 else ("看图说话" if question <= 13 else "回答问题"),
                    question,
                    content,
                ])
        workbook.save(path)
    return exam_path, answer_path


class Hskk30AudioSourceTests(unittest.TestCase):
    def test_profile_is_separate_and_defaults_to_review_only(self):
        self.assertEqual("hskk3_fish_s21profree_wav_linear16_48k_v1", HSKK3_AUDIO_PROFILE["cache_profile"])
        self.assertEqual(HSKK3_FISH_ENGINE, HSKK3_AUDIO_PROFILE["engine"])
        self.assertEqual("s2.1-pro-free", HSKK3_FISH_MODEL)
        self.assertEqual("01a80431be60434bbc7a71ff14181abc", HSKK3_FISH_VOICE_BY_GENDER["MALE"])
        self.assertEqual("d7bf0595d35b4afbb9946b4264fc3024", HSKK3_FISH_VOICE_BY_GENDER["FEMALE"])
        self.assertEqual("cmn-CN-Standard-A", HSKK3_FEMALE_VOICE)
        self.assertEqual("cmn-CN-Standard-C", HSKK3_MALE_VOICE)
        self.assertEqual(96000, HSKK3_AUDIO_PROFILE["bitrate_kbps"] * 1000)
        self.assertEqual(48000, HSKK3_AUDIO_PROFILE["sample_rate_hz"])
        self.assertEqual(1, HSKK3_AUDIO_PROFILE["channels"])
        self.assertFalse(HSKK3_AUDIO_PROFILE["read_part3_questions"])
        self.assertFalse(HSKK3_AUDIO_PROFILE["production_batch_approved"])
        self.assertEqual(("HSK3", "HSK4", "HSK5", "HSK6", "HSK7–9"), HSKK3_LEVELS)

    def test_question_genders_and_answer_question_number_cues_are_fixed(self):
        self.assertEqual(
            ["FEMALE", "MALE"] * 7 + ["FEMALE"],
            [hskk3_question_gender(number) for number in range(1, 16)],
        )
        self.assertEqual(
            ["第一题", "第二题", "第三题", "第四题", "第五题", "第六题", "第七题", "第八题",
             "第九题", "第十题", "第十一题", "第十二题", "第十三题", "第十四题", "第十五题"],
            list(HSKK3_ANSWER_NUMBER_TEXTS),
        )

    def test_google_voice_profile_rejects_polly_and_other_voice_ids(self):
        self.assertEqual(
            {"FEMALE": HSKK3_FEMALE_VOICE, "MALE": HSKK3_MALE_VOICE},
            _hskk3_voice_map(HSKK3_GOOGLE_ENGINE),
        )
        with self.assertRaisesRegex(ValueError, "Google Cloud TTS"):
            _hskk3_voice_map("Polly")
        with self.assertRaisesRegex(ValueError, "Standard-A/Standard-C"):
            _hskk3_voice_map(HSKK3_GOOGLE_ENGINE, {"FEMALE": "Zhiyu"})
        with self.assertRaisesRegex(ValueError, "Engine HSKK"):
            synthesize_hskk3_pcm(
                "测试", engine="Polly", voice="Zhiyu", speed=1.0,
                sample_format="LINEAR16",
            )

    def test_pcm_cache_key_isolated_by_engine_voice_speed_text_and_profile(self):
        base = _pcm_cache_key("你好。", engine=HSKK3_GOOGLE_ENGINE, voice=HSKK3_FEMALE_VOICE, speed=1.0)
        self.assertNotEqual(base, _pcm_cache_key("你好。", engine=HSKK3_GOOGLE_ENGINE, voice=HSKK3_MALE_VOICE, speed=1.0))
        self.assertNotEqual(base, _pcm_cache_key("你好。", engine=HSKK3_GOOGLE_ENGINE, voice=HSKK3_FEMALE_VOICE, speed=0.9))
        self.assertNotEqual(base, _pcm_cache_key("你好！", engine=HSKK3_GOOGLE_ENGINE, voice=HSKK3_FEMALE_VOICE, speed=1.0))

    def test_parser_validates_all_30_and_joins_by_exam_and_question(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            exam_path, answer_path = _write_pair(Path(temp_dir))
            report = validate_hskk3_workbooks(exam_path, answer_path)
            self.assertEqual("PASS", report["status"], report["issues"])
            self.assertEqual(30, report["exam_count"])
            self.assertEqual(450, report["exam_rows"])
            self.assertEqual(450, report["answer_rows"])
            self.assertEqual(240, report["q1_q8_match_count"])
            self.assertEqual(150, report["exam_part2_blank_cells"])
            self.assertEqual(450, report["answer_non_empty_content_count"])
            self.assertEqual(0, report["tts_calls"])

            preview = parse_hskk3_exam(exam_path, answer_path, "HSKK3-30-001")
            self.assertEqual("PASS", preview["status"])
            selected = preview["selected_exam_data"]
            self.assertEqual("hskk3-30-001", selected["output_stem"])
            self.assertEqual(15, len(selected["questions"]))
            self.assertEqual("听力句子001第1题。", selected["questions"][0]["answer_text"])
            self.assertEqual("参考答案001第9题。", selected["questions"][8]["answer_text"])
            self.assertEqual("", selected["questions"][8]["exam_text"])

    def test_q1_q8_mismatch_is_reported_but_each_audio_uses_its_own_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            exam_path, answer_path = _write_pair(Path(temp_dir))
            workbook = load_workbook(answer_path)
            workbook.active["F2"] = "不同内容。"
            workbook.save(answer_path)
            report = validate_hskk3_workbooks(exam_path, answer_path)
            self.assertEqual("PASS", report["status"])
            self.assertEqual(239, report["q1_q8_match_count"])
            self.assertEqual(1, len(report["q1_q8_mismatches"]))
            self.assertFalse(report["q1_q8_text_match_required"])
            parsed = parse_hskk3_exam(exam_path, answer_path, "HSKK3-30-001")
            self.assertEqual("听力句子001第1题。", parsed["selected_exam_data"]["questions"][0]["exam_text"])
            self.assertEqual("不同内容。", parsed["selected_exam_data"]["questions"][0]["answer_text"])

    def test_duplicate_missing_and_wrong_order_are_reported(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            exam_path, answer_path = _write_pair(Path(temp_dir))
            workbook = load_workbook(exam_path)
            sheet = workbook.active
            sheet["E3"] = 1  # duplicate Q1 in exam 001
            workbook.save(exam_path)
            report = validate_hskk3_workbooks(exam_path, answer_path)
            self.assertEqual("FAIL", report["status"])
            self.assertTrue(any("trùng mã đề + số câu" in issue for issue in report["issues"]))
            self.assertTrue(any("sai thứ tự câu" in issue for issue in report["issues"]))

    def test_missing_answer_and_part_mismatch_are_blockers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            exam_path, answer_path = _write_pair(Path(temp_dir))
            workbook = load_workbook(answer_path)
            workbook.active["F2"] = None
            workbook.active["C10"] = "Part 1"
            workbook.save(answer_path)
            report = validate_hskk3_workbooks(exam_path, answer_path)
            self.assertEqual("FAIL", report["status"])
            self.assertTrue(any("thiếu nội dung Q01" in issue for issue in report["issues"]))
            self.assertTrue(any("Q09 phải thuộc Part 2" in issue for issue in report["issues"]))

    def test_exam_part2_must_remain_blank(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            exam_path, answer_path = _write_pair(Path(temp_dir))
            workbook = load_workbook(exam_path)
            workbook.active["F10"] = "描述样例图片。"
            workbook.save(exam_path)
            report = validate_hskk3_workbooks(exam_path, answer_path)
            self.assertEqual("FAIL", report["status"])
            self.assertEqual(149, report["exam_part2_blank_cells"])
            self.assertTrue(any("để trống đúng 150 ô Q9–13" in issue for issue in report["issues"]))


if __name__ == "__main__":
    unittest.main()
