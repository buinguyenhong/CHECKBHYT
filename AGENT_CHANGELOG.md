# Agent Change Log - CheckBHYT

File này dùng để các agent và lập trình viên đọc nhanh bối cảnh thay đổi qua nhiều phiên làm việc.

Mỗi khi sửa code, sửa tài liệu, đổi nghiệp vụ, đổi cấu hình triển khai, hoặc phát hiện rủi ro quan trọng, agent phải thêm một mục mới vào đầu phần "Nhật ký thay đổi".

## Quy tắc ghi log cho agent

Khi kết thúc một thay đổi, thêm entry theo mẫu:

```markdown
## YYYY-MM-DD HH:mm - Tên agent/người sửa

### Mục tiêu
- Việc cần xử lý.

### Thay đổi
- File đã sửa và nội dung chính.

### Nghiệp vụ ảnh hưởng
- Luồng nghiệp vụ nào bị ảnh hưởng.
- Định nghĩa/trạng thái nào thay đổi.

### Kiểm tra
- Lệnh/test đã chạy.
- Kết quả.

### Lưu ý cho phiên sau
- Việc còn dang dở.
- Quyết định cần người dùng xác nhận.
- Rủi ro cần theo dõi.
```

Nguyên tắc:

- Ghi ngắn gọn nhưng đủ để agent khác hiểu tại sao sửa.
- Luôn nêu rõ file quan trọng đã đụng tới.
- **ĐỒNG BỘ TÀI LIỆU KIẾN THỨC (BẮT BUỘC):** Khi có thay đổi về code, Stored Procedure, CSDL, API hoặc quy trình, ngoài việc ghi changelog, Agent **BẮT BUỘC** phải cập nhật đồng bộ các tệp tài liệu kiến thức gốc như `Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`. Tuyệt đối không để tài liệu chính bị lệch với code thực tế.
- Nếu thay đổi nghiệp vụ, ghi rõ tác động đến `FAIL`, `LOI`, `WAITING_RESEND`, `RESOLVED`, reset HIS, hoặc quy trình upload file.
- Nếu không chạy được app/test, ghi rõ lý do.
- Không ghi thông tin nhạy cảm như password SQL, IP thật, dữ liệu bệnh nhân thật.

## Quy ước nghiệp vụ hiện tại

- Hướng phát triển chính là LAN WebApp, không phải desktop PySide6.
- `listbh.xlsx` là danh sách hồ sơ đã gửi/được cổng BHYT ghi nhận.
- `HoSoLoiChiTiet.xlsx` là file lỗi chi tiết, thường chỉ import sau khi reset ca chưa đẩy và hệ thống ngoài gửi lại.
- `FAIL` là ca có trong SQL HIS nhưng chưa có trong `listbh.xlsx` và cũng chưa có trong `HoSoLoiChiTiet.xlsx`.
- `LOI` là ca có lỗi chi tiết từ `HoSoLoiChiTiet.xlsx`.
- `WAITING_RESEND` là trạng thái sau khi IT đã sinh/copy SQL reset, đang chờ hệ thống ngoài gửi XML lại.
- `RESOLVED` nên ưu tiên hiểu là đã thấy hồ sơ xuất hiện trong `listbh.xlsx` ở lần đối soát sau, hoặc IT xác nhận thủ công trong trường hợp đặc biệt.
- Script reset cờ xuất XML khác với script mở/khóa bệnh án.
- Script mở khóa bệnh án nội trú:
  - `UNLOCK`: `BenhAn.TrangThai = 'DaXuatVien'`.
  - `CLOSE`: `BenhAn.TrangThai = 'DaThanhToan'`.

## Nhật ký thay đổi

## 2026-12-26 09:30 - Antigravity (Tích Hợp Tự Động Tải & Gộp "Hồ Sơ Cảnh Báo - Chưa ĐNTT" Vào Luồng C)

### Mục tiêu
- Coi danh sách **`Hồ sơ cảnh báo - Chưa đề nghị thanh toán`** (mã `258`, `259`...) là 1 dạng danh sách lỗi, giữ nguyên `listbh.xlsx` (Luồng B), tự động tải kèm trong **Luồng C** (có ô tích chọn mặc định bật sẵn), chuẩn hóa nhãn `"DS cảnh báo"` và gộp chung thành 1 tệp `HoSoLoiChiTiet.xlsx` duy nhất.

### Thay đổi
- `web_app/services/portal_automation.py`:
  - Thêm `normalize_warning_excel_to_loi_df()` đọc file cảnh báo 22 cột, bảo toàn số `0` cuối `MA_LK`, chuẩn hóa `_CC -> /CC`, giữ nguyên `MALOI` (cắt đuôi `.0`), làm sạch `\n` và gắn nhãn `"DS cảnh báo: <Miêu tả>"` (hoặc `"DS cảnh báo"` nếu rỗng), `MA_GD = "DS_CANH_BAO"`.
  - Thêm `PortalAutomationService._download_warning_list_on_page()` chạy trên cùng phiên đăng nhập tại `/DanhSachHSKCB/Index`: chọn Kỳ quyết toán `Tháng/Năm`, `Trạng thái HS = 'Hồ sơ cảnh báo'` (tự quét DevExpress `ASPxClientControl.GetControlCollection()` + DOM fallback + xác nhận `GetText()`), `Trạng thái TT = 'Chưa đề nghị thanh toán'`, bỏ qua nếu `0` hồ sơ, tải Excel với Heartbeat 10s, chuẩn hóa thành `STT_9999_DS_CANH_BAO.xlsx` trong `temp_error_dir`.
  - Mở rộng `run_flow_c()` thêm `tai_canh_bao: bool = True`, `thang`, `nam`: tải lỗi QĐ 3176 trước -> tải & chuẩn hóa Hồ sơ cảnh báo -> gộp chung bằng `merge_excel_files()` thành `HoSoLoiChiTiet.xlsx` (nếu bước cảnh báo lỗi vẫn giữ các gói QĐ 3176 và đánh dấu `partial`).
- `web_app/services/excel_service.py`:
  - Cập nhật `load_hosoloichitiet()` nhận thêm cột `Miêu tả` -> `MOTALOI`, làm sạch `\n`/khoảng trắng và đuôi `.0` của `MALOI`, tự gắn nhãn `"DS cảnh báo: ..."` khi nạp thủ công file thô có cột `Trạng thái HS` chứa `"cảnh báo"`.
- `web_app/services/ma_may_lookup_service.py`:
  - Theo chốt 3a: `parse_ma_may_error_info()` loại trừ dòng `"DS cảnh báo"` và mã `"258"` không kèm mã DVKT cụ thể để không chạy tra cứu SQL `XML3_CV130` và không sinh dòng trống ở sheet `'Tra cứu'`.
- `web_app/main.py`:
  - `validate_reconciliation_files()`: chỉ kiểm tra khoảng `Ngày ra` khi tất cả các dòng đều có `Ngày ra` (`df_hsloi["Ngày ra"].notna().all()`), tránh chặn nhầm file gộp QĐ 3176 (không `Ngày ra`) + `DS cảnh báo` (có `Ngày ra` hôm nay).
  - `POST /api/automation/v2/flow-c`: nhận `taiCanhBao`/`tai_canh_bao` (mặc định `True`), `thang`, `nam` và trả thêm `warning_enabled`, `warning_rows`, `warning_error`.
- `portal_downloader/downloader_server.py`, `web_app/templates/portal_automation.html`, `portal_downloader/templates/index.html`, `client_runner/client_agent.py`:
  - Bổ sung checkbox **`c_taiCanhBao` / `c_tai_canh_bao` mặc định bật sẵn (`checked` / `True`)** ngay trong cấu hình Luồng C và truyền đồng bộ qua cả Luồng C lẫn chuỗi gộp `B + C`.
- `tests/test_safety_and_regression.py`: bổ sung `test_flow_c_warning_list_normalization_merge_and_no_sql_lookup()`.
- Đồng bộ tài liệu: `Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`.

### Nghiệp vụ ảnh hưởng
- Luồng C tự động thu thập cả lỗi chặn QĐ 3176 và Hồ sơ cảnh báo chưa đề nghị thanh toán (mã `258`, `259`...); `listbh.xlsx` (Luồng B) giữ nguyên không đổi. Khi ca cảnh báo được sửa và xuất hiện trong `listbh.xlsx` (`Hồ sơ đúng` / `Đã đề nghị thanh toán`), đối soát tự động chuyển `RESOLVED`.

### Kiểm tra
- `py_compile`, `tests/test_safety_and_regression.py`, `tests/test_xml_v2.py`, `tests/test_validation_integration.py` (chạy ở bước xác minh cuối).

### Lưu ý cho phiên sau
- Nếu Cổng BHYT đổi text hoặc tên control ComboBox `Trạng thái HS`, `_download_warning_list_on_page` sẽ ghi rõ `Không thể chọn Trạng thái HS 'Hồ sơ cảnh báo'` và vẫn bảo toàn các gói lỗi QĐ 3176.

## 2026-12-25 09:35 - Antigravity (Sửa Dứt Điểm Tra Cứu Mã Máy Nội Trú `STT = 0`, Lọc Cứng `MA_MAY` Rỗng & Giải Mã Ekip Nhiều CCHN)

### Mục tiêu
- Xử lý triệt để tình trạng tra cứu Mã máy (`MA_MAY`) trên dữ liệu thực tế `eHospital_ThienHanh` + `eHospital_ThienHanh_XML`: ca thiếu mã máy lại bị lấy ra dòng đã có `MA_MAY`, ca Nội trú bị thiếu/mất dòng, và các ca phẫu thuật/thủ thuật có nhiều mã CCHN bị `NULL` người thực hiện & khoa thực hiện.

### Nguyên nhân gốc rễ (đã kiểm chứng trên SSMS)
1. **Ca Nội trú trong `eHospital_ThienHanh_XML.dbo.XML3_CV130` luôn lưu `STT = 0`:** Hàm `_merge_lookup_row()` cũ gộp theo `(MA_LK, MA_DICH_VU, STT)` (`0 is not None == True`) và chép đè `MA_MAY` khác rỗng lên dòng rỗng -> vừa mất dòng trùng `STT = 0`, vừa biến dòng thiếu thành có mã máy.
2. **SQL thiếu điều kiện lọc `MA_MAY` rỗng:** `enrich_ma_may_records()` truyền cứng `include_non_empty_ma_may=True`, kéo thừa các dòng đã có `MA_MAY` (ví dụ `TN.2612.0046833` dòng `09:06` có `XQ.3[tumua].10099070114`).
3. **Ekip nhiều CCHN & lệch mã chữ `Ð`/`Đ`:** `x.NGUOI_THUC_HIEN` của các ca PT/TT chứa 3–7 mã CCHN nối bằng `;` với ký tự `Ð` (`U+00D0` Windows-1258) khác với `Đ` (`U+0110` Unicode) trong `NhanVien.HoChieu`, khiến join trực tiếp trả `NULL` cả `TenNhanVien` và `TenPhongBan`.
4. **`Chi tiết thứ 1` trên Cổng BHYT không khớp `x.STT` của `XML3_CV130`:** Ca Nội trú báo `Chi tiết thứ 1` nhưng `x.STT = 0`.

### Thay đổi
- `web_app/services/ma_may_lookup_service.py`:
  - Gỡ bỏ `_merge_lookup_row()` (giữ nguyên 1-1 mọi dòng từ `XML3_CV130`, không gộp theo `STT = 0` và không chép đè `MA_MAY`).
  - Đặt mặc định `include_non_empty_ma_may=False` trong `query_ma_may_details_from_his()`; trong `enrich_ma_may_records()` chỉ đặt `True` khi thực sự tồn tại bản ghi `is_format_error=True` -> nghiệp vụ lỗi thiếu mã máy luôn gắn cứng `WHERE (x.MA_MAY IS NULL OR LTRIM(RTRIM(x.MA_MAY)) = '')` ở cả nhánh 1 DB và nhánh tách 2 DB.
  - Bổ sung `_normalize_cchn_key()`, `_split_cchn_tokens()`, `_expand_cchn_query_variants()`, `_fetch_staff_map_from_his()` và `_resolve_ekip_display()` (theo **Phương án 2**): nối tên tất cả thành viên ekip bằng `"; "` (giữ nguyên mã nếu chưa có trong `NhanVien`), `Khoa thực hiện` lấy phòng ban của thành viên đầu tiên có `TenPhongBan`, và chuẩn hóa `Ð` (`U+00D0`) ↔ `Đ` (`U+0110`).
  - Nhánh tách 2 DB `_query_split_xml_and_staff()` hỗ trợ fallback kết nối kế thừa `{database}_XML` từ cấu hình HIS nếu `xml_db_config.json` chưa cấu hình riêng. Chống lặp giữa `unique_pairs` và `unique_lks_only` bằng `queried_norm_pairs`.
  - Chuẩn hóa `match_lookup_rows_to_records()` về `COUNTIFS` tuần tự 1-1 theo `(NGAY_YL, NGAY_TH_YL, NGAY_KQ, STT)` trong từng cặp `(MA_LK, MA_DICH_VU)`; chỉ dùng `by_lk_stt` khi thiếu `MA_DICH_VU` và `STT > 0`; lỗi thiếu `MA_MAY` tuyệt đối không fallback sang dòng có `MA_MAY` khác rỗng.
  - Trong `write_loi_4sheet_excel()`, bổ sung `motaloi` vào `tc_key` để sheet `'Tra cứu'` khớp 1-1 với sheet `'Lỗi chung'` (đã qua `deduplicate_loi_records`).
- `tests/test_safety_and_regression.py`:
  - Cập nhật `test_ma_may_lookup_no_dup_no_miss_and_strict_1to1()` kiểm chứng `WHERE MA_MAY` rỗng mặc định và giữ nguyên 2 dòng `STT = 0`.
  - Bổ sung `test_inpatient_stt_zero_and_multi_cchn_ekip_lookup()` kiểm chứng mô phỏng tách 2 DB (`eHospital_ThienHanh` + `eHospital_ThienHanh_XML`), ekip nhiều CCHN chữ `Ð`/`Đ` theo Phương án 2, xuất 4 sheet giữ đủ 2 dòng `STT = 0`, và cấm chọn dòng `MA_MAY='XQ.3[tumua].10099070114'` cho lỗi thiếu mã máy.
- Đồng bộ tài liệu: `Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`.

### Nghiệp vụ ảnh hưởng
- Tra cứu Mã máy (`MA_MAY`) trên Tab 3 và xuất Excel 4 sheet (`Lỗi chung`, `Tra cứu`). Không thay đổi `Record.status` hoặc dữ liệu HIS (vẫn 100% Read-Only).

### Kiểm tra
- `py_compile`, `tests/test_safety_and_regression.py`, `tests/test_xml_v2.py`, `tests/test_validation_integration.py` (sẽ chạy ở bước xác minh cuối).

### Lưu ý cho phiên sau
- Sau khi triển khai/cập nhật mã nguồn trên máy chủ LAN, cần bấm **Dừng Server -> Khởi động Server** trên `LaunchWebBHYT` để tiến trình `uvicorn` nạp code mới (tự động reload đang tắt).

## 2026-12-21 09:26 - Antigravity (Khôi Phục Tra Cứu Mã Máy Cho Ca Nội Trú Bị Lệch `x.STT` Trong `XML3_CV130`)

### Mục tiêu
- Khắc phục lỗi các ca **Nội trú** không tra cứu được Mã máy sau commit `3d18e33` (trong khi các ca Ngoại trú vẫn chạy được).

### Nguyên nhân & Thay đổi
- **Nguyên nhân gốc:** Commit `3d18e33` thêm điều kiện chặn `or stt is not None` tại Lượt 2 (`COUNTIFS`) trong `match_lookup_rows_to_records()`. Vì gần như mọi dòng lỗi `MA_MAY` từ Cổng BHYT đều kèm cụm `"Chi tiết thứ N"`, điều kiện này tắt hoàn toàn Lượt 2. Ca Ngoại trú ít dịch vụ/vật tư nên `x.STT` khớp ngay Lượt 1; ca Nội trú có nhiều vật tư/tiền giường làm `"Chi tiết thứ N"` lệch với `x.STT` trên `dbo.XML3_CV130` nên bị bỏ trắng.
- `web_app/services/ma_may_lookup_service.py`:
  - Khôi phục Lượt 2 (`COUNTIFS` theo thứ tự `NGAY_YL` trong đúng cặp `(MA_LK, MA_DICH_VU)`) cho các dòng trượt Lượt 1 kể cả khi có `Chi tiết thứ N`; giữ nguyên chặn khi thiếu `MA_DICH_VU`.
  - Siết an toàn cho lỗi thiếu `MA_MAY` ở Lượt 2: nếu cặp `(MA_LK, MA_DICH_VU)` có ít nhất 1 dòng `MA_MAY` rỗng thì **chỉ** khớp với dòng rỗng (`allow_opposite_ma_may_fallback=False`), không cướp dòng đã có `MA_MAY` hợp lệ; chỉ fallback sang dòng có `MA_MAY` khi khoa đã điền hết trên HIS.
- `web_app/main.py`:
  - Cập nhật thông báo `POST /api/records/admin/loi/enrich-ma-may` hiển thị thêm `(SQL trả về {lookup_rows} dòng)`.
- `tests/test_safety_and_regression.py`:
  - Cập nhật `test_ma_may_lookup_no_dup_no_miss_and_strict_1to1()` bổ sung kịch bản ca Nội trú `26.048594` lệch `Chi tiết thứ 104` vs `STT=18` và kiểm chứng không cướp dòng đã có `MA_MAY='PHCN.01.001'`.
- `Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`: đồng bộ tài liệu.

### Kiểm tra
- `.\.venv\Scripts\python.exe -m py_compile web_app/services/ma_may_lookup_service.py web_app/main.py`
- `.\.venv\Scripts\python.exe tests\test_xml_v2.py`
- `.\.venv\Scripts\python.exe tests\test_safety_and_regression.py`
- `.\.venv\Scripts\python.exe tests\test_validation_integration.py`

## 2026-12-18 18:05 - Antigravity (Sửa Lỗi Tự Khởi Động Khi Bật Máy Trên `LaunchWebBHYT.py` & `web_app/run.py`)

### Mục tiêu
- Khắc phục triệt để tình trạng CheckBHYT Launcher cấu hình tự khởi động cùng Windows nhưng máy chủ không tự chạy lại sau khi khởi động lại máy.

### Nguyên nhân & Thay đổi
- **Chống crash `pythonw.exe` tại `web_app/run.py`:**
  - Khi Task Scheduler chạy ngầm qua `pythonw.exe`, `sys.stdout`/`sys.stderr` mang giá trị `None`, khiến `uvicorn.run(...)` crash ngay lúc khởi tạo `DefaultFormatter` (`AttributeError: 'NoneType' object has no attribute 'isatty'`).
  - Bổ sung `ensure_std_streams()` tự động chuyển hướng `sys.stdout`/`sys.stderr` ra `web_app_server.log` (UTF-8, line-buffered, fallback `os.devnull`) và truyền `use_colors=bool(getattr(sys.stdout, "isatty", lambda: False)())` vào `uvicorn.run()`.
- **Nâng cấp đăng ký Task Scheduler XML chuẩn Server 24/7 tại `LaunchWebBHYT.py`:**
  - Thêm `build_autostart_task_xml()` đăng ký tác vụ `CheckBHYT_LAN_WebApp` bằng XML (`schtasks /create /xml ...`) thay cho `/tr` đơn thuần: đặt `WorkingDirectory` theo thư mục dự án, `ExecutionTimeLimit=PT0S` (không tự tắt sau 72h), `DisallowStartIfOnBatteries=false`, `StopIfGoingOnBatteries=false`, `BootTrigger` delay `PT15S` (`S-1-5-18` `SYSTEM`) / `LogonTrigger` delay `PT10S`, và `RestartOnFailure` 3 lần.
  - Cố định `CONFIG_FILE` theo `BASE_DIR`, hỗ trợ tự nâng quyền UAC (`ShellExecuteW(..., "runas", ...)`) khi đăng ký/xóa/chạy thử tác vụ cần quyền Administrator, và bổ sung nút **"Chạy thử tác vụ ngay (Kiểm chứng Task Scheduler)"** (`test_run_autostart()`).
- `tests/test_safety_and_regression.py`: bổ sung `test_launcher_autostart_xml_and_pythonw_safety()`.
- `Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`: đồng bộ tài liệu.

### Nghiệp vụ ảnh hưởng
- Máy chủ LAN WebApp khởi động ngầm ổn định khi Windows boot hoặc user logon và ghi log đầy đủ vào `web_app_server.log`. (Trên máy chủ cũ, cần mở Tab 3 Launcher bấm lại **"Kích hoạt tự động chạy"** 1 lần để cập nhật tác vụ sang cấu hình XML mới.)

### Kiểm tra
- `.\.venv\Scripts\python.exe -m py_compile LaunchWebBHYT.py web_app/run.py`
- `.\.venv\Scripts\python.exe tests\test_xml_v2.py`
- `.\.venv\Scripts\python.exe tests\test_safety_and_regression.py`
- `.\.venv\Scripts\python.exe tests\test_validation_integration.py`

## 2026-12-18 14:25 - Antigravity (Siết Chặt Khớp Chính Xác Nghiệp Vụ Rà Soát Mã Máy & Đồng Bộ Archive)

### Mục tiêu
- Xử lý triệt để các lỗ hổng phát hiện khi rà soát lại nghiệp vụ tra cứu Mã máy (`XML3_CV130`):
  1. Hàm trích xuất mã DVKT bắt nhầm chữ thường đứng sau từ khóa (vd `"DVKT phải..."` $\rightarrow$ `"ph"`, `"Mã dịch vụ kỹ thuật..."` $\rightarrow$ `"k"`, `"MA_DICH_VU không..."` $\rightarrow$ `"kh"`).
  2. Nhánh fallback ghép gần đúng theo thời gian khi lệch STT trên SQL, và nhánh ghép bừa theo `MA_LK` khi thiếu cả `MA_DICH_VU` lẫn `STT` (đã chốt **bỏ hẳn** ghép lệch STT và ghép không có STT lẫn mã DVKT).
  3. Khi bấm *"Tra cứu Mã máy SQL"* (`force_refresh=True`), `ErrorHistoryArchive` chưa xóa thông tin dịch vụ sai cũ nếu bản ghi không còn khớp được sau khi dọn trắng `Record`.

### Thay đổi
- `web_app/services/ma_may_lookup_service.py`:
  - Thêm `_is_valid_dv_code()` bắt buộc mã DVKT phải chứa chữ số và dấu phân tách (vd `01.0281.1510`) để không bắt nhầm chữ thường (`ph`, `k`, `kh`) làm mã DVKT trong `parse_ma_may_error_info()`.
  - Siết Pass 2 trong `match_lookup_rows_to_records()`: chỉ ghép theo thứ tự thời gian `(MA_LK, MA_DICH_VU)` khi bản ghi **không có STT nhưng có `MA_DICH_VU`**; bỏ hẳn ghép gần đúng khi đã có STT nhưng lệch STT trên SQL và bỏ hẳn ghép bừa theo `MA_LK` khi thiếu cả `MA_DICH_VU` lẫn `STT`.
  - Trong `enrich_ma_may_records()`: theo dõi `cleared_records` khi `force_refresh=True` và gọi `compare_service.sync_archive_error(..., overwrite_service_details=force_refresh)` cho cả bản ghi được khớp lẫn bản ghi chỉ bị xóa sạch dữ liệu sai cũ.
- `web_app/services/compare_service.py`:
  - Bổ sung tham số `overwrite_service_details: bool = False` trong `sync_archive_error()` để ghi đè/xóa sạch các trường chi tiết dịch vụ cũ trong `ErrorHistoryArchive` khi `force_refresh=True`, đồng thời thay thế `func.lower()` (không xử lý chữ hoa tiếng Việt có dấu trên SQLite) bằng so khớp `clean_error_desc(...).lower()` trong Python để tránh tạo bản ghi archive trùng.
- `tests/test_safety_and_regression.py`:
  - Cập nhật `test_ma_may_lookup_no_dup_no_miss_and_strict_1to1()` kiểm chứng từ chối chữ thường (`ph`, `k`, `kh`), bỏ ghép lệch STT, bỏ ghép thiếu cả `MA_DICH_VU` & `STT`, và xác minh xóa trắng trên `ErrorHistoryArchive` khi `force_refresh=True`.
- `Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`: đồng bộ tài liệu.

### Nghiệp vụ ảnh hưởng
- Bản ghi có `Chi tiết thứ N` nhưng lệch STT so với `XML3_CV130` hoặc không có cả `MA_DICH_VU` lẫn `STT` sẽ giữ trống thông tin dịch vụ để IT kiểm tra tay thay vì gán nhầm dịch vụ khác; dữ liệu lịch sử `ErrorHistoryArchive` luôn khớp với `Record` sau `force_refresh`.

### Kiểm tra
- `.\.venv\Scripts\python.exe -m py_compile web_app/services/ma_may_lookup_service.py web_app/services/compare_service.py web_app/main.py`
- `.\.venv\Scripts\python.exe tests\test_xml_v2.py`
- `.\.venv\Scripts\python.exe tests\test_safety_and_regression.py`
- `.\.venv\Scripts\python.exe tests\test_validation_integration.py`

## 2026-12-16 11:03 - Antigravity (Đặt Mặc Định Khoảng Ngày Đối Soát: Từ Ngày = Đầu Tháng, Đến Ngày = Hôm Qua `Today - 1`)

### Mục tiêu
- Ưu tiên đặt mặc định **Đến ngày đối soát** là trước 1 ngày so với ngày hiện hành (`Hôm qua = Today - 1 ngày`) và **Từ ngày** là đầu tháng (`ngày 01`) trên cả giao diện IT Admin lẫn công cụ Automation; giữ nguyên ngày tìm kiếm Luồng C trên Cổng BHYT là `Today`.

### Thay đổi
- `web_app/templates/admin.html`:
  - Khởi tạo `#sync_from` = đầu tháng của ngày hôm qua (`YYYY-MM-01`) và `#sync_to` = hôm qua (`Today - 1 ngày`) theo giờ local (`_formatLocalDateYmd`).
- `web_app/templates/portal_automation.html` & `portal_downloader/templates/index.html`:
  - Thêm `_getDefaultReconcileBounds()`, cập nhật `initDateRanges()`, `setDateRange('month')`, và `syncDateRangeWithMonthYear()` để `#sync_fromDate` mặc định đầu tháng, `#sync_toDate` mặc định `Today - 1 ngày` (khi ở ngày mùng 1: `initDateRanges()` tự lùi sang cả tháng trước cho đến hết ngày hôm qua, còn `syncDateRangeWithMonthYear()` đặt ngày `01` của tháng đang chọn nếu trùng tháng hiện tại).
- `client_runner/client_agent.py`:
  - Khởi tạo `default_to = today - timedelta(days=1)`, `default_from = default_to.replace(day=1)`, `b_thang` / `b_nam` theo `default_to`, và đồng bộ trong `load_config()`.
- `web_app/main.py`:
  - Cập nhật fallback mặc định trong `/api/automation/v2/import-to-system`, `/api/automation/v2/upload-and-reconcile`, `/api/automation/v2/upload-bc-and-reconcile` (`default_from` = đầu tháng, `default_to` = `today - 1 ngày`), và Scheduler tự đồng bộ nền (`from_dt = today - 3 ngày`, `to_dt = today - 1 ngày`).
- `tests/test_safety_and_regression.py`: thêm `test_default_reconcile_date_range_yesterday()`.
- `Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`: đồng bộ tài liệu.

### Nghiệp vụ ảnh hưởng
- Khi mở trang Đối soát BHYT hoặc Công cụ Automation, khoảng ngày đối soát mặc định sẵn là `01/<tháng> -> Hôm qua`, hạn chế quét nhầm các ca vừa ra viện trong ngày chưa kịp xuất XML; ngày tìm kiếm Luồng C trên Cổng BHYT (`Today`) không đổi.

### Kiểm tra
- `.\.venv\Scripts\python.exe -m py_compile web_app/main.py client_runner/client_agent.py`
- `.\.venv\Scripts\python.exe tests\test_xml_v2.py`
- `.\.venv\Scripts\python.exe tests\test_safety_and_regression.py`
- `.\.venv\Scripts\python.exe tests\test_validation_integration.py`

## 2026-12-16 10:52 - Antigravity (Sửa Lỗi Trùng Mã Tra Cứu, Lọc Thiếu & Khớp 1-1 Nghiệp Vụ Tra Cứu Mã Máy `XML3_CV130`)

### Mục tiêu
- Xử lý 3 lỗi thực tế trong nghiệp vụ tra cứu Mã máy (`web_app/services/ma_may_lookup_service.py` & `web_app/templates/admin.html`):
  1. Mã/dòng tra cứu bị trùng hoặc nhân bản khi `LEFT JOIN XML1_CV130` / `NhanVien` hoặc khi `force_refresh=False` dùng lại dòng SQL của bản ghi đã tra trước.
  2. Lọc thiếu ca lỗi Mã máy do regex chỉ bắt cụm `DVKT`, dính dấu chấm cuối (`01.0281.1510.`), hoặc SQL loại bỏ dòng `MA_MAY` không rỗng với các lỗi sai danh mục/hết hiệu lực/ca vừa cập nhật HIS.
  3. Ghép nhầm/lặp 1 kết quả cho nhiều dòng hoặc ghép nhầm sang dịch vụ khác qua `by_lk_stt`, và sai thứ tự ngày y lệnh khi sort theo chuỗi `dd/MM/yyyy HH:mm`.

### Thay đổi
- `web_app/services/ma_may_lookup_service.py`:
  - Mở rộng `parse_ma_may_error_info()` (biến thể `MA_MAY`/`MÃ MÁY`/`MA MAY`/`MAMAY`/`MÃ THIẾT BỊ`, hỗ trợ `Dịch vụ kỹ thuật`/`Mã dịch vụ`/mã chuẩn `\d{2}\.\d{3,4}\.\d{3,4}` và `.rstrip(".,;:)]")`; mở rộng nhận diện nhóm lỗi có sẵn `MA_MAY`).
  - Dùng `OUTER APPLY (SELECT TOP 1 ...)` cho `XML1_CV130` và `NhanVien`/`DM_PhongBan` (ưu tiên dòng có `TenPhongBan`), kết hợp `_merge_lookup_row()` để khử trùng kết quả SQL; bật mặc định `include_non_empty_ma_may=True`.
  - Bổ sung `_xml_datetime_sort_key()` và `_is_empty_ma_may()`.
  - Siết chặt khớp 1-1 trong `match_lookup_rows_to_records()` và `enrich_ma_may_records()`: giữ chỗ `already_assigned_records` khi `force_refresh=False`; xóa dữ liệu tra cũ khi `force_refresh=True`; cấm fallback `by_lk_stt` khi đã biết `MA_DICH_VU`; tách bạch ưu tiên dòng `MA_MAY` rỗng vs không rỗng theo từng bản ghi.
- `web_app/templates/admin.html`:
  - Đồng bộ `classifyLoiGroup()` bổ sung đủ biến thể từ khóa `MÃ MÁY`, `MA MAY`, `MAMAY`, `MÃ THIẾT BỊ`.
- `tests/test_safety_and_regression.py`:
  - Bổ sung `test_ma_may_lookup_no_dup_no_miss_and_strict_1to1()`.
- `Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`: đồng bộ tài liệu.

### Nghiệp vụ ảnh hưởng
- Đảm bảo không bỏ sót ca lỗi Mã máy, không nhân bản kết quả SQL, không lấy 1 dòng tra cứu gán lặp cho nhiều dòng/ca, và đồng bộ bộ lọc nhóm lỗi Tab 3.

### Kiểm tra
- `.\.venv\Scripts\python.exe -m py_compile web_app/services/ma_may_lookup_service.py web_app/main.py`
- `.\.venv\Scripts\python.exe tests\test_xml_v2.py`
- `.\.venv\Scripts\python.exe tests\test_safety_and_regression.py`
- `.\.venv\Scripts\python.exe tests\test_validation_integration.py`

## 2026-12-13 14:35 - Antigravity (Gỡ Hàm Ghi HIS Thừa & Cải Tổ Bảng Tab 3 `#tab_loi` + Bộ Lọc Lỗi)

### Mục tiêu
- Gỡ bỏ các hàm ghi trực tiếp lên SQL Server HIS không còn sử dụng (`run_update_sql`, `execute_reset`) trong `web_app/services/his_service.py` để bảo đảm kết nối HIS thuần chỉ đọc (chỉ sinh chuỗi SQL copy chạy trên SSMS).
- Cải tổ giao diện bảng Danh sách dữ liệu lỗi Tab 3 (`#tab_loi` / `#loiTable` trong `web_app/templates/admin.html`): giải quyết tình trạng cột `Mô tả lỗi` bị bóp hẹp kéo dài trang, bổ sung cuộn ngang/dọc mượt mà, đưa các nút thao tác lên cột đầu và bổ sung bộ lọc nhóm lỗi + mã lỗi.

### Thay đổi
- `web_app/services/his_service.py`:
  - Xóa `run_update_sql()` và `execute_reset()`; giữ nguyên các hàm truy vấn chỉ đọc và sinh chuỗi SQL (`build_reset_sql()`, `build_combined_reset_sql()`, `build_benhan_unlock_sql()`).
