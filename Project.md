# Project: CheckBHYT LAN WebApp

## 1. Định hướng dự án

CheckBHYT hiện được định hướng là **LAN WebApp nội bộ bệnh viện** phục vụ đối soát dữ liệu BHYT sau khi hệ thống HIS/EMR/BHYT đã xuất và gửi XML lên cổng BHYT.

Ứng dụng không trực tiếp tạo XML và không trực tiếp gửi XML. Vai trò chính của hệ thống là:

- Lấy danh sách hồ sơ đáng lẽ phải gửi từ SQL Server HIS.
- Đọc danh sách hồ sơ đã gửi/đã được cổng hoặc phần mềm BHYT ghi nhận từ file `listbh.xlsx`.
- Đọc file lỗi chi tiết từ cổng BHYT, thường là `HoSoLoiChiTiet.xlsx`, sau khi các ca cần gửi lại đã được reset và hệ thống gửi XML bên ngoài gửi lại.
- Đối soát theo khóa nghiệp vụ `MA_LK`.
- Phân loại hồ sơ thành đã gửi, lỗi chi tiết, hoặc chưa gửi thành công.
- Lưu trạng thái xử lý vào SQLite nội bộ của webapp.
- Cho phòng IT và các khoa lâm sàng phối hợp xử lý lỗi theo trạng thái.
- Sinh câu lệnh SQL reset cờ xuất dữ liệu để hệ thống gửi XML bên ngoài gửi lại.
- Xuất báo cáo Excel phục vụ kiểm tra và lưu trữ.

Hệ thống hiện đã loại bỏ hoàn toàn bản desktop PySide6 cũ (`main.py`, `main02022026.py`, `KiemTraGuiBHYT.spec`) và mô-đun XML Validator V1 để tập trung phát triển thống nhất trên kiến trúc LAN WebApp:

- `web_app/main.py`
- `web_app/run.py`
- `web_app/services/*`
- `web_app/xml_validator_v2/*`
- `web_app/templates/*`
- `portal_downloader/*` & `client_runner/*`
- `LaunchWebBHYT.py`

## 2. Mô hình triển khai thực tế

Webapp được thiết kế để chạy trong **mạng LAN local, không phụ thuộc internet khi vận hành hằng ngày**.

Mô hình máy chủ dự kiến:

- Một máy Windows đặt trong bệnh viện.
- Máy có 2 card mạng:
  - Card mạng local/LAN bệnh viện: dùng cho các khoa truy cập webapp và kết nối SQL Server HIS.
  - Card mạng internet: dùng khi cần cài đặt thư viện, cập nhật mã nguồn, hoặc hỗ trợ từ xa nếu được phép.
- Khi vận hành chính thức, các máy khoa truy cập qua địa chỉ LAN, ví dụ `http://<IP_LAN_MAY_CHU>:8000`.
- Dữ liệu nghiệp vụ và file upload nằm nội bộ trên máy chủ.
- Không cần client cài phần mềm, chỉ cần trình duyệt trong mạng LAN.

Điểm cần cấu hình ở tầng hạ tầng:

- Máy chủ phải ping/kết nối được SQL Server HIS qua LAN.
- Firewall Windows phải mở port webapp, mặc định `8000`, cho mạng nội bộ.
- Các máy khoa chỉ cần truy cập IP LAN của máy chủ, không dùng IP internet.
- Nếu máy có nhiều card mạng, cần xác định đúng IP LAN để thông báo cho các khoa.
- Không public webapp ra internet nếu chưa bổ sung bảo mật tương ứng.

## 3. Công nghệ sử dụng

Backend webapp:

- Python 3.10+; khuyến nghị Python 3.13.x.
- FastAPI.
- Uvicorn.
- SQLAlchemy.
- SQLite để lưu trạng thái nội bộ webapp.
- pandas, openpyxl để xử lý Excel.
- pyodbc để kết nối SQL Server HIS.
- Jinja2 templates cho giao diện HTML.

Desktop/launcher:

- `LaunchWebBHYT.py`: launcher Tkinter để cài dependency, chọn thư mục, chọn port, khởi động/dừng server nền và đăng ký tự động chạy Windows Task Scheduler.

File quan trọng:

- `requirements.txt`: danh sách 12 thư viện tinh gọn dành riêng cho LAN WebApp & Playwright RPA (`fastapi`, `uvicorn`, `jinja2`, `python-multipart`, `sqlalchemy`, `pandas`, `openpyxl`, `pyodbc`, `playwright`, `ddddocr`, `httpx`, `requests`).
- `INSTALL_WEB.md`: hướng dẫn triển khai webapp.
- `web_app/run.py`: entry point chạy server LAN.
- `web_app/main.py`: FastAPI app, routes, API, scheduler, seed dữ liệu mặc định, tích hợp trực tiếp XML Validator chạy nền qua BackgroundTasks, API tải Client RPA Runner.
- `web_app/database.py`: SQLite engine/session.
- `web_app/models.py`: models dữ liệu nội bộ.
- `web_app/auth.py`: đăng nhập và phân quyền.
- `web_app/services/his_service.py`: kết nối SQL HIS thuần chỉ đọc (đã gỡ bỏ các hàm ghi trực tiếp `run_update_sql`, `execute_reset`), cache, chuẩn hóa SQL, và chỉ sinh chuỗi reset/unlock SQL để copy chạy trên SSMS.
- `web_app/services/excel_service.py`: đọc `listbh.xlsx`, `HoSoLoiChiTiet.xlsx`.
- `web_app/services/compare_service.py`: logic đối soát và lưu trạng thái (bao gồm `sync_archive_error()` với tùy chọn `overwrite_service_details` khi làm mới tra cứu Mã máy).
- `web_app/services/ma_may_lookup_service.py`: dịch vụ tự động nhận diện lỗi `MA_MAY` (bao phủ cả biến thể `MÃ MÁY`/`MA MAY`/`MAMAY`/`MÃ THIẾT BỊ` và lỗi sai danh mục/định dạng; loại trừ dòng `DS cảnh báo` và mã `258` không có mã DVKT để không tra cứu SQL `XML3_CV130` cho hồ sơ cảnh báo; lọc `_is_valid_dv_code()` bắt buộc có chữ số & dấu phân tách để không bắt nhầm chữ thường), truy vấn Read-Only (`WITH (NOLOCK)`) trên `XML3_CV130` & `XML1_CV130` (hỗ trợ cả mô hình tách 2 DB: `eHospital_ThienHanh_XML` chứa `XML3_CV130`/`XML1_CV130` và `eHospital_ThienHanh` chứa `NhanVien`/`DM_PhongBan`, tự kế thừa `{database}_XML` nếu chưa có cấu hình XML riêng; tự động mở rộng khóa `_CC` và `/CC` rồi chuẩn hóa về `/CC`), mặc định lọc cứng `WHERE (x.MA_MAY IS NULL OR LTRIM(RTRIM(x.MA_MAY)) = '')` cho lỗi thiếu mã máy (chỉ tắt lọc khi có bản ghi `is_format_error=True`), dùng `OUTER APPLY (SELECT TOP 1 ...)` chống nhân bản JOIN nhưng **giữ nguyên 1-1 mọi dòng** (không gộp theo `STT` vì ca Nội trú trên `XML3_CV130` luôn lưu `STT = 0` và không chép đè `MA_MAY`). Xử lý chuỗi ekip nhiều CCHN ngăn cách bởi `;` kèm chuẩn hóa ký tự `Ð` (`U+00D0`) ↔ `Đ` (`U+0110`): `Người thực hiện` nối tên tất cả thành viên ekip bằng `"; "` (giữ nguyên mã nếu chưa có trong `NhanVien`), `Khoa thực hiện` lấy phòng ban của thành viên đầu tiên có `TenPhongBan`. Khớp tuần tự 1-1 (`COUNTIFS`) theo `(NGAY_YL, NGAY_TH_YL, NGAY_KQ, STT)` trong phạm vi `(MA_LK, MA_DICH_VU)` (tuyệt đối cấm lỗi thiếu mã máy nhận dòng có `MA_MAY` khác rỗng; chỉ tra `(MA_LK, STT)` khi thiếu `MA_DICH_VU` và `STT > 0`), giữ chỗ `already_assigned_records` chống gán trùng và đồng bộ xóa trắng dữ liệu sai cũ trên cả `Record` lẫn `ErrorHistoryArchive` khi `force_refresh=True`, khử trùng lặp an toàn đầu ra (`deduplicate_loi_records`) và xuất Excel danh sách lỗi chuẩn 4 sheet (`Lỗi chung`, `Vi tính`, `Lỗi thầu thuốc`, `Tra cứu` khớp 1-1 nhờ đưa `motaloi` vào khóa lọc trùng `tc_key`).
- `web_app/services/portal_automation.py`: module Playwright RPA tự động hóa Cổng BHYT thế hệ mới (Native Chrome/Edge, Auto-OCR + Cầu nối Captcha phân luồng token về máy trạm, Monotonic Log SSE, nút Dừng luồng khẩn cấp, Luồng C Direct URL kèm tùy chọn **mặc định bật sẵn** tự động tải & chuẩn hóa danh sách **`Hồ sơ cảnh báo - Chưa đề nghị thanh toán`** tại `/DanhSachHSKCB/Index` qua `normalize_warning_excel_to_loi_df()` gắn nhãn `"DS cảnh báo: <Miêu tả>"`, giữ nguyên mã lỗi `258`/`259` rồi gộp chung vào `HoSoLoiChiTiet.xlsx`; Luồng B cả tháng timeout 1200s kèm Heartbeat giữ nguyên `listbh.xlsx` như cũ).
- `portal_downloader/`: bộ công cụ tải & gộp hồ sơ BHYT chạy trực tiếp tại chỗ trên máy đang thao tác (`downloader_server.py`, `Chay_Tool_Tai_BHYT.bat`, `templates/index.html`), hỗ trợ Auto-OCR và Popup xác thực Captcha trực tiếp, bật trình duyệt trước mặt người dùng và 1-click gửi file lên Máy chủ CHECKBHYT để đối soát CSDL.
- `Chay_Tool_Tai_BHYT.bat`: tệp thực thi 1-click tại thư mục gốc khởi động nhanh công cụ tải dữ liệu BHYT cục bộ.
- `client_runner/`: bộ công cụ RPA Runner chạy trên máy trạm (`client_agent.py`, `Cai_Dat_May_Tram.bat`, `Chay_RPA_May_Tram.bat`).
- `web_app/xml_validator_v2/`: thư mục chứa hệ thống Validate XML độc lập thế hệ mới tại Tab 9 (`/api/admin/xml-v2/*`).
  - `source_adapter.py`: Bộ truy vấn SQL Server XML chỉ đọc (`SELECT ... FROM dbo.XML1_CV130..XML15_CV130 WITH (NOLOCK)` theo lô `MA_LK`, hỗ trợ chuyển đổi hậu tố cấp cứu `_CC` sang `/CC` mà không cắt bỏ hậu tố), tuyệt đối không ghi dữ liệu hoặc gọi SP tạo XML.
  - `models.py` & `db.py`: CSDL SQLite độc lập riêng biệt (`xml_validation_v2.db`) với các bảng `val_runs`, `val_case_snapshots`, `val_results`, `val_errors`, `val_rule_catalog`.
  - `catalog.py`: Danh mục 123 quy tắc kiểm tra XML (gồm 116 quy tắc logic gốc trích xuất từ tài liệu GDH & TLGDH và 7 nhóm quy tắc CTN 4750).
  - `rules/`: Triển khai độc lập 4 mô-đun quy tắc: `rules_9324.py` (12 quy tắc), `rules_4210.py` (50 quy tắc — thực thi trực tiếp 43/50), `rules_4750.py` (54 quy tắc — thực thi trực tiếp 51/54, hỗ trợ chuẩn tên trường CV130 `MA_THE_BHYT`, `MA_LY_DO_VNT`, `T_TONGCHI_BH`, `THANH_TIEN_BH`), và `rules_4750_ctn.py` (7 nhóm quy tắc CTN 4750), sử dụng kiểu số học `Decimal` chống trôi sai số (tổng cộng 113/123 quy tắc thực thi trực tiếp).
  - `rule_engine.py`: Bộ máy phát hiện chuẩn tự động và tổng hợp 7 trạng thái kết quả (`HAS_ERRORS`, `NO_ERRORS_FOUND`, `MISSING_XML`, `INCOMPLETE_DATA`, `RULESET_UNDETERMINED`, `VALIDATION_FAILED`, `PARTIAL`).
  - `validation_service.py`: Điều phối đợt kiểm tra, quản lý tiến trình ngầm và lưu snapshot truy vết.
  - `report_exporter.py`: Xuất file Excel báo cáo lỗi chi tiết.
  - `router.py`: REST API router phục vụ Tab 9.
- `web_app/templates/admin.html`: giao diện phòng IT (Đối soát HIS/BHYT, Quản lý tài khoản khoa, Tab 9 Kiểm tra XML BHYT thế hệ mới, card liên kết tới Trung tâm Tự động hóa Cổng BHYT).
- `web_app/templates/portal_automation.html`: màn hình chuyên biệt độc lập (`/portal-automation`) phục vụ vận hành Luồng B & Luồng C thế hệ mới với Live-Streaming Log SSE, phân luồng Captcha theo client token, nút Dừng khẩn cấp, cụm cấu hình dùng chung tài khoản BHYT và ô chọn Khoảng ngày (Từ ngày - Đến ngày) để đối soát CSDL SQL HIS linh hoạt 1-click.
- `web_app/templates/department.html`: giao diện khoa lâm sàng.
- `web_app/templates/login.html`: đăng nhập.


File sinh trong runtime (cố định tuyệt đối theo `BASE_DIR` trong `web_app/`):

