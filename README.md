# Hệ thống Lưu trữ và Tìm kiếm Tiếng chim Tương đồng (Gói công việc Người 3 — Phần IV & V)

Hệ thống tìm kiếm **Top-5 bản ghi âm thanh tiếng chim tương đồng nhất** với một tệp âm thanh truy vấn bất kỳ (`.wav` hoặc `.mp3`, thuộc loài đã có hoặc chưa có trong cơ sở dữ liệu), sử dụng nhất quán bộ đặc trưng `birdfeat-1.1` (66 chiều lưu trữ → 62 chiều tìm kiếm chuẩn hóa Median/IQR) và cơ sở dữ liệu `bird_sound_db_v2` (500 bản ghi duy nhất từ `BirdDataset600`).

---

## 1. Cấu trúc thư mục dự án

```text
goi_ban_giao_nguoi_3/
├── BirdDataset600/                     # Kho tệp âm thanh gốc (500 bản ghi chính ánh xạ từ CSDL)
├── code/
│   ├── birdfeat.py                     # Module trích xuất 66D, chuẩn hóa 62D, khoảng cách 3 nhóm (Người 2)
│   ├── build_compare.py                # Script tạo tham số chuẩn hóa Median/IQR (Người 2)
│   ├── db.py                           # Lớp kết nối MySQL bird_sound_db_v2 + SQLite mirror tự động (Người 3)
│   ├── search_engine.py                # Lõi tìm kiếm Top-K, phân rã 3 nhóm, kết quả trung gian 4b (Người 3)
│   ├── search_cli.py                   # Công cụ tìm kiếm và xem lịch sử dòng lệnh (Người 3)
│   ├── app_streamlit.py                # Giao diện web Demo Streamlit (Phần IV-04 & Phần V - Người 3)
│   ├── verify_integration.py           # Kiểm thử tích hợp đầu-cuối IV-08 (9 tiêu chí)
│   └── run_experiments.py              # Bộ 5 kịch bản thực nghiệm & sinh biểu đồ (IV-05, IV-06)
├── sql/
│   ├── bird_sound_db_v2.sql            # File dump MySQL 8.x đầy đủ (500 vector 66D + 500 vector 62D)
│   └── truy_van_vector_62_cho_nguoi_3.sql  # 3 câu truy vấn SQL bàn giao cho Người 3
├── vector_reference/
│   ├── norm_params.json                # Tham số chuẩn hóa Median/IQR tham chiếu (n_ref = 500)
│   ├── extraction_log.csv              # Nhật ký trích xuất của Người 2
│   └── ...
├── data/
│   └── bird_sound_db_v2.sqlite         # Bản sao SQLite tự sinh từ bird_sound_db_v2.sql (dùng khi chưa cấu hình MySQL)
├── results/                            # Bảng số liệu CSV/JSON và 5 biểu đồ thực nghiệm PNG (IV-06, IV-08)
├── report/
│   └── bao_cao_phan_4_nguoi_3.md       # Báo cáo hoàn chỉnh Phần IV (Mục 4.1 → 4.6) & Checklist IV-08
├── .env.example                        # Mẫu cấu hình kết nối MySQL
├── requirements.txt                    # Danh sách thư viện Python
└── README.md                           # Tài liệu hướng dẫn này
```

---

## 2. Cài đặt môi trường

Môi trường ảo `.venv` đã được khởi tạo sẵn trong thư mục dự án. Nếu cần cài lại trên máy mới:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

---

## 3. Cấu hình Cơ sở dữ liệu (MySQL chính thức & SQLite mirror)

Hệ thống hỗ trợ **2 chế độ CSDL** với cùng một lược đồ bảng (`species`, `audio_recordings`, `audio_assets`, `feature_extraction_runs`, `feature_vectors`, `feature_norm_params`, `search_sessions`, `search_results`):

