# Bảng rà soát mốc cắt fixed assets HSKK3

Bộ này là ứng viên nghe duyệt, chưa phải production. Tất cả 43 file được cắt từ MP3 gốc 320 kbps, giải mã PCM một lần rồi mã hóa AAC-LC 96 kbps. Không dùng các M4A 32 kbps trong ZIP làm nguồn cắt.

- MP3 nguồn SHA-256: `844271e97474431fdf9bf77e3321c6891010a313f3466017d483f84ed55ab152`
- ZIP REVIEW SHA-256: `9846170ec6966e84b384a4f3eefc929a3b8330ed734b16ae7b90f630bbf0dbb6`
- Bộ cũ 19 asset giữ nguyên trong ZIP và golden full cũ.
- Mỗi asset đều có `cut_review_status=LISTENING_REQUIRED`; bảng có mốc source, asset cũ, ID/path mới, thời lượng và natural head/tail đo từ PCM.
- Vùng source Q1 mẫu riêng `120.271–122.363s` bị loại khỏi mọi fixed cut; Q14/Q15 prompt mẫu không được đọc trong MP3.
- Các phần có ranh giới chưa chắc chắn được giữ thành clip review, không cắt thêm theo suy đoán. Đặc biệt intro opening, lệnh bắt đầu Q1 và outro cần nghe soát nội dung/độ lặp.

