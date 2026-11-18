# HSKK 3.0 – HSKK3 audio profile

## Phạm vi và cấu trúc

- HSKK có profile, parser, TTS adapter và popup riêng; không dùng pipeline HSK phần nghe.
- Popup được mở từ mục `HSKK 3.0 – Khẩu ngữ`. Có các lựa chọn HSK3, HSK4, HSK5, HSK6 và HSK7–9; hiện chỉ HSK3 được kích hoạt.
- Tích hợp ở `app.pyw`; logic nằm trong `pipelines/hskk30_audio.py`, UI trong `pipelines/hskk30_audio_ui.py`, và adapter PCM Google trong `pipelines/hskk30_tts.py`.
- Cache HSKK tách khỏi cache phần nghe: `AppData/hskk30_audio_cache/pcm/hskk3_google_linear16_48k_v2`. Cache key gồm engine, voice, nội dung, tốc độ, định dạng PCM và phiên bản profile.

## Nguồn dữ liệu

- Workbook đề: `testdata/hskk/hskk3/audio đề thi hsk 3 30.xlsx`.
- Workbook đáp án: `testdata/hskk/hskk3/audio đáp án hskk 3-30.xlsx`.
- Fixed assets REVIEW: `assets/hskk30/hskk3/hskk3_30_fixed_assets_review_v1.zip`.
- MP3 mẫu gốc, PDF đề mẫu và DOCX transcript nằm trong `assets/hskk30/hskk3/mẫu audio hskk 30/`.
- Parser đọc theo tên header, chuẩn hóa Unicode tiếng Việt/Trung, ghép theo mã đề và số câu. Validation hiện yêu cầu 30 đề, 450 dòng mỗi workbook, 15 câu/đề, khớp Q1–8 240/240, trống Q9–13 của đề 150/150, đáp án đủ 450/450 và không trùng/thiếu/sai thứ tự.

## TTS và chất lượng

- HSKK3 chỉ dùng Google Cloud TTS `cmn-CN-Standard-A` (nữ) và `cmn-CN-Standard-C` (nam); không fallback sang Polly.
- TTS trả PCM LINEAR16, ghép trên PCM rồi encode một lần ở cuối thành M4A AAC-LC, 48 kHz mono, 96 kbps. Profile mặc định là 1.00x; tốc độ được đưa vào cache key.
- Câu lẻ đọc giọng nữ, câu chẵn giọng nam. Câu trả lời dài dùng một voice cho toàn câu.
- Gain TTS được tính riêng theo giới tính từ loudness đo trên fixed speech assets. Fixed assets, nhạc và beep không bị tăng/giảm gain. Trần true peak đầu ra là −1 dBTP.
- Export đáp án hỗ trợ một file tổng hợp có đọc số câu và 15 file riêng chỉ chứa câu trả lời. Bản golden hiện tại dùng 0.90x riêng cho file tổng hợp theo yêu cầu sau khi nghe; audio đề và file đáp án riêng giữ 1.00x.

## Trình tự audio đề HSKK3

- Part 1, Q1–8: intro/ba câu xác nhận thí sinh/hướng dẫn, số câu, nội dung TTS một lần, chờ 2.2 giây từ cuối câu đến beep gốc, rồi khoảng nhắc lại 10.58 giây cho Q1–7 và 11.09 giây cho Q8. Có đủ 8 câu và 8 beep gốc.
- Part 2, Q9–13: không đọc mô tả tranh hay đáp án; dùng fixed assets và năm khoảng trả lời khoảng 15.19 giây.
- Part 3, Q14–15: giữ `read_part3_questions=false` theo MP3 mẫu, PDF và transcript đã đối chiếu. Mỗi câu có khoảng chuẩn bị khoảng 180 giây và trả lời khoảng 90 giây.
- Không thêm nhạc intro/outro HSK chung. Outro khẩu ngữ lấy từ fixed asset HSKK.

## Cổng duyệt

- Bộ fixed assets có 19 file; hai clip hậu tố `_REVIEW` đã được đối chiếu bằng ASR với PDF/transcript và không nhận ra câu hỏi riêng của đề mẫu.
- Trạng thái hiện vẫn là `ASR_ONLY_USER_LISTEN_REQUIRED`: ranh giới cắt REVIEW chưa được người dùng xác nhận nghe trên golden mới.
- Chỉ xuất golden 001. `production_batch_approved=false`; không batch HSKK3 30 đề, không bật HSKK4–9, không upload/deploy cho đến khi người dùng nghe duyệt.
