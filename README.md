# Vocab1337

Ứng dụng học từ vựng tiếng Anh chạy cục bộ (Local English Learning App) được xây dựng bằng Python và Flet, tích hợp nhận diện giọng nói (Faster-Whisper), phát âm (Edge-TTS), và tạo thử thách thông minh với AI (Gemini / Ollama).

---

## Cài đặt Vocab1337 trên Windows

Tải **Vocab1337-Setup.exe** từ bản phát hành mới nhất và chạy bộ cài. Ứng dụng cài cho tài khoản Windows hiện tại và có sẵn Python cùng giao diện Flet. [GitHub Releases](https://github.com/LeLeAAu/vocab1337/releases/latest)

Bản đã cài sẽ kiểm tra bản mới khi mở app. Chọn **Xem → Cập nhật** để tải, xác minh, cài và mở lại Vocab1337. Bạn cũng có thể kiểm tra trong **Cài đặt → Cập nhật ứng dụng**. Bài học, tiến độ và cài đặt được lưu trong `%LOCALAPPDATA%\Vocab1337`.

Nếu đang dùng bản chạy từ mã nguồn hoặc bản `.exe` độc lập cũ, hãy đóng ứng dụng rồi sao chép `brain_archive.db` và `settings.json` vào thư mục dữ liệu mới, nếu muốn chuyển dữ liệu. Nếu thư mục mới đã có dữ liệu học, hãy sao lưu trước khi chép đè.

Để phát hành bản kế tiếp, cập nhật `APP_VERSION` trong `app_version.py`, commit và push, rồi tạo và push tag khớp phiên bản. Workflow **Windows installer** sẽ build, kiểm tra cài đặt và đưa `Vocab1337-Setup.exe` lên GitHub Releases. Chạy workflow thủ công để lấy installer thử từ Artifacts.

## Chạy từ mã nguồn

## 🛠️ Yêu cầu hệ thống

- **Python**: 3.10 hoặc 3.11 (khuyến nghị Python 3.11)
- **Hệ điều hành**: Windows 10/11
- **Phần cứng**: CPU đa nhân (hoặc GPU NVIDIA hỗ trợ CUDA để tăng tốc Whisper & mô hình AI cục bộ)
- Microphone & Loa để sử dụng tính năng luyện phát âm và nghe

---

## 🚀 Hướng dẫn cài đặt

### 1. Clone repository
```bash
git clone https://github.com/<username>/vocab1337.git
cd vocab1337
```

### 2. Tạo môi trường ảo (Khuyến nghị)
```bash
python -m venv .venv
# Trên Windows:
.venv\Scripts\activate
```

### 3. Cài đặt các thư viện cần thiết
```bash
pip install -r requirements.txt
```

### 4. Cấu hình ứng dụng
Sao chép tệp mẫu cấu hình sang `settings.json`:
```bash
copy settings.example.json settings.json
```
Mở `settings.json` và điền cấu hình của bạn:
- `gemini_api_key`: Nhập API key của Google Gemini (nếu dùng Gemini).
- `openai_api_key`: Nhập API key của OpenAI (nếu dùng OpenAI).
- `ai_provider`: Lựa chọn `"gemini"`, `"openai"`, hoặc `"ollama"`.
- `device`: `"cuda"` (nếu có card NVIDIA) hoặc `"cpu"`.

---

## ▶️ Khởi chạy ứng dụng

- **Cách 1 (Nhanh nhất trên Windows)**:
  Chạy trực tiếp file:
  ```bash
  run.bat
  ```
  *(Script sẽ tự động kiểm tra môi trường và chạy ứng dụng)*

- **Cách 2 (Chạy lệnh thủ công)**:
  ```bash
  python main.py
  ```

---

## 📂 Cấu trúc dự án

Trong **Cài đặt → Chế độ ôn flashcard**, chọn **Học nhanh** để tăng điểm từ 0 đến 6 hoặc **Nhớ lâu** để ôn theo ngày đến hạn bằng FSRS. Lựa chọn áp dụng cho mọi bài học. [Cách tính điểm và chuyển đổi](docs/flashcard-review.md)

Trong tab **Tạo bằng AI**, chỉ cần nhập các từ tiếng Anh, ví dụ `pure, light, abundant`. AI tự tạo nghĩa tiếng Việt. Trong tab **Nhập tay**, bạn có thể nhập `[Pure]` trên một dòng và `Trong sạch, Tinh khiết` ở dòng dưới.

Trong nghĩa tóm tắt của flashcard, mỗi mục ngăn bằng dấu phẩy tạo một ô khi ôn tiếng Việt. Điền đủ các nghĩa theo thứ tự bất kỳ. Dùng `/` để ghi các cách dịch tương đương trong cùng một ô, ví dụ `Trong sạch / Liêm khiết, Tinh khiết`.

Nếu app chưa có cách dịch của bạn, chọn **Đối chiếu cách dịch → Chấp nhận và lưu** sau khi so với nghĩa mẫu. Bạn cũng có thể sửa các đáp án trong mục **Cách dịch khác được chấp nhận** của từ vựng. JSON hỗ trợ mảng `definition_vi_aliases`.

Khi tạo bài học AI bị lỗi, bạn có thể chọn **Thử lại bước bị lỗi** để giữ các phần đã hoàn thành hoặc **Làm lại từ đầu** theo nội dung hiện tại. Tiến trình được giữ khi còn ở màn hình tạo bài học. Xem [hướng dẫn và phạm vi khôi phục](docs/pipeline-retry.md).

```text
vocab1337/
├── main.py                     # Entry point & giao diện chính (Flet)
├── database.py                 # Quản lý SQLite (brain_archive.db) & bài học
├── audio_processor.py          # Xử lý âm thanh, ghi âm & Faster-Whisper
├── ai_generator.py             # Kết nối LLM (Gemini / Ollama / OpenAI)
├── tts_processor.py            # Chuyển văn bản thành giọng nói (Edge-TTS)
├── components/                 # Các thành phần giao diện (Flashcard, Reading, Quizzes, ...)
├── prompts/                    # Template prompt cho AI pipeline
├── lessons/                    # Dữ liệu bài học mẫu
├── requirements.txt            # Danh sách dependencies
├── settings.example.json       # Tệp mẫu cấu hình (không chứa API key)
└── AGENT.md                    # Hướng dẫn kỹ thuật và quy tắc code chi tiết
```

---

## 🤝 Đóng góp & Phát triển

Kiểm thử hồi quy (không cần API key, micro hoặc tải mô hình Whisper):
```bash
python -m unittest discover -s tests -v
```

Xem [ghi chú rà soát và cải thiện](docs/review-2026-11-15.md) để biết các lỗi đã sửa, ảnh UI và phạm vi kiểm tra.
Đợt tiếp theo: [cấu trúc UI, thông báo, cache Whisper, hủy AI và phát âm thanh web](docs/improvements-round-2.md). Sau khi cập nhật code, cài lại `requirements.txt` để có `flet-audio`.

1. Tạo branch mới cho tính năng hoặc bản sửa lỗi:
   ```bash
   git checkout -b feature/ten-tinh-nang
   ```
2. Đọc kỹ file [AGENT.md](AGENT.md) trước khi sửa code để nắm rõ các quy tắc luồng, cạm bẫy Flet và kiến trúc dự án.
3. Commit và tạo Pull Request để review.