| Asset ID | Asset cũ | Source MP3 (s) | Nội dung dự kiến (中文) | Path mới | Duration (ms) | Natural head/tail (ms) | Nghe duyệt |
|---|---|---:|---|---|---:|---:|---|
| intro.opening_music_or_lead_review | `hskk3_intro_part1_q1.m4a` | 0.983–29.122 | [nhạc/không có câu chữ đã xác nhận] | `intro/opening-music-or-lead-review.m4a` | 28189 | 515/374 | Có |
| intro.opening_greeting_and_exam_overview_review | `hskk3_intro_part1_q1.m4a` | 30.699–60.445 | 您好，欢迎参加HSK三级口语考试。HSK三级口语考试分三部分，共15题。请注意，口语考试现在开始。 | `intro/opening-greeting-and-overview-review.m4a` | 29796 | 85/106 | Có |
| intro.candidate_name_prompt | `hskk3_intro_part1_q1.m4a` | 61.373–63.343 | 你叫什么名字？ | `intro/candidate-name-prompt.m4a` | 2020 | 190/120 | Có |
| intro.candidate_nationality_prompt | `hskk3_intro_part1_q1.m4a` | 73.342–75.196 | 你是哪国人？ | `intro/candidate-nationality-prompt.m4a` | 1904 | 85/114 | Có |
| intro.candidate_admission_number_prompt | `hskk3_intro_part1_q1.m4a` | 85.123–89.177 | 你的准考证号码后五位是多少？ | `intro/candidate-admission-number-prompt.m4a` | 4104 | 85/104 | Có |
| part1.instructions_start_q01_to_q08 | `hskk3_intro_part1_q1.m4a` | 99.111–103.523 | 好，现在开始第一到八题。 | `part1/start-q01-to-q08.m4a` | 4462 | 130/112 | Có |
| part1.instructions_each_sentence | `hskk3_intro_part1_q1.m4a` | 104.286–107.446 | 每题你会听到一个句子。 | `part1/each-question-one-sentence.m4a` | 3210 | 150/100 | Có |
| part1.instructions_repeat_after_listening | `hskk3_intro_part1_q1.m4a` | 108.201–112.016 | 请在听到句子后重复这个句子。 | `part1/repeat-after-listening.m4a` | 3865 | 90/155 | Có |
| part1.start_q01_instruction_review | `hskk3_intro_part1_q1.m4a` | 112.906–120.191 | 现在开始第一题。 | `part1/start-q01-instruction-review.m4a` | 7335 | 95/1025 | Có |
| part1.question_number_q02 | `hskk3_q2_number.m4a` | 135.727–136.249 | 第二题。 | `part1/q02-number.m4a` | 572 | 0/147 | Có |
| part1.question_number_q03 | `hskk3_q3_number.m4a` | 153.268–153.944 | 第三题。 | `part1/q03-number.m4a` | 726 | 105/101 | Có |
| part1.question_number_q04 | `hskk3_q4_number.m4a` | 170.862–171.532 | 第四题。 | `part1/q04-number.m4a` | 720 | 100/130 | Có |
| part1.question_number_q05 | `hskk3_q5_number.m4a` | 188.919–189.599 | 第五题。 | `part1/q05-number.m4a` | 730 | 85/120 | Có |
| part1.question_number_q06 | `hskk3_q6_number.m4a` | 206.858–207.487 | 第六题。 | `part1/q06-number.m4a` | 679 | 85/164 | Có |
| part1.question_number_q07 | `hskk3_q7_number.m4a` | 224.648–225.279 | 第七题。 | `part1/q07-number.m4a` | 681 | 95/101 | Có |
| part1.question_number_q08 | `hskk3_q8_number.m4a` | 243.086–243.553 | 第八题。 | `part1/q08-number.m4a` | 517 | 85/122 | Có |
| part1.repeat_beep_original | `hskk3_repeat_beep.m4a` | 124.513–125.319 | [nhạc/không có câu chữ đã xác nhận] | `signals/original-repeat-beep.m4a` | 856 | 80/101 | Có |
| part1.end_q01_to_q08 | `hskk3_part2_q9_start.m4a` | 261.241–263.695 | 第一到八题结束。 | `part1/end-q01-to-q08.m4a` | 2504 | 90/94 | Có |
| part2.opening_instructions_start_q09_to_q13 | `hskk3_part2_q9_start.m4a` | 264.714–268.495 | 现在开始第九到十三题。 | `part2/start-q09-to-q13.m4a` | 3831 | 100/221 | Có |
| part2.instructions_each_has_picture | `hskk3_part2_q9_start.m4a` | 269.397–272.635 | 每题你会看到一张图片。 | `part2/each-question-has-picture.m4a` | 3288 | 85/133 | Có |
| part2.instructions_speak_about_picture | `hskk3_part2_q9_start.m4a` | 273.513–276.364 | 请根据图片说一句话。 | `part2/speak-about-picture.m4a` | 2901 | 100/136 | Có |
| part2.start_q09 | `hskk3_part2_q9_start.m4a` | 277.369–279.964 | 现在开始第九题。 | `part2/start-q09.m4a` | 2645 | 95/95 | Có |
| part2.end_q09 | `hskk3_q9_end_q10_start.m4a` | 295.097–296.770 | 第九题结束。 | `part2/end-q09.m4a` | 1723 | 85/103 | Có |
| part2.start_q10 | `hskk3_q9_end_q10_start.m4a` | 297.461–300.210 | 现在开始第十题。 | `part2/start-q10.m4a` | 2799 | 130/104 | Có |
| part2.end_q10 | `hskk3_q10_end_q11_start.m4a` | 315.325–317.197 | 第十题结束。 | `part2/end-q10.m4a` | 1922 | 85/117 | Có |
| part2.start_q11 | `hskk3_q10_end_q11_start.m4a` | 317.873–320.772 | 现在开始第十一题。 | `part2/start-q11.m4a` | 2949 | 110/99 | Có |
| part2.end_q11 | `hskk3_q11_end_q12_start.m4a` | 335.820–337.873 | 第十一题结束。 | `part2/end-q11.m4a` | 2103 | 80/93 | Có |
| part2.start_q12 | `hskk3_q11_end_q12_start.m4a` | 338.628–341.609 | 现在开始第十二题。 | `part2/start-q12.m4a` | 3031 | 95/96 | Có |
| part2.end_q12 | `hskk3_q12_end_q13_start.m4a` | 356.734–358.708 | 第十二题结束。 | `part2/end-q12.m4a` | 2024 | 80/89 | Có |
| part2.start_q13 | `hskk3_q12_end_q13_start.m4a` | 359.534–362.521 | 现在开始第十三题。 | `part2/start-q13.m4a` | 3037 | 100/107 | Có |
| part3.end_q13 | `hskk3_q13_end_q14_prepare_REVIEW.m4a` | 377.456–379.312 | 第十三题结束。 | `part3/end-q13.m4a` | 1906 | 85/101 | Có |
| part3.prepare_q14_start | `hskk3_q13_end_q14_prepare_REVIEW.m4a` | 379.885–382.873 | 现在开始准备第十四题。 | `part3/prepare-q14-start.m4a` | 3038 | 95/93 | Có |
| part3.prepare_q14_paper_outline | `hskk3_q13_end_q14_prepare_REVIEW.m4a` | 383.170–386.470 | 可以在试卷上写提纲。 | `part3/prepare-q14-paper-outline.m4a` | 3350 | 595/185 | Có |
| part3.prepare_q14_three_minutes | `hskk3_q13_end_q14_prepare_REVIEW.m4a` | 386.745–389.545 | 准备时间为三分钟。 | `part3/prepare-q14-three-minutes.m4a` | 2850 | 290/120 | Có |
| part3.prepare_q14_end | `hskk3_q14_answer_start.m4a` | 570.049–571.969 | 准备时间结束。 | `part3/prepare-q14-end.m4a` | 1970 | 80/225 | Có |
| part3.start_q14_answer | `hskk3_q14_answer_start.m4a` | 572.546–575.652 | 现在开始回答第十四题。 | `part3/start-q14-answer.m4a` | 3156 | 95/101 | Có |
| part3.end_q14 | `hskk3_q14_end_q15_prepare_REVIEW.m4a` | 665.672–667.609 | 第十四题结束。 | `part3/end-q14.m4a` | 1987 | 80/117 | Có |
| part3.prepare_q15_start | `hskk3_q14_end_q15_prepare_REVIEW.m4a` | 668.315–671.588 | 现在开始准备第十五题。 | `part3/prepare-q15-start.m4a` | 3323 | 95/163 | Có |
| part3.prepare_q15_paper_outline | `hskk3_q14_end_q15_prepare_REVIEW.m4a` | 672.391–675.584 | 可以在试卷上写提纲。 | `part3/prepare-q15-paper-outline.m4a` | 3243 | 170/328 | Có |
| part3.prepare_q15_three_minutes | `hskk3_q14_end_q15_prepare_REVIEW.m4a` | 675.836–678.714 | 准备时间为三分钟。 | `part3/prepare-q15-three-minutes.m4a` | 2928 | 260/98 | Có |
| part3.prepare_q15_end | `hskk3_q15_answer_start.m4a` | 859.166–861.193 | 准备时间结束。 | `part3/prepare-q15-end.m4a` | 2077 | 80/122 | Có |
| part3.start_q15_answer | `hskk3_q15_answer_start.m4a` | 862.065–865.350 | 现在开始回答第十五题。 | `part3/start-q15-answer.m4a` | 3335 | 95/0 | Có |
| outro.exam_end_and_thanks_review | `hskk3_q15_end_outro.m4a` | 955.459–960.247 | 好，考试现在结束。谢谢你！ | `outro/exam-end-and-thanks-review.m4a` | 4838 | 115/113 | Có |

