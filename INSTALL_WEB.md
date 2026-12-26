# HƯỚNG DẪN TRIỂN KHAI LAN WEBAPP CHECKBHYT TỪ GITHUB

Tài liệu này hướng dẫn chi tiết cách tải mã nguồn hệ thống đối soát BHYT (LAN WebApp) từ GitHub, thiết lập môi trường và vận hành dịch vụ trong mạng LAN nội bộ bệnh viện.

---

## 1. Yêu cầu Hệ thống tối thiểu

*   **Hệ điều hành**: Windows 10/11 hoặc Windows Server 2016/2019/2022.
*   **Python**: Phiên bản 3.10 trở lên (Khuyến nghị **Python 3.13.x**).
*   **ODBC Driver**: Đã cài đặt **ODBC Driver 17 for SQL Server** (hoặc bản 18/SQL Server) trên máy chủ host để phục vụ pyodbc kết nối tới SQL HIS.
*   **Môi trường**: Máy chủ phải kết nối được vào mạng LAN nội bộ chứa cơ sở dữ liệu HIS của bệnh viện.

---

## 2. Các bước Cài đặt & Khởi chạy chi tiết

### Bước 1: Tải mã nguồn từ GitHub về máy tính
Mở công cụ dòng lệnh (PowerShell / Command Prompt) tại thư mục bạn muốn lưu trữ dự án và chạy lệnh:
```bash
git clone https://github.com/username/CHECKBHYT.git
cd CHECKBHYT
```
*(Thay thế URL trên bằng đường dẫn repository thực tế của bạn)*

### Bước 2: Khởi tạo môi trường ảo (Virtual Environment)
Việc sử dụng môi trường ảo giúp cô lập các thư viện của dự án, tránh xung đột hệ thống:
```powershell
# Tạo môi trường ảo tên là .venv
python -m venv .venv

# Kích hoạt môi trường ảo trên Windows
.\.venv\Scripts\activate
```

### Bước 3: Cài đặt các thư viện phụ thuộc & Trình duyệt Playwright
Đảm bảo bạn đã kích hoạt môi trường ảo (đầu dòng lệnh có chữ `(.venv)`). Tiến hành cài đặt:
```powershell
pip install --upgrade pip
pip install -r requirements.txt

# Cài đặt trình duyệt Chromium cho tính năng Tự động hóa Cổng BHYT (Playwright RPA)
playwright install chromium
```
*Ghi chú: File `requirements.txt` đã được tinh gọn chỉ giữ 12 thư viện thiết yếu phục vụ LAN WebApp (FastAPI, Uvicorn, SQLAlchemy, Jinja2, pandas, openpyxl, pyodbc, httpx, requests) và module Tự động hóa Cổng BHYT (Playwright, ddddocr); đã loại bỏ các thư viện bản Desktop cũ như PySide6/PyInstaller.*


### Bước 4: Khởi chạy Máy chủ LAN WebApp
Khởi động máy chủ dịch vụ bằng tập lệnh tích hợp sẵn:
```powershell
python web_app/run.py
```

Sau khi chạy lệnh, màn hình console sẽ tự động quét và in ra thông tin dạng:
```text
==================================================================
   HE THONG DOI SOAT BHYT MANG NOI BO (LAN WEBAPP) - BNH          
==================================================================
[*] May chu dang khoi chay tai IP LAN: 192.168.1.15
[*] Cac khoa lam sang truy cap qua dia chi:
    http://192.168.1.15:8000
------------------------------------------------------------------
[*] Tai khoan admin mac dinh:
   - Username: admin
   - Password: adminBHYT2026
   (Vui long dang nhap bang quyen IT de cau hinh SQL HIS va tao tk)
==================================================================
Khoi dong may chu uvicorn...
```

---

## 3. Cấu hình & Vận hành lần đầu (Nhiệm vụ của IT)

1.  **Đăng nhập Quản trị viên**:
    *   Mở trình duyệt và truy cập: `http://localhost:8000` (hoặc `http://<IP_MÁY_CHỦ>:8000` từ máy khách).
    *   Đăng nhập bằng tài khoản Quản trị mặc định: `admin` / `adminBHYT2026`.
