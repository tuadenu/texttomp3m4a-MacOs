import tempfile
import unittest
from pathlib import Path

from pipelines.hskk30_package import (
    FIXED_ASSET_CUTS,
    SAMPLE_QUESTION_CUT_MS,
    _build_exam_events,
    available_hskk3_exam_numbers,
    build_hskk3_package,
    replay_hskk3_package,
)


class Hskk30PackageTests(unittest.TestCase):
    def test_fixed_cuts_are_relative_review_candidates_and_avoid_sample_q1(self):
        self.assertEqual(43, len(FIXED_ASSET_CUTS))
        self.assertEqual({"intro", "part1", "part2", "part3", "signals", "outro"},
                         {item["category"] for item in FIXED_ASSET_CUTS})
        for cut in FIXED_ASSET_CUTS:
            self.assertLess(cut["start_ms"], cut["end_ms"])
            self.assertFalse(Path(cut["file"]).is_absolute())
            self.assertNotIn("..", Path(cut["file"]).parts)
            self.assertFalse(
                cut["start_ms"] < SAMPLE_QUESTION_CUT_MS[1]
                and cut["end_ms"] > SAMPLE_QUESTION_CUT_MS[0],
                cut["id"],
            )
        self.assertTrue(all(cut["review_reason"] for cut in FIXED_ASSET_CUTS))

    def test_event_builder_has_no_question_audio_for_part2_or_mock_part3(self):
        fixed_manifest = {
            "assets": [
                {"asset_id": cut["id"], "relative_path": cut["file"], "duration_ms": 1000}
                for cut in FIXED_ASSET_CUTS
            ]
        }
        question_records = [
            {
                "question_number": number,
                "relative_path": f"questions/q{number:02d}.m4a",
                "duration_ms": 2000,
                "source_text": f"题目{number}",
                "voice_id": "voice",
                "speed": 1.0,
            }
            for number in (*range(1, 9), 14, 15)
        ]
        events = _build_exam_events(question_records, fixed_manifest)
        question_audio_numbers = [
            event["question_number"] for event in events if event["event_type"] == "play_question_audio"
        ]
        self.assertEqual([*range(1, 9)], question_audio_numbers)
        self.assertFalse(any(event.get("event_type") == "play_answer_audio" for event in events))
        self.assertFalse(any(event.get("event_type") == "play_question_audio" and event.get("question_number") in (14, 15)
                             for event in events))
        self.assertEqual(8, sum(event.get("asset_id") == "part1.repeat_beep_original" for event in events))
        self.assertEqual(8, sum(event.get("timer_kind") == "candidate_repeat_after_beep" for event in events))
        self.assertEqual(5, sum(event.get("timer_kind") == "picture_speaking_countdown" for event in events))
        self.assertEqual(2, sum(event.get("timer_kind") == "preparation_countdown" for event in events))
        self.assertEqual(2, sum(event.get("timer_kind") == "spoken_response_countdown" for event in events))

    def test_manifest_replay_resolves_shared_paths_and_timing(self):
        with tempfile.TemporaryDirectory() as temporary:
            package_root = Path(temporary)
            exam_root = package_root / "hskk3-30-001"
            fixed_root = package_root / "fixed_assets"
            fixed_manifest = {
                "assets": [
                    {"asset_id": cut["id"], "relative_path": cut["file"], "duration_ms": 1000}
                    for cut in FIXED_ASSET_CUTS
                ]
            }
            for cut in FIXED_ASSET_CUTS:
                path = fixed_root / cut["file"]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"candidate")
            question_records = [
                {
                    "question_number": number,
                    "relative_path": f"questions/q{number:02d}.m4a",
                    "duration_ms": 2000,
                    "source_text": f"题目{number}",
                    "voice_id": "voice",
                    "speed": 1.0,
                }
                for number in (*range(1, 9), 14, 15)
            ]
            for item in question_records:
                path = exam_root / item["relative_path"]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"candidate")
            manifest = {
                "questions": [
                    {"question_number": number, "play_question_in_mock_exam": number not in (14, 15)}
                    for number in range(1, 16)
                ],
                "exam_event_order": _build_exam_events(question_records, fixed_manifest),
            }
            replay = replay_hskk3_package(exam_root, manifest)
            self.assertEqual([], replay["missing_audio_paths"])
            self.assertTrue(replay["question_audio_q09_q13_absent"])
            self.assertTrue(replay["part3_question_mock_audio_off"])
            self.assertGreater(replay["scheduled_duration_ms"], 700_000)

    def test_selector_lists_validated_exam_ordinals(self):
        report = {
            "exams": {
                "HSKK3-01": {"exam_number": 1},
                "HSKK3-03": {"exam_number": 3},
            }
        }
        self.assertEqual((1, 3), available_hskk3_exam_numbers(report))
        report["exams"]["duplicate"] = {"exam_number": 3}
        self.assertEqual((), available_hskk3_exam_numbers(report))

    def test_batch_selection_is_locked_before_any_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, "batch nhiều đề vẫn khóa"):
                build_hskk3_package(
                    {"status": "PASS"},
                    Path(temporary) / "output",
                    mode="package",
                    tts_provider=None,
                    exam_numbers=(1, 2),
                )
            self.assertFalse((Path(temporary) / "output").exists())


if __name__ == "__main__":
    unittest.main()
