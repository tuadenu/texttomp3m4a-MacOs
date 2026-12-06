# HSKK 3.0 package cho Speaking Engine

## Quy tắc đầu ra

- Mỗi đề thi có đúng một M4A full để nghe duyệt, bên cạnh các clip câu hỏi riêng dùng trong Speaking Engine.
- Không tạo M4A answers tổng hợp. Answers chỉ gồm file riêng từng câu.
- Số file answers lấy theo số câu của cấp đã validation. HSKK3 hiện có 15 câu nên xuất 15 file; các cấp khác có thể có số lượng khác.
- Answers dùng Amazon Polly Standard, giọng nữ Zhiyu, speed mặc định 1.00x. Cùng profile này được ghi cho HSKK3, HSKK4, HSKK5, HSKK6 và HSKK7–9; hiện chỉ HSKK3 được triển khai.
- Questions HSKK3 dùng Google Cloud TTS Standard-A/C. Hai engine không fallback cho nhau.
- Tốc độ câu hỏi HSKK3 đã được người dùng nghe duyệt ở 0.70x; answers giữ 1.00x.
- Đầu ra M4A là AAC-LC, 96 kbps, 48 kHz mono; tổng hợp trên PCM và chỉ encode ở bước cuối. True peak mục tiêu không vượt −1 dBTP.

## Cấu trúc package golden 001

Golden hiện tại nằm ở `output/hskk3/revised-excel-golden-2026-11-18/` (thư mục output bị Git ignore):

```text
fixed_assets/{intro,part1,part2,part3,signals,outro}/
fixed_assets/manifest.json
full-exams/hskk3-30-001.m4a
hskk3-30-001/questions/q01.m4a ... q08.m4a, q14.m4a, q15.m4a
hskk3-30-001/answers/q01.m4a ... q15.m4a
hskk3-30-001/manifest.json
hskk3-30-001/qa-report.json
```

HSKK3 golden có 26 M4A liên quan: một file đề full trong thư mục `full-exams/`, 10 question clip Q1–8/Q14–15 và 15 answer clip Q1–15 trong thư mục đề. Thư mục đề chỉ chứa `questions/`, `answers/`, `manifest.json`, `qa-report.json`. Không có question audio Q9–13 và không có file answers tổng hợp. Fixed assets là dữ liệu dùng chung, không được nhân bản vào package từng đề.

File đề full được ghép từ các cut của MP3 mẫu gốc 320 kbps và PCM LINEAR16 của questions, không giải mã rồi mã hóa lại các clip AAC riêng. Golden full dài 920.237 giây, 11,217,283 byte; schedule PCM là 920.187 giây. Format đo được là AAC-LC, 95,999 bps, 48 kHz mono; true peak −4.3 dBTP, integrated loudness −23.8 LUFS. Hash SHA-256: `71f8b252bbe68614e3ab870040ec2b1bb4576df00004bed1814f5dc7c909ae1f`.

Bản full này dùng cùng bố cục/timer với audio full đã được người dùng nghe duyệt; chỉ câu Q8 lấy nội dung mới từ workbook sửa. File full cũ đã duyệt trong `output/hskk3/hskk3-golden-001-google-standard-ac/` được giữ nguyên.

File đề không chứa answers. QA ghi nhận 8 câu Q1–8, 8 beep gốc, ba prompt thông tin thí sinh, năm khoảng trả lời Part 2, hai khoảng chuẩn bị và hai khoảng trả lời Part 3; 83 sự kiện có audio hoặc silence và 82 điểm nối qua kiểm tra, không clipping. Câu hỏi Q14–15 chỉ là clip luyện tập riêng; không được đọc trong mock exam theo `read_part3_questions_in_mock_exam=false`.

## Voice, speed và cache

- Questions Q1–8 dùng Google Cloud Standard-A/C, nữ ở câu lẻ và nam ở câu chẵn; speed 0.70x, gain nữ −3.9 dB và nam −4.5 dB.
- Q14/Q15 lấy nguyên văn từ workbook đề, dùng Standard-C cho Q14 và Standard-A cho Q15, speed 0.70x. Các câu này chỉ dùng cho luyện tập.
- Answers của golden được tổng hợp từ workbook đáp án bằng Amazon Polly Standard Zhiyu nữ ở 1.00x. Mỗi file chỉ chứa câu trả lời, không có số thứ tự, hướng dẫn thi hay khoảng chờ.
- Cache PCM của Polly answers tách khỏi cache questions Google. Cache key chứa profile, engine, voice, nội dung và speed; không dùng nguồn AAC 32 kbps làm cache PCM.

