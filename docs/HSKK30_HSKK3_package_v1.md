# HSKK3 package cho Speaking Engine

## Cấu trúc golden 001 đã xuất

Golden mới nằm dưới `output/hskk3/` (thư mục output bị Git ignore):

```text
fixed_assets/{intro,part1,part2,part3,signals,outro}/
fixed_assets/manifest.json
hskk3-30-001/questions/q01.m4a ... q08.m4a, q14.m4a, q15.m4a
hskk3-30-001/answers/q01.m4a ... q15.m4a
hskk3-30-001/manifest.json
hskk3-30-001/qa-report.json
```

Đề 001 có đúng 25 M4A: 10 questions và 15 answers. Không có questions Q9–13, placeholder rỗng hoặc thư mục `full/`. Fixed assets là thư mục dùng chung, không bị nhân bản vào từng đề. Golden full cũ và 19 asset cũ vẫn nằm nguyên trong thư mục riêng của chúng.

## Voice, speed và cache

- Questions Q1–8 dùng Google Cloud Standard-A/C, nữ ở câu lẻ và nam ở câu chẵn; tốc độ 1.00x, gain nữ −3.9 dB và nam −4.5 dB. Tám PCM cache hiện có được dùng lại.
- Q14/Q15 lấy nguyên văn từ Excel đề, tạo bằng Standard-C cho Q14 và Standard-A cho Q15, speed 1.00x và gain theo voice đã duyệt. Hai cache đúng text/voice/speed chưa có nên phát sinh đúng hai lượt TTS mới.
- Questions không có số thứ tự, hướng dẫn, beep, chờ hoặc nhạc. Q14/Q15 chỉ dùng cho luyện tập; `play_question_in_mock_exam=false`.
- Answers Q1–15 được đối chiếu với Excel và copy byte nguyên trạng từ các file lẻ đã duyệt. Không encode lại; tốc độ riêng từng câu là 1.00x. File đáp án tổng hợp đã duyệt 0.90x không thuộc package này.
- AAC-LC, 48 kHz mono, khoảng 96 kbps. True peak các file đã xuất không vượt −1 dBTP.

## Fixed assets và cổng nghe duyệt

Bộ mới có 43 asset: intro 5, Part 1 12, Part 2 12, Part 3 12, signals 1 và outro 1. Các đoạn được cắt từ MP3 gốc 320 kbps; ZIP AAC 32 kbps chỉ được kiểm tra manifest/README và không dùng làm nguồn cắt. Bảng từng mốc nằm tại [HSKK30_HSKK3_fixed_asset_cut_review.md](HSKK30_HSKK3_fixed_asset_cut_review.md).

Ba câu hỏi xác nhận thí sinh được tách riêng, các khoảng chờ dài bị bỏ. Tiếng beep dùng từ MP3 mẫu. Vùng Q1 mẫu riêng 120.271–122.363 giây không có trong fixed assets. Lệnh bắt đầu Q1 vẫn là một clip review để không đoán thêm ranh giới; outro cũng giữ thành một clip review.

Mọi mốc cắt mới đang ở trạng thái `LISTENING_REQUIRED`. Golden cũ đã được người dùng duyệt về giọng, gain, cấu trúc, hiệu lệnh, timing và tốc độ audio đáp án; việc duyệt đó không tự phê duyệt các clip fixed mới hay cấu trúc package mới. `production_batch_approved=false`.

## Timing và manifest

Manifest version `1.0.0` chứa ID ổn định, path tương đối, nội dung/loại sự kiện, source cut, thời lượng mã hóa, natural head/tail, format, voice/speed/gain, duration của questions/answers, hash nguồn và SHA-256 từng asset.

Manifest đề ghi riêng countdown hiển thị và active-to-active reference:

- Part 1: câu nói đến beep 2200 ms; sau beep 10580 ms cho Q1–7 và 11090 ms cho Q8.
- Part 2: countdown hiển thị 15000 ms; active-to-active reference 15190 ms.
- Part 3: countdown 180000/90000 ms; reference đo mẫu riêng Q14/Q15 được giữ trong manifest.

Audio không chứa các khoảng silence dài. `qa-report.json` dựng lại lịch từ manifest và file hiện có, kiểm tra các path và báo cáo 91 sự kiện. Speaking Engine phải chọn một mô hình timer; không cộng cả countdown và active-to-active reference cùng lúc. `natural_head_ms`/`natural_tail_ms` cũng được ghi để app không cộng gap lần hai.

## Golden và kiểm tra

- Workbook parser-only: PASS, 30 đề/450 dòng mỗi file, Q1–8 khớp 240/240, Q9–13 đề trống 150/150, answers đủ 450/450.
- Package: đúng Q1–8/Q14–15, answers Q1–15, không có Q9–13 question audio, không có `full/`, các path/asset ID resolve, Q14/Q15 mock audio tắt.
- TTS mới: 2 calls; question PCM cache reuse: 8; answers: 15 file copy nguyên bản.
- Mọi manifest phát hành dùng relative path, không chứa đường dẫn máy hay API key.
- `tests.test_hskk30_audio` và `tests.test_hskk30_package` được dùng cho regression HSKK. Regression HSK1–9 được thực hiện theo yêu cầu tại lượt này; kết quả cuối được ghi trong review record.

Không có batch 30 đề, upload R2, deploy hoặc sửa repo Flutter trong golden này. Full QA tùy chọn (nếu bật trong UI) copy hai full file đã duyệt sang `output/hskk3-qa-full/`, nằm ngoài package phát hành; mặc định tắt.

## Import workbook và xuất một đề trong app

- Popup `HSKK 3.0 – Khẩu ngữ` cho chọn cặp Excel ở bất kỳ thư mục nào. Workbook phải giữ schema HSKK3 hiện hành: 30 mã đề, 450 dòng mỗi file, Q1–15 mỗi đề; parser ghép theo mã đề + số câu và kiểm tra đủ điều kiện trước TTS.
- Khi validation PASS, danh sách mã đề 001–030 lấy từ chính workbook. Mỗi lần chỉ chọn và xuất một mã đề; thao tác export không tự chạy hàng loạt.
- Package mode xuất `hskk3-30-NNN/{questions,answers,manifest.json,qa-report.json}`. Mã 001 từ workbook đã duyệt giữ nguyên 15 audio đáp án đã duyệt; workbook khác hoặc mã đề khác tổng hợp 15 câu trả lời bằng Google PCM và encode AAC-LC một lần ở 1.00x. Questions Q1–8 tiếp tục dùng chung PCM cache khi text/voice/speed trùng.
- Nếu output đã chứa cùng mã đề nhưng hash workbook khác, app dừng và yêu cầu chọn output folder mới, không ghi đè âm thanh cũ. Batch nhiều mã đề trong một lần chạy vẫn bị khóa.
- Các fixed asset mới vẫn là review candidates; manifest giữ `production_batch_approved=false` cho mọi mã đề.