### Cách A — Kết nối MySQL 8.x (`bird_sound_db_v2`) *(Khuyến nghị khi bảo vệ)*
1. Tạo database và nạp file SQL dump:
   ```powershell
   mysql -u root -p -e "CREATE DATABASE IF NOT EXISTS bird_sound_db_v2 CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;"
   mysql -u root -p bird_sound_db_v2 < sql\bird_sound_db_v2.sql
   ```
2. Sao chép `.env.example` thành `.env` và điền `DB_PASSWORD` (và `DB_USER`/`DB_HOST`/`DB_PORT` nếu khác mặc định).
3. Kiểm tra kết nối:
   ```powershell
   .\.venv\Scripts\python.exe code\search_cli.py --backend mysql --status
   ```

### Cách B — Chạy ngay với SQLite mirror (tự sinh từ `sql/bird_sound_db_v2.sql`)
Nếu chưa cấu hình mật khẩu MySQL hoặc trình diễn trên máy không cài MySQL Server, chế độ `--backend auto` (mặc định) sẽ tự động dựng và dùng `data/bird_sound_db_v2.sqlite` chứa **đúng 500 bản ghi & 1.000 vector từ file dump `bird_sound_db_v2.sql`**:

```powershell
.\.venv\Scripts\python.exe code\search_cli.py --status
```

---

## 4. Hướng dẫn chạy hệ thống

### 4.1. Chạy giao diện Web Demo hiện đại (Khuyến nghị — Flask + HTML/CSS/JS)
```powershell
.\.venv\Scripts\python.exe code\web_app.py
```
Mở trình duyệt tại địa chỉ `http://127.0.0.1:5000`. Giao diện thiết kế riêng, tối giản, thuần tiếng Việt gồm 4 mục (`Tìm kiếm`, `Đặc trưng`, `Lịch sử`, `Thống kê`), hỗ trợ kéo thả tệp, tìm nhanh 500 loài mẫu theo tên tiếng Việt, trình phát âm thanh tùy biến có sóng nhạc, vòng tròn độ tương đồng và cửa sổ so sánh phổ Spectrogram.

*(Ngoài ra vẫn giữ phiên bản Streamlit tại `code\app_streamlit.py`, chạy bằng `.\.venv\Scripts\streamlit.exe run code\app_streamlit.py`.)*

### 4.2. Chạy tìm kiếm qua dòng lệnh (CLI)
```powershell
# Tìm kiếm Top-5 kèm minh họa bảng giá trị trung gian 66D -> 62D
.\.venv\Scripts\python.exe code\search_cli.py "BirdDataset600\002_Dẽ mỏ rộng (Calidris_falcinellus)\002_Dẽ mỏ rộng (Calidris_falcinellus).wav" --show-intermediate

# Xem 10 phiên tìm kiếm gần nhất đã lưu trong CSDL
.\.venv\Scripts\python.exe code\search_cli.py --history 10

# Xem chi tiết Top-5 của phiên số 1 (dùng câu SQL #3 của gói bàn giao)
.\.venv\Scripts\python.exe code\search_cli.py --session-id 1
```

### 4.3. Chạy kiểm thử tích hợp đầu-cuối (`IV-08`)
```powershell
.\.venv\Scripts\python.exe code\verify_integration.py --backend auto --n-wav 5 --n-mp3 5
```

### 4.4. Chạy lại toàn bộ 5 kịch bản thực nghiệm & sinh biểu đồ (`IV-05`, `IV-06`)
```powershell
.\.venv\Scripts\python.exe code\run_experiments.py
```

---

## 5. Tài liệu báo cáo
Nội dung hoàn chỉnh của Người 3 (**Báo cáo Phần IV: Mục 4.1 → 4.6**, sơ đồ quy trình, công thức, kết quả trung gian thật, bảng/biểu đồ 5 kịch bản thực nghiệm, đánh giá hạn chế và checklist tích hợp `IV-08`) nằm tại:
- `report/bao_cao_phan_4_nguoi_3.md`
