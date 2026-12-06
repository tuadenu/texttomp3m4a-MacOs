# HSKK 3.0 – HSKK3 audio profile

## Phạm vi và cấu trúc

- HSKK có profile, parser, TTS adapter và popup riêng; không dùng pipeline HSK phần nghe.
- Popup được mở từ mục `HSKK 3.0 – Khẩu ngữ`. Có các lựa chọn HSK3, HSK4, HSK5, HSK6 và HSK7–9; hiện chỉ HSK3 được kích hoạt.
- Tích hợp ở `app.pyw`; logic nằm trong `pipelines/hskk30_audio.py`, UI trong `pipelines/hskk30_audio_ui.py`, và adapter PCM Google/Polly trong `pipelines/hskk30_tts.py`.
- Cache HSKK tách khỏi cache phần nghe: `AppData/hskk30_audio_cache/pcm/hskk3_google_linear16_48k_v2`. Cache key gồm engine, voice, nội dung, tốc độ, định dạng PCM và phiên bản profile.

## Nguồn dữ liệu

- Workbook đề hiện tại: `testdata/hskk/hskk3/audio-de-thi-hskk3.xlsx`.
- Workbook đáp án hiện tại: `testdata/hskk/hskk3/audio câu trả lời hskk 30.xlsx`.
- Fixed assets REVIEW: `assets/hskk30/hskk3/hskk3_30_fixed_assets_review_v1.zip`.
- MP3 mẫu gốc, PDF đề mẫu và DOCX transcript nằm trong `assets/hskk30/hskk3/mẫu audio hskk 30/`.
- Parser đọc theo tên header, chuẩn hóa Unicode tiếng Việt/Trung, ghép theo mã đề và số câu. Validation yêu cầu 30 đề, 450 dòng mỗi workbook, 15 câu/đề, trống Q9–13 của đề 150/150, đáp án đủ 450/450 và không trùng/thiếu/sai thứ tự. Q1–8 của workbook đề và đáp án có thể khác chính tả/nội dung có chủ đích: audio câu hỏi dùng nguyên văn workbook đề, audio đáp án dùng nguyên văn workbook đáp án; sai khác được ghi vào report nhưng không chặn xuất.

## TTS và chất lượng

- Audio đề HSKK3 dùng Google Cloud TTS `cmn-CN-Standard-A` (nữ) và `cmn-CN-Standard-C` (nam). Audio đáp án dùng Amazon Polly Standard `Zhiyu`, giọng nữ cho tất cả câu; không fallback giữa engine.
- Áp dụng Amazon Polly Standard Zhiyu nữ cho answers ở các profile HSKK3, HSKK4, HSKK5, HSKK6 và HSKK7–9. Các cấp ngoài HSKK3 hiện chưa triển khai; số file answers sau này lấy theo số câu trong schema đã validation của cấp đó.
- TTS trả PCM LINEAR16, ghép trên PCM rồi encode một lần ở cuối thành M4A AAC-LC, 48 kHz mono, 96 kbps. Câu hỏi HSKK3 mặc định 0.70x; tốc độ được đưa vào cache key.
- Câu lẻ đọc giọng nữ, câu chẵn giọng nam. Câu trả lời dài dùng một voice cho toàn câu.
- Gain TTS được tính riêng theo giới tính từ loudness đo trên fixed speech assets. Fixed assets, nhạc và beep không bị tăng/giảm gain. Trần true peak đầu ra là −1 dBTP.
- Câu hỏi TTS Q1–8 và clip luyện tập Q14–15 dùng speed 0.70x theo xác nhận nghe của người dùng; Q14–15 không phát trong audio đề full. Answers Polly Zhiyu giữ 1.00x. Fixed assets, beep và các khoảng timer không đổi tốc độ.
- Answers chỉ xuất file riêng từng câu, không xuất M4A answers tổng hợp. HSKK3 hiện có 15 câu nên golden tạo 15 file; cấp khác dùng số câu đã validation của cấp đó.