2.  **Cấu hình kết nối SQL Server HIS**:
    *   Vào **Tab 1: Đồng bộ & Đối soát** (mặc định sẵn khoảng ngày **`Từ ngày` = ngày 01 đầu tháng**, **`Đến ngày` = hôm qua `Today - 1 ngày`** tương tự Công cụ Automation).
    *   Nhập đầy đủ thông tin kết nối SQL Server (IP, Database, Driver, Tài khoản sa — đồng thời phục vụ tính năng tự động tra cứu `MA_MAY` Read-Only trên `eHospital_ThienHanh_XML.dbo.XML3_CV130` ghép nhân sự `NhanVien`/`DM_PhongBan` từ `eHospital_ThienHanh` với kế thừa tự động `{database}_XML` nếu chưa có cấu hình riêng; mặc định lọc cứng `MA_MAY` rỗng cho lỗi thiếu mã máy, giữ nguyên 1-1 mọi dòng kể cả ca Nội trú có `STT = 0`, loại trừ dòng `DS cảnh báo`/mã `258` không kèm mã DVKT, tách ekip nhiều CCHN nối `;` kèm chuẩn hóa `Ð`/`Đ` để hiển thị tên cả ekip bằng `"; "` và lấy `Khoa thực hiện` theo thành viên đầu tiên có phòng ban, khớp tuần tự 1-1 `COUNTIFS` theo thời gian, xóa sạch thông tin cũ trong lịch sử khi `Tra cứu Mã máy SQL`, hỗ trợ cả khóa `_CC` và `/CC`).
    *   Tại **Công cụ Automation / Local Downloader / Client Runner**, Luồng C bổ sung ô tích chọn **mặc định bật sẵn** **`Tải kèm danh sách "Hồ sơ cảnh báo - Chưa đề nghị thanh toán"`**: tự động tải lỗi QĐ 3176 trước → vào `/DanhSachHSKCB/Index` tải `Hồ sơ cảnh báo - Chưa đề nghị thanh toán`, giữ nguyên mã lỗi (`258`, `259`...), gắn nhãn `"DS cảnh báo: <Miêu tả>"` → gộp chung thành 1 tệp `HoSoLoiChiTiet.xlsx` duy nhất (Luồng B `listbh.xlsx` giữ nguyên như cũ; `excel_service.load_hosoloichitiet()` cũng nhận thêm cột `Miêu tả` nếu upload thủ công).
    *   Bấm **"Lưu cấu hình"**, sau đó bấm **"Test kết nối SQL Server"** để xác nhận thông suốt.
    *   Tại **Tab 3 (Danh sách dữ liệu lỗi)**, bảng hiển thị hỗ trợ cuộn ngang/dọc mượt với 3 cột thao tác cố định bên trái (**Checkbox**, **Hành động** `Sửa / Duyệt` & `Lịch sử`, **Mã liên kết**) cùng bộ lọc theo **Khoa ĐTrị**, **Khoa TH**, **Nhóm lỗi** (`MA_MAY`, `VI_TINH`, `Lỗi thầu thuốc`, `Lỗi chung`), **Mã lỗi** và tìm nhanh; IT có thể tích chọn các ca đã xử lý xong (hoặc Check All theo bộ lọc) và bấm **"Lấy Script Reset ca lỗi"** (`POST /api/records/admin/loi/reset-sql`) để sinh script SQL reset cờ xuất XML copy chạy trên SSMS mà không làm thay đổi dữ liệu đang lưu trên hệ thống (dịch vụ `his_service.py` chạy hoàn toàn ở chế độ chỉ đọc).
3.  **Tạo tài khoản cho các Khoa Lâm Sàng**:
    *   Vào **Tab 4: Quản lý Khoa Phòng**.
    *   Nhập thông tin đăng nhập cho khoa (ví dụ: user `khoasan` / pass `123456`, map đúng tên khoa điều trị là `Sản` hoặc `Khoa Sản` tương ứng trên HIS).
    *   Bác sĩ lâm sàng của khoa đó sẽ đăng nhập bằng tài khoản này để xem và sửa lỗi.