Golden package/full audio đã xuất trước khi người dùng duyệt tốc độ 0.70x vẫn giữ nguyên ở tốc độ cũ và không bị ghi đè. Các lần xuất tiếp theo áp dụng 0.70x cho câu hỏi; answers vẫn 1.00x.

## Fixed assets và cổng nghe duyệt

Bản cắt hiện tại có 43 asset candidate: intro 5, Part 1 12, Part 2 12, Part 3 12, signals 1 và outro 1. Các đoạn được cắt từ MP3 mẫu gốc; ZIP AAC 32 kbps chỉ dùng để kiểm tra README/manifest, không làm nguồn cắt. Bảng mốc nằm tại [HSKK30_HSKK3_fixed_asset_cut_review.md](HSKK30_HSKK3_fixed_asset_cut_review.md).

Vùng Q1 mẫu riêng 120.271–122.363 giây bị loại khỏi toàn bộ fixed cuts. Opening, lệnh bắt đầu Q1 và outro còn trạng thái review; mọi mốc cắt mới vẫn cần người dùng nghe duyệt. `production_batch_approved=false` cho đến khi người dùng duyệt golden.

## Timing và manifest

Manifest `1.0.0` lưu event order, relative path, ID asset, source cut, voice/speed/gain, thời lượng clip, natural head/tail, profile, hash nguồn và hash các audio. Các khoảng chờ của audio đề full gồm:

- Part 1: giữ timer đã duyệt 2,200 ms, sau beep 10,580 ms cho Q1–7 và 11,090 ms cho Q8. Manifest vẫn lưu natural head/tail; Speaking Engine không cộng lại phần silence này khi tự dựng timeline.
- Part 2: năm khoảng silence 15,000 ms.
- Part 3: hai khoảng chuẩn bị 180,000 ms và hai khoảng trả lời 90,000 ms.

`qa-report.json` dựng lại event order từ manifest, kiểm tra file và ghi timeline full riêng. Trong app Speaking Engine, chọn countdown hoặc active-to-active reference làm mô hình thời gian, không cộng hai giá trị cùng lúc; tính natural head/tail vào thời lượng để không chèn thêm gap.

## Validation và phạm vi

- Parser-only kiểm tra 30 đề/450 dòng mỗi workbook, 15 câu mỗi đề, ghép theo mã đề + số câu, Q9–13 ở workbook đề trống 150/150, answers đủ 450/450, không trùng/thiếu câu và đúng thứ tự. Q1–8 không bắt buộc trùng nội dung: câu hỏi TTS đọc nguyên văn workbook đề, đáp án TTS đọc nguyên văn workbook đáp án; các khác biệt được ghi nhận trong report.
- Workbook HSKK3 mới của golden có SHA-256 ghi trong `manifest.json`; QA kiểm tra 10 question clip, 15 answer clip, một đề full, path và format.
- UI chỉ cho xuất một mã đề HSKK3 mỗi lần. HSKK4–9 vẫn chưa kích hoạt. Không chạy batch 30 đề, upload hoặc deploy.
- Regression phần nghe HSK1–9 không thuộc phạm vi sửa HSKK này; các profile phần nghe không được thay đổi.

## Import workbook trong app

Popup `HSKK 3.0 – Khẩu ngữ` nhận cặp Excel từ thư mục do người dùng chọn. Workbook cần tuân theo schema HSKK3 hiện tại: 30 mã đề, 450 dòng mỗi workbook và Q1–15 mỗi đề. Parser ghép theo mã đề + số câu, rồi mới mở chức năng xuất.

Sau validation PASS, danh sách mã đề lấy từ workbook. `Package` tạo một file đề full trong `exam/`, question clips riêng và một answer clip cho mỗi câu hợp lệ trong workbook đáp án. Nếu output đã có cùng mã đề từ workbook hash khác, app dừng và yêu cầu chọn thư mục khác để tránh ghi đè.