- `web_app/app_state.db`: SQLite lưu trạng thái Nhánh A.
- `web_app/xml_validation_v2.db`: SQLite lưu kết quả & snapshot Nhánh B (Tab 9).
- `web_app/uploaded_files/`: file Excel upload và file export.
- `web_app/cache_sql/`: cache dữ liệu SQL HIS.
- `launcher_config.json`: cấu hình launcher.

Lưu ý: `web_app/database.py` và `web_app/main.py` sử dụng đường dẫn tuyệt đối theo `BASE_DIR` (`os.path.dirname(os.path.abspath(__file__))`), đảm bảo không phát sinh CSDL hoặc thư mục upload thừa khi chạy hoặc import từ bất kỳ thư mục làm việc nào; vẫn khuyến nghị khởi chạy bằng `python web_app/run.py` hoặc `LaunchWebBHYT.py`.

## 4. Tài khoản và phân quyền

Webapp hiện có 2 vai trò:

- `admin`: phòng IT/quản trị hệ thống.
- `user`: tài khoản khoa/phòng lâm sàng.

Tài khoản admin mặc định được tạo khi app chạy lần đầu:

- Username: `admin`
- Password: `adminBHYT2026`

Việc cần làm khi triển khai thật:

- Đăng nhập admin lần đầu.
- Tạo tài khoản riêng cho từng khoa.
- Map chính xác `department_name` với tên khoa trả về từ stored procedure HIS, vì khoa chỉ thấy hồ sơ có `Record.ten_khoa == User.department_name`.
- Nên bổ sung chức năng đổi mật khẩu admin mặc định hoặc đổi trực tiếp trong DB trước khi dùng chính thức.

## 5. Nguồn dữ liệu đầu vào

### 5.1. SQL Server HIS

Webapp lấy danh sách hồ sơ đáng lẽ phải gửi bằng 2 stored procedure:

- Ngoại trú:
  - `dbo.sp_BCVP_DsDeNghiThanhToanBHYT_NgoaiTru_Optimized`
- Nội trú:
  - `dbo.sp_BCVP_DsDeNghiThanhToanBHYT_NoiTru_Optimized`

Tham số truyền vào:

- `@TuNgay`
- `@DenNgay`

Định dạng ngày truyền vào SQL: `yyyyMMdd`, ví dụ `20260527`.

Cột bắt buộc từ SP ngoại trú:

- `TenBenhNhan`
- `SoBHYT`
- `Column4`
- `SoPhieuThanhToanNgoaiTru`
- `NgayRa`
- `Tongcong`: Tổng số tiền chi phí của ca bệnh.
- `QuyBHYT_ChiTra`: Tổng số tiền quỹ BHYT chi trả cho ca bệnh.

Cột bắt buộc từ SP nội trú:

- `TenBenhNhan`
- `SoBHYT`
- `SoPhieu_BA`
- `khoadieutri`
- `NgayRa`
- `Tongcong`: Tổng số tiền chi phí của ca bệnh.
- `QuyBHYT_ChiTra`: Tổng số tiền quỹ BHYT chi trả cho ca bệnh.

### 5.2. File danh sách đã gửi BHYT

File upload trên tab admin: `listbh.xlsx`.

Cột mặc định:

- `Mã liên kết`: mã liên kết hồ sơ.
- `Ngày ra`: ngày ra để lọc theo khoảng đối soát.

Khi đọc file, hệ thống chuẩn hóa thành:

- `MA_LK`
- `_ngay`

Ý nghĩa nghiệp vụ: file này đại diện cho danh sách hồ sơ đã gửi hoặc đã được cổng/phần mềm BHYT ghi nhận.

### 5.3. File lỗi chi tiết BHYT

File upload trên tab admin: `HoSoLoiChiTiet.xlsx`.

Cột bắt buộc:

- `MA_LK`

Cột tùy chọn:

- `MALOI`
- `MOTALOI`
- `Ngày ra`

Nếu thiếu `MALOI` hoặc `MOTALOI`, hệ thống tự tạo cột rỗng.

Ý nghĩa nghiệp vụ: đây là danh sách hồ sơ cổng BHYT trả lỗi sau khi hệ thống bên ngoài đã gửi hồ sơ lên cổng. Trong quy trình chuẩn, file này thường xuất hiện sau bước đối soát `listbh`, reset các ca chưa đẩy, và gửi lại.

## 6. Chuẩn hóa dữ liệu nghiệp vụ

Khóa chính xuyên suốt hệ thống là `MA_LK`.

Quy tắc chuẩn hóa `MA_LK`:

- Nếu null/NaN thì đưa về chuỗi rỗng.
- Ép sang chuỗi.
- `strip()` khoảng trắng đầu cuối.
- Thay toàn bộ `_CC`/`_cc` bằng `/CC` (case-insensitive regex).

Ngoại trú:

- `Loại ca` = `Ngoại trú`
- `MA_LK` = `column4` (fallback `SoPhieu_BA`, `sobenhan`, `ma_lk`)
- `Họ tên` = `TenBenhNhan`
- `Mã thẻ` = `SoBHYT`
- `Tên khoa` = lấy từ cột `Ten_Phong_Kham` / `TenKhoa` của SP; nếu SP chưa trả về thì `fetch_phong_kham_ngoai_tru()` tự động truy vấn bảng `KhamBenh` + `TiepNhan` + `DM_PhongBan`, fallback về `"Khám bệnh"` nếu rỗng.
- `Mã y tế` = `ma_bn` (fallback `SoPhieuThanhToanNgoaiTru`)
- `Ngày ra viện` = `NgayRa`

Nội trú:

- `Loại ca` = `Nội trú`
- `MA_LK` = `column4` / `sobenhan` / `SoPhieu_BA` / `ma_lk` (chuẩn hóa `_cc` $\rightarrow$ `/CC` qua `chuan_hoa_ma_lk()`)
- `Họ tên` = `TenBenhNhan`
- `Mã thẻ` = `SoBHYT`
- `Tên khoa` = `khoadieutri`
- `Mã y tế` = `ma_bn` (hoặc rỗng nếu không có)
- `Ngày ra viện` = `NgayRa`

Sau khi ghép ngoại trú và nội trú:

- Bỏ dòng không có `MA_LK`.
- Chuẩn hóa lại `MA_LK`.
- Bỏ trùng theo `MA_LK`, giữ dòng đầu tiên.

## 7. Mô hình dữ liệu SQLite nội bộ

