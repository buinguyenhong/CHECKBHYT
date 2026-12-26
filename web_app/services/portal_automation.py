import sys
import os
import re
import time
import glob
import datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Callable, Optional, Dict, Any, List, Union, Tuple
import pandas as pd

# Tự động cấu hình mã hóa UTF-8 cho stdout/stderr tránh lỗi charmap trên Windows Server
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
if hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

def safe_print(msg: str):
    try:
        print(msg)
    except Exception:
        try:
            print(msg.encode('ascii', 'replace').decode('ascii'))
        except Exception:
            pass

import base64
import threading

# Thư mục lưu trữ phiên đăng nhập và các tệp tải lên
SESSION_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "browser_session")
UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "uploaded_files")
TEMP_ERROR_DIR = os.path.join(UPLOAD_DIR, "temp_errors")

os.makedirs(SESSION_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(TEMP_ERROR_DIR, exist_ok=True)

SESSION_FILE = os.path.join(SESSION_DIR, "portal_storage_state.json")

# Danh sách log thời gian thực với số thứ tự tăng dần duy nhất (Monotonic sequence)
_portal_log_lock = threading.Lock()
_portal_log_seq: int = 0
portal_logs: List[Dict[str, Any]] = []

def add_portal_log(msg: str):
    global _portal_log_seq
    timestamp = datetime.datetime.now().strftime("%H:%M:%S")
    entry = f"[{timestamp}] {msg}"
    with _portal_log_lock:
        _portal_log_seq += 1
        seq = _portal_log_seq
        portal_logs.append({"id": seq, "text": entry})
        if len(portal_logs) > 600:
            portal_logs.pop(0)
    safe_print(f"[*] [PortalAutomation] {entry}")

def get_portal_logs_since(last_id: int) -> Tuple[List[str], int]:
    with _portal_log_lock:
        new_entries = [item for item in portal_logs if item["id"] > last_id]
        new_last_id = portal_logs[-1]["id"] if portal_logs else last_id
        return [item["text"] for item in new_entries], new_last_id


MA_LK_HEADERS = {"ma_lk", "mã liên kết", "mã_lk", "ma lk", "so_seri"}


def normalize_ma_lk_cc(value) -> str:
    """Chuẩn hóa MA_LK (strip, chuyển _CC/_cc sang /CC)."""
    try:
        from services.his_service import chuan_hoa_ma_lk
        return chuan_hoa_ma_lk(value)
    except ImportError:
        if value is None or (isinstance(value, float) and pd.isna(value)) or pd.isna(value):
            return ""
        s = str(value).strip()
        return re.sub(r"_cc", "/CC", s, flags=re.IGNORECASE)


def _extract_cell_text_fallback(cell) -> str:
    val = cell.value
    if val is None:
        return ""
    if cell.data_type in ("s", "str", "inlineStr") or isinstance(val, str):
        return str(val).strip()
    if cell.data_type == "n" or isinstance(val, (int, float, Decimal)):
        fmt = str(getattr(cell, "number_format", "") or "").strip()
        pos_fmt = fmt.split(";")[0].strip() if fmt else ""
        if pos_fmt and pos_fmt.lower() != "general" and pos_fmt != "@":
            m = re.search(r"[0#]\.([0#]+)", pos_fmt)
            if m and len(m.group(1).rstrip("#")) > 0:
                min_dec = len(m.group(1).rstrip("#"))
                try:
                    return str(Decimal(str(val)).quantize(Decimal("1." + ("0" * min_dec))))
                except (InvalidOperation, ValueError):
                    pass
        if isinstance(val, float) and val.is_integer():
            return str(int(val))
        return str(val).strip()
    if isinstance(val, float) and pd.isna(val):
        return ""
    return str(val).strip()


def read_excel_preserving_ma_lk_safe(file_source: Union[str, BytesIO, bytes]) -> pd.DataFrame:
    """Đọc Excel bảo toàn chuỗi và số 0 cuối cột MA_LK; tự fallback độc lập ngoài web_app."""
    try:
        from services.excel_service import read_excel_preserving_ma_lk
        return read_excel_preserving_ma_lk(file_source)
    except ImportError:
        pass

    import openpyxl
    df = pd.read_excel(file_source, dtype=str)
    if df.empty:
        return df
    raw_len = len(df)
    non_empty_mask = df.notna().any(axis=1)
    if not non_empty_mask.any():
        return df.iloc[0:0].copy()

    wb = None
    try:
        wb = openpyxl.load_workbook(file_source, read_only=True, data_only=True)
        ws = wb.active
        headers = next(ws.iter_rows(min_row=1, max_row=1, values_only=False), [])
        lk_cols = [
            (idx, str(h_cell.value or "").strip())
            for idx, h_cell in enumerate(headers)
            if str(h_cell.value or "").strip().lower() in MA_LK_HEADERS
            and str(h_cell.value or "").strip() in df.columns
        ]
        if lk_cols:
            max_idx = max(idx for idx, _ in lk_cols)
            extracted = {h_name: [] for _, h_name in lk_cols}
            for row in ws.iter_rows(min_row=2, max_row=raw_len + 1, min_col=1, max_col=max_idx + 1, values_only=False):
                for idx, h_name in lk_cols:
                    cell = row[idx] if idx < len(row) else None
                    extracted[h_name].append(_extract_cell_text_fallback(cell) if cell is not None else "")
            for _, h_name in lk_cols:
                vals = extracted[h_name]
                if len(vals) >= raw_len:
                    df[h_name] = vals[:raw_len]
    except Exception:
        pass
    finally:
        if wb is not None:
            try:
                wb.close()
            except Exception:
                pass
    return df.loc[non_empty_mask].reset_index(drop=True)


def write_df_preserving_text_excel_safe(df: pd.DataFrame, out_path: str) -> None:
    """Ghi DataFrame ra Excel (atomic) và định dạng Text (@) cho cột MA_LK."""
    try:
        from services.excel_service import _write_df_preserving_text_excel
        _write_df_preserving_text_excel(df, out_path)
        return
    except ImportError:
        pass

    tmp_path = f"{out_path}.{os.getpid()}.tmp.xlsx"
    try:
        try:
            with pd.ExcelWriter(tmp_path, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Sheet1")
                ws = writer.sheets["Sheet1"]
                header_cells = next(ws.iter_rows(min_row=1, max_row=1, values_only=False), [])
                lk_cols = [
                    idx + 1 for idx, h_cell in enumerate(header_cells)
                    if str(h_cell.value or "").strip().lower() in MA_LK_HEADERS
                ]
                if not lk_cols and len(header_cells) > 0:
                    lk_cols = [1]
                for col_idx in lk_cols:
                    for row in ws.iter_rows(min_row=2, min_col=col_idx, max_col=col_idx, values_only=False):
                        if isinstance(row[0].value, str):
                            row[0].number_format = "@"
        except Exception:
            df.to_excel(tmp_path, index=False)
        os.replace(tmp_path, out_path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


def find_listbh_key_col_safe(df: pd.DataFrame) -> Optional[str]:
    try:
        from services.excel_service import _find_listbh_columns
        key_col, _ = _find_listbh_columns(df)
        return key_col
    except ImportError:
        for c in ["Mã liên kết", "MA_LK", "MÃ LIÊN KẾT", "Mã Liên Kết", "MÃ_LK", "Ma_LK", "Mã LK", "SO_SERI"]:
            if c in df.columns:
                return c
        col_map = {str(c).lower(): c for c in df.columns}
        for c in ["mã liên kết", "ma_lk", "mã_lk", "ma lk"]:
            if c in col_map:
                return col_map[c]
        return None


def resolve_target_month_year(
    thang: Optional[Union[int, str]] = None,
    nam: Optional[Union[int, str]] = None,
    now: Optional[datetime.datetime] = None,
) -> Tuple[str, str]:
    """
    Chuẩn hóa (tháng, năm) quyết toán cho Luồng B.
    - Tháng: 1..12 (mặc định tháng hiện tại).
    - Nếu 'nam' không truyền và tháng chọn > tháng hiện tại (ví dụ tháng 1 tải tháng 12) -> tự lùi năm trước.
    """
    ref = now or datetime.datetime.now()
    if thang is not None and str(thang).strip().isdigit() and 1 <= int(str(thang).strip()) <= 12:
        m_int = int(str(thang).strip())
    else:
        m_int = ref.month

    if nam is not None and str(nam).strip().isdigit() and 2020 <= int(str(nam).strip()) <= 2100:
        y_int = int(str(nam).strip())
    else:
        y_int = ref.year - 1 if m_int > ref.month else ref.year

    return str(m_int), str(y_int)


def is_valid_xlsx_bytes(data: bytes) -> bool:
    """Kiểm tra signature PK ZIP của tệp .xlsx hợp lệ (tránh HTML báo lỗi/hết phiên)."""
    return bool(data) and len(data) >= 100 and data[:4] == b"PK\x03\x04"


def validate_listbh_excel_file(
    file_path: str,
    status_label: str,
    expected_total: Optional[int] = None,
    allow_empty: bool = False,
) -> Tuple[pd.DataFrame, int]:
    """
    Kiểm tra tính toàn vẹn của tệp Excel tải về ở Luồng B trước khi ghi đè listbh.xlsx:
    - Tệp tồn tại, đúng signature ZIP/XLSX, đọc được bằng openpyxl/pandas.
    - Chứa cột khóa chính MA_LK / Mã liên kết.
    - Không rỗng bất thường khi Cổng báo tổng số dòng > 0.
    """
    if not file_path or not os.path.exists(file_path):
        raise ValueError(f"Tệp '{status_label}' không tồn tại sau khi tải.")
    if os.path.getsize(file_path) < 100:
        raise ValueError(f"Tệp '{status_label}' có dung lượng quá nhỏ/rỗng.")

    with open(file_path, "rb") as f:
        head = f.read(4)
    if head != b"PK\x03\x04":
        raise ValueError(f"Tệp '{status_label}' không đúng định dạng .xlsx (có thể Cổng trả về trang HTML lỗi).")

    df = read_excel_preserving_ma_lk_safe(file_path)
    key_col = find_listbh_key_col_safe(df)
    if not key_col:
        raise ValueError(f"Tệp '{status_label}' thiếu cột 'Mã liên kết' / 'MA_LK'. Cột hiện có: {list(df.columns)}")

    n = len(df)
    if expected_total is not None and expected_total > 0 and n == 0:
        raise ValueError(
            f"Cổng BHYT báo '{status_label}' có {expected_total} hồ sơ nhưng tệp tải về chỉ có 0 dòng."
        )
    if not allow_empty and expected_total is None and n == 0:
        raise ValueError(f"Tệp '{status_label}' tải về có 0 dòng (nghi xuất trước khi lưới nạp xong).")

    return df, n


def normalize_warning_excel_to_loi_df(file_source: Union[str, BytesIO, bytes]) -> pd.DataFrame:
    """
    Chuẩn hóa file Excel 'Hồ sơ cảnh báo - Chưa đề nghị thanh toán' (DS HS Chưa ĐNTT)
    về cấu trúc file lỗi chi tiết để gộp chung vào HoSoLoiChiTiet.xlsx:
    - MA_LK: bảo toàn số 0 cuối, chuẩn hóa _CC -> /CC, loại dòng rỗng.
    - MALOI: giữ nguyên mã (258, 259...), cắt đuôi '.0' nếu Excel lưu dạng số.
    - MOTALOI: làm sạch ký tự xuống dòng '\n', gắn nhãn đầu 'DS cảnh báo: <Miêu tả>' (hoặc 'DS cảnh báo' nếu rỗng).
    - MA_GD: 'DS_CANH_BAO'.
    """
    std_cols = ["MA_GD", "MALOI", "MOTALOI", "MA_LK", "Ngày ra", "Tên bệnh nhân", "Mã thẻ"]
    df = read_excel_preserving_ma_lk_safe(file_source)
    if df is None or df.empty:
        return pd.DataFrame(columns=std_cols)

    def _find_col(candidates: List[str]) -> Optional[str]:
        for c in candidates:
            if c in df.columns:
                return c
        col_map = {str(c).strip().lower(): c for c in df.columns}
        for c in candidates:
            if c.lower() in col_map:
                return col_map[c.lower()]
        return None

    col_lk = _find_col(["Mã liên kết", "MA_LK", "MÃ LIÊN KẾT", "MÃ_LK", "Ma_LK", "Mã LK", "SO_SERI"])
    if not col_lk:
        raise ValueError(
            f"Tệp Hồ sơ cảnh báo thiếu cột khóa chính 'Mã liên kết' / 'MA_LK'. Các cột hiện có: {list(df.columns)}"
        )

    col_loi = _find_col(["Mã lỗi", "MALOI", "MÃ LỖI", "MaLoi"])
    col_mota = _find_col(["Miêu tả", "MIÊU TẢ", "Mieu ta", "MieuTa", "MOTALOI", "Mô tả lỗi", "MÔ TẢ LỖI", "MoTaLoi", "Nội dung lỗi"])
    col_ngay_ra = _find_col(["Ngày ra", "NGÀY RA", "NgayRa", "NGAY_RA", "Ngày ra viện"])
    col_ho_ten = _find_col(["Họ tên", "HỌ TÊN", "Tên bệnh nhân", "HO_TEN"])
    col_ma_the = _find_col(["Mã thẻ", "MÃ THẺ", "MA_THE"])

    def _clean_str(val: Any) -> str:
        if val is None or (isinstance(val, float) and pd.isna(val)) or pd.isna(val):
            return ""
        s = re.sub(r"\s+", " ", str(val)).strip()
        return "" if s.lower() in ("nan", "none", "null") else s

    def _clean_maloi(val: Any) -> str:
        s = _clean_str(val)
        return re.sub(r"\.0$", "", s)

    def _clean_mota(val: Any) -> str:
        s = _clean_str(val)
        if not s:
            return "DS cảnh báo"
        if s.lower().startswith("ds cảnh báo"):
            return s
        return f"DS cảnh báo: {s}"

    out_rows = []
    for _, row in df.iterrows():
        lk_val = normalize_ma_lk_cc(row.get(col_lk)).upper()
        if not lk_val:
            continue
        out_rows.append({
            "MA_GD": "DS_CANH_BAO",
            "MALOI": _clean_maloi(row.get(col_loi)) if col_loi else "",
            "MOTALOI": _clean_mota(row.get(col_mota)) if col_mota else "DS cảnh báo",
            "MA_LK": lk_val,
            "Ngày ra": _clean_str(row.get(col_ngay_ra)) if col_ngay_ra else "",
            "Tên bệnh nhân": _clean_str(row.get(col_ho_ten)) if col_ho_ten else "",
            "Mã thẻ": _clean_str(row.get(col_ma_the)) if col_ma_the else "",
        })

    if not out_rows:
        return pd.DataFrame(columns=std_cols)
    return pd.DataFrame(out_rows, columns=std_cols)


def launch_native_browser(playwright_instance, headless: bool = False):
    """
    Khởi chạy Google Chrome hoặc Microsoft Edge có sẵn trên Windows.
    Ép cửa sổ luôn hiển thị nổi bật lên màn hình (Foreground & Maximized).
    """
    browser_args = [
        "--start-maximized",
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
        "--disable-features=CalculateNativeWinOcclusion",
        "--window-position=0,0",
        "--no-sandbox"
    ]
    for channel in ["chrome", "msedge"]:
        try:
            browser = playwright_instance.chromium.launch(
                channel=channel,
                headless=headless,
                args=browser_args
            )
            safe_print(f"[*] Đã khởi chạy trình duyệt: {channel.upper()} có sẵn trên máy.")
            return browser
        except Exception:
            continue

    # Fallback nếu không có Chrome/Edge channel
    return playwright_instance.chromium.launch(
        headless=headless,
        args=browser_args
    )


# =========================================================================
# CAPTCHA MANAGER (AUTO-OCR + REMOTE WORKSTATION CAPTCHA BRIDGE)
# =========================================================================

class CaptchaManager:
    def __init__(self):
        self.waiting_event = threading.Event()
        self.refresh_event = threading.Event()
        self.current_captcha_b64: Optional[str] = None
        self.current_captcha_ocr: Optional[str] = None
        self.user_captcha_value: Optional[str] = None
        self.is_waiting: bool = False
        self.ocr_engine = None

    def get_ocr(self):
        if self.ocr_engine is None:
            try:
                import ddddocr
                self.ocr_engine = ddddocr.DdddOcr(show_ad=False)
                safe_print("[*] Đã kích hoạt thư viện Auto-OCR ddddocr thành công!")
            except Exception as e:
                safe_print(f"[*] Auto-OCR không khả dụng: {e}")
                self.ocr_engine = False
        return self.ocr_engine if self.ocr_engine is not False else None

    def reset(self):
        self.waiting_event.clear()
        self.refresh_event.clear()
        self.current_captcha_b64 = None
        self.current_captcha_ocr = None
        self.user_captcha_value = None
        self.is_waiting = False

captcha_mgr = CaptchaManager()


class PortalAutomationService:
    def __init__(
        self,
        base_url: str = "https://gdbhyt.baohiemxahoi.gov.vn/",
        ma_cskcb: str = "66232",
        username: str = "066091019320",
        password: str = "",
        session_file: Optional[str] = None,
        upload_dir: Optional[str] = None,
        temp_error_dir: Optional[str] = None,
        captcha_manager: Optional[CaptchaManager] = None,
        default_log_func: Optional[Callable[[str], None]] = None
    ):
        self.base_url = base_url
        self.ma_cskcb = ma_cskcb
        self.username = username
        self.password = password
        self.session_file = session_file or SESSION_FILE
        self.upload_dir = upload_dir or UPLOAD_DIR
        self.temp_error_dir = temp_error_dir or TEMP_ERROR_DIR
        self.captcha_mgr = captcha_manager or captcha_mgr
        self.default_log_func = default_log_func or add_portal_log
        os.makedirs(os.path.dirname(self.session_file), exist_ok=True)
        os.makedirs(self.upload_dir, exist_ok=True)
        os.makedirs(self.temp_error_dir, exist_ok=True)
        self.is_busy: bool = False
        self.current_flow: str = ""
        self.current_client_token: str = ""
        self.stop_requested: bool = False
        self._current_browser = None
        self._current_context = None

    def update_config(self, base_url: str = "", ma_cskcb: str = "", username: str = "", password: str = ""):
        if base_url: self.base_url = base_url
        if ma_cskcb: self.ma_cskcb = ma_cskcb
        if username: self.username = username
        if password: self.password = password

    def stop_current_flow(self) -> bool:
        """Yêu cầu dừng ngay lập tức luồng đang chạy"""
        if not self.is_busy and not self._current_browser:
            return False
        self.stop_requested = True
        self.captcha_mgr.reset()
        self.default_log_func("🛑 ĐÃ NHẬN LỆNH DỪNG TIẾN TRÌNH! Đang hủy các tác vụ và đóng trình duyệt...")
        try:
            if self._current_context:
                self._current_context.close()
        except Exception:
            pass
        try:
            if self._current_browser:
                self._current_browser.close()
        except Exception:
            pass
        return True

    def _ensure_login(self, page, log_func: Optional[Callable[[str], None]] = None):
        """
        Đảm bảo đăng nhập vào Cổng BHYT.
        Hỗ trợ:
        1. Kiểm tra session cũ còn hạn -> Bỏ qua không cần đăng nhập.
        2. Tự động điền Mã cơ sở, Tài khoản, Mật khẩu.
        3. Tự động giải Captcha bằng Auto-OCR (ddddocr).
        4. Nếu cần, chụp ảnh Captcha gửi trực tiếp về màn hình máy trạm để người dùng nhập từ xa.
        """
        def log(msg: str):
            if log_func:
                log_func(msg)
            safe_print(f"[*] [Login] {msg}")

        log(f"Đang truy cập Cổng BHYT: {self.base_url} ...")
        page.goto(self.base_url, timeout=90000, wait_until="load")
        time.sleep(1.0)

        # Đóng các popup thông báo nếu có
        try:
            btn_close_pop = page.locator(".dxpc-closeBtn, #btnKhong_CD, #btnKhong, input[value='Không']").first
            if btn_close_pop.is_visible(timeout=1500):
                btn_close_pop.click(force=True)
                time.sleep(0.5)
        except Exception:
            pass

        # 1. Kiểm tra xem phiên cũ còn hiệu lực không
        try:
            has_logout = page.locator("a:has-text('Đăng xuất'), a:has-text('Thoát'), #btnLogout").is_visible(timeout=2000)
            has_menu = page.locator("#HeaderMenu").is_visible(timeout=2000) or page.get_by_text("Hồ sơ đề nghị thanh toán").is_visible(timeout=2000)
            has_login_btn = page.locator("input[value='Đăng nhập'], #btnLogin, #btnDangNhap").is_visible(timeout=2000)
            
            if (has_logout or has_menu) and not has_login_btn:
                log("Phiên đăng nhập vẫn còn hiệu lực (Session Valid) ✅ -> Vào thẳng chức năng, KHÔNG cần đăng nhập lại!")
                return
        except Exception:
            pass

        # 2. Chưa đăng nhập -> Tự động điền form đăng nhập
        log(f"Điền mã cơ sở: {self.ma_cskcb}, tài khoản: {self.username}...")
        try:
            ma_inp = page.locator("#macskcb, input[name*='MaCSKCB'], input[id*='txtMaCSKCB'], input[placeholder*='Mã cơ sở']").first
            if ma_inp.is_visible(timeout=3000):
                ma_inp.fill(self.ma_cskcb)

            user_inp = page.locator("#username, input[name*='UserName'], input[id*='txtUserName'], input[placeholder*='Tên đăng nhập']").first
            if user_inp.is_visible(timeout=3000):
                user_inp.fill(self.username)

            if self.password:
                pass_inp = page.locator("#password, input[type='password'], input[name*='Password'], input[id*='txtPassword']").first
                if pass_inp.is_visible(timeout=3000):
                    pass_inp.fill(self.password)
        except Exception as fe:
            log(f"Điền thông tin đăng nhập: {fe}")

        # Helper lấy ảnh Captcha Base64
        def grab_captcha_b64() -> Optional[str]:
            for sel in ["#Captcha_IMG1", "img[src*='Captcha']", "img[src*='captcha']", "img[id*='Captcha']"]:
                try:
                    c_el = page.locator(sel).first
                    if c_el.is_visible(timeout=2000):
                        src = c_el.get_attribute("src") or ""
                        if "base64," in src:
                            return src.split("base64,")[1]
                        raw = c_el.screenshot()
                        return base64.b64encode(raw).decode('utf-8')
                except Exception:
                    pass
            return None

        login_success = False
        start_wait = time.time()
        last_log_t = start_wait
        self.captcha_mgr.reset()

        # 3.1: Thử tự động giải Captcha bằng ddddocr
        b64 = grab_captcha_b64()
        ocr = self.captcha_mgr.get_ocr()
        ocr_result = ""
        if ocr and b64:
            try:
                ocr_result = ocr.classification(base64.b64decode(b64)).strip()
                if len(ocr_result) >= 4:
                    log(f"🤖 [Auto-OCR] Nhận diện được mã Captcha: '{ocr_result}'. Đang thử tự động đăng nhập...")
                    cap_inp = page.locator("#Captcha_TB_I, input[name*='Captcha'], input[placeholder*='mã hiển thị']").first
                    if cap_inp.is_visible(timeout=2000):
                        cap_inp.fill(ocr_result)
                        login_btn = page.locator(".dxbButton:has-text('Đăng nhập'), input[value='Đăng nhập'], #btnLogin").first
                        if login_btn.is_visible(timeout=2000):
                            login_btn.click()
                        else:
                            cap_inp.press("Enter")
                        time.sleep(2.0)

                        has_logout = page.locator("a:has-text('Đăng xuất'), a:has-text('Thoát'), #btnLogout").is_visible()
                        has_menu = page.locator("#HeaderMenu").is_visible() or page.get_by_text("Hồ sơ đề nghị thanh toán").is_visible()
                        has_login_btn = page.locator("input[value='Đăng nhập'], #btnLogin, #btnDangNhap").is_visible()
                        has_pass_inp = page.locator("input[type='password']").is_visible()

                        if (has_logout or has_menu) and not has_login_btn and not has_pass_inp:
                            log(f"🎉 TỰ ĐỘNG GIẢI CAPTCHA THÀNH CÔNG ('{ocr_result}')! Đã đăng nhập vào Cổng BHYT ✅")
                            login_success = True
                        else:
                            log("⚠️ Mã Auto-OCR chưa chuẩn. Đang chuyển sang chế độ Popup chụp ảnh gửi về máy trạm...")
            except Exception as oe:
                log(f"Lưu ý Auto-OCR: {oe}")

        # 3.2: Nếu Auto-OCR chưa được -> Chụp ảnh Captcha gửi về giao diện Web máy trạm (Modal)
        if not login_success:
            b64 = grab_captcha_b64()
            ocr_text = ""
            if ocr and b64:
                try:
                    ocr_text = ocr.classification(base64.b64decode(b64)).strip()
                except Exception:
                    pass

            self.captcha_mgr.current_captcha_b64 = b64
            self.captcha_mgr.current_captcha_ocr = ocr_text
            self.captcha_mgr.is_waiting = True

            token_tag = f":{self.current_client_token}" if self.current_client_token else ""
            # Gửi lệnh mở Modal Captcha trên màn hình máy trạm
            log(f"[CAPTCHA_REQUIRED{token_tag}] data:image/png;base64,{b64}###{ocr_text}")
            log("👉 ĐÃ CHỤP ẢNH CAPTCHA VÀ GỬI VỀ MÀN HÌNH MÁY TRẠM. Vui lòng gõ mã trên Popup hiển thị...")

            while time.time() - start_wait < 180:
                if self.stop_requested:
                    log("🛑 Đã dừng chờ Captcha theo yêu cầu người dùng.")
                    self.captcha_mgr.reset()
                    break

                # Kiểm tra yêu cầu đổi mã Captcha từ máy trạm
                if self.captcha_mgr.refresh_event.is_set():
                    self.captcha_mgr.refresh_event.clear()
                    log("🔄 Đang đổi mã Captcha mới trên Cổng BHYT...")
                    try:
                        page.locator("#Captcha_IMG1, a:has-text('Đổi mã'), .dxeCaptcha_EIS").first.click(force=True)
                        time.sleep(1.0)
                    except Exception:
                        pass
                    b64 = grab_captcha_b64()
                    ocr_text = ocr.classification(base64.b64decode(b64)).strip() if ocr and b64 else ""
                    self.captcha_mgr.current_captcha_b64 = b64
                    self.captcha_mgr.current_captcha_ocr = ocr_text
                    log(f"[CAPTCHA_REQUIRED{token_tag}] data:image/png;base64,{b64}###{ocr_text}")

                # Kiểm tra nhận mã Captcha từ máy trạm gửi lên
                if self.captcha_mgr.waiting_event.is_set():
                    self.captcha_mgr.waiting_event.clear()
                    user_val = self.captcha_mgr.user_captcha_value
                    log(f"📥 Đã nhận mã Captcha từ máy trạm: '{user_val}'. Đang điền và đăng nhập...")
                    try:
                        cap_inp = page.locator("#Captcha_TB_I, input[name*='Captcha'], input[placeholder*='mã hiển thị']").first
                        cap_inp.click()
                        cap_inp.fill(user_val)
                        login_btn = page.locator(".dxbButton:has-text('Đăng nhập'), input[value='Đăng nhập'], #btnLogin").first
                        if login_btn.is_visible(timeout=2000):
                            login_btn.click()
                        else:
                            cap_inp.press("Enter")
                        time.sleep(2.0)

                        has_logout = page.locator("a:has-text('Đăng xuất'), a:has-text('Thoát'), #btnLogout").is_visible()
                        has_menu = page.locator("#HeaderMenu").is_visible() or page.get_by_text("Hồ sơ đề nghị thanh toán").is_visible()
                        has_login_btn = page.locator("input[value='Đăng nhập'], #btnLogin, #btnDangNhap").is_visible()
                        has_pass_inp = page.locator("input[type='password']").is_visible()

                        if (has_logout or has_menu) and not has_login_btn and not has_pass_inp:
                            log("🎉 ĐĂNG NHẬP THÀNH CÔNG! ✅")
                            log(f"[CAPTCHA_SUCCESS{token_tag}]")
                            login_success = True
                            self.captcha_mgr.reset()
                            break
                        else:
                            log("⚠️ Mã Captcha không chính xác. Đang chụp lại ảnh mới gửi về máy trạm...")
                            time.sleep(1.0)
                            b64 = grab_captcha_b64()
                            ocr_text = ocr.classification(base64.b64decode(b64)).strip() if ocr and b64 else ""
                            self.captcha_mgr.current_captcha_b64 = b64
                            self.captcha_mgr.current_captcha_ocr = ocr_text
                            log(f"[CAPTCHA_REQUIRED{token_tag}] data:image/png;base64,{b64}###{ocr_text}")
                    except Exception as le:
                        log(f"Lỗi đăng nhập: {le}")

                # Kiểm tra nếu đăng nhập trực tiếp trên trình duyệt
                try:
                    has_logout = page.locator("a:has-text('Đăng xuất'), a:has-text('Thoát'), #btnLogout").is_visible()
                    has_menu = page.locator("#HeaderMenu").is_visible() or page.get_by_text("Hồ sơ đề nghị thanh toán").is_visible()
                    has_login_btn = page.locator("input[value='Đăng nhập'], #btnLogin, #btnDangNhap").is_visible()
                    if (has_logout or has_menu) and not has_login_btn:
                        log("🎉 ĐĂNG NHẬP THÀNH CÔNG! ✅")
                        log(f"[CAPTCHA_SUCCESS{token_tag}]")
                        login_success = True
                        self.captcha_mgr.reset()
                        break
                except Exception:
                    pass

                now = time.time()
                if now - last_log_t >= 15:
                    elapsed = int(now - start_wait)
                    remaining = max(0, 180 - elapsed)
                    log(f"⏳ Đang chờ xác nhận Captcha... (Đã chờ {elapsed}s / còn lại {remaining}s)")
                    last_log_t = now

                time.sleep(0.5)

        self.captcha_mgr.reset()
        if self.stop_requested:
            raise Exception("Tiến trình đã bị dừng theo yêu cầu người dùng.")

        if not login_success:
            raise Exception("Quá thời gian 180 giây chờ nhập Captcha hoặc chưa hoàn tất Đăng nhập.")

        log("ĐĂNG NHẬP THÀNH CÔNG! ✅ Hệ thống đang lưu phiên làm việc...")
        try:
            page.context.storage_state(path=self.session_file)
            log("💾 Đã lưu phiên làm việc (Session) thành công!")
        except Exception as se:
            log(f"Lưu storage state: {se}")

    def _wait_for_grid_ready(self, page, timeout_ms: int = 600000, log_func: Optional[Callable[[str], None]] = None):
        """
        Chờ DevExpress Grid hoàn tất nạp dữ liệu (InCallback = false và các loading panels biến mất).
        Hỗ trợ timeout lên đến 10 phút (600,000ms), thông báo tiến trình mỗi 15s.
        """
        start_time = time.time()
        time.sleep(1.0)
        last_report = start_time

        while (time.time() - start_time) * 1000 < timeout_ms:
            if self.stop_requested:
                if log_func: log_func("🛑 Đã dừng chờ dữ liệu theo yêu cầu.")
                return False

            is_busy = False
            try:
                is_busy = page.evaluate("""() => {
                    // 1. Kiểm tra DevExpress Grid InCallback
                    const grid = window.gvDSKetQuaGuiHoso || window.gvDanhSachHoSo;
                    if (grid && typeof grid.InCallback === 'function' && grid.InCallback()) {
                        return true;
                    }

                    // Kiểm tra tất cả control DevExpress
                    const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                    if (cc && typeof cc.ForEachControl === 'function') {
                        let active = false;
                        cc.ForEachControl(c => {
                            if (c && typeof c.InCallback === 'function' && c.InCallback()) active = true;
                        });
                        if (active) return true;
                    }

                    // 2. Kiểm tra Grid Loading Panel
                    const gridLp = document.getElementById('gvDSKetQuaGuiHoso_LP') || document.getElementById('gvDanhSachHoSo_LP');
                    if (gridLp) {
                        const style = window.getComputedStyle(gridLp);
                        if (style.display !== 'none' && style.visibility !== 'hidden' && (gridLp.offsetWidth > 0 || gridLp.offsetHeight > 0)) {
                            return true;
                        }
                    }

                    // 3. Kiểm tra Loading Panel chung
                    const genLp = document.getElementById('_Loading');
                    if (genLp) {
                        const style = window.getComputedStyle(genLp);
                        if (style.display !== 'none' && style.visibility !== 'hidden' && (genLp.offsetWidth > 0 || genLp.offsetHeight > 0)) {
                            return true;
                        }
                    }

                    // 4. Loading mask chung
                    const masks = document.querySelectorAll('.dxgvLoadingDiv_EIS, .dxgvLoadingPanel_EIS, .dxlpLoadingPanelWithContent');
                    for (const m of masks) {
                        if (m.offsetParent !== null && window.getComputedStyle(m).display !== 'none') return true;
                    }

                    return false;
                }""")
            except Exception:
                is_busy = True

            if not is_busy:
                time.sleep(0.8)
                return True

            if time.time() - last_report >= 15:
                elapsed = int(time.time() - start_time)
                if log_func:
                    log_func(f"⏳ Máy chủ BHYT đang xử lý dữ liệu... (Đã chờ {elapsed}s / {int(timeout_ms/1000)}s)...")
                last_report = time.time()

            time.sleep(0.8)

        if log_func:
            log_func(f"⚠️ Cảnh báo: Đã chờ tối đa {int(timeout_ms/1000)}s. Tiếp tục các thao tác...")
        return False

    def _get_grid_pager_info(self, page, grid_name: str) -> Dict[str, Any]:
        """Đọc thông tin trang hiện tại, tổng số trang và tổng số dòng trên Pager DevExpress."""
        try:
            info = page.evaluate("""(gName) => {
                const res = {
                    current_page: null,
                    total_pages: null,
                    total_items: null,
                    visible_rows: null,
                    is_empty: false,
                    summary_text: ''
                };
                try {
                    const grid = window[gName] || (window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection().GetByName(gName) : null);
                    if (grid && typeof grid.GetVisibleRowsOnPage === 'function') {
                        res.visible_rows = grid.GetVisibleRowsOnPage();
                    }
                    const pager = document.getElementById(gName + '_DXPagerBottom');
                    if (pager) {
                        const sumEl = pager.querySelector('.dxp-summary') || pager;
                        const txt = (sumEl.innerText || sumEl.textContent || '').replace(/\\s+/g, ' ').trim();
                        res.summary_text = txt;
                        // Ví dụ: "Page 1 of 12 (1154 items)" hoặc "Trang 1 / 12 (1.154 mục)"
                        const mPage = txt.match(/(?:Page|Trang)\\s+(\\d+)\\s*(?:of|\\/)\\s*(\\d+)/i);
                        if (mPage) {
                            res.current_page = parseInt(mPage[1], 10);
                            res.total_pages = parseInt(mPage[2], 10);
                        }
                        const mItems = txt.match(/\\(([\\d\\.,]+)\\s*(?:items|mục|bản ghi|hồ sơ)?\\)/i);
                        if (mItems) {
                            const digits = mItems[1].replace(/[^\\d]/g, '');
                            if (digits) res.total_items = parseInt(digits, 10);
                        }
                    }
                    const emptyRow = document.querySelector('#' + gName + ' .dxgvEmptyDataRow_EIS, #' + gName + ' .dxgvEmptyDataRow');
                    if (emptyRow && emptyRow.offsetParent !== null) {
                        res.is_empty = true;
                        if (res.total_items === null) res.total_items = 0;
                    } else if (res.visible_rows === 0 && res.total_items === 0) {
                        res.is_empty = true;
                    }
                } catch (e) {}
                return res;
            }""", grid_name)
            return info if isinstance(info, dict) else {"current_page": None, "total_pages": None, "total_items": None, "visible_rows": None, "is_empty": False, "summary_text": ""}
        except Exception:
            return {"current_page": None, "total_pages": None, "total_items": None, "visible_rows": None, "is_empty": False, "summary_text": ""}

    def _wait_for_grid_callback_cycle(
        self,
        page,
        grid_name: str,
        trigger_fn: Callable[[], None],
        timeout_ms: int = 1200000,
        log_func: Optional[Callable[[str], None]] = None,
    ) -> bool:
        """
        Gắn hook BeginCallback/EndCallback vào DevExpress Grid trước khi kích hoạt thao tác,
        chờ tối đa 5s cho callback bắt đầu (tránh cuộc đua với 1s sleep cố định), sau đó chờ tới khi EndCallback hoàn tất.
        """
        pre_info = self._get_grid_pager_info(page, grid_name)
        pre_summary = pre_info.get("summary_text", "")
        hook_installed = False

        try:
            hook_installed = bool(page.evaluate("""(gName) => {
                try {
                    const grid = window[gName] || (window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection().GetByName(gName) : null);
                    window['__cbStarted_' + gName] = false;
                    window['__cbDone_' + gName] = false;
                    if (!grid) return false;
                    const onBegin = () => { window['__cbStarted_' + gName] = true; window['__cbDone_' + gName] = false; };
                    const onEnd = () => { window['__cbDone_' + gName] = true; };
                    window['__cbBeginFn_' + gName] = onBegin;
                    window['__cbEndFn_' + gName] = onEnd;
                    if (grid.BeginCallback && typeof grid.BeginCallback.AddHandler === 'function') {
                        grid.BeginCallback.AddHandler(onBegin);
                    }
                    if (grid.EndCallback && typeof grid.EndCallback.AddHandler === 'function') {
                        grid.EndCallback.AddHandler(onEnd);
                        return true;
                    }
                } catch (e) {}
                return false;
            }""", grid_name))
        except Exception:
            hook_installed = False

        try:
            trigger_fn()

            # Chờ tối đa 5.0s xem callback/loading có thực sự khởi phát không
            wait_start = time.time()
            detected_activity = False
            while time.time() - wait_start < 5.0:
                if self.stop_requested:
                    return False
                try:
                    state = page.evaluate("""({gName, prevSum}) => {
                        const grid = window[gName] || (window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection().GetByName(gName) : null);
                        const inCb = Boolean(grid && typeof grid.InCallback === 'function' && grid.InCallback());
                        const started = Boolean(window['__cbStarted_' + gName]);
                        const done = Boolean(window['__cbDone_' + gName]);
                        const lp = document.getElementById(gName + '_LP') || document.getElementById('_Loading');
                        const lpVis = Boolean(lp && window.getComputedStyle(lp).display !== 'none' && lp.offsetParent !== null);
                        const pager = document.getElementById(gName + '_DXPagerBottom');
                        const sumTxt = pager ? ((pager.querySelector('.dxp-summary') || pager).innerText || '').replace(/\\s+/g, ' ').trim() : '';
                        const sumChanged = Boolean(prevSum && sumTxt && sumTxt !== prevSum);
                        return { inCb, started, done, lpVis, sumChanged };
                    }""", {"gName": grid_name, "prevSum": pre_summary})
                    if state.get("inCb") or state.get("started") or state.get("done") or state.get("lpVis") or state.get("sumChanged"):
                        detected_activity = True
                        break
                except Exception:
                    pass
                time.sleep(0.25)

            if hook_installed and detected_activity:
                cb_wait_start = time.time()
                last_cb_log = cb_wait_start
                while (time.time() - cb_wait_start) * 1000 < timeout_ms:
                    if self.stop_requested:
                        return False
                    try:
                        status_cb = page.evaluate("""(gName) => {
                            const grid = window[gName] || (window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection().GetByName(gName) : null);
                            const inCb = Boolean(grid && typeof grid.InCallback === 'function' && grid.InCallback());
                            const done = Boolean(window['__cbDone_' + gName]);
                            return { done, inCb };
                        }""", grid_name)
                        if status_cb.get("done") and not status_cb.get("inCb"):
                            break
                    except Exception:
                        break
                    if time.time() - last_cb_log >= 15:
                        elapsed = int(time.time() - cb_wait_start)
                        if log_func:
                            log_func(f"⏳ Đang chờ Cổng BHYT hoàn tất callback dữ liệu... ({elapsed}s)")
                        last_cb_log = time.time()
                    time.sleep(0.4)

            return self._wait_for_grid_ready(page, timeout_ms=timeout_ms, log_func=log_func)
        finally:
            try:
                page.evaluate("""(gName) => {
                    try {
                        const grid = window[gName] || (window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection().GetByName(gName) : null);
                        if (grid && grid.BeginCallback && typeof grid.BeginCallback.RemoveHandler === 'function' && window['__cbBeginFn_' + gName]) {
                            grid.BeginCallback.RemoveHandler(window['__cbBeginFn_' + gName]);
                        }
                        if (grid && grid.EndCallback && typeof grid.EndCallback.RemoveHandler === 'function' && window['__cbEndFn_' + gName]) {
                            grid.EndCallback.RemoveHandler(window['__cbEndFn_' + gName]);
                        }
                    } catch (e) {}
                }""", grid_name)
            except Exception:
                pass

    def _goto_next_grid_page(
        self,
        page,
        grid_name: str,
        next_page_num: int,
        log_func: Optional[Callable[[str], None]] = None,
    ) -> bool:
        """
        Chuyển sang trang tiếp theo trên DevExpress Grid (hỗ trợ vượt quá trang 10):
        1. DevExpress API GotoPage(next_page_num - 1).
        2. Fallback click số trang trên thanh phân trang (.dxp-num).
        3. Fallback click nút Next (PBN / img alt*='Next').
        """
        pager_info = self._get_grid_pager_info(page, grid_name)
        pre_page = pager_info.get("current_page")
        total_pages = pager_info.get("total_pages")
        if total_pages is not None and next_page_num > total_pages:
            return False

        target_idx = next_page_num - 1

        # Cách 1: DevExpress Client API GotoPage (0-based)
        api_available = False
        try:
            api_available = bool(page.evaluate("""(gName) => {
                const grid = window[gName] || (window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection().GetByName(gName) : null);
                return Boolean(grid && typeof grid.GotoPage === 'function');
            }""", grid_name))
        except Exception:
            api_available = False

        if api_available:
            def _trigger_goto():
                page.evaluate("""({gName, idx}) => {
                    const grid = window[gName] || (window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection().GetByName(gName) : null);
                    if (grid && typeof grid.GotoPage === 'function') grid.GotoPage(idx);
                }""", {"gName": grid_name, "idx": target_idx})

            self._wait_for_grid_callback_cycle(page, grid_name, _trigger_goto, timeout_ms=600000, log_func=log_func)
            after_info = self._get_grid_pager_info(page, grid_name)
            after_page = after_info.get("current_page")
            if after_page is None or after_page >= next_page_num or (pre_page is not None and after_page > pre_page):
                return True

        # Cách 2: Click số trang trên Pager
        pager = page.locator(f"#{grid_name}_DXPagerBottom")
        num_btn = pager.locator(".dxp-num").filter(has_text=re.compile(rf"^{next_page_num}$"))
        if num_btn.count() > 0:
            self._wait_for_grid_callback_cycle(
                page,
                grid_name,
                lambda: num_btn.first.click(force=True),
                timeout_ms=600000,
                log_func=log_func,
            )
            return True

        # Cách 3: Click nút Next trên Pager (không bị disable)
        next_arrow = pager.locator("a.dxp-button:not(.dxp-disabledButton):has(img[alt*='Next']), a.dxp-button[onclick*='PBN']:not(.dxp-disabledButton)")
        if next_arrow.count() > 0:
            self._wait_for_grid_callback_cycle(
                page,
                grid_name,
                lambda: next_arrow.first.click(force=True),
                timeout_ms=600000,
                log_func=log_func,
            )
            after_info = self._get_grid_pager_info(page, grid_name)
            after_page = after_info.get("current_page")
            if pre_page is None or after_page is None or after_page > pre_page:
                return True

        return False

    def _extract_records_from_grid(self, page) -> List[Dict[str, Any]]:
        """
        Quét toàn bộ danh sách mã giao dịch (maGD) và STT trên bảng hiện tại.
        Kết hợp 3 cơ chế quét: Quét hàng DevExpress Grid, Quét liên kết <a>, Quét ô <td>.
        """
        try:
            return page.evaluate("""() => {
                const records = [];

                // Cách 1: Quét trực tiếp các hàng dữ liệu của bảng DevExpress
                const dataRows = Array.from(document.querySelectorAll('.dxgvDataRow_EIS, tr[id*="DXDataRow"], tr.dxgvDataRow, #gvDSKetQuaGuiHoso tr'));
                for (let i = 0; i < dataRows.length; i++) {
                    const row = dataRows[i];
                    const rowText = (row.innerText || row.textContent || '');
                    const match = rowText.match(/HSKCB[0-9A-Za-z_]+/);
                    if (match) {
                        const maGD = match[0];
                        let stt = 0;
                        if (row.cells && row.cells.length > 0) {
                            const parsed = parseInt((row.cells[0].innerText || '').trim(), 10);
                            if (!isNaN(parsed) && parsed > 0) stt = parsed;
                        }
                        if (!stt) stt = records.length + 1;

                        if (!records.some(r => r.maGD === maGD)) {
                            records.push({ stt, maGD });
                        }
                    }
                }

                if (records.length > 0) return records;

                // Cách 2: Quét tất cả các thẻ <a> (href, onclick, text)
                const allLinks = Array.from(document.querySelectorAll('a'));
                for (const a of allLinks) {
                    const rawText = (a.innerText || a.textContent || '').replace(/[\\r\\n\\t]/g, '').trim();
                    const onclick = a.getAttribute('onclick') || '';
                    const href = a.getAttribute('href') || '';
                    const combined = href + ' ' + onclick + ' ' + rawText;

                    const match = combined.match(/HSKCB[0-9A-Za-z_]+/);
                    if (match) {
                        const maGD = match[0];
                        const tr = a.closest('tr');
                        let stt = 0;
                        if (tr && tr.cells && tr.cells.length > 0) {
                            const parsed = parseInt((tr.cells[0].innerText || '').trim(), 10);
                            if (!isNaN(parsed) && parsed > 0) stt = parsed;
                        }
                        if (!stt) stt = records.length + 1;

                        if (!records.some(r => r.maGD === maGD)) {
                            records.push({ stt, maGD });
                        }
                    }
                }

                if (records.length > 0) return records;

                // Cách 3: Quét bất kỳ ô <td> nào có chứa chuỗi HSKCB
                const allCells = Array.from(document.querySelectorAll('td'));
                for (const td of allCells) {
                    const match = (td.innerText || '').match(/HSKCB[0-9A-Za-z_]+/);
                    if (match) {
                        const maGD = match[0];
                        const tr = td.closest('tr');
                        let stt = 0;
                        if (tr && tr.cells && tr.cells.length > 0) {
                            const parsed = parseInt((tr.cells[0].innerText || '').trim(), 10);
                            if (!isNaN(parsed) && parsed > 0) stt = parsed;
                        }
                        if (!stt) stt = records.length + 1;

                        if (!records.some(r => r.maGD === maGD)) {
                            records.push({ stt, maGD });
                        }
                    }
                }

                return records;
            }""")
        except Exception as e:
            safe_print(f"[*] Lỗi extract records: {e}")
            return []

    def _download_direct_record(
        self,
        page,
        ma_gd: str,
        stt: int,
        save_dir: str,
        log_func: Optional[Callable[[str], None]] = None,
        max_retries: int = 3
    ) -> Optional[str]:
        """
        Tải file trực tiếp qua Direct HTTP Endpoint: ExportExcelKPG_New?maGd={maGD}.
        Sử dụng page.request.get() với session cookie hiện tại của trình duyệt.
        """
        def log(msg: str):
            if log_func: log_func(msg)
            safe_print(f"[*] [DownloadDirect] {msg}")

        download_url = f"{self.base_url.rstrip('/')}/DanhSachKetQuaGuiHoSoQD130/ExportExcelKPG_New?maGd={ma_gd}"
        file_name = f"STT_{str(stt).zfill(4)}_{ma_gd}.xlsx"
        file_path = os.path.join(save_dir, file_name)

        # Nếu file đã có và dung lượng hợp lệ + đúng định dạng .xlsx thì bỏ qua
        if os.path.exists(file_path) and os.path.getsize(file_path) > 1024:
            try:
                with open(file_path, "rb") as existing_f:
                    if is_valid_xlsx_bytes(existing_f.read(4) + b"\x00" * 100):
                        log(f"✅ [STT {stt}] Đã có sẵn file: {file_name}, bỏ qua không tải lại.")
                        return file_path
            except Exception:
                pass

        for attempt in range(1, max_retries + 1):
            tmp_path = f"{file_path}.{os.getpid()}.tmp"
            try:
                log(f"⚡ [STT {stt}] Đang tải hồ sơ {ma_gd} (Lần {attempt})...")
                response = page.request.get(download_url, timeout=60000)

                if not response.ok:
                    raise Exception(f"HTTP Status {response.status}: {response.status_text}")

                body = response.body()
                if not body or len(body) < 500:
                    raise Exception(f"Dữ liệu tải về quá nhỏ ({len(body) if body else 0} bytes), có thể do phiên hết hạn.")
                if not is_valid_xlsx_bytes(body):
                    raise Exception("Dữ liệu trả về không phải tệp .xlsx hợp lệ (nghi trang HTML lỗi hoặc phiên bị ngắt).")

                with open(tmp_path, "wb") as f:
                    f.write(body)
                os.replace(tmp_path, file_path)

                kb_size = round(len(body) / 1024, 1)
                log(f"✅ [STT {stt}] Tải thành công ({kb_size} KB) -> {file_name}")
                return file_path
            except Exception as err:
                log(f"⚠️ [STT {stt}] Lỗi tải lần {attempt}: {err}")
                if attempt < max_retries:
                    time.sleep(2.0 * attempt)
                else:
                    log(f"❌ [STT {stt}] Thất bại sau {max_retries} lần thử: {ma_gd}")
                    return None
            finally:
                if os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except Exception:
                        pass

    def merge_excel_files(
        self,
        download_dir: str,
        output_file_path: str,
        log_func: Optional[Callable[[str], None]] = None
    ) -> Dict[str, Any]:
        """
        Gộp tất cả các file .xlsx trong download_dir thành 1 file Excel duy nhất
        và loại bỏ các dòng dữ liệu trùng lặp (chuẩn theo logic merger.js).
        """
        def log(msg: str):
            if log_func: log_func(msg)
            safe_print(f"[*] [MergeExcel] {msg}")

        if not os.path.exists(download_dir):
            raise Exception(f"Thư mục {download_dir} không tồn tại.")

        out_abs = os.path.abspath(output_file_path)
        files = [
            os.path.join(download_dir, f)
            for f in os.listdir(download_dir)
            if f.endswith('.xlsx')
            and not f.startswith('~$')
            and not f.startswith('KetQua_TongHop')
            and os.path.abspath(os.path.join(download_dir, f)) != out_abs
        ]

        if not files:
            # Tạo file rỗng nếu chưa có dữ liệu
            empty_df = pd.DataFrame(columns=["MA_LK", "MALOI", "MOTALOI", "Ngày ra", "Tên bệnh nhân", "Mã thẻ"])
            empty_df.to_excel(output_file_path, index=False)
            return {
                "total_files": 0,
                "total_records": 0,
                "unique_records": 0,
                "duplicates_removed": 0,
                "failed_files": [],
                "failed_file_count": 0,
                "output_path": output_file_path
            }

        log(f"📊 Bắt đầu quét {len(files)} file Excel để gộp và khử trùng dữ liệu...")

        all_dfs = []
        failed_files = []
        total_data_rows = 0

        for i, file_p in enumerate(files):
            try:
                df = read_excel_preserving_ma_lk_safe(file_p)
                if not df.empty:
                    total_data_rows += len(df)
                    all_dfs.append(df)
                if (i + 1) % 15 == 0 or i == len(files) - 1:
                    log(f"  -> Đang đọc file {i + 1}/{len(files)} ({os.path.basename(file_p)})...")
            except Exception as e:
                fname_err = os.path.basename(file_p)
                failed_files.append(fname_err)
                log(f"⚠️ Không thể đọc file {fname_err}: {e}")

        if not all_dfs:
            empty_df = pd.DataFrame(columns=["MA_LK", "MALOI", "MOTALOI", "Ngày ra", "Tên bệnh nhân", "Mã thẻ"])
            empty_df.to_excel(output_file_path, index=False)
            return {
                "total_files": len(files),
                "total_records": 0,
                "unique_records": 0,
                "duplicates_removed": 0,
                "failed_files": failed_files,
                "failed_file_count": len(failed_files),
                "output_path": output_file_path
            }

        combined_df = pd.concat(all_dfs, ignore_index=True)

        # Chuẩn hóa _CC -> /CC trên cột MA_LK ngay khi gộp để đồng bộ với SQL Server HIS
        for col in combined_df.columns:
            if str(col).strip().lower() in MA_LK_HEADERS:
                combined_df[col] = combined_df[col].map(normalize_ma_lk_cc)

        # Khử trùng lặp theo nội dung lỗi (loại trừ cột STT, TT, MA_GD để tránh lặp khi gửi nhiều lần)
        # Chuẩn hóa khoảng trắng và hoa/thường trên cột tạm để bắt sạch dòng trùng nhưng vẫn giữ nguyên giá trị hiển thị gốc
        ignore_dedup = {"STT", "TT", "MA_GD", "MÃ GD", "MAGD"}
        subset_cols = [c for c in combined_df.columns if str(c).strip().upper() not in ignore_dedup]
        if not subset_cols:
            subset_cols = list(combined_df.columns)

        upper_cols = {"MA_LK", "MÃ LIÊN KẾT", "MÃ_LK", "MA LK", "SO_SERI", "MALOI", "MÃ LỖI", "MA LOI"}
        lower_cols = {"MOTALOI", "MÔ TẢ LỖI", "MO TA LOI", "NỘI DUNG LỖI", "NOI DUNG LOI"}
        tmp_dedup_cols = []
        for idx_c, col in enumerate(subset_cols):
            tmp_col = f"__dedup_tmp_{idx_c}"
            col_up = str(col).strip().upper()

            def _norm_dedup_cell(v, _up=col_up in upper_cols, _lo=col_up in lower_cols):
                if v is None or (isinstance(v, float) and pd.isna(v)) or pd.isna(v):
                    return ""
                s = re.sub(r"\s+", " ", str(v)).strip()
                if _up:
                    return s.upper()
                if _lo:
                    return s.lower()
                return s

            combined_df[tmp_col] = combined_df[col].map(_norm_dedup_cell)
            tmp_dedup_cols.append(tmp_col)

        unique_df = (
            combined_df.drop_duplicates(subset=tmp_dedup_cols, keep='first')
            .drop(columns=tmp_dedup_cols)
            .reset_index(drop=True)
        )
        unique_data_rows = len(unique_df)
        duplicates_removed = total_data_rows - unique_data_rows

        log(f"💾 Đang ghi file Excel tổng hợp ra: {output_file_path}...")
        write_df_preserving_text_excel_safe(unique_df, output_file_path)

        log("🎉 GỘP HOÀN TẤT:")
        log(f"   - Tổng số file xử lý: {len(files)} file")
        log(f"   - Tổng số dòng đọc được: {total_data_rows} dòng")
        log(f"   - Số dòng giữ lại (duy nhất): {unique_data_rows} dòng")
        log(f"   - Số dòng trùng lặp đã loại bỏ: {duplicates_removed} dòng")
        log(f"   - File kết quả: {output_file_path}")

        return {
            "total_files": len(files),
            "total_records": total_data_rows,
            "unique_records": unique_data_rows,
            "duplicates_removed": duplicates_removed,
            "failed_files": failed_files,
            "failed_file_count": len(failed_files),
            "output_path": output_file_path
        }

    # =========================================================================
    # TẢI & CHUẨN HÓA DANH SÁCH HỒ SƠ CẢNH BÁO - CHƯA ĐỀ NGHỊ THANH TOÁN
    # =========================================================================
    def _download_warning_list_on_page(
        self,
        page,
        thang: Optional[Union[int, str]] = None,
        nam: Optional[Union[int, str]] = None,
        save_dir: Optional[str] = None,
        log_func: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        """
        Sử dụng phiên trình duyệt đang đăng nhập để vào /DanhSachHSKCB/Index,
        chọn Kỳ quyết toán Tháng/Năm, Trạng thái HS = 'Hồ sơ cảnh báo',
        Trạng thái TT = 'Chưa đề nghị thanh toán', xuất Excel, chuẩn hóa nhãn
        'DS cảnh báo' và lưu thành STT_9999_DS_CANH_BAO.xlsx trong save_dir.
        """
        def log(msg: str):
            if log_func:
                log_func(msg)
            safe_print(f"[*] [WarningList] {msg}")

        target_month, target_year = resolve_target_month_year(thang=thang, nam=nam)
        out_dir = save_dir or self.temp_error_dir
        os.makedirs(out_dir, exist_ok=True)
        temp_raw_path = os.path.join(self.upload_dir, "temp_hoso_canhbao_raw.xlsx")
        norm_path = os.path.join(out_dir, "STT_9999_DS_CANH_BAO.xlsx")

        log(f"📌 [Cảnh báo] Điều hướng đến /DanhSachHSKCB/Index (Tháng {target_month}/{target_year} — Hồ sơ cảnh báo / Chưa đề nghị thanh toán)...")
        target_url = f"{self.base_url.rstrip('/')}/DanhSachHSKCB/Index"
        try:
            page.goto(target_url, timeout=90000, wait_until="load")
        except Exception as e:
            log(f"Lưu ý điều hướng /DanhSachHSKCB/Index: {e}")

        page.wait_for_selector("#gvDanhSachHoSo, #bt_TimKiem, #btnExport, #cb_TrangThaiTT", timeout=60000)
        self._wait_for_grid_ready(page, timeout_ms=60000, log_func=log)
        if self.stop_requested:
            return {"status": "stopped", "rows": 0, "file_path": None}

        # 1. Chọn Kỳ quyết toán = Tháng, Năm, Tháng
        period_res = page.evaluate("""({monthStr, yearStr}) => {
            const out = { time_ok: false, year_ok: false, month_ok: false };
            try {
                const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                const cbTime = window.cbx_thoigian || (cc ? cc.GetByName('cbx_thoigian') : null);
                if (cbTime) {
                    const cnt = typeof cbTime.GetItemCount === 'function' ? cbTime.GetItemCount() : 0;
                    for (let i = 0; i < cnt; i++) {
                        const it = cbTime.GetItem(i);
                        if (it && it.text && it.text.trim().toLowerCase().includes('tháng')) {
                            cbTime.SetSelectedIndex(i);
                            if (typeof cbTime.ProcessItemClick === 'function') cbTime.ProcessItemClick(i);
                            out.time_ok = true;
                            break;
                        }
                    }
                }
                const cbNam = window.cbx_nam || (cc ? cc.GetByName('cbx_nam') : null);
                if (cbNam) {
                    const cntY = typeof cbNam.GetItemCount === 'function' ? cbNam.GetItemCount() : 0;
                    for (let i = 0; i < cntY; i++) {
                        const it = cbNam.GetItem(i);
                        if (it && (String(it.text).trim() === yearStr || String(it.value).trim() === yearStr)) {
                            cbNam.SetSelectedIndex(i);
                            if (typeof cbNam.ProcessItemClick === 'function') cbNam.ProcessItemClick(i);
                            if (typeof cbNam.HideDropDown === 'function') cbNam.HideDropDown();
                            out.year_ok = true;
                            break;
                        }
                    }
                }
                const cbM = window.cbx_thang || (cc ? cc.GetByName('cbx_thang') : null);
                if (cbM) {
                    const cnt = typeof cbM.GetItemCount === 'function' ? cbM.GetItemCount() : 0;
                    for (let i = 0; i < cnt; i++) {
                        const it = cbM.GetItem(i);
                        if (it && (String(it.text).trim() === monthStr || String(it.value).trim() === monthStr)) {
                            cbM.SetSelectedIndex(i);
                            if (typeof cbM.ProcessItemClick === 'function') cbM.ProcessItemClick(i);
                            if (typeof cbM.HideDropDown === 'function') cbM.HideDropDown();
                            out.month_ok = true;
                            break;
                        }
                    }
                }
            } catch (e) {}
            return out;
        }""", {"monthStr": target_month, "yearStr": target_year})

        if not (isinstance(period_res, dict) and period_res.get("year_ok")):
            try:
                btn_y = page.locator("#cbx_nam_B-1, #cbx_nam_B-1Img").first
                if btn_y.is_visible(timeout=2000):
                    btn_y.click(force=True)
                    time.sleep(0.4)
                    item_y = page.locator("#cbx_nam_DDD_L_LBT td, .dxeListBoxItem").filter(has_text=re.compile(rf"^{target_year}$")).first
                    if item_y.is_visible(timeout=2000):
                        item_y.click(force=True)
            except Exception as ye:
                log(f"DOM fallback năm: {ye}")

        if not (isinstance(period_res, dict) and period_res.get("month_ok")):
            try:
                btn_m = page.locator("#cbx_thang_B-1, #cbx_thang_B-1Img").first
                if btn_m.is_visible(timeout=2000):
                    btn_m.click(force=True)
                    time.sleep(0.4)
                    item_m = page.locator("#cbx_thang_DDD_L_LBT td, .dxeListBoxItem").filter(has_text=re.compile(rf"^{target_month}$")).first
                    if item_m.is_visible(timeout=2000):
                        item_m.click(force=True)
            except Exception as me:
                log(f"DOM fallback tháng: {me}")

        self._wait_for_grid_ready(page, timeout_ms=30000, log_func=log)
        if self.stop_requested:
            return {"status": "stopped", "rows": 0, "file_path": None}

        # 2. Chọn Trạng thái HS = 'Hồ sơ cảnh báo'
        hs_target = "Hồ sơ cảnh báo"
        log(f"🏷️ [Cảnh báo] Đang chọn Trạng thái HS: '{hs_target}'...")
        hs_res = page.evaluate("""(targetText) => {
            const out = { selected: false, controlName: '', actualText: '' };
            const targetLow = targetText.trim().toLowerCase();
            try {
                const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                const selectOnCombo = (cb, nameHint) => {
                    if (!cb || typeof cb.GetItemCount !== 'function' || typeof cb.GetItem !== 'function') return false;
                    const cnt = cb.GetItemCount();
                    for (let i = 0; i < cnt; i++) {
                        const it = cb.GetItem(i);
                        const txt = it && it.text ? String(it.text).trim().toLowerCase() : '';
                        if (txt === targetLow || txt.includes(targetLow)) {
                            cb.SetSelectedIndex(i);
                            if (typeof cb.ProcessItemClick === 'function') cb.ProcessItemClick(i);
                            if (typeof cb.HideDropDown === 'function') cb.HideDropDown();
                            out.selected = true;
                            out.controlName = cb.name || nameHint || '';
                            out.actualText = (typeof cb.GetText === 'function' ? cb.GetText() : (it.text || '')) || '';
                            window.__cbTrangThaiHSName = out.controlName;
                            return true;
                        }
                    }
                    return false;
                };
                const knownNames = ['cb_TrangThaiHS', 'cbx_TrangThaiHS', 'cb_TrangThaiHoSo', 'cbx_TrangThaiHoSo'];
                for (const nm of knownNames) {
                    const cb = window[nm] || (cc ? cc.GetByName(nm) : null);
                    if (selectOnCombo(cb, nm)) return out;
                }
                if (cc && typeof cc.ForEachControl === 'function') {
                    let done = false;
                    cc.ForEachControl(c => {
                        if (!done && selectOnCombo(c, c && c.name ? c.name : '')) done = true;
                    });
                }
            } catch (e) {}
            return out;
        }""", hs_target)

        if not (isinstance(hs_res, dict) and hs_res.get("selected")):
            # DOM Fallback tìm nhãn "Trạng thái HS" -> mở dropdown kế bên -> chọn item
            clicked_dd = page.evaluate("""() => {
                const els = Array.from(document.querySelectorAll('td, label, span, div'));
                for (const el of els) {
                    const txt = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
                    if (txt === 'Trạng thái HS:' || txt === 'Trạng thái HS') {
                        const row = el.closest('tr') || el.parentElement;
                        if (row) {
                            const btn = row.querySelector('td.dxeButtonEditButton, [id$="_B-1"], [id$="_B-1Img"]');
                            if (btn) { btn.click(); return true; }
                        }
                    }
                }
                return false;
            }""")
            if clicked_dd:
                time.sleep(0.4)
                item_hs = page.locator(".dxeListBoxItem, td.dxeListBoxItem_EIS").filter(
                    has_text=re.compile(re.escape(hs_target), re.IGNORECASE)
                ).first
                if item_hs.is_visible(timeout=2000):
                    item_hs.click(force=True)

        actual_hs = str(page.evaluate("""() => {
            try {
                const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                const nm = window.__cbTrangThaiHSName || '';
                const cb = (nm && (window[nm] || (cc ? cc.GetByName(nm) : null)))
                    || window.cb_TrangThaiHS
                    || (cc ? cc.GetByName('cb_TrangThaiHS') : null);
                if (cb && typeof cb.GetText === 'function') return cb.GetText() || '';
                if (nm) {
                    const inp = document.getElementById(nm + '_I');
                    if (inp) return inp.value || '';
                }
            } catch (e) {}
            return '';
        }""") or "").strip()

        if actual_hs and hs_target.lower() not in actual_hs.lower():
            raise Exception(f"Không thể chọn Trạng thái HS '{hs_target}' (giá trị thực tế: '{actual_hs}').")
        if not actual_hs and not (isinstance(hs_res, dict) and hs_res.get("selected")):
            raise Exception("Không tìm thấy ô chọn Trạng thái HS ('Hồ sơ cảnh báo') trên trang /DanhSachHSKCB/Index.")

        log(f"✅ [Cảnh báo] Đã chọn Trạng thái HS '{actual_hs or hs_target}'!")
        self._wait_for_grid_ready(page, timeout_ms=30000, log_func=log)

        # 3. Chọn Trạng thái TT = 'Chưa đề nghị thanh toán'
        tt_target = "Chưa đề nghị thanh toán"
        log(f"🏷️ [Cảnh báo] Đang chọn Trạng thái TT: '{tt_target}'...")
        tt_selected = page.evaluate("""(stText) => {
            try {
                const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                const cb = window.cb_TrangThaiTT || (cc ? cc.GetByName('cb_TrangThaiTT') : null);
                if (cb) {
                    const targetLow = stText.trim().toLowerCase();
                    const count = typeof cb.GetItemCount === 'function' ? cb.GetItemCount() : 0;
                    for (let i = 0; i < count; i++) {
                        const it = cb.GetItem(i);
                        if (it && it.text && it.text.trim().toLowerCase() === targetLow) {
                            cb.SetSelectedIndex(i);
                            if (typeof cb.ProcessItemClick === 'function') cb.ProcessItemClick(i);
                            if (typeof cb.HideDropDown === 'function') cb.HideDropDown();
                            return true;
                        }
                    }
                    for (let i = 0; i < count; i++) {
                        const it = cb.GetItem(i);
                        if (it && it.text && it.text.trim().toLowerCase().includes(targetLow)) {
                            cb.SetSelectedIndex(i);
                            if (typeof cb.ProcessItemClick === 'function') cb.ProcessItemClick(i);
                            if (typeof cb.HideDropDown === 'function') cb.HideDropDown();
                            return true;
                        }
                    }
                }
            } catch (e) {}
            return false;
        }""", tt_target)
        if not tt_selected:
            btn_cb = page.locator("#cb_TrangThaiTT_B-1, #cb_TrangThaiTT_B-1Img").first
            if btn_cb.is_visible(timeout=2000):
                btn_cb.click(force=True)
                time.sleep(0.4)
                item_tt = page.locator("#cb_TrangThaiTT_DDD_L_LBT td, .dxeListBoxItem").filter(
                    has_text=re.compile(re.escape(tt_target), re.IGNORECASE)
                ).first
                if item_tt.is_visible(timeout=1500):
                    item_tt.click(force=True)

        actual_tt = str(page.evaluate("""() => {
            const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
            const cb = window.cb_TrangThaiTT || (cc ? cc.GetByName('cb_TrangThaiTT') : null);
            if (cb && typeof cb.GetText === 'function') return cb.GetText() || '';
            const inp = document.getElementById('cb_TrangThaiTT_I');
            return inp ? (inp.value || '') : '';
        }""") or "").strip()
        if actual_tt and tt_target.lower() not in actual_tt.lower():
            raise Exception(f"Không thể chọn Trạng thái TT '{tt_target}' (giá trị thực tế: '{actual_tt}').")

        log(f"✅ [Cảnh báo] Đã chọn Trạng thái TT '{actual_tt or tt_target}'!")
        self._wait_for_grid_ready(page, timeout_ms=30000, log_func=log)
        if self.stop_requested:
            return {"status": "stopped", "rows": 0, "file_path": None}

        # 4. Tìm kiếm & kiểm tra số lượng
        log("🔍 [Cảnh báo] Bấm 'Tìm kiếm' và chờ Cổng BHYT trả dữ liệu...")
        def _trigger_warn_search():
            searched = page.evaluate("""() => {
                try {
                    const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                    const btn = window.bt_TimKiem || (cc ? (cc.GetByName('bt_TimKiem') || cc.GetByName('btnTimKiem')) : null);
                    if (btn && typeof btn.DoClick === 'function') { btn.DoClick(); return true; }
                } catch (e) {}
                return false;
            }""")
            if not searched:
                s_el = page.locator("#bt_TimKiem_CD, #bt_TimKiem, #btnTimKiem").first
                if s_el.is_visible(timeout=2000):
                    s_el.click(force=True)

        self._wait_for_grid_callback_cycle(page, "gvDanhSachHoSo", _trigger_warn_search, timeout_ms=600000, log_func=log)
        if self.stop_requested:
            return {"status": "stopped", "rows": 0, "file_path": None}

        pager_w = self._get_grid_pager_info(page, "gvDanhSachHoSo")
        expected_total = pager_w.get("total_items")
        log(f"📊 [Cảnh báo] Cổng hiển thị: {expected_total if expected_total is not None else '?'} hồ sơ cảnh báo.")
        if pager_w.get("is_empty") and expected_total == 0:
            log("ℹ️ Danh sách 'Hồ sơ cảnh báo - Chưa đề nghị thanh toán' có 0 hồ sơ -> Bỏ qua bước gộp cảnh báo.")
            return {"status": "empty", "rows": 0, "expected_rows": 0, "file_path": None, "month": target_month, "year": target_year}

        # 5. Xuất Excel
        try:
            close_old = page.locator("#PopupExport_HCB-1, .dxpc-closeBtn").first
            if close_old.is_visible(timeout=500):
                close_old.click(force=True)
                time.sleep(0.3)
        except Exception:
            pass

        log("📥 [Cảnh báo] Đang kích hoạt Xuất Excel...")
        page.evaluate("""() => {
            try {
                const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                const btn = window.btnExport || (cc ? cc.GetByName('btnExport') : null);
                if (btn && typeof btn.DoClick === 'function') btn.DoClick();
            } catch (e) {}
        }""")
        btn_down_loc = page.locator("#btnExportExcel_CD, #btnExportExcel, .dxbButton:has-text('Xuất excel')").first
        try:
            btn_down_loc.wait_for(state="visible", timeout=10000)
        except Exception:
            time.sleep(1.0)

        stop_hb = threading.Event()
        def _hb_warn():
            st = time.time()
            while not stop_hb.wait(10.0) and not self.stop_requested:
                log(f"⏳ [Heartbeat] Đang chờ Cổng BHYT xuất file Hồ sơ cảnh báo... ({int(time.time() - st)}s)")

        hb_t = threading.Thread(target=_hb_warn, daemon=True)
        hb_t.start()
        try:
            with page.expect_download(timeout=1200000) as download_info:
                clicked_exp = page.evaluate("""() => {
                    try {
                        const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                        const btn = window.btnExportExcel || (cc ? cc.GetByName('btnExportExcel') : null);
                        if (btn && typeof btn.DoClick === 'function') { btn.DoClick(); return true; }
                    } catch (e) {}
                    return false;
                }""")
                if not clicked_exp and btn_down_loc.is_visible(timeout=5000):
                    btn_down_loc.click(force=True)
            download = download_info.value
            download.save_as(temp_raw_path)
        finally:
            stop_hb.set()
            try:
                hb_t.join(timeout=1.0)
            except Exception:
                pass

        try:
            with open(temp_raw_path, "rb") as f_chk:
                head = f_chk.read(4)
            if head != b"PK\x03\x04":
                raise Exception("Tệp Hồ sơ cảnh báo tải về không đúng định dạng .xlsx.")

            df_norm = normalize_warning_excel_to_loi_df(temp_raw_path)
            if df_norm.empty:
                log("ℹ️ Tệp Hồ sơ cảnh báo không chứa dòng dữ liệu hợp lệ nào.")
                return {"status": "empty", "rows": 0, "expected_rows": expected_total, "file_path": None, "month": target_month, "year": target_year}

            write_df_preserving_text_excel_safe(df_norm, norm_path)
            log(f"✅ Đã tải & chuẩn hóa {len(df_norm)} dòng Hồ sơ cảnh báo (nhãn 'DS cảnh báo') -> {os.path.basename(norm_path)}")
            return {
                "status": "success",
                "rows": len(df_norm),
                "expected_rows": expected_total,
                "file_path": norm_path,
                "month": target_month,
                "year": target_year,
            }
        finally:
            if os.path.exists(temp_raw_path):
                try:
                    os.remove(temp_raw_path)
                except Exception:
                    pass

    # =========================================================================
    # LUỒNG C MỚI (CÔNG NGHỆ DIRECT URL DOWNLOAD & KHÔNG MỞ POPUP)
    # =========================================================================
    def run_flow_c(
        self,
        from_stt: int = 1,
        to_stt: int = 100,
        filter_col5: str = "1",
        log_func: Optional[Callable[[str], None]] = None,
        client_token: str = "",
        tai_canh_bao: bool = True,
        thang: Optional[Union[int, str]] = None,
        nam: Optional[Union[int, str]] = None,
    ) -> Dict[str, Any]:
        """
        LUỒNG C MỚI: Tự động tải Danh sách lỗi chi tiết QĐ 3176 siêu tốc.
        - Chạy Chrome/Edge native có sẵn trên máy.
        - Lọc Today, Cột 5 = 1, Hiển thị 100 dòng, sắp xếp Thời gian mới nhất lên đầu.
        - Tải trực tiếp bằng Direct HTTP URL: ExportExcelKPG_New?maGd={maGD} (Không mở Popup).
        - Nếu bật tai_canh_bao=True (mặc định): tiếp tục tải 'Hồ sơ cảnh báo - Chưa đề nghị thanh toán',
          chuẩn hóa nhãn 'DS cảnh báo' rồi gộp chung vào HoSoLoiChiTiet.xlsx.
        """
        if self.is_busy:
            raise Exception(f"Hệ thống đang thực thi một tác vụ khác (Luồng {self.current_flow}). Vui lòng chờ hoặc bấm 'Dừng' trước khi chạy mới.")
        self.is_busy = True
        self.current_flow = "C"
        self.current_client_token = client_token
        self.stop_requested = False

        from playwright.sync_api import sync_playwright

        def log(msg: str):
            if log_func: log_func(msg)
            safe_print(f"[*] [Flow C] {msg}")

        log(f"🚀 Khởi động Luồng C Mới (Direct URL Download) - Phạm vi STT: {from_stt} đến {to_stt}...")

        # Xóa các file tạm cũ trong thư mục tạm để chuẩn bị phiên mới
        for old_f in glob.glob(os.path.join(self.temp_error_dir, "*.*")):
            try:
                os.remove(old_f)
            except Exception:
                pass

        with sync_playwright() as p:
            log("🌐 Đang khởi động trình duyệt (Google Chrome / Microsoft Edge)...")
            browser = launch_native_browser(p, headless=False)
            self._current_browser = browser

            storage_path = self.session_file if os.path.exists(self.session_file) else None
            context = browser.new_context(
                storage_state=storage_path,
                viewport=None,
                accept_downloads=True
            )
            self._current_context = context
            page = context.new_page()
            page.set_default_timeout(600000)
            page.set_default_navigation_timeout(600000)
            try:
                page.bring_to_front()
            except Exception:
                pass

            try:
                # 1. Đảm bảo đăng nhập
                self._ensure_login(page, log_func=log)
                if self.stop_requested:
                    return {"status": "stopped", "message": "Tiến trình đã bị dừng theo yêu cầu."}

                # 2. Điều hướng vào màn hình QĐ 3176
                log("📌 Đang điều hướng đến: Kết quả gửi hồ sơ XML (/DanhSachKetQuaGuiHoSoQD130/Index)...")
                target_url = f"{self.base_url.rstrip('/')}/DanhSachKetQuaGuiHoSoQD130/Index"
                try:
                    page.goto(target_url, timeout=90000, wait_until="load")
                except Exception as e:
                    log(f"Truy cập URL trực tiếp: {e}, đang thử click Menu...")
                    try:
                        page.get_by_text("Hồ sơ đề nghị thanh toán").click()
                        time.sleep(0.5)
                        page.locator("#HeaderMenu_DXME2_ div").filter(has_text="Hồ sơ XML").click()
                        time.sleep(0.5)
                        page.get_by_text("Quyết định 3176/QĐ-BYT").nth(1).click()
                        time.sleep(0.5)
                        page.get_by_role("link", name="Kết quả gửi hồ sơ XML").nth(1).click()
                    except Exception:
                        pass

                page.wait_for_selector("#roundPanel, #gvDSKetQuaGuiHoso", timeout=90000)
                self._wait_for_grid_ready(page, timeout_ms=90000, log_func=log)

                # 3. Đặt ngày = Today
                log("📅 Thiết lập bộ lọc: Chọn ngày 'Today'...")
                try:
                    page.evaluate("""() => {
                        const now = new Date();
                        if (window.dt_TuNgay && typeof window.dt_TuNgay.SetValue === 'function') {
                            window.dt_TuNgay.SetValue(now);
                        }
                        if (window.dt_DenNgay && typeof window.dt_DenNgay.SetValue === 'function') {
                            window.dt_DenNgay.SetValue(now);
                        }
                    }""")
                    # Thử click nút Today trên popup nếu có
                    drop_btn = page.locator("#dt_TuNgay_B-1, #dt_TuNgay_B-1Img, table#dt_TuNgay img").first
                    if drop_btn.is_visible(timeout=1000):
                        drop_btn.click(force=True)
                        time.sleep(0.3)
                        today_cell = page.get_by_role("cell", name="Today", exact=True).or_(page.locator("td.dxeCalendarToday_EIS, td:has-text('Today')")).first
                        if today_cell.is_visible(timeout=1000):
                            today_cell.click(force=True)
                except Exception:
                    pass

                # Bấm nút "Tìm kiếm"
                log("🔍 Bấm nút 'Tìm kiếm' và chờ máy chủ phản hồi (tối đa 10 phút)...")
                def _trigger_flow_c_search():
                    search_btn = page.locator("span").filter(has_text=re.compile(r"^Tìm kiếm$")).first
                    if search_btn.is_visible(timeout=3000):
                        search_btn.click(force=True)
                    else:
                        page.evaluate("if (window.btnTimKiem && typeof window.btnTimKiem.DoClick === 'function') window.btnTimKiem.DoClick();")

                self._wait_for_grid_callback_cycle(page, "gvDSKetQuaGuiHoso", _trigger_flow_c_search, timeout_ms=600000, log_func=log)
                log("✅ Bảng dữ liệu đã nạp xong theo ngày Today!")

                # 4. Lọc Cột 5 (Lỗi = 1)
                if filter_col5:
                    log(f"🔎 Nhập bộ lọc Cột 5 = '{filter_col5}'...")
                    def _trigger_col5_filter():
                        col5_inp = page.locator("#gvDSKetQuaGuiHoso_DXFREditorcol5_I")
                        if col5_inp.is_visible(timeout=5000):
                            col5_inp.click()
                            col5_inp.fill(filter_col5)
                            col5_inp.press("Enter")
                        else:
                            page.evaluate(f"if (window.gvDSKetQuaGuiHoso) window.gvDSKetQuaGuiHoso.AutoFilterByColumn(5, '{filter_col5}');")

                    self._wait_for_grid_callback_cycle(page, "gvDSKetQuaGuiHoso", _trigger_col5_filter, timeout_ms=600000, log_func=log)
                    log("✅ Lọc Cột 5 hoàn tất!")

                # 5. Chọn Page size = 100 (thử tối đa 2 lần để đảm bảo không bị giữ page size mặc định)
                log("📄 Thiết lập kích thước trang: 100 dòng/trang...")
                for ps_attempt in range(2):
                    try:
                        page_size_inp = page.get_by_role("textbox", name="Page size:")
                        if page_size_inp.is_visible(timeout=2000):
                            def _select_ps100():
                                page_size_inp.click()
                                time.sleep(0.3)
                                page.get_by_text("100", exact=True).first.click()

                            self._wait_for_grid_callback_cycle(page, "gvDSKetQuaGuiHoso", _select_ps100, timeout_ms=600000, log_func=log)
                            info_after_ps = self._get_grid_pager_info(page, "gvDSKetQuaGuiHoso")
                            vis_r = info_after_ps.get("visible_rows")
                            tot_i = info_after_ps.get("total_items")
                            if (vis_r is None or tot_i is None) or vis_r >= min(100, tot_i):
                                log("✅ Đã chọn hiển thị 100 dòng/trang!")
                                break
                            elif ps_attempt == 0:
                                log(f"⚠️ Page size hiện mới hiển thị {vis_r}/{tot_i} dòng, đang chọn lại 100 dòng/trang...")
                    except Exception:
                        break

                # 6. Sắp xếp giảm dần theo Thời gian (Click 2 lần header Thời gian theo quy trình chuẩn)
                log("⏱️ Sắp xếp cột 'Thời gian' (Click 2 lần để mới nhất lên đầu)...")
                try:
                    thoi_gian_hdr = page.get_by_role("cell", name="Thời gian", exact=True).or_(page.get_by_text("Thời gian", exact=True)).first
                    if thoi_gian_hdr.is_visible(timeout=3000):
                        self._wait_for_grid_callback_cycle(
                            page, "gvDSKetQuaGuiHoso", lambda: thoi_gian_hdr.click(force=True), timeout_ms=600000, log_func=log
                        )
                        time.sleep(0.4)
                        self._wait_for_grid_callback_cycle(
                            page, "gvDSKetQuaGuiHoso", lambda: thoi_gian_hdr.click(force=True), timeout_ms=600000, log_func=log
                        )
                        log("✅ Bảng đã được sắp xếp giảm dần theo thời gian!")
                except Exception as s_err:
                    log(f"Lưu ý sắp xếp: {s_err}")

                pager_c_info = self._get_grid_pager_info(page, "gvDSKetQuaGuiHoso")
                portal_total_items = pager_c_info.get("total_items")
                if portal_total_items is not None:
                    log(f"📊 Cổng BHYT báo tổng cộng: {portal_total_items} gói lỗi ({pager_c_info.get('total_pages') or '?'} trang).")
                    if portal_total_items > to_stt:
                        log(f"⚠️ LƯU Ý: Cổng có {portal_total_items} gói lỗi nhưng bạn đang đặt giới hạn Đến STT = {to_stt}. Nếu muốn lấy đủ toàn bộ, hãy tăng giá trị 'Đến STT'.")

                # 7. VÒNG LẶP DUYỆT VÀ TẢI THEO DẢI STT BẰNG DIRECT URL
                log(f"🎯 BẮT ĐẦU TẢI CÁC HỒ SƠ TỪ STT {from_stt} ĐẾN STT {to_stt} (DIRECT URL DOWNLOAD)...")
                current_stt = from_stt
                downloaded_count = 0
                current_page_num = 1
                cumulative_offset = 0
                seen_ma_gd = set()
                failed_downloads: List[Dict[str, Any]] = []
                prev_page_sig = None

                while current_stt <= to_stt:
                    if self.stop_requested:
                        log("🛑 Tiến trình Luồng C đã bị dừng theo yêu cầu người dùng.")
                        break

                    log(f"\n📑 Đang quét dữ liệu tại Trang {current_page_num}...")
                    self._wait_for_grid_ready(page, timeout_ms=600000, log_func=log)
                    if self.stop_requested:
                        break

                    records = self._extract_records_from_grid(page)
                    if not records:
                        log("⚠️ Không tìm thấy bản ghi nào trên trang hiện tại. Đã hết dữ liệu.")
                        break

                    page_sig = tuple(r.get("maGD") for r in records[:5])
                    if prev_page_sig is not None and page_sig == prev_page_sig:
                        log("⚠️ Trang mới trùng lặp dữ liệu với trang trước (Pager không chuyển trang). Dừng vòng lặp an toàn.")
                        break
                    prev_page_sig = page_sig

                    log(f"📋 Tìm thấy {len(records)} bản ghi trên Trang {current_page_num}. Đầu trang: STT {records[0].get('stt')} | {records[0].get('maGD')}")

                    records_to_dl = [r for r in records if r.get('stt', 0) >= current_stt and r.get('stt', 0) <= to_stt]

                    if not records_to_dl:
                        records_to_dl = [
                            {"stt": cumulative_offset + (i + 1), "maGD": r.get('maGD')}
                            for i, r in enumerate(records)
                            if (cumulative_offset + (i + 1)) >= current_stt and (cumulative_offset + (i + 1)) <= to_stt
                        ]

                    cumulative_offset += len(records)
                    log(f"⚡ Sẽ tải {len(records_to_dl)} bản ghi trên trang này...")

                    for rec in records_to_dl:
                        if self.stop_requested:
                            log("🛑 Đã nhận lệnh dừng! Ngừng tải tiếp các bản ghi...")
                            break
                        ma_gd_val = rec['maGD']
                        if ma_gd_val in seen_ma_gd:
                            current_stt = max(current_stt, rec['stt'] + 1)
                            continue
                        seen_ma_gd.add(ma_gd_val)

                        fp = self._download_direct_record(
                            page=page,
                            ma_gd=ma_gd_val,
                            stt=rec['stt'],
                            save_dir=self.temp_error_dir,
                            log_func=log
                        )
                        if fp:
                            downloaded_count += 1
                        else:
                            failed_downloads.append({"stt": rec['stt'], "maGD": ma_gd_val})
                        current_stt = max(current_stt, rec['stt'] + 1)
                        time.sleep(0.2)  # Nghỉ 200ms để server không bị nghẽn

                    if self.stop_requested or current_stt > to_stt:
                        if current_stt > to_stt:
                            log(f"🎉 Đã duyệt xong phạm vi đến STT {to_stt}!")
                        break

                    # Chuyển sang trang tiếp theo (API GotoPage + Fallback số trang/nút Next)
                    current_page_num += 1
                    log(f"➡️ Chuyển sang Trang {current_page_num}...")
                    moved = self._goto_next_grid_page(page, "gvDSKetQuaGuiHoso", current_page_num, log_func=log)
                    if not moved:
                        log(f"⚠️ Không thể chuyển tiếp sang Trang {current_page_num}. Đã đến trang cuối.")
                        break

                still_failed: List[Dict[str, Any]] = []
                if not self.stop_requested and failed_downloads:
                    log(f"\n🔁 Phát hiện {len(failed_downloads)} gói lỗi chưa tải được. Đang thử tải bổ sung lượt cuối...")
                    for f_rec in failed_downloads:
                        if self.stop_requested:
                            still_failed.append(f_rec)
                            continue
                        fp_retry = self._download_direct_record(
                            page=page,
                            ma_gd=f_rec["maGD"],
                            stt=f_rec["stt"],
                            save_dir=self.temp_error_dir,
                            log_func=log,
                            max_retries=2,
                        )
                        if fp_retry:
                            downloaded_count += 1
                        else:
                            still_failed.append(f_rec)

                if self.stop_requested:
                    log(f"🛑 TIẾN TRÌNH LUỒNG C ĐÃ BỊ DỪNG LẠI THEO YÊU CẦU! Đã tải {downloaded_count} gói lỗi.")
                    return {
                        "status": "stopped",
                        "downloaded_count": downloaded_count,
                        "message": f"Tiến trình đã được dừng theo yêu cầu. Đã tải {downloaded_count} gói lỗi."
                    }

                log(f"\n📦 ĐÃ TẢI XONG TỔNG CỘNG {downloaded_count} FILE HỒ SƠ LỖI (Thất bại: {len(still_failed)}).")

                # 7.5. TẢI KÈM DANH SÁCH HỒ SƠ CẢNH BÁO - CHƯA ĐỀ NGHỊ THANH TOÁN (nếu bật)
                warning_rows = 0
                warning_error = ""
                if tai_canh_bao and not self.stop_requested:
                    log("\n⚠️ [Bước bổ sung] Đang tải danh sách 'Hồ sơ cảnh báo - Chưa đề nghị thanh toán'...")
                    try:
                        warn_res = self._download_warning_list_on_page(
                            page=page,
                            thang=thang,
                            nam=nam,
                            save_dir=self.temp_error_dir,
                            log_func=log,
                        )
                        warning_rows = int(warn_res.get("rows", 0) or 0)
                    except Exception as w_err:
                        warning_error = str(w_err)
                        log(f"⚠️ Không thể tải Danh sách hồ sơ cảnh báo (vẫn bảo toàn & gộp các tệp lỗi QĐ 3176 đã tải): {w_err}")

                if self.stop_requested:
                    log(f"🛑 TIẾN TRÌNH LUỒNG C ĐÃ BỊ DỪNG LẠI THEO YÊU CẦU! Đã tải {downloaded_count} gói lỗi.")
                    return {
                        "status": "stopped",
                        "downloaded_count": downloaded_count,
                        "warning_enabled": bool(tai_canh_bao),
                        "warning_rows": warning_rows,
                        "warning_error": warning_error,
                        "message": f"Tiến trình đã được dừng theo yêu cầu. Đã tải {downloaded_count} gói lỗi."
                    }

                # 8. GỘP FILE EXCEL VÀ LỌC DÒNG TRÙNG (gồm cả file lỗi QĐ 3176 + DS cảnh báo)
                log("📊 Đang tiến hành gộp dữ liệu các file Excel và loại bỏ các dòng trùng lặp...")
                final_output_file = os.path.join(self.upload_dir, "HoSoLoiChiTiet.xlsx")
                summary = self.merge_excel_files(self.temp_error_dir, final_output_file, log_func=log)

                # Lưu context session
                context.storage_state(path=self.session_file)

                failed_file_cnt = summary.get("failed_file_count", 0)
                final_status = "partial" if (still_failed or failed_file_cnt > 0 or warning_error) else "success"
                warn_suffix = (
                    f" (gồm {warning_rows} dòng DS cảnh báo)"
                    if (tai_canh_bao and not warning_error)
                    else (f" (lỗi tải DS cảnh báo: {warning_error})" if warning_error else "")
                )
                if final_status == "partial":
                    log(
                        f"⚠️ CẢNH BÁO THIẾU DỮ LIỆU LUỒNG C: {len(still_failed)} gói tải lỗi, "
                        f"{failed_file_cnt} file không đọc được"
                        + (f", lỗi tải DS cảnh báo: {warning_error}" if warning_error else "")
                        + ". Vui lòng kiểm tra lại trước khi đối soát!"
                    )
                    msg_res = (
                        f"Hoàn tất có cảnh báo: Tải được {downloaded_count} gói lỗi ({summary['unique_records']} dòng){warn_suffix}, "
                        f"có {len(still_failed)} gói tải lỗi và {failed_file_cnt} file hỏng."
                    )
                else:
                    log("🌟 QUY TRÌNH LUỒNG C MỚI ĐÃ HOÀN TẤT TRỌN VẸN!")
                    msg_res = f"Tải thành công {downloaded_count} gói lỗi{warn_suffix}, tổng hợp thành {summary['unique_records']} bản ghi duy nhất."

                return {
                    "status": final_status,
                    "downloaded_count": downloaded_count,
                    "failed_count": len(still_failed),
                    "failed_records": still_failed,
                    "portal_total_items": portal_total_items,
                    "warning_enabled": bool(tai_canh_bao),
                    "warning_rows": warning_rows,
                    "warning_error": warning_error,
                    "file_path": final_output_file,
                    "summary": summary,
                    "message": msg_res
                }

            except Exception as e:
                log(f"❌ Lỗi thực thi Luồng C: {str(e)}")
                raise e
            finally:
                self.is_busy = False
                self.current_flow = ""
                self.current_client_token = ""
                self.stop_requested = False
                self._current_browser = None
                self._current_context = None
                try:
                    context.close()
                except Exception:
                    pass
                try:
                    browser.close()
                except Exception:
                    pass

    # =========================================================================
    # LUỒNG B MỚI (NATIVE BROWSER & TIMEOUT 600S)
    # =========================================================================
    def run_flow_b(
        self,
        log_func: Optional[Callable[[str], None]] = None,
        client_token: str = "",
        thang: Optional[Union[int, str]] = None,
        tai_chua_de_nghi: bool = False,
        nam: Optional[Union[int, str]] = None,
    ) -> Dict[str, Any]:
        """
        LUỒNG B MỚI: Tự động tải Danh sách đề nghị thanh toán (listbh.xlsx) từ Cổng BHYT.
        - Chọn kỳ quyết toán Tháng & Năm (tự suy luận năm trước nếu tải tháng 12 vào tháng 1).
        - Xác thực đầy đủ dữ liệu trước khi thay thế listbh.xlsx (không ghi đè khi lỗi/rỗng bất thường).
        """
        if self.is_busy:
            raise Exception(f"Hệ thống đang thực thi một tác vụ khác (Luồng {self.current_flow}). Vui lòng chờ hoặc bấm 'Dừng' trước khi chạy mới.")
        self.is_busy = True
        self.current_flow = "B"
        self.current_client_token = client_token
        self.stop_requested = False

        from playwright.sync_api import sync_playwright

        def log(msg: str):
            if log_func: log_func(msg)
            safe_print(f"[*] [Flow B] {msg}")

        target_month, target_year = resolve_target_month_year(thang=thang, nam=nam)

        log(f"🚀 Khởi động Luồng B (Tải danh sách đề nghị thanh toán Tháng {target_month}/{target_year}, Tải gộp Chưa đề nghị: {'CÓ' if tai_chua_de_nghi else 'KHÔNG'})...")

        with sync_playwright() as p:
            log("🌐 Đang khởi động trình duyệt (Google Chrome / Microsoft Edge)...")
            browser = launch_native_browser(p, headless=False)
            self._current_browser = browser

            storage_path = self.session_file if os.path.exists(self.session_file) else None
            context = browser.new_context(
                storage_state=storage_path,
                viewport=None,
                accept_downloads=True
            )
            self._current_context = context
            page = context.new_page()
            page.set_default_timeout(1200000)
            page.set_default_navigation_timeout(1200000)
            try:
                page.bring_to_front()
            except Exception:
                pass

            try:
                # 1. Đảm bảo đăng nhập
                self._ensure_login(page, log_func=log)
                if self.stop_requested:
                    return {"status": "stopped", "message": "Tiến trình đã bị dừng theo yêu cầu."}

                # 2. Điều hướng vào Danh sách đề nghị thanh toán
                log("📌 Đang điều hướng đến: Danh sách đề nghị thanh toán (/DanhSachHSKCB/Index)...")
                target_url = f"{self.base_url.rstrip('/')}/DanhSachHSKCB/Index"
                try:
                    page.goto(target_url, timeout=90000, wait_until="load")
                except Exception as e:
                    log(f"Truy cập URL trực tiếp: {e}")

                page.wait_for_selector("#gvDanhSachHoSo, #bt_TimKiem, #btnExport, #cb_TrangThaiTT", timeout=60000)
                self._wait_for_grid_ready(page, timeout_ms=60000, log_func=log)
                if self.stop_requested:
                    return {"status": "stopped", "message": "Tiến trình đã bị dừng theo yêu cầu."}

                # 3. Chọn Kỳ quyết toán là 'Tháng', Năm target_year và Tháng target_month
                log(f"📅 Đang chọn Kỳ quyết toán: 'Tháng', Tháng {target_month}/{target_year}...")
                period_res = page.evaluate("""({monthStr, yearStr}) => {
                    const out = { time_ok: false, year_ok: false, month_ok: false };
                    try {
                        const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                        // 1. Chọn Kỳ quyết toán -> 'Tháng'
                        const cbTime = window.cbx_thoigian || (cc ? cc.GetByName('cbx_thoigian') : null);
                        if (cbTime) {
                            const cnt = typeof cbTime.GetItemCount === 'function' ? cbTime.GetItemCount() : 0;
                            for (let i = 0; i < cnt; i++) {
                                const it = cbTime.GetItem(i);
                                if (it && it.text && it.text.trim().toLowerCase().includes('tháng')) {
                                    cbTime.SetSelectedIndex(i);
                                    if (typeof cbTime.ProcessItemClick === 'function') cbTime.ProcessItemClick(i);
                                    out.time_ok = true;
                                    break;
                                }
                            }
                        }
                        // 2. Chọn Năm -> yearStr
                        const cbNam = window.cbx_nam || (cc ? cc.GetByName('cbx_nam') : null);
                        if (cbNam) {
                            const cntY = typeof cbNam.GetItemCount === 'function' ? cbNam.GetItemCount() : 0;
                            for (let i = 0; i < cntY; i++) {
                                const it = cbNam.GetItem(i);
                                if (it && (String(it.text).trim() === yearStr || String(it.value).trim() === yearStr)) {
                                    cbNam.SetSelectedIndex(i);
                                    if (typeof cbNam.ProcessItemClick === 'function') cbNam.ProcessItemClick(i);
                                    if (typeof cbNam.HideDropDown === 'function') cbNam.HideDropDown();
                                    out.year_ok = true;
                                    break;
                                }
                            }
                        }
                        // 3. Chọn Tháng -> monthStr
                        const cbM = window.cbx_thang || (cc ? cc.GetByName('cbx_thang') : null);
                        if (cbM) {
                            const cnt = typeof cbM.GetItemCount === 'function' ? cbM.GetItemCount() : 0;
                            for (let i = 0; i < cnt; i++) {
                                const it = cbM.GetItem(i);
                                if (it && (String(it.text).trim() === monthStr || String(it.value).trim() === monthStr)) {
                                    cbM.SetSelectedIndex(i);
                                    if (typeof cbM.ProcessItemClick === 'function') cbM.ProcessItemClick(i);
                                    if (typeof cbM.HideDropDown === 'function') cbM.HideDropDown();
                                    out.month_ok = true;
                                    break;
                                }
                            }
                        }
                    } catch(e) {}
                    return out;
                }""", {"monthStr": target_month, "yearStr": target_year})

                if not (isinstance(period_res, dict) and period_res.get("year_ok")):
                    try:
                        btn_y = page.locator("#cbx_nam_B-1, #cbx_nam_B-1Img").first
                        if btn_y.is_visible(timeout=2000):
                            btn_y.click(force=True)
                            time.sleep(0.4)
                            item_y = page.locator("#cbx_nam_DDD_L_LBT td, .dxeListBoxItem").filter(has_text=re.compile(rf"^{target_year}$")).first
                            if item_y.is_visible(timeout=2000):
                                item_y.click(force=True)
                    except Exception as ye:
                        log(f"DOM fallback năm: {ye}")

                if not (isinstance(period_res, dict) and period_res.get("month_ok")):
                    try:
                        btn_m = page.locator("#cbx_thang_B-1, #cbx_thang_B-1Img").first
                        if btn_m.is_visible(timeout=2000):
                            btn_m.click(force=True)
                            time.sleep(0.4)
                            item_m = page.locator("#cbx_thang_DDD_L_LBT td, .dxeListBoxItem").filter(has_text=re.compile(rf"^{target_month}$")).first
                            if item_m.is_visible(timeout=2000):
                                item_m.click(force=True)
                    except Exception as me:
                        log(f"DOM fallback tháng: {me}")

                log(f"✅ Đã chọn kỳ quyết toán Tháng {target_month}/{target_year}!")
                self._wait_for_grid_ready(page, timeout_ms=30000, log_func=log)
                if self.stop_requested:
                    return {"status": "stopped", "message": "Tiến trình đã bị dừng theo yêu cầu."}

                # Helper chọn trạng thái, chờ callback tải lưới, đối chiếu pager và xác thực file Excel
                def select_status_and_download(status_text: str, dest_file_path: str, allow_empty: bool = False) -> Tuple[Optional[pd.DataFrame], int, Optional[int]]:
                    log(f"🏷️ Đang chọn trạng thái: '{status_text}'...")
                    status_selected = page.evaluate("""(stText) => {
                        try {
                            const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                            const cb = window.cb_TrangThaiTT || (cc ? cc.GetByName('cb_TrangThaiTT') : null);
                            if (cb) {
                                const targetLow = stText.trim().toLowerCase();
                                const count = typeof cb.GetItemCount === 'function' ? cb.GetItemCount() : 0;
                                // Ưu tiên khớp chính xác tuyệt đối trước
                                for (let i = 0; i < count; i++) {
                                    const it = cb.GetItem(i);
                                    if (it && it.text && it.text.trim().toLowerCase() === targetLow) {
                                        cb.SetSelectedIndex(i);
                                        if (typeof cb.ProcessItemClick === 'function') cb.ProcessItemClick(i);
                                        if (typeof cb.HideDropDown === 'function') cb.HideDropDown();
                                        return true;
                                    }
                                }
                                // Fallback khớp chuỗi con
                                for (let i = 0; i < count; i++) {
                                    const it = cb.GetItem(i);
                                    if (it && it.text && it.text.trim().toLowerCase().includes(targetLow)) {
                                        cb.SetSelectedIndex(i);
                                        if (typeof cb.ProcessItemClick === 'function') cb.ProcessItemClick(i);
                                        if (typeof cb.HideDropDown === 'function') cb.HideDropDown();
                                        return true;
                                    }
                                }
                            }
                        } catch(err) {}
                        return false;
                    }""", status_text)

                    if not status_selected:
                        btn_cb = page.locator("#cb_TrangThaiTT_B-1, #cb_TrangThaiTT_B-1Img").first
                        if btn_cb.is_visible(timeout=2000):
                            btn_cb.click(force=True)
                            time.sleep(0.4)
                            exact_item = page.locator("#cb_TrangThaiTT_DDD_L_LBT td, .dxeListBoxItem").filter(
                                has_text=re.compile(rf"^{re.escape(status_text)}$", re.IGNORECASE)
                            ).first
                            if exact_item.is_visible(timeout=1500):
                                exact_item.click(force=True)
                            else:
                                item = page.locator("#cb_TrangThaiTT_DDD_L_LBT td, .dxeListBoxItem").filter(
                                    has_text=re.compile(re.escape(status_text), re.IGNORECASE)
                                ).first
                                if item.is_visible(timeout=1500):
                                    item.click(force=True)

                    # Xác nhận giá trị thực tế đang chọn trên combo
                    actual_status = ""
                    try:
                        actual_status = str(page.evaluate("""() => {
                            const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                            const cb = window.cb_TrangThaiTT || (cc ? cc.GetByName('cb_TrangThaiTT') : null);
                            if (cb && typeof cb.GetText === 'function') return cb.GetText() || '';
                            const inp = document.getElementById('cb_TrangThaiTT_I');
                            return inp ? (inp.value || '') : '';
                        }""") or "").strip()
                    except Exception:
                        pass

                    if actual_status and status_text.lower() not in actual_status.lower():
                        raise Exception(f"Không thể chọn trạng thái '{status_text}' (giá trị thực tế trên Cổng: '{actual_status}').")

                    log(f"✅ Đã chọn trạng thái '{actual_status or status_text}'!")
                    self._wait_for_grid_ready(page, timeout_ms=30000, log_func=log)
                    if self.stop_requested:
                        return None, -1, None

                    # Bấm nút Tìm kiếm trong vòng đời callback đầy đủ
                    log(f"🔍 Bấm nút Tìm kiếm dữ liệu ('{status_text}')...")
                    def _trigger_b_search():
                        searched = page.evaluate("""() => {
                            try {
                                const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                                const btn = window.bt_TimKiem || (cc ? (cc.GetByName('bt_TimKiem') || cc.GetByName('btnTimKiem')) : null);
                                if (btn && typeof btn.DoClick === 'function') {
                                    btn.DoClick();
                                    return true;
                                }
                            } catch(e) {}
                            return false;
                        }""")
                        if not searched:
                            s_el = page.locator("#bt_TimKiem_CD, #bt_TimKiem, #btnTimKiem").first
                            if s_el.is_visible(timeout=2000):
                                s_el.click(force=True)

                    log(f"⏳ Đang chờ máy chủ Cổng BHYT nạp dữ liệu '{status_text}' Tháng {target_month}/{target_year} (tối đa 20 phút)...")
                    self._wait_for_grid_callback_cycle(page, "gvDanhSachHoSo", _trigger_b_search, timeout_ms=1200000, log_func=log)
                    if self.stop_requested:
                        return None, -1, None

                    pager_b = self._get_grid_pager_info(page, "gvDanhSachHoSo")
                    expected_total = pager_b.get("total_items")
                    log(f"✅ Dữ liệu '{status_text}' đã nạp xong! (Cổng hiển thị: {expected_total if expected_total is not None else '?'} hồ sơ)")

                    if allow_empty and pager_b.get("is_empty") and expected_total == 0:
                        log(f"ℹ️ Danh sách '{status_text}' có 0 hồ sơ trên Cổng -> Bỏ qua xuất Excel bước này.")
                        return pd.DataFrame(), 0, 0

                    # Đóng popup xuất cũ nếu còn mở từ lượt trước
                    try:
                        close_old = page.locator("#PopupExport_HCB-1, .dxpc-closeBtn").first
                        if close_old.is_visible(timeout=500):
                            close_old.click(force=True)
                            time.sleep(0.3)
                    except Exception:
                        pass

                    # Mở hộp thoại Xuất Excel
                    log(f"📥 Đang kích hoạt Xuất Excel ('{status_text}')...")
                    page.evaluate("""() => {
                        try {
                            const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                            const btn = window.btnExport || (cc ? cc.GetByName('btnExport') : null);
                            if (btn && typeof btn.DoClick === 'function') btn.DoClick();
                        } catch(e) {}
                    }""")
                    btn_down_loc = page.locator("#btnExportExcel_CD, #btnExportExcel, .dxbButton:has-text('Xuất excel')").first
                    try:
                        btn_down_loc.wait_for(state="visible", timeout=10000)
                    except Exception:
                        time.sleep(1.0)

                    if self.stop_requested:
                        return None, -1, expected_total

                    log(f"⚡ Đang bấm nút 'Xuất excel' để tải file ('{status_text}')...")
                    stop_hb = threading.Event()

                    def heartbeat_worker():
                        start_t = time.time()
                        while not stop_hb.wait(10.0) and not self.stop_requested:
                            elapsed = int(time.time() - start_t)
                            log(f"⏳ [Heartbeat] Đang chờ Cổng BHYT xuất file '{status_text}'... ({elapsed}s / tối đa 1200s - Kết nối bình thường)")

                    hb_thread = threading.Thread(target=heartbeat_worker, daemon=True)
                    hb_thread.start()

                    try:
                        with page.expect_download(timeout=1200000) as download_info:
                            clicked_exp = page.evaluate("""() => {
                                try {
                                    const cc = window.ASPxClientControl ? window.ASPxClientControl.GetControlCollection() : null;
                                    const btn = window.btnExportExcel || (cc ? cc.GetByName('btnExportExcel') : null);
                                    if (btn && typeof btn.DoClick === 'function') {
                                        btn.DoClick();
                                        return true;
                                    }
                                } catch(e) {}
                                return false;
                            }""")
                            if not clicked_exp and btn_down_loc.is_visible(timeout=5000):
                                btn_down_loc.click(force=True)

                        download = download_info.value
                        download.save_as(dest_file_path)
                    finally:
                        stop_hb.set()
                        try:
                            hb_thread.join(timeout=1.0)
                        except Exception:
                            pass

                    if self.stop_requested:
                        return None, -1, expected_total

                    df_validated, c_rows = validate_listbh_excel_file(
                        dest_file_path,
                        status_label=status_text,
                        expected_total=expected_total,
                        allow_empty=allow_empty,
                    )
                    if expected_total is not None and c_rows < expected_total:
                        log(f"⚠️ CẢNH BÁO: Cổng báo {expected_total} dòng nhưng file '{status_text}' chỉ chứa {c_rows} dòng!")
                    else:
                        log(f"✅ Tải & xác thực thành công file '{status_text}': {c_rows} bản ghi.")
                    return df_validated, c_rows, expected_total

                final_dest_path = os.path.join(self.upload_dir, "listbh.xlsx")
                temp_da_path = os.path.join(self.upload_dir, "temp_listbh_da_de_nghi.xlsx")
                temp_chua_path = os.path.join(self.upload_dir, "temp_listbh_chua_de_nghi.xlsx")

                # Dọn dẹp các tệp listbh_YYYY_MM.xlsx tách tháng cũ nếu còn tồn tại
                try:
                    from services.excel_service import cleanup_legacy_monthly_listbh
                    cleanup_legacy_monthly_listbh(self.upload_dir)
                except Exception:
                    pass

                try:
                    if not tai_chua_de_nghi:
                        df_da, rows_da, expected_da = select_status_and_download("Đã đề nghị thanh toán", temp_da_path, allow_empty=False)
                        if self.stop_requested or rows_da == -1:
                            log("🛑 Tiến trình Luồng B đã bị dừng lại theo yêu cầu người dùng.")
                            return {"status": "stopped", "message": "Tiến trình đã được dừng bởi người dùng."}

                        os.replace(temp_da_path, final_dest_path)
                        total_rows = rows_da
                        expected_rows = expected_da
                        detail_msg = f"Tải thành công {total_rows} bản ghi 'Đã đề nghị thanh toán' Tháng {target_month}/{target_year}."
                    else:
                        log("🔄 [Đợt 1/2] Đang tải danh sách 'Đã đề nghị thanh toán'...")
                        df_da, rows_da, expected_da = select_status_and_download("Đã đề nghị thanh toán", temp_da_path, allow_empty=False)
                        if self.stop_requested or rows_da == -1:
                            log("🛑 Tiến trình Luồng B đã bị dừng lại theo yêu cầu người dùng.")
                            return {"status": "stopped", "message": "Tiến trình đã được dừng bởi người dùng."}

                        log("🔄 [Đợt 2/2] Đang tải danh sách 'Chưa đề nghị thanh toán'...")
                        df_chua, rows_chua, expected_chua = select_status_and_download("Chưa đề nghị thanh toán", temp_chua_path, allow_empty=True)
                        if self.stop_requested or rows_chua == -1:
                            log("🛑 Tiến trình Luồng B đã bị dừng lại theo yêu cầu người dùng.")
                            return {"status": "stopped", "message": "Tiến trình đã được dừng bởi người dùng."}

                        if df_chua is None or df_chua.empty:
                            os.replace(temp_da_path, final_dest_path)
                            total_rows = rows_da
                        else:
                            log(f"📂 Đang gộp 2 danh sách Excel (Đã đề nghị: {rows_da} dòng, Chưa đề nghị: {rows_chua} dòng)...")
                            df_merged = pd.concat([df_da, df_chua], ignore_index=True).dropna(how="all")
                            key_col_m = find_listbh_key_col_safe(df_merged)
                            if key_col_m:
                                df_merged["_dedup_lk"] = df_merged[key_col_m].apply(lambda x: normalize_ma_lk_cc(x).upper())
                                df_merged = df_merged[df_merged["_dedup_lk"].str.len() > 0]
                                df_merged = df_merged.drop_duplicates(subset=["_dedup_lk"], keep="first").drop(columns=["_dedup_lk"])
                            write_df_preserving_text_excel_safe(df_merged, final_dest_path)
                            total_rows = len(df_merged)

                        expected_rows = (expected_da or 0) + (expected_chua or 0) if (expected_da is not None or expected_chua is not None) else None
                        detail_msg = f"Tải và gộp thành công {total_rows} bản ghi Tháng {target_month}/{target_year} (Đã đề nghị: {rows_da}, Chưa đề nghị: {rows_chua})."
                        log(f"🎉 Gộp thành công toàn bộ dữ liệu vào listbh.xlsx: {total_rows} dòng!")
                finally:
                    for tmp_p in (temp_da_path, temp_chua_path):
                        if os.path.exists(tmp_p):
                            try:
                                os.remove(tmp_p)
                            except Exception:
                                pass

                context.storage_state(path=self.session_file)

                log(f"✅ Hoàn tất Luồng B (giữ nguyên cấu trúc file gốc): {final_dest_path} ({total_rows} bản ghi)")
                return {
                    "status": "success",
                    "file_path": final_dest_path,
                    "rows": total_rows,
                    "expected_rows": expected_rows,
                    "month": target_month,
                    "year": target_year,
                    "merged": tai_chua_de_nghi,
                    "message": detail_msg
                }

            except Exception as e:
                log(f"❌ Lỗi thực thi Luồng B: {str(e)}")
                raise e
            finally:
                self.is_busy = False
                self.current_flow = ""
                self.current_client_token = ""
                self.stop_requested = False
                self._current_browser = None
                self._current_context = None
                try:
                    context.close()
                except Exception:
                    pass
                try:
                    browser.close()
                except Exception:
                    pass


portal_service = PortalAutomationService()