## Trình tự audio đề HSKK3

- Part 1, Q1–8: intro/ba câu xác nhận thí sinh/hướng dẫn, số câu, nội dung TTS một lần, chờ 2.2 giây từ cuối câu đến beep gốc, rồi khoảng nhắc lại 10.58 giây cho Q1–7 và 11.09 giây cho Q8. Có đủ 8 câu và 8 beep gốc.
- Part 2, Q9–13: không đọc mô tả tranh hay đáp án; dùng fixed assets và năm khoảng trả lời khoảng 15.19 giây.
- Part 3, Q14–15: giữ `read_part3_questions=false` theo MP3 mẫu, PDF và transcript đã đối chiếu. Mỗi câu có khoảng chuẩn bị khoảng 180 giây và trả lời khoảng 90 giây.
- Không thêm nhạc intro/outro HSK chung. Outro khẩu ngữ lấy từ fixed asset HSKK.

## Cổng duyệt

- Bộ fixed assets có 19 file; hai clip hậu tố `_REVIEW` đã được đối chiếu bằng ASR với PDF/transcript và không nhận ra câu hỏi riêng của đề mẫu.
- Trạng thái hiện vẫn là `ASR_ONLY_USER_LISTEN_REQUIRED`: ranh giới cắt REVIEW chưa được người dùng xác nhận nghe trên golden mới.
- Sau validation, cho phép chọn và xuất từng đề HSKK3 riêng lẻ từ workbook. Không chạy nhiều đề trong một lần; `production_batch_approved=false`, HSKK4–9 vẫn khóa và không upload/deploy.

## Package mới cho Speaking Engine

- Module đóng gói riêng: `pipelines/hskk30_package.py`; UI HSKK nhập cặp Excel từ bất kỳ thư mục nào nếu giữ đúng schema 30×15, chọn một trong các mã 001–030, rồi chọn fixed assets, questions, answers hoặc package + manifest. HSK listening pipeline không thay đổi.
- Output mới: `output/hskk3/fixed_assets/`, `output/hskk3/full-exams/` và mỗi package `output/hskk3/hskk3-30-NNN/{questions,answers,manifest.json,qa-report.json}`. Mỗi đề có một M4A full trong thư mục `full-exams/`, 10 file question (Q1–8 và Q14–15), cùng 15 file answers riêng. Không có questions Q9–13 hoặc file answers tổng hợp.
- Fixed assets tách thành 43 event candidate cắt từ MP3 mẫu 320 kbps. Bản 19 asset/ZIP 32 kbps cũ không bị sửa và không dùng làm nguồn cắt mới. Xem [bảng mốc cắt và trạng thái review](HSKK30_HSKK3_fixed_asset_cut_review.md).
- Các golden đã xuất trước khi duyệt tốc độ 0.70x giữ nguyên file và hash. Lượt xuất HSKK3 tiếp theo dùng 0.70x cho Q1–8 và Q14–15; answers vẫn 1.00x. Không tự ghi đè audio full đã duyệt.
- Audio đề full được ghép từ các đoạn MP3 mẫu gốc và PCM LINEAR16 của câu hỏi rồi encode AAC một lần. Answers của workbook/mã đề được tổng hợp từ Excel bằng Polly Standard Zhiyu nữ; chỉ lưu file riêng từng câu, không tạo file tổng hợp. Số answers hiện tại là 15 cho HSKK3.
- Manifest schema `1.0.0` dùng relative paths; `read_part3_questions_in_mock_exam=false`, đáp án không tự phát trong mock. Countdown, active-to-active reference và natural head/tail tách riêng để tránh double-gap.
- Bộ fixed cuts mới vẫn cần bạn nghe duyệt. Golden cũ đã được duyệt về giọng, gain, cấu trúc/timing và tốc độ đáp án; mỗi export ghi trạng thái review và `production_batch_approved=false`. Chỉ một mã đề được xuất mỗi lượt.