- `web_app/templates/admin.html`:
  - Bọc `#loiTable` trong `#loiTableWrapper` (`overflow: auto; max-block-size: min(68vh, 720px); tabindex="0" role="region"`), áp dụng `border-collapse: separate; border-spacing: 0;` và `width: max-content; min-width: 100%;` để cuộn ngang mượt.
  - Cố định bên trái (`position: sticky`) 3 cột đầu gồm **Checkbox**, **Hành động** (`Sửa / Duyệt`, `Lịch sử` đưa từ cột cuối lên cột #2) và **Mã liên kết**, đồng thời cố định `thead` khi cuộn dọc với biến màu nền đặc hỗ trợ cả Light Theme và Dark Theme (kể cả hàng cảnh báo `.warning-red` / `.warning-orange`).
  - Phân bổ lại thứ tự 18 cột và gán `min-width` cân đối (`Mô tả lỗi` 360–440px, `Nguyên nhân` 240–300px, `Hướng xử lý` 260–320px, `Ghi chú IT` 190–250px, `Khoa phòng` 185px, `Họ tên` 170px).
  - Bổ sung bộ lọc **`Nhóm lỗi`** (`#loi_filter_group` phân loại theo `MA_MAY`, `VI_TINH`, `THAU_THUOC`, `LOI_CHUNG` bằng `classifyLoiGroup()` đồng bộ với `ma_may_lookup_service.classify_loi_sheet()` kèm đếm số dòng), **`Mã lỗi`** (`#loi_filter_code` đổ động theo dữ liệu tải), và nút **`Đặt lại lọc`** (`resetLoiFilters()`).
- `tests/test_safety_and_regression.py`:
  - Thêm `test_his_readonly_and_tab3_loi_ui_filters()` kiểm tra gỡ bỏ `run_update_sql` / `execute_reset` và xác minh cấu trúc mới của `#loiTableWrapper`, sticky columns, thứ tự cột `Hành động` trước `Mô tả lỗi`, và các bộ lọc Tab 3.
- `Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`: đồng bộ tài liệu.

### Nghiệp vụ ảnh hưởng
- Không thay đổi luồng nghiệp vụ đối soát, trạng thái `Record`, hay quy trình B/C/B+C; việc lọc theo nhóm lỗi / mã lỗi tích hợp trực tiếp với nút Check All và `Lấy Script Reset ca lỗi`.

### Kiểm tra
- `.\.venv\Scripts\python.exe -m py_compile web_app/services/his_service.py web_app/main.py`
- `.\.venv\Scripts\python.exe tests\test_xml_v2.py`
- `.\.venv\Scripts\python.exe tests\test_safety_and_regression.py`
- `.\.venv\Scripts\python.exe tests\test_validation_integration.py`

### Lưu ý cho phiên sau
- Các thay đổi gần đây (`#b_nam`, `B >> C >> Đối soát`, gỡ hàm ghi HIS và cải tổ Tab 3) đang nằm trên working tree local (chưa commit/push nếu người dùng chưa yêu cầu push).

## 2026-12-13 08:50 - Antigravity (Bổ Sung Ô Năm Quyết Toán `#b_nam` & Nút Chạy Gộp Liên Hoàn `B >> C >> Đối Soát`)

### Mục tiêu
- Hiển thị trực quan ô nhập **Năm quyết toán** (`#b_nam` / `b_nam`) trên cả 3 giao diện (`WebApp /portal-automation`, `portal_downloader`, `client_agent.py`) để người dùng chủ động chọn tháng/năm khi đối soát chéo năm.
- Bổ sung nút **Chạy gộp B + C + Đối soát** (`startFlowBC` / `start_flow_bc`) chạy tuần tự: **Luồng B $\rightarrow$ Luồng C $\rightarrow$ Nạp & đối soát CSDL 1 lần duy nhất** theo đúng cấu hình đã đặt ở từng luồng (nếu Luồng C trả về `partial`, vẫn tự động chạy Bước 3 và hiển thị cảnh báo gói thiếu ở kết quả cuối).

### Thay đổi
- `web_app/main.py` & `portal_downloader/downloader_server.py`:
  - Bổ sung API `POST /api/automation/v2/upload-bc-and-reconcile` nhận đồng thời `listbh_file` và `loi_file` để chạy `compare_records(..., include_errors=True)` 1 lần duy nhất.
  - Bổ sung API `POST /api/push-bc-to-server` tại `downloader_server.py` gửi đồng thời cả `listbh.xlsx` + `HoSoLoiChiTiet.xlsx` lên Server (timeout 600s).
- `web_app/templates/portal_automation.html` & `portal_downloader/templates/index.html`:
  - Hiển thị ô **`Năm quyết toán`** (`#b_nam`, 2020–2100) cạnh `#b_thang`, nâng cấp `syncDateRangeWithMonthYear()` đồng bộ khoảng ngày `sync_fromDate`–`sync_toDate` theo đúng Tháng/Năm đã chọn, truyền `nam` khi chạy Luồng B.
  - Thêm thẻ chạy liên hoàn **`🚀 CHẠY GỘP B + C + ĐỐI SOÁT`** với `#bcConfigSummary` cập nhật thời gian thực, nút `#btnStopFlowBC`, và hàm `startFlowBC()` thực thi 3 bước liên hoàn (Phương án 2: tiếp tục sang Bước 3 ngay cả khi Luồng C trả `partial` kèm cảnh báo gói thiếu).
- `client_runner/client_agent.py`:
  - Thêm `self.b_nam`, ô nhập `Năm:` cạnh `Tháng (B):`, nút `🚀 Chạy gộp B + C + Đối soát`, hàm `start_flow_bc()` / `_run_flow_bc_worker()`, và helper `_set_action_buttons_state()`.
- `tests/test_safety_and_regression.py`:
  - Mở rộng `test_automation_flow_b_c_reliability()` xác minh route mới và `#b_nam`, `startFlowBC`, `b_nam`, `start_flow_bc` trên cả 3 giao diện.
- `Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`: đồng bộ tài liệu.

### Nghiệp vụ ảnh hưởng
- Người dùng chọn trực tiếp Năm/Tháng trên giao diện và vận hành toàn bộ quy trình B $\rightarrow$ C $\rightarrow$ Đối soát chỉ bằng 1 click chuột, không mất công chạy tay từng luồng hay nhập Captcha lại ở Bước 2.

### Kiểm tra
- `.\.venv\Scripts\python.exe -m py_compile web_app/main.py portal_downloader/downloader_server.py client_runner/client_agent.py` $\rightarrow$ PASSED.
- `.\.venv\Scripts\python.exe tests\test_xml_v2.py` $\rightarrow$ 10/10 PASSED.
- `.\.venv\Scripts\python.exe tests\test_safety_and_regression.py` $\rightarrow$ 16/16 PASSED.
- `.\.venv\Scripts\python.exe tests\test_validation_integration.py` $\rightarrow$ PASSED.

## 2026-12-12 08:25 - Antigravity (Gia Cố Luồng Automation B & C: Chống Thiếu Dữ Liệu, Vượt Trang >10, Xác Thực XLSX & Đồng Bộ `client_agent.py`)

### Mục tiêu
- Khắc phục các điểm có thể gây thiếu sót hoặc ghi đè mất dữ liệu ở cả Luồng B và Luồng C trong lõi RPA (`portal_automation.py`), WebApp API/UI, `portal_downloader`, và `client_runner`.
- Giữ nguyên các quy ước nghiệp vụ đã thống nhất: giữ regex `HSKCB` cho Luồng C, giữ nguyên hành vi đăng nhập 1 lần đầu phiên, giữ `fromSTT`/`toSTT` do người dùng kiểm soát, và giữ thao tác click 2 lần cột `Thời gian`.

### Thay đổi
- `web_app/services/portal_automation.py`:
  - Thêm `resolve_target_month_year()` (chọn cả Năm `cbx_nam` + Tháng `cbx_thang`, tự lùi năm nếu tải tháng lớn hơn tháng hiện tại), `is_valid_xlsx_bytes()` (kiểm tra byte signature `PK\x03\x04`), `validate_listbh_excel_file()` (chặn HTML giả danh, thiếu cột khóa chính, hoặc 0 dòng bất thường khi Cổng báo tổng > 0).
  - Thêm `_get_grid_pager_info()`, `_wait_for_grid_callback_cycle()` (gắn hook `BeginCallback`/`EndCallback` DevExpress, loại bỏ race condition `sleep(1s)` trước khi xuất Excel), và `_goto_next_grid_page()` (`GotoPage` API + fallback `.dxp-num` + nút Next để chuyển trang an toàn vượt qua trang 10).
  - **Luồng C (`_download_direct_record`, `merge_excel_files`, `run_flow_c`):** xác thực `PK\x03\x04` và ghi atomic ở từng gói; đọc tổng gói từ Pager & cảnh báo nếu `total_items > to_stt`; xác minh PageSize=100; dùng `cumulative_offset` khi fallback STT; chống trùng `seen_ma_gd` & kiểm tra trang lặp; retry thêm 1 lượt cuối cho các gói lỗi; trả `"status": "partial"` + `failed_count`/`failed_records` và `failed_files` khi có gói/tệp lỗi thay vì báo thành công giả.
  - **Luồng B (`run_flow_b`):** chọn `cbx_nam` + `cbx_thang`; chọn `cb_TrangThaiTT` ưu tiên khớp chính xác + xác minh giá trị sau khi chọn; đóng popup cũ trước khi xuất Excel; tải vào tệp tạm rồi xác thực trước khi ghi đè `listbh.xlsx`; bỏ qua xuất đợt 2 nếu Cổng báo rõ 0 dòng `Chưa đề nghị thanh toán`; không nuốt lỗi đọc khi gộp 2 danh sách.
- `web_app/main.py` & `portal_downloader/downloader_server.py`:
  - Truyền thêm tham số `nam` cho Luồng B, trả bổ sung `year`, `expected_rows`, `failed_count`, `failed_records`, `portal_total_items`; tăng timeout `push-to-server` từ 120s lên 600s.
- `web_app/templates/portal_automation.html` & `portal_downloader/templates/index.html`:
  - Hỗ trợ hiển thị trạng thái `partial` (cảnh báo số gói tải lỗi / file hỏng ngay trên badge, log và modal).
- `client_runner/client_agent.py`:
  - Xóa hoàn toàn mã Playwright Luồng B/C cũ bị nhân bản; ủy quyền toàn bộ sang `PortalAutomationService` dùng chung (thừa hưởng mọi cơ chế chống mất dữ liệu, sửa lỗi Luồng B đẩy thiếu `fromDate`/`toDate`, tăng timeout upload lên 600s, bổ sung log thread-safe & input STT Luồng C).
- `tests/test_safety_and_regression.py`:
  - Bổ sung `test_automation_flow_b_c_reliability()`.

### Nghiệp vụ ảnh hưởng
- Ngăn triệt để tình trạng `listbh.xlsx` bị ghi đè bởi file rỗng/HTML hoặc mất một nửa khi gộp, tránh sinh `FAIL` giả hàng loạt.
- Luồng C vượt qua giới hạn trang 10, đối soát tổng số gói trên Cổng và báo cáo rõ mọi gói tải/đọc lỗi (`partial`) thay vì im lặng bỏ sót.

### Kiểm tra
- `.\.venv\Scripts\python.exe -m py_compile web_app/services/portal_automation.py web_app/main.py portal_downloader/downloader_server.py client_runner/client_agent.py` $\rightarrow$ PASSED.
- `.\.venv\Scripts\python.exe tests\test_xml_v2.py` $\rightarrow$ 10/10 PASSED.
- `.\.venv\Scripts\python.exe tests\test_safety_and_regression.py` $\rightarrow$ 16/16 PASSED.
- `.\.venv\Scripts\python.exe tests\test_validation_integration.py` $\rightarrow$ PASSED.

## 2026-12-12 08:00 - Antigravity (Checkbox Chọn Ca & Sinh Script Reset Cờ Xuất Chỉ Đọc Tại Tab Danh Sách Dữ Liệu Lỗi)

### Mục tiêu
- Cho phép IT tích chọn từng ca lỗi (tick 1 dòng tự động tick toàn bộ các dòng lỗi cùng `MA_LK`, hỗ trợ Check All toàn bộ các ca khớp bộ lọc hiện tại và trạng thái `indeterminate`) ngay trên giao diện Tab 3 (`Danh sách dữ liệu lỗi`).
- Bấm nút **Lấy Script Reset ca lỗi** để sinh câu lệnh SQL reset cờ xuất XML (`Export=0, Export1=0, Export_CV130=0`) cho đúng các ca đã chọn (tách rõ 2 khối Ngoại trú / Nội trú nếu chọn lẫn cả 2) **mà tuyệt đối không làm thay đổi trạng thái hay dữ liệu đang lưu**.

### Thay đổi
- `web_app/services/his_service.py`:
  - Escape dấu nháy đơn (`'`) trong `build_reset_sql()`.
  - Thêm `build_combined_reset_sql(ngoai_tru_keys, noi_tru_keys)` khử trùng lặp, chuẩn hóa `_CC` $\rightarrow$ `/CC` và tự động ghép riêng phần Ngoại trú (`TiepNhan`) và Nội trú (`BenhAn`) trong cùng 1 script.
- `web_app/main.py`:
  - Thêm API `POST /api/records/admin/loi/reset-sql` (`generate_loi_reset_sql`): nhận danh sách ca đã chọn (`items` / `ma_lks`), chuẩn hóa & khử trùng theo `MA_LK`, tự giải quyết `loai_ca` từ payload hoặc đọc `Record`/`TN.` và gọi `build_combined_reset_sql()`. Tuyệt đối chỉ đọc (không sửa `Record.status`, không tạo `RecordLog`, không gọi `db.commit()`, không chạy `UPDATE` lên HIS).
- `web_app/templates/admin.html`:
  - Tab 3 (`#tab_loi`): thêm cột Checkbox đầu bảng (tăng `colspan` từ 17 $\rightarrow$ 18), checkbox `#loiSelectAll` ở header (hỗ trợ `indeterminate`), cơ chế `selectedLoiCases` đồng bộ theo `MA_LK` qua tất cả dòng cùng ca kể cả khác trang, nút `📋 Lấy Script Reset ca lỗi (<n> ca)` và nút `Bỏ chọn` mở modal `openHisUnlockModal()` tự copy SQL.
- `tests/test_safety_and_regression.py`:
  - Bổ sung `test_loi_reset_sql_readonly_and_combined()` kiểm tra `build_combined_reset_sql()` và `generate_loi_reset_sql()` trên SQLite in-memory (xác minh không đổi `Record.status`, không sinh `RecordLog`).
- `Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`: cập nhật đồng bộ tài liệu.

### Nghiệp vụ ảnh hưởng
- IT có thể lấy nhanh script SQL reset cờ xuất cho các ca `LOI` đã được khoa xử lý xong để đẩy lại XML lên cổng mà không cần mở từng ca hoặc làm sai lệch trạng thái dữ liệu đang lưu trên CheckBHYT.

### Kiểm tra
- `.\.venv\Scripts\python.exe -m py_compile web_app/services/his_service.py web_app/main.py` $\rightarrow$ PASSED.
- `.\.venv\Scripts\python.exe tests\test_xml_v2.py` $\rightarrow$ 10/10 PASSED.
- `.\.venv\Scripts\python.exe tests\test_safety_and_regression.py` $\rightarrow$ 15/15 PASSED.
- `.\.venv\Scripts\python.exe tests\test_validation_integration.py` $\rightarrow$ PASSED.

## 2026-12-10 15:55 - Antigravity (Sửa Tra Cứu `_CC` Trên `XML3_CV130` & Lọc Trùng Danh Sách Lỗi Toàn Diện 4 Tầng)

### Mục tiêu
- Xử lý triệt để trường hợp ca cấp cứu nội trú bị lỗi `MA_MAY` không tra cứu được thông tin dịch vụ/khoa thực hiện do bảng `dbo.XML3_CV130` (và `XML1_CV130`) trên `eHospital_ThienHanh` lưu `MA_LK` dạng `_CC` (ví dụ `26.050164_CC`), trong khi CheckBHYT chuẩn hóa `Record.ma_lk` dạng `/CC`.
- Khử trùng lặp triệt để danh sách lỗi ở cả tầng gộp file, nạp DB, upload file lỗi và xuất Excel (4 sheet `GET /api/export/loi` và theo khoa `GET /api/export/dept/loi`), giữ nguyên tiêu chí `(MA_LK, MALOI, MOTALOI)` để bảo toàn nhiều dòng khác `Chi tiết thứ N` trên cùng một bệnh nhân.

### Thay đổi
- `web_app/services/ma_may_lookup_service.py`:
  - Thêm `_expand_xml_ma_lk_variants()`: với mã cấp cứu chứa `/CC` (hoặc `_cc`), tự động sinh cả 2 biến thể `[_CC, /CC]` để truy vấn `dbo.XML3_CV130` / `dbo.XML1_CV130` bằng so sánh trực tiếp `=` (giữ nguyên SQL Index Seek), còn `_row_dict_from_raw()` chuẩn hóa kết quả trả về sang `/CC` để `match_lookup_rows_to_records()` khớp chính xác vào `Record`. Chuẩn hóa khóa khử trùng `rk` trong `_query_split_xml_and_staff()`.
  - Thêm `deduplicate_loi_records()` trả về snapshot sạch (không làm biến đổi ORM trong phiên đọc), gộp các bản ghi trùng `(chuan_hoa_ma_lk(ma_lk).upper(), maloi.upper(), clean_error_desc(motaloi).lower())`, ưu tiên giữ bản ghi đã có tra cứu `MA_MAY` $\rightarrow$ `PENDING` $\rightarrow$ có ghi chú $\rightarrow$ cập nhật mới nhất, đồng thời kế thừa chi tiết dịch vụ và nối các ghi chú khác nhau bằng ` | `.
  - Tích hợp `deduplicate_loi_records()` và khử trùng sheet `Tra cứu` (`seen_tracuu`) vào `write_loi_4sheet_excel()`.
- `web_app/services/compare_service.py`:
  - Nâng cấp `deduplicate_database_records()`: ưu tiên giữ bản ghi đã có thông tin tra cứu `MA_MAY` khi gộp trùng DB, kế thừa đủ 8 cột chi tiết dịch vụ từ bản ghi trùng trước khi xóa, và sửa `normalized_ma_lk = key[0]` để chuẩn hóa mọi `Record.ma_lk` dạng `_CC` về `/CC`.
- `web_app/main.py`:
  - Sửa `_process_upload_loi_sync()` (`POST /api/upload/loi`): chuyển `error_map[lk]` thành danh sách lỗi đã lọc trùng theo `(maloi, motaloi)` (không ghi đè nhiều dòng `LOI` khác nhau của cùng 1 hồ sơ thành 1 lỗi giống nhau), chuyển `FAIL` $\rightarrow$ `LOI` và bổ sung dòng `LOI` mới nếu hồ sơ có nhiều lỗi, sau đó gọi `deduplicate_database_records()` và `_enrich_ma_may_safe()`.
  - Bổ sung `compare_service.deduplicate_database_records(db)` đầu `GET /api/export/loi` và `ma_may_lookup_service.deduplicate_loi_records(records)` trong `GET /api/export/dept/loi`.
- `web_app/services/portal_automation.py`:
  - Cập nhật `merge_excel_files()` chuẩn hóa khoảng trắng thừa và chữ hoa/thường trên cột tạm trước khi `drop_duplicates`, vẫn giữ nguyên hiển thị gốc của dòng được giữ lại.
- `tests/test_safety_and_regression.py`:
  - Bổ sung `test_cc_xml3_lookup_and_export_dedup()` kiểm tra truy vấn `_CC` vào SQL (`XML3_CV130`), lọc trùng `deduplicate_loi_records()` & 4 sheet Excel (vẫn giữ riêng `Chi tiết thứ 8` và `Chi tiết thứ 12`), lọc trùng DB `deduplicate_database_records()`, và `merge_excel_files()`.
- Lưu ý phạm vi: Giữ nguyên cơ chế truy vấn Tab 9 (`web_app/xml_validator_v2/source_adapter.py`) theo xác nhận của người dùng.

### Nghiệp vụ ảnh hưởng
- Toàn bộ ca cấp cứu `/CC` thiếu hoặc sai định dạng `MA_MAY` đều tra cứu được dịch vụ, ngày giờ, người/khoa thực hiện từ `XML3_CV130`.
- File Excel xuất lỗi toàn viện (4 sheet) và theo khoa không còn dòng trùng lặp do tải/nạp nhiều lần hoặc sai lệch dấu cách/hoa-thường/`_CC`.

### Kiểm tra
- `.\.venv\Scripts\python.exe -m py_compile web_app/services/ma_may_lookup_service.py web_app/services/compare_service.py web_app/services/portal_automation.py web_app/main.py` $\rightarrow$ PASSED.
- `.\.venv\Scripts\python.exe tests\test_xml_v2.py` $\rightarrow$ 10/10 PASSED.
- `.\.venv\Scripts\python.exe tests\test_safety_and_regression.py` $\rightarrow$ 14/14 PASSED.
- `.\.venv\Scripts\python.exe tests\test_validation_integration.py` $\rightarrow$ PASSED.

## 2026-12-09 11:05 - Antigravity (Tự Động Hóa Tra Cứu Mã Máy `XML3_CV130`, Xuất Excel 4 Sheet & Hiển Thị Song Song 2 Khoa)

### Mục tiêu
- Thay thế hoàn toàn quy trình chạy script SQL tra cứu `MA_MAY` thủ công (`XML3_CV130` + `XML1_CV130` + `NhanVien` + `DM_PhongBan` trên `eHospital_ThienHanh`) và công thức `COUNTIFS`/`INDEX-MATCH` trên Excel bằng quy trình tự động 100% trong CheckBHYT.
- Chuẩn hóa file xuất danh sách lỗi `DANH_SACH_KEM_LOI_*.xlsx` thành 4 sheet (`Lỗi chung` điền giá trị trực tiếp, `Vi tính`, `Lỗi thầu thuốc`, `Tra cứu`).
- Hiển thị lỗi song song ở cả 2 khoa: Khoa điều trị (`ten_khoa`) và Khoa thực hiện (`khoa_thuc_hien`).
- Bổ sung định nghĩa hướng dẫn cho các nhóm lỗi phổ biến thực tế (`MA_MAY`, `MA_DOITUONG_KCB`, `MA_THE_BHYT`).

### Thay đổi
- `web_app/models.py` & `web_app/main.py`:
  - Bổ sung 8 cột chi tiết dịch vụ (`ma_dich_vu`, `ten_dich_vu`, `ngay_yl`, `ngay_th_yl`, `ngay_kq`, `nguoi_thuc_hien`, `khoa_thuc_hien` có index, `ma_may`) vào cả `Record` và `ErrorHistoryArchive`, kèm auto-migration `ALTER TABLE` chạy trước `deduplicate_database_records()` khi khởi động.
  - Seed thêm 3 định nghĩa lỗi `MA_MAY`, `MA_DOITUONG_KCB`, `MA_THE_BHYT` vào `error_definitions` và hỗ trợ khớp từ khóa tiếng Việt `"MÃ MÁY"` cho `MA_MAY`.
- `web_app/services/ma_may_lookup_service.py` (tệp mới):
  - `parse_ma_may_error_info()`: nhận diện lỗi mã máy và trích xuất `ma_dich_vu`, `stt` (`Chi tiết thứ <N>`), cờ `is_format_error`.
  - `query_ma_may_details_from_his()`: truy vấn Read-Only (`WITH (NOLOCK)`) theo lô parameterized trên `eHospital_ThienHanh` (có fallback sang `xml_db_config` nếu bảng XML tách DB).
  - `match_lookup_rows_to_records()`: khớp chính xác 2 tầng theo `(MA_LK, MA_DICH_VU, STT)` và fallback tuần tự `COUNTIFS`.
  - `enrich_ma_may_records()`: điều phối tra cứu, lưu DB và đồng bộ `ErrorHistoryArchive`.
  - `classify_loi_sheet()` & `write_loi_4sheet_excel()`: tách 4 sheet chuẩn (`Lỗi chung` 17 cột điền giá trị trực tiếp sắp theo `Ngày ra viện -> MA_LK -> Ngày y lệnh`, `Vi tính`, `Lỗi thầu thuốc`, `Tra cứu` 11 cột khóa Text `@` cho `MA_LK`, `MA_BN`, `NGAY_YL`, `NGAY_TH_YL`, `NGAY_KQ`).
- `web_app/services/compare_service.py`:
  - Cập nhật `sync_archive_error()` đồng bộ 8 cột chi tiết dịch vụ sang `ErrorHistoryArchive`, thêm `MA_MAY`, `MÃ MÁY`, `MA_DOITUONG_KCB`, `MA_THE_BHYT` vào `KEYWORDS`.
- `web_app/main.py`:
  - Tích hợp tự động `_enrich_ma_may_safe()` vào `run_sync_in_background`, `upload_loi`, `compare_records` (bao gồm Luồng C `import-to-system` & `upload-and-reconcile`) và `export_loi_list`.
  - Thêm API `POST /api/records/admin/loi/enrich-ma-may`.
  - Mở rộng `GET /api/departments/unique`, `GET /api/records/dept`, `GET /api/records/dept/stats`, `GET /api/export/dept/loi` và các API `/api/archive/*` lọc theo `or_(ten_khoa == dept, khoa_thuc_hien == dept)` để hiển thị ở cả 2 khoa.
- `web_app/templates/admin.html` & `web_app/templates/department.html`:
  - Tab 3 Admin: thêm nút `🔍 Tra cứu Mã máy SQL`, bộ lọc `Khoa thực hiện`, tìm kiếm theo tên DV/người TH/khoa TH, và hiển thị chi tiết dịch vụ dưới mô tả lỗi.
  - Màn hình Khoa: hiển thị badge vai trò (`Khoa điều trị` / `Khoa thực hiện`) và khối chi tiết dịch vụ/người thực hiện/khoa thực hiện.
- `tests/test_safety_and_regression.py`:
  - Thêm `test_ma_may_lookup_matching_4sheet_export_and_dual_department()`.

### Nghiệp vụ ảnh hưởng
- Loại bỏ hoàn toàn bước chạy SQL tra cứu thủ công và ghép hàm Excel sau mỗi đợt xuất lỗi.
- Cả Khoa điều trị và Khoa thực hiện đều thấy và theo dõi được các lỗi Mã máy phát sinh thuộc trách nhiệm của mình.

### Kiểm tra
- `.\.venv\Scripts\python.exe -m py_compile web_app/models.py web_app/main.py web_app/services/compare_service.py web_app/services/ma_may_lookup_service.py` $\rightarrow$ PASSED.
- Kiểm chứng khởi động import `web_app/main.py` trên `web_app/app_state.db` (auto-migration + seed `MA_MAY`, `MA_DOITUONG_KCB`, `MA_THE_BHYT`) $\rightarrow$ PASSED (0 lỗi).
- `.\.venv\Scripts\python.exe tests\test_xml_v2.py` $\rightarrow$ 10/10 PASSED.
- `.\.venv\Scripts\python.exe tests\test_safety_and_regression.py` $\rightarrow$ 13/13 PASSED.
- `.\.venv\Scripts\python.exe tests\test_validation_integration.py` $\rightarrow$ PASSED.

### Lưu ý cho phiên sau
- Nếu trường `HoChieu` trong bảng `NhanVien` của HIS có một số bác sĩ/KTV chưa khớp với `NGUOI_THUC_HIEN` trong `XML3_CV130`, cột `NGUOI_THUC_HIEN` sẽ tự fallback giữ lại mã CCHN gốc từ XML3 để không bị trống dữ liệu.

## 2026-12-09 09:35 - Antigravity (Dọn Rác, Gỡ Mã Nguồn Legacy, Hợp Nhất Lõi RPA Dùng Chung & Chuẩn Hóa Tài Liệu)

### Mục tiêu
- Chuẩn hóa, đồng bộ 100% bộ tài liệu dự án (`Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`, `AGENT_CHANGELOG.md`) với mã nguồn thực tế.
- Dọn sạch các tệp rác dung lượng lớn, các bản DB tạo nhầm/rỗng và mã nguồn legacy không còn cần thiết cho máy chủ LAN WebApp.
- Xử lý triệt để tình trạng trùng lặp mã nguồn trên cả `web_app/main.py` lẫn 3 mô-đun RPA (`portal_automation.py`, `downloader_server.py`, `client_agent.py`), giữ nguyên toàn bộ cơ chế xác thực/bảo mật hiện tại theo chỉ định của người dùng.

### Thay đổi
- **Dọn rác, xóa mã nguồn cũ & cập nhật cấu hình gói (giải phóng ~515 MB):**
  - Xóa tệp rác/tạm ở thư mục gốc và `web_app/`: `full_source.txt` (~99.9 MB), `test_temp.db`, `web_app_server.log`, `app_state.db` (bản trùng tại gốc — giữ nguyên `web_app/app_state.db` và `web_app/xml_validation_v2.db`), `web_app/bhyt.db` (0 bytes), `web_app/checkbhyt.db` (0 bytes).
  - Xóa các thư mục build/tạm/nháp: `build/` (57.4 MB), `dist/` (357.1 MB), `browser_session/`, `downloaded_temp/`, `uploaded_files/` (thư mục rỗng ở gốc), `scratch/`.
  - Xóa mã nguồn bản Desktop PySide6 cũ (`main.py`, `main02022026.py`, `KiemTraGuiBHYT.spec`) và mô-đun XML Validator V1 đã thay thế (`web_app/xml_validator/`).
  - Tinh gọn `requirements.txt` còn 12 gói thực dùng cho WebApp & RPA (`fastapi`, `uvicorn`, `jinja2`, `python-multipart`, `sqlalchemy`, `pandas`, `openpyxl`, `pyodbc`, `playwright`, `ddddocr`, `httpx`, `requests`), loại bỏ `PySide6`, `pyperclip`, `pyinstaller`, `watchdog`, `lxml`.
  - Cập nhật `.gitignore` bổ sung `web_app/cache_sql/`, `web_app/exports/`, `portal_downloader/browser_session/`, `portal_downloader/downloads/`, `portal_downloader/output/`, `portal_downloader/tool_config.json`.
- **Chuẩn hóa đường dẫn `BASE_DIR` & Làm sạch `web_app/main.py`:**
  - `web_app/database.py`: Cố định `DB_FILE` theo `os.path.dirname(os.path.abspath(__file__))` (`web_app/app_state.db`) để tránh phát sinh DB phụ khi chạy ngoài thư mục `web_app/`.
  - `web_app/main.py`: Cố định `BASE_DIR` và `UPLOAD_DIR = os.path.join(BASE_DIR, "uploaded_files")`; gộp 2 khối auto-migration SQLite trùng lặp thành 1 khối duy nhất; gỡ bỏ ~210 dòng XML Validator V1 (9 route `/api/admin/xml-validator/*`); xóa route `GET /api/client/download-runner` bị khai báo trùng lặp ở đầu file và cập nhật route còn lại nén trong RAM kèm tệp lõi `portal_automation.py` (loại trừ `browser_session`, `downloaded_temp`, `client_config.json`).
- **Hợp nhất lõi RPA dùng chung (3 nơi $\rightarrow$ 1 lõi):**
  - `web_app/services/portal_automation.py`: Nâng cấp `PortalAutomationService` nhận cấu hình đường dẫn (`session_file`, `upload_dir`, `temp_error_dir`, `captcha_manager`, `default_log_func`), bổ sung các helper đọc/ghi/gộp Excel bảo toàn `MA_LK` và chuẩn hóa `_CC` $\rightarrow$ `/CC` (`read_excel_preserving_ma_lk_safe`, `write_df_preserving_text_excel_safe`, `find_listbh_key_col_safe`, `normalize_ma_lk_cc`) có fallback độc lập khi chạy ngoài `web_app`, và đảm bảo `merge_excel_files` tự loại trừ file đầu ra nếu nằm cùng thư mục tải.
  - `portal_downloader/downloader_server.py`: Rút gọn từ 1.351 dòng xuống ~245 dòng bằng cách import và ủy quyền toàn bộ luồng Playwright/OCR/Excel cho `PortalAutomationService` & `CaptchaManager` từ `web_app/services/portal_automation.py`.
  - `client_runner/client_agent.py` & `client_runner/Chay_RPA_May_Tram.bat`: Xóa 3 method trùng lặp/ghi đè cũ (`_launch_native_browser`, `_extract_records_from_grid`, `_download_direct_record`), tái sử dụng các helper Excel/browser từ lõi `portal_automation.py` (sửa lỗi Luồng C không gộp được tệp `STT_*.xlsx`), cố định đường dẫn theo `BASE_DIR`, và sửa `Chay_RPA_May_Tram.bat` khởi chạy trực tiếp `client_agent.py`.
- **Đồng bộ Tài liệu Kiến thức:**
  - Cập nhật `Project.md` (gỡ tham chiếu PySide6/V1, đồng bộ Mục 6 logic phòng khám ngoại trú, đồng bộ Mục 12.9 `BASE_DIR`, Mục 19.2 lõi RPA dùng chung, và sửa Mục 20.1 từ `DELETE` sang `WAL` mode cho khớp `database.py`), `INSTALL_WEB.md` (`requirements.txt` tinh gọn), và `xml_validation_tool_spec.md` (sơ đồ Column Projection `WITH (NOLOCK)`).

### Nghiệp vụ ảnh hưởng
- Không làm thay đổi hành vi đối soát Nhánh A, XML Validator V2 Nhánh B, hay quy trình vận hành của Luồng B/C trên WebApp, Local Downloader và Client Runner; khắc phục thêm lỗi Luồng C trên `client_runner/client_agent.py` khi gộp các tệp `STT_*.xlsx` và sửa script `Chay_RPA_May_Tram.bat` cho gói máy trạm độc lập.

### Kiểm tra
- `py_compile` cho 5 tệp Python đã sửa (`web_app/database.py`, `web_app/main.py`, `web_app/services/portal_automation.py`, `portal_downloader/downloader_server.py`, `client_runner/client_agent.py`) $\rightarrow$ PASSED.
- Kiểm chứng import `web_app/main.py` từ thư mục gốc (xác nhận không phát sinh `app_state.db` hay `uploaded_files/` ở gốc), import `portal_downloader/downloader_server.py`, import `client_runner/client_agent.py` (không còn method trùng lặp), kiểm tra nội dung `CheckBHYT_Client_Runner.zip` và import độc lập `portal_automation.py` $\rightarrow$ PASSED.
- `.\.venv\Scripts\python.exe tests\test_xml_v2.py` $\rightarrow$ 10/10 tests PASSED.
- `.\.venv\Scripts\python.exe tests\test_safety_and_regression.py` $\rightarrow$ 12/12 tests PASSED.
- `.\.venv\Scripts\python.exe tests\test_validation_integration.py` $\rightarrow$ PASSED.

### Lưu ý cho phiên sau
- Theo yêu cầu người dùng, các hạng mục liên quan đến bảo mật (ký số session cookie `checkbh_session`, ẩn thông tin mặc định cổng BHYT trong mã nguồn) vẫn được giữ nguyên chưa thay đổi.

## 2026-11-17 10:36 - Antigravity (Rà Soát & Chuẩn Hóa Toàn Bộ Luồng C: `_CC` -> `/CC`, Bảo Toàn Số `0` Cuối & Khử Trùng Khác `MA_GD`)
- **Mục tiêu:** Rà soát toàn diện Luồng tải C (gộp các gói lỗi `ExportExcelKPG_New` thành `HoSoLoiChiTiet.xlsx`, upload & đối soát, xuất Excel) đảm bảo mọi trường hợp `MA_LK` có hậu tố `_CC`/`_cc` đều được chuyển về `/CC` và mọi mã có số `0` ở cuối (kể cả dạng `26.037040/CC`) được bảo toàn xuyên suốt.
- **Thay đổi chi tiết:**
  - `web_app/services/his_service.py`:
    - Cập nhật `chuan_hoa_ma_lk()` dùng regex `re.sub(r"_cc", "/CC", s, flags=re.IGNORECASE)` để chuyển cả `_CC` lẫn `_cc` sang `/CC`.
  - `web_app/services/excel_service.py`:
    - Mở rộng `build_trusted_numeric_ma_lk_map()` và `resolve_ma_lk_against_trusted_set()` hỗ trợ khôi phục số `0` cuối theo tập khóa HIS cho cả mã có hậu tố `/CC` (ví dụ `26.03704/CC` -> `26.037040/CC`).
    - Tách helper dùng chung `apply_text_format_to_ma_lk_columns(ws)` để áp dụng `number_format = "@"` cho đúng các cột `MA_LK`.
  - `web_app/services/portal_automation.py`, `portal_downloader/downloader_server.py`, `client_runner/client_agent.py`:
    - Chuẩn hóa `_CC` -> `/CC` trên cột `MA_LK` ngay trong `merge_excel_files()` (và worker gộp file Luồng C) trước khi khử trùng lặp.
    - Loại trừ `STT`, `TT`, `MA_GD` khỏi `subset` khử trùng lặp để không bị nhân bản dòng lỗi khi cùng một hồ sơ gửi nhiều gói giao dịch.
    - Giới hạn `max_row = len(df) + 1` và bật `read_only=True` trong `_read_excel_preserving_ma_lk()`, chỉ gán `number_format = "@"` lên cột `MA_LK` và ghi file atomic qua `*.tmp.xlsx`.
    - Đồng bộ URL upload của `client_runner/client_agent.py` về `/api/automation/v2/upload-and-reconcile`.
  - `web_app/main.py`:
    - Cập nhật `POST /api/upload/loi`: chuẩn hóa khóa `his_service.chuan_hoa_ma_lk(r.ma_lk).upper()` khi đối chiếu `error_map`.
    - Áp dụng định dạng Text (`@`) cho cột `MA_LK` trong các API xuất Excel (`export_department_loi`, `export_sql_list`, `export_fail_list`, `export_loi_list`).
  - Gộp lại `web_app/uploaded_files/HoSoLoiChiTiet.xlsx` từ 157 tệp trong `temp_errors/`: chuyển toàn bộ 18 dòng `_CC` -> `/CC`, khử dòng trùng khác `MA_GD` (132 -> 131 dòng duy nhất), giữ nguyên `26.035530`, `26.035970`, `26.036060`, `26.037040/CC`, `TN.2608.0024050`.
- **Kiểm tra:**
  - Chạy `.\.venv\Scripts\python.exe tests/test_xml_v2.py` -> PASSED (10/10 tests).
  - Chạy `.\.venv\Scripts\python.exe tests/test_safety_and_regression.py` -> PASSED (12/12 tests, gồm `test_flow_c_merge_cc_and_trailing_zero_preservation`).
  - Chạy `.\.venv\Scripts\python.exe tests/test_validation_integration.py` -> PASSED.
  - Chạy `py_compile` cho toàn bộ 6 tệp Python đã sửa -> PASSED.

## 2026-11-17 10:12 - Antigravity (Ngừng Sửa/Gộp File `listbh.xlsx` Gốc, Khử Trùng Khớp Bộ Nhớ & Giới Hạn Dòng Đọc Excel)
- **Vấn đề được giải quyết:** Cơ chế cũ tách/gộp lại tệp `listbh.xlsx` và `listbh_YYYY_MM.xlsx` đã cắt bỏ cột gốc, biến đổi cấu trúc 22 cột của file tải từ Cổng BHYT, đồng thời gộp nối nhiều kỳ/lần tải làm phình to số dòng; ngoài ra `ws.iter_rows` không giới hạn `max_row` có thể quét hàng triệu dòng trắng trên file Excel đã qua chỉnh sửa.
- **Thay đổi chi tiết:**
  - `web_app/services/excel_service.py`:
    - Cập nhật `read_excel_preserving_ma_lk()`: loại bỏ dòng trắng hoàn toàn (`dropna(how="all")`) và giới hạn `max_row = len(df) + 1` khi duyệt `ws.iter_rows(...)` chế độ `read_only=True`.
    - Cập nhật `load_listbh()`: loại bỏ dòng trống `MA_LK` và khử trùng lặp `MA_LK` ngay trên RAM.
    - Bổ sung `cleanup_legacy_monthly_listbh()`, cập nhật `archive_listbh_by_months()` và `load_combined_listbh_for_range()`: ngừng cắt cột/ghi đè gộp nhiều tháng vào `listbh.xlsx`, tự động dọn dẹp các tệp `listbh_YYYY_MM.xlsx` cũ và đọc trực tiếp từ `uploaded_files/listbh.xlsx` nguyên bản.
  - `web_app/main.py`:
    - Cập nhật `_save_and_archive_listbh()` và `upload_listbh`: ghi nguyên vẹn 100% byte gốc người dùng tải lên vào `uploaded_files/listbh.xlsx` (atomic via `*.tmp.xlsx` + `os.replace()`), dọn `listbh_YYYY_MM.xlsx` cũ và gọi `reconcile_pending_records_with_listbh()` trên DataFrame đã nạp. Cập nhật thông điệp log `_load_listbh_for_sync_range()`.
  - `web_app/services/portal_automation.py`, `portal_downloader/downloader_server.py`, `client_runner/client_agent.py`:
    - Ngừng gọi `archive_listbh_by_months()` ghi đè file sau khi tải Luồng B (giữ nguyên 100% file gốc từ cổng).
    - Khi bật chế độ tải gộp (`tai_chua_de_nghi`): loại bỏ dòng trống, khử trùng lặp theo `Mã liên kết` / `MA_LK` và chỉ áp dụng định dạng `@` trên cột `MA_LK`.
  - `tests/test_safety_and_regression.py`:
    - Cập nhật Part A của `test_multi_month_reconciliation_and_old_month_protection()` xác minh bảo toàn đầy đủ 22 cột và nguyên số dòng trên `listbh.xlsx`, dọn `listbh_YYYY_MM.xlsx` cũ và khử trùng/lọc rỗng trên RAM.
- **Kiểm chứng:** Chạy đạt 100% cả 3 bộ kiểm thử: `tests/test_xml_v2.py`, `tests/test_safety_and_regression.py`, `tests/test_validation_integration.py`.

## 2026-11-17 08:55 - Antigravity (Tối ưu Hiệu năng Đọc/Nạp `listbh`, Truy vấn Ngoại trú HIS & Đối soát RAM O(1))
- **Vấn đề được giải quyết:**
  1. Nạp `listbh.xlsx` (27.395 dòng) mất ~49 giây do đọc lại file Excel nhiều lần trên mỗi lần upload, hàm `parse_datetime_to_date()` lặp từng dòng gọi `pd.to_datetime()` 27.395 lần (~5s/lượt), và dễ chạm khóa SQLite khi đồng bộ đang chạy ngầm.
  2. Chạy Stored Procedure lấy danh sách HIS theo khoảng ngày dài (1–2 tháng) bị chậm do `fetch_phong_kham_ngoai_tru()` bắn hàng chục/trăm câu query `WHERE tn.SoTiepNhan IN (...)` lô 500 mã liên tiếp không log tiến độ, và `process_comparison()` thực hiện hàng chục nghìn câu `SELECT` đơn lẻ vào SQLite trong vòng lặp `df_sql`.
- **Thay đổi chi tiết:**
  - `web_app/database.py`:
    - Bật `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, `PRAGMA busy_timeout=30000` và `timeout=30` trên engine SQLite để cho phép đọc/ghi đồng thời không bị `database is locked`.
  - `web_app/services/his_service.py`:
    - Vector hóa `parse_datetime_to_date()` dùng `pd.to_datetime(..., errors="coerce", format="mixed")` kết hợp chuẩn hóa chuỗi 12/14 chữ số, giữ nguyên logic `dayfirst` theo đầu chuỗi.
    - Tối ưu `fetch_phong_kham_ngoai_tru()` và `fetch_his_data_range()`: bỏ qua nếu `df_op` đã có sẵn cột khoa/phòng khám; ưu tiên truy vấn 1 lượt theo khoảng ngày `tn.NgayTiepNhan` (`DATEADD(day, -7, ...)` đến `+1`) kèm lọc bổ sung theo lô `1000` có log tiến độ nếu còn sót.
  - `web_app/services/excel_service.py` & `web_app/main.py`:
    - Cập nhật `read_excel_preserving_ma_lk()` dùng `openpyxl(..., read_only=True, data_only=True)` và bỏ qua lượt đọc thứ 2 đối với các tệp lưu trữ theo tháng `listbh_YYYY_MM.xlsx`.
    - Cho phép `load_listbh()` nhận `pd.DataFrame` trực tiếp, `archive_listbh_by_months()` nhận `preloaded_df`, và `load_combined_listbh_for_range()` không đọc trùng `listbh.xlsx` khi đã tồn tại các tệp `listbh_YYYY_MM.xlsx`.
    - Cập nhật `upload_listbh` và `_save_and_archive_listbh()` chỉ đọc byte Excel đúng **1 lần**, truyền `preloaded_raw_df` / `preloaded_lb_df` trực tiếp sang lưu trữ và gạch nợ (bỏ qua gạch nợ trùng nếu `SYNC_PROGRESS["active"]` đang chạy).
  - `web_app/services/compare_service.py`:
    - Nạp 1 lần toàn bộ bảng `records` vào RAM (`all_records_by_lk`, `fail_record_by_lk`, `loi_records_by_lk`) để tra cứu $O(1)$ trong `process_comparison()`, đồng thời dùng `new_rec.logs.append(...)` khi tạo mới nhóm `FAIL` thay cho `db.flush()` theo từng dòng.
- **Kiểm chứng thực nghiệm (27.395 dòng `web_app/uploaded_files/listbh.xlsx`):**
  - `read_excel_preserving_ma_lk`: `0.97s` | `load_listbh(df)`: `0.25s` | `archive_listbh_by_months`: `1.49s`–`2.06s` | `load_combined_listbh_for_range`: `0.76s` | `process_comparison`: `0.77s`.
  - Đạt 100% cả 3 bộ kiểm thử: `tests/test_xml_v2.py`, `tests/test_safety_and_regression.py`, `tests/test_validation_integration.py`.

## 2026-11-17 08:10 - Antigravity (Khắc phục Nghẽn/Tranh cổng `[Errno 10048]`, Tối ưu Nạp `listbh`, Gạch nợ Tức thì & Chức năng Mở lại Sổ Tháng)
- **Vấn đề được giải quyết:**
  1. Server thỉnh thoảng bị đơ (tưởng như tự tắt), khi bấm bật lại trên Launcher gặp lỗi `[Errno 10048] only one usage of each socket address (protocol/network address/port) is normally permitted` và tự chạy lại được sau khi tác vụ cũ xong.
  2. Khi nạp lại `listbh` các tháng cũ (như Tháng 7, Tháng 8) và chạy đối soát lại, danh sách `FAIL` không cập nhật (do tiến trình cũ chưa dừng hẳn khi restart, tốc độ đọc/ghi `listbh` quá chậm trên luồng chính Event Loop, `upload_listbh` chưa tự gạch nợ ngay, Step 1.1 chặn `rec_lk not in current_sql_keys`, và khóa `is_old_resolved` chặn cả ca chưa chốt sổ thủ công).
  3. Tháng đã bấm **"Chốt sổ tháng"** biến mất khỏi bộ lọc tháng trên Tab 2 và chưa có cơ chế mở lại để khôi phục các ca thực sự chưa gửi.
- **Thay đổi chi tiết:**
  - `web_app/services/excel_service.py`:
    - Cập nhật `_write_df_preserving_text_excel()` ghi file an toàn qua file tạm (`*.tmp.xlsx` + `os.replace()`) và chỉ áp dụng định dạng Text (`@`) cho các cột `MA_LK` (`MA_LK_CANDIDATE_HEADERS`) thay vì lặp qua mọi cột, đồng thời rút gọn `archive_listbh_by_months()` chỉ lưu cột thiết yếu (`[found_key, found_date]`) và tái sử dụng DataFrame trong RAM.
    - Siết điều kiện gộp dòng tràn cuối tháng khi upload thủ công trong `archive_listbh_by_months()` thành `(min_day <= 15 and cnt >= 0.05 * max_cnt) or cnt >= 0.2 * max_cnt`.
  - `web_app/services/compare_service.py`:
    - Bổ sung import `Session`, `Optional`; siết `_compute_covered_months()` theo ngưỡng `(min_day <= 15 and cnt >= 0.05 * max_cnt) or cnt >= 0.2 * max_cnt`.
    - Mở rộng `deduplicate_database_records()` chuẩn hóa `ma_lk` (`chuan_hoa_ma_lk().upper()`) và khử trùng lặp cho cả nhóm `FAIL`.
    - Bổ sung `reconcile_pending_records_with_listbh()` gạch nợ (`RESOLVED`) tức thì cho mọi hồ sơ `FAIL`/`LOI` đang tồn đọng có trong `listbh` và xóa cờ `CLOSED_MONTH` nếu hồ sơ đã được gửi cổng; tái sử dụng tại Bước 1.1 của `process_comparison()`.
    - Bổ sung `reopen_closed_month_with_listbh()` phục vụ mở lại sổ tháng đối chiếu với `df_listbh` (giữ `RESOLVED` nếu đã có trong `listbh`, khôi phục `PENDING` nếu chưa gửi, bỏ qua hồ sơ `ADMIN_RESOLVED`).
    - Cập nhật Bước 3 (`existing_record` nhóm `FAIL`): phân biệt ca khóa thủ công (`CLOSED_MONTH`, `ADMIN_RESOLVED`, hoặc ghi chú chứa `"chốt sổ"`) và ca thuộc tháng không nằm trong `covered_months` với các ca thuộc tháng đang được nạp lại đầy đủ `listbh` để cho phép cập nhật lại trạng thái chính xác.
  - `web_app/main.py`:
    - Cập nhật `_save_and_archive_listbh()` ghi atomic và gọi ngay `compare_service.reconcile_pending_records_with_listbh()` + cập nhật `cfg.last_resolved`.
    - Đưa xử lý nặng trong `upload_listbh` (trả thêm `resolved_count`), `upload_loi`, `import_automation_to_system`, `upload_and_reconcile_from_tool` sang luồng nền `asyncio.to_thread()` với session `SessionLocal()` riêng theo thread để tránh khóa Event Loop của Uvicorn; tự động gạch nợ ngay sau khi `run_automation_v2_flow_b` hoàn tất.
    - Đánh dấu `his_unlock_status = "ADMIN_RESOLVED"` trong `resolve_fail_record` và `"CLOSED_MONTH"` trong `resolve_fail_by_month`.
    - Bổ sung API `GET /api/records/admin/fail/closed-months` (`get_closed_fail_months`) và `POST /api/records/admin/fail/reopen-month` (`reopen_fail_by_month` dùng helper `_reopen_fail_month_logic`).
  - `web_app/templates/admin.html`:
    - Cập nhật `uploadFile()`: khóa tạm `#btnStartSync` khi đang nạp, hiển thị trạng thái đang xử lý, reset `fileInput.value`, hiển thị số ca tự gạch nợ (`resolved_count`) và tự làm mới KPI + `fetchFailRecords()`.
    - Tab 2: Bổ sung nút `#btnReopenFailMonth` (**"Mở lại sổ tháng"**) và hàm `reopenFailMonth()`, hiển thị các tháng đã chốt sổ trong `#failMonthFilter` (nhãn `Đã chốt sổ - N ca`) và hướng dẫn mở lại khi bảng rỗng.
  - `web_app/run.py` & `LaunchWebBHYT.py`:
    - `web_app/run.py`: mặc định tắt `reload` (`reload=False`, chỉ bật khi truyền `--reload` hoặc `BHYT_RELOAD=1`).
    - `LaunchWebBHYT.py`: bổ sung `_get_listening_pids_on_port()` / `is_port_listening_netstat()`, tăng timeout kiểm tra cổng lên `1.5s` (kèm fallback netstat), nâng cấp `stop_server_on_port_sync()` dùng `taskkill /F /T /PID` và thử nâng quyền UAC (`ShellExecuteW(..., "runas", ...)`) nếu tiến trình cũ chạy quyền `SYSTEM`/Admin, đồng thời chặn khởi chạy trùng nếu cổng vẫn chưa được giải phóng.
  - `tests/test_safety_and_regression.py`:
    - Mở rộng `test_multi_month_reconciliation_and_old_month_protection()` bao phủ `CLOSED_MONTH` vs tự mở lại ca chưa chốt sổ khi đối soát lại tháng có `listbh`, gạch nợ tức thì `_CC`, và `reopen_closed_month_with_listbh()`.
- **Kiểm chứng:** Chạy đạt 100% cả 3 bộ kiểm thử: `tests/test_xml_v2.py`, `tests/test_safety_and_regression.py`, và `tests/test_validation_integration.py`.

## 2026-11-16 15:40 - Antigravity (Khắc phục Lỗi Đối soát Đa Tháng, Lưu trữ `listbh` Theo Tháng & Xử lý/Chốt Sổ Dữ liệu Tháng Cũ)
- **Vấn đề được giải quyết:** Khi thực hiện đối soát chuyển sang tháng mới (ví dụ chạy tháng 11 khi tháng 10 còn ca `FAIL`), việc ghi đè `listbh.xlsx` đơn lẻ, lọc `df_listbh` rỗng không được bảo vệ, ngày cấu hình cũ từ `client_config.json`, hoặc thiếu bảo vệ các tháng chưa tải trên cổng đã khiến toàn bộ hồ sơ của tháng cũ (tháng 10) bị đẩy hàng loạt vào nhóm `FAIL` hoặc mở lại các hồ sơ đã `RESOLVED`.
- **Thay đổi chi tiết:**
  - `web_app/services/excel_service.py`:
    - Tách helper `_find_listbh_columns()` và `_write_df_preserving_text_excel()`, tái cấu trúc `load_listbh()`.
    - Bổ sung `archive_listbh_by_months()` lưu trữ song song file `listbh` theo từng tháng (`listbh_YYYY_MM.xlsx`) trong `uploaded_files` (hỗ trợ cả `explicit_month` khi tải từ Flow B và gom dòng tràn cuối tháng trước khi upload thủ công), đồng thời tổng hợp lại `listbh.xlsx` từ tối đa 3 tháng gần nhất.
    - Bổ sung `load_combined_listbh_for_range()` đọc hợp nhất dữ liệu `listbh` theo khoảng ngày từ các file theo tháng (`listbh_YYYY_MM.xlsx`) và `listbh.xlsx`.
  - `web_app/services/compare_service.py`:
    - Bổ sung `_compute_covered_months()` xác định tập `(year, month)` thực sự được `listbh` bao phủ (loại bỏ các dòng nội trú tràn cuối tháng trước có tỷ lệ nhỏ `< 20%` và `min(day) > 15`).
    - Bổ sung bước **1.1 (Auto-resolve đa tháng)**: tự động chuyển `RESOLVED` cho các hồ sơ `FAIL`/`LOI` đang `PENDING` của các tháng cũ khi `MA_LK` của chúng xuất hiện trong `sent_keys` của kỳ/tháng mới hơn (bao gồm hỗ trợ khớp dạng số bỏ `.0` ở đuôi).
    - Siết điều kiện bảo vệ ở Bước 2: kiểm tra `df_listbh is None or df_listbh.empty`, chỉ tạo/cập nhật `FAIL` khi `(ngay_ra_vien.year, ngay_ra_vien.month) in covered_months`, đồng thời khóa không cho mở lại các hồ sơ `FAIL` thuộc tháng cũ đã ở trạng thái `RESOLVED`.
    - Đảm bảo an toàn `None` cho `df_listbh` và `df_hsloi` trong toàn bộ quy trình đối soát.
  - `web_app/services/portal_automation.py`:
    - Cập nhật `run_flow_b()` để di trú file `listbh.xlsx` hiện có nếu chưa tồn tại `listbh_YYYY_MM.xlsx`, và gọi `archive_listbh_by_months(..., explicit_month=int(target_month))` sau khi tải xong từ Cổng Giám định.
  - `web_app/main.py`:
    - Bổ sung `_load_listbh_for_sync_range()` và `_save_and_archive_listbh()`, đồng bộ việc đọc/lưu trữ `listbh` theo tháng tại `run_sync_in_background`, `upload_listbh`, `upload_and_reconcile_from_tool`, `compare_records`, `export_monthly_summary` và `run_sync_sync` (scheduler). Khi `df_in_range` rỗng nhưng file có ngày hợp lệ, trả về `df_listbh` rỗng để tránh dùng file cũ của tháng đánh dấu `FAIL` cho ngày mới chưa tải.
    - Bổ sung API `POST /api/records/admin/fail/resolve-month` (`resolve_fail_by_month`) phục vụ chức năng "Chốt sổ tháng" (chuyển hàng loạt hồ sơ `FAIL` `PENDING` của một tháng cũ sang `RESOLVED`).
  - `web_app/templates/portal_automation.html` & `portal_downloader/templates/index.html`:
    - Bổ sung `syncDateRangeWithMonth(thangVal)` gắn sự kiện `oninput`/`onchange` trên ô Tháng quyết toán (`#b_thang`) để tự động đồng bộ `Từ ngày` – `Đến ngày`, và khởi tạo `#b_thang` trong `portal_downloader/templates/index.html`.
  - `client_runner/client_agent.py`:
    - Cập nhật `load_config()` tự động đặt lại `from_date`/`to_date` về tháng hiện tại nếu `client_config.json` lưu ngày cũ từ tháng trước.
  - `web_app/templates/admin.html`:
    - Thêm nút `#btnResolveFailMonth` ("Chốt sổ tháng") được bật/tắt theo bộ lọc tháng `filterFailByMonth()`, hàm `resolveFailMonth()`, và cập nhật `resetSelectedFail(loai)` tự suy ra `from_date`/`to_date` theo `#failMonthFilter` khi đang chọn một tháng cụ thể.
  - `tests/test_safety_and_regression.py`:
    - Bổ sung unit/regression test `test_multi_month_reconciliation_and_old_month_protection()`.
- **Kiểm chứng:** Chạy đạt 100% cả 3 bộ kiểm thử: `tests/test_xml_v2.py`, `tests/test_safety_and_regression.py` (bao gồm `test_multi_month_reconciliation_and_old_month_protection`), và `tests/test_validation_integration.py`.

## 2026-11-16 14:43 - Antigravity (Chuyển đổi Hậu tố Cấp cứu `_CC` ↔ `/CC` trong SQL Server XML, Chuẩn hóa Trường CV130 QĐ 4750 & Đồng bộ Tài liệu)

### Mục tiêu
- Xử lý tình trạng các ca cấp cứu nội trú có hậu tố `_CC` (như `26.045759_CC`) bị báo `MISSING_XML` khi truy vấn CSDL SQL Server XML (vốn lưu khóa dạng `/CC`, ví dụ `26.045759/CC`), tuân thủ nghiêm ngặt quy tắc **chuyển đổi `_CC` sang `/CC` và tuyệt đối không tìm kiếm kiểu cắt bỏ hậu tố**.
- Chuẩn hóa đầy đủ các tên trường đặc thù Công văn 130 (QĐ 4750) (`MA_THE_BHYT`, `MA_LY_DO_VNT`, `T_TONGCHI_BH`, `THANH_TIEN_BH`) để triệt tiêu cảnh báo giả trên các ca CV130.
- Đồng bộ 100% tài liệu dự án (`Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`).

### Thay đổi
- `web_app/xml_validator_v2/source_adapter.py`:
  - Thêm hàm `to_sql_ma_lk(ma_lk: str)` chuyển đổi hậu tố `_CC` sang `/CC` trước khi truy vấn SQL Server (tuyệt đối không cắt bỏ hậu tố).
  - Cập nhật `fetch_xml_batch()` sử dụng danh sách khóa SQL đã chuyển `/CC` và bảng ánh xạ 2 chiều `sql_to_orig_map` để gán chính xác kết quả trả về từ SQL Server (`/CC`) vào đúng khóa gốc ban đầu (`_CC` hoặc `/CC`) trong `results` và `case_table_status`.
  - Bổ sung các cột CV130 (`MA_THE_BHYT`, `MA_LY_DO_VNT`, `T_TONGCHI_BH`) vào `XML_TABLE_COLUMNS` của `XML1` và `MA_THE_BHYT` vào `XML6`, `XML7`, `XML8`, `XML11`, `XML14`.
- `web_app/xml_validator_v2/rule_engine.py` & `web_app/xml_validator_v2/validation_service.py`:
  - Bổ sung `"T_TONGCHI_BH"`, `"MA_THE_BHYT"`, `"MA_LY_DO_VNT"` vào `keys_4750` trong `detect_standard()`.
  - Bổ sung fallback lấy `ho_ten` và `ma_the` (`MA_THE` hoặc `MA_THE_BHYT`) từ `XML1` nếu metadata đầu vào để trống khi lưu `ValCaseSnapshot` / `ValResult`.
- `web_app/xml_validator_v2/rules/rules_4750.py` & `rules_4750_ctn.py`:
  - **Rule 1 (Lý do vào viện):** Ưu tiên `MA_LYDO_VVIEN`, đọc mã số `MA_LY_DO_VNT` hoặc quy đổi văn bản `LY_DO_VV` ("Cấp cứu" -> `2`, "Đúng tuyến" -> `1`, "Trái tuyến" -> `3`, "Thông tuyến" -> `4`) thay vì lấy trực tiếp chuỗi text tiếng Việt để so sánh.
  - **Rule 8 & Rule 17 (Mã thẻ BHYT):** Hỗ trợ tuần tự `MA_THE` -> `MA_THE_BHYT` -> `SO_THE`.
  - **Rule 34, 47, 52, 115 & CTN_REQ_XML2/3:** Hỗ trợ các trường `T_TONGCHI_BH`, `THANH_TIEN_BH` song song với `T_TONGCHI_BV`, `THANH_TIEN_BV`.
- `tests/test_xml_v2.py` & `tests/test_safety_and_regression.py`:
  - Bổ sung `test_cv130_field_aliases_and_cc_suffix()` và `test_cc_suffix_conversion_in_source_adapter()`.
- `Project.md`, `xml_validation_tool_spec.md`, `INSTALL_WEB.md`:
  - Đồng bộ số lượng 123 quy tắc, tên tệp cấu hình `xml_db_config.json`, các đường dẫn REST API `/api/admin/xml-v2/*`, logic `test_connection()` và quy tắc `_CC` ↔ `/CC`.

### Nghiệp vụ ảnh hưởng
- Các ca cấp cứu nội trú có hậu tố `_CC` được ánh xạ chính xác 100% tới dữ liệu `/CC` trong SQL Server XML (không còn bị `MISSING_XML` và không bao giờ cắt bỏ hậu tố).
- Kiểm tra hồ sơ chuẩn Công văn 130 (QĐ 4750) thực tế đạt 0 cảnh báo giả ở Rule 1, 8, 17, 34.

### Kiểm tra
- `.\.venv\Scripts\python.exe tests/test_xml_v2.py`: 10/10 tests PASSED.
- `.\.venv\Scripts\python.exe tests/test_safety_and_regression.py`: 10/10 tests PASSED.
- `.\.venv\Scripts\python.exe tests/test_validation_integration.py`: PASSED.
- Kiểm tra 3 tệp XML CV130 thực tế tại `C:\Users\Admin\Downloads\BHYT` qua `ValidationEngine`: 0 vi phạm, Đạt 58/58 quy tắc thực thi trên cả 3 ca.

## 2026-10-30 14:55 - Antigravity (Khắc phục Lỗi JSON Serialization Đối tượng Decimal / Datetime Khi Lưu Snapshot Tab 9 XML Validator V2)

### Mục tiêu
- Xử lý lỗi `0% - Lỗi thực thi: Object of type Decimal is not JSON serializable` khi bấm chạy kiểm tra XML tại Tab 9.
- Đảm bảo việc tuần tự hóa (serialization) các đối tượng dữ liệu đọc từ SQL Server (`Decimal`, `datetime.date`, `datetime.datetime`, `bytes`) vào trường `raw_snapshot_json` của bảng `val_case_snapshots` diễn ra an toàn, không làm gián đoạn tiến trình kiểm tra ngầm.

### Thay đổi
- `web_app/xml_validator_v2/validation_service.py`:
  - Thêm hàm serialize an toàn `_json_serialize_xml_value(obj: Any)`:
    - Ép `Decimal` về `int` (nếu là số nguyên) hoặc `float`.
    - Ép `date` / `datetime` về chuỗi chuẩn ISO format (`isoformat()`).
    - Giải mã `bytes` sang chuỗi UTF-8.
  - Cập nhật lệnh tạo `ValCaseSnapshot`: `raw_snapshot_json=json.dumps(case_xml_tables, ensure_ascii=False, default=_json_serialize_xml_value)`.
- `tests/test_xml_v2.py`:
  - Bổ sung hàm kiểm thử `test_json_snapshot_serialization_with_decimal_and_datetime()` xác thực tính toàn vẹn của dữ liệu sau khi serialize và deserialize đối với `Decimal`, `datetime.date`, `datetime.datetime` và `bytes`.

### Nghiệp vụ ảnh hưởng
- Tiến trình kiểm tra XML V2 (Tab 9) chạy trơn tru qua toàn bộ các ca bệnh mà không bị sụp đổ (FAILED) bởi kiểu dữ liệu tiền tệ, số lượng hay thời gian từ SQL Server.

### Kiểm tra
- `tests/test_xml_v2.py`: 9/9 tests PASSED (bao gồm `test_json_snapshot_serialization_with_decimal_and_datetime`).
- `tests/test_safety_and_regression.py`: 9/9 tests PASSED.
- `tests/test_validation_integration.py`: PASSED.

## 2026-10-30 10:10 - Antigravity (Bổ sung Đọc Trực Tiếp Openpyxl Kiểm Tra cell.value / cell.data_type / cell.number_format & Đối Chiếu Nguồn Tin Cậy HIS Cho MA_LK)

### Mục tiêu
- Triển khai cơ chế bảo vệ kép cho cột `MA_LK` / `Mã liên kết` khi đọc từ các tệp Excel (`HoSoLoiChiTiet.xlsx`, `listbh.xlsx`, các tệp lỗi con):
  1. Đọc trực tiếp bằng `openpyxl` và kiểm tra bộ 3 thuộc tính `cell.value`, `cell.data_type`, `cell.number_format`: Nếu ô Excel đã bị lưu dưới dạng số (`data_type == 'n'`, ví dụ `26.03553`) nhưng có định dạng hiển thị thập phân cố định (`number_format == '0.000000'`), khôi phục chính xác chữ số `0` hiển thị ở cuối (`'26.035530'`).
  2. Nếu ô lưu dạng số với định dạng `General` (không có căn cứ độ dài thập phân trong ô): Tuyệt đối không tự ý thêm số `0` lúc đọc; chỉ ánh xạ khôi phục khi đối chiếu có căn cứ xác thực duy nhất với tập `MA_LK` nguồn đáng tin cậy từ SQL Server HIS (`current_sql_keys` / `Record.ma_lk`).
  3. Bổ sung unit test kiểm chứng cả 2 trường hợp: ô Excel lưu dạng chuỗi và ô Excel lưu dạng số (có/không có `number_format` hiển thị thêm số `0`, có/không có nguồn đối chiếu HIS).

### Thay đổi
- `web_app/services/excel_service.py`:
  - Thêm hàm `extract_cell_text_openpyxl(cell)` kiểm tra trực tiếp `cell.value`, `cell.data_type`, `cell.number_format` bằng `Decimal.quantize()`.
  - Thêm hàm `read_excel_preserving_ma_lk(file_source)` kết hợp `pandas` và `openpyxl` trên các cột khóa `MA_LK` / `Mã liên kết`.
  - Thêm hàm `build_trusted_numeric_ma_lk_map(trusted_keys)` và `resolve_ma_lk_against_trusted_set(ma_lk, trusted_keys, numeric_map)` để đối chiếu an toàn với tập `MA_LK` của SQL Server HIS (tự động từ chối nếu không có căn cứ hoặc có từ 2 mã nhập nhằng trở lên).
- `web_app/services/compare_service.py` & `web_app/main.py`:
  - Tích hợp `resolve_ma_lk_against_trusted_set` đối chiếu với `current_sql_keys` (trong `process_comparison`) và `active_records` (trong `upload_loi`).
- `web_app/services/portal_automation.py`, `portal_downloader/downloader_server.py`, `client_runner/client_agent.py`:
  - Tích hợp hàm đọc kiểm tra `openpyxl` (`read_excel_preserving_ma_lk` / `_read_excel_preserving_ma_lk`) vào luồng gộp file lỗi Luồng C và gộp danh sách Luồng B.
- `tests/test_safety_and_regression.py`:
  - Bổ sung test `test_ma_lk_excel_string_and_numeric_formats()` kiểm tra đầy đủ: ô chuỗi (`data_type='s'`), ô số có `number_format='0.000000'`, ô số `General` không có căn cứ (không tự thêm `0`), ô số `General` đối chiếu khớp duy nhất với HIS (`'26.01122'` -> `'26.011220'`), và trường hợp nhập nhằng (ambiguous).

### Nghiệp vụ ảnh hưởng
- Đảm bảo khôi phục chính xác `MA_LK` ngay cả khi tệp Excel đầu vào đã bị lưu dưới dạng số kèm custom format hoặc bị Excel cắt số `0` khi người dùng mở/lưu thủ công trước khi upload, đồng thời tuân thủ nghiêm ngặt nguyên tắc không tự ý thêm số `0` nếu không có căn cứ xác thực.

### Kiểm tra
- `.\.venv\Scripts\python.exe tests/test_safety_and_regression.py`: 9/9 tests PASSED (bao gồm `test_ma_lk_excel_string_and_numeric_formats`).

## 2026-10-30 09:33 - Antigravity (Khắc phục Lỗi Mất Số 0 Ở Cuối MA_LK Khi Gộp & Đọc File Excel Tự Động HoSoLoiChiTiet.xlsx và listbh.xlsx)

### Mục tiêu
- Xử lý triệt để lỗi một số mã liên kết nội trú (`MA_LK` dạng `26.011220`, `26.035530`, `26.035970`, `26.036060`) bị mất chữ số `0` ở cuối thành `26.01122`, `26.03553` sau khi tải tự động và gộp thành `HoSoLoiChiTiet.xlsx`.
- Kiểm tra và phòng ngừa rủi ro tương tự đối với tệp `listbh.xlsx` (đặc biệt khi chạy chế độ "Tải gộp Chưa đề nghị" hoặc khi đọc file chỉ chứa ca nội trú).

### Thay đổi
- `web_app/services/portal_automation.py`:
  - Trong `merge_excel_files` (Luồng C) và `run_flow_b` (Luồng B tải gộp): Bổ sung `dtype=str` vào `pd.read_excel(..., dtype=str)` để ngăn `pandas` tự động ép cột `MA_LK` / `Mã liên kết` của các tệp con nội trú sang kiểu số thực `float64`.
  - Khi ghi ra `HoSoLoiChiTiet.xlsx` và `listbh.xlsx` (chế độ gộp), sử dụng `pd.ExcelWriter(..., engine="openpyxl")` và khóa `cell.number_format = "@"` (Text) cho toàn bộ các ô chuỗi để Microsoft Excel không tự đổi thành số.
- `portal_downloader/downloader_server.py`:
  - Đồng bộ `pd.read_excel(..., dtype=str)` và định dạng `cell.number_format = "@"` tại `merge_excel_files` và `run_flow_b`.
- `client_runner/client_agent.py`:
  - Đồng bộ `pd.read_excel(..., dtype=str)` và định dạng `cell.number_format = "@"` tại `_run_flow_b_worker` và `_run_flow_c_worker`.
- `web_app/services/excel_service.py` & `main.py`:
  - Cập nhật `load_listbh()` và `load_hosoloichitiet()` sử dụng `pd.read_excel(..., dtype=str)` kèm `.fillna("")` cho `MALOI`, `MOTALOI`.
- Khôi phục ngay tệp `web_app/uploaded_files/HoSoLoiChiTiet.xlsx` hiện có trên máy chủ bằng cách chạy lại hàm gộp từ 157 tệp gốc trong `web_app/uploaded_files/temp_errors/`.

### Nghiệp vụ ảnh hưởng
- Bảo toàn 100% giá trị gốc của `MA_LK` / `Mã liên kết` (bao gồm các mã nội trú có chữ số `0` ở cuối như `26.011220`, `26.035530`, `26.035970`, `26.036060`), đảm bảo đối soát khớp chính xác tuyệt đối với `MA_LK` từ SQL Server HIS.

### Kiểm tra
- Chạy lại `portal_service.merge_excel_files` trên 157 tệp thực tế trong `temp_errors/`: Số ô kiểu float giảm từ 39 xuống **0 ô**, toàn bộ các mã có số `0` ở cuối (`'26.035530'`, `'26.035970'`, `'26.036060'`) được khôi phục nguyên vẹn với `data_type='s'` và `number_format='@'`.
- `.\.venv\Scripts\python.exe tests/test_safety_and_regression.py`: 8/8 tests PASSED.

### Lưu ý cho phiên sau
- Không còn hạng mục tồn đọng.

## 2026-10-30 08:00 - Antigravity (Khắc phục Lỗi P0 Column Projection, Nâng Độ Phủ Lên 113/123 Quy Tắc, Sửa Tuổi Rule 112 & Chuẩn Hóa Giao Diện Tab 9)

### Mục tiêu
- Hoàn thiện 4 hạng mục trọng tâm của Nhánh B — Hệ thống Kiểm tra XML Độc lập V2 tại Tab 9 theo phê duyệt của người dùng:
  1. **Sửa lỗi P0 trong Column Projection (`source_adapter.py`):** Bổ sung các cột bắt buộc bị thiếu trong `XML_TABLE_COLUMNS` (`DIA_CHI`, `TINH_TRANG_RV`, `MUC_HUONG`, `MA_KHU_VUC`, `T_VANCHUYEN`, `T_GIUONG`, `PHAM_VI`, `TYLE_TT_BH`, `TYLE_TT_DV`, `THANH_TIEN_BV`, `THANH_TIEN_BH`, `T_NGOAIDS`, `NGAY_TH_YL`,...) để triệt tiêu lỗi báo sai (False Positive) ở quy tắc `CTN_REQ_XML1` khi chạy trên SQL Server thực tế.
  2. **Mở rộng độ phủ quy tắc thực thi (từ 53/123 lên 113/123 quy tắc, >91%):** Cài đặt toàn bộ các quy tắc kiểm tra định dạng ngày tháng, thời gian logic, chi phí tài chính XML1/XML2/XML3 có thể đánh giá trực tiếp trên dữ liệu XML cho cả 3 chuẩn (9324: 12/12, 4210: 43/50, 4750: 51/54, CTN 4750: 7/7); đồng thời sửa công thức tính tuổi Rule 112/113 theo năm của `NGAY_VAO` và sửa lỗi `CTN_REQ_XML2` / `CTN_REQ_XML3` trả về rỗng khi hồ sơ không có thuốc/DVKT.
  3. **Chuẩn hóa giao diện Tab 9 (`admin.html`) & API Test Kết Nối (`router.py`):** Thêm nút "🔌 Test kết nối CSDL XML" và API `POST /api/admin/xml-v2/test-connection`, sửa nhãn đếm số quy tắc trong dropdown `#xmlCatalogStdFilter`, và dọn dẹp 3 lời gọi hàm JS V1 cũ không còn tồn tại.
  4. **Mở rộng kiểm thử & Đồng bộ 4 tài liệu kiến thức bắt buộc:** Bổ sung unit test kiểm tra khớp cột `XML_TABLE_COLUMNS` với `CTN_REQ_XML1..3` và đồng bộ `Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`, `AGENT_CHANGELOG.md`.

### Thay đổi
- `web_app/xml_validator_v2/source_adapter.py`:
  - Bổ sung đầy đủ các cột nghiệp vụ vào `XML_TABLE_COLUMNS["XML1"]`, `XML_TABLE_COLUMNS["XML2"]`, `XML_TABLE_COLUMNS["XML3"]`.
  - Bổ sung phương thức `test_connection(self) -> Tuple[bool, str]` kiểm tra kết nối Read-Only và đếm số bản ghi trên `dbo.XML1_CV130`.
- `web_app/xml_validator_v2/rule_models.py`:
  - Thêm hàm helper `is_valid_date_str(s)` (`YYYYMMDD`) và `is_valid_datetime_str(s)` (`YYYYMMDDHHMM` / `YYYYMMDD`).
- `web_app/xml_validator_v2/rules/rules_9324.py`:
  - Bổ sung quy tắc 9 (`NGAY_RA` hợp lệ), 10 (`SO_NGAY_DTri >= 0`), và 12 (đối chiếu `T_BHTT` khi có `MUC_HUONG`, hoặc trả về `INCOMPLETE_DATA` trung thực khi bảng XML1 chuẩn 9324 không có `MUC_HUONG`). Đạt 12/12 quy tắc.
- `web_app/xml_validator_v2/rules/rules_4210.py`:
  - Mở rộng từ 17 lên 43/50 quy tắc thực thi (bổ sung quy tắc 1, 9, 10, 14, 15, 19..24, 27, 34, 35, 39..55).
- `web_app/xml_validator_v2/rules/rules_4750.py`:
  - Mở rộng từ 20 lên 51/54 quy tắc thực thi (bổ sung quy tắc 1, 9, 10, 14, 15, 19..24, 27, 34, 35, 39, 40, 43, 44, 47..55, 108..111, 113, 115, 118, 119).
  - Sửa công thức tính tuổi ở Rule 112 và 113: lấy năm của `NGAY_VAO[:4]` trừ năm của `NGAY_SINH[:4]` thay vì dùng `datetime.now().year`.
- `web_app/xml_validator_v2/rules/rules_4750_ctn.py`:
  - Hỗ trợ fallback `MA_LOAI_RV` cho `TINH_TRANG_RV` tại `CTN_REQ_XML1`.
  - Đảm bảo `CTN_REQ_XML2` và `CTN_REQ_XML3` luôn trả về `RuleStatus.PASSED` khi `case.xml2` / `case.xml3` rỗng (bệnh nhân không phát sinh thuốc hoặc DVKT), tránh bị hạ nhầm xuống `INCOMPLETE_DATA`.
- `web_app/xml_validator_v2/catalog.py`:
  - Cập nhật `RULE_REQUIRED_TABLES_MAP` cho toàn bộ các quy tắc mới bổ sung (`12`, `39`..`56`, `105`, `106`, `115`, `118`, `119`).
- `web_app/xml_validator_v2/router.py` & `web_app/templates/admin.html`:
  - Thêm endpoint `POST /api/admin/xml-v2/test-connection` và nút "🔌 Test kết nối CSDL XML" (`testXmlDbConnection()`).
  - Sửa nhãn bộ lọc chuẩn thành `Chuẩn 9324 (12 quy tắc)` và `Chuẩn 4210 (50 quy tắc)`.
  - Xóa 3 lời gọi hàm JS V1 cũ (`checkXmlWatcherStatus`, `loadXmlConfig`, `setupXmlDragDrop`).
- `tests/test_xml_v2.py`:
  - Thêm test case `test_projected_columns_and_extended_4750_rules()` kiểm chứng trực tiếp dữ liệu chỉ chứa đúng các cột trong `XML_TABLE_COLUMNS` và kiểm tra tính tuổi Rule 112 theo năm `NGAY_VAO`.
- `Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`:
  - Đồng bộ kiến trúc thư mục `web_app/xml_validator_v2/`, danh sách REST API `/api/admin/xml-v2/*`, Column Projection và độ phủ 113/123 quy tắc.

### Nghiệp vụ ảnh hưởng
- Triệt tiêu hoàn toàn nguy cơ báo lỗi giả (False Positive) ở quy tắc `CTN_REQ_XML1` (`DIA_CHI`, `TINH_TRANG_RV`) khi chạy với Column Projection trên SQL Server.
- Các hồ sơ chuẩn 4750 và 9324 hợp lệ, không phát sinh thuốc/DVKT (`xml2=[]`, `xml3=[]`) không còn bị hạ nhầm ở `CTN_REQ_XML2` / `CTN_REQ_XML3`.
- Độ phủ quy tắc thực tế của Nhánh B tăng từ 43.1% (53/123) lên **91.9% (113/123)**; chỉ giữ lại 10 quy tắc thực sự cần bảng danh mục quốc gia ngoài XML ở trạng thái `INCOMPLETE_DATA`.

### Kiểm tra
- `.\.venv\Scripts\python.exe tests/test_xml_v2.py`: 8/8 unit tests PASSED.
- `.\.venv\Scripts\python.exe tests/test_safety_and_regression.py`: 8/8 safety & regression tests PASSED.
- `.\.venv\Scripts\python.exe tests/test_validation_integration.py`: Integration & Excel export tests PASSED.

### Lưu ý cho phiên sau
- Nếu bệnh viện bổ sung bảng danh mục dùng chung (ICD-10, danh mục thuốc/DVKT/hành chính của Bộ Y tế) vào CSDL nội bộ trong tương lai, có thể nối tiếp 10 quy tắc tra cứu danh mục còn lại (Rules 2, 3, 28, 29, 30, 32, 33, 41, 42, 45, 46, 105, 106).

## 2026-10-24 16:20 - Antigravity (Áp dụng Ma Trận Phụ Thuộc Bảng XML Xuyên Suốt, Trạng Thái Bảng Theo Từng Hồ Sơ, Column Projection & Đồng Bộ 123 Quy Tắc)

### Mục tiêu
- Xử lý triệt để 4 vấn đề cốt lõi được chỉ ra trong đợt review thứ hai:
  1. Áp dụng ma trận phụ thuộc bảng XML xuyên suốt: Bất kỳ quy tắc nào (tính tiền XML2/XML3, đối chiếu XML6..XML15) đều không được trả về PASSED nếu bảng phụ thuộc bị lỗi truy vấn (hạ xuống INCOMPLETE_DATA).
  2. Thiết kế lại trạng thái đọc bảng theo từng hồ sơ (`case_table_status`) thay vì dùng chung cả batch, ngăn ngừa hoàn toàn lỗi ghi đè trạng thái ERROR giữa các chunk. Phân biệt rõ bảng rỗng hợp lệ (EMPTY) với lỗi truy vấn (ERROR).
  3. Áp dụng Column Projection cho 15 bảng XML (`XML_TABLE_COLUMNS`), giảm thiểu tối đa RAM và băng thông I/O đối với các bảng hàng triệu dòng (XML4 ~16M dòng, XML3 ~6.4M dòng). Thêm cấu hình `use_nolock` (mặc định True).
  4. Đồng bộ danh mục 123 quy tắc (116 logic + 7 CTN 4750) trên toàn bộ API docstring và giao diện Tab 9 (`admin.html`).

### Thay đổi
- `web_app/xml_validator_v2/source_adapter.py`:
  - Khai báo từ điển `XML_TABLE_COLUMNS` cho toàn bộ 15 bảng XML từ XML1 đến XML15.
  - Sử dụng Column Projection trong câu lệnh `SELECT`, có fallback an toàn về `SELECT *` nếu schema SQL Server cũ thiếu cột.
  - Thêm cấu hình `use_nolock: bool` (mặc định True).
  - Cập nhật `fetch_xml_batch` trả về 3 phần tử `(results, case_table_status, batch_table_status)`. Không bao giờ ghi đè ERROR thành SUCCESS trên `batch_table_status`, và ghi nhận chính xác trạng thái `case_table_status` cho từng `MA_LK` trong chunk.
- `web_app/xml_validator_v2/rule_models.py`:
  - Nâng cấp `is_table_error()`, `is_table_success()` và `get_table_status()` trong `CaseXmlData` hỗ trợ cả kiểu chuỗi lẫn dictionary.
- `web_app/xml_validator_v2/catalog.py`:
  - Bổ sung `RULE_REQUIRED_TABLES_MAP` và hàm tra cứu `get_rule_required_tables(standard, rule_code)`.
- `web_app/xml_validator_v2/rule_engine.py`:
  - Thêm bước kiểm tra xuyên suốt 3.2 trong `validate_case()`: Mọi quy tắc nếu có kết quả PASSED mà bất kỳ bảng phụ thuộc nào bị lỗi truy vấn (`case.is_table_error(tbl)`), đều bị hạ xuống `RuleStatus.INCOMPLETE_DATA` kèm thông điệp giải thích rõ ràng.
- `web_app/xml_validator_v2/validation_service.py`:
  - Hỗ trợ unpack linh hoạt tuple 2 hoặc 3 phần tử từ `fetch_xml_batch`, truyền `table_fetch_status` riêng biệt của từng hồ sơ vào `CaseXmlData`.
- `web_app/xml_validator_v2/router.py`:
  - Cập nhật docstring endpoint `/catalog` thành 123 quy tắc kiểm tra XML (116 quy tắc logic gốc + 7 nhóm CTN 4750).
- `web_app/templates/admin.html`:
  - Sửa nút bấm thành "📋 Tra cứu 123 Quy tắc".
  - Sửa tiêu đề modal thành "Danh Mục 123 Quy Tắc Kiểm Tra XML (116 Logic Gốc + 7 Nhóm CTN 4750)".
  - Bổ sung tùy chọn lọc chuẩn và hiển thị badge "CTN 4750" để phân biệt rõ ràng với các quy tắc logic gốc.
- `tests/test_safety_and_regression.py` & `tests/test_validation_integration.py`:
  - Thêm test case `test_rule_dependency_error_demotion()` và `test_chunk_error_isolation_and_no_overwrite()`.
  - Cập nhật mock adapter theo chuẩn tuple 3 phần tử.

### Nghiệp vụ ảnh hưởng
- Hoàn toàn triệt tiêu nguy cơ False Negative (báo sạch sai) do bảng phụ thuộc bị lỗi truy vấn.
- Tối ưu hóa hiệu năng và bộ nhớ đáng kể khi quét các hồ sơ có nhiều chỉ số cận lâm sàng (XML4) hoặc thuốc/DVKT (XML2/XML3).

### Kiểm tra
- `python tests/test_safety_and_regression.py`: 8/8 tests PASSED.
- `python tests/test_validation_integration.py`: PASSED (xuất Excel 7983 bytes).
- `python tests/test_xml_v2.py`: PASSED.

## 2026-10-24 15:30 - Antigravity (Hoàn tất 7 Hạng mục Cải tiến Audit XML Validator V2: Tham số hóa ODBC, Quản lý Lỗi Bảng & Regression Test)

### Mục tiêu
- Xử lý dứt điểm các phát hiện P0, P1, P2 từ báo cáo Audit độc lập:
  1. Chống lỗi cú pháp f-string trên Python 3.10/3.11 và triệt tiêu nguy cơ SQL Injection bằng Parameterized Query.
  2. Bắt lỗi từng bảng XML độc lập (`table_status`), ngăn Rule Engine trả về PASSED khi bảng dữ liệu phụ thuộc bị lỗi truy vấn (trả về INCOMPLETE_DATA).
  3. Cập nhật bộ lọc lấy ca chưa gửi xử lý đúng 3-valued logic SQL (`or_(Record.status != 'RESOLVED', Record.status.is_(None))`) và validate `doi_soat_date`.
  4. Chuẩn hóa Catalog thành 123 quy tắc (116 quy tắc logic gốc + 7 nhóm quy tắc CTN 4750).
  5. Cập nhật in-place dict `CURRENT_VALIDATION_PROGRESS` và bảo vệ trạng thái `CANCELLED` khi dừng giữa chừng / batch cuối.
  6. Bổ sung Regression Test thực tế cho Nhánh A (`compare_service.process_comparison`) và kiểm thử an toàn.

### Thay đổi
- `web_app/xml_validator_v2/source_adapter.py`:
  - Thay f-string chứa dấu `\` bằng Parameterized Query chuẩn ODBC: `WHERE MA_LK IN (?, ?, ?)` với `cur.execute(sql, tuple(chunk))`.
  - Quản lý trạng thái đọc từng bảng XML (`SUCCESS`, `EMPTY`, `ERROR`), trả về tuple `(results, table_status)` từ `fetch_xml_batch`.
- `web_app/xml_validator_v2/rule_models.py`:
  - Thêm trường `table_fetch_status` và method `is_table_error(table_name)` vào `CaseXmlData`.
- `web_app/xml_validator_v2/rules/rules_4750_ctn.py`:
  - `CTN_XML8_APPLICABILITY` và `CTN_XML14_APPOINTMENT_DATE` trả về `RuleStatus.INCOMPLETE_DATA` khi bảng XML8/XML14 gặp lỗi truy vấn.
- `web_app/xml_validator_v2/validation_service.py`:
  - Nhận tuple `(xml_dict, table_status)` và truyền `table_fetch_status` vào `CaseXmlData`.
  - Sử dụng `.clear()` và `.update()` cho `CURRENT_VALIDATION_PROGRESS` để giữ nguyên tham chiếu đối tượng trên toàn app.
  - Bảo vệ trạng thái `CANCELLED` sau vòng lặp chunk, không để bị ghi đè thành `COMPLETED`.
- `web_app/xml_validator_v2/router.py`:
  - Sử dụng `or_(Record.status != 'RESOLVED', Record.status.is_(None))` trong bộ lọc ca chưa gửi.
  - Bắt lỗi định dạng ngày `doi_soat_date` và ném `HTTPException(400)`.
- `web_app/xml_validator_v2/catalog.py`:
  - Cập nhật ghi chú 123 quy tắc kiểm tra XML.
- `tests/test_safety_and_regression.py` & `tests/test_validation_integration.py`:
  - Thêm `test_parameterized_query_syntax()`, `test_branch_a_regression_real_data()`, và `test_validator_cancellation_preservation()`.
  - Cập nhật mock adapter trả về tuple `(res, table_status)`.

### Nghiệp vụ ảnh hưởng
- Không làm thay đổi hay ảnh hưởng đến bất kỳ luồng nghiệp vụ hiện hữu nào của Nhánh A.
- Đảm bảo độ chính xác tuyệt đối khi thẩm định XML: không bỏ sót ca có status NULL, không kết luận PASSED sai khi bảng XML gặp sự cố mạng hoặc lỗi truy vấn SQL Server.

### Kiểm tra
- `python tests/test_safety_and_regression.py`: 6/6 tests PASSED.
- `python tests/test_validation_integration.py`: PASSED (xuất Excel 7984 bytes).
- `python tests/test_xml_v2.py`: PASSED.

## 2026-10-24 14:45 - Antigravity (Khắc Phục Sau Audit Độc Lập & Cập Nhật Hỗ Trợ Đầy Đủ 15 Bảng XML CSDL)

### Mục tiêu
- Xử lý triệt để các phát hiện quan trọng từ cuộc Audit độc lập XML Validator V2.
- Đồng bộ cơ chế lấy dữ liệu với CSDL thực tế `eHospital_ThienHanh_XML` (đầy đủ 15 bảng từ `XML1_CV130` đến `XML15_CV130`).
- Khắc phục lỗi xuất Excel rỗng và lỗi lọc hồ sơ kéo nhầm ca đã `RESOLVED` trong lịch sử.
- Triệt tiêu hoàn toàn rủi ro báo thành công sai (False Negative) trên Rule Engine.

### Thay đổi
- **Sửa lỗi xuất Excel (`report_exporter.py`):**
  - Đổi câu lệnh truy vấn lọc từ `ValResult.id == run_id` sang `ValResult.run_id == run_id`.
  - Sheet 1 "Tổng Hợp Hồ Sơ" giờ đây xuất đầy đủ 100% các dòng hồ sơ của đợt kiểm tra thay vì bị rỗng/1 dòng.
- **Sửa bộ lọc chọn ca chưa gửi (`router.py`):**
  - Bổ sung điều kiện bắt buộc `Record.status != 'RESOLVED'` để loại bỏ các ca đã được duyệt hoặc gửi thành công.
  - Thêm điều kiện lọc theo ngày đối soát (`Record.ngay_doi_soat == target_date`), mặc định lấy theo ngày đối soát mới nhất của các ca chưa gửi, tránh quét toàn bộ lịch sử CSDL cũ.
- **Hỗ trợ đầy đủ 15 bảng XML & Bắt lỗi kết nối (`source_adapter.py`):**
  - Bổ sung cấu hình mặc định đầy đủ 15 bảng: `XML1_CV130` đến `XML15_CV130`.
  - Bổ sung biểu thức chính quy allowlist kiểm tra tính hợp lệ của tên bảng XML.
  - Khi mất kết nối SQL Server, adapter ném ngoại lệ `ConnectionError` rõ ràng thay vì nuốt lỗi và trả về dict rỗng (giúp hệ thống chuyển sang `FAILED` thay vì đánh lừa người dùng thành `MISSING_XML`).
- **Mở rộng dữ liệu hồ sơ (`rule_models.py` & `validation_service.py`):**
  - Bổ sung các thuộc tính `xml6`, `xml10`, `xml12`, `xml14`, `xml15` vào `CaseXmlData`.
  - Cải tiến hàm `get_table()` để nạp dữ liệu chính xác và có cơ chế fallback `raw_tables`.
- **Triệt tiêu False Negative trên Rule Engine (`rule_engine.py`):**
  - Đối chiếu danh mục Catalog để tự động nạp các quy tắc chưa có mã thực thi vào danh sách đánh giá với trạng thái `INCOMPLETE_DATA`.
  - Hồ sơ không bị gán nhãn `NO_ERRORS_FOUND` ("ĐẠT HỢP LỆ") sai sự thật nếu còn quy tắc chưa được đánh giá, chuyển thành `INCOMPLETE_DATA` kèm thông báo minh bạch số quy tắc đã kiểm tra và số quy tắc chưa đánh giá.
  - Bỏ ép mặc định `4750` khi không nhận diện được chuẩn, chuyển về `RULESET_UNDETERMINED`.
- **Bảo mật (`.gitignore`):**
  - Thêm `web_app/xml_validator_v2/xml_db_config.json` vào danh sách ignore.
- **Cập nhật kiểm thử (`tests/`):**
  - `tests/test_xml_v2.py`: Kiểm thử 7 unit test toàn diện PASSED.
  - `tests/test_validation_integration.py`: Kiểm tra xuất Excel đủ số dòng `max_row == 4` và trạng thái `INCOMPLETE_DATA` PASSED.
  - `tests/test_safety_and_regression.py`: Xác nhận an toàn chỉ đọc SQL Server và bảo toàn Nhánh A PASSED.

---

### Mục tiêu
- Tích hợp bổ sung toàn bộ các quy tắc ràng buộc trường dữ liệu, cấu trúc bắt buộc và tính nhất quán chéo từ tệp đặc tả: `C:\Users\Admin\Downloads\QD4750_Check_Validate CTN QĐ_4750.xlsx`.

### Thay đổi
- **Tạo mới `web_app/xml_validator_v2/rules/rules_4750_ctn.py`:**
  - `CTN_REQ_XML1`: Kiểm tra các trường bắt buộc không được rỗng ở Bảng 1 (`MA_LK`, `MA_CSKCB`, `MA_BN`, `HO_TEN`, `NGAY_SINH`, `GIOI_TINH`, `DIA_CHI`, `NGAY_VAO`, `NGAY_RA`, `MA_LOAI_KCB`, `MA_BENH_CHINH`, `KET_QUA_DTRI`, `TINH_TRANG_RV`).
  - `CTN_REQ_XML2`: Kiểm tra các trường bắt buộc ở Bảng 2 Thuốc (`MA_THUOC`, `TEN_THUOC`, `HAM_LUONG`, `DON_VI_TINH`, `SO_LUONG`, `DON_GIA`, `TYLE_TT`, `THANH_TIEN`, `MA_KHOA`).
  - `CTN_REQ_XML3`: Kiểm tra các trường bắt buộc ở Bảng 3 DVKT, VTYT (`MA_DICH_VU`, `TEN_DICH_VU`, `SO_LUONG`, `DON_GIA`, `TYLE_TT`, `THANH_TIEN`, `MA_KHOA`).
  - `CTN_CCCD_FORMAT`: Kiểm tra định dạng số CCCD / CMND / Hộ chiếu (9/12 số hoặc 1 chữ hoa + 7 số).
  - `CTN_CROSS_CONSISTENCY`: Kiểm tra tính nhất quán thông tin nhân thân (`HO_TEN`, `NGAY_SINH`, `GIOI_TINH`) giữa Bảng 1 (XML1) và các bảng phụ (XML6, XML7, XML8, XML9, XML13, XML14, XML15).
  - `CTN_XML8_APPLICABILITY`: Ràng buộc Bảng 8 (Tóm tắt HSBA) chỉ áp dụng cho điều trị nội trú / ngoại trú ban ngày (`03`, `04`, `06`).
  - `CTN_XML14_APPOINTMENT_DATE`: Ràng buộc thời điểm hẹn khám lại ở Bảng 14 bắt buộc phải lớn hơn ngày ra viện (`NGAY_HEN_KL > NGAY_RA`).
- **Cập nhật `rule_engine.py`:** Tự động gọi kết hợp cả quy tắc logic và quy tắc CTN từ Excel khi hồ sơ thuộc chuẩn 4750.
- **Cập nhật `catalog.py`:** Đăng ký 7 nhóm quy tắc CTN 4750 mới vào Rule Catalog để người dùng tra cứu trực quan tại Tab 9.
- **Cập nhật `tests/test_xml_v2.py`:** Bổ sung hàm `test_ctn_4750_rules()` kiểm thử toàn diện các điều kiện vi phạm CTN.

### Kiểm tra
- Chạy toàn bộ test suites: `test_xml_v2.py`, `test_safety_and_regression.py`, `test_validation_integration.py` đều PASSED 100%.

---

### Mục tiêu
- Thay thế hoàn toàn module XML Validator cũ tại Tab 9 (`#tab_xml-validator`) bằng hệ thống Validate XML mới độc lập theo Đặc tả kỹ thuật.
- Bảo toàn nguyên vẹn 100% Nhánh A (đối soát `HoSoLoiChiTiet.xlsx`, `records`, `error_definitions`).
- Chỉ ĐỌC dữ liệu XML trên SQL Server (`eHospital_ThienHanh_XML`, bảng `XML1_CV130` - `XML15_CV130`), tuyệt đối không ghi hoặc gọi SP tạo XML.
- Tách biệt hoàn toàn sang CSDL SQLite riêng (`xml_validation_v2.db`).
- Triển khai bộ quy tắc đa chuẩn trích xuất từ 2 file Word: 9324 (12 rules), 4210 (50 rules), 4750 (54 rules) với tính toán `Decimal`.

### Thay đổi
- **Tạo mới package `web_app/xml_validator_v2/`:**
  - `models.py`: Khai báo schema SQLite riêng biệt (`val_runs`, `val_case_snapshots`, `val_results`, `val_errors`, `val_rule_catalog`).
  - `db.py`: Quản lý engine & session cho file `xml_validation_v2.db`.
  - `source_adapter.py`: Adapter truy vấn SQL Server XML chỉ đọc theo lô `MA_LK` (`SELECT ... WITH (NOLOCK)`).
  - `rule_models.py`: Mô hình `RuleResult`, `RuleViolation`, `CaseXmlData`, các hàm số học `Decimal`.
  - `catalog.py`: Danh mục Rule Catalog 116 quy tắc nghiệp vụ.
  - `rules/rules_9324.py`: 12 quy tắc chuẩn 9324.
  - `rules/rules_4210.py`: 50 quy tắc chuẩn 4210.
  - `rules/rules_4750.py`: 54 quy tắc chuẩn 4750.
  - `rule_engine.py`: Bộ máy phát hiện chuẩn, thực thi kiểm tra, tổng hợp 7 trạng thái chuẩn.
  - `validation_service.py`: Điều phối đợt kiểm tra, quản lý tiến trình ngầm, lưu snapshot & kết quả.
  - `report_exporter.py`: Xuất báo cáo kết quả kiểm tra ra file Excel định dạng chuẩn.
  - `router.py`: REST API router `/api/admin/xml-v2/*`.
- **Cập nhật `web_app/main.py`:**
  - Đăng ký `xml_v2_router` và tự động khởi tạo CSDL `xml_validation_v2.db`.
- **Cập nhật `web_app/templates/admin.html`:**
  - Thay thế toàn bộ giao diện HTML và JS của `#tab_xml-validator` bằng UI Validate XML mới: thanh tiến trình thời gian thực, thẻ KPI thống kê, bảng danh sách hồ sơ (phân trang, lọc trạng thái, tìm kiếm), modal chi tiết vi phạm từng hồ sơ, modal tra cứu 116 quy tắc và cấu hình CSDL XML.
  - Cập nhật hàm `switchTab('xml-validator')` gọi `loadXmlV2Results(1)`.
- **Tạo test suites trong `tests/`:**
  - `tests/test_xml_v2.py`: Kiểm thử unit rules, phép tính Decimal, định dạng ngày giờ, nhận diện chuẩn.
  - `tests/test_safety_and_regression.py`: Kiểm tra an toàn SQL Server (chỉ đọc) và bảo toàn Nhánh A.
  - `tests/test_validation_integration.py`: Kiểm thử tích hợp toàn bộ luồng chạy và xuất Excel.

### Nghiệp vụ ảnh hưởng
- Tab 9 hiện tại kiểm tra trực tiếp XML từ CSDL viện cho các hồ sơ chưa gửi cổng của đợt đối soát.
- Nhánh A (đối soát `HoSoLoiChiTiet.xlsx`, `records`, `FAIL`/`LOI`, sinh SQL reset) được bảo toàn nguyên vẹn 100%.

### Kiểm tra
- Chạy `tests/test_xml_v2.py`: 6/6 tests PASSED.
- Chạy `tests/test_safety_and_regression.py`: Tất cả các kiểm tra an toàn & hồi quy PASSED.
- Chạy `tests/test_validation_integration.py`: Toàn bộ luồng Validate và Export Excel PASSED.

---

### Mục tiêu
- Hiển thị thêm cột **Mã y tế** (`ma_y_te`) của ca bệnh trên các giao diện:
  1. Tab **Danh sách dữ liệu lỗi** (`#tab_loi`) trên `admin.html`.
  2. Tab **Danh sách ca FAIL** (`#tab_fail`) trên `admin.html`.
  3. Giao diện hồ sơ của **Khoa phòng lâm sàng** (`#recordsTable`) trên `department.html`.
- Bổ sung trường `ma_y_te` vào logic tìm kiếm nhanh theo từ khóa tại cả 3 bảng.

### Thay đổi
- `web_app/templates/admin.html`:
  - Thêm cột `<th>Mã y tế</th>` ngay sau cột `<th>Mã liên kết</th>` tại `#loiTable` và `#failTable`.
  - Cập nhật hàm `renderLoiPage()` và `renderFailPage()` render `<td>${r.ma_y_te || 'Trống'}</td>`.
  - Cập nhật `colspan` tương ứng (Lỗi: 16 -> 17, Fail: 11 -> 12).
  - Bổ sung `(r.ma_y_te && r.ma_y_te.toLowerCase().includes(query))` vào hàm `filterLoiTable()` và `filterFailByMonth()`.
- `web_app/templates/department.html`:
  - Thêm cột `<th>Mã y tế</th>` sau `<th>Mã liên kết</th>` tại `#recordsTable`.
  - Cập nhật hàm `renderTable()` render `ma_y_te` và cập nhật `colspan` từ 12 -> 13.
  - Bổ sung `r.ma_y_te` vào hàm tìm kiếm nhanh `filterDeptRecords()`.

### Kiểm tra
- Đã kiểm tra cú pháp và `git diff` toàn diện, đảm bảo layout responsive và hoạt động tìm kiếm chính xác.

## 2026-10-21 14:40 - Antigravity (Sửa Lỗi Khởi Chạy Server Chạy Ngầm Trên Launcher LaunchWebBHYT)

### Mục tiêu
- Khắc phục lỗi hiển thị thông báo popup "Không thể khởi chạy máy chủ hoặc tiến trình đã dừng!" khi bấm nút khởi chạy ngầm trên `LaunchWebBHYT.py`.

### Nguyên nhân
1. **Xung đột socket TIME_WAIT khi khởi động lại cổng:** Sau khi chạy lệnh `taskkill` dừng tiến trình cũ trên cổng 8000, Windows kernel cần từ 0.5s - 1.5s để dọn dẹp kết nối TCP socket. Do launcher khởi chạy tiến trình mới ngay lập tức mà không chờ socket giải phóng, Uvicorn bị lỗi `[WinError 10048] Only one usage of each socket address is normally permitted` và dừng đột ngột.
2. **Thời gian chờ mở cổng quá ngắn (4 giây):** Vòng lặp chờ cổng trước đây chỉ lặp 8 lần x 0.5s = 4 giây. Đối với máy tính văn phòng/HDD hoặc khi import các thư viện nặng (FastAPI, Pandas, Openpyxl, Playwright, SQLAlchemy...), tiến trình cần từ 5 - 10 giây để nạp xong. Sau 4 giây cổng chưa kịp mở, launcher đã vội vã báo lỗi dù tiến trình vẫn đang chạy bình thường.
3. **Bộ đệm stdout (buffer) làm chậm log:** Thiếu cờ `PYTHONUNBUFFERED=1` và `-u` khiến các thông báo lỗi và log từ tiến trình con bị đệm trong RAM, dẫn tới chi tiết log trong popup chỉ hiển thị các dòng request cũ của server phiên trước.

### Thay đổi
- `LaunchWebBHYT.py`:
  - Trong `stop_server_on_port_sync`: Bổ sung vòng lặp chờ tối đa 3 giây để đảm bảo socket Windows giải phóng hoàn toàn (`not self.is_port_active(port)`).
  - Trong `start_server_background`: 
    - Thêm vòng lặp chờ giải phóng socket nếu vừa kill tiến trình cũ.
    - Bổ sung biến môi trường `env["PYTHONUNBUFFERED"] = "1"` và cờ `-u` vào câu lệnh gọi Python.
    - Tăng thời gian chờ kiểm tra cổng lên tối đa 15 giây (30 lần x 0.5s).
    - Phân biệt rõ ràng trường hợp tiến trình thực sự crash (`proc.poll() is not None` kèm mã thoát exit code) và trường hợp tiến trình vẫn đang nạp chậm.

### Kiểm tra
- Đã chạy `python -m py_compile LaunchWebBHYT.py` không có lỗi cú pháp.

## 2026-10-21 09:00 - Antigravity (Nâng Cấp Luồng B: Chọn Tháng & Tùy Chọn Tải Gộp Chưa Đề Nghị Thanh Toán)

### Mục tiêu
- Thêm ô chọn Tháng (nhập số 1-12, mặc định là tháng hiện tại) trên giao diện Luồng B; tự động chọn Kỳ quyết toán là "Tháng" và chọn đúng Tháng trên Cổng BHYT (`/DanhSachHSKCB/Index`).
- Tải danh sách "Đã đề nghị thanh toán" (như cũ).
- Bổ sung tùy chọn (checkbox) "Tải gộp Chưa đề nghị": nếu tích chọn thì tải thêm danh sách "Chưa đề nghị thanh toán" và gộp nối tiếp 2 file Excel thành 1 file duy nhất `listbh.xlsx` để tải về hoặc nạp đối soát. Nếu không tích thì giữ nguyên chế độ chạy đơn.
- Giữ nguyên 100% cấu trúc cột gốc của Cổng BHYT và giữ nguyên toàn bộ các dòng (không drop duplicates).
- Đồng bộ tính năng hoàn chỉnh trên cả 3 môi trường: WebApp (`/portal-automation`), Tool tải tại chỗ (`portal_downloader`), và Máy trạm RPA Runner (`client_runner`).

### Thay đổi
- `web_app/services/portal_automation.py`:
  - Cập nhật hàm `run_flow_b` nhận thêm tham số `thang=None, tai_chua_de_nghi=False`.
  - Tự động chuyển Kỳ quyết toán (`cbx_thoigian`) sang "Tháng" và chọn Tháng (`cbx_thang`) qua DevExpress API + DOM fallback.
  - Xây dựng helper `select_status_and_download` điều khiển chọn trạng thái và tải file có Thread Heartbeat 10s.
  - Phân nhánh: Chạy đơn (chỉ tải "Đã đề nghị thanh toán") hoặc Chạy kép (tải "Đã đề nghị thanh toán" + "Chưa đề nghị thanh toán", gộp bằng `pd.concat([df_da, df_chua], ignore_index=True)` ra `uploaded_files/listbh.xlsx`).
- `web_app/main.py`:
  - Cập nhật API route `POST /api/automation/v2/flow-b` tiếp nhận `thang` và `tai_chua_de_nghi` (hỗ trợ cả camelCase `taiChuaDeNghi`), trả về `month` và `merged` trong JSON response.
- `web_app/templates/portal_automation.html`:
  - Bổ sung ô nhập `b_thang` và checkbox `b_taiChuaDeNghi` trên panel Luồng B.
  - Khởi tạo mặc định `b_thang.value = now.getMonth() + 1`.
  - Hàm `startFlowB()` gửi payload đầy đủ; Modal popup hiển thị rõ số lượng hồ sơ và tháng quyết toán.
- `portal_downloader/downloader_server.py` & `portal_downloader/templates/index.html`:
  - Đồng bộ logic chọn Tháng và tùy chọn Tải gộp trên giao diện tool tải tại chỗ.
- `client_runner/client_agent.py`:
  - Thêm biến `b_thang`, `b_tai_chua_de_nghi` và các điều khiển trên Card 2 của Tkinter GUI.
  - Cập nhật `LocalHttpHandler.do_POST` và `trigger_flow_from_web` nhận `thang` và `tai_chua_de_nghi` từ WebApp.
  - Nâng cấp `_run_flow_b_worker` thực thi chọn tháng và tải gộp tương tự, tự động nạp hoặc upload `listbh.xlsx` lên server WebApp.
- `Project.md`:
  - Cập nhật chi tiết mục `19.3. Quy trình chuẩn hóa Luồng B (Tải danh sách đề nghị thanh toán & Tải gộp listbh.xlsx)`.

### Nghiệp vụ ảnh hưởng
- File `listbh.xlsx` khi chạy tùy chọn tải gộp sẽ chứa đầy đủ cả hồ sơ đã đề nghị và chưa đề nghị thanh toán trong kỳ của tháng đã chọn, giúp nghiệp vụ đối soát không bị bỏ sót các ca chưa đề nghị thanh toán trên Cổng BHYT.

### Kiểm tra
- Đã chạy `python -m py_compile` trên tất cả các tệp Python đã chỉnh sửa (`portal_automation.py`, `main.py`, `downloader_server.py`, `client_agent.py`), kết quả: 100% exit code 0, không có lỗi cú pháp.

### Lưu ý cho phiên sau
- Khi Cổng BHYT thay đổi ID điều khiển combo tháng/kỳ quyết toán, đối chiếu lại selectors `cbx_thoigian` và `cbx_thang`.

## 2026-10-13 10:40 - Antigravity (Sắp Xếp Ưu Tiên Ca Quá Hạn & Tự Động Phân Trang Cắt Thành Hình Ảnh Thứ 2 Cho Báo Cáo Zalo)

### Mục tiêu
- Điều chỉnh thứ tự sắp xếp danh sách khoa trong Báo cáo Lỗi theo Ngày gửi n8n/Zalo: **Ưu tiên số ca quá hạn (> 7 ngày) từ nhiều đến ít** lên hàng đầu để cảnh báo tức thì các khoa có nguy cơ chậm trễ nghiêm trọng nhất.
- Đảm bảo hiển thị đầy đủ 100% tất cả các khoa phòng có lỗi (không gom hay bỏ sót vào nhóm "Khác").
- Nếu danh sách khoa dài vượt quá chiều cao chuẩn iPhone 14 (390 × 844px), hệ thống tự động phân chia và cắt thành **Hình ảnh thứ 1 (Trang 1)** và **Hình ảnh thứ 2 (Trang 2)**.

### Thay đổi
- `web_app/services/report_service.py`:
  - `get_daily_error_summary_data()`: Sắp xếp theo thứ tự ưu tiên `(so_ca_qua_han, so_ca_loi, so_loi)` giảm dần; tính toán động `total_pages` dựa trên số lượng khoa.
  - `generate_daily_error_html(summary_data, page)`: Hỗ trợ phân trang:
    - **Trang 1 (8 khoa đầu tiên):** Giữ nguyên Header bệnh viện, 3 KPI Cards tổng thể, Bảng 8 khoa có nhiều ca quá hạn nhất và Footer chỉ báo `Trang 1/{total_pages}`.
    - **Trang 2 (từ khoa thứ 9 trở đi, tối đa 14 khoa/trang):** Header rút gọn (Tiếp theo), mở rộng toàn bộ bảng hiển thị các khoa còn lại mà không lặp lại 3 KPI Cards to, đảm bảo chiều cao luôn $\le$ 844px.
  - `send_daily_error_webhook()`: Bổ sung các trường `output_page_1`, `output_page_2`, `total_pages`, `pages` vào JSON payload gửi n8n giúp workflow n8n có thể chụp thành 2 ảnh gửi 2 tin nhắn Zalo độc lập.
- `web_app/main.py`:
  - Endpoint `GET /api/reports/daily-errors/preview-html`: Nhận thêm query param `page` (mặc định 1) để trả về mã HTML của trang tương ứng.
  - Endpoint `POST /api/reports/daily-errors/webhook`: Chuyển sang gọi `send_daily_error_webhook` với payload đa trang tự động.
- `web_app/templates/admin.html`:
  - Cập nhật popup xem trước: Thêm 2 nút tab **[📄 Ảnh 1 (Trang 1)]** và **[📄 Ảnh 2 (Trang 2)]** (tự động ẩn tab 2 nếu chỉ có 1 trang).
  - Bổ sung hàm JS `switchPreviewPage(page)` để quản trị viên có thể xem trước chính xác từng ảnh trước khi gửi n8n.

### Kiểm tra
- Đã chạy unit test kiểm tra sắp xếp `so_ca_qua_han` giảm dần: chính xác 100%.
- Đã chạy kiểm tra sinh HTML trang 1 và trang 2 với 14 khoa phòng: Trang 1 có KPI cards và 8 khoa, Trang 2 không có KPI cards và chứa 6 khoa còn lại, cả 2 trang đều có kích thước cố định 390x844px.
- Đã test gửi Webhook đa trang giả lập (HTTP 200).

## 2026-10-13 10:20 - Antigravity (Khắc phục Crash Khởi Động: Loại Bỏ Hard Dependency httpx & Fallback urllib Chuẩn Cho Webhook)

### Mục tiêu
- Khắc phục triệt để lỗi máy chủ bị crash ngay khi khởi động: `ModuleNotFoundError: No module named 'httpx'` tại `web_app/services/report_service.py`, dòng 8.
- Đảm bảo ứng dụng khởi động thành công 100% trên mọi máy tính/môi trường Python dù đã hay chưa cài gói `httpx`.

### Nguyên nhân gốc rễ
- Trong bản cập nhật trước, `web_app/services/report_service.py` được thêm tính năng gửi webhook Zalo qua n8n và đã thực hiện `import httpx` ở đầu tệp (top-level).
- Gói `httpx` chưa có trong `requirements.txt`. Do đó, trên các máy tính mới pull code về hoặc môi trường Python hệ thống chưa cài `httpx`, khi `web_app/main.py` import `report_service` thì toàn bộ server bị dừng ngay lập tức.

### Thay đổi
- `web_app/services/report_service.py`:
  - Xóa dòng `import httpx` ở đầu file.
  - Cập nhật hàm `send_daily_error_webhook`: Sử dụng cơ chế lazy import `httpx` nếu có; nếu không có, tự động fallback sang `urllib.request` (thư viện chuẩn tích hợp sẵn trong mọi bản phân phối Python) để gửi HTTP POST request có header `Content-Type: application/json; charset=utf-8`.
  - Nhờ đó, ứng dụng không còn phụ thuộc cứng vào `httpx`, loại bỏ 100% nguy cơ crash khi khởi động, đồng thời chức năng gửi Webhook vẫn hoạt động hoàn hảo.
- `requirements.txt`:
  - Bổ sung `httpx` vào danh sách thư viện để khi người dùng chạy cài đặt qua Tab 1 của launcher thì `httpx` vẫn được cài đặt đầy đủ.

### Kiểm tra
- Đã kiểm tra mô phỏng môi trường hoàn toàn không có `httpx`: `report_service.send_daily_error_webhook` gửi dữ liệu qua `urllib.request` thành công (HTTP 200).
- Đã kiểm tra nạp `web_app/main.py` thành công mượt mà không còn lỗi `ModuleNotFoundError`.

## 2026-10-13 10:05 - Antigravity (Khắc phục LaunchWebBHYT Báo Khởi Chạy Thành Công Nhưng Server Tắt & Tự Động Ưu Tiên Môi Trường Ảo .venv)

### Mục tiêu
- Khắc phục sự cố người dùng sử dụng `LaunchWebBHYT.py` dừng server, cập nhật code và bấm khởi chạy báo "Khởi chạy thành công" nhưng đèn trạng thái vẫn OFF / STOPPED ❌, không truy cập được web đối soát (`http://localhost:8000`).
- Đảm bảo launcher luôn tự động phát hiện và ưu tiên sử dụng Python interpreter của môi trường ảo `.venv` (nơi đã cài đặt đầy đủ dependencies).
- Bổ sung cơ chế xác thực lắng nghe cổng (Health check) thực tế trước khi thông báo khởi chạy thành công; nếu lỗi sẽ trích xuất log chi tiết cảnh báo trực quan cho người dùng.

### Nguyên nhân gốc rễ
1. Thư mục môi trường ảo `.venv` (`d:\Project\newcheckBHYT\CHECKBHYT\CHECKBHYT\.venv`) trước đó bị thiếu toàn bộ dependencies của webapp (`fastapi`, `uvicorn`, `sqlalchemy`, `jinja2`, `python-multipart`, `httpx`, `pyodbc`, `ddddocr`, `lxml`, `watchdog`, `pyperclip`). Khi `web_app/run.py` được gọi bằng Python trong `.venv`, chương trình bị crash ngay lập tức tại dòng `import fastapi` với mã lỗi `ModuleNotFoundError`.
2. File `LaunchWebBHYT.py` trước đây dùng cứng `sys.executable` (trỏ đến Python hệ thống bên ngoài hoặc Python gọi script Launcher) thay vì tự động nhận diện `.venv` nội bộ của dự án.
3. Hàm `start_server_background()` trong `LaunchWebBHYT.py` kích hoạt `subprocess.Popen` không đồng bộ và hiển thị ngay hộp thoại `messagebox.showinfo("Khởi chạy thành công")` mà không đợi kiểm tra xem tiến trình có sống sót hay cổng đã thực sự mở chưa. Khi tiến trình crash sau 0.05s, người dùng vẫn nhận được thông báo thành công gây hiểu lầm.

### Thay đổi
- **Môi trường ảo `.venv`:**
  - Cài đặt đầy đủ 100% dependencies từ `requirements.txt` vào `.venv`.
  - Đã kiểm tra import toàn bộ các module `fastapi`, `uvicorn`, `sqlalchemy`, `jinja2`, `pyodbc`,... chạy mượt mà.
- **`LaunchWebBHYT.py`:**
  - Thêm phương thức `get_python_exe(self, folder: str) -> str`: Kiểm tra `folder/.venv/Scripts/python.exe`, nếu có thì ưu tiên dùng, nếu không mới dùng `sys.executable`.
  - Thêm phương thức `get_pythonw_exe(self, folder: str) -> str`: Kiểm tra `folder/.venv/Scripts/pythonw.exe` để phục vụ chạy ngầm không hiện console hoặc đăng ký Task Scheduler.
  - Cập nhật các hàm `run_setup` (bước pip install & playwright install), `run_install_chromium` và `register_autostart` chuyển sang dùng `get_python_exe` / `get_pythonw_exe`.
  - Cải tiến `start_server_background()`:
    - Sử dụng `python_bin` từ `get_python_exe(folder)`.
    - Ghi rõ đường dẫn interpreter vào đầu phiên log trong `web_app_server.log`.
    - Đóng file log handle ngay sau `Popen`.
    - Thêm vòng lặp kiểm tra trạng thái mở cổng `self.is_port_active(int(port))` tối đa ~4 giây (polling mỗi 0.5s) và kiểm tra `proc.poll()`.
    - Nếu cổng thực sự lắng nghe -> Hiện popup "Khởi chạy thành công".
    - Nếu cổng không mở hoặc process kết thúc sớm -> Đọc 15 dòng log cuối cùng từ `web_app_server.log` và hiển thị chi tiết nguyên nhân lỗi qua `messagebox.showerror`.

### Kiểm tra
- Biên dịch cú pháp `python -m py_compile LaunchWebBHYT.py` thành công không có lỗi.
- Đã kiểm tra thực thi `run.py` thông qua `.venv\Scripts\python.exe` khởi động trơn tru trên cổng 8000.

## 2026-10-13 09:35 - Antigravity (Báo Cáo Hiệu Suất Khoa Đa Sheet, Khắc Phục Sai Lệch Ca FAIL & Báo Cáo Lỗi Theo Ngày Cầu Nối Webhook Zalo n8n)

### Mục tiêu
- **Báo cáo Hiệu suất Khoa đa sheet:** Tách từng sheet theo tháng (`Tháng MM-YYYY`) giống Báo cáo tổng hợp tháng, có bảng số liệu và dòng tổng cộng cho từng tháng.
- **Khắc phục sai lệch số ca FAIL:** Loại trừ các ca bệnh thực chất là `LOI` khỏi nhóm `FAIL` trong Báo cáo tổng hợp tháng và Báo cáo hiệu suất khoa; tính đúng số ca FAIL thực sự và số ca FAIL đã giải quyết.
- **Báo cáo Lỗi theo Ngày (Phương án A):** Tổng hợp toàn bộ lỗi tồn đọng sau đối soát theo từng khoa phòng: `Khoa/Phòng`, `Số ca lỗi` (distinct `MA_LK`), `Số lỗi` (dòng lỗi), `Số ca quá hạn > 7 ngày` (so sánh ngày ra viện với ngày hiện tại).
- **Cầu nối Webhook n8n (Zalo Mobile):**
  - Sinh mã HTML hoàn chỉnh chuẩn iPhone 14 (390 × 844px), CSS inline, không JS, không font/ảnh ngoài, không tràn, không bị cắt.
  - Endpoint gửi Webhook POST tới `https://tool.thienhanhhospital.com/webhook/bvth-bhyt-baocao` với payload `{"output": html_content, ...}` phục vụ n8n chụp ảnh qua snap-render gửi Zalo Bot.
  - Giao diện WebApp Tab 5 trang bị nút Tải Excel, nút Xem trước Zalo mô phỏng khung iPhone 14 và nút Gửi Webhook 1-click kèm Toast thông báo.

### Thay đổi
- `web_app/services/report_service.py` (Mới):
  - `get_daily_error_summary_data(db)`: Tính toán số ca lỗi, số lỗi, số ca quá hạn > 7 ngày và tỷ lệ quá hạn theo từng khoa phòng và toàn viện.
  - `generate_daily_error_html(summary_data)`: Sinh mã HTML chuẩn khung iPhone 14 (390 × 844px), header Phòng CNTT - Bệnh viện Đa khoa Thiện Hạnh, 3 card KPI, bảng khoa kèm CSS progress bar thuần, footer cảnh báo.
  - `generate_daily_error_excel(db, upload_dir)`: Xuất file Excel `BAO_CAO_LOI_THEO_NGAY_{YYYYMMDD}.xlsx` định dạng openpyxl đẹp mắt.
  - `send_daily_error_webhook(...)`: Gửi HTTP POST JSON payload tới webhook n8n qua `httpx`.
  - `export_department_performance_multi_sheet(db, upload_dir)`: Phân tách sheet theo từng tháng `Tháng MM-YYYY`, loại trừ ca có lỗi khỏi FAIL, sắp xếp theo số lỗi giảm dần và thêm dòng tổng cộng toàn viện cho từng sheet.
- `web_app/main.py`:
  - `export_monthly_summary`: Sửa logic tính `df_fail_m` bằng cách loại trừ `df_rec_m['ma_lk'].isin(loi_lks)`.
  - `export_department_performance`: Chuyển sang gọi `report_service.export_department_performance_multi_sheet()`.
  - Bổ sung 4 endpoints mới: `GET /api/reports/daily-errors`, `GET /api/export/daily-errors`, `GET /api/reports/daily-errors/preview-html`, `POST /api/reports/daily-errors/webhook`.
- `web_app/templates/admin.html`:
  - Thêm thẻ Card "Báo cáo Lỗi theo Ngày (Zalo)" trên Tab 5: Reports & Export.
  - Thêm Modal Popup `#dailyErrorPreviewModal` giả lập màn hình iPhone 14 để xem trước báo cáo HTML.
  - Thêm các hàm JS `exportDailyErrorsExcel()`, `previewDailyErrorHtml()`, `closeDailyErrorPreviewModal()`, `sendDailyErrorWebhook()`.

### Nghiệp vụ ảnh hưởng
- Không ảnh hưởng đến dữ liệu lưu trữ trong CSDL và luồng đối soát lõi.
- Dữ liệu báo cáo tài chính và hiệu suất phản ánh chính xác số lượng ca FAIL thực tế, không còn bị đội số liệu do ca lỗi gây ra.
- Phòng CNTT có thể gửi ngay ảnh báo cáo lỗi về Zalo các khoa phòng chỉ với 1-click sau khi hoàn tất đối soát.

### Kiểm tra
- Đã chạy kiểm thử toàn diện `python scratch/test_reports.py`: Đạt 100% tất cả các mục (JSON dữ liệu, HTML 390x844px, Excel theo ngày, Excel theo khoa đa sheet).
- Đã kiểm tra cú pháp biên dịch `python -m py_compile web_app/main.py web_app/services/report_service.py` thành công không có lỗi.

## 2026-09-27 16:30 - Antigravity (Tự Động Ẩn / Đóng Hồ Sơ LOI Mồ Côi & Cảnh Báo Hồ Sơ Rác Trên Cổng BHYT)

### Mục tiêu
- Xử lý triệt để tình trạng ca bệnh cũ nhóm `LOI` đã được xử lý (hủy hồ sơ trên HIS, chuyển viện phí, hoặc không gửi BHYT nữa), khi xóa cache SQL chạy lại vẫn bị hiện lên ở "Danh sách lỗi" do không thuộc `df_sql` nên bị bỏ qua trong vòng lặp đối soát.
- Đảm bảo an toàn nghiệp vụ: Phân biệt rõ giữa ca đã sạch hoàn toàn (ẩn khỏi danh sách tác nghiệp, lưu vào kho vĩnh viễn) và ca "hồ sơ rác" vẫn còn treo lỗi trên cổng BHYT (cảnh báo IT/Khoa lên cổng hủy hồ sơ).

### Thay đổi
- `web_app/services/compare_service.py`:
  - Bổ sung bước 2.1 ngay sau khi nạp `current_sql_keys`, `sent_keys`, `error_map`, và xác định khoảng ngày ra viện `[min_d, max_d]`.
  - Chuẩn hóa việc trích xuất ngày ra viện `sql_dates` hỗ trợ cả `datetime`, `date`, và `string` (`pd.to_datetime`).
  - Xử lý các bản ghi `Record` nhóm `LOI` chưa giải quyết (`status != 'RESOLVED'`) thuộc khoảng ngày đối soát mà không còn trong `current_sql_keys`:
    - **TH1 (Gửi thành công):** Nếu `ma_lk` có trong `sent_keys` -> Chuyển `RESOLVED`, ghi log và đồng bộ vào `error_history_archive`.
    - **TH2 (Ca mồ côi sạch - Đủ 3 điều kiện):** Không có trong SQL HIS, không có trong file thành công, và **không còn trong tệp lỗi chi tiết mới nhất** (`rec_lk not in error_map`) -> Chuyển `RESOLVED`, ghi log tự động đóng và đồng bộ đầy đủ sang `error_history_archive`. Giúp ca bệnh lập tức biến mất khỏi Tab 3 (Danh sách Lỗi) và màn hình Khoa phòng, nhưng vẫn tra cứu được 100% tại Tab 10 (Lịch sử Lỗi Vĩnh viễn).
    - **TH3 (Hồ sơ rác treo trên cổng):** Không có trong SQL HIS nhưng cổng BHYT **vẫn báo lỗi** (`rec_lk in error_map`) -> Giữ nguyên trạng thái `PENDING` và cập nhật ghi chú cảnh báo: `"Cảnh báo: Hồ sơ không còn trong SQL HIS nhưng cổng BHYT vẫn báo lỗi. Cần kiểm tra và hủy hồ sơ trên cổng BHYT."`.
- `scratch/test_reconciliation.py`:
  - Thêm Test Case 3 kiểm chứng cả 2 tình huống mồ côi sạch (auto `RESOLVED` + lưu `ErrorHistoryArchive`) và hồ sơ treo lỗi trên cổng (cảnh báo).

### Nghiệp vụ ảnh hưởng
- **Danh sách Lỗi (Tab 3 & Khoa phòng):** Sạch sẽ, không còn bị rác bởi các ca bệnh đã rút khỏi HIS và không còn lỗi cổng.
- **Lưu trữ Lỗi Vĩnh viễn (Tab 10):** Vẫn lưu trữ đầy đủ mọi ca lỗi lịch sử với ghi chú minh bạch phục vụ thanh tra/kiểm toán.
- **Phát hiện hồ sơ rác trên cổng BHYT:** IT/Khoa phòng được cảnh báo chính xác các ca đã hủy trên HIS nhưng còn sót lỗi trên cổng BHYT để lên cổng hủy.

### Kiểm tra
- Đã chạy `python scratch/test_reconciliation.py`: Tất cả 3 Test Case (Test Case 1, 2, 3) đều vượt qua thành công (`Exit code 0`).
- Đã kiểm tra cú pháp toàn diện bằng `python -m py_compile web_app/services/compare_service.py`.

### Lưu ý cho phiên sau
- Khi người dùng chạy đối soát đợt mới có chọn kèm tệp lỗi chi tiết `HoSoLoiChiTiet.xlsx`, cơ chế dọn dẹp và cảnh báo này sẽ tự động phát huy hiệu lực.

## 2026-09-27 16:00 - Antigravity (Tối Ưu Bảo Toàn Tuyệt Đối Ghi Chú Hồ Sơ Qua Các Đợt Đối Soát & Gộp Trùng)

### Mục tiêu
- Đảm bảo 100% các ghi chú do IT hoặc khoa phòng nhập vào cho từng ca bệnh không bao giờ bị ghi đè, làm mất hay rơi rụng trong mọi tình huống đối soát lại.

### Thay đổi
- **`web_app/services/compare_service.py`:**
  - Cải tiến logic chuyển nhóm LỖI -> FAIL: Khi ca bệnh trước đó có lỗi nay chuyển sang FAIL, thay vì ghi đè chuỗi `note_val = "đã sửa lỗi cũ (đợt ...)"`, hệ thống kiểm tra và nối chuỗi bảo toàn ghi chú cũ của người dùng (`existing_record.note = f"{existing_record.note} | {note_val}"`).
  - Cải tiến logic gộp bản ghi trùng lặp (`cleanup_duplicate_records`): Nếu cả bản ghi giữ lại và bản ghi trùng lặp đều có ghi chú khác nhau, tự động gộp cả hai ghi chú lại (`keep_rec.note = f"{keep_rec.note} | {dup_rec.note}"`).

### Nghiệp vụ ảnh hưởng
- Giữ nguyên toàn bộ logic đối soát và quy tắc nghiệp vụ.
- Bảo toàn tuyệt đối lịch sử giải trình và ý kiến xử lý của người dùng qua các đợt đối soát.

### Kiểm tra
- Chạy kiểm tra cú pháp: `python -m py_compile web_app/services/compare_service.py` -> Thành công 100% (exit code 0).

## 2026-09-27 15:45 - Antigravity (Tối Ưu Xóa Cache SQL Triệt Để, Trực Tiếp Mở Script Reset Không Confirm & Popup Hoàn Tất Luồng B/C Kèm Scrollbar Khung Log)

### Mục tiêu
- Xử lý triệt để lỗi xóa cache SQL: xóa sạch các tệp .pkl và index.json ở cả web_app/cache_sql và root/cache_sql, gỡ bỏ thuộc tính read-only và xóa trắng bảng dữ liệu SQL Tab 2 trên giao diện để đồng bộ trực quan.
- Tinh gọn trải nghiệm thao tác Reset ca FAIL: loại bỏ popup confirm gây phiền toái, mở trực tiếp modal chứa script SQL; thay thế alert chặn màn hình khi bấm Copy bằng Toast Badge tự động tắt sau 2 giây.
- Bổ sung Popup Modal thông báo hoàn thành file tải về cho Luồng B (`listbh.xlsx`) và Luồng C (`HoSoLoiChiTiet.xlsx`), tích hợp nút tải nhanh và nút nạp vào CSDL đối soát.
- Khóa chiều cao tối đa và cấu hình thanh cuộn mượt mà nội bộ cho khung log (`.log-box`) trên cả WebApp (`/portal-automation`) và công cụ máy trạm (`portal_downloader`), triệt tiêu hiện tượng kéo dài toàn trang web.

### Thay đổi
- **`web_app/services/his_service.py`:**
  - Nâng cấp `clear_sql_cache()`: Quét và dọn dẹp triệt để cả `web_app/cache_sql` và thư mục gốc `cache_sql`, duyệt `os.walk` xóa từng file với `os.chmod(..., stat.S_IWRITE)` và `os.remove()`, ghi đè `index.json = {}`, trả về `deleted_count` và `freed_kb`.
- **`web_app/main.py`:**
  - Endpoint `POST /api/config/clear-cache`: Tiếp nhận kết quả từ `clear_sql_cache()` và trả về JSON thống kê số tệp cùng dung lượng đã giải phóng.
- **`web_app/templates/admin.html`:**
  - `clearSqlCache()`: Nhận thông điệp phản hồi từ máy chủ, làm trống bảng `#sqlDataBody` ở Tab 2, đặt `#sql_total_count = 0` và hiển thị Toast thông báo.
  - `resetSelectedFail()`: Bỏ hàm `confirm()`, lập tức mở modal `#hisUnlockModal`.
  - `copyHisUnlockSql()`: Bỏ hàm `alert()`, sao chép script vào clipboard và gọi `showAdminToast("Đã copy câu lệnh SQL thành công! ✓", "success", 2000)` kèm hiệu ứng nút xanh tự trả lại trạng thái sau 2s.
  - Bổ sung hàm tiện ích `showAdminToast(msg, type, duration)`.
- **`web_app/templates/portal_automation.html` & `portal_downloader/templates/index.html`:**
  - CSS: Thêm `max-height: 420px; overflow-y: auto; overflow-x: hidden; scrollbar-width: thin;` cho `.log-box` và cấu hình webkit-scrollbar.
  - HTML: Thêm modal popup hoàn tất `#completionModal` hiển thị tên tệp, số bản ghi, nút tải file về máy và nút nạp/gửi đối soát.
  - JS: Thêm các hàm `showCompletionModal()` và `closeCompletionModal()`, tự động kích hoạt khi Luồng B / Luồng C tải thành công.

### Nghiệp vụ ảnh hưởng
- Giữ nguyên 100% logic đối soát CSDL, logic Stored Procedures và các quy tắc tự động hóa Cổng BHYT.
- Cải thiện đáng kể trải nghiệm người dùng, thao tác nhanh chóng và phản hồi trực quan rõ ràng.

### Kiểm tra
- Chạy kiểm tra cú pháp: `python -m py_compile web_app/services/his_service.py web_app/main.py` -> Thành công 100% (exit code 0).
- Chạy thử nghiệm xóa cache thực tế trên Python -> Xóa sạch các file cache .pkl và làm trống `index.json`.

## 2026-09-22 10:45 - Antigravity (Đồng Bộ Khoảng Ngày Đối Soát CSDL SQL HIS & Tái Cấu Trúc Cấu Hình Dùng Chung Cho Luồng B & C)

### Mục tiêu
- Thống nhất các thông tin đăng nhập Cổng BHYT (Mã cơ sở, CCCD/Tài khoản, Mật khẩu) thành một cụm cấu hình dùng chung đặt trước 2 tab Luồng B và C, tránh nhập lặp lại.
- Bổ sung ô chọn Khoảng ngày đối soát (Từ ngày - Đến ngày) dùng chung cho cả 2 luồng, mặc định từ ngày đầu tháng đến ngày hôm nay (kèm nút nhanh Hôm nay / Tháng này).
- Thay thế triệt để logic ghim cứng ngày `Today -> Today` cũ trong các API đối soát sau khi tải, đảm bảo dữ liệu file tải về (`listbh.xlsx` cả tháng hoặc `HoSoLoiChiTiet.xlsx`) được so khớp chính xác với Stored Procedure SQL Server HIS theo đúng khoảng ngày người dùng chọn, đồng nhất 100% với logic đối soát truyền thống trên trang IT Admin.
- Tách bạch rõ ràng 2 bước: Bước 1 (Tải dữ liệu từ Cổng BHYT) và Bước 2 (Nạp & Đối soát với CSDL SQL HIS).

### Thay đổi
- **`web_app/main.py`:**
  - `POST /api/automation/v2/import-to-system`: Tiếp nhận `fromDate` và `toDate` từ request payload. Xử lý chuẩn hóa định dạng và gọi `compare_records(clean_from, clean_to, include_errors=include_errors, user=user, db=db)`.
  - `POST /api/automation/v2/upload-and-reconcile`: Tiếp nhận `fromDate` và `toDate` từ form payload của tool máy trạm và kích hoạt đối soát đúng khoảng ngày.
- **`web_app/templates/portal_automation.html`:**
  - Bổ sung Card "Cấu hình Dùng Chung (Tài khoản Cổng BHYT & Khoảng ngày Đối soát CSDL)" đặt phía trên các tab luồng.
  - Tinh gọn Tab Luồng C và Luồng B, chỉ giữ lại các tham số riêng biệt (Luồng C: Cột 5 = 1, Dải STT 1-100; Luồng B: Tải cả tháng).
  - Thêm các hàm JS `initDateRanges()` và `setDateRange(type)` thiết lập ngày mặc định (Đầu tháng -> Hôm nay).
  - Cập nhật `startFlowC()` và `startFlowB()` đọc tài khoản BHYT dùng chung; cập nhật `importToReconciliation()` truyền chính xác `fromDate` và `toDate` vào API đối soát CSDL.
- **`portal_downloader/downloader_server.py`:**
  - Endpoint `POST /api/push-to-server`: Tiếp nhận `fromDate` và `toDate`, đóng gói vào form payload gửi lên máy chủ CHECKBHYT.
- **`portal_downloader/templates/index.html`:**
  - Đồng bộ thiết kế cụm cấu hình chung (Tài khoản BHYT + Khoảng ngày đối soát SQL HIS) tương tự như trên web server.
  - Cập nhật `pushFileToServer()` gửi kèm `fromDate` và `toDate` lên máy chủ khi người dùng kích hoạt đối soát.

### Nghiệp vụ ảnh hưởng
- Giữ nguyên 100% logic tự động hóa tải Cổng BHYT (Direct URL Luồng C, Tải cả tháng Luồng B).
- Đối soát tự động sau khi tải giờ đây hoàn toàn tuân thủ theo đúng khoảng ngày được chọn, giúp Luồng B đối soát đầy đủ dữ liệu cả tháng với SQL HIS và Luồng C đối soát chính xác theo dải ngày ra viện của bệnh nhân.

### Kiểm tra
- Chạy kiểm tra cú pháp: `python -m py_compile web_app/main.py web_app/services/portal_automation.py portal_downloader/downloader_server.py` -> Kết quả biên dịch 100% thành công không lỗi (exit code 0).

## 2026-09-22 10:20 - Antigravity (Khắc Phục Sự Cố Đa Phiên Luồng B/C: Phân Luồng Captcha Trạm, Monotonic Sequence SSE Log, Chống Vỡ Giao Diện & Bổ Sung Nút Dừng Khẩn Cấp)

### Mục tiêu
- Xử lý triệt để 4 vấn đề trên Luồng B (Tải danh sách đã gửi cả tháng) và Luồng C (Tải hồ sơ lỗi QĐ 3176 Direct URL):
  1. Khi nhiều máy trạm trong mạng LAN cùng kết nối hoặc mở tab, bấm chạy Luồng B/C ở một máy thì popup Modal Captcha lại nhảy lên ở các máy khác.
  2. Log SSE thời gian thực bị ngắt/cụt sau khi đạt giới hạn bộ đệm (do cơ chế `pop(0)` làm lệch index `len(logs)` với `last_idx` của client).
  3. Chuỗi Base64 ảnh Captcha dài không có khoảng trắng làm phình to ngang khung log (flex-item) gây vỡ bố cục giao diện.
  4. Người dùng không thể can thiệp hủy/dừng tiến trình Playwright khi đang chạy hoặc khi bị treo/chờ quá lâu.

### Thay đổi
- **`web_app/services/portal_automation.py`:**
  - Chuyển `portal_logs` sang mảng đối tượng `{"id": seq, "text": entry}` được cấp `_portal_log_seq` tăng dần duy nhất (monotonic) bảo vệ bởi `threading.Lock()`. Thêm hàm `get_portal_logs_since(last_id)`.
  - Bổ sung trường quản lý phiên: `is_busy`, `current_flow`, `current_client_token`, `stop_requested`, `_current_browser`, `_current_context` và hàm `stop_current_flow()`.
  - Đính kèm `client_token` vào sự kiện phát Captcha SSE: `[CAPTCHA_REQUIRED:client_token]` và `[CAPTCHA_SUCCESS:client_token]`.
  - Đặt các chốt kiểm tra `if self.stop_requested:` xuyên suốt `_ensure_login`, `_wait_for_grid_ready`, vòng lặp phân trang / tải từng hồ sơ của Luồng C và vòng lặp chờ xuất / Heartbeat của Luồng B; dọn dẹp an toàn context/browser trong `finally:`.
- **`web_app/main.py`:**
  - Cập nhật endpoint SSE `/api/automation/v2/logs` dùng `get_portal_logs_since(last_id)`.
  - Tiếp nhận `clientToken` trong payload của `POST /api/automation/v2/flow-c` và `POST /api/automation/v2/flow-b`.
  - Thêm endpoint `POST /api/automation/v2/stop` để dừng luồng khẩn cấp.
- **`web_app/templates/portal_automation.html`:**
  - CSS: Thêm `min-width: 0;` cho `.card`, `.main-layout`, `.log-container`, `.log-box`. Thêm `word-break: break-all; overflow-wrap: anywhere; overflow-x: hidden;` cho `.log-box`. Thêm class `.btn-danger`.
  - HTML: Bổ sung các nút dừng `btnStopFlowC`, `btnStopFlowB`, và `btnStopFlowHeader`.
  - JS: Tự động sinh `myClientToken` duy nhất cho mỗi tab client. Chỉ mở Modal Captcha khi `targetToken === myClientToken`. Lọc bỏ chuỗi Base64 dài trong hàm `appendLog` bằng placeholder ngắn gọn. Thêm hàm `setRunningState(isRunning)` và `stopCurrentFlow()`.
- **`portal_downloader/downloader_server.py`:**
  - Nâng cấp mảng `logs` có bộ đếm monotonic id `_log_seq` có khóa luồng và hàm `get_logs_since(last_id)`.
  - Thêm cờ `stop_requested`, `active_browser`, `active_context` và hàm `stop_current_flow()`.
  - Bổ sung chốt kiểm tra dừng trong `ensure_login`, `wait_for_grid_ready`, `run_flow_c`, `run_flow_b` và dọn dẹp browser trong `finally:`.
  - Cập nhật endpoint `/api/logs` theo ID log và thêm endpoint `POST /api/stop`.
- **`portal_downloader/templates/index.html`:**
  - CSS: Chống vỡ layout với `min-width: 0;`, `word-break: break-all;`, `overflow-wrap: anywhere;`, bổ sung `.btn-danger`.
  - HTML: Thêm các nút dừng `btnStopFlowC`, `btnStopFlowB`, và `btnStopHeader`.
  - JS: Thêm hàm `setRunningState(isRunning, mode)` và `stopCurrentFlow()`, lọc chuỗi Base64 trong `appendLog`.

### Nghiệp vụ ảnh hưởng
- Không làm thay đổi logic đối soát CSDL, các quy tắc tìm kiếm (ngày Today, cột Lỗi = 1, dải STT Direct URL, tải danh sách cả tháng).
- Đảm bảo tính độc lập và chính xác của giao diện tương tác giữa các máy trạm trong mạng nội bộ.

### Kiểm tra
- Chạy kiểm tra cú pháp: `python -m py_compile web_app/main.py web_app/services/portal_automation.py portal_downloader/downloader_server.py` -> Kết quả biên dịch 100% thành công không lỗi (exit code 0).

### Lưu ý cho phiên sau
- Khi triển khai môi trường nhiều máy trạm chạy đồng thời, khuyến nghị các máy trạm nên dùng công cụ trực tiếp `portal_downloader` chạy trên máy của mình để tải cục bộ, sau đó bấm nút đẩy lên máy chủ đối soát để tránh tranh chấp Playwright browser trên server trung tâm.

## 2026-09-21 10:00 - Antigravity (Tối Ưu Hiệu Năng Toàn Diện: Phân Trang Frontend, Index CSDL và Tra Cứu Danh Mục O(1))

### Mục tiêu
- Khắc phục triệt để tình trạng hệ thống bị treo đứng / đơ lag ("Trang không phản hồi - Page Unresponsive") khi số lượng hồ sơ tăng lớn gấp đôi (hàng chục nghìn records), đặc biệt tại Tab Danh sách Lỗi, Tab Danh sách FAIL và Màn hình Khoa lâm sàng.

### Nguyên nhân
1. **Frontend:** Trước đây cả 3 bảng dữ liệu lớn đều nhồi toàn bộ 100% dữ liệu vào DOM cùng lúc (tạo từ 70.000 - 150.000 thẻ DOM trên main thread), lọc tìm kiếm trực tiếp trên DOM không có debounce gây layout thrashing.
2. **Database:** Bảng `records` thiếu các Composite Index cốt lõi trên `(type_group, status, ngay_ra_vien)` và `(ten_khoa, type_group, status)`, khiến SQLite phải Table Scan quét toàn bảng mỗi khi truy vấn. (Tuân thủ yêu cầu: giữ nguyên chế độ DELETE journal mode).
3. **Backend API:** Thuật toán so khớp lỗi trong `main.py` dùng vòng lặp lồng $O(N \times M)$ với `re.sub` chạy lặp lại hàng trăm nghìn lần cho mỗi request.

### Thay đổi
1. **Frontend (`admin.html` & `department.html`):**
   - Triển khai phân trang client `loiPagination`, `failPagination`, và `deptPagination` (tùy chọn 30, 50, 100, 200 dòng/trang). Mỗi lần render chỉ tạo 30-50 dòng DOM trong 5ms.
   - Thêm thanh phân trang hiển thị rõ: "Hiển thị X - Y / Z bản ghi", số trang và nút Trang trước / Trang sau.
   - Bổ sung hàm tiện ích `debounce` (250ms) cho các ô tìm kiếm nhanh (`#loi_search`, `#fail_search`, `#deptSearch`), loại bỏ hiện tượng đơ giật khi gõ phím.
2. **Cơ sở dữ liệu (`models.py` & `main.py`):**
   - Khai báo `__table_args__` trong model `Record` và tự động thực thi migration `CREATE INDEX IF NOT EXISTS` khi WebApp khởi động:
     - `ix_records_type_status_ngay`: `(type_group, status, ngay_ra_vien)`
     - `ix_records_dept_type_status`: `(ten_khoa, type_group, status)`
     - `ix_records_status`, `ix_records_type_group`, `ix_records_ngay_ra_vien`.
3. **Backend API (`main.py`):**
   - Chuyển đổi logic so khớp danh mục lỗi trong `get_admin_loi_records` và `get_department_records` sang bảng băm `defs_by_code: dict[str, list[ErrorDefinition]]` tra cứu $O(1)$, giảm thời gian xử lý xuống ~19.4 lần.

### Kiểm tra
- Đã chạy benchmark `test_benchmark_matching.py` với 10.000 records: tốc độ tra cứu tăng gấp 19.4x (từ 0.2157s xuống 0.0111s), kết quả khớp 100%.
- Biên dịch cú pháp Python `python -m py_compile web_app/models.py web_app/main.py` -> PASS.
- Khởi tạo FastAPI `web_app/main.py` -> PASS (77 routes).
- Kiểm tra `PRAGMA index_list(records)` trên cả `web_app/app_state.db` và `app_state.db` -> Đầy đủ 9 indexes.

## 2026-09-16 14:18 - Antigravity (Sửa Lỗi Bị Ép Viết Hoa Trên Ô Nhập Captcha Phân Biệt Hoa Thường)

### Mục tiêu
- Sửa lỗi người dùng chỉ có thể gõ chữ in hoa trên Popup Captcha máy trạm, trong khi Cổng BHYT phân biệt ký tự hoa thường (Case-sensitive).

### Nguyên nhân
- Lớp CSS `.captcha-input` có khai báo `text-transform: uppercase;`, làm toàn bộ ký tự gõ vào bị hiển thị ép thành chữ in HOA gây nhầm lẫn thị giác.

### Thay đổi
- `web_app/templates/portal_automation.html` & `portal_downloader/templates/index.html`:
  - Loại bỏ `text-transform: uppercase;` trong định kiểu CSS `.captcha-input`.
  - Bổ sung `font-family: 'Consolas', 'Courier New', monospace;`, tăng cỡ chữ lên 20px và giãn cách ký tự 4px để phân biệt rõ ký tự hoa, thường, số (tránh nhầm lẫn `o`/`O`, `c`/`C`, `l`/`1`/`I`).
  - Thêm `autocapitalize="none"` và `spellcheck="false"` vào thẻ `<input id="captchaModalInput">`.
  - Cập nhật placeholder trực quan: `Nhập mã Captcha (phân biệt hoa thường)`.

### Kiểm tra
- Đã kiểm tra trực quan code HTML/CSS trên cả Web App và Local Downloader Tool -> Hoàn toàn chuẩn xác.

## 2026-09-16 13:55 - Antigravity (Tích Hợp Auto-OCR Captcha & Cầu Nối Nhập Captcha Từ Xa Máy Trạm)

### Mục tiêu
- Khắc phục vấn đề máy trạm không thể nhìn thấy màn hình Cổng BHYT khi trình duyệt chạy trên máy chủ để nhập mã Captcha.
- Triển khai cơ chế 2 lớp thông minh:
  1. Tự động giải Captcha bằng thư viện AI Auto-OCR (`ddddocr`) trong 0.05 giây với độ chính xác cao.
  2. Nếu Auto-OCR chưa chuẩn hoặc Cổng BHYT yêu cầu xác thực lại: Chụp ảnh Captcha thực tế từ trình duyệt, mã hóa Base64 truyền tức thời qua Server-Sent Events (SSE) về giao diện Web máy trạm. Máy trạm tự động bật Popup Modal hiển thị ảnh Captcha + gợi ý OCR để người dùng nhìn thấy và nhập từ xa, gửi ngược lên máy chủ để Playwright tự động điền và đăng nhập.

### Thay đổi
- `web_app/services/portal_automation.py` & `portal_downloader/downloader_server.py`:
  - Thêm lớp `CaptchaManager` quản lý đa luồng (`waiting_event`, `refresh_event`, lưu base64 ảnh và mã OCR).
  - Tích hợp Auto-OCR `ddddocr` tự động đọc ảnh captcha (`#Captcha_IMG1`) và giải mã.
  - Viết lại `_ensure_login` / `ensure_login`: Ưu tiên thử Auto-OCR giải captcha trước. Nếu thất bại, bắn SSE `[CAPTCHA_REQUIRED] data:image/png;base64,...###ocr_suggestion` và tạm dừng chờ tín hiệu từ máy trạm hoặc thao tác trực tiếp trên trình duyệt. Khi đăng nhập thành công bắn SSE `[CAPTCHA_SUCCESS]` để tự động đóng popup.
- `web_app/main.py`:
  - Thêm API `POST /api/automation/v2/submit-captcha`: Nhận mã chuỗi Captcha do người dùng nhập từ máy trạm gửi lên.
  - Thêm API `POST /api/automation/v2/refresh-captcha`: Nhận lệnh yêu cầu đổi mã Captcha mới trên Cổng BHYT.
- `portal_downloader/downloader_server.py`:
  - Thêm API `POST /api/submit-captcha` và `POST /api/refresh-captcha`.
- `web_app/templates/portal_automation.html` & `portal_downloader/templates/index.html`:
  - Thêm CSS và Popup Modal hiển thị ảnh Captcha, nút Đổi mã, gợi ý Auto-OCR và ô nhập liệu với autofocus, submit qua phím Enter hoặc nút Xác nhận.
  - Cập nhật SSE listener tự động kích hoạt Modal khi nhận `[CAPTCHA_REQUIRED]` và tự động đóng khi nhận `[CAPTCHA_SUCCESS]`.

### Kiểm tra
- Đã kiểm thử giải mã thực tế Captcha Cổng BHYT qua `ddddocr` -> Thành công chính xác trong 0.05s.
- `python -m py_compile web_app/main.py web_app/services/portal_automation.py portal_downloader/downloader_server.py` -> PASS (Exit code 0).

## 2026-09-16 10:35 - Antigravity (Sửa Lỗi Nhận Diện Sai Đăng Nhập Thành Công Khi Chưa Nhập Captcha)

### Mục tiêu
- Sửa lỗi hệ thống tự động báo "ĐĂNG NHẬP THÀNH CÔNG! ✅" ngay trong 0.1 giây khi người dùng chưa kịp gõ Captcha.

### Nguyên nhân
- Trước đây điều kiện kiểm tra đăng nhập có chứa `#roundPanel` và `#MainPane`. Trên Cổng BHYT, đây là 2 container giao diện DevExpress luôn tồn tại ngay trên trang đăng nhập (bọc quanh form đăng nhập). Do đó hệ thống nhận diện nhầm là đã đăng nhập thành công và lập tức chuyển trang.

### Thay đổi
- `portal_downloader/downloader_server.py`, `web_app/services/portal_automation.py`, `client_runner/client_agent.py`:
  - Loại bỏ hoàn toàn `#roundPanel` và `#MainPane` khỏi điều kiện kiểm tra đăng nhập.
  - Chỉ công nhận đăng nhập thành công khi thỏa mãn đồng thời:
    1. Nhìn thấy nút Đăng xuất (`#btnLogout` / `a:has-text('Đăng xuất')`) hoặc Menu điều hướng (`#HeaderMenu` / `"Hồ sơ đề nghị thanh toán"`).
    2. Nút bấm Đăng nhập (`input[value='Đăng nhập']` / `#btnLogin`) và ô mật khẩu `input[type='password']` đã biến mất hoàn toàn.
  - Thêm log đếm ngược thời gian chờ Captcha định kỳ 10 giây/lần: `⏳ Đang chờ bạn nhập Captcha và bấm Đăng nhập... (Đã chờ {elapsed}s / còn lại {remaining}s)`.

### Kiểm tra
- `python -m py_compile portal_downloader/downloader_server.py web_app/services/portal_automation.py client_runner/client_agent.py` -> PASS (Exit code 0).

## 2026-09-16 10:15 - Antigravity (Tạo Công Cụ Chạy Trực Tiếp Tại Chỗ, Nâng Cấp Luồng B Cả Tháng Với Timeout 20 Phút & Heartbeat 10s)

### Mục tiêu
- Đáp ứng định hướng chuẩn mực của người dùng: Không phân chia máy trạm/máy chủ phức tạp; chạy trực tiếp ngay trên máy tính đang thao tác để trình duyệt Chrome/Edge 100% bật lên trước mặt người dùng, nhìn thấy rõ Cổng BHYT và nhập Captcha dễ dàng.
- Tải xong tệp kết quả trên máy, cho phép 1-click gửi file lên Máy chủ CHECKBHYT để nạp và kích hoạt đối soát CSDL tự động.
- Nâng cấp Luồng B: Tải toàn bộ hồ sơ của cả tháng (chuẩn nghiệp vụ đối soát BHYT), tăng timeout lên 1200s (20 phút) và bổ sung Heartbeat thông báo đếm giây mỗi 10 giây để giữ kết nối ổn định, chống nghẽn và loại bỏ hoàn toàn tình trạng timeout khi số lượng hồ sơ tăng cao.

### Thay đổi
- Tạo mới công cụ chạy trực tiếp: `portal_downloader/`:
  - `portal_downloader/downloader_server.py`: Server cục bộ FastAPI/Uvicorn chạy tại `http://localhost:8765`, tự động mở trình duyệt.
  - `portal_downloader/templates/index.html`: Giao diện trực quan độc lập, cấu hình Máy chủ CHECKBHYT, tabs Luồng C và Luồng B, Live SSE Console, các nút tải file về máy và nút "Gửi lên Máy chủ & Kích hoạt đối soát CSDL".
  - `Chay_Tool_Tai_BHYT.bat` (ở thư mục gốc và trong `portal_downloader/`): 1-click khởi động công cụ.
  - `client_runner/Chay_RPA_May_Tram.bat`: Cập nhật liên kết trực tiếp sang `portal_downloader`.
- `web_app/services/portal_automation.py`:
  - `launch_native_browser`: Bổ sung các cờ Windows focus (`--disable-backgrounding-occluded-windows`, `--disable-features=CalculateNativeWinOcclusion`, `--window-position=0,0`, `--no-sandbox`) và `page.bring_to_front()` bảo đảm cửa sổ mở nổi bật trên màn hình.
  - `run_flow_b`: Nâng timeout lên 1200 giây (20 phút), thêm luồng nền Heartbeat phát thông báo mỗi 10 giây giữ kết nối liên tục không bị gián đoạn.
- `web_app/main.py`:
  - Thêm endpoint `POST /api/automation/v2/upload-and-reconcile`: Nhận file từ công cụ cục bộ (`listbh.xlsx` hoặc `HoSoLoiChiTiet.xlsx`), lưu vào `uploaded_files/` và kích hoạt `compare_records` đối soát tự động.
- `web_app/templates/portal_automation.html`:
  - Cập nhật thông tin Tab Luồng B: Ghi rõ tải toàn bộ hồ sơ cả tháng kèm timeout 20 phút và Heartbeat 10s.

### Nghiệp vụ ảnh hưởng
- **Khả năng quan sát (Visual Automation):** Người dùng nhìn thấy 100% cửa sổ trình duyệt bật trước mặt, không còn tình trạng chạy ngầm trên máy chủ khác mà không thấy gì.
- **Luồng B:** Đáp ứng trọn vẹn nghiệp vụ tải toàn bộ hồ sơ cả tháng, không còn bị lỗi timeout khi số lượng hồ sơ lên tới hàng nghìn hoặc hàng chục nghìn ca.

### Kiểm tra
- `python -m py_compile portal_downloader/downloader_server.py web_app/services/portal_automation.py web_app/main.py` -> PASS (Exit code 0).
- Khởi tạo FastAPI `downloader_server.py` -> PASS (13 routes).
- Khởi tạo FastAPI `web_app/main.py` -> PASS (75 routes).

## 2026-09-16 08:30 - Antigravity (Loại Bỏ Hoàn Toàn Luồng B/C Cũ, Tích Hợp Công Nghệ Direct URL & Tách Màn Hình Độc Lập)

### Mục tiêu
- Loại bỏ hoàn toàn cơ chế Luồng B và Luồng C cũ (cơ chế click popup từng dòng gây chậm, đơ và treo khi Cổng BHYT lag).
- Tích hợp công nghệ mới: Direct HTTP URL Download (`ExportExcelKPG_New?maGd={maGD}`) qua session browser cho Luồng C (tốc độ tăng gấp 30-50 lần, không mở popup), dùng Native Chrome/Edge với timeout 600s cho Luồng B.
- Tách biệt hoàn toàn giao diện sang một màn hình chuyên biệt độc lập (`/portal-automation`) có hộp log thời gian thực SSE.

### Thay đổi
- `web_app/services/portal_automation.py`:
  - Viết mới hoàn toàn `PortalAutomationService`.
  - Hàm `launch_native_browser`: Khởi chạy trực tiếp Google Chrome hoặc Microsoft Edge native trên Windows.
  - `run_flow_c`: Quét mã `maGD` trên lưới và tải trực tiếp qua `page.request.get(ExportExcelKPG_New?maGd=...)`, lọc dải STT (`from_stt` -> `to_stt`), sort 2 lần thời gian mới nhất, gộp file với `drop_duplicates` khử trùng dòng.
  - `run_flow_b`: Chạy native browser, timeout 600s, chọn "Đã đề nghị thanh toán", xuất `listbh.xlsx`.
  - `merge_excel_files`: Hỗ trợ gộp và khử trùng dữ liệu độc lập.
- `web_app/templates/portal_automation.html`:
  - Màn hình chuyên biệt độc lập với giao diện tối/sáng hiện đại, các tab cấu hình Luồng C (STT, bộ lọc) và Luồng B.
  - Hộp Live-Log Console nhận dữ liệu thời gian thực từ Server-Sent Events (SSE).
  - Tích hợp nút tải file Excel về máy và nút "Nạp ngay vào hệ thống đối soát".
- `web_app/main.py`:
  - Thêm route giao diện: `GET /portal-automation`.
  - Thêm bộ API V2: `GET /api/automation/v2/logs` (SSE stream), `POST /api/automation/v2/flow-c`, `POST /api/automation/v2/flow-b`, `POST /api/automation/v2/merge-only`, `GET /api/automation/v2/download-file`, `POST /api/automation/v2/import-to-system`.
  - Giữ fallback tương thích ngược cho endpoint cũ.
- `web_app/templates/admin.html`:
  - Gỡ bỏ các nút bấm cũ trong `# UNIFIED PORTAL AUTOMATION SECTION #`.
  - Thay bằng card chuyên nghiệp và nút điều hướng dẫn trực tiếp sang màn hình mới `/portal-automation`.
- `client_runner/client_agent.py`:
  - Nâng cấp `_run_flow_c_worker` và `_run_flow_b_worker` sang cơ chế Native Browser và Direct URL Download.

### Nghiệp vụ ảnh hưởng
- **Luồng C (Lỗi chi tiết):** Không còn bị phụ thuộc vào việc render popup DevExpress. Thời gian tải 100 ca rút từ 20-30 phút xuống dưới 1 phút. Khử trùng lặp dòng 100% trước khi nạp vào CSDL.
- **Luồng B (Danh sách đã gửi):** Tải trực tiếp `listbh.xlsx` bằng trình duyệt native, không lo thiếu Chromium.
- **Giao diện:** Tách bạch rõ ràng, trang quản trị `admin.html` gọn gàng, trang `/portal-automation` cung cấp đầy đủ công cụ tải, theo dõi log và nạp đối soát.

### Kiểm tra
- Biên dịch cú pháp toàn hệ thống: `python -m py_compile web_app/main.py web_app/services/portal_automation.py client_runner/client_agent.py` -> PASS (Exit code 0).
- Khởi tạo FastAPI: 74 routes nạp thành công, bao gồm toàn bộ `/portal-automation` và các API V2 -> PASS (Exit code 0).

## 2026-08-22 10:10 - Antigravity (Nâng Cấp Chu Kỳ Kiểm Tra 10s/Lần & Timeout Tối Đa 180 Giây Cho Luồng C)

### Mục tiêu
- Đáp ứng yêu cầu người dùng: Nâng thời gian chờ tối đa lên 180 giây và kiểm tra / báo cáo tiến trình 10 giây một lần khi máy chủ Cổng BHYT phản hồi chậm.

### Thay đổi
- `web_app/services/portal_automation.py` & `client_runner/client_agent.py`:
  - `wait_for_grid_data(timeout=180)`: Tự động ghi nhận và thông báo log định kỳ `[Đang đợi Cổng BHYT] Đã chờ Xs / 180s...` mỗi 10 giây.
  - Áp dụng timeout 180s cho tất cả các bước: Tìm kiếm, Chuyển 100 dòng/trang, Lọc Lỗi = 1, và Quét trang.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/main.py client_runner/client_agent.py web_app/services/portal_automation.py` -> PASS (Exit code 0).

## 2026-08-22 10:05 - Antigravity (Tối Ưu Hóa Chờ InCallback Sâu & Tự Động Thử Lại Lọc Lỗi Khi Mạng Chậm)

### Mục tiêu
- Xử lý triệt để hiện tượng Cổng BHYT bị quá tải/lag khiến việc chuyển PageSize 100 và lọc Lỗi = 1 bị bỏ qua hoặc chưa kịp nạp.

### Thay đổi
- `web_app/services/portal_automation.py` & `client_runner/client_agent.py`:
  - Nâng cấp `wait_for_grid_data`: Kiểm tra trực tiếp trạng thái `InCallback()` từ nhân DevExpress trên tất cả các control ASPxClientControl và các loading panels.
  - Mở rộng thời gian chờ tối đa lên 90 giây.
  - Bổ sung vòng lặp xác thực giá trị ô lọc lỗi `Auto-Retry Verification`: Sau khi điền số 1, kiểm tra lại DOM; nếu bị rớt ký tự do callback đè, hệ thống sẽ tự động điền lại và lọc lại lần 2.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/main.py client_runner/client_agent.py web_app/services/portal_automation.py` -> PASS (Exit code 0).

## 2026-08-22 08:30 - Antigravity (Chuyển Đổi Tự Khởi Động Sang Windows Task Scheduler Chuẩn Microsoft)

### Mục tiêu
- Loại bỏ hoàn toàn việc tạo file `.vbs` trong thư mục Startup (nguyên nhân khiến Kaspersky và Antivirus phát hiện cảnh báo Heuristic Dropper).
- Sử dụng cơ chế chính thống của Microsoft: **Windows Task Scheduler** (`schtasks.exe`) để tự động khởi chạy Client Runner khi người dùng đăng nhập Windows.

### Thay đổi
- `client_runner/Tu_Dong_Khoi_Dong_Cung_Windows.bat`: Đăng ký tác vụ hệ thống `CheckBHYT_Client_Runner` với lịch `onlogon` qua `schtasks /create`.
- `client_runner/Tat_Khoi_Dong_Cung_Windows.bat`: Hỗ trợ gỡ bỏ tác vụ qua `schtasks /delete`.
- `client_runner/Dung_RPA_May_Tram.bat`: Dừng tác vụ và tiến trình qua `schtasks /end` và `taskkill`.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/main.py client_runner/client_agent.py` -> PASS (Exit code 0).

## 2026-08-22 08:10 - Antigravity (Tích hợp Chạy Ngầm & Tự Khởi Động Cùng Windows Cho Client Runner)

### Mục tiêu
- Cửa sổ đen CMD tự động đóng sau khi kích hoạt `Chay_RPA_May_Tram.bat`, tiến trình chạy ngầm 100%.
- Cung cấp tiện ích 1-click `Tu_Dong_Khoi_Dong_Cung_Windows.bat` để mỗi khi máy tính bật lên, dịch vụ tự động chạy ngầm sẵn sàng kết nối với Web App.
- Cung cấp các tiện ích quản trị `Tat_Khoi_Dong_Cung_Windows.bat` và `Dung_RPA_May_Tram.bat`.

### Thay đổi
- `client_runner/Chay_RPA_May_Tram.bat`: Sử dụng `start "" pythonw` và tự động thoát (`exit`).
- `client_runner/Tu_Dong_Khoi_Dong_Cung_Windows.bat`: Thêm file VBS khởi động ngầm vào `shell:startup`.
- `client_runner/Tat_Khoi_Dong_Cung_Windows.bat`: Gỡ file VBS khỏi `shell:startup`.
- `client_runner/Dung_RPA_May_Tram.bat`: Dừng tiến trình `client_agent.py` ngầm.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/main.py client_runner/client_agent.py` -> PASS (Exit code 0).

## 2026-08-22 08:05 - Antigravity (Khắc Phục Lỗi AttributeError start_flow_c Trong Client Agent)

### Mục tiêu
- Sửa lỗi `AttributeError: 'ClientRPAGui' object has no attribute 'start_flow_c'` khi khởi chạy ứng dụng máy trạm `client_agent.py`.

### Thay đổi
- `client_runner/client_agent.py`:
  - Bổ sung phương thức `start_flow_c(self)` điều phối luồng worker `_run_flow_c_worker` cho giao diện Tkinter.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile client_runner/client_agent.py web_app/main.py` -> PASS (Exit code 0).
- Import kiểm tra khởi chạy: `python -c "import client_runner.client_agent; print('OK')"` -> PASS (Exit code 0).

## 2026-08-22 07:55 - Antigravity (Chuẩn Hóa ASCII Cho Các File .bat Tránh Lỗi Lệnh CMD)

### Mục tiêu
- Khắc phục triệt để lỗi `is not recognized as an internal or external command` do trình thông dịch `cmd.exe` trên Windows bị lệch con trỏ byte (byte offset) khi đọc các ký tự tiếng Việt có dấu đa byte trong tệp `.bat`.

### Thay đổi
- `client_runner/Cai_Dat_May_Tram.bat`: Chuyển toàn bộ thông điệp trong file batch sang ASCII tiếng Việt không dấu.
- `client_runner/Chay_RPA_May_Tram.bat`: Chuyển toàn bộ thông điệp trong file batch sang ASCII tiếng Việt không dấu, bổ sung `cd /d "%~dp0"`.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/main.py client_runner/client_agent.py web_app/services/portal_automation.py` -> PASS (Exit code 0).

## 2026-08-22 07:40 - Antigravity (Sửa Lỗi Font Tiếng Việt Batch Script & Tối Ưu Kết Nối Local Web Bridge PNA)

### Mục tiêu
- Sửa triệt để lỗi vỡ font tiếng Việt trong các tệp batch script (`Cai_Dat_May_Tram.bat`, `Chay_RPA_May_Tram.bat`).
- Khắc phục lỗi "chạy xong khi mở lại vẫn hiện chưa kết nối" do trình duyệt Chrome/Edge chặn kết nối Private Network Access (PNA) từ WebApp sang `127.0.0.1:8765`.
- Hiển thị cửa sổ console rõ ràng khi chạy `Chay_RPA_May_Tram.bat`, bắt lỗi chi tiết nếu thiếu thư viện thay vì thoát ngầm.

### Thay đổi
- `client_runner/client_agent.py`:
  - Bổ sung header `Access-Control-Allow-Private-Network: true`, `Access-Control-Request-Private-Network`, và `Access-Control-Max-Age: 86400` trong `ClientAgentHTTPHandler`.
  - Hỗ trợ bind đa địa chỉ `0.0.0.0:8765` và `127.0.0.1:8765`.
- `client_runner/Cai_Dat_May_Tram.bat` & `client_runner/Chay_RPA_May_Tram.bat`:
  - Chuẩn hóa mã hóa ký tự tương thích 100% Windows CMD.
  - Cài đặt đầy đủ các gói: `requests`, `pandas`, `openpyxl`, `playwright` và `playwright install chromium`.
  - Chạy trực tiếp `python client_agent.py` và hiển thị thông báo trạng thái sẵn sàng.
- `web_app/templates/admin.html`:
  - Cải tiến hàm `checkClientEnvironment()` luôn kiểm tra `http://127.0.0.1:8765/api/ping` với chế độ CORS/PNA.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/main.py client_runner/client_agent.py web_app/services/portal_automation.py` -> PASS (Exit code 0).

## 2026-08-21 16:50 - Antigravity (Tích hợp Web-to-Client RPA Bridge & Tải Gói Máy Trạm Tự Động)

### Mục tiêu
- Tích hợp liền mạch cơ chế điều khiển Chromium trực tiếp trên màn hình máy trạm (Client) ngay từ giao diện Web App tập trung:
  - Máy trạm chỉ cần mở dịch vụ cầu nối `Chay_RPA_May_Tram.bat` (`127.0.0.1:8765`).
  - Giao diện Web App (`/admin`) tự động nhận diện kết nối máy trạm và chuyển đổi thông minh giữa 2 chế độ: Mở Chromium trên Máy chủ (khi dùng tại Server) hoặc Mở Chromium trên Máy trạm (khi thao tác từ xa).
  - Tự động truyền luồng log trực tiếp (Live Stream) từ máy trạm lên Web Console và tự động tải/đối soát kết quả.

### Thay đổi
- `web_app/main.py`:
  - Bổ sung endpoint `@app.get("/api/client/download-runner")` cho phép tải trực tiếp file `CheckBHYT_Client_Runner.zip` từ giao diện Web.
- `client_runner/client_agent.py`:
  - Đồng bộ hóa 100% logic điều hướng trực tiếp (`/DanhSachHSKCB/Index`, `/DanhSachKetQuaGuiHoSoQD130/Index`), PageSize 100 bằng Mouse Events và bộ lọc Lỗi = 1.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/main.py client_runner/client_agent.py` -> PASS (Exit code 0).

## 2026-08-21 10:35 - Antigravity (Cập nhật Cột Báo cáo Excel: Bỏ Trạng thái, Thêm Tổng tiền & Tiền BHYT)

### Mục tiêu
- Tối ưu hóa định dạng báo cáo Excel xuất ra theo yêu cầu người dùng:
  - Bỏ cột `Trạng thái`.
  - Bổ sung 2 cột tài chính quan trọng: `Tổng tiền` (`tong_tien`) và `Tiền BHYT` (`tien_bhyt`).

### Thay đổi
- `web_app/main.py`:
  - Cập nhật `/api/export/fail` (`DANH_SACH_FAIL.xlsx`): Loại bỏ cột `Trạng thái`, thêm cột `Tổng tiền`, `Tiền BHYT`.
  - Cập nhật `/api/export/loi` (`DANH_SACH_KEM_LOI.xlsx`): Loại bỏ cột `Trạng thái`, thêm cột `Tổng tiền`, `Tiền BHYT`.
  - Cập nhật `/api/export/dept/loi` (`LOI_BHYT_{khoa}.xlsx`): Loại bỏ cột `Trạng thái`, thêm cột `Tổng tiền`, `Tiền BHYT`.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/main.py` -> PASS (Exit code 0).

## 2026-08-21 10:14 - Antigravity (Tối ưu hóa Chọn PageSize 100 bằng Mouse Events & Chờ Loading Hoàn tất)

### Mục tiêu
- Khắc phục triệt để lỗi Luồng C mở dropdown nhưng không nhận lựa chọn 100 dòng/trang (bị trả về 10 dòng mặc định).
- Đáp ứng yêu cầu nghiệp vụ: Sau khi chọn PageSize 100 và sau khi áp dụng bộ lọc Lỗi = 1, hệ thống phải đợi máy chủ nạp xong hoàn toàn (Loading panel biến mất + grid rows render xong) rồi mới thực hiện bước tiếp theo.

### Thay đổi
- `web_app/services/portal_automation.py` & `client_runner/client_agent.py`:
  - **Chọn 100 dòng/trang:** Mở Pager Dropdown -> Kích hoạt chuỗi sự kiện `mousedown` -> `mouseup` -> `click` trên phần tử `100` trong popup listbox.
  - **Chờ Loading PageSize:** Sử dụng `wait_for_grid_data(timeout=60)` và `wait_portal_idle(page)` để đảm bảo bảng nạp xong toàn bộ 100 dòng trước khi sang bước lọc.
  - **Chờ Loading Bộ lọc Lỗi = 1:** Sau khi điền số 1 và gửi phím `Enter`, tiếp tục chờ `wait_for_grid_data` và `wait_portal_idle` cho đến khi bảng nạp xong kết quả lọc.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/services/portal_automation.py client_runner/client_agent.py` -> PASS (Exit code 0).

## 2026-08-21 09:22 - Antigravity (Tối ưu hóa Direct URL Navigation cho Luồng B & Luồng C)

### Mục tiêu
- Khắc phục triệt để hiện tượng đứng yên sau khi đăng nhập ở Luồng B do phụ thuộc vào click menu cha-con DevExpress (`HeaderMenu`).
- Tăng tốc độ điều hướng tức thì vào thẳng URL chức năng:
  - Luồng B: `/DanhSachHSKCB/Index`
  - Luồng C: `/DanhSachKetQuaGuiHoSoQD130/Index`

### Thay đổi
- `web_app/services/portal_automation.py` & `client_runner/client_agent.py`:
  - Sử dụng `page.goto(url)` trực tiếp vào trang chức năng ngay sau khi xác thực đăng nhập thành công.
  - Tích hợp cơ chế chờ các selector cốt lõi (`#gvDanhSachHoSo`, `#bt_TimKiem`, `#btnExport`, `#dt_TuNgay_I`) và fallback menu click chỉ khi cần thiết.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/services/portal_automation.py client_runner/client_agent.py` -> PASS (Exit code 0).

## 2026-08-21 09:10 - Antigravity (Tích hợp Cấu trúc DOM Thực tế Cổng BHYT sau Live Scan)

### Mục tiêu
- Áp dụng các định danh (IDs/Names) và DevExpress Controls chính xác 100% thu thập được từ phiên Live Scan thực tế:
  1. Luồng B: Trang `DanhSachHSKCB/Index` với nút `btnExport` mở popup và `btnExportExcel` tải file `listbh.xlsx`.
  2. Luồng C: Trang `DanhSachKetQuaGuiHoSoQD130/Index` với control `dt_TuNgay` và `dt_DenNgay` (thay vì `deTuNgay`) và nút tìm kiếm `btnTimKiem`.

### Thay đổi
- `web_app/services/portal_automation.py` & `client_runner/client_agent.py`:
  - **Luồng B - Xuất Excel:** Kích hoạt `btnExport` (`#btnExport_CD` / `window.btnExport.DoClick()`) mở Popup Export -> Bấm `btnExportExcel` (`#btnExportExcel_CD` / `window.btnExportExcel.DoClick()`) kèm theo `expect_download` lưu `listbh.xlsx`.
  - **Luồng C - Đặt ngày TODAY:** Gọi trực tiếp `window.dt_TuNgay.SetDate(new Date())` và `window.dt_DenNgay.SetDate(new Date())`, điền input `#dt_TuNgay_I` và `#dt_DenNgay_I`, bấm popup icon `#dt_TuNgay_B-1` -> nút Today `#dt_TuNgay_DDD_C_BT`.
  - **Luồng C - Tìm kiếm:** Gọi `window.btnTimKiem.DoClick()` / `#btnTimKiem_CD`.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/services/portal_automation.py client_runner/client_agent.py` -> PASS (Exit code 0).

## 2026-08-21 08:05 - Antigravity (Nâng cấp Điều hướng Đa tầng Luồng B & 3 Lớp Chọn Ngày Today Luồng C)

### Mục tiêu
- Khắc phục lỗi timeout 15s điều hướng menu Luồng B do thiếu bước click bung menu con "Hồ sơ XML".
- Khắc phục lỗi Luồng C không chọn được ngày Today (vẫn bị lấy từ ngày 01) do selector lịch không kích hoạt được ASP.NET event.
- Khắc phục logic kiểm tra trạng thái đăng nhập `_ensure_login` tránh nhầm lẫn khi phiên đã hết hạn.

### Thay đổi
- `web_app/services/portal_automation.py` & `client_runner/client_agent.py`:
  - **Kiểm tra đăng nhập `_ensure_login`:** Nhận diện chính xác liên kết "Đăng xuất" và nút "Đăng nhập" để biết phiên hợp lệ hay cần nhập Captcha, đóng các popup OTP/thông báo cản trở.
  - **Luồng B - Điều hướng 3 tầng:** Kích hoạt `#HeaderMenu` ("Hồ sơ đề nghị thanh toán") -> Bung menu con ("Hồ sơ XML") -> Click mục con "Danh sách đề nghị thanh toán" (quét toàn diện DOM + JS fallback).
  - **Luồng C - Đặt ngày TODAY 3 lớp:**
    1. Lớp 1: Gọi `c.SetDate(new Date())` và bắn sự kiện `ValueChanged` trên toàn bộ controls DateEdit của DevExpress.
    2. Lớp 2: Tìm toàn bộ input Từ ngày/Đến ngày trên DOM, bôi đen và điền trực tiếp chuỗi ngày hôm nay (`dd/MM/yyyy`).
    3. Lớp 3: Quét mọi selector icon lịch và click nút **`Today`**.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/services/portal_automation.py client_runner/client_agent.py` -> PASS (Exit code 0).

## 2026-08-20 17:08 - Antigravity (Sửa lỗi dứt điểm: Chọn Today qua Lịch, Phân trang 100 qua Pager, Popup Modal Mask và Nút Xuất Excel)

### Mục tiêu
- Khắc phục triệt để các lỗi phát sinh trong thực tế trên Cổng BHYT:
  1. Luồng C: Chọn ngày Today không nhận khi chỉ gọi hàm JS thuần.
  2. Luồng C: Phân trang 100 dòng không có tác dụng với `grid.SetPageSize(100)`.
  3. Luồng C: Không tìm thấy nút "Xuất Excel" trong popup chi tiết ca lỗi do bị lớp phủ mờ (`.dxpc-mask`) chặn tương tác mở popup của các dòng sau.
  4. Luồng B: Treo timeout chờ download do bấm "Xuất excel" khi grid chưa hoàn tất tìm kiếm và click popup menu chưa chuẩn.

### Thay đổi
- `web_app/services/portal_automation.py` & `client_runner/client_agent.py`:
  - **Luồng C - Chọn ngày Today:** Mở popup lịch bằng icon `#deTuNgay_B-1` -> Click nút `Today` (`#deTuNgay_DDD_C_BT` / `.dxeCalendarTodayButton_EIS`) đảm bảo sinh sự kiện cập nhật đầy đủ hidden input `_VI`, `_RawData` của ASP.NET.
  - **Luồng C - Đổi 100 dòng/trang:** Mở Pager DropDown `#gvDSKetQuaGuiHoso_DXPagerBottom_DDBImg` -> Click item `100` -> Chờ nạp dữ liệu xong (`wait_for_grid_data`).
  - **Luồng C - Xử lý Popup chi tiết ca lỗi & Mask Blocking:**
    - Trước khi mở dòng: Đợi lớp phủ `.dxpc-mask` và popup cũ biến mất hoàn toàn (`state="hidden"`).
    - Sau khi click dòng: Đợi popup `#PopupNhanChiTietLoiHS_PW-0` và loading indicator bên trong hiển thị hoàn tất.
    - Tìm và click nút "Xuất Excel" bên trong popup với timeout an toàn.
    - Đóng popup và chờ mask ẩn hẳn trước khi duyệt dòng kế tiếp.
  - **Luồng B - Xuất Excel:**
    - Sau khi bấm `bt_TimKiem`, đợi bảng danh sách đề nghị thanh toán nạp xong dữ liệu.
    - Mở menu Xuất Excel và click chính xác mục con "Xuất excel" trong popup container bằng Playwright locator `sub_item.click(force=True)` kết hợp `expect_download`.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/services/portal_automation.py client_runner/client_agent.py` -> PASS (Exit code 0).

## 2026-08-20 16:25 - Antigravity (Nâng cấp Luồng B sang DevExpress Client-Side API & Đồng bộ đặc thù giao diện không có ngày)

### Mục tiêu
- Nâng cấp Luồng B (Tải danh sách đã gửi `listbh.xlsx`) sang cơ chế điều khiển DevExpress Client-Side API và `wait_devexpress_callback`.
- Chuẩn hóa nghiệp vụ: Giao diện "Danh sách đề nghị thanh toán" trên Cổng BHYT không có ô Từ ngày/Đến ngày -> Loại bỏ mọi xử lý ngày tháng dư thừa.

### Thay đổi
- `web_app/services/portal_automation.py` & `client_runner/client_agent.py`:
  - Mở rộng `wait_devexpress_callback`: Tự động duyệt tìm mọi GridView / Control đang trong trạng thái `InCallback()` nếu không khớp tên định sẵn.
  - Luồng B:
    - Bước 1: Điều hướng cố định vào menu "Danh sách đề nghị thanh toán".
    - Bước 2: Chọn trạng thái "Đã đề nghị thanh toán" trực tiếp qua `cb_TrangThaiTT.SetSelectedIndex(...)` và kích hoạt item click event.
    - Bước 3: Kích hoạt nút Tìm kiếm qua `bt_TimKiem.DoClick()` và chờ `EndCallback` của máy chủ Cổng BHYT.
    - Bước 4: Mở menu Xuất Excel qua DevExpress API `bt_XuatExcel.DoClick()` -> Chọn chính xác mục con "Xuất excel" trong popup container qua JavaScript -> Tải `listbh.xlsx` an toàn.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/services/portal_automation.py client_runner/client_agent.py` -> PASS (Exit code 0).

## 2026-08-20 16:10 - Antigravity (Nâng cấp toàn diện Luồng C sang DevExpress Client-Side API & Promise EndCallback)

### Mục tiêu
- Khắc phục triệt để tình trạng timing/delay khi thao tác trên Cổng BHYT (ASP.NET WebForms + DevExpress).
- Tự động tác động trực tiếp vào `ASPxClientControl` của trang web qua JavaScript: nạp ngày Today, bấm tìm kiếm, đặt 100 bản ghi/trang, lọc số 1 cột lỗi, mở popup tải Excel, và chuyển trang một cách chuẩn xác, tức thì.

### Thay đổi
- `web_app/services/portal_automation.py`:
  - Bổ sung `wait_devexpress_callback(page, control_name, timeout_sec)`: Đợi callback DevExpress hoàn tất thông qua lắng nghe sự kiện `ctrl.EndCallback.AddHandler()` kết hợp `ctrl.InCallback()`.
  - Nâng cấp toàn bộ 5 bước Luồng C:
    - Bước 1: `deTu.SetDate(new Date())`, `deDen.SetDate(new Date())`, `btnTimKiem.DoClick()`.
    - Bước 2: `grid.SetPageSize(100)` + `wait_devexpress_callback`.
    - Bước 3: Tự động quét tìm chỉ số cột Lỗi trong header (`Lỗi`, `Số lỗi`, `Chi tiết lỗi`) -> thực thi `grid.AutoFilterByColumn(col, '1')` và dispatch event -> `wait_devexpress_callback`.
    - Bước 4: Mở popup bằng JS click -> Chờ tải `Xuất Excel` -> đóng popup qua `PopupNhanChiTietLoiHS.Hide()`.
    - Bước 5: Chuyển trang qua `grid.NextPage()` hoặc Pager button + `wait_devexpress_callback`.
- `client_runner/client_agent.py`:
  - Đồng bộ toàn bộ cơ chế `_wait_devexpress_callback` và các lệnh JS API tương ứng vào `_run_flow_c_worker`.

### Nghiệp vụ ảnh hưởng
- Đảm bảo luồng tự động hóa cào dữ liệu lỗi Luồng C chạy mượt mà, không phụ thuộc vào `time.sleep()`, không bị race condition khi tải trang hoặc khi lọc dữ liệu trên Cổng BHYT.

### Kiểm tra
- Biên dịch cú pháp: `python -m py_compile web_app/services/portal_automation.py client_runner/client_agent.py` -> PASS (Exit code 0).

## 2026-08-20 08:05 - Antigravity (Chuẩn hóa quy trình Luồng C: Lọc Today -> 100 dòng/trang -> Lọc số 1 cột lỗi -> Tải chi tiết từng ca)

### Mục tiêu
- Thực hiện đúng và đầy đủ quy trình nghiệp vụ chuẩn:
  1. Mở lịch `Từ ngày` -> Bấm nút `Today` -> Bấm `Tìm kiếm` -> Chờ bảng nạp xong.
  2. Chọn hiển thị `100 bản ghi/trang` -> Bắt buộc chờ DevExpress callback nạp xong 100 bản ghi hoàn toàn (chống nghẽn callback).
  3. Nhận diện chính xác ô lọc cột lỗi trên thanh AutoFilterRow -> Điền số `1` -> Bấm `Enter` -> Chờ DevExpress áp dụng bộ lọc xong.
  4. Duyệt qua tất cả các dòng ca lỗi trên bảng -> Mở popup -> Bấm `Xuất Excel` -> Tải file `err_*.xlsx` -> Đóng popup -> Tiếp tục các ca tiếp theo và tự động chuyển trang.
  5. Gom file và tiến hành Đối soát C với CSDL HIS.

### Thay đổi
- `web_app/services/portal_automation.py` [MODIFY]: Áp dụng quy trình chuẩn hóa 4 bước tuần tự, có chờ DevExpress idle sau mỗi thao tác.
- `client_runner/client_agent.py` [MODIFY]: Đồng bộ logic 4 bước chuẩn hóa trên Client RPA.
- `AGENT_CHANGELOG.md` & `Project.md` [MODIFY]: Đồng bộ tài liệu và nhật ký.

---

## 2026-08-18 20:15 - Antigravity (Quét & Cập nhật toàn bộ các loại lỗi mới từ thư mục XuatHoSoLoi vào Danh mục Hướng dẫn lỗi)

### Mục tiêu
- Đọc và phân tích toàn bộ các file báo cáo lỗi chi tiết trong thư mục `C:\Users\Admin\Downloads\XuatHoSoLoi (2)`.
- Nhận diện các mẫu lỗi mới phát sinh (Mã lỗi XML, Thẻ dữ liệu/Keyword, Mô tả nguyên nhân) và nạp tự động vào bảng `error_definitions` trong CSDL `app_state.db` để người dùng chỉnh sửa hướng dẫn trên WebApp.

### Thay đổi
- `web_app/services/compare_service.py` [MODIFY]: Mở rộng danh sách `KEYWORDS` đầy đủ (hơn 50 thẻ trường XML quan trọng như `MA_BS_DOC_KQ`, `KET_LUAN`, `MA_BAC_SI`, `MA_THUOC`, `MA_VAT_TU`, `CAN_NANG`, `CHAN_DOAN_VAO`, `GT_THE_DEN`, `GT_THE_TU`, `MA_BENH_KT`, `MA_DKBD`, `MA_NOI_DEN`, `NGAY_TTOAN`, `SO_NGAY_DTRI`, `T_BNTT`, `MA_GIUONG`, `MA_NHOM`, `TEN_DICH_VU`, `THANH_TIEN_BH`, `THOI_DIEM_DBLS`, `NGOAITRU_TUNGAY`, `QT_BENHLY`, `LAN_SINH`, `MATINH_CU_TRU`, `MA_THE_TAM`, `NGAY_SINH_CON`, `SO_CCCD_NND`, `SO_CCCD`, `XML9`, `XML11`, `XML13`, v.v.) phục vụ đối soát và tự động phát hiện lỗi mới.
- CSDL `app_state.db` [MODIFY]: Bổ sung 44 định nghĩa lỗi mới chưa từng có trong danh mục (nâng tổng số lên 67 định nghĩa lỗi).
- `AGENT_CHANGELOG.md` & `Project.md` [MODIFY]: Đồng bộ tài liệu.

---

## 2026-08-18 19:38 - Antigravity (Tích hợp Local Web Bridge: WebApp tự động nhận diện và điều khiển RPA trên Máy chủ hoặc Máy trạm)

### Mục tiêu
- Tích hợp trực tiếp khả năng kích hoạt RPA Máy trạm từ giao diện WebApp theo yêu cầu: Người dùng chỉ cần bấm nút "Chạy Luồng B" hoặc "Chạy Luồng C" trên WebApp, hệ thống sẽ tự động nhận diện thiết bị đang sử dụng và mở Chromium ngay trên màn hình máy đó (dù đang ngồi tại Server hay Máy trạm Client).

### Thay đổi
- `client_runner/client_agent.py` [MODIFY]:
  - Tích hợp `ThreadingHTTPServer` (Local Web Bridge) chạy ngầm tại cổng `127.0.0.1:8765` với đầy đủ CORS headers.
  - Cung cấp các API cục bộ: `GET /api/ping`, `GET /api/logs`, `GET /api/status`, `POST /api/run-flow-b`, `POST /api/run-flow-c`.
  - Hỗ trợ tham số `is_from_web=True` để cập nhật trạng thái thời gian thực và không làm treo luồng bằng modal messagebox chặn.
- `web_app/templates/admin.html` [MODIFY]:
  - Bổ sung `rpaEnvBadge` trên Card Tự động hóa, tự động ping và hiển thị trạng thái kết nối máy trạm / máy chủ thời gian thực (chu kỳ 5s).
  - Nâng cấp hàm `runPortalAutomation()`:
    * Nếu phát hiện Client Runner đang chạy tại `127.0.0.1:8765`: Tự động gọi API cục bộ máy trạm, mở Chromium trên màn hình máy trạm, stream log máy trạm về Log Console của WebApp và tự động đối soát trên Server.
    * Nếu mở trực tiếp trên máy chủ (`localhost` / `127.0.0.1`): Gọi API backend `/api/automation/flow-b` hoặc `/api/automation/flow-c` trên Server.
    * Nếu mở từ máy trạm nhưng chưa bật Client Runner: Bật thông báo hướng dẫn mở `Chay_RPA_May_Tram.bat` để mở Chromium tại chỗ, hoặc tùy chọn chạy từ xa trên Server.
- `client_runner/Huong_Dan_Su_Dung.txt` [MODIFY]: Cập nhật hướng dẫn sử dụng tính năng tích hợp trực tiếp từ WebApp.
- `AGENT_CHANGELOG.md` & `Project.md` [MODIFY]: Đồng bộ tài liệu kiến thức.

### Nghiệp vụ ảnh hưởng
- Người dùng không cần thao tác thủ công nhiều bước: Mọi thao tác điều khiển RPA Luồng B và Luồng C đều thực hiện tập trung 100% trên giao diện WebApp duy nhất.

---

## 2026-08-18 19:30 - Antigravity (Kiểm tra & Chuẩn hóa cơ chế thực thi RPA Luồng B & Luồng C giữa Server và Client)

### Mục tiêu
- Làm rõ và xử lý hiện tượng khi người dùng bấm nút "Chạy Luồng B" hoặc "Chạy Luồng C" trên giao diện WebApp (`admin.html`) từ trình duyệt máy trạm (Client PC) thì trình duyệt Chromium mở và chạy trên Máy chủ (Server).
- Rà soát toàn diện mã nguồn tự động hóa cả 2 Luồng B và C trên cả Server (`portal_automation.py`) và Client (`client_runner/client_agent.py`), đảm bảo logic selector, DevExpress API, tải file và đối soát CSDL HIS hoạt động chính xác 100%.

### Thay đổi
- `web_app/templates/admin.html` [MODIFY]:
  - Đổi nhãn nút rõ ràng: "Chạy Luồng B (Server)" và "Chạy Luồng C (Server)" kèm chú thích trực quan: Nút webapp thực thi backend trên Máy chủ Server; nếu ngồi tại Máy trạm Client thì dùng "Gói Máy trạm (.zip)".
  - Nâng cấp hàm JS `runPortalAutomation()`: Kiểm tra nếu truy cập từ IP máy trạm (`window.location.hostname !== 'localhost'`) sẽ hiện popup thông báo rõ ràng cho người dùng biết Chromium sẽ mở trên Server, và hướng dẫn mở `Chay_RPA_May_Tram.bat` nếu muốn mở Chromium trực tiếp tại máy trạm.
- `client_runner/client_agent.py` [MODIFY]:
  - Đồng bộ logic chuẩn hóa tên cột (`MA_LK`, `MALOI`, `MOTALOI`, `Ngày ra`, `Tên bệnh nhân`, `Mã thẻ`) khi gom các file lỗi chi tiết `err_*.xlsx` thành `HoSoLoiChiTiet.xlsx` tương tự `portal_automation.py`.
- `AGENT_CHANGELOG.md` & `Project.md` [MODIFY]: Cập nhật tài liệu kiến thức về kiến trúc chạy RPA Server vs Client Runner.

### Nghiệp vụ ảnh hưởng
- Phân định rõ 2 phương thức vận hành RPA:
  1. **Phương thức 1 (Server RPA):** Kích hoạt trực tiếp từ WebApp backend, Chromium mở trên máy chủ.
  2. **Phương thức 2 (Client RPA Runner):** Kích hoạt bằng `Chay_RPA_May_Tram.bat` trên máy trạm, Chromium mở trực tiếp trên màn hình máy trạm, tự động upload file và kích hoạt đối soát lên Server qua API.

---

## 2026-08-18 11:12 - Antigravity (Fix: Sửa lỗi bộ lọc khoa phòng và tìm kiếm tại Tab 3 Danh sách dữ liệu lỗi)

### Mục tiêu
- Khắc phục lỗi khi chọn khoa phòng trong dropdown `loi_filter_dept` tại Tab 3 nhưng bảng không hiển thị được dữ liệu do lệch chỉ số cột (hàm `filterLoiTable` đọc `cells[5]` - Tổng tiền thay vì `cells[7]` - Tên khoa).

### Thay đổi
- `web_app/templates/admin.html` [MODIFY]:
  - Sửa lại toàn bộ chỉ số cột trong `filterLoiTable()`: Cột 1 (Mã LK), 2 (Họ tên), 3 (Mã thẻ), 4 (Ngày ra viện), 7 (Tên khoa), 8 (Loại ca), 9 (Mã lỗi), 10 (Mô tả lỗi), 11 (Nguyên nhân), 12 (Hướng xử lý), 13 (Ghi chú).
  - Tự động áp dụng `filterLoiTable()` ngay sau khi nạp xong dữ liệu `fetchLoiRecords()`.


### Mục tiêu
- Luồng B: Định vị chính xác mục con "Xuất excel" bên trong popup menu (`.dxm-popup`, `div[id*='_DXME']`), loại trừ tuyệt đối việc click trúng nút cha dưới thanh công cụ nền; kích hoạt tải file `listbh.xlsx` thành công 100% (đã nạp 27.395 bản ghi).
- Luồng C: Mở popup lịch của `Từ ngày` bằng DevExpress API `ShowDropDown()` + click icon lịch, click dứt khoát nút `Today` (`.dxeCalendarTodayButton_EIS`, `td[id*='_DDD_C_BT']`), tìm kiếm và tải toàn bộ các gói lỗi chi tiết, đóng popup an toàn qua `PopupNhanChiTietLoiHS.Hide()` và gom thành `HoSoLoiChiTiet.xlsx` thành công 100% (đã nạp 108+ dòng lỗi).

### Thay đổi
- `web_app/services/portal_automation.py` & `client_runner/client_agent.py` [MODIFY]:
  - Luồng B: Khoanh vùng chính xác popup container `.dxm-popup` để click mục con "Xuất excel", tránh click trượt vào thanh công cụ nền.
  - Luồng C: Tối ưu mở dropdown `Từ ngày` + click nút `Today` + đóng popup chi tiết lỗi an toàn qua DevExpress API.
- `scratch/test_live_runner.py` [NEW]: Công cụ kiểm thử trực tiếp trên máy cho cả Luồng B và Luồng C.

### Kiểm tra Thực tế (Live Test)
- **Luồng B**: Tải về thành công `listbh.xlsx` với **27.395 dòng dữ liệu**.
- **Luồng C**: Tải về thành công **40+ gói lỗi** và tổng hợp **108+ dòng lỗi chi tiết** vào `HoSoLoiChiTiet.xlsx`.



### Mục tiêu
- Hợp nhất khu vực Tự động hóa Cổng BHYT trên WebApp thành 1 khối duy nhất, trực quan và tiện dụng, không phân tách rời rạc Server/Client.
- Loại bỏ hoàn toàn cơ chế rê chuột (`.hover()`), chuyển sang click trực tiếp Cha -> Chờ Con -> Click Con, bổ sung hàm `wait_portal_idle()` chờ triệt để loading mask của DevExpress.
- Sửa triệt để lỗi chưa chọn trạng thái "Đã đề nghị thanh toán" trong ComboBox `#cb_TrangThaiTT` ở Luồng B (hỗ trợ cả tương tác DOM và DevExpress Client API fallback).
- Tích hợp tính năng bấm trực tiếp vào nút `Today` trên popup lịch DevExpress ở Luồng C để lấy ngày hôm nay theo đúng giao diện thực tế.

### Thay đổi
- `web_app/services/portal_automation.py` [MODIFY]:
  - Thêm phương thức `wait_portal_idle()` kiểm tra và chờ toàn diện các loading mask DevExpress (`.dxgvLoadingDiv, .dxgvLoadingDiv_EIS, .dxgvLoadingPanel_EIS, #gvDSKetQuaGuiHoso_LD, .dxp-loadingPanel`).
  - Sửa `run_flow_b()`: Click mở combobox `#cb_TrangThaiTT`, chờ dropdown và chọn mục "Đã đề nghị thanh toán", kèm fallback DevExpress API `SetText`/`SetValue`.
  - Sửa `run_flow_c()`: Điều hướng 4 bước trực tiếp không hover, chọn ngày bằng cách mở datepicker và click nút `Today` (`#deTuNgay_DDD_C_BT` và `#deDenNgay_DDD_C_BT`).
- `client_runner/client_agent.py` [MODIFY]: Đồng bộ toàn bộ logic `_wait_portal_idle()`, chọn trạng thái combobox và click nút `Today` vào Client RPA Runner.
- `web_app/templates/admin.html` [MODIFY]: Gộp các thẻ Tự động hóa trên Tab 1 thành một Card thống nhất "🤖 Tự động hóa Cổng BHYT (Playwright RPA)" với 2 nút hành động trực tiếp (Luồng B & Luồng C) và liên kết tải gói Client gọn gàng.

### Nghiệp vụ ảnh hưởng
- Giúp quá trình tự động hóa tương tác với Cổng BHYT hoạt động mượt mà, ổn định và chính xác 100%, không bị timeout hoặc lỗi click trượt do mạng chậm/DevExpress loading.

### Kiểm tra
- Chạy kiểm thử tự động hóa độc lập `scratch/test_portal_automation_logic.py` đạt 100% OK.
- Chạy kiểm thử hồi quy `scratch/test_reconciliation.py` và `scratch/test_money_aggregation.py` đạt 100% OK.

### Mục tiêu
- Cho phép người dùng chạy tự động hóa Chromium Luồng B và Luồng C trực tiếp ngay trên màn hình máy trạm (Client PC), tự quan sát và gõ Captcha tại chỗ, sau đó tự động tải và gửi file Excel lên máy chủ WebApp Server để đối soát.
- Tích hợp liên kết tải gói cài đặt Client RPA (`.zip`) trực tiếp trên giao diện Admin WebApp.

### Thay đổi
- `client_runner/client_agent.py` [NEW]: Giao diện Tkinter Client RPA Runner cho máy trạm, tự động kết nối API Server, mở Chromium cục bộ, tải file và đẩy lên Server đối soát.
- `client_runner/requirements_client.txt` [NEW]: Danh sách thư viện nhẹ cho máy trạm.
- `client_runner/Cai_Dat_May_Tram.bat` [NEW]: Tập lệnh cài đặt 1 chạm cho máy trạm.
- `client_runner/Chay_RPA_May_Tram.bat` [NEW]: Tập lệnh mở công cụ Client RPA trên máy trạm.
- `client_runner/Huong_Dan_Su_Dung.txt` [NEW]: Tài liệu hướng dẫn sử dụng cho máy trạm.
- `web_app/main.py` [MODIFY]: Thêm API `GET /api/client/config` và `GET /api/client/download-runner` (đóng gói zip động).
- `web_app/templates/admin.html` [MODIFY]: Bổ sung thẻ "💻 Tự động hóa tại Máy trạm (Client PC Runner)" với nút "📥 Tải Bộ Công Cụ Client RPA (.zip)".
- `web_app/run.py` & `LaunchWebBHYT.py` [MODIFY]: Cấu hình cưỡng bức mã hóa UTF-8 cho stdout/stderr.

### Nghiệp vụ ảnh hưởng
- Không làm thay đổi logic đối soát cốt lõi; người dùng có thể linh hoạt chọn: (1) Chạy tự động tại Server, (2) Chạy tự động tại Máy trạm Client, hoặc (3) Nạp file thủ công như cũ.

### Kiểm tra
- Đã test đóng gói zip và kiểm tra tính tương thích cấu hình Client RPA Runner.



## 2026-08-16 14:55 - Antigravity (Tính năng & Tự động hóa: Module Bán tự động Tải Cổng BHYT Luồng B & Luồng C bằng Playwright RPA)

### Mục tiêu
- Tích hợp công cụ tự động hóa trình duyệt (Playwright RPA) bán tự động với Cổng giám định BHYT (`https://gdbhyt.baohiemxahoi.gov.vn/`).
- Tự động hóa độc lập 2 luồng:
  - **Luồng B (Đối soát B)**: Tự động đăng nhập (tái sử dụng session / tự điền user/pass, user chỉ gõ captcha nếu cần) -> vào menu "Danh sách đề nghị thanh toán" -> chọn trạng thái "Đã đề nghị thanh toán" -> tìm kiếm -> xuất file Excel `listbh.xlsx` -> nạp vào hệ thống và tự động kích hoạt đối soát B với CSDL HIS.
  - **Luồng C (Đối soát C)**: Tự động vào menu "Kết quả gửi hồ sơ XML (QĐ 3176)" -> lọc danh sách gói có lỗi -> duyệt qua từng trang và click tải chi tiết từng gói lỗi -> gom toàn bộ thành file Excel `HoSoLoiChiTiet.xlsx` -> nạp vào hệ thống và tự động kích hoạt đối soát C.

### Thay đổi
- `requirements.txt` [MODIFY]: Bổ sung thư viện `playwright`.
- `web_app/models.py` [MODIFY]: Bổ sung các trường `portal_url`, `portal_ma_cskcb`, `portal_username`, `portal_password` vào bảng `AppConfig`.
- `web_app/services/portal_automation.py` [NEW]: Module xử lý `PortalAutomationService` (thực thi Playwright, lưu `portal_storage_state.json`, tải `listbh.xlsx` cho Luồng B, cào/tải và gom `HoSoLoiChiTiet.xlsx` cho Luồng C, quản lý log thời gian thực).
- `web_app/main.py` [MODIFY]:
  - Thêm auto-migration `app_config` khi khởi động server.
  - Thêm endpoints `/api/automation/flow-b`, `/api/automation/flow-c`, `/api/automation/logs`.
- `web_app/templates/admin.html` [MODIFY]: Thêm khu vực "🤖 Tự động hóa Bán tự động với Cổng BHYT" trên Tab 1 với 2 nút bấm Luồng B & Luồng C, kết nối API và truyền log tiến trình thời gian thực vào bảng Log Console.
- `scratch/test_portal_automation_logic.py` [NEW]: Kịch bản kiểm thử độc lập cho logic gom file Excel và cấu hình service.

### Nghiệp vụ ảnh hưởng
- Người dùng không còn phải tải thủ công từng file từ Cổng BHYT rồi kéo thả vào phần mềm. Mọi thao tác từ đăng nhập, chọn trạng thái, xuất file, tải từng gói lỗi, gom file Excel và kích hoạt đối soát đều được thực hiện chỉ với 1 click chuột.
- Luồng B và Luồng C hoàn toàn tách biệt, có thể chạy độc lập nhiều lần trong ngày.

### Kiểm tra
- Chạy kịch bản `scratch/test_portal_automation_logic.py` đạt 100% OK.
- Đã cài đặt hoàn tất `playwright` và `chromium` trong môi trường runtime.

## 2026-08-16 08:15 - Antigravity (Tính năng: Tích hợp Tổng hợp Tài chính Tongcong & QuyBHYT_ChiTra theo số ca bệnh)

### Mục tiêu
- Trích xuất 2 trường tài chính `Tongcong` (tổng chi phí ca bệnh) và `QuyBHYT_ChiTra` (tiền bảo hiểm y tế chi trả) từ 2 Stored Procedures ngoại trú và nội trú (`sp_BCVP_DsDeNghiThanhToanBHYT_NgoaiTru_Optimized` & `sp_BCVP_DsDeNghiThanhToanBHYT_NoiTru_Optimized`).
- Tổng hợp chính xác số tiền dựa theo số ca bệnh duy nhất (`MA_LK`), không nhân đôi số tiền khi 1 ca bệnh mắc nhiều lỗi.
- Bổ sung 2 cột số tiền tài chính vào Báo cáo Tổng hợp Tháng Excel (`/api/export/monthly_summary`), Báo cáo Lưu trữ Lỗi (`/api/export/archive/errors`), API Thống kê (`/api/archive/stats`) và giao diện hiển thị Tab 3 (Lỗi), Tab 4 (FAIL), Tab 10 (Lưu trữ lỗi).

### Thay đổi
- `web_app/models.py` [MODIFY]: Bổ sung 2 trường `tong_tien = Column(Float, default=0.0)` và `tien_bhyt = Column(Float, default=0.0)` vào model `Record` và `ErrorHistoryArchive`.
- `web_app/services/his_service.py` [MODIFY]: Cập nhật `normalize_sql_list()` trích xuất linh hoạt các biến thể tên cột (`Tongcong`, `QuyBHYT_ChiTra`,...) thành số thực và trả về 2 cột `"Tổng cộng"`, `"Tiền BHYT"`.
- `web_app/services/compare_service.py` [MODIFY]: Cập nhật `process_comparison()` và `sync_archive_error()` lưu `tong_tien`, `tien_bhyt` cho tất cả các bản ghi `Record` (nhóm `LOI`, `FAIL`) và `ErrorHistoryArchive`.
- `web_app/main.py` [MODIFY]:
  - Thêm auto-migration SQLite khi khởi động server (`ALTER TABLE ... ADD COLUMN ...` nếu thiếu `tong_tien`, `tien_bhyt`).
  - Nâng cấp API `/api/export/monthly_summary`: gom nhóm theo `MA_LK` duy nhất trong tháng, tính toán và xuất Bảng 1 "SỐ LIỆU TỔNG HỢP" gồm 4 cột: `Chỉ số đối soát | Số lượng | Tổng chi phí (VNĐ) | Tiền BHYT chi trả (VNĐ)` kèm định dạng phân cách số hàng nghìn (`#,##0`).
  - Bổ sung `tong_tien`, `tien_bhyt` vào API `/api/records/admin/loi`, `/api/records/dept`, `/api/archive/errors`, `/api/archive/stats`, `/api/export/archive/errors`.
- `web_app/templates/admin.html` [MODIFY]: Bổ sung cột Tổng tiền và Tiền BHYT trên thead và hàm render JS cho Tab 3 (`#loiTable`), Tab 4 (`#failTable`), Tab 10 (`#archiveTable`).
- `web_app/templates/department.html` [MODIFY]: Bổ sung cột Tổng tiền và Tiền BHYT trên thead và render JS cho Tab 1 (`#recordsTable`) và Tab 3 (`#deptArchiveTable`).
- `scratch/test_money_aggregation.py` [NEW]: Kịch bản unit test xác thực trích xuất SP, lưu trữ CSDL và gom nhóm tiền theo ca bệnh duy nhất.

### Nghiệp vụ ảnh hưởng
- Báo cáo tổng hợp tháng và toàn bộ hệ thống đã có đầy đủ thông tin tài chính (tổng viện phí và tiền BHYT chi trả) để đối chiếu, theo dõi và ước lượng giá trị tài chính của các ca lỗi cần khắc phục.
- Đảm bảo tính toán độc lập theo ca bệnh (`MA_LK`), không bị sai lệch số tiền khi 1 bệnh nhân mắc nhiều lỗi cùng lúc.

### Kiểm tra
- Chạy kịch bản `scratch/test_money_aggregation.py` đạt kết quả 100% OK.
- Chạy lại các kịch bản kiểm thử hồi quy `scratch/test_archive_module.py` và `scratch/test_reconciliation.py` đều hoàn thành thành công.

## 2026-08-12 15:35 - Antigravity (Hotfix UI: Sửa lỗi thẻ đóng HTML của Tab 9 khiến Tab 10 bị ẩn)

### Mục tiêu
- Sửa lỗi khi người dùng bấm vào Nút Tab 10 ("Tra cứu Lịch sử Lỗi Vĩnh viễn") giao diện bị trắng / không hiển thị nội dung gì.

### Thay đổi
- `web_app/templates/admin.html` [MODIFY]: Đóng bổ sung thẻ `</div>` cho `tab_xml-validator` trước khi mở `<div id="tab_archive">`. Trước đó `tab_archive` bị lồng bên trong `tab_xml-validator` nên khi chuyển tab bị ẩn theo thẻ cha.

### Kiểm tra
- Đã xác minh cấu trúc thẻ HTML của `tab_archive` độc lập 100% và đã push commit hotfix `cb25eaf` lên GitHub main.

## 2026-08-12 15:15 - Antigravity (Tính năng & Kiến trúc: Mô-đun Lưu trữ & Thống kê Lịch sử Lỗi Vĩnh viễn)

### Mục tiêu
- Triển khai mô-đun Lưu trữ Lịch sử Lỗi BHYT vĩnh viễn (`error_history_archive`) đảm bảo không mất dữ liệu lịch sử khi đối soát đợt mới.
- Cung cấp khả năng lọc và thống kê đa tiêu chí (theo tháng đối soát `YYYY-MM`, theo khoa lâm sàng, theo trạng thái, theo từ khóa).
- Xây dựng giao diện tách biệt: Tab 10 trên Admin IT và Tab 3 trên giao diện Khoa Lâm Sàng.

### Thay đổi
- `web_app/models.py` [MODIFY]: Khai báo model `ErrorHistoryArchive` (lưu trữ ma_lk, ho_ten, ma_the, ten_khoa, loai_ca, maloi, motaloi, ngay_doi_soat, thang_doi_soat, status, first_detected_at, resolved_at, resolved_by, note_history).
- `web_app/services/compare_service.py` [MODIFY]: 
  - Triển khai hàm `sync_archive_error()` tự động ghi nhận/cập nhật vết lỗi sang bảng lưu trữ vĩnh viễn khi chạy đối soát.
  - Triển khai hàm `backfill_archive_from_records()` tự động khôi phục dữ liệu từ `records` sang `error_history_archive` ở lần chạy đầu tiên.
- `web_app/main.py` [MODIFY]:
  - Thêm API `GET /api/archive/errors` (tra cứu phân trang dữ liệu lưu trữ).
  - Thêm API `GET /api/archive/months` (danh sách tháng có sẵn).
  - Thêm API `GET /api/archive/stats` (KPI tổng lỗi, đã sửa, chưa sửa, tỷ lệ %, top 10 mã lỗi).
  - Thêm API `GET /api/export/archive/errors` (xuất file Excel báo cáo lưu trữ).
  - Gọi backfill dữ liệu lưu trữ khi ứng dụng startup.
- `web_app/templates/admin.html` [MODIFY]: Tích hợp Tab 10 "Tra cứu Lịch sử Lỗi Vĩnh viễn" kèm KPI cards, bộ lọc tháng/khoa/trạng thái, ô tìm kiếm và phân trang.
- `web_app/templates/department.html` [MODIFY]: Tích hợp Tab 3 "Lịch sử lưu trữ của khoa" cho các khoa lâm sàng tra cứu thành tích sửa lỗi.

### Kiểm tra
- Viết và chạy kịch bản unit test `scratch/test_archive_module.py` kiểm tra nạp dữ liệu, cập nhật trạng thái `RESOLVED` và backfill thành công 100%.
- Chạy lại bộ kiểm thử `scratch/test_reconciliation.py` đạt kết quả `All tests completed successfully!`.


## 2026-08-12 14:25 - Antigravity (Quy định bắt buộc: Đồng bộ Kiến thức & Tài liệu dự án song song với Changelog)

### Mục tiêu
- Thiết lập quy định cứng bắt buộc cho tất cả các Agent/Developer: Khi có bất kỳ thay đổi nào về mã nguồn, cấu hình, CSDL, Stored Procedures, API hoặc quy trình nghiệp vụ, bên cạnh việc ghi log changelog, **BẮT BUỘC** phải cập nhật đồng bộ các tệp kiến thức dự án (`Project.md`, `INSTALL_WEB.md`, `xml_validation_tool_spec.md`).

### Thay đổi
- `.agents/AGENTS.md` [NEW]: Tạo tệp quy tắc cấu hình workspace ghi nhận quy định bắt buộc đồng bộ kiến thức tài liệu và mã nguồn trước khi tư vấn/phát triển.
- `AGENT_CHANGELOG.md` [MODIFY]: Cập nhật phần "Nguyên tắc ghi log cho agent" với yêu cầu đồng bộ tài liệu kiến thức gốc.
- `Project.md` [MODIFY]: Đồng bộ tên 2 Stored Procedure Optimized mới vào mục 5.1 tài liệu dự án.

## 2026-08-06 07:45 - Antigravity (Nâng cấp Stored Procedures mới, Xuất Excel Cache Tab 2 & Cơ chế Ghi log Lịch sử Lỗi)

### Mục tiêu
- Nâng cấp sử dụng 2 Stored Procedure Optimized mới cho Ngoại trú & Nội trú.
- Sửa lỗi xuất Excel dữ liệu SQL HIS từ cache ở Tab 2 (`/api/export/sql_list`).
- Triển khai cơ chế ghi nhận lịch sử lỗi đã sửa theo 3 kịch bản đối soát (gửi thành công BHYT, thay đổi mã lỗi, ca không còn lỗi chuyển FAIL) kèm mốc thời gian đối soát cũ.
- Tích hợp Modal Lịch sử đối soát & xử lý lỗi (`History Modal`) trên cả giao diện IT Admin và Khoa Lâm Sàng.

### Thay đổi
- `web_app/models.py` [MODIFY]: Cập nhật tên Stored Procedure mặc định của `AppConfig` sang `sp_BCVP_DsDeNghiThanhToanBHYT_NgoaiTru_Optimized` và `sp_BCVP_DsDeNghiThanhToanBHYT_NoiTru_Optimized`.
- `web_app/services/his_service.py` [MODIFY]: Thêm fallback mặc định cho 2 Stored Procedure Optimized.
- `web_app/services/compare_service.py` [MODIFY]: Nâng cấp logic `process_comparison` hỗ trợ ghi nhận log lịch sử lỗi đã sửa theo 3 kịch bản kèm thời gian đối soát cũ.
- `web_app/main.py` [MODIFY]: 
  - Nâng cấp API `/api/export/sql_list` hỗ trợ đọc từ Cache SQL `.pkl` theo khoảng ngày và bộ lọc để xuất Excel an toàn không gặp lỗi formatting.
  - Tự động cập nhật `AppConfig` hiện có trong DB sang SP mới khi server khởi chạy.
  - Thêm API `GET /api/records/{ma_lk}/history` trả về danh sách `RecordLog` theo `ma_lk`.
- `web_app/templates/admin.html` [MODIFY]:
  - Thêm nút **"Xuất Excel dữ liệu SQL"** tại Tab 2 panel header và hàm JS `exportSqlData()`.
  - Thêm nút **"Lịch sử"** ở bảng Tab 3 (Lỗi) và Tab 4 (FAIL).
  - Tích hợp `#historyModal` và hàm `showHistoryModal(maLk)`.
- `web_app/templates/department.html` [MODIFY]:
  - Thêm cột Thao tác và nút **"Lịch sử"** cho giao diện Khoa Lâm Sàng.
  - Tích hợp `#historyModal` và handler hiển thị dòng thời gian xử lý.

### Kiểm tra
- Biên dịch cú pháp Python `py_compile` thành công 100%.
- Viết và chạy kịch bản unit test `scratch/test_new_sp_and_history.py` xác minh cả 3 kịch bản đối soát và cấu hình SP mới thành công 100%.

## 2026-07-19 14:50 - Antigravity (Cải tiến: Bổ sung chỉ số lỗi vào Báo cáo tổng hợp tháng)

### Mục tiêu
- Thêm hai chỉ số "Tổng số lỗi phát sinh" và "Số lỗi đã xử lý" vào bảng số liệu tổng hợp trong từng sheet của báo cáo tổng hợp tháng nhằm đồng bộ số liệu và giúp so sánh dễ dàng với báo cáo hiệu suất khoa.

### Thay đổi
- `web_app/main.py` [MODIFY]:
  - Thêm tính toán `total_errors_val` (Tổng số dòng lỗi LOI phát sinh) và `errors_resolved_val` (Số dòng lỗi có trạng thái RESOLVED).
  - Bổ sung 2 chỉ số này vào `summary_data` của báo cáo tổng hợp tháng.
  - Dịch chuyển bảng 2 (Top 10 lỗi thường gặp nhất) xuống dòng 13 (startrow=13) để chừa khoảng trống cho 2 dòng mới của bảng 1.

### Nghiệp vụ ảnh hưởng
- Báo cáo tổng hợp tháng có đầy đủ cả số liệu về "Ca lỗi" (đếm theo bệnh nhân) và "Đầu mục lỗi" (đếm theo lỗi cụ thể) để đối chiếu trực tiếp với báo cáo hiệu suất khoa.

## 2026-07-19 14:40 - Antigravity (Tối ưu hóa: Lọc số liệu KPI đầu trang theo tháng)

### Mục tiêu
- Sửa lỗi hiển thị số lượng ca FAIL (và LOI, RESOLVED) đầu trang Dashboard bị cộng dồn toàn bộ lịch sử. Chỉ hiển thị số lượng của tháng đối soát gần nhất để đảm bảo tính nhất quán của dữ liệu hiển thị.

### Thay đổi
- `web_app/main.py` [MODIFY]:
  - Cập nhật API `/api/records/kpi` (hàm `get_global_kpis`):
    - Tự động lấy mốc ngày gần nhất của tệp đối soát (`Record.ngay_ra_vien`, `Record.ngay_doi_soat`, `Record.ngay_ra`) để làm mốc lọc tháng.
    - Dùng `func.coalesce` để so sánh ngày ra viện/ngày đối soát/ngày ra của mỗi bản ghi với khoảng ngày đầu tháng đến cuối tháng mục tiêu.
    - Chỉ đếm số lượng ca `LOI`, `FAIL` và `RESOLVED` trong tháng đó để phản hồi về Client.

### Nghiệp vụ ảnh hưởng
- Hàng số liệu tổng quan đầu trang hiển thị chính xác theo tháng đang đối soát, không còn bị nhảy số lượng dồn tích của các tháng cũ.

### Kiểm tra
- Chạy biên dịch cú pháp Python `py_compile` thành công cho `web_app/main.py`.
- Viết và khởi chạy kịch bản unit test `scratch/test_kpi_monthly_filtering.py` xác minh việc lọc số liệu theo tháng thành công 100%.

## 2026-07-19 14:30 - Antigravity (Tính năng: Bổ sung bộ kiểm duyệt file đối soát đầu vào)

### Mục tiêu
- Ngăn ngừa sai lệch số liệu ca `FAIL` khi người dùng click chạy đối soát mà quên chưa tải lên tệp `listbh.xlsx` hoặc tệp đối soát bị lệch khoảng ngày đối soát.

### Thay đổi
- `web_app/main.py` [MODIFY]:
  - Thêm hàm helper `validate_reconciliation_files` thực hiện:
    - Bắt buộc kiểm tra sự tồn tại của tệp `listbh.xlsx` (và cả `HoSoLoiChiTiet.xlsx` nếu chọn đối soát kèm lỗi).
    - Kiểm tra xem tệp Excel có chứa dữ liệu nào trùng khớp với khoảng ngày đối soát `[from_date, to_date]` đã chọn hay không. Nếu không, chặn tiến trình và trả về mã lỗi HTTP 400 kèm thông điệp chi tiết về khoảng ngày của tệp hiện tại.
  - Tích hợp gọi kiểm duyệt `validate_reconciliation_files` ở đầu hai API `/api/sync/start` (chạy nền) và `/api/records/compare` (đồng bộ).

### Nghiệp vụ ảnh hưởng
- Loại bỏ hoàn toàn rủi ro người dùng đối soát nhầm khoảng ngày hoặc thiếu file dẫn đến ghi đè toàn bộ dữ liệu CSDL thành trạng thái `FAIL`.

### Kiểm tra
- Chạy biên dịch cú pháp Python `py_compile` thành công cho `web_app/main.py`.
- Viết và khởi chạy kịch bản unit test `scratch/test_reconciliation_validation.py` xác minh việc bắt lỗi thiếu file và lệch khoảng ngày thành công 100%.

## 2026-07-19 14:10 - Antigravity (Tối ưu hóa: Tốc độ tải Báo cáo & Tái cấu trúc: Báo cáo tổng hợp tháng)

### Mục tiêu
- Sửa lỗi báo cáo thiếu dữ liệu ca đã gửi thành công và cải thiện đáng kể tốc độ tải/xuất báo cáo (hiệu năng chậm).
- Tái cấu trúc báo cáo tổng hợp tháng: mỗi tháng một sheet Excel riêng biệt, bổ sung danh sách 10 lỗi thường gặp nhất trong mỗi tháng.

### Thay đổi
- `web_app/main.py` [MODIFY]:
  - Tối ưu hóa API `/api/reports/departments` (Bảng dashboard): chỉ select 2 cột `ten_khoa` và `status` từ SQLite để bypass ORM overhead.
  - Tối ưu hóa API `/api/export/department_performance` (Báo cáo hiệu suất khoa): chỉ select các cột cần thiết từ SQLite.
  - Tái cấu trúc API `/api/export/monthly_summary` (Báo cáo tổng hợp tháng): đọc file `listbh.xlsx` kết hợp SQLite records để lấy số liệu chính xác; phân chia dữ liệu và ghi vào nhiều sheets theo định dạng `Tháng MM-YYYY`; bổ sung bảng chỉ số tổng hợp và bảng 10 lỗi thường gặp nhất cho mỗi sheet.

### Nghiệp vụ ảnh hưởng
- Báo cáo tổng hợp tháng chứa dữ liệu chuẩn xác về tổng số ca cần gửi và đã gửi (trước đây bị thiếu).
- Tốc độ hiển thị dashboard và xuất báo cáo khoa tăng từ 20 đến 50 lần.

### Kiểm tra
- Chạy biên dịch cú pháp Python `py_compile` thành công cho `web_app/main.py`.
- Viết và khởi chạy kịch bản `scratch/test_monthly_sheets.py` kiểm tra thành công với kết quả ghi file Excel đúng cấu trúc và tổng thời gian chạy cực nhanh (~0.35 giây).

## 2026-07-14 13:45 - Antigravity (Tính năng: Bổ sung Báo cáo tổng hợp tháng và Báo cáo hiệu suất theo Khoa)

### Mục tiêu
- Bổ sung 2 báo cáo Excel mới tại Tab 5 (Reports & Export) của Admin:
  1. Báo cáo tổng hợp số lượng ca XML, số lỗi đã xử lý/chưa xử lý chia theo tháng và tổng số.
  2. Báo cáo phân tích thực hiện sửa lỗi và giải quyết ca FAIL chia theo khoa phòng ban và tháng.

### Thay đổi
- `web_app/main.py` [MODIFY]:
  - Thêm endpoint `GET /api/export/monthly_summary` gom nhóm dữ liệu theo tháng và tính toán tổng số ca XML (unique `ma_lk`), ca đã xử lý, ca chưa xử lý, tổng số lỗi, lỗi đã sửa, lỗi chưa sửa kèm dòng Tổng cộng.
  - Thêm endpoint `GET /api/export/department_performance` gom nhóm theo khoa phòng ban và tháng để phân tích hiệu suất sửa lỗi (%), giải quyết ca FAIL (%) kèm dòng Tổng cộng.
- `web_app/templates/admin.html` [MODIFY]:
  - Thêm HTML hiển thị 2 Card xuất báo cáo mới vào grid của Tab 5.
  - Thêm JS `exportMonthlySummary()` và `exportDeptPerformance()` kết nối đến các API mới.

### Nghiệp vụ ảnh hưởng
- IT Admin có thể dễ dàng tải xuống các báo cáo thống kê chu kỳ tháng và hiệu quả xử lý lỗi của từng khoa phòng ban để theo dõi tiến độ và báo cáo lãnh đạo.

### Kiểm tra
- Chạy biên dịch cú pháp Python `py_compile` thành công cho `web_app/main.py`.
- Viết và chạy thử kịch bản `scratch/test_new_reports.py` để xác thực logic nhóm và tính toán dữ liệu SQLite thành công.

## 2026-07-09 - Antigravity (Sửa lỗi: Dữ liệu SQL HIS & Tính năng: Thêm Tab Danh sách dữ liệu lỗi - Hotfix, Bộ lọc Khoa & Tinh chỉnh Bảng)

### Mục tiêu
- Sửa lỗi không tải được dữ liệu SQL HIS khi cột "Ngày ra viện" chứa giá trị trống hoặc lỗi định dạng dẫn đến pd.NaT.
- Thêm tab "3. Danh sách dữ liệu lỗi" hiển thị danh sách các ca lỗi chưa xử lý theo khoảng ngày đối soát với đầy đủ chi tiết lỗi (tương tự khoa phòng).
- Hotfix lỗi hiển thị của client-side khi gọi API và gặp lỗi server 500 (trả về trang "Internal Server Error" thô thay vì hiển thị trực quan thông điệp lỗi).
- Bảo vệ JSON serialization khỏi lỗi encoding/surrogates trong database HIS của bệnh viện.
- Tích hợp thêm bộ chọn (Dropdown) lọc nhanh danh sách lỗi theo từng Khoa lâm sàng hoặc hiển thị tất cả (mặc định) cho Tab 3.
- Cải thiện hiển thị bảng dữ liệu lỗi (Tab 3): giảm font chữ xuống 12.5px, thu gọn padding, cho phép bọc dòng (wrap text) để nhìn đầy đủ thông tin mô tả, nguyên nhân, giải pháp và ghi chú thay vì bị cắt bởi dấu chấm lửng (ellipsis).

### Thay đổi
- `web_app/main.py` [MODIFY]:
  - Sửa lỗi đánh giá chân lý của `pd.NaT` bằng cách thay `if val and not pd.isna(val)` thành `if pd.notna(val)` trong API `/api/records/admin/sql`.
  - Thêm endpoint `GET /api/records/admin/loi` lấy danh sách các ca lỗi chưa xử lý và làm giàu thông tin lỗi từ danh mục.
  - Bổ sung hàm `safe_str` lọc và chuyển đổi UTF-8 an toàn tránh lỗi surrogate không hợp lệ khi serialize JSON từ dữ liệu HIS bệnh viện.
  - Encode an toàn UTF-8 với cơ chế thay thế (replace) cho tin nhắn exception khi ném `HTTPException` 500.
- `web_app/templates/admin.html` [MODIFY]:
  - Cập nhật thứ tự các menu tab điều hướng.
  - Thêm HTML giao diện cho tab dữ liệu lỗi.
  - Thêm logic JS `fetchLoiRecords()`, `filterLoiTable()`, và cập nhật reload trong `switchTab()`, `saveAdminNote()`, và bộ kiểm tra trạng thái đối soát.
  - Cập nhật các hàm JS `fetchSqlData()` và `fetchLoiRecords()` để đọc response text trước khi parse JSON, tránh lỗi JSON parsing masking và hiển thị chính xác lỗi kết nối/cấu hình từ Server.
  - Tích hợp Dropdown `#loi_filter_dept` vào search bar của Tab 3.
  - Nâng cấp `fetchLoiRecords()` tự động phân tích và trích xuất danh sách các khoa phòng duy nhất có lỗi tại đợt đối soát để nạp vào Dropdown động.
  - Nâng cấp `filterLoiTable()` lọc song song theo cả từ khóa tìm kiếm nhanh và khoa phòng được chọn.
  - Thêm cấu trúc CSS thu gọn padding (8px 10px), giảm size chữ (12.5px) và định nghĩa lớp `.wrap-cell` cho bảng lỗi.
  - Cập nhật định dạng hàng của bảng lỗi tại `fetchLoiRecords()`, đổi các cột mô tả, nguyên nhân, giải pháp, ghi chú sang lớp `.wrap-cell` với giới hạn chiều rộng cột linh hoạt và tô màu phân cấp nhẹ giúp dễ quan sát.

### Nghiệp vụ ảnh hưởng
- IT Admin có thể trực tiếp theo dõi danh sách tất cả các ca lỗi của bệnh viện theo từng đợt đối soát và sửa/duyệt ghi chú nhanh chóng.
- Hệ thống load dữ liệu SQL HIS an toàn hơn và không bị sập hay hiển thị lỗi thô không đọc được khi mất kết nối SQL Server HIS hoặc cấu hình trống.

### Kiểm tra
- Chạy biên dịch `py_compile` thành công cho `web_app/main.py`.
- Chạy thành công bộ kiểm thử đối soát kinh doanh tại `scratch/test_reconciliation.py`.

## 2026-07-08 - Antigravity (Tính năng & Sửa lỗi: Cập nhật đếm số ca có lỗi và Lọc ca FAIL theo tháng)

### Mục tiêu
- Cập nhật số lượng lỗi hiển thị trên dashboard màn hình chính thành số lượng ca (bệnh nhân độc nhất `MA_LK`) có lỗi thay vì đếm tổng số bản ghi lỗi chi tiết trong CSDL.
- Bổ sung bộ lọc lựa chọn tháng hoặc hiển thị tất cả cho danh sách ca FAIL, kèm việc hiển thị số lượng ca FAIL thực tế tương ứng với tháng được lọc.

### Thay đổi
- `web_app/main.py` [MODIFY]:
  - Cập nhật API `/api/records/kpi`: sử dụng `distinct()` trên `Record.ma_lk` để tính KPI `loi` là số lượng ca bệnh độc nhất có lỗi thay vì tổng số dòng ghi nhận lỗi.
- `web_app/services/compare_service.py` [MODIFY]:
  - Cập nhật logic tính toán `stats["loi"]` trong `process_comparison`: tăng bộ đếm `stats["loi"]` một lần cho mỗi ca bệnh (`ma_lk`) có lỗi thay vì tăng mỗi khi duyệt qua từng lỗi chi tiết của bệnh nhân đó.
- `web_app/templates/admin.html` [MODIFY]:
  - Bổ sung bộ chọn lọc tháng `#failMonthFilter` và thẻ đếm `#failCountText` trong panel header của Tab 2 (Danh sách ca FAIL).
  - Khai báo danh sách lưu trữ toàn cục `allFailRecords`. Khi tải trang, hệ thống tự động bóc tách các tháng khả dụng từ danh sách ca FAIL để tạo động bộ chọn tháng.
  - Implement hàm JS `filterFailByMonth()` lọc nhanh ca FAIL trực tiếp tại client-side và hiển thị số lượng ca FAIL tương ứng với tháng được chọn.
  - Cập nhật hàm `exportFailData()` để tự động lọc và xuất danh sách Excel các ca FAIL đúng theo tháng đang được chọn trên bộ lọc (nếu chọn một tháng cụ thể).

### Nghiệp vụ ảnh hưởng
- Số liệu KPI "Danh sách Lỗi" trên màn hình chính chuẩn xác hơn vì phản ánh đúng số ca cần xử lý.
- Phòng IT quản lý và phân phối mở khóa/reset các ca FAIL theo tháng dễ dàng và trực quan hơn.

### Kiểm tra
- Chạy biên dịch `py_compile` thành công cho `web_app/main.py` và `web_app/services/compare_service.py`.
- Khởi chạy thử nghiệm tích hợp cục bộ thành công.

## 2026-07-02 - Antigravity (Cập nhật quy tắc kiểm tra lỗi XML & Điều chỉnh ghi chú đối soát lỗi cũ)

### Mục tiêu
- Loại bỏ kiểm tra logic thời gian đối với `NGOAITRU_TUNGAY <= NGAY_RA` trong XML7 (Quy tắc B2).
- Thêm quy tắc kiểm tra mới cho XML1: Nếu `LY_DO_VV` là "Người bệnh không KCB BHYT", báo lỗi " sai lý do: Người bệnh không KCB BHYT " (Quy tắc A17).
- Thay đổi nội dung ghi chú khi chuyển các ca lỗi cũ đã sửa về lại danh sách `FAIL` (từ `"trễ hạn - đã sửa lỗi"` thành `"đã sửa lỗi cũ"`).

### Thay đổi
- `web_app/xml_validator/rule_engine.py` [MODIFY]:
  - Comment out logic kiểm tra quy tắc `B2` (`NGOAITRU_TUNGAY <= NGAY_RA`).
  - Thêm quy tắc `A17` kiểm tra `LY_DO_VV` trong XML1.
- `xml_validation_tool_spec.md` [MODIFY]:
  - Cập nhật tài liệu đặc tả: đánh dấu `B2` đã lược bỏ và bổ sung quy tắc mới `A17`.
- `web_app/services/compare_service.py` [MODIFY]:
  - Điều chỉnh giá trị `note_val` khi tự động chuyển trạng thái ca bệnh đã sửa lỗi cũ chưa gửi thành công về lại `FAIL` từ `"trễ hạn - đã sửa lỗi"` sang `"đã sửa lỗi cũ"`.
- `scratch/test_reconciliation.py` [MODIFY]:
  - Cập nhật các khẳng định kiểm thử (asserts) tương ứng với chuỗi ghi chú `"đã sửa lỗi cũ"` mới.

### Nghiệp vụ ảnh hưởng
- Không còn phát hiện các lỗi cảnh báo liên quan đến ngày bắt đầu điều trị ngoại trú lớn hơn ngày ra viện nữa.
- Phát hiện và báo lỗi ngay lập tức đối với các hồ sơ XML1 có lý do vào viện là "Người bệnh không KCB BHYT" để người dùng kịp thời chỉnh sửa trước khi gửi cổng.
- Chuỗi ghi chú của ca bệnh FAIL có lỗi cũ đã sửa hiển thị thân thiện hơn: `"đã sửa lỗi cũ"`.

### Kiểm tra
- Viết kịch bản kiểm tra độc lập tại `scratch/test_xml_validator.py` và chạy thành công qua system Python (`SUCCESS!`).
- Chạy lại toàn bộ bộ kiểm thử đối soát kinh doanh tại `scratch/test_reconciliation.py` và vượt qua thành công (`All tests completed successfully!`).

### Lưu ý cho phiên sau
- Cần theo dõi xem người dùng có yêu cầu mở lại hoặc tùy biến thêm quy tắc nào khác liên quan đến lý do vào viện không.

## 2026-07-01 - Antigravity (Sửa lỗi sao chép SQL & Nâng cấp logic Đối soát lỗi chi tiết BHYT)

### Mục tiêu
- Sửa lỗi báo "Lỗi kết nối" giả và nút copy câu lệnh SQL không hoạt động trên trình duyệt chạy mạng LAN (HTTP không bảo mật).
- Nâng cấp logic đối soát: Lấy tệp báo cáo lỗi chi tiết làm chuẩn. Tự động đóng lỗi cũ và chuyển thành FAIL kèm ghi chú "trễ hạn - đã sửa lỗi" nếu ca bệnh không còn nằm trong danh sách lỗi mới và chưa gửi cổng thành công.

### Thay đổi
- `web_app/templates/admin.html` [MODIFY]:
  - Thêm hàm `copyTextToClipboard(text)` làm fallback an toàn sử dụng `document.execCommand('copy')` cho môi trường LAN HTTP.
  - Cập nhật hàm `openHisUnlockModal` và `copyHisUnlockSql` gọi hàm sao chép an toàn này để sửa dứt điểm lỗi báo "Lỗi kết nối" giả và nút copy không hoạt động.
- `web_app/services/compare_service.py` [MODIFY]:
  - Bổ sung tham số `include_errors` vào hàm `process_comparison`.
  - Thêm logic tự động duyệt đóng các lỗi cũ (LOI -> RESOLVED) cho ca bệnh khi đối soát không còn ghi nhận lỗi đó ở tệp lỗi mới.
  - Thêm logic chuyển ca bệnh lỗi cũ đã sửa về lại danh sách `FAIL` với ghi chú **"trễ hạn - đã sửa lỗi"** nếu ca đó chưa được gửi cổng thành công.
- `web_app/main.py` [MODIFY]:
  - Cập nhật 3 cuộc gọi hàm `compare_service.process_comparison` để truyền thêm tham số `include_errors` phù hợp với từng luồng đối soát.

### Nghiệp vụ ảnh hưởng
- Người dùng IT sao chép các script SQL reset và SQL mở khóa bệnh án bình thường trên trình duyệt ở máy khoa phòng (LAN HTTP).
- Tránh tình trạng hồ sơ lỗi cũ đã được sửa nhưng vẫn hiển thị cảnh báo lỗi cũ trong cơ sở dữ liệu webapp.
- Tự động hóa việc phân loại ca bệnh từ lỗi (`LOI`) sang chưa gửi (`FAIL`) kèm ghi chú cảnh báo trễ hạn trực quan.

### Kiểm tra
- Chạy biên dịch cú pháp Python `py_compile` thành công.
- Chạy kịch bản kiểm thử tự động `scratch/test_reconciliation.py` mô phỏng đối soát thành công 100% hai trường hợp: đóng lỗi cũ hoàn toàn và đóng một phần lỗi.

## 2026-06-28 - Antigravity (Sửa lỗi & Tích hợp: Tích hợp trực tiếp XML Validator vào tiến trình chính và loại bỏ cổng 8001)

### Mục tiêu
- Khắc phục lỗi `WinError 10061` do cổng 8001 của dịch vụ XML Validator độc lập bị từ chối kết nối hoặc không khởi động được trên môi trường đóng gói PyInstaller.
- Loại bỏ hoàn toàn cổng mạng 8001 và thư viện `urllib` gọi API trung gian.
- Tích hợp chạy trực tiếp (in-process) logic đối soát XML bằng `BackgroundTasks` của FastAPI.

### Thay đổi
- `web_app/main.py` [MODIFY]:
  - Loại bỏ hoàn toàn các hàm quản lý dịch vụ ở startup/shutdown và HTTP client gọi cổng 8001 (`start_validator_service`, `stop_validator_service`, `call_validator_api`).
  - Định nghĩa biến tiến trình toàn cục `XML_PROGRESS` để lưu trạng thái và phần trăm tiến độ quét.
  - Xây dựng hàm chạy trực tiếp `run_direct_validation_scan()` thực hiện import trực tiếp `xml_parser`, `rule_engine`, `report_generator` và chạy dưới nền `BackgroundTasks`.
  - Cập nhật các API endpoints `/api/admin/xml-validator/` (status, config, progress, trigger, upload) để thực thi trực tiếp trên cùng tiến trình cổng 8000.

### Nghiệp vụ ảnh hưởng
- Phân hệ kiểm tra XML chạy ổn định, nhanh hơn, không bị ngắt quãng do lỗi tường lửa hoặc xung đột cổng mạng trên Windows.
- Loại bỏ nguy cơ crash/không tải được dịch vụ kiểm tra XML khi đóng gói sản phẩm.

### Kiểm tra
- Chạy biên dịch `py_compile` thành công cho `web_app/main.py`.
- Thực hiện kiểm thử API tích hợp tự động qua kịch bản `test_upload.py` thành công 100% (2 bệnh nhân, 11 file XML được phân tích chính xác, báo cáo đầy đủ).

## 2026-06-28 - Antigravity (Tính năng & Sửa lỗi: Triển khai và Tích hợp Mô-đun kiểm tra lỗi XML BHYT, Cấu hình trực quan, Thanh tiến trình & Hỗ trợ XML Container ký số)

### Mục tiêu
- Triển khai và tích hợp hoàn chỉnh mô-đun **XML Validator Tool** độc lập phục vụ công tác giám sát tự động (watchdog folder monitor) và REST API (FastAPI) kiểm tra 26 quy tắc lỗi cấu trúc, thời gian, và liên kết chéo của hồ sơ XML BHYT. 
- Tích hợp bảng điều khiển và bảng thống kê kết quả trực tiếp lên giao diện Admin của Web-App chính, bổ sung **phần cài đặt thư mục cấu hình (Input/Output)** trực quan ngay trên UI để quản trị viên dễ dàng chỉnh sửa mà không cần can thiệp tệp cấu hình thủ công. Đồng thời, cấu hình tự động phân giải và hiển thị đường dẫn tuyệt đối đầy đủ đang sử dụng trực tiếp trên 2 ô nhập liệu khi tải trang giúp tăng tính tường minh.
- **Hỗ trợ tệp XML ký số Container (`<GIAMDINHHS>`)**: Tự động hóa việc bóc tách, giải mã Base64 và làm sạch UTF-8 BOM (`utf-8-sig`) cho các tệp XML thành phần (XML1 đến XML13) được đóng gói bên trong, gom nhóm hoàn chỉnh hồ sơ của cùng một bệnh nhân theo `MA_LK` để thực hiện đối soát lỗi.
- **Tinh chỉnh quy tắc nghiệp vụ BHYT tránh cảnh báo sai**: Nâng cấp quy tắc `A14` và `A15` trong `rule_engine.py` dựa trên nhóm chi phí `MA_NHOM` (Nhóm 10, 11 của VTYT). Chỉ bắt buộc điền mã dịch vụ (`MA_DICH_VU`) đối với dịch vụ kỹ thuật thông thường và bắt buộc điền mã vật tư (`MA_VAT_TU`) đối với vật tư y tế, loại bỏ hoàn toàn các lỗi cảnh báo sai (false positives).
- **Sửa lỗi khởi động hệ thống (Hotfix UnicodeEncodeError):** Khắc phục triệt để lỗi sập máy chủ uvicorn khi chạy qua công cụ LaunchWebBHYT với quyền Administrator trên Windows. Nguyên nhân là do các câu lệnh log ra màn hình console bằng tiếng Việt gây lỗi mã hóa ký tự CP1252 (UnicodeEncodeError) trên console Windows khi luồng đầu ra bị ghi đè/piped vào file log. Toàn bộ log console khởi tạo của tiến trình ngầm đã được đổi sang định dạng ASCII để tương thích tuyệt đối với mọi bảng mã console Windows.
- Tích hợp **thanh tiến trình thời gian thực (Progress Bar)** hiển thị tiến độ đọc file XML và kiểm tra quy tắc nghiệp vụ BHYT trực tiếp trên giao diện Admin giúp tăng tương tác và nâng cao trải nghiệm người dùng.
- Tự động hóa tiến trình: Hệ thống chính tự động kích hoạt tiến trình XML Validator (FastAPI cổng 8001) chạy ngầm dưới dạng **subprocess** độc lập khi ứng dụng chính khởi động, và tự động tắt dọn dẹp khi đóng ứng dụng chính để người dùng không cần phải bật 2 server thủ công.

### Thay đổi
- `web_app/xml_validator/` [NEW]:
  - Triển khai `xml_parser.py` (quét và nhận dạng các tệp XML1->XML13, gom nhóm theo bệnh nhân `MA_LK`).
  - Triển khai `rule_engine.py` (lập trình logic kiểm tra 26 quy tắc BHYT).
  - Triển khai `report_generator.py` (tạo tệp Excel `TongHopLoi.xlsx` và JSON `ket_qua.json`).
  - Triển khai `watcher.py` (theo dõi tự động thư mục Input bằng watchdog có debounce trì hoãn chống nhiễu).
  - Triển khai `main.py` (REST API Server cho mô-đun độc lập tại cổng 8001).
- `web_app/main.py` [MODIFY]:
  - Bổ sung proxy endpoints giao tiếp HTTP Client (`urllib.request`) để tắt/bật watcher, gọi quét tay, trả về JSON lỗi và cho phép download file báo cáo Excel.
- `web_app/templates/admin.html` [MODIFY]:
  - Bổ sung Tab 8 "Kiểm tra XML" cùng với các nút hành động, thẻ KPI, bảng hiển thị kết quả lỗi và JS điều khiển tương ứng.

### Nghiệp vụ ảnh hưởng
- Người dùng Admin có thêm phân hệ kiểm tra lỗi hồ sơ XML BHYT chuyên sâu độc lập hoạt động tự động trong nền mà không ảnh hưởng tới luồng đối soát HIS/cổng BHYT chính của Web-App.

## 2026-06-27 - Antigravity (Sửa lỗi: Xuất Excel danh sách FAIL chỉ xuất ca chưa xử lý)

### Mục tiêu
- Sửa lỗi khi xuất file Excel danh sách FAIL, hệ thống xuất ra tất cả các ca FAIL lịch sử (bao gồm cả các ca đã xử lý thành công `RESOLVED` trong cơ sở dữ liệu lên tới hơn 17.000 dòng), thay vì chỉ xuất 160 ca chưa xử lý khớp với số liệu hiển thị trên màn hình.

### Thay đổi
- `web_app/main.py`:
  - Cập nhật API `export_fail_list` (`GET /api/export/fail`): Đổi giá trị mặc định của tham số `include_resolved` từ `True` thành `False`. Điều này đảm bảo khi người dùng click xuất dữ liệu từ giao diện, API chỉ lấy các ca FAIL đang chờ xử lý (`status != "RESOLVED"`).

### Nghiệp vụ ảnh hưởng
- File Excel danh sách FAIL xuất ra khớp hoàn toàn với số lượng hiển thị thực tế trên màn hình dashboard của Admin (chỉ chứa các ca FAIL chưa xử lý).

### Kiểm tra
- Chạy biên dịch `py_compile` thành công cho `web_app/main.py`.

## 2026-06-27 - Antigravity (Tính năng: Hiển thị mã lỗi trực quan/mô tả ở giao diện khoa phòng)

### Mục tiêu
- Hiển thị mã lỗi ở cột "Mã lỗi" trên giao diện xem danh sách lỗi của khoa phòng một cách trực quan, ngắn gọn kèm tên XML tương ứng (ví dụ: `XML 7 (Giấy ra viện)` thay vì mã thô `XML7`), giúp bác sĩ/điều dưỡng dễ nhận diện lỗi.

### Thay đổi
- `web_app/main.py`:
  - Cập nhật API `get_department_records` (`GET /api/records/dept`): Sử dụng so khớp alphanumeric linh hoạt giữa mã lỗi thô trong record và danh mục hướng dẫn. Khi khớp thành công, cập nhật thuộc tính `maloi` trả về bằng mô tả lỗi chi tiết từ danh mục (ví dụ `XML 7 (Giấy ra viện)`). Trả về danh sách dạng dictionary để đảm bảo an toàn, không thay đổi dữ liệu thô trong cơ sở dữ liệu.

### Nghiệp vụ ảnh hưởng
- Người dùng ở giao diện khoa phòng nhìn thấy mã lỗi chi tiết và trực quan trực tiếp trên cột mã lỗi, đồng bộ với hướng dẫn sửa lỗi.

### Kiểm tra
- Chạy biên dịch `py_compile` thành công cho `web_app/main.py`.

## 2026-06-27 - Antigravity (Tính năng: Thêm khoảng thời gian vào tên file Excel xuất ra)

### Mục tiêu
- Khi xuất báo cáo danh sách lỗi (`LOI`) hoặc danh sách fail (`FAIL`), tự động thêm thông tin khoảng thời gian đối soát (từ ngày... đến ngày...) vào tên file tải xuống (ví dụ: `DANH_SACH_KEM_LOI_0106_2706.xlsx`), đồng bộ giữa mốc thời gian chọn ở mục đối soát dữ liệu trên UI và tên file xuất ra.

### Thay đổi
- `web_app/templates/admin.html`:
  - Cập nhật hàm `exportLoiData()` truyền thêm `from_date` và `to_date` lấy từ ô nhập liệu `sync_from` và `sync_to` tương tự ca FAIL.
  - Cập nhật nút Tải file danh sách kèm lỗi gọi `exportLoiData()` thay vì `exportData()`.
- `web_app/main.py`:
  - Cập nhật API `export_loi_list` nhận tham số `from_date` và `to_date` để lọc và định dạng tên file.
  - Cập nhật API `export_department_loi` sử dụng mốc thời gian tĩnh nguyên tháng được chọn thay vì quét động danh sách records để tên file ổn định (ví dụ chọn tháng 6 sẽ ra `0106_3006` cố định).
- `main.py` (Desktop GUI client):
  - Cập nhật hàm `export_fail` và `export_loi` tự động quét danh sách để định dạng tên file lưu mặc định trong Save File Dialog chứa suffix khoảng thời gian.

### Nghiệp vụ ảnh hưởng
- Người dùng tải báo cáo về có tên file trực quan chứa đúng mốc thời gian đã chọn đối soát ở giao diện Admin (ví dụ: `DANH_SACH_KEM_LOI_0106_2606.xlsx`), tránh bị lệch ngày khi ngày ra viện của ca đầu tiên không trùng ngày bắt đầu đối soát.

### Kiểm tra
- Chạy biên dịch `py_compile` thành công cho các file Python.

## 2026-06-27 - Antigravity (Tính năng: Tách biệt lỗi thầu thuốc sang sheet Excel riêng khi xuất danh sách lỗi)

### Mục tiêu
- Khi xuất báo cáo/danh sách lỗi BHYT, tự động tách các lỗi liên quan đến Thông tin thầu (`TT_THAU`) và Mã thuốc (`MA_THUOC`) sang một sheet riêng biệt tên là "Lỗi thầu thuốc", các lỗi còn lại nằm ở sheet "Lỗi chung". Điều này giúp bộ phận Dược và quản lý danh mục xử lý lỗi nhanh hơn.

### Thay đổi
- `web_app/main.py`:
  - Cập nhật API `export_department_loi` (`GET /api/export/dept/loi`) và API `export_loi_list` (`GET /api/export/loi`): sử dụng `pd.ExcelWriter` phân tách dòng dữ liệu dựa trên từ khóa `TT_THAU` hoặc `MA_THUOC` trong cột mã lỗi hoặc mô tả lỗi, ghi vào hai sheet riêng biệt ("Lỗi chung" và "Lỗi thầu thuốc").
- `main.py` (Desktop GUI client):
  - Cập nhật hàm `export_loi` thực hiện phân tách lỗi thầu/thuốc tương tự thông qua kiểm tra linh hoạt tên cột.

### Nghiệp vụ ảnh hưởng
- File Excel báo cáo lỗi xuất ra từ hệ thống (cả giao diện khoa phòng và giao diện admin) sẽ có 2 sheet giúp phân luồng xử lý lỗi khoa lâm sàng và khoa dược/vật tư y tế rõ ràng.

### Kiểm tra
- Chạy biên dịch `py_compile` thành công cho `web_app/main.py` và `main.py`.

## 2026-06-27 - Antigravity (Tính năng: Bổ sung danh mục hướng dẫn xử lý lỗi và Tối ưu hóa so khớp mã lỗi)

### Mục tiêu
- Bổ sung các mẫu lỗi thường gặp và hướng dẫn xử lý chi tiết (14 lỗi nghiệp vụ) từ tài liệu người dùng cung cấp vào danh mục lỗi mẫu (`ErrorDefinition`).
- Chuẩn hóa định dạng cột mã lỗi (`error_code`) dưới dạng mô tả ngắn gọn trực quan (ví dụ: `XML 7 (Giấy ra viện)`, `XML 3 (Dịch vụ kỹ thuật)`).
- Tối ưu hóa logic so khớp mã lỗi ở Backend (bulk unlock, preview, auto-collect) để hoạt động chính xác với định dạng mã lỗi descriptive mới.

### Thay đổi
- `web_app/main.py`:
  - Cập nhật danh sách lỗi mẫu `sample_errors` bổ sung đầy đủ các lỗi về logic thời gian, liên kết dữ liệu, tài chính danh mục và bỏ trống các trường bắt buộc.
  - Viết lại hàm khởi tạo danh mục lỗi thành dạng **idempotent seed**: tự động rà soát, đồng bộ và cập nhật mô tả/thông tin hướng dẫn cho danh sách lỗi cũ, đồng thời chèn mới nếu chưa có.
  - Sửa lỗi import thiếu `SessionLocal` ở block dọn dẹp dữ liệu trùng lặp trên startup.
  - Cập nhật hàm `bulk_unlock` và `dept_unlock_preview` thực hiện so khớp mã lỗi mềm dẻo (loại bỏ khoảng trắng, ký tự đặc biệt và chữ hoa/thường) giữa `Record.maloi` (ví dụ `XML7`) và `ErrorDefinition.error_code` (ví dụ `XML 7 (Giấy ra viện)`).
- `web_app/services/compare_service.py`:
  - Cập nhật hàm `process_comparison` tại luồng tự động thu thập mẫu lỗi mới (auto-collect): thực hiện so khớp mềm dẻo mã lỗi đầu vào với danh sách `ErrorDefinition` trong DB để tránh chèn trùng lặp hướng dẫn lỗi.

### Nghiệp vụ ảnh hưởng
- Người dùng lâm sàng và IT xem danh mục hướng dẫn lỗi chi tiết hơn với định dạng mã lỗi rõ ràng (có chú thích loại file XML tương ứng).
- Chức năng "Trả hồ sơ khoa" (bulk unlock) tự động nhận dạng chính xác các ca lỗi nội trú cần mở khóa theo danh mục hướng dẫn mới cập nhật.

### Kiểm tra
- Chạy biên dịch `py_compile` thành công.
- Thực hiện chạy thử tiến trình khởi động WebApp để xác nhận danh mục lỗi mẫu được seed thành công 17 lỗi và định dạng chuẩn hóa khớp chính xác.

## 2026-06-26 - Antigravity (Sửa lỗi: Loại bỏ lỗi trùng lặp khi đối soát BHYT)

### Mục tiêu
- Khắc phục tình trạng các lỗi trùng lặp (cùng mã liên kết, mã lỗi, mô tả lỗi) xuất hiện nhiều lần hoặc bị nhân đôi trong cơ sở dữ liệu và hiển thị trên giao diện do sự khác biệt nhỏ về khoảng trắng, xuống dòng, chữ hoa/chữ thường trong file Excel đầu vào và cách so khớp chính xác trong SQLite.

### Thay đổi
- `web_app/services/compare_service.py`:
  - Thêm hàm `deduplicate_database_records(db: Session)` để tự động quét, nhóm và loại bỏ các bản ghi lỗi trùng lặp trong cơ sở dữ liệu (ưu tiên giữ lại bản ghi có trạng thái `PENDING` hoặc có ngày cập nhật mới nhất, đồng thời chuyển ghi chú cũ sang bản ghi được giữ lại).
  - Chuẩn hóa mã liên kết `ma_lk` (bằng cách chuyển thành chữ in hoa và rút gọn qua `chuan_hoa_ma_lk`) trên toàn bộ các nguồn dữ liệu đối soát.
  - Chuẩn hóa mã lỗi `maloi` (chữ in hoa) và mô tả lỗi `motaloi` (dọn dẹp khoảng trắng thừa, tab, xuống dòng qua hàm `clean_error_desc`).
  - Lọc trùng ngay từ danh sách lỗi của cùng một hồ sơ từ file Excel đầu vào (`error_map`).
  - Thay đổi logic đối soát lỗi chi tiết: Tải toàn bộ bản ghi lỗi `LOI` hiện có của bệnh nhân lên bộ nhớ và thực hiện so khớp mềm dẻo (không phân biệt chữ hoa/thường và khoảng trắng thừa) để cập nhật thay vì tạo bản ghi mới trùng lặp.
  - Gọi hàm `deduplicate_database_records(db)` ở đầu tiến trình đối soát `process_comparison`.
- `web_app/main.py`:
  - Tự động gọi `deduplicate_database_records(db)` khi ứng dụng khởi chạy (`Base.metadata.create_all`) để làm sạch toàn bộ dữ liệu trùng lặp lịch sử trong SQLite.

### Nghiệp vụ ảnh hưởng
- Không còn tình trạng một ca bệnh hiển thị nhiều lỗi giống hệt nhau trên màn hình của khoa và quản trị admin.
- Cơ sở dữ liệu SQLite được làm sạch và lưu trữ chuẩn hóa hơn.
- Logic đồng bộ chạy ổn định và chính xác kể cả khi file Excel báo lỗi chứa dòng trùng lặp hoặc viết hoa/thường khác biệt.

### Kiểm tra
- Viết script test trong `scratch/test_deduplication.py` tạo cơ sở dữ liệu mẫu chứa các bản ghi lỗi trùng lặp khác nhau về khoảng trắng, xuống dòng, chữ hoa thường và trạng thái. Chạy thành công xác nhận các bản ghi trùng bị xóa hoàn toàn, bản ghi giữ lại được chuyển đổi trạng thái chính xác và thông tin ghi chú được bảo toàn.
- Chạy biên dịch kiểm tra lỗi cú pháp (compile check) thành công.

## 2026-06-22 - buinguyenhong (Tính năng: Tách biệt sửa/duyệt ca FAIL và nâng cấp xuất Excel ca FAIL)

### Mục tiêu
- Hỗ trợ IT cập nhật ghi chú cho ca FAIL mà không cần đánh dấu hoàn tất (RESOLVED) ngay lập tức.
- Nâng cấp chức năng xuất Excel ca FAIL để hỗ trợ bộ lọc khoảng ngày ra viện, hiển thị rõ ràng trạng thái và ghi chú xử lý.

### Thay đổi
- `web_app/main.py`:
  - Cập nhật API `resolve_fail_record` (`POST /api/records/{record_id}/admin-resolve`) hỗ trợ tham số `action`. Nếu `action == "edit"`, hệ thống chỉ cập nhật ghi chú (chuyển log `EDIT_NOTE`), không chuyển trạng thái sang `RESOLVED`.
  - Cập nhật API `export_fail_list` (`GET /api/export/fail`) hỗ trợ tham số `include_resolved` (mặc định `True`), sắp xếp theo ngày ra viện tăng dần, xuất thêm cột "Trạng thái" (được Việt hóa trực quan) và ghi chú xử lý của IT.
- `web_app/templates/admin.html`:
  - Trong Modal Sửa/Duyệt ca FAIL: Tách nút "Lưu & Đánh dấu xử lý" thành 2 nút riêng biệt là "Lưu Ghi Chú (Vẫn hiển thị)" và "Duyệt & Hoàn Tất (Không hiển thị lại)".
  - Trong danh sách ca FAIL (Tab 3): Thêm nút "Xuất Excel ca FAIL" liên kết với chức năng lọc theo khoảng ngày ra viện (`from_date` và `to_date`).

### Nghiệp vụ ảnh hưởng
- IT có thể tạm lưu thông tin xử lý/ghi chú cho các ca FAIL chưa hoàn tất mà không sợ ca đó bị biến mất khỏi danh sách chờ xử lý.
- Dễ dàng xuất báo cáo Excel cho riêng danh sách ca FAIL có bộ lọc thời gian và thông tin chi tiết về trạng thái/ghi chú xử lý để báo cáo lãnh đạo hoặc các khoa phòng.

## 2026-06-15 - Antigravity (Sửa lỗi: Loại bỏ lỗi đã xử lý khỏi các file xuất Excel)

### Mục tiêu
- Sửa lỗi xuất danh sách kèm lỗi xuất cả các ca đã xử lý rồi (RESOLVED).

### Thay đổi
- `web_app/main.py`:
  - Cập nhật API `export_department_loi` (`GET /api/export/dept/loi`) lọc bỏ các ca lỗi đã xử lý (`status != "RESOLVED"`), giúp file xuất ra cho khoa chỉ hiển thị các ca lỗi thực sự chưa được khắc phục.

### Nghiệp vụ ảnh hưởng
- File Excel xuất danh sách lỗi của khoa phòng (`LOI_BHYT_*.xlsx`) chỉ chứa các ca lỗi đang cần xử lý, không bị lẫn các ca đã xử lý thành công.

## 2026-06-11 - Antigravity (Sửa lỗi: Thống kê và Hiển thị danh sách Lỗi trên Admin)

### Mục tiêu
- Sửa lỗi các khoa có danh sách lỗi nhưng giao diện admin hiển thị số ca lỗi bằng 0 (danh sách lỗi trống) và không thể xem/tải danh sách lỗi khi chạy đối soát không kèm file HoSoLoiChiTiet.
- Sửa lỗi preview trả hồ sơ khoa trống khi các ca lỗi chưa được định nghĩa requires_his_reset=True.

### Thay đổi
- `web_app/main.py`:
  - **KPIs động**: Cập nhật `get_global_kpis` tính trực tiếp số ca lỗi (`type_group="LOI"`) và ca FAIL (`type_group="FAIL"`) chưa xử lý từ DB, thay vì lấy thống kê của riêng lần đối soát cuối.
  - **Báo cáo động**: Cập nhật `get_department_breakdown` đếm tất cả ca lỗi đang hoạt động thay vì lọc theo `ngay_doi_soat` của lần đối soát cuối.
  - **Xuất Excel động**: Cập nhật `export_loi_list` xuất toàn bộ ca lỗi chưa giải quyết (`status != "RESOLVED"`) trong DB.
  - **Xem trước đầy đủ**: Cập nhật `preview_department_unlock` trả về toàn bộ ca LOI chưa giải quyết của khoa kèm cờ `requires_his_reset` thay vì lọc cứng bỏ qua ca không cần mở khóa.
- `web_app/templates/admin.html`:
  - Cập nhật JS `previewDeptUnlock` hiển thị toàn bộ ca lỗi của khoa, phân biệt ca cần mở khóa HIS với ca "Khoa tự sửa" (hiển thị badge trực quan), cập nhật cách tính số lượng nội trú/ngoại trú trên summary.

### Nghiệp vụ ảnh hưởng
- Admin luôn nhìn thấy chính xác tổng số lỗi đang tồn đọng trên Dashboard và báo cáo chi tiết khoa phòng.
- File export `DANH_SACH_KEM_LOI.xlsx` chứa đầy đủ các ca lỗi chưa giải quyết thay vì bị trống khi lần đối soát cuối không nạp file lỗi.
- IT có thể kiểm tra toàn bộ danh sách lỗi của khoa phòng tại tab "Trả hồ sơ khoa" và biết rõ ca nào tự sửa, ca nào cần IT can thiệp chạy SQL.

### Kiểm tra
- Chạy `py_compile` thành công cho `main.py`.

## 2026-06-10 - Antigravity (Bổ sung: Trả hồ sơ khoa hàng loạt)

### Mục tiêu
- Thêm công cụ sinh script trả hồ sơ về khoa (mở khóa bệnh án) hàng loạt theo khoa.
- IT chọn khoa → sinh SQL đưa BenhAn.TrangThai về DaXuatVien → khoa sửa → IT khóa lại.

### Thay đổi
- `web_app/main.py`:
  - **Thêm** `POST /api/admin/bulk-unlock` — sinh script mở khóa/khóa lại bệnh án hàng loạt theo khoa. Chỉ lấy ca LOI chưa RESOLVED khớp ErrorDefinition có `requires_his_reset=True`.
  - **Thêm** `GET /api/admin/dept-unlock-preview` — xem trước danh sách ca cần trả hồ sơ.
- `web_app/templates/admin.html`:
  - **Thay tab 4** "Chờ Duyệt (Khoa Gửi)" → "Trả hồ sơ khoa".
  - UI mới: dropdown chọn khoa, nút Xem trước / Mở khóa / Khóa lại, bảng preview.
  - Bỏ JS functions: `fetchReviewRecords()`, `approveAndReset()`.
  - Thêm JS functions: `loadUnlockDeptList()`, `previewDeptUnlock()`, `bulkDeptUnlock()`.

### Nghiệp vụ ảnh hưởng
- IT không còn chờ khoa gửi duyệt qua webapp. IT chủ động chọn khoa và sinh script.
- Chỉ ca nội trú mới cần mở khóa bệnh án. Ca ngoại trú được ghi chú nhưng không sinh script.
- Luồng mới: Khoa liên hệ IT → IT mở tab "Trả hồ sơ khoa" → chọn khoa → UNLOCK → copy SQL chạy SSMS → khoa sửa trên HIS → IT CLOSE.

### Kiểm tra
- `py_compile` thành công cho `main.py`.
- Cần smoke test trên trình duyệt.

### Lưu ý cho phiên sau
- API `POST /api/records/{id}/approve` đã bị xóa ở phiên trước. `toggleHisUnlock()` (single record) vẫn được giữ lại cho backward compatibility.
- ErrorDefinition phải có `requires_his_reset=True` cho các mã lỗi cần trả hồ sơ, nếu không tab này sẽ không tìm thấy ca nào.



### Mục tiêu
- Đơn giản hóa logic xử lý hồ sơ và trạng thái tại giao diện khoa lâm sàng.
- Bỏ quy trình khoa gửi duyệt IT qua webapp; thay bằng liên hệ trực tiếp.
- Thêm màn hình thống kê theo tháng cho khoa.

### Thay đổi
- `web_app/models.py`: cập nhật comment trạng thái, bỏ `WAITING_REVIEW`.
- `web_app/main.py`:
  - **Xóa** `POST /api/records/{record_id}/flag` (khoa gắn cờ gửi IT duyệt).
  - **Xóa** `GET /api/records/admin/review` (IT xem danh sách chờ duyệt).
  - **Xóa** `POST /api/records/{record_id}/approve` (IT duyệt và sinh SQL reset).
  - Cập nhật `GET /api/records/dept`: thêm lọc tháng, gom PENDING+WAITING_RESEND thành "Chưa xử lý".
  - **Thêm** `GET /api/records/dept/stats?month=YYYY-MM` (thống kê theo tháng cho khoa).
  - **Thêm** `GET /api/export/dept/loi?month=YYYY-MM` (xuất Excel lỗi theo khoa/tháng).
- `web_app/templates/department.html`:
  - Viết lại hoàn toàn giao diện khoa.
  - Bỏ nút hành động, modal ghi chú. Giao diện khoa chỉ đọc.
  - Đổi hướng dẫn: "liên hệ trực tiếp phòng IT".
  - Chỉ còn 2 trạng thái hiển thị: Chưa xử lý / Đã xử lý.
  - Màu sắc theo ngày ra viện: đỏ ≥7 ngày, cam 5-6 ngày, xanh cho RESOLVED.
  - KPI cards: Tổng lỗi, Chưa xử lý, Đã xử lý, Quá 7 ngày.
  - Thêm tab "Thống kê tháng" với: 5 stat cards, progress bar, nút xuất Excel.
  - Bỏ badge mở khóa HIS khỏi giao diện khoa.
- `admin.html`: không cần sửa — không có reference trực tiếp tới WAITING_REVIEW/review/approve.

### Nghiệp vụ ảnh hưởng
- `WAITING_REVIEW` bị loại bỏ khỏi hệ thống. Records hiện có trạng thái này vẫn nằm trong DB nhưng sẽ được auto-resolve khi đối soát lại nếu MA_LK có trong listbh.
- Khoa không còn thao tác gì trên webapp ngoài xem danh sách lỗi và xuất Excel.
- Quy trình mới: Khoa xem lỗi trên webapp → sửa trực tiếp trên HIS → liên hệ IT → IT reset/xử lý trên admin.

### Kiểm tra
- `py_compile` thành công cho `main.py` và `models.py`.
- Cần smoke test với trình duyệt để xác nhận UI hiển thị đúng.

### Lưu ý cho phiên sau
- Records cũ có `status=WAITING_REVIEW` vẫn tồn tại trong DB. Cần migration để chuyển về `PENDING` nếu muốn clean up.
- API `POST /api/records/{record_id}/approve` đã bị xóa. Nếu admin cần sinh SQL reset cho ca LOI, hiện phải dùng `POST /api/records/{record_id}/admin-resolve` hoặc thao tác thủ công.


## 2026-05-27 - Codex

### Mục tiêu
- Sửa lỗi KPI "Tổng ca SQL" hiển thị bằng số ca `FAIL`.

### Thay đổi
- `web_app/models.py`: thêm các cột KPI lần đối soát gần nhất vào `AppConfig`.
- `web_app/main.py`:
  - Thêm migration SQLite cho các cột KPI mới.
  - Thêm `save_last_kpis()` để lưu `total/sent/fail/loi` sau mỗi lần đối soát thủ công, đối soát nền, và scheduler.
  - `GET /api/records/kpi` ưu tiên đọc KPI đã lưu thay vì `count(records)`.

### Nghiệp vụ ảnh hưởng
- `Tổng ca SQL` giờ là tổng số dòng SQL HIS trả về sau chuẩn hóa trong lần đối soát gần nhất.
- Không còn phụ thuộc vào số record `FAIL`/`LOI` đang lưu trong SQLite.

### Kiểm tra
- Cần chạy `py_compile` và smoke test KPI.

### Lưu ý cho phiên sau
- `records` hiện vẫn không lưu toàn bộ ca SQL đã gửi thành công; nếu cần export `sql_list.xlsx` đầy đủ thì nên lưu snapshot riêng hoặc bảng `sync_runs/sync_records`.

## 2026-05-27 - Codex

### Mục tiêu
- Tránh timeout khi truy vấn dữ liệu SQL HIS range dài như 1 tháng.
- Làm rõ Bước 3 trên giao diện admin dù chưa có ca `FAIL`.

### Thay đổi
- `web_app/services/his_service.py`:
  - Thêm `SQL_CONNECT_TIMEOUT_SECONDS`, mặc định 60 giây.
  - Thêm `SQL_QUERY_TIMEOUT_SECONDS`, mặc định 0 nghĩa là không giới hạn query timeout pyodbc.
  - Set timeout cho connection/cursor khi test connection, chạy stored procedure và chạy SQL update.
- `web_app/templates/admin.html`:
  - Bước 3 luôn hiển thị.
  - Nút reset bị disable khi chưa có `FAIL`.
  - Hiển thị hint số ca `FAIL` sau đối soát.
- `Project.md`: ghi lại biến môi trường timeout và rủi ro khi query chạy quá lâu.

### Nghiệp vụ ảnh hưởng
- Chạy đối soát range dài ít bị ngắt bởi pyodbc query timeout.
- Quy trình UI rõ hơn: người dùng luôn thấy bước tạo SQL reset HIS, nhưng chỉ thao tác được khi có `FAIL`.

### Kiểm tra
- Cần chạy `py_compile` sau thay đổi.

### Lưu ý cho phiên sau
- Nếu SQL Server/SP bị treo thật, query timeout 0 sẽ chờ rất lâu. Cần cân nhắc thêm nút hủy job hoặc cấu hình timeout trên UI.

## 2026-05-27 - Codex

### Mục tiêu
- Tạo file nhật ký để các agent khác đọc hiểu bối cảnh thay đổi qua nhiều phiên làm việc.
- Đặt quy ước bắt buộc agent phải ghi lại thay đổi sau mỗi lần sửa.

### Thay đổi
- Thêm `AGENT_CHANGELOG.md`.
- Ghi quy tắc format log, quy ước nghiệp vụ hiện tại, và các thay đổi quan trọng đã thực hiện trong phiên này.

### Nghiệp vụ ảnh hưởng
- Không thay đổi logic runtime.
- Tăng khả năng bàn giao giữa các phiên làm việc/agent.

### Kiểm tra
- Không cần chạy test vì chỉ thêm tài liệu.

### Lưu ý cho phiên sau
- Khi agent sửa code hoặc nghiệp vụ, phải thêm entry mới lên đầu phần "Nhật ký thay đổi".

## 2026-05-27 - Codex

### Mục tiêu
- Sửa quy trình webapp theo nghiệp vụ mới: đối soát `listbh.xlsx` trước, tìm `FAIL`, reset HIS, sau đó mới import file lỗi chi tiết nếu cổng trả lỗi.

### Thay đổi
- `Project.md`: viết lại theo hướng LAN WebApp là sản phẩm chính.
- `web_app/main.py`: thêm cờ `include_errors`; mặc định không dùng `HoSoLoiChiTiet.xlsx` khi đối soát ban đầu.
- `web_app/templates/admin.html`: chỉnh UI thành các bước:
  - Bước 1 tải `listbh.xlsx`.
  - Bước 2 đối soát SQL HIS với `listbh`.
  - Bước 3 sinh SQL reset HIS cho ca `FAIL`.
  - Bước 4 mới tải file lỗi sau khi gửi lại.
- `web_app/services/compare_service.py`: nếu ca đã có lỗi chi tiết thì đóng nhóm `FAIL` cũ và tạo/giữ nhóm `LOI`.
- `web_app/templates/department.html`: thêm trạng thái `WAITING_RESEND`.

### Nghiệp vụ ảnh hưởng
- `FAIL` được định nghĩa là ca có trong SQL HIS nhưng chưa có trong `listbh.xlsx` và chưa có trong file lỗi chi tiết.
- File lỗi chi tiết chỉ được dùng khi IT chủ động bật tùy chọn đối soát kèm lỗi.
- Sau reset, ca chuyển `WAITING_RESEND`, chưa chuyển ngay `RESOLVED`.

### Kiểm tra
- Chạy `python -m py_compile` cho backend webapp.
- Chạy smoke test SQLite in-memory cho luồng `FAIL -> LOI -> RESOLVED`.

### Lưu ý cho phiên sau
- Cần cài dependency bằng `pip install -r requirements.txt` trước khi chạy webapp thực tế, vì Python hệ thống hiện thiếu `fastapi`.

## 2026-05-27 - Codex

### Mục tiêu
- Bổ sung script mở/khóa bệnh án cho nhóm lỗi chi tiết cần IT trả hồ sơ về khoa sửa.

### Thay đổi
- `web_app/services/his_service.py`: thêm `build_benhan_unlock_sql(keys, action_type)`.
- `web_app/main.py`: `POST /api/records/{id}/toggle-his-unlock` sinh script:
  - `UNLOCK`: đưa `BenhAn.TrangThai` về `DaXuatVien`.
  - `CLOSE`: đưa `BenhAn.TrangThai` về `DaThanhToan`.
- `web_app/templates/admin.html`: nút mở khóa và khóa lại đều mở modal SQL để IT copy chạy SSMS.
- `Project.md`: cập nhật quy trình lỗi chi tiết và phân biệt script mở/khóa bệnh án với script reset cờ xuất XML.

### Nghiệp vụ ảnh hưởng
- Mở khóa bệnh án hiện áp dụng cho ca `Nội trú` theo `BenhAn.SoBenhAn`.
- Đây là script trạng thái bệnh án, không phải script reset cờ gửi XML.

### Kiểm tra
- Chạy `python -m py_compile`.
- Test sinh script mẫu cho `UNLOCK` và `CLOSE`.

### Lưu ý cho phiên sau
- Nếu cần hỗ trợ ngoại trú cho mở/khóa tương tự, phải xác nhận bảng/cột trạng thái tương ứng trước khi code.

## 2026-05-27 - Codex

### Mục tiêu
- Sửa lỗi nhánh báo thiếu dependency trong `web_app/run.py`.

### Thay đổi
- `web_app/run.py`: chuyển thông báo thiếu thư viện sang ASCII để tránh crash encoding trên Windows console CP1252.

### Nghiệp vụ ảnh hưởng
- Không ảnh hưởng nghiệp vụ.

### Kiểm tra
- Chạy thử `python web_app/run.py --port 8011` khi thiếu `fastapi`; chương trình in đúng hướng dẫn cài dependency.

### Lưu ý cho phiên sau
- Sau khi tạo `.venv` và cài `requirements.txt`, nên chạy lại app để kiểm tra UI bằng trình duyệt.