4.  **Vận hành Tab 9: Kiểm tra XML Độc Lập (Validate XML V2)**:
    *   Vào **Tab 9: Kiểm tra XML**.
    *   Bấm **"⚙️ Cấu hình CSDL XML"** để xác nhận kết nối tới máy chủ CSDL XML (mặc định server `thsrvsql01`, database `eHospital_ThienHanh_XML`, bao phủ 15 bảng từ `XML1_CV130` đến `XML15_CV130`), có thể bấm **"🔌 Test kết nối CSDL XML"** ngay trong hộp thoại để xác thực kết nối Read-Only và đếm số bảng XML tồn tại qua `INFORMATION_SCHEMA.TABLES`.
    *   Bấm **"▶️ Kiểm tra XML ca chưa gửi cổng"** để hệ thống tự động lọc các ca chưa gửi thành công (`status != 'RESOLVED'`), truy vấn dữ liệu XML an toàn theo lô (`SELECT ... WITH (NOLOCK)`) và thực thi bộ quy tắc nghiệp vụ.
    *   Theo dõi tiến trình thời gian thực, xem chi tiết lỗi vi phạm và xuất báo cáo Excel (`BaoCao_ValidateXML_*.xlsx`) với đầy đủ 2 Sheet tổng hợp hồ sơ và chi tiết vi phạm.
    *   Hệ thống chạy hoàn toàn ở chế độ Read-Only, snapshot và kết quả lưu riêng tại tệp `web_app/xml_validation_v2.db`.

---

## 4. Hướng dẫn chạy WebApp dưới dạng Windows Service (Khuyên dùng)

Để WebApp tự động chạy ngầm mỗi khi máy chủ Windows Server khởi động (không cần mở cửa sổ dòng lệnh CMD liên tục):

### Cách 1: Sử dụng File Batch (.bat) kết hợp Task Scheduler
1.  Tạo một file đặt tên là `run_bg.bat` trong thư mục dự án với nội dung:
    ```bat
    @echo off
    cd /d d:\Project\newcheckBHYT\CHECKBHYT\CHECKBHYT
    call .venv\Scripts\activate.bat
    python web_app\run.py
    ```
2.  Mở **Windows Task Scheduler** và tạo một Task mới:
    *   *Trigger*: `At startup` (Khi khởi động máy).
    *   *Action*: `Start a program` $\rightarrow$ Chọn đường dẫn tới file `run_bg.bat`.
    *   *Security options*: Chọn `Run whether user is logged on or not` và tích chọn `Run with highest privileges`.

### Cách 2: Triển khai bằng công cụ NSSM (Khuyên dùng cho Server)
1.  Tải công cụ **NSSM** (Non-Sucking Service Manager) về máy chủ.
2.  Mở CMD bằng quyền Administrator và chạy lệnh:
    ```bash
    nssm.exe install CheckBHYTService
    ```
3.  Trên bảng GUI của NSSM hiện ra, điền thông tin:
    *   *Path*: `d:\Project\newcheckBHYT\CHECKBHYT\CHECKBHYT\.venv\Scripts\python.exe`
    *   *Startup directory*: `d:\Project\newcheckBHYT\CHECKBHYT\CHECKBHYT`
    *   *Arguments*: `web_app/run.py`
4.  Bấm **Install service**. Mở Trình quản lý Services của Windows (`services.msc`), tìm `CheckBHYTService` và bấm **Start**.

---

## 5. Hướng dẫn Vận hành bằng Giao diện Đồ họa (LaunchWebBHYT.py)

Ngoài cách dòng lệnh ở trên, hệ thống tích hợp sẵn công cụ GUI `LaunchWebBHYT.py` giúp quản trị viên thao tác nhanh:
```powershell
python LaunchWebBHYT.py
```
* **Tab 1: Thiết lập & Cài đặt môi trường:** Nhấn "Kích hoạt cài đặt thư viện & Chromium RPA" để tự động cài `requirements.txt` và Playwright Chromium vào môi trường ảo `.venv`.
* **Tab 2: Vận hành Hệ thống:** Khởi chạy máy chủ LAN WebApp chạy ngầm trong Windows, giám sát trạng thái máy chủ (ONLINE / STOPPED), kiểm tra IP LAN và mở trực tiếp trang quản trị (bao gồm `/portal-automation` với ô chọn Tháng/Năm quyết toán `#b_nam`, nút chạy gộp liên hoàn B $\rightarrow$ C $\rightarrow$ Đối soát, tự động xác thực `PK\x03\x04`, vượt phân trang >10 trang và cảnh báo `partial` nếu có gói lỗi).
* **Tab 3: Tự động khởi động (Auto-start):** Đăng ký tự động chạy cùng Windows Task Scheduler (`CheckBHYT_LAN_WebApp`) bằng cấu hình XML chuẩn Server 24/7 (`ExecutionTimeLimit=PT0S`, `WorkingDirectory`, chạy cả khi dùng UPS/pin, độ trễ 15s sau boot + tự nâng quyền UAC nếu cần, log tự động ghi về `web_app_server.log`), kèm nút **"Chạy thử tác vụ ngay"** để kiểm chứng trực tiếp không cần khởi động lại máy.