SQLite lưu trạng thái vận hành của webapp, không thay thế SQL Server HIS (`web_app/database.py` cấu hình `timeout=30`, `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, `PRAGMA busy_timeout=30000` để hạn chế khóa DB khi đọc/ghi đồng thời).

Các bảng chính:

- `users`: tài khoản admin/khoa.
- `app_config`: cấu hình kết nối SQL Server HIS, SP, tự đồng bộ, và thông tin đăng nhập tự động hóa Cổng BHYT (`portal_url`, `portal_ma_cskcb`, `portal_username`, `portal_password`).
- `records`: hồ sơ đối soát và trạng thái xử lý hiện tại (gồm `ma_lk`, `ho_ten`, `ma_the`, `ten_khoa`, `loai_ca`, `ngay_ra_vien`, `tong_tien`, `tien_bhyt`, `maloi`, `motaloi`, `ma_dich_vu`, `ten_dich_vu`, `ngay_yl`, `ngay_th_yl`, `ngay_kq`, `nguoi_thuc_hien`, `khoa_thuc_hien`, `ma_may`, `type_group`, `status`, `note`, `his_unlock_status`).
- `record_logs`: nhật ký lịch sử thay đổi trạng thái/ghi chú từng ca.
- `error_definitions`: danh mục hướng dẫn lỗi theo `MALOI` và từ khóa trong `MOTALOI` (đã bao gồm `MA_MAY`, `MA_DOITUONG_KCB`, `MA_THE_BHYT`).
- `error_history_archive`: cơ sở dữ liệu lưu trữ vĩnh viễn tất cả các dòng lỗi từng phát sinh qua các đợt đối soát (lưu `ma_lk`, `ho_ten`, `ma_the`, `ten_khoa`, `loai_ca`, `tong_tien`, `tien_bhyt`, `maloi`, `motaloi`, `ma_dich_vu`, `ten_dich_vu`, `ngay_yl`, `ngay_th_yl`, `ngay_kq`, `nguoi_thuc_hien`, `khoa_thuc_hien`, `ma_may`, `thang_doi_soat`, `status`, `first_detected_at`, `resolved_at`, `resolved_by`, `note_history`).

> **Quy tắc tổng hợp tài chính theo tháng:** Khi tính tổng chi phí (`tong_tien`) và tiền BHYT chi trả (`tien_bhyt`), hệ thống luôn gom nhóm và tính dựa trên **số ca bệnh duy nhất (`MA_LK`)**, không tính lặp theo dòng lỗi (một ca bệnh có thể phát sinh nhiều dòng lỗi khác nhau nhưng số tiền chỉ được tính một lần cho ca bệnh đó).

Trạng thái `Record.status`:

- `PENDING`: đang chờ xử lý.
- `WAITING_REVIEW`: khoa đã nhập ghi chú/sửa lỗi và gửi IT duyệt.
- `WAITING_RESEND`: IT đã sinh/copy SQL reset, đang chờ hệ thống bên ngoài gửi XML lại.
- `RESOLVED`: lần đối soát sau đã thấy hồ sơ xuất hiện trong `listbh`, hoặc IT chủ động xác nhận hoàn tất thủ công.

Nhóm `Record.type_group`:

- `FAIL`: có trong SQL HIS nhưng chưa có trong danh sách bảo hiểm đã gửi (`listbh`) và cũng chưa có trong danh sách lỗi chi tiết (`HoSoLoiChiTiet.xlsx`).
- `LOI`: có lỗi chi tiết từ `HoSoLoiChiTiet.xlsx`.

Trạng thái mở khóa HIS:

- `NORMAL`: bình thường.
- `UNLOCKED`: IT đã trả về khoa/mở khóa để khoa sửa.

## 8. Quy trình đang thực thi hiện tại trong code

Đây là quy trình thực tế hiện đang chạy theo code trong `web_app/main.py` và `web_app/services/*`.

### 8.1. Khởi động hệ thống

1. IT chạy:

```powershell
python web_app/run.py
```

2. `run.py`:

- Chuyển working directory vào `web_app`.
- Đọc port từ `--port` hoặc biến môi trường `BHYT_PORT`, mặc định `8000`.
- In IP LAN dò được.
- Chạy Uvicorn với `host="0.0.0.0"`, mặc định tắt auto-reload (`reload=False`, chỉ bật khi truyền `--reload` hoặc `BHYT_RELOAD=1`) để tránh nhân bản worker gây tranh chấp cổng.

3. `web_app/main.py` khi import:

- Tạo bảng SQLite nếu chưa có.
- Tự migrate nhẹ một số cột mới trong `app_config` và `records`.
- Seed admin mặc định nếu chưa có.
- Seed cấu hình mặc định nếu chưa có.
- Seed danh mục lỗi mẫu nếu chưa có.
- Khởi động scheduler tự đồng bộ khi FastAPI startup.

### 8.2. Đăng nhập và điều hướng

1. Người dùng truy cập `/`.
2. Nếu chưa có cookie session, chuyển về `/login`.
3. Sau khi login:

- Nếu role `admin`, chuyển `/admin`.
- Nếu role `user`, chuyển `/department`.

Hiện session cookie lưu username trong cookie `checkbh_session`.

### 8.3. Cấu hình HIS

Phòng IT vào tab admin `Đồng bộ & Đối soát`:

1. Chọn ODBC driver.
2. Nhập server SQL HIS.
3. Nhập database.
4. Chọn `Windows Auth` hoặc `SQL Auth`.
5. Nhập user/password nếu dùng SQL Auth.
6. Nhập SP ngoại trú/nội trú nếu khác mặc định.
7. Bấm `Lưu cấu hình`.
8. Bấm `Test kết nối SQL Server`.

API liên quan:

- `GET /api/config`
- `POST /api/config`
- `GET /api/config/drivers`
- `POST /api/config/test-connection`

Password HIS hiện được lưu dạng XOR/base64 trong SQLite. Đây chỉ là che giấu cơ bản, chưa phải mã hóa mạnh.

### 8.4. Upload file đối soát

Admin upload:

- `listbh.xlsx` qua `POST /api/upload/listbh`: đọc xác thực Excel bằng `load_listbh()` (`read_excel_preserving_ma_lk()` dùng `openpyxl read_only=True`, giới hạn `max_row = len(df) + 1`, bỏ dòng trống và khử trùng `MA_LK` trong RAM, vector hóa ngày qua `parse_datetime_to_date`), truyền DataFrame đã nạp sang `_save_and_archive_listbh()` để **lưu nguyên vẹn 100% byte gốc** vào `uploaded_files/listbh.xlsx` (không cắt cột, không sửa/gộp nhân dòng), dọn các tệp `listbh_YYYY_MM.xlsx` cũ nếu có và gạch nợ `RESOLVED` tức thì (bỏ qua gạch nợ trùng nếu `SYNC_PROGRESS["active"]` đang chạy).
- `HoSoLoiChiTiet.xlsx` qua `POST /api/upload/loi`.

Lưu trữ tệp:

- `uploaded_files/listbh.xlsx` (lưu nguyên bản 100% cấu trúc 22 cột gốc tải từ Cổng/Admin; `load_combined_listbh_for_range()` đọc trực tiếp từ `listbh.xlsx` và dọn sạch `listbh_YYYY_MM.xlsx` cũ nếu tồn tại).
- `uploaded_files/HoSoLoiChiTiet.xlsx` (ghi atomic qua `*.tmp.xlsx`).

Khi upload file lỗi (`POST /api/upload/loi`), hệ thống đọc và khử trùng theo từng cặp `(MA_LK, MALOI, MOTALOI)`, ghép thông tin lỗi vào các bản ghi chưa duyệt ở đợt đối soát gần nhất (chuyển `FAIL` sang `LOI` và bổ sung thêm dòng `LOI` mới nếu hồ sơ có nhiều lỗi mà không ghi đè mất các lỗi đã có), tự động chạy `deduplicate_database_records()` và tra cứu bổ sung `MA_MAY`.

### 8.4.1. Module Tự động hóa Cổng BHYT Bán tự động (Playwright RPA)

Hệ thống tích hợp module RPA (`web_app/services/portal_automation.py`) dựa trên Playwright để tự động hóa 2 luồng độc lập:

1. **Luồng B (Đối soát B - Danh sách đã gửi)**:
   - Tự động mở trình duyệt Chromium, tự điền Mã CSKCB, Tên đăng nhập, Mật khẩu. Người dùng chỉ cần gõ mã Captcha (hoặc tự động bỏ qua nếu session cookie `portal_storage_state.json` còn hiệu lực).
   - Điều hướng tới `Hồ sơ XML -> Danh sách đề nghị thanh toán`.
   - Chọn trạng thái `Đã đề nghị thanh toán`, bấm `Tìm kiếm`.
   - Kích hoạt `Xuất Excel`, lưu tự động về `uploaded_files/listbh.xlsx`.
   - Tự động kích hoạt đối soát B với CSDL HIS để tìm các ca FAIL và sinh câu lệnh SQL reset.

2. **Luồng C (Đối soát C - Danh sách lỗi chi tiết)**:
   - Tự động điều hướng tới `Hồ sơ XML -> Quyết định 3176/QĐ-BYT -> Kết quả gửi hồ sơ XML`.
   - Lọc theo khoảng ngày và hiển thị 100 bản ghi/trang, lọc các gói có lỗi.
   - Duyệt qua từng trang, click mở chi tiết từng gói lỗi và xuất file Excel lỗi chi tiết về thư mục tạm `uploaded_files/temp_errors/`.
   - Tự động gom toàn bộ các file Excel thành 1 file duy nhất `uploaded_files/HoSoLoiChiTiet.xlsx` theo đúng cấu trúc chuẩn.
   - Tự động kích hoạt đối soát C (kèm file lỗi chi tiết) với CSDL HIS để phân loại lỗi, phân khoa phòng và lưu trữ vĩnh viễn vào `error_history_archive`.

API liên quan:
- `POST /api/automation/flow-b`
- `POST /api/automation/flow-c`
- `GET /api/automation/logs`

### 8.5. Chạy đồng bộ và đối soát thủ công

Admin chọn `Từ ngày`, `Đến ngày`, bấm kích hoạt đồng bộ.

API hiện dùng:

- `POST /api/sync/start`
- Frontend poll `GET /api/sync/status`.

Luồng nền `run_sync_in_background()`:

1. Đọc cấu hình HIS từ SQLite.
2. Giải mã password HIS.
3. Gọi `his_service.fetch_his_data(cfg, from_date, to_date)`.
4. `fetch_his_data()` dùng cache SQL nếu có.
5. Nếu không có cache hoặc cache thiếu range, gọi 2 stored procedure HIS. Nếu `df_op` chưa có cột tên phòng khám, `fetch_phong_kham_ngoai_tru()` ưu tiên truy vấn 1 lượt theo `tn.NgayTiepNhan` (`DATEADD(day, -7, ...)` đến `+1`), chỉ fallback theo lô `1000` mã có log tiến độ cho các ca còn thiếu.
6. Chuẩn hóa thành dataframe `df_sql` (chuyển đổi ngày vector hóa qua `parse_datetime_to_date()`).
7. Đọc `listbh` theo khoảng ngày thông qua `_load_listbh_for_sync_range()` (đọc trực tiếp `uploaded_files/listbh.xlsx` nguyên bản thông qua `load_combined_listbh_for_range()`, tự khử trùng `MA_LK` trong RAM và dọn `listbh_YYYY_MM.xlsx` cũ nếu có).
8. Lọc `listbh` theo khoảng ngày (`from_date` → `to_date`). Nếu file có dữ liệu ngày hợp lệ nhưng rỗng trong khoảng lọc (`df_in_range.empty`), giữ `df_listbh` rỗng để tránh dùng dữ liệu cũ đánh `FAIL` nhầm các ngày mới chưa tải.
9. Chỉ đọc `uploaded_files/HoSoLoiChiTiet.xlsx` nếu IT bật tùy chọn dùng file lỗi trong lần đối soát đó.
10. Nếu không bật tùy chọn file lỗi, hệ thống bỏ qua file lỗi dù file đang tồn tại trên máy chủ để tránh dùng nhầm file cũ.
11. Gọi `compare_service.process_comparison()` (nạp 1 lần bảng `records` vào dict RAM để tra cứu $O(1)$, tự động `RESOLVED` các ca `PENDING` đã có trong `sent_keys` và bảo vệ tháng chưa được `listbh` bao phủ).
12. Lưu hoặc cập nhật records vào SQLite (gắn `RecordLog` qua relationship thay cho flush lẻ nhóm `FAIL`).
13. Cập nhật progress/log cho UI.

Ngày đối soát lưu vào record hiện là `datetime.date.today()`, tức ngày chạy đối soát, không phải `from_date` hoặc `to_date`.

### 8.6. Logic phân loại trong đối soát

Với từng hồ sơ trong `df_sql`:

1. Chuẩn hóa `MA_LK`.
2. Kiểm tra `MA_LK` có trong danh sách `listbh` đã lọc không.
3. Kiểm tra `MA_LK` có trong file lỗi chi tiết không.

Nếu `MA_LK` có trong `listbh`:

- Đếm vào `sent`.
- Tự động chuyển tất cả record cũ cùng `MA_LK` sang `RESOLVED`.
- Reset `his_unlock_status` về `NORMAL`.
- Ghi log hệ thống.

Nếu `MA_LK` không có trong `listbh` và không có trong file lỗi:

- Trước khi tạo mới hoặc đánh dấu lại `FAIL`, hệ thống áp dụng các lớp bảo vệ đa tháng:
  - **Bảo vệ rỗng & phạm vi tháng (`covered_months`):** Kiểm tra `df_listbh is None or df_listbh.empty`; chỉ tạo/cập nhật `FAIL` khi `(ngay_ra_vien.year, ngay_ra_vien.month) in covered_months` do `_compute_covered_months()` tính toán (chỉ chấp nhận tháng có `(min_day <= 15 and cnt >= 0.05 * max_cnt)` hoặc `cnt >= 0.2 * max_cnt` để tự động loại trừ các ca nội trú tràn cuối tháng trước).
  - **Gạch nợ tức thì & tự động duyệt ca đã gửi (Bước 1.1):** Mọi hồ sơ `FAIL`/`LOI` đang tồn đọng (`PENDING`/`WAITING_RESEND`) khi có `MA_LK` xuất hiện trong `listbh` (tại `POST /api/upload/listbh`, sau khi Luồng B hoàn tất, hoặc qua `reconcile_pending_records_with_listbh()` trong đối soát — hỗ trợ khớp số bỏ `.0` và chuẩn hóa `_CC` ↔ `/CC`) đều được chuyển ngay sang `RESOLVED` và xóa cờ `CLOSED_MONTH` nếu có. Đồng thời `deduplicate_database_records()` chuẩn hóa và khử trùng lặp cho cả nhóm `FAIL` lẫn `LOI`.
  - **Khóa hồ sơ `RESOLVED` tháng cũ & xử lý tay:** Giữ nguyên `RESOLVED` đối với các hồ sơ đã chốt sổ thủ công (`his_unlock_status` là `CLOSED_MONTH` / `ADMIN_RESOLVED` hoặc ghi chú chứa `"chốt sổ"`) và các hồ sơ thuộc tháng không nằm trong `covered_months` (`< ref_ym`). Ngược lại, khi chạy đối soát lại một tháng đã nạp đầy đủ `listbh` của chính tháng đó, các hồ sơ chưa gửi không thuộc nhóm chốt sổ thủ công sẽ được cập nhật lại sang `PENDING` `FAIL`.
- Nếu hợp lệ trong phạm vi đối soát: tạo/cập nhật record nhóm `FAIL`, trạng thái mặc định `PENDING`.
- Nhóm này dành cho IT xử lý/reset. Toàn bộ ghi chú cũ của người dùng (kèm thông tin sửa lỗi từ đợt trước nếu có) được nối chuỗi bảo toàn tuyệt đối, không bao giờ bị ghi đè.

Nếu `MA_LK` không có trong `listbh` nhưng có trong file lỗi:

- Tạo/cập nhật record nhóm `LOI`.
- Mỗi dòng lỗi chi tiết có thể tạo một record riêng theo `MA_LK + MALOI + MOTALOI`.
- Trạng thái mặc định `PENDING`.
- Hệ thống tự học danh mục lỗi mới nếu gặp `MALOI`/keyword chưa có.

### 8.6.1. Xử lý Hồ sơ Mồ côi & Cảnh báo Hồ sơ Rác Treo Cổng BHYT
Khi đối soát đợt mới (có phạm vi ngày ra viện `[min_d, max_d]` từ SQL HIS):
1. **Dọn dẹp nhóm FAIL mồ côi:** Các ca `FAIL` thuộc khoảng ngày đối soát nhưng không còn xuất hiện trong SQL HIS hiện tại sẽ tự động được xóa khỏi bảng `Record`.
2. **Xử lý nhóm LOI mồ côi (không còn trong SQL HIS):**
   - **TH1 (Đã gửi thành công):** Nếu `ma_lk` có trong `listbh` -> Tự động chuyển `RESOLVED`, ghi log hệ thống và đồng bộ trạng thái `RESOLVED` sang bảng lưu trữ vĩnh viễn `ErrorHistoryArchive`.
   - **TH2 (Hồ sơ sạch - Đủ đồng thời 3 điều kiện):**
     * Không còn trong SQL HIS (không cần gửi BHYT nữa, đã hủy hoặc chuyển viện phí).
     * Không có trong danh sách gửi thành công `listbh`.
     * **Không còn xuất hiện trong tệp lỗi chi tiết mới nhất của BHYT** (`HoSoLoiChiTiet.xlsx`).
     $\rightarrow$ Hệ thống tự động chuyển `status = RESOLVED`, ghi log và đồng bộ vào kho lưu trữ vĩnh viễn `ErrorHistoryArchive`. Ca bệnh lập tức được ẩn khỏi Danh sách Lỗi tác nghiệp (Tab 3 & Màn hình Khoa phòng) để tránh gây nhiễu, nhưng vẫn tra cứu được 100% tại Tab 10 (Lịch sử Lỗi Vĩnh viễn).
   - **TH3 (Hồ sơ rác treo trên Cổng BHYT):**
     * Không còn trong SQL HIS nhưng **vẫn còn nằm trong tệp lỗi chi tiết BHYT**.
     $\rightarrow$ Hệ thống giữ nguyên trạng thái `PENDING` và cập nhật ghi chú cảnh báo: *"Cảnh báo: Hồ sơ không còn trong SQL HIS nhưng cổng BHYT vẫn báo lỗi. Cần kiểm tra và hủy hồ sơ trên cổng BHYT."* để IT/Khoa phòng kịp thời lên cổng rút/hủy hồ sơ rác.

### 8.7. Quy trình xử lý của khoa

Khoa đăng nhập `/department`.

API lấy dữ liệu:

- `GET /api/records/dept?status=...`

Khoa chỉ thấy:

- `(Record.ten_khoa == user.department_name) OR (Record.khoa_thuc_hien == user.department_name)` (hiển thị song song ở cả Khoa điều trị và Khoa thực hiện kèm nhãn vai trò `dept_role` và thông tin dịch vụ/người thực hiện đối với lỗi Mã máy)
- `Record.type_group == "LOI"`

Khoa xử lý:

1. Xem lỗi, nguyên nhân gợi ý, hướng dẫn xử lý.
2. Sửa dữ liệu trên HIS theo quy trình nội bộ.
3. Nhập ghi chú.
4. Bấm lưu/gắn cờ gửi IT.
5. API `POST /api/records/{record_id}/flag` đổi trạng thái sang `WAITING_REVIEW`.

Khoa không trực tiếp chạy SQL reset trên webapp.

### 8.8. Quy trình xử lý của IT

IT có các luồng chính:

Danh sách FAIL:

- `GET /api/records/admin/fail`
- IT xem các ca `FAIL` chưa `RESOLVED`.
- Có thể sinh SQL reset hàng loạt theo loại ca qua `POST /api/records/admin/fail/reset?loai=...` (mở trực tiếp khung modal chứa script SQL không cần popup confirm, bấm nút copy có popup toast tự tắt sau 2s).
- Code chuyển các record FAIL đó sang `WAITING_RESEND` sau khi sinh SQL.
- Câu SQL trả về để IT copy chạy ngoài SSMS.
- Chỉ khi lần đối soát sau thấy `MA_LK` xuất hiện trong `listbh`, hệ thống mới tự chuyển sang `RESOLVED`.

Trả hồ sơ về khoa (mở khóa/khóa lại bệnh án hàng loạt):

- `GET /api/admin/dept-unlock-preview?department_name=...`
- IT xem trước các ca lỗi (`LOI`) của khoa kèm cờ `requires_his_reset` (xác định ca nào cần can thiệp mở khóa HIS, ca nào khoa tự sửa được).
- `POST /api/admin/bulk-unlock`
- IT chọn khoa và loại thao tác (`UNLOCK` hoặc `CLOSE`).
- Hệ thống sinh SQL cập nhật trạng thái bệnh án nội trú (`BenhAn.TrangThai = 'DaXuatVien'` khi mở khóa hoặc `DaThanhToan` khi khóa lại) và đổi trạng thái hồ sơ thành `UNLOCKED` hoặc `NORMAL`. IT copy script chạy trên SSMS.

Mở khóa/trả khoa:

- `POST /api/records/{id}/toggle-his-unlock`
- Nếu action `UNLOCK`, record chuyển `his_unlock_status = "UNLOCKED"` và sinh SQL đưa `BenhAn.TrangThai` về `DaXuatVien` để khoa sửa.
- Nếu action `CLOSE`, record chuyển về `NORMAL` và sinh SQL đưa `BenhAn.TrangThai` về `DaThanhToan` để khóa lại sau khi khoa sửa.
- Script này hiện áp dụng cho ca `Nội trú` theo `BenhAn.SoBenhAn`. Đây là script mở/khóa bệnh án, không phải script reset cờ xuất XML.

Danh sách LỖI (`LOI`) — Sinh Script Reset cờ xuất XML chỉ đọc:

- `POST /api/records/admin/loi/reset-sql` (`his_service.build_combined_reset_sql()`).
- Trên giao diện Tab 3 (`Danh sách dữ liệu lỗi`), bảng `#loiTable` nằm trong khung cuộn ngang/dọc `#loiTableWrapper` (`overflow: auto`), cố định `thead` và 3 cột trái (`Checkbox`, `Hành động` gồm `Sửa / Duyệt` & `Lịch sử`, `Mã liên kết`), phân bổ `min-width` cân đối cho các cột mô tả/nguyên nhân/hướng xử lý; kèm thanh bộ lọc **Khoa ĐTrị**, **Khoa TH**, **Nhóm lỗi** (`MA_MAY`, `VI_TINH`, `THAU_THUOC`, `LOI_CHUNG`), **Mã lỗi** và **Đặt lại lọc**. IT có thể tích checkbox theo ca (tích 1 dòng tự động chọn hết các dòng lỗi có cùng `MA_LK`) hoặc tích **Check All** (chọn toàn bộ các ca khớp bộ lọc hiện tại), sau đó bấm **`Lấy Script Reset ca lỗi`**.
- Hệ thống tự động gom duy nhất theo `MA_LK`, chuẩn hóa `_CC` $\rightarrow$ `/CC`, phân tách rõ khối Ngoại trú (`TiepNhan`) và Nội trú (`BenhAn`) nếu chọn lẫn cả 2 loại ca, mở modal hiển thị SQL & tự copy vào clipboard.
- Thao tác này **chỉ đọc tuyệt đối**: không đổi trạng thái `Record`, không ghi `RecordLog`, không ghi `ErrorHistoryArchive` và `his_service.py` không chứa bất kỳ hàm chạy `UPDATE` nào lên HIS.

Đánh dấu xử lý thủ công, chốt sổ & mở lại sổ tháng:

- `POST /api/records/{record_id}/admin-resolve`
- IT có hai tùy chọn qua tham số `action`:
  - `edit`: Chỉ lưu ghi chú xử lý của IT (giữ nguyên trạng thái hồ sơ).
  - `resolve` (mặc định): Lưu ghi chú, đổi trạng thái hồ sơ sang `RESOLVED` và gắn `his_unlock_status = "ADMIN_RESOLVED"` (bảo toàn không bị mở lại tự động).
- `POST /api/records/admin/fail/resolve-month` (`resolve_fail_by_month`):
  - Chức năng **"Chốt sổ tháng"** (`#btnResolveFailMonth` / `resolveFailMonth()` trên Tab 2 Admin): khi IT chọn một tháng cụ thể có ca chờ trên `#failMonthFilter`, cho phép chuyển hàng loạt các hồ sơ `FAIL` đang `PENDING` của tháng đó sang `RESOLVED` và đánh dấu `his_unlock_status = "CLOSED_MONTH"`.
  - Khi bấm `resetSelectedFail(loai)` trong lúc lọc một tháng cụ thể (`#failMonthFilter`), UI tự suy ra `from_date`/`to_date` theo đúng tháng đang chọn.
- `GET /api/records/admin/fail/closed-months` (`get_closed_fail_months`) & `POST /api/records/admin/fail/reopen-month` (`reopen_fail_by_month`):
  - Bộ lọc `#failMonthFilter` trên Tab 2 giữ nguyên các tháng đã chốt sổ (`Đã chốt sổ - N ca`) và hiển thị nút **"Mở lại sổ tháng"** (`#btnReopenFailMonth` / `reopenFailMonth()`).
  - Khi kích hoạt mở lại sổ qua `reopen_closed_month_with_listbh()`, hệ thống đối chiếu ngay các hồ sơ `RESOLVED` của tháng đó (trừ `ADMIN_RESOLVED`) với kho `listbh`: ca nào đã có trong `listbh` giữ nguyên `RESOLVED` (đưa `his_unlock_status = "NORMAL"`), ca nào chưa có trong `listbh` được khôi phục về `PENDING` và gỡ đoạn ghi chú chốt sổ để hiển thị lại trong danh sách `FAIL`.

### 8.9. Scheduler tự đồng bộ

Khi app startup, scheduler chạy nền:

- Kiểm tra mỗi 30 giây.
- Nếu `auto_sync_enabled = true` và giờ/phút hiện tại trùng `auto_sync_time`, tự chạy đồng bộ.
- Range tự động hiện lấy đến hết ngày hôm qua: từ hôm nay trừ 3 ngày đến hôm nay trừ 1 ngày (`today - 3 ngày` $\rightarrow$ `today - 1 ngày`).
- Các giao diện đối soát thủ công (`admin.html`, `portal_automation.html`, `portal_downloader`, `client_agent.py`) và fallback API mặc định đặt **`Từ ngày` = đầu tháng (ngày 01)** và **`Đến ngày` = hôm qua (`Today - 1 ngày`)**.
- Sau khi chạy, sleep 65 giây để tránh chạy lặp trong cùng phút.

### 8.10. Xuất báo cáo

Hệ thống hỗ trợ các loại export Excel và Webhook tự động:

- `GET /api/export/sql_list`: Xuất toàn bộ danh sách nạp từ HIS SQL ở ngày đối soát gần nhất.
- `GET /api/export/fail`: Xuất danh sách ca FAIL chưa giải quyết (hỗ trợ các tham số `from_date`, `to_date` để lọc theo ngày ra viện và cờ `include_resolved` để quyết định có xuất ca đã duyệt hay không).
- `GET /api/export/loi`: Dọn trùng CSDL (`deduplicate_database_records()`), tự động bổ sung tra cứu Mã máy (`XML3_CV130`, hỗ trợ cả `_CC` và `/CC`) nếu còn thiếu, khử trùng lặp đầu ra qua `deduplicate_loi_records()` và xuất danh sách lỗi (`LOI`) chưa giải quyết theo chuẩn **4 Sheet** (`Lỗi chung` điền giá trị trực tiếp 17 cột kèm sắp xếp theo `Ngày ra viện` $\rightarrow$ `MA_LK` $\rightarrow$ `Ngày y lệnh`; `Vi tính` tách lỗi lệch làm tròn tiền; `Lỗi thầu thuốc`; và `Tra cứu` chuẩn 11 cột đã khử trùng, khóa Text `@` cho `MA_LK`, `MA_BN`, `NGAY_YL`, `NGAY_TH_YL`, `NGAY_KQ`).
- `GET /api/export/dept/loi`: Khoa lâm sàng xuất danh sách lỗi chưa giải quyết theo tháng đã khử trùng qua `deduplicate_loi_records()` (bao gồm cả ca khoa là Khoa điều trị lẫn Khoa thực hiện, kèm cột `Tên dịch vụ`, `Ngày y lệnh`, `Ngày kết quả`, `Người thực hiện`, `Khoa thực hiện`).
- `GET /api/export/monthly_summary`: Xuất báo cáo tổng hợp số ca XML và top 10 lỗi thường gặp theo từng tháng (đã chuẩn hóa loại trừ ca lỗi khỏi nhóm FAIL).
- `GET /api/export/department_performance`: Xuất báo cáo phân tích hiệu suất sửa lỗi theo khoa phòng và phân tách từng sheet theo tháng (`Tháng MM-YYYY`), kèm dòng tổng cộng toàn viện.
- `GET /api/export/daily-errors`: Xuất báo cáo tổng hợp lỗi theo ngày (Khoa - Số ca lỗi - Số lỗi - Số ca lỗi quá hạn > 7 ngày).
- `POST /api/reports/daily-errors/webhook`: Gửi chuỗi HTML hoàn chỉnh chuẩn iPhone 14 (390 × 844px) tới Webhook n8n (`https://tool.thienhanhhospital.com/webhook/bvth-bhyt-baocao`) để chụp ảnh qua snap-render gửi Zalo Bot.

## 9. Quy trình nghiệp vụ chuẩn đề xuất khi vận hành hằng ngày

Đây là quy trình đề xuất để vận hành đúng và giảm lệch dữ liệu.

### 9.1. Chuẩn bị đầu ngày hoặc đầu ca

1. Kiểm tra máy chủ webapp đang chạy.
2. Xác nhận các khoa truy cập được địa chỉ LAN.
3. IT đăng nhập admin.
4. Kiểm tra cấu hình SQL HIS nếu có thay đổi server/database/SP.
5. Nếu có thay đổi cấu hình HIS, bấm `Xóa Cache SQL` trước khi đối soát.

### 9.2. Đối soát danh sách đã gửi và tìm ca chưa đẩy

1. Lấy file danh sách đã gửi BHYT từ cổng/phần mềm BHYT.
2. Đảm bảo file có cột `Mã liên kết` và `Ngày ra`.
3. Upload vào webapp dưới dạng `listbh.xlsx`.
4. Chọn đúng khoảng ngày cần đối soát.
5. Chạy `Đồng bộ & Đối soát CSDL HIS`.
6. Webapp lấy dữ liệu từ SQL Server HIS theo đúng khoảng ngày đã chọn.
7. Webapp so sánh danh sách SQL HIS với `listbh.xlsx` theo `MA_LK`.
8. Các ca có trong SQL HIS nhưng chưa có trong `listbh.xlsx` và chưa có trong danh sách lỗi được đưa vào nhóm `FAIL`.
9. IT kiểm tra nhóm `FAIL` và sinh SQL reset HIS để hệ thống gửi XML bên ngoài đẩy lại dữ liệu.
10. Sau khi reset và hệ thống bên ngoài gửi lại, IT lấy lại kết quả từ cổng/phần mềm BHYT:
   - Nếu ca đã được ghi nhận gửi thành công, cập nhật/upload lại `listbh.xlsx` rồi chạy đối soát lại.
   - Nếu cổng trả lỗi chi tiết, lúc này mới upload/import `HoSoLoiChiTiet.xlsx` để phân loại nhóm `LOI`.
11. Chờ progress hoàn tất 100%.
12. Kiểm tra KPI:
   - Tổng ca SQL.
   - Đã gửi BHYT.
   - Danh sách lỗi.
   - Danh sách FAIL.
   - IT đã duyệt.

### 9.3. Xử lý nhóm FAIL

Nhóm `FAIL` là hồ sơ có trong SQL HIS nhưng chưa có trong danh sách bảo hiểm đã gửi (`listbh`) và cũng chưa có trong danh sách lỗi chi tiết (`HoSoLoiChiTiet.xlsx`).

Quy trình:

1. IT mở tab `Danh sách FAIL`.
2. Kiểm tra các ca theo ngày ra viện xa nhất trước.
3. Chọn reset ngoại trú/nội trú phù hợp.
4. Copy SQL reset do webapp sinh.
5. Chạy SQL trong SSMS hoặc công cụ được bệnh viện cho phép.
6. Đợi hệ thống gửi XML bên ngoài gửi lại.
7. Lấy lại `listbh.xlsx` mới từ cổng/phần mềm BHYT.
8. Upload lại `listbh.xlsx`.
9. Chạy đối soát lại để hệ thống tự chuyển ca đã gửi thành `RESOLVED`.

Sau khi IT sinh SQL reset, webapp chuyển ca sang `WAITING_RESEND`. Ca chỉ hoàn tất khi lần đối soát sau thấy `MA_LK` đã có trong `listbh`, hoặc khi IT chủ động xác nhận hoàn tất thủ công.

### 9.4. Xử lý nhóm LỖI chi tiết

Nhóm `LOI` là hồ sơ có trong file lỗi chi tiết BHYT.

Quy trình:

1. Khoa đăng nhập tài khoản của khoa.
2. Xem danh sách lỗi thuộc khoa.
3. Đọc nguyên nhân/hướng dẫn từ danh mục lỗi nếu có.
4. Sửa dữ liệu trên HIS.
5. Nếu lỗi cần mở khóa bệnh án trước khi sửa, IT bấm mở khóa để sinh script đưa `BenhAn.TrangThai` về `DaXuatVien`, copy chạy trên SSMS, sau đó khoa sửa dữ liệu trên HIS.
6. Khoa nhập ghi chú đã xử lý.
7. Khoa gửi IT duyệt, record chuyển `WAITING_REVIEW`.
8. IT kiểm tra lại.
9. Nếu trước đó đã mở khóa, IT bấm khóa lại để sinh script đưa `BenhAn.TrangThai` về `DaThanhToan`, copy chạy trên SSMS.
10. IT duyệt và lấy SQL reset cờ xuất nếu cần gửi XML lại.
11. Hệ thống gửi XML bên ngoài gửi lại.
12. IT upload lại file danh sách đã gửi/file lỗi mới và chạy đối soát lại.
13. Nếu ca đã xuất hiện trong `listbh`, hệ thống tự chuyển các record cùng `MA_LK` sang `RESOLVED`.

Script mở khóa bệnh án nội trú có dạng:

```sql
-- MO KHOA BENH AN CHO KHOA SUA
SELECT ba.SoBenhAn, ba.TrangThai, ba.NgayRaVien
FROM BenhAn ba
WHERE ba.SoBenhAn IN (
    '26.002711/CC'
);

UPDATE ba
SET TrangThai = 'DaXuatVien'
FROM BenhAn ba
WHERE ba.SoBenhAn IN (
    '26.002711/CC'
);
```

Script khóa lại sau khi khoa sửa có dạng:

```sql
-- KHOA LAI BENH AN SAU KHI KHOA SUA XONG
UPDATE ba
SET TrangThai = 'DaThanhToan'
FROM BenhAn ba
WHERE ba.SoBenhAn IN (
    '26.002711/CC'
);
```

### 9.5. Cuối ngày

1. Export `sql_list.xlsx`, `DANH_SACH_FAIL.xlsx`, `DANH_SACH_KEM_LOI.xlsx` nếu cần lưu hồ sơ.
2. Kiểm tra số lượng `PENDING` và `WAITING_REVIEW`.
3. Gửi danh sách còn tồn cho các khoa/IT.
4. Backup `app_state.db` nếu cần lưu lịch sử xử lý.

## 10. Logic reset SQL

Reset không gửi XML. Reset chỉ đặt lại cờ xuất dữ liệu để hệ thống khác gửi XML lại.

Các cờ reset:

- `Export=0`
- `Export1=0`
- `Export_CV130=0`

Ngoại trú:

```sql
UPDATE xn
SET Export=0, Export1=0, Export_CV130=0
FROM TiepNhan tn
JOIN XacNhanChiPhi xn ON xn.TiepNhan_Id = tn.TiepNhan_Id
WHERE tn.SoTiepNhan IN (
    ...
);
```

Nội trú:

```sql
UPDATE xn
SET Export=0, Export1=0, Export_CV130=0
FROM BenhAn ba
JOIN XacNhanChiPhi xn ON xn.BenhAn_Id = ba.BenhAn_Id
WHERE ba.SoBenhAn IN (
    ...
);
```

Trong webapp, loại ca lấy từ `Record.loai_ca`, không còn tách bằng `MA_LK.startswith("TN.")` ở UI như bản desktop. Tuy vậy quy tắc dữ liệu ban đầu vẫn cần nhất quán: ngoại trú thường có mã `TN.*`, nội trú là số bệnh án đã bỏ `A` đầu nếu có.

## 11. Cache SQL

Cache hiện nằm trong:

- `cache_sql/index.json`
- `cache_sql/sql_list_<TuNgay>.pkl`

Logic hiện tại:

- Cache theo `TuNgay`.
- Nếu `TuNgay` và `DenNgay` khớp cache, dùng lại.
- Nếu `DenNgay` lớn hơn cache cũ, chỉ gọi SQL phần ngày còn thiếu rồi ghép.
- Nếu cache không dùng được, gọi full range.
- Nút "Xóa Cache SQL" (`POST /api/config/clear-cache`) quét và dọn sạch toàn bộ tệp `.pkl` và `index.json` ở cả `web_app/cache_sql/` và `cache_sql/` cấp gốc, gỡ bỏ thuộc tính read-only và tự động làm trắng bảng tra cứu SQL ở Tab 2.

Timeout SQL hiện tại:

- `BHYT_SQL_CONNECT_TIMEOUT`: timeout khi kết nối SQL Server, mặc định `60` giây.
- `BHYT_SQL_QUERY_TIMEOUT`: timeout khi chạy truy vấn/stored procedure/reset SQL qua pyodbc, mặc định `0`.
- Giá trị `0` nghĩa là không giới hạn timeout truy vấn ở phía pyodbc, phù hợp khi chạy dữ liệu dài như 1 tháng.
- Nếu bệnh viện muốn giới hạn lại, có thể set biến môi trường `BHYT_SQL_QUERY_TIMEOUT`, ví dụ `1800` cho 30 phút.

Rủi ro:

- Cache chưa phân biệt server/database/SP/user.
- Đổi cấu hình HIS mà không clear cache có thể dùng nhầm dữ liệu.
- Không giới hạn query timeout giúp tránh dừng giữa chừng, nhưng nếu SP bị treo thật thì job có thể chạy rất lâu; cần theo dõi log/progress và tối ưu SP/index phía SQL Server nếu thường xuyên quá chậm.

Hướng xử lý nên làm:

- Tạo cache key bằng hash gồm:
  - server
  - database
  - auth/user
  - SP ngoại trú
  - SP nội trú
  - `TuNgay`
  - `DenNgay`
  - version schema
- Hiển thị rõ cache đang dùng cho cấu hình nào.
- Tự clear hoặc bỏ qua cache khi cấu hình HIS thay đổi.

## 12. Rà soát lỗi và rủi ro hiện tại

### 12.1. Bảo mật đăng nhập

Hiện session cookie lưu trực tiếp username, chưa ký/chưa mã hóa.

Nên cải thiện:

- Dùng signed session hoặc JWT nội bộ có secret.
- Set `SameSite=Lax`.
- Nếu dùng HTTPS nội bộ thì set thêm `Secure`.
- Thêm chức năng đổi mật khẩu.
- Bắt đổi mật khẩu admin mặc định khi chạy lần đầu.

### 12.2. Mật khẩu SQL HIS

Hiện password HIS được XOR/base64 bằng key hard-code.

Nên cải thiện:

- Dùng Windows Credential Manager, DPAPI, hoặc tối thiểu mã hóa bằng khóa ngoài source code.
- Cho phép không lưu password, nhập khi chạy nếu bệnh viện yêu cầu.

### 12.3. Sinh SQL bằng ghép chuỗi

`build_reset_sql()` (và `build_combined_reset_sql()`) escape dấu `'` trong `MA_LK` trước khi đưa vào câu lệnh SQL để IT copy chạy trên SSMS.

Nên cải thiện:

- Escape dấu `'` trong mã.
- Khi chạy trực tiếp, dùng parameterized query hoặc bảng tạm.
- Validate `loai_ca` chỉ nhận `Ngoại trú`/`Nội trú`.
- Validate stored procedure name theo whitelist hoặc pattern an toàn.

### 12.4. Đánh dấu RESOLVED quá sớm

Một số API reset/approve hiện chuyển record sang `RESOLVED` ngay khi IT lấy SQL reset.

Nên kiểm tra lại nghiệp vụ:

- Nếu `RESOLVED` nghĩa là "đã xử lý trên webapp", code hiện phù hợp.
- Nếu `RESOLVED` nghĩa là "đã được cổng BHYT ghi nhận gửi thành công", nên thêm trạng thái trung gian.

Đề xuất trạng thái mới:

- `PENDING`
- `WAITING_DEPARTMENT`
- `WAITING_REVIEW`
- `RESET_READY`
- `RESET_SQL_COPIED`
- `WAITING_RESEND`
- `RESOLVED`

### 12.5. File upload ghi đè

Hiện upload `listbh.xlsx` và `HoSoLoiChiTiet.xlsx` ghi đè file cũ.

Nên cải thiện:

- Lưu file theo timestamp.
- Lưu metadata: người upload, thời điểm upload, số dòng, range ngày.
- Cho phép chọn bộ file dùng cho một lần đối soát.

### 12.6. Ngày đối soát

Record hiện lưu `ngay_doi_soat = today()`.

Điều này phù hợp để biết ngày chạy hệ thống, nhưng chưa đủ nếu cần truy vết theo range nghiệp vụ.

Nên thêm:

- `tu_ngay`
- `den_ngay`
- `sync_run_id`
- `source_file_id`

### 12.7. Lọc dữ liệu theo khoa

Khoa chỉ thấy lỗi nếu `Record.ten_khoa` khớp tuyệt đối `User.department_name`.

Rủi ro:

- HIS trả `Khoa Sản`, admin tạo `Sản` thì khoa không thấy dữ liệu.
- Có khoảng trắng/ký tự khác biệt.

Nên cải thiện:

- Thêm bảng mapping khoa HIS -> tài khoản khoa.
- Chuẩn hóa tên khoa.
- UI cho admin chọn từ danh sách khoa thực tế đã phát hiện.

### 12.8. Scheduler tự đồng bộ

Scheduler hiện chạy theo giờ cấu hình và lấy 3 ngày gần nhất.

Rủi ro:

- Nếu thời điểm đó file `listbh.xlsx` chưa được cập nhật, kết quả đối soát sẽ sai.
- Nếu job chạy lâu, trạng thái progress global có thể gây nhầm với job thủ công.

Nên cải thiện:

- Tạo bảng `sync_runs`.
- Mỗi lần đồng bộ có ID, logs riêng, trạng thái riêng.
- Scheduler chỉ chạy khi file nguồn mới hơn lần chạy trước.
- Có cấu hình range tự động.

### 12.9. Đường dẫn runtime (Đã chuẩn hóa theo `BASE_DIR`)

`web_app/database.py` (`DB_FILE`), `web_app/main.py` (`UPLOAD_DIR`), `web_app/services/his_service.py` (`CACHE_DIR`), `web_app/services/portal_automation.py` và `web_app/xml_validator_v2/db.py` (`VAL_DB_FILE`) đều đã cố định đường dẫn tuyệt đối theo thư mục `web_app/`, tránh sinh nhầm tệp DB hoặc `uploaded_files/` ở thư mục gốc.

### 12.10. Frontend khó bảo trì

HTML/CSS/JS đang inline trong template lớn.

Nên cải thiện:

- Tách JS ra `static/js/admin.js`, `static/js/department.js`.
- Tách CSS ra `static/css/*.css`.
- Chuẩn hóa component table, modal, toast.

## 13. Hướng tối ưu hóa nghiệp vụ

### 13.1. Thêm vòng đời xử lý rõ ràng

Mục tiêu: không nhầm giữa "đã copy SQL reset" và "đã gửi BHYT thành công".

Đề xuất:

- `PENDING`: mới phát hiện lỗi/fail.
- `IN_PROGRESS`: đang được khoa/IT xử lý.
- `WAITING_REVIEW`: khoa gửi IT duyệt.
- `RESET_DONE`: IT đã reset cờ xuất.
- `WAITING_RESEND`: chờ hệ thống gửi XML bên ngoài gửi lại.
- `RESOLVED`: đã thấy lại trong `listbh`.

### 13.2. Tạo lần đồng bộ độc lập

Thêm bảng `sync_runs`:

- id
- from_date
- to_date
- started_at
- finished_at
- triggered_by
- listbh_file
- loi_file
- total_sql
- total_sent
- total_loi
- total_fail
- status
- log

Lợi ích:

- Truy vết được mỗi lần đối soát.
- Export đúng theo lần chạy.
- Không phụ thuộc "ngày gần nhất có dữ liệu".

### 13.3. Quản lý file nguồn

Thêm bảng `uploaded_files`:

- file_type
- original_name
- stored_name
- uploaded_by
- uploaded_at
- row_count
- hash

Lợi ích:

- Biết lần đối soát dùng file nào.
- Tránh ghi đè mất dấu vết.
- Phát hiện upload nhầm file cũ.

### 13.4. Mapping khoa phòng

Thêm bảng `department_mappings`:

- his_department_name
- app_department_name
- user_id hoặc department_id
- active

Lợi ích:

- Khoa thấy đúng dữ liệu.
- Không phụ thuộc khớp chuỗi tuyệt đối.
- Dễ xử lý trường hợp một khoa có nhiều tên trong HIS.

### 13.5. Báo cáo lệch hai chiều

Hiện trọng tâm là:

- Có trong SQL nhưng không có trong BHYT.

Nên thêm:

- Có trong BHYT nhưng không có trong SQL.
- Có trong file lỗi nhưng không có trong SQL range đang chạy.
- Có trong file lỗi nhưng đã xuất hiện trong list đã gửi.

### 13.6. Tự cảnh báo dữ liệu đầu vào bất thường

Nên kiểm tra sau upload:

- Thiếu cột bắt buộc.
- Số dòng bằng 0.
- Tỷ lệ `MA_LK` rỗng.
- Khoảng ngày trong file không giao với range đối soát.
- File lỗi có nhiều `MA_LK` không nằm trong SQL.
- Dữ liệu ngày parse lỗi.

### 13.7. Dashboard theo trách nhiệm

Admin:

- Tổng lỗi theo khoa.
- Top mã lỗi nhiều nhất.
- Lỗi quá hạn theo ngày ra viện.
- Số ca đã reset nhưng chưa gửi lại.

Khoa:

- Việc cần xử lý hôm nay.
- Việc đã gửi IT duyệt.
- Việc bị IT trả lại.
- Hướng dẫn lỗi theo từng dòng.

## 14. Quy trình triển khai LAN đề xuất

### 14.1. Cài đặt lần đầu trên máy chủ

1. Cài Python.
2. Cài ODBC Driver 17/18 for SQL Server.
3. Clone/copy source vào máy chủ.
4. Tạo `.venv`.
5. Cài thư viện:

```powershell
pip install -r requirements.txt
```

6. Chạy thử:

```powershell
python web_app/run.py --port 8000
```

7. Truy cập từ chính máy chủ:

```text
http://localhost:8000
```

8. Truy cập từ máy khoa:

```text
http://<IP_LAN_MAY_CHU>:8000
```

### 14.2. Cấu hình mạng

1. Xác định IP LAN của card mạng bệnh viện.
2. Mở inbound firewall port `8000` cho private/domain network.
3. Không mở port này ra internet.
4. Nếu máy có internet và LAN đồng thời, ưu tiên thông báo địa chỉ IP thuộc LAN bệnh viện cho các khoa.
5. Kiểm tra từ máy khoa bằng trình duyệt.

### 14.3. Chạy nền

Khuyến nghị dùng một trong hai cách:

- Task Scheduler chạy `python web_app/run.py`.
- NSSM tạo Windows Service.

Nếu dùng launcher:

- Chạy `LaunchWebBHYT.py`.
- Chọn thư mục dự án.
- Chọn port.
- Start server background.

## 15. Các endpoint chính

Trang:

- `GET /`
- `GET /login`
- `GET /admin`
- `GET /department`

Auth:

- `POST /auth/login`
- `POST /auth/logout`
- `GET /auth/me`

Config:

- `GET /api/config`
- `POST /api/config`
- `GET /api/config/drivers`
- `POST /api/config/test-connection`
- `POST /api/config/clear-cache`

Upload/đối soát:

- `POST /api/upload/listbh`
- `POST /api/upload/loi`
- `GET /api/records/compare`
- `POST /api/sync/start`
- `GET /api/sync/status`

Khoa:

- `GET /api/records/dept`
- `GET /api/records/dept/stats`
- `GET /api/export/dept/loi`

Admin xử lý:

- `GET /api/records/admin/fail`
- `POST /api/records/admin/loi/enrich-ma-may`
- `POST /api/records/admin/loi/reset-sql`
- `POST /api/records/{record_id}/admin-resolve`
- `POST /api/records/admin/fail/reset`
- `POST /api/records/admin/fail/resolve-month`
- `GET /api/records/admin/fail/closed-months`
- `POST /api/records/admin/fail/reopen-month`
- `POST /api/records/{id}/toggle-his-unlock`
- `GET /api/admin/dept-unlock-preview`
- `POST /api/admin/bulk-unlock`

Báo cáo & Xuất file:

- `GET /api/records/kpi`
- `GET /api/reports/departments`
- `GET /api/export/sql_list`
- `GET /api/export/fail`
- `GET /api/export/loi`
- `GET /api/export/monthly_summary`
- `GET /api/export/department_performance`
- `GET /api/reports/daily-errors`
- `GET /api/export/daily-errors`
- `GET /api/reports/daily-errors/preview-html`
- `POST /api/reports/daily-errors/webhook`

Lưu trữ Lịch sử Lỗi Vĩnh viễn:

- `GET /api/archive/errors`
- `GET /api/archive/months`
- `GET /api/archive/stats`
- `GET /api/export/archive/errors`

Quản trị:

- `GET /api/users`
- `POST /api/users`
- `DELETE /api/users/{user_id}`
- `GET /api/error-definitions`
- `POST /api/error-definitions`
- `DELETE /api/error-definitions/{id}`

## 16. Checklist kiểm tra quy trình với người dùng nghiệp vụ

Cần xác nhận lại các điểm sau trước khi tinh chỉnh code sâu:

1. `RESOLVED` có nên chỉ dựa vào việc đã thấy hồ sơ gửi thành công trong `listbh`, hay IT vẫn được phép xác nhận thủ công trong một số trường hợp?
2. Trạng thái `WAITING_RESEND` đã đủ cho giai đoạn sau reset/chờ gửi lại chưa, hay cần tách thêm `RESET_SQL_COPIED` và `RESET_DONE`?
3. Khoa có cần quyền yêu cầu IT mở khóa HIS trực tiếp từ màn hình khoa không?
4. File lỗi `HoSoLoiChiTiet.xlsx` có thể có nhiều dòng cùng `MA_LK` không, và mỗi dòng có cần thành một việc riêng không?
5. Một khoa trong HIS có thể có nhiều tên khác nhau không?
6. Ngoại trú luôn map về `Khám bệnh` có đúng thực tế không?
7. Scheduler tự động nên chạy theo 3 ngày gần nhất hay theo range cố định khác?
8. Có cần lưu lịch sử nhiều lần upload file hay chỉ cần file mới nhất?
9. Có cần báo cáo lệch ngược "có trong BHYT nhưng không có trong SQL" không?
10. Có cần chạy reset trực tiếp từ webapp hay chỉ sinh SQL để IT copy chạy SSMS?

## 17. Ưu tiên phát triển tiếp theo

Ưu tiên cao:

1. Sửa tài liệu và quy trình vận hành theo webapp.
2. Thêm trạng thái trung gian để không `RESOLVED` quá sớm.
3. Tăng bảo mật session và bắt đổi mật khẩu admin mặc định.
4. Cải thiện cache key theo cấu hình HIS.
5. Chuẩn hóa path runtime theo `BASE_DIR`.
6. Escape/validate SQL reset.
7. Thêm mapping khoa phòng.

Ưu tiên trung bình:

1. Tạo bảng `sync_runs`.
2. Lưu lịch sử upload file.
3. Báo cáo lệch hai chiều.
4. Dashboard theo mã lỗi/khoa/quá hạn.
5. Tách JS/CSS khỏi template.

Ưu tiên sau:

1. Test tự động cho services nghiệp vụ.
2. Đóng gói launcher/webapp thành bộ cài nội bộ.
3. Thêm backup/restore SQLite.
4. Thêm audit log đầy đủ hơn cho thao tác admin.

## 18. Ghi chú cho agent hoặc lập trình viên mới

Nếu sửa webapp, đọc theo thứ tự:

1. `AGENT_CHANGELOG.md` để nắm thay đổi qua các phiên làm việc và ghi log sau khi sửa.
2. `web_app/models.py` để hiểu dữ liệu.
3. `web_app/services/his_service.py` để hiểu SQL HIS và reset.
4. `web_app/services/excel_service.py` để hiểu file Excel.
5. `web_app/services/compare_service.py` để hiểu phân loại nghiệp vụ.
6. `web_app/main.py` để hiểu API và scheduler.
7. `web_app/templates/admin.html` và `department.html` để hiểu thao tác người dùng.

Nguyên tắc quan trọng:

- Không sửa `dist/` hoặc `build/` trừ khi đang đóng gói.
- Không commit `app_state.db`, cache, file upload, file Excel thật.
- Không thay đổi logic `MA_LK` nếu chưa xác nhận nghiệp vụ.
- Khi thay đổi trạng thái xử lý, phải xem cả màn hình admin, khoa, export, KPI và scheduler.
- Khi đổi logic đối soát, nên có test mẫu cho `compare_service.process_comparison()`.
- Sau mỗi thay đổi có ý nghĩa, phải cập nhật `AGENT_CHANGELOG.md` để phiên làm việc sau hiểu bối cảnh.

## 19. Kiến trúc Tự động hóa Cổng BHYT (Playwright RPA & Local Web Bridge)

Hệ thống cung cấp cơ chế tự động hóa dữ liệu từ Cổng BHYT tích hợp trực tiếp trên WebApp với khả năng **tự động nhận diện môi trường đang sử dụng (Server hoặc Client)**:

### 19.1. Cơ chế Tự động nhận diện (Local Web Bridge)
- Khi người dùng bấm nút **"Chạy Luồng B"** hoặc **"Chạy Luồng C"** trên WebApp:
  1. **Nếu đang ngồi tại Máy trạm (Client PC) và đã mở `Chay_RPA_May_Tram.bat`**: WebApp phát hiện Local Bridge tại `http://127.0.0.1:8765`, gửi lệnh điều khiển Chromium bật lên ngay trên màn hình máy trạm. Sau khi tải file, máy trạm tự đẩy file lên Server và đối soát tức thì.
  2. **Nếu đang mở WebApp trực tiếp trên Máy chủ (Server)**: WebApp gọi API backend `/api/automation/flow-b` hoặc `/api/automation/flow-c` để chạy Chromium trên máy chủ.
  3. **Nếu đang ở Máy trạm nhưng chưa mở Client Runner**: WebApp hiển thị thông báo hướng dẫn bật `Chay_RPA_May_Tram.bat` để mở Chromium tại chỗ, hoặc cho phép tùy chọn chạy tạm thời trên máy chủ.

### 19.2. Cấu trúc mô-đun Tự động hóa (Lõi RPA dùng chung)
- `web_app/services/portal_automation.py`: Lõi RPA dùng chung (`PortalAutomationService`, `CaptchaManager`, `launch_native_browser`, các helper đọc/ghi/gộp Excel bảo toàn `MA_LK` và chuẩn hóa `_CC` $\rightarrow$ `/CC` có fallback độc lập cho máy trạm).
- `portal_downloader/downloader_server.py`: Công cụ tải & gộp hồ sơ tại chỗ (`http://localhost:8765`), tái sử dụng trực tiếp `PortalAutomationService` & `CaptchaManager` từ lõi dùng chung.
- `client_runner/client_agent.py`: Thực thi RPA và Local HTTP Bridge trên Máy trạm Client; sử dụng các helper dùng chung từ `portal_automation.py` (được đóng gói tự động kèm vào `CheckBHYT_Client_Runner.zip` qua `GET /api/client/download-runner`).
- `client_runner/Cai_Dat_May_Tram.bat`: Script cài đặt 1-click cho máy trạm (thư viện + Chromium).
- `client_runner/Chay_RPA_May_Tram.bat`: Script khởi chạy `client_agent.py` trên máy trạm (tương thích cả khi chạy trong repo lẫn khi giải nén gói `.zip` độc lập).

### 19.3. Quy trình chuẩn hóa Luồng B (Tải danh sách đề nghị thanh toán & Tải gộp listbh.xlsx)
1. **Lựa chọn Kỳ quyết toán, Năm & Tháng:** 
   - Trên Cổng BHYT (`/DanhSachHSKCB/Index`), tự động chọn Kỳ quyết toán là **"Tháng"** (`cbx_thoigian`), chọn đúng **Năm** (`cbx_nam` theo tham số `nam` hoặc tự lùi năm qua `resolve_target_month_year()` khi tải tháng 12 vào đầu năm mới) và **Tháng** (`cbx_thang`).
   - Khi chọn trạng thái (`cb_TrangThaiTT`), ưu tiên khớp chính xác hoàn toàn trước rồi mới kiểm tra chuỗi con và xác thực lại giá trị thực tế trên combo; chờ trọn vẹn vòng đời callback (`_wait_for_grid_callback_cycle()`) của `gvDanhSachHoSo` sau khi bấm Tìm kiếm, đọc tổng số dòng trên Pager để đối chiếu và bỏ qua bước 2 nếu `"Chưa đề nghị thanh toán"` báo `0` hồ sơ.
2. **Xác thực toàn vẹn, Tùy chọn Tải gộp & Lưu trữ Theo Tháng:**
   - **Đồng bộ Ngày theo Tháng & Năm Quyết Toán:** Khi mở trang hoặc chọn nút *"Tháng này"*, khoảng ngày đối soát mặc định đặt **`Từ ngày` = đầu tháng (`YYYY-MM-01`)** và **`Đến ngày` = hôm qua (`Today - 1 ngày`)** (tự lùi sang tháng trước nếu hôm nay là mùng 1; giữ nguyên nút *"Hôm nay"* cho đối soát trong ngày). Khi thay đổi `#b_thang` hoặc `#b_nam` (`Năm quyết toán`) trên UI (`web_app/templates/portal_automation.html`, `portal_downloader/templates/index.html`), hàm `syncDateRangeWithMonthYear()` tự động cập nhật `Từ ngày` – `Đến ngày` tương ứng (`Today - 1 ngày` nếu trùng tháng hiện tại và ngày > 1, hoặc ngày cuối tháng đối với tháng quá khứ); đồng thời `client_runner/client_agent.py` cũng mặc định `default_from` = ngày 01, `default_to` = hôm qua và tự cập nhật lại trong `load_config()`.
   - **Chế độ đơn (Mặc định):** Luôn tải vào file tạm trước, kiểm tra chữ ký `PK\x03\x04` và cột khóa chính qua `validate_listbh_excel_file()` (đối chiếu với tổng số dòng Pager nếu có; từ chối ghi đè `listbh.xlsx` nếu là HTML hoặc 0 dòng bất thường) rồi mới `os.replace()` thành `listbh.xlsx`.
   - **Chế độ tải gộp (Tùy chọn - Tích chọn "Tải gộp Chưa đề nghị"):**
     - Đợt 1: Tải danh sách **"Đã đề nghị thanh toán"** $\rightarrow$ file tạm `temp_listbh_da_de_nghi.xlsx` + xác thực bắt buộc.
     - Đợt 2: Tải tiếp danh sách **"Chưa đề nghị thanh toán"** $\rightarrow$ file tạm `temp_listbh_chua_de_nghi.xlsx` + xác thực (nếu 0 dòng thực tế thì giữ nguyên file Đợt 1, không nuốt ngoại lệ khi đọc).
     - Gộp dữ liệu: Đọc bằng `read_excel_preserving_ma_lk`, sử dụng `pd.concat([df_da, df_chua], ignore_index=True)` kèm `dropna(how="all")` và khử trùng lặp theo cột khóa (`Mã liên kết` / `MA_LK`), ghi ra `listbh.xlsx` với định dạng ô Text (`number_format = '@'`) chỉ trên cột `MA_LK` / `Mã liên kết` thông qua `_write_df_preserving_text_excel()` (giữ nguyên toàn bộ cấu trúc 22 cột gốc và chữ số `0` ở đầu/cuối).
   - **Bảo toàn nguyên bản `listbh.xlsx` & hiệu năng cao:** Khi Luồng B hoàn tất (`tai_chua_de_nghi=False`) hoặc khi Admin upload (`_save_and_archive_listbh()`), hệ thống **lưu nguyên vẹn 100% file gốc** vào `listbh.xlsx` (không cắt cột, không ghép nối nhiều kỳ gây nhân bản số dòng), đồng thời dọn sạch các file `listbh_YYYY_MM.xlsx` cũ nếu còn tồn tại. Tác vụ upload/đối soát đồng bộ chạy trên thread pool (`asyncio.to_thread()` với `SessionLocal()` riêng) để không khóa Event Loop Uvicorn, và kích hoạt gạch nợ `RESOLVED` tức thì cho các hồ sơ tồn đọng trên SQLite (`app_state.db`); việc bảo vệ các tháng cũ được quản lý hoàn toàn qua CSDL SQLite và `_compute_covered_months()`.
3. **Đồng bộ toàn diện & Chạy gộp liên hoàn B >> C >> Đối soát trên 3 nền tảng:**
   - **WebApp Server (`/portal-automation`):** Giao diện có đủ ô Tháng, ô Năm (`#b_nam`), Checkbox "Tải gộp Chưa đề nghị", truyền qua `/api/automation/v2/flow-b` (hỗ trợ cảnh báo `partial` cho Luồng C), và thanh **Chạy gộp B + C + Đối soát** (`startFlowBC()`) chạy lần lượt Luồng B $\rightarrow$ Luồng C $\rightarrow$ `POST /api/automation/v2/import-to-system` (vẫn tiếp tục đối soát khi Luồng C `partial` và cảnh báo gói thiếu ở kết quả cuối).
   - **Công cụ Tải tại chỗ (`portal_downloader`):** Có đủ `#b_nam`, Luồng B/C, nút **Chạy gộp B + C + Đối soát** gọi tuần tự `/api/flow-b` $\rightarrow$ `/api/flow-c` $\rightarrow$ `POST /api/push-bc-to-server` đẩy đồng thời cả `listbh.xlsx` và `HoSoLoiChiTiet.xlsx` lên `/api/automation/v2/upload-bc-and-reconcile` để Server đối soát 1 lần (timeout `600s`).
   - **Máy trạm RPA Client (`client_runner`):** Giao diện Tkinter `client_agent.py` ủy quyền hoàn toàn Luồng B/C sang `PortalAutomationService`, có đủ ô `Tháng (B)`, `Năm`, `Từ STT`/`Đến STT`, truyền đủ `fromDate`/`toDate` (`timeout=600s`), và có nút **Chạy gộp B + C + Đối soát** (`start_flow_bc()`) gửi cả 2 tệp lên `/api/automation/v2/upload-bc-and-reconcile`.
4. **Thông báo hoàn tất & UI Khung log:** Tự động bật Modal Popup thông báo kết quả (chi tiết số lượng hồ sơ Đã đề nghị, Chưa đề nghị, tổng gộp, tháng quyết toán, hoặc cảnh báo thiếu gói nếu `partial`), nút tải file Excel về máy và nút kích hoạt đối soát CSDL HIS tức thì. Khung log thời gian thực duy trì cố định chiều cao tối đa với thanh cuộn tự động cuộn theo dòng mới.

### 19.4. Quy trình chuẩn hóa Luồng C (Tải danh sách lỗi chi tiết & Đối soát C)
1. **Quy tắc ngày tìm kiếm (Today), Lọc `1` & Direct URL:** Thiết lập `Today`, lọc Cột 5 = `1` (`_wait_for_grid_callback_cycle`), chọn `100` dòng/trang (có kiểm tra lại `visible_rows`), click 2 lần header cột `Thời gian`, đọc tổng số gói lỗi từ Pager (`_get_grid_pager_info`) để cảnh báo nếu `total_items > to_stt`, sau đó tải từng gói `HSKCB...` qua `ExportExcelKPG_New?maGd={maGD}` kèm kiểm tra `PK\x03\x04` & ghi atomic.
2. **Phân trang vượt ngưỡng 10 trang, Chống lặp & Retry cuối:** Sử dụng `_goto_next_grid_page()` (DevExpress `GotoPage` API + `.dxp-num` + nút `Next`), dùng `cumulative_offset` khi fallback STT, khóa chống tải trùng `seen_ma_gd` / `prev_page_sig`, và tự động retry thêm 1 lượt cuối cho các gói tải thất bại trước khi gộp; trả về `status = "partial"` cùng `failed_records` / `failed_files` nếu vẫn còn gói lỗi.
3. **Gom file bảo toàn chuỗi `MA_LK` bằng `openpyxl`, Chuẩn hóa `_CC` -> `/CC` & Đối chiếu Nguồn Tin Cậy HIS (`trusted_keys`):** Đọc trực tiếp ô `MA_LK` / `Mã liên kết` bằng `openpyxl` (`read_only=True`, giới hạn `max_row = len(df) + 1`, kiểm tra `cell.value`, `cell.data_type`, `cell.number_format` để khôi phục cả các ô lưu kiểu số có định dạng hiển thị thập phân như `0.000000`), chuyển đổi toàn bộ hậu tố `_CC`/`_cc` sang `/CC` ngay khi gộp `merge_excel_files()`, khử trùng lặp theo nội dung lỗi (loại trừ `STT`, `TT`, `MA_GD` để tránh nhân bản dòng khi gửi nhiều lần; chuẩn hóa khoảng trắng & hoa/thường trên cột tạm), ghi atomic thành `HoSoLoiChiTiet.xlsx` kèm khóa định dạng Text (`number_format = '@'`) trên cột `MA_LK`, báo cáo `failed_files` nếu có tệp hỏng, và đối chiếu có căn cứ với tập `MA_LK` nguồn từ SQL Server HIS (`resolve_ma_lk_against_trusted_set`).

### 19.5. Cơ chế xử lý đối soát ca lỗi khi đã gửi cổng
- Khi chạy Đối soát C: nếu một ca bệnh (`MA_LK`) vừa có trong danh sách đã gửi (`listbh`) nhưng lại xuất hiện trong file lỗi chi tiết (`HoSoLoiChiTiet.xlsx`):
  - Hệ thống ưu tiên đánh dấu ca đó thuộc nhóm **LỖI (`LOI`)**.
  - Tự động gắn kèm `MALOI`, `MOTALOI`, nguyên nhân và hướng dẫn khắc phục cụ thể từ danh mục `error_definitions`.
  - Phân loại rõ cờ `requires_his_reset` (Bắt buộc Reset HIS hay Khoa tự sửa) để IT và Khoa lâm sàng phối hợp xử lý dứt điểm trước khi gửi lại lên cổng BHYT.

### 19.5. Danh mục Định nghĩa & Hướng dẫn Lỗi XML BHYT
- Hệ thống duy trì danh mục 67 định nghĩa lỗi XML trong CSDL `app_state.db` (bảng `error_definitions`).
- Bao phủ đầy đủ các nhóm lỗi phổ biến:
  - **XML3:** `DIEN_BIEN_LS` (thiếu diễn biến lâm sàng), `TOMTAT_KQ` (thiếu tóm tắt cận lâm sàng), `MA_BS_DOC_KQ` (thiếu mã bác sĩ đọc kết quả), `KET_LUAN` (thiếu kết luận CĐHA/TDCN), `MA_BAC_SI` (mã người thực hiện/chỉ định trống), `MA_THUOC`/`MA_VAT_TU` (thiếu mã tương đương), v.v.
  - **XML5:** `NGAY_TH_YL` (ngày thực hiện y lệnh sai), `XML5` (thông tin chi tiết thuốc/vật tư).
  - **XML8 (Tóm tắt HSBA):** `MA_TTDV` (thiếu mã tương đương dịch vụ).
  - **XML9, XML11, XML13, v.v.:** Các thông tin giấy chứng sinh, giấy chứng nhận nghỉ dưỡng thai, phiếu chuyển tuyến.
- Quản trị viên và IT có thể tùy chỉnh nguyên nhân và hướng dẫn khắc phục trên WebApp (`/admin` -> Tab Quản lý Lỗi).

### 19.6. Cơ chế Tự động giải Captcha (Auto-OCR) & Cầu nối Nhập Captcha từ xa (Remote Workstation Bridge)
Nhằm giải quyết triệt để vấn đề máy trạm không thể nhìn thấy màn hình trình duyệt chạy trên máy chủ để gõ Captcha, hệ thống triển khai cơ chế kết hợp 2 lớp:
1. **Lớp 1 - AI Auto-OCR (`ddddocr`):**
   - Trình duyệt tự động trích xuất chuỗi Base64 của ảnh `#Captcha_IMG1`.
   - Sử dụng mô hình `ddddocr` chạy in-memory để phân loại và giải mã ký tự trong 0.05 giây.
   - Tự động điền kết quả vào ô `#Captcha_TB_I` và click nút "Đăng nhập".
   - Kiểm tra trạng thái đăng nhập: nếu thành công, lưu session vào `portal_storage_state.json` và tiếp tục quy trình tự động hóa.
2. **Lớp 2 - Cầu nối Nhập Captcha từ xa qua Server-Sent Events (SSE):**
   - Nếu mã Auto-OCR chưa chuẩn hoặc Cổng BHYT yêu cầu nhập lại: Server mã hóa ảnh Captcha thành Base64 và phát sự kiện `[CAPTCHA_REQUIRED] data:image/png;base64,...###<ocr_suggestion>`.
   - Giao diện Web trên máy trạm ngay lập tức bật Modal Popup hiển thị ảnh Captcha kèm gợi ý OCR, autofocus vào ô nhập liệu.
   - Người dùng máy trạm chỉ cần nhìn ảnh trên màn hình, xác nhận hoặc sửa lại mã và bấm Enter / "Xác nhận". Ô nhập liệu sử dụng font Monospace, tắt tự động viết hoa (`autocapitalize="none"`), phân biệt chính xác chữ HOA - chữ thường theo đúng yêu cầu Cổng BHYT.
   - Máy trạm gửi mã qua API `/api/automation/v2/submit-captcha`. Server nhận giá trị, tự động điền vào Cổng BHYT và hoàn tất đăng nhập.
   - Khi đăng nhập thành công, Server phát `[CAPTCHA_SUCCESS]` để Web máy trạm tự động ẩn Popup.

## 20. Kiến trúc Tối ưu hóa Hiệu năng & Chỉ mục CSDL (High-Performance Architecture)

Nhằm đảm bảo hệ thống phản hồi tức thì và không bị treo đứng khi số lượng hồ sơ tăng lớn (hàng chục nghìn records), kiến trúc được chuẩn hóa qua 3 tầng:

### 20.1. Tầng Cơ sở dữ liệu (Database Indexing & WAL Mode)
- Cấu hình SQLite `PRAGMA journal_mode=WAL;`, `PRAGMA synchronous=NORMAL;`, `PRAGMA busy_timeout=30000;` và `timeout=30` trên `web_app/database.py` để hỗ trợ đọc/ghi đồng thời an toàn không bị khóa DB (`database is locked`).
- Thiết lập hệ thống Composite Indexes và Single Indexes trên bảng `records`:
  - `ix_records_type_status_ngay`: Index tổng hợp trên `(type_group, status, ngay_ra_vien)` phục vụ truy vấn danh sách LOI và FAIL theo khoảng ngày.
  - `ix_records_dept_type_status`: Index tổng hợp trên `(ten_khoa, type_group, status)` phục vụ riêng cho các khoa lâm sàng truy xuất hồ sơ theo khoa.
  - `ix_records_status`: Index đơn trên trạng thái hồ sơ (`PENDING`, `WAITING_RESEND`, `RESOLVED`).
  - `ix_records_type_group`: Index đơn trên nhóm hồ sơ (`LOI`, `FAIL`).
  - `ix_records_ngay_ra_vien`: Index đơn trên ngày ra viện.
- Tự động chạy migration `CREATE INDEX IF NOT EXISTS` khi ứng dụng khởi động để bảo đảm tính tương thích với mọi bản sao CSDL cũ.

### 20.2. Tầng Backend API (FastAPI)
- Tra cứu danh mục lỗi $O(1)$ bằng bảng băm (Dictionary Lookup):
  - Thay thế thuật toán lặp lồng $O(N \times M)$ trước đây bằng việc tiền xử lý danh mục `ErrorDefinition` thành bảng băm theo mã lỗi chuẩn hóa `defs_by_code: dict[str, list[ErrorDefinition]]`.
  - Tốc độ xử lý dữ liệu lỗi tăng ~19.4 lần, loại bỏ hàng trăm nghìn phép tính Regex lặp lại không cần thiết.

### 20.3. Tầng Frontend (Pagination & Debounce)
- **Phân trang Client:**
  - Tab Danh sách Lỗi (`#tab_loi`), Tab Danh sách FAIL (`#tab_fail`) trên `admin.html` và Màn hình Khoa trên `department.html` được trang bị thanh phân trang độc lập (`loiPagination`, `failPagination`, `deptPagination`).
  - Tùy chọn 30, 50, 100, 200 dòng/trang. Trình duyệt chỉ render 30-50 dòng DOM của trang hiện tại (thời gian render < 5ms), triệt tiêu hoàn toàn hiện tượng "Trang không phản hồi".
- **Chống dội phím (Debounce 250ms):**
  - Các ô tìm kiếm nhanh (`#loi_search`, `#fail_search`, `#deptSearch`) áp dụng kỹ thuật debounce 250ms, chỉ lọc dữ liệu khi người dùng ngừng gõ, loại bỏ tình trạng đơ layout khi tìm kiếm.

## 21. Bảng điều khiển Khởi chạy Máy chủ GUI một chạm (LaunchWebBHYT)

Để đơn giản hóa vận hành cho quản trị viên và phòng CNTT, tập lệnh `LaunchWebBHYT.py` cung cấp giao diện Tkinter trực quan để cài đặt, khởi chạy và giám sát hệ thống:
- **Tự động nhận diện môi trường ảo `.venv`:**
  - Tự động ưu tiên sử dụng `python.exe` và `pythonw.exe` nằm trong thư mục `.venv/Scripts/` của dự án nếu tồn tại, loại bỏ hoàn toàn nguy cơ chạy nhầm vào Python hệ thống thiếu thư viện.
- **Xác thực trạng thái cổng thực tế (Health check thông minh & chống `[Errno 10048]`):**
  - `is_port_active()` kiểm tra kết nối socket với timeout `1.5s` và đối chiếu fallback qua `is_port_listening_netstat()` (`_get_listening_pids_on_port()`) để không báo nhầm `STOPPED` khi Event Loop đang bận.
  - Khi dừng hoặc khởi động lại, `stop_server_on_port_sync()` tìm đúng PID đang `LISTENING` trên cổng, sử dụng `taskkill /F /T /PID` (kèm tự động nâng quyền UAC `ShellExecuteW(..., "runas", ...)` nếu tiến trình cũ chạy quyền `SYSTEM`/Administrator), chờ socket giải phóng hoàn toàn và chặn khởi chạy trùng nếu cổng vẫn bị chiếm.
  - Sử dụng cờ `-u` và `PYTHONUNBUFFERED=1` để log không bị kẹt trong RAM.
  - Lắng nghe trạng thái cổng tối đa 15 giây (30 lần x 0.5s), phân biệt rõ giữa trường hợp tiến trình thực sự crash (`poll() != None` kèm exit code) và trường hợp hệ thống nạp chậm.
- **Tự khởi động cùng hệ điều hành (Auto-start Service):**
  - Đăng ký tác vụ `CheckBHYT_LAN_WebApp` qua Windows Task Scheduler bằng cấu hình XML chuẩn Server 24/7 (`build_autostart_task_xml()`, hỗ trợ tự nâng quyền UAC): đặt `WorkingDirectory` theo thư mục dự án, `ExecutionTimeLimit=PT0S` (chạy vô thời hạn), cho phép chạy khi dùng pin/UPS (`DisallowStartIfOnBatteries=false`, `StopIfGoingOnBatteries=false`), trễ `15s` khi khởi động máy (`BootTrigger` / `SYSTEM`) hoặc `10s` khi đăng nhập (`LogonTrigger`), tự khởi động lại tối đa 3 lần nếu lỗi (`RestartOnFailure`), kèm nút **"Chạy thử tác vụ ngay"** (`test_run_autostart()`).
  - `web_app/run.py` tích hợp `ensure_std_streams()` tự động chuyển hướng `sys.stdout`/`sys.stderr` sang `web_app_server.log` và tắt `use_colors` khi không có TTY, khắc phục triệt để lỗi `NoneType.isatty` khi chạy ngầm qua `pythonw.exe`.
  - `CONFIG_FILE` (`launcher_config.json`) dùng đường dẫn tuyệt đối theo `BASE_DIR` của `LaunchWebBHYT.py`.

## 22. Hệ thống Kiểm tra XML Độc lập V2 (Tab 9 - XML Validator V2)

### 22.1. Mục tiêu và Nguyên tắc phân nhánh độc lập
Nhằm hỗ trợ kiểm tra chất lượng dữ liệu XML của các ca bệnh trước khi gửi cổng BHYT hoặc sau khi bị cổng từ chối, hệ thống triển khai kiến trúc 2 nhánh hoàn toàn độc lập:
- **Nhánh A (Luồng đối soát và xử lý lỗi truyền thống):** Đối soát giữa danh sách đề nghị thanh toán từ SQL HIS (`df_sql`), danh sách đã gửi cổng (`df_listbh`) và tệp lỗi chi tiết (`df_hsloi` / `HoSoLoiChiTiet.xlsx`). Lưu trữ và tác nghiệp trên CSDL `app_state.db` (các bảng `records`, `error_definitions`, `error_history_archive`).
- **Nhánh B (Validate XML V2 độc lập):** Đọc trực tiếp các bảng XML có sẵn trên SQL Server theo khóa `MA_LK` của các hồ sơ chưa gửi cổng thành công (`FAIL` và `LOI` có `status != 'RESOLVED'`), thực thi bộ quy tắc nghiệp vụ đa chuẩn (9324, 4210, 4750) và lưu trữ trên CSDL SQLite riêng biệt `web_app/xml_validation_v2.db`. Thất bại hay hủy tiến trình ở Nhánh B không bao giờ làm gián đoạn hay ảnh hưởng đến dữ liệu Nhánh A.

### 22.2. Nguồn dữ liệu SQL Server, Column Projection và An toàn truy vấn
- **Máy chủ SQL Server:** `thsrvsql01`
- **CSDL XML:** `eHospital_ThienHanh_XML`
- **Schema:** `dbo`
- **Phạm vi 15 bảng XML:** Bao phủ toàn bộ từ `XML1_CV130` đến `XML15_CV130`.
- **Khóa liên kết hồ sơ & Chuyển đổi ca cấp cứu `_CC` ↔ `/CC`:** Sử dụng khóa ngoại nghiệp vụ duy nhất `MA_LK` (có trên toàn bộ 15 bảng XML) để gom toàn bộ dữ liệu phân cấp của một bệnh nhân vào một đối tượng `CaseXmlData`. Đối với các hồ sơ cấp cứu nội trú có hậu tố `_CC`, hàm `to_sql_ma_lk()` tự động chuyển đổi sang định dạng `/CC` của SQL Server khi truy vấn (`26.045759_CC` $\rightarrow$ `26.045759/CC`) và dùng bảng ánh xạ 2 chiều `sql_to_orig_map` để trả dữ liệu về đúng khóa gốc ban đầu (tuyệt đối không tìm kiếm kiểu cắt bỏ hậu tố).
- **Cam kết an toàn tuyệt đối, Column Projection và Tham số hóa truy vấn:**
  - **Tối ưu Column Projection:** Thay vì `SELECT *` tốn dung lượng mạng và bộ nhớ RAM trên các bảng quy mô cực lớn (XML4 ~16 triệu dòng, XML3 ~6.4 triệu dòng), hệ thống xác định rõ danh mục cột cần thiết (`XML_TABLE_COLUMNS`) cho 15 bảng XML (bao gồm đầy đủ các cột bắt buộc, cột chuẩn Công văn 130 như `MA_THE_BHYT`, `MA_LY_DO_VNT`, `T_TONGCHI_BH`, `DIA_CHI`, `TINH_TRANG_RV`, `MUC_HUONG`, `MA_KHU_VUC`, `T_VANCHUYEN`, `T_GIUONG`, `PHAM_VI`, `TYLE_TT_BH`, `TYLE_TT_DV`, `THANH_TIEN_BV`, `THANH_TIEN_BH`, `T_NGOAIDS`, `NGAY_TH_YL`,...). Có cơ chế fallback tự động về `SELECT *` nếu schema SQL Server cũ thiếu trường, kèm phương thức `test_connection()` và API `POST /api/admin/xml-v2/test-connection` để kiểm tra kết nối và đếm số bảng XML tồn tại qua `INFORMATION_SCHEMA.TABLES` trực tiếp trên giao diện Tab 9.
  - **Tùy chọn Lock Hint:** Hỗ trợ cấu hình `use_nolock: bool` (mặc định True để tránh leo thang khóa S-Lock làm ảnh hưởng đến bác sĩ/nhân viên thu ngân viện).
  - **Tham số hóa ODBC:** Sử dụng Parameterized Query chuẩn ODBC: `SELECT cols FROM dbo.{tbl} {lock_hint} WHERE MA_LK IN (?, ?, ?)` với `cur.execute(sql, tuple(chunk))`, loại bỏ hoàn toàn nguy cơ SQL Injection và tương thích 100% Python 3.10+.
  - Tuyệt đối không có lệnh `INSERT`, `UPDATE`, `DELETE`, `ALTER` hoặc gọi các Stored Procedure tạo XML.
  - **Trạng thái đọc theo từng hồ sơ (`case_table_status`):** Ghi nhận trạng thái đọc riêng biệt cho từng bệnh nhân trong từng chunk. Phân biệt rõ bảng rỗng hợp lệ (`EMPTY` do bệnh nhân không có thuốc/DVKT) với lỗi truy vấn (`ERROR`). Lỗi của một chunk không bao giờ bị ghi đè hay xóa dấu vết bởi chunk thành công sau đó.

### 22.3. Bộ quy tắc Đa chuẩn, Ma Trận Phụ Thuộc Bảng và Triệt tiêu Báo sạch sai (Anti-False-Negative)
- **Hỗ trợ đa chuẩn với Catalog 123 quy tắc (113/123 quy tắc thực thi trực tiếp trên XML, đạt >91%):** Nhận diện và áp dụng quy tắc theo Quyết định 9324/QĐ-BHXH (12/12 quy tắc), Quyết định 4210/QĐ-BYT (43/50 quy tắc), Quyết định 4750/QĐ-BYT (51/54 quy tắc) và 7/7 nhóm quy tắc đặc tả Cổng tiếp nhận (CTN 4750). Các quy tắc còn lại yêu cầu đối chiếu danh mục dùng chung quốc gia ngoài bảng XML (ICD-10, danh mục thuốc/DVKT/hành chính Bộ Y tế) được giữ trung thực ở trạng thái `UNIMPLEMENTED` (`INCOMPLETE_DATA`).
- **Ma trận phụ thuộc bảng XML xuyên suốt (`RULE_REQUIRED_TABLES_MAP`):**
  - Mọi quy tắc trước khi trả về `PASSED` đều phải đối chiếu với danh sách bảng phụ thuộc bắt buộc.
  - Nếu bất kỳ bảng phụ thuộc nào (ví dụ XML2/XML3 đối với quy tắc tính tiền, hoặc XML6..XML15 đối với quy tắc đối chiếu chéo nhân thân) bị lỗi truy vấn (`case.is_table_error()`), quy tắc đó bắt buộc bị hạ xuống `RuleStatus.INCOMPLETE_DATA`, triệt tiêu hoàn toàn rủi ro kết luận hợp lệ giả (False Negative).
- **Nguyên tắc phân định trạng thái trung thực:**
  - `HAS_ERRORS`: Phát hiện ít nhất 1 quy tắc bị vi phạm (kèm chi tiết giá trị thực tế và điều kiện kỳ vọng).
  - `INCOMPLETE_DATA`: Dữ liệu chưa đủ điều kiện đánh giá toàn diện, bảng dữ liệu phụ thuộc gặp lỗi truy vấn, hoặc hồ sơ không vi phạm các quy tắc đã code nhưng còn các quy tắc logic trong Catalog chưa có mã thực thi trong phiên bản hiện tại. Hệ thống thông báo rõ: *"Đã kiểm tra X quy tắc (không phát hiện lỗi); còn Y quy tắc chưa đủ điều kiện đánh giá"*.
  - `NO_ERRORS_FOUND`: Chỉ cấp nhãn ĐẠT HỢP LỆ khi 100% quy tắc áp dụng của chuẩn đó đều được kiểm tra và hoàn toàn không có vi phạm.
  - `MISSING_XML`: Không tìm thấy bản ghi XML của hồ sơ trên SQL Server.
  - `RULESET_UNDETERMINED`: Dữ liệu XML thiếu các trường đặc thù để nhận diện chuẩn áp dụng.

### 22.4. Tác nghiệp Chọn Hồ Sơ và Quản lý Tiến trình
- **Bộ lọc ca chưa gửi chính xác (Xử lý 3-valued logic SQL):** Lọc ca chưa gửi từ bảng `records` sử dụng `Record.type_group.in_(["FAIL", "LOI"])` kết hợp `or_(Record.status != 'RESOLVED', Record.status.is_(None))` để không bao giờ bỏ sót các ca mới chưa gán status hoặc có status là NULL. Validate nghiêm ngặt định dạng ngày `doi_soat_date`. Hỗ trợ lấy fallback `ho_ten` và `ma_the` (`MA_THE` / `MA_THE_BHYT`) từ bảng `XML1` nếu metadata đầu vào để trống khi lưu `ValCaseSnapshot` và `ValResult`.
- **Tuần tự hóa an toàn Snapshot (Xử lý Decimal, Datetime, Bytes):** Dữ liệu các bảng XML truy vấn từ SQL Server chứa các trường `NUMERIC`/`DECIMAL`/`MONEY` (được thư viện `pyodbc` chuyển thành `Decimal`) và `datetime`. Khi lưu `raw_snapshot_json` vào `val_case_snapshots`, hệ thống sử dụng hàm định dạng `_json_serialize_xml_value` tự động ép `Decimal` sang số (`int`/`float`), `datetime`/`date` sang ISO string và giải mã `bytes`, loại bỏ triệt để ngoại lệ `TypeError: Object of type Decimal is not JSON serializable`.
- **Bảo toàn trạng thái hủy tiến trình:** Quản lý tiến trình qua đối tượng `CURRENT_VALIDATION_PROGRESS` dùng `.clear()` và `.update()` in-place. Nếu người dùng bấm "Hủy", trạng thái `CANCELLED` được bảo toàn và ghi nhận vĩnh viễn vào CSDL, không bao giờ bị ghi đè thành `COMPLETED`.

### 22.5. Xuất Báo cáo Excel Chuyên dụng
- Module `report_exporter.py` hỗ trợ xuất báo cáo kiểm tra XML chuyên sâu ra tệp Excel định dạng OpenXML:
  - **Sheet 1 (Tổng Hợp Hồ Sơ):** Xuất toàn bộ danh sách hồ sơ kiểm tra theo đợt (`ValResult.run_id == run_id`), phân loại chuẩn, trạng thái validate, số lỗi, số đạt và tóm tắt kết quả.
  - **Sheet 2 (Chi Tiết Vi Phạm):** Danh sách chi tiết từng lỗi vi phạm của từng hồ sơ (chuẩn, mã lỗi, tên quy tắc, bảng XML, trường dữ liệu, giá trị thực tế, điều kiện kỳ vọng và nội dung giải thích).


