# HSKK3 3.0 – Golden 001 review record

Ghi nhận trạng thái golden tại ngày 2026-11-18. Audio và report đầy đủ nằm trong thư mục `output/hskk3/hskk3-golden-001-google-standard-ac/` trên máy phát triển; `output/` bị Git ignore nên media không được đưa vào commit này.

## Đầu vào và kiểm tra parser

- Đề: 30 mã đề, 450 dòng.
- Đáp án: 30 mã đề, 450 dòng.
- Q1–8 đề/đáp án khớp 240/240; Q9–13 đề để trống 150/150; workbook đáp án có 450/450 nội dung.
- Parser-only validation: `PASS`, không gọi TTS.
- SHA-256 đề: `b1cba6a4115374134bc1ec74638de861d3e9818e7b6d1d389ba37c30f74205f1`.
- SHA-256 đáp án: `0de9608cc345741ccbc48f412c5208de58c393093c738c13088973d37f2c8fb6`.

## Fixed assets và nguồn tham chiếu

- ZIP có đủ 19 audio, manifest/README, CRC, hash và thời lượng theo manifest đều đạt; các cut final decode từ MP3 gốc.
- SHA-256 ZIP: `9846170ec6966e84b384a4f3eefc929a3b8330ed734b16ae7b90f630bbf0dbb6`.
- SHA-256 MP3 mẫu: `844271e97474431fdf9bf77e3321c6891010a313f3466017d483f84ed55ab152`.
- SHA-256 PDF: `68d0dbb4597bf3283a979a8922dbec7eb27a0e6ee205125ab4526142851d1913`; transcript DOCX: `762698e692759d72d60c3439241f688bf5ae9abb5c5dd29df20912ae0d147ff2`.
- Với golden full cũ, hai clip `_REVIEW` được ASR nhận diện là hiệu lệnh chung; không nhận diện câu hỏi mẫu. Người dùng sau đó đã duyệt golden cũ về giọng, gain, cấu trúc, hiệu lệnh, timing và audio đáp án. Cổng batch vẫn cần duyệt các mốc cắt/package mới.

## Tốc độ và giọng hiện tại

- Audio đề: 1.00x, Google Standard-A/C, câu lẻ nữ – câu chẵn nam.
- Đáp án từng câu: giữ bản 1.00x đã xuất trước đó.
- Đáp án tổng hợp: bản cũ đã được thay bằng bản 0.90x; chỉ file tổng hợp được đổi. Các câu vẫn có giọng nữ đọc số thứ tự, nghỉ active-to-active 600 ms trước câu trả lời và 1200 ms trước số câu kế tiếp.
- PCM cache 0.90x được tạo riêng theo tốc độ trong cache key; bản cache 1.00x không bị ghi đè.

## Kết quả golden

| Hạng mục | Kết quả |
|---|---:|
| Audio đề | 965.91 giây, 11,773,663 byte |
| Đề true peak / integrated loudness | −4.1 dBTP / −23.8 LUFS |
| Đáp án tổng hợp hiện tại | 131.99 giây, 1,610,187 byte |
| Đáp án true peak / integrated loudness | −4.1 dBTP / −23.3 LUFS |
| Format | AAC-LC, 48 kHz, mono, xấp xỉ 96 kbps |
| TTS / fixed speech reference | LINEAR16; fixed median −22.3 LUFS |
| Gain đề theo voice | nữ −3.9 dB; nam −4.5 dB |
| Gain đáp án tổng hợp 0.90x | nữ −3.7 dB; nam −4.4 dB |
| Join audit đề / đáp án tổng hợp | 58 / 58 đạt; không clipping |

QA xác nhận ba câu kiểm tra thí sinh, 8 câu nghe một lần, 8 beep gốc, 8 khoảng nhắc lại, 5 khoảng Part 2, 2 khoảng chuẩn bị và 2 khoảng trả lời Part 3; không thêm nhạc HSK chung, không đọc Q9–15 trong audio đề. Golden có 1 file đề, 1 đáp án tổng hợp và 15 đáp án riêng.

## Regression và trạng thái

- `tests.test_hskk30_audio`: 9 test PASS; `py_compile` cho các module HSKK PASS.
- Regression rộng theo yêu cầu của lượt đóng gói này: 153 test; 150 PASS, 3 lỗi do thiếu fixture legacy (`testdata/hsk30/hsk1/ghiam_HSK1_30.xlsx` cho hai test HSK1 và `testdata/hsk30/hsk79/file-xuat-audio-hsk79.xlsx` khi khởi tạo suite HSK7–9). Chạy với FFmpeg đi kèm repo; các lỗi còn lại là thiếu workbook, không thuộc HSKK3.
- Golden full cũ được giữ nguyên: audio đề 1.00x, answers từng câu 1.00x, answers tổng hợp 0.90x. Không thay đổi lại các file này.

## Package Speaking Engine golden 001 (bản mới)

- Output: `output/hskk3/fixed_assets/` + `output/hskk3/hskk3-30-001/`.
- Fixed assets: 43 file (intro 5, Part 1 12, Part 2 12, Part 3 12, signals 1, outro 1), cắt trực tiếp MP3 gốc 320 kbps. Không dùng AAC 32 kbps làm nguồn cắt.
- Questions: 10 file Q1–8, Q14–15; answers: 15 file Q1–15; tổng đúng 25 M4A trong đề 001. Không có Q9–13 questions hoặc `full/`.
- Question PCM cache reuse 8; Google TTS mới 2 lượt cho Q14/Q15; answer M4A copy nguyên byte 15 file, không encode lại. Question/answer speed đều 1.00x theo file riêng; bản combined 0.90x nằm ngoài package.
- Package M4A dung lượng 1,682,235 byte; fixed assets 2,060,893 byte. Q14/Q15 được lấy từ Excel đề, voice nam/nữ đúng mapping; `read_part3_questions_in_mock_exam=false`.
- Parser-only PASS; text questions/answers khớp workbook; QA xác nhận inventory, manifest path, asset IDs, 25 file, không clipping/true peak vượt −1 dBTP. Replay từ manifest có 91 sự kiện và lịch danh nghĩa 920,937 ms, không tạo audio full.
- Source hashes: Excel đề `b1cba6a4115374134bc1ec74638de861d3e9818e7b6d1d389ba37c30f74205f1`, Excel đáp án `0de9608cc345741ccbc48f412c5208de58c393093c738c13088973d37f2c8fb6`, MP3 `844271e97474431fdf9bf77e3321c6891010a313f3466017d483f84ed55ab152`, ZIP `9846170ec6966e84b384a4f3eefc929a3b8330ed734b16ae7b90f630bbf0dbb6`.
- Các mốc cắt mới đều `LISTENING_REQUIRED`. Đặc biệt nghe opening có thể lặp lời chào, ba prompt kiểm tra thông tin, câu lệnh bắt đầu Q1 và outro; bảng chi tiết ở [fixed asset cut review](HSKK30_HSKK3_fixed_asset_cut_review.md).
- HSKK focused tests: 14 PASS sau khi bổ sung chọn mã đề đơn. Regression HSK1–9 và HSKK3 ở lượt trước: 150 test PASS, 3 test không chạy qua do thiếu fixture legacy như ghi ở trên. App cho xuất một mã đề mỗi lần; `production_batch_approved=false`, không batch nhiều đề, upload hoặc deploy.
