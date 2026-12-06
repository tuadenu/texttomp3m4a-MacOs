# HSKK 3.0 – Golden 001 review

Cập nhật ngày 2026-11-18 theo hai workbook mới. Golden chỉ gồm đề 001; không chạy batch và không upload/deploy.

## Workbook và parser

- Workbook đề: testdata/hskk/hskk3/audio-de-thi-hskk3.xlsx
- Workbook đáp án: testdata/hskk/hskk3/audio câu trả lời hskk 30.xlsx
- Parser-only validation trên toàn bộ dữ liệu: PASS; 30 đề, 450 dòng mỗi workbook, 15 câu mỗi đề.
- Q1–8 đề/đáp án khớp 240/240; Q9–13 workbook đề trống đúng 150/150; answers đủ nội dung 450/450; không trùng hoặc thiếu mã đề + số câu và thứ tự câu hợp lệ.
- SHA-256 workbook đề: f26a24abd26255d820cd39c950b5f9ddc65d82fbf0930c0fc2197cc412877f37
- SHA-256 workbook đáp án: 4d9e5a216f965012c92a38a91f5bb63783ab0cfa04fb70d714dc85c475822f93

## Quy tắc voice và output

- Audio đề dùng Google Cloud TTS Standard-A/C; câu lẻ nữ, câu chẵn nam.
- Answers dùng Amazon Polly Standard, giọng nữ Zhiyu, speed 1.00x. Quy tắc này được ghi cho các profile HSKK3, HSKK4, HSKK5, HSKK6 và HSKK7–9; hiện chỉ HSKK3 được triển khai.
- Người dùng đã nghe và duyệt speed câu hỏi HSKK3 ở 0.70x theo clip review Q1–8/Q14–15 xuất ngày 2026-11-19. Quy tắc áp dụng cho các lượt xuất câu hỏi sau này; answers vẫn 1.00x.
- Đề có đúng một M4A full để nghe kiểm tra và 10 question clips riêng (Q1–8, Q14–15).
- HSKK3 có 15 câu trả lời nên tạo 15 answer clips riêng. Không tạo M4A answers tổng hợp; cấp khác sẽ theo số câu đã validation.
- Tổng cộng package HSKK3 có 26 M4A. Format M4A AAC-LC, 48 kHz mono, xấp xỉ 96 kbps; ghép PCM và encode một lần ở cuối.

## Full exam golden 001 hiện tại

Output: output/hskk3/revised-excel-golden-2026-11-18/hskk3-30-001/exam/hskk3-30-001.m4a

- Bản full mới dùng câu Q8 từ workbook đã sửa: 电脑突然不能用了，我关机以后又打开了。
- Giữ nguyên cấu trúc và thời lượng timer của full audio đã được người dùng duyệt: 2,200 ms trước beep; khoảng nhắc lại 10,580 ms cho Q1–7 và 11,090 ms cho Q8. Bản full đã duyệt trước đó vẫn được giữ nguyên.
- File full được ghi nhận ở trên tạo trước khi chốt 0.70x nên không bị sửa/ghi đè; khi xuất lại bằng profile mới, các câu Q1–8 sẽ đọc ở 0.70x. Fixed assets, beep và timer giữ nguyên.
- Thời lượng theo file: 920.237 giây; schedule PCM: 920.187 giây; dung lượng: 11,217,283 byte.
- AAC-LC, 95,999 bit/s, 48 kHz mono; true peak −4.3 dBTP; integrated loudness −23.8 LUFS.
- SHA-256: 71f8b252bbe68614e3ab870040ec2b1bb4576df00004bed1814f5dc7c909ae1f
- Timeline QA: 83 sự kiện, 82 điểm nối; không clipping; peak mẫu −4.31 dBFS.
- Nội dung full có 3 prompt thông tin thí sinh, 8 câu nghe Q1–8, đủ 8 beep gốc và khoảng nhắc lại, 5 khoảng Part 2, hai khoảng chuẩn bị 180 giây và hai khoảng trả lời 90 giây Part 3. Không đọc answers; không đọc câu hỏi Q14–15 trong mock exam.

Full audio đã duyệt trước đó được bảo toàn tại output/hskk3/hskk3-golden-001-google-standard-ac/exam/hskk3-30-001.m4a. SHA-256 của file cũ: 2b53837ae3d32d7cc0dff573cc2bfd3d341cb2fb2d1332fbf6e483dc3385d422.

## Fixed assets và giới hạn

- Fixed assets HSKK dùng bộ asset riêng; không thêm nhạc intro/outro của pipeline nghe HSK.
- Các asset được render từ MP3 mẫu gốc 320 kbps theo các mốc cắt hiện tại; không dùng AAC 32 kbps làm nguồn cắt.
- Hai asset REVIEW đã được kiểm tra trước đây bằng ASR cùng PDF/transcript; không phát hiện câu hỏi riêng của đề mẫu. Bộ candidate có 43 asset IDs.
- Manifest giữ read_part3_questions_in_mock_exam=false. Q14–15 có clip luyện tập riêng, nhưng không phát trong audio đề full.

## QA, batch gate và regression

QA report của package ghi PASS cho toàn bộ kiểm tra: đúng Q1–8/Q14–15 question clips, không có question clips Q9–13, answers đúng Q1–15, fixed asset IDs và paths hợp lệ, một full exam, không có full answers, đúng 26 M4A, answers dùng Polly Standard Zhiyu nữ, full exam không chứa answers. production_batch_approved vẫn false cho đến khi người dùng duyệt golden theo workbook mới.

Đã chạy py_compile cho các module HSKK sau các chỉnh sửa trước đó. Không chạy regression HSK1–9 trong lượt này; profile phần nghe không bị thay đổi.
