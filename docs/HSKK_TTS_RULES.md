# HSKK audio generation rules

## Reuse question audio for repeat tasks

- When the task asks the learner to repeat or retell the heard passage (for example, `听后复述` or `听后重复`), use the corresponding question M4A as that question's answer audio when the prompt audio is the material to be repeated.
- Keep the expected answer filename, but copy the question M4A byte-for-byte. Record the source question path and mark the answer as reused in the render report. Do not make a second TTS API request for that answer.
- Decide from the validated task type and exam structure, not fuzzy text similarity. For image description and open-response tasks, generate the answer from the answer workbook as usual.
- If the task is not explicitly a repeat/retell task, keep the answer workbook text and synthesize it normally.

## HSKK5 first-two-exam example

For HSKK5, only Q1–Q2 have question-specific audio files. Q3 is an image-speaking task. Q4–Q5 are not read aloud as individual questions; use only the shared instruction in the fixed assets. Keep Q4–Q5 answer files from the answer workbook.

For HSKK5 `听后复述` Q1–Q2, the answer files reuse the matching question audio. The render report records the engine, model, voices, speed, source hashes, cache use, and audio metadata.