## Nội dung còn chờ xác nhận

1. Opening 0.983–29.122s: xác nhận đó là nhạc mở đầu/lời dẫn nào và không chứa đoạn lặp.
2. Opening speech 30.699–60.445s: nghe xác nhận không lặp lời chào và có đủ nội dung trước ba câu thông tin thí sinh.
3. Prompt Q1/Q2/Q3 kiểm tra thông tin: xác nhận từng clip chỉ chứa câu hỏi, không chứa câu trả lời mẫu. Các khoảng chờ 10 giây đã bỏ khỏi output.
4. Lệnh bắt đầu Q1 112.906–120.191s: xác nhận câu lệnh đủ nhưng không lọt câu hỏi riêng đề mẫu; natural tail khoảng 1.025s cần kiểm tra có thể rút ngắn mà không cụt âm.
5. Part 2/3: nghe lại từng điểm tách theo bảng, nhất là cụm chỉ dẫn Part 3.
6. Outro 955.459–960.247s: xác nhận cue kết thúc Q15 và lời kết thi được giữ đủ, không cần tách tại mốc hiện tại.

Sau khi nghe duyệt bộ này và cấu trúc package, cập nhật trạng thái bằng tay trong manifest rồi mới mở batch. Hiện `production_batch_approved=false`.
