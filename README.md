# Pip's Story Meadow — Tự động hóa 100% từ tạo truyện → xuất video → đăng YouTube

Bộ mã nguồn chạy hoàn toàn miễn phí trên **GitHub Actions** (7 GB RAM, không lo tràn bộ nhớ như Render Free 512 MB). Đã đóng gói sẵn **5 ảnh màu nước đồng nhất** của cáo con Pip trong `assets/fallback_scenes/` và hàng đợi **20 ý tưởng tập đầu tiên** trong `data/topics_queue.json`.

## Lịch chạy tự động
- **Thứ 3 · Thứ 5 · Thứ 7 (16:00 giờ VN):** `publish_episode.yml` tự lấy 1 chủ đề `pending`, gọi Gemini viết kịch bản 12 cảnh, Edge-TTS đọc tiếng Anh (`en-US-AriaNeural`, chậm `-12%`), FFmpeg render video `1280×720` kèm chuyển động Ken Burns + phụ đề + thumbnail riêng, sau đó hẹn giờ đăng YouTube sau 2 tiếng (18:00 VN).
- **Chủ nhật (17:00 giờ VN):** `publish_compile.yml` gom tối đa 4 tập gần nhất, ghép thành video tuyển tập dài **15–20 phút** (đủ chuẩn bật quảng cáo mid-roll `>= 8 phút`) kèm timecode từng truyện và đăng lên YouTube.

- **Tự động bổ sung ý tưởng vô hạn:** Trong `scripts/1_generate_story.py`, mỗi khi số tập `pending` trong `data/topics_queue.json` giảm xuống dưới **3**, Gemini tự động sinh thêm **10 ý tưởng mùa mới** (Autumn Woods, Winter Meadow, Summer Creek, Spring Garden) không trùng tiêu đề cũ và lưu ngược lại repo.

## Cài đặt lần đầu (10 phút)
1. Tạo 1 repository mới (nên để **Private**) trên GitHub và đẩy toàn bộ thư mục này lên nhánh `main`.
2. *(Khuyến nghị)* Chép 1 file nhạc piano ru ngủ không bản quyền (từ YouTube Audio Library) vào `assets/bgm_lullaby.mp3` — nếu chưa có, video vẫn xuất bình thường chỉ có giọng đọc.
3. Lấy `YT_REFRESH_TOKEN` 1 lần trên máy tính cá nhân:
   - Vào Google Cloud Console → bật **YouTube Data API v3** → tạo OAuth 2.0 Client ID (loại Desktop App) → tải file JSON đổi tên thành `client_secret.json`.
   - Chạy: `pip install google-auth-oauthlib && python scripts/get_youtube_refresh_token.py`.
4. Vào **GitHub Repo → Settings → Secrets and variables → Actions** và thêm:
   - `GEMINI_API_KEYS`: 1 hoặc nhiều key Gemini cách nhau bằng dấu phẩy (tự động xoay vòng khi quá tải).
   - `YT_CLIENT_ID`
   - `YT_CLIENT_SECRET`
   - `YT_REFRESH_TOKEN`
   - `YT_PLAYLIST_ID`: *(tùy chọn)* ID playlist chính trên kênh YouTube để tự gom tập mới.
5. Vào tab **Actions** → chọn **Publish Pip Story Episode** → bấm **Run workflow** để chạy thử tập đầu tiên ngay!

## Lưu ý chính sách YouTube (cập nhật 11–12/2026)
- Từ **01/06/2026**: `videos.insert` có hạn mức riêng **100 video/ngày** (không còn bị giới hạn 6 video/ngày như trước).
- Từ **02/11/2026**: Video tải lên từ project OAuth chưa qua audit **không còn bị khóa ở Private**.
- Trong `scripts/4_upload_youtube.py` đã bật sẵn `selfDeclaredMadeForKids: true` để tuân thủ COPPA.
