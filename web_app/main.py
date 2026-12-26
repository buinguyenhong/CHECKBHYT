import os
from typing import Optional
import datetime
import base64
import asyncio
from io import BytesIO
from fastapi import FastAPI, Depends, Request, Response, Form, UploadFile, File, HTTPException, status, BackgroundTasks
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import or_
from sqlalchemy.orm import Session
import pandas as pd

from database import engine, Base, SessionLocal, get_db
from models import User, AppConfig, Record, RecordLog, ErrorHistoryArchive
from auth import (
    hash_password, verify_password, get_current_user, require_admin, SESSION_COOKIE_NAME
)
from services import his_service, excel_service, compare_service, report_service, ma_may_lookup_service
from services.portal_automation import portal_service, portal_logs, add_portal_log, captcha_mgr, get_portal_logs_since

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploaded_files")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# ==========================================
# XOR CRYPTOGRAPHY FOR HIS DB PASSWORD
# ==========================================
SECRET_KEY = "bnkBHYT_encryptionKey_2026"

def encrypt_password(password: str) -> str:
    if not password:
        return ""
    try:
        pw_bytes = password.encode('utf-8')
        key_bytes = SECRET_KEY.encode('utf-8')
        encrypted_bytes = bytearray()
        for i, b in enumerate(pw_bytes):
            key_byte = key_bytes[i % len(key_bytes)]
            encrypted_bytes.append(b ^ key_byte)
        return base64.b64encode(encrypted_bytes).decode('utf-8')
    except Exception:
        return ""

def decrypt_password(encrypted_base64: str) -> str:
    if not encrypted_base64:
        return ""
    try:
        encrypted_bytes = base64.b64decode(encrypted_base64.encode('utf-8'))
        key_bytes = SECRET_KEY.encode('utf-8')
        decrypted_bytes = bytearray()
        for i, b in enumerate(encrypted_bytes):
            key_byte = key_bytes[i % len(key_bytes)]
            decrypted_bytes.append(b ^ key_byte)
        return decrypted_bytes.decode('utf-8')
    except Exception:
        return encrypted_base64

def resolve_loai_ca(record: Record) -> str:
    """Trả về 'Ngoại trú' hoặc 'Nội trú' với cơ chế fallback nếu loai_ca bị 'nan' hoặc trống."""
    loai_ca_val = record.loai_ca
    if not loai_ca_val or str(loai_ca_val).strip().lower() in ("nan", "none", ""):
        if record.ma_lk and record.ma_lk.startswith("TN."):
            return "Ngoại trú"
        else:
            return "Nội trú"
    return str(loai_ca_val).strip()


def _build_his_cfg_dict(db: Session) -> Optional[dict]:
    cfg = db.query(AppConfig).first()
    if not cfg:
        return None
    return {
        "driver": cfg.driver,
        "server": cfg.server,
        "database": cfg.database,
        "auth": cfg.auth,
        "user": cfg.user,
        "password": decrypt_password(cfg.password) if cfg.password else "",
        "sp_op": cfg.sp_op,
        "sp_ip": cfg.sp_ip,
    }


def _enrich_ma_may_safe(
    db: Session,
    records: Optional[list] = None,
    force_refresh: bool = False,
    log_callback=None,
) -> dict:
    try:
        cfg_dict = _build_his_cfg_dict(db)
        return ma_may_lookup_service.enrich_ma_may_records(
            db,
            cfg_dict,
            records=records,
            force_refresh=force_refresh,
            log_callback=log_callback,
        )
    except Exception as ex:
        msg = f"Lưu ý tra cứu Mã máy tự động: {ex}"
        if log_callback:
            try:
                log_callback(msg)
            except Exception:
                pass
        else:
            his_service.safe_print(f"[*] {msg}")
        return {"target_count": 0, "enriched_count": 0, "lookup_rows": 0}


def _record_detail_fields(r: Record) -> dict:
    return {
        "ma_dich_vu": getattr(r, "ma_dich_vu", "") or "",
        "ten_dich_vu": getattr(r, "ten_dich_vu", "") or "",
        "ngay_yl": getattr(r, "ngay_yl", "") or "",
        "ngay_th_yl": getattr(r, "ngay_th_yl", "") or "",
        "ngay_kq": getattr(r, "ngay_kq", "") or "",
        "nguoi_thuc_hien": getattr(r, "nguoi_thuc_hien", "") or "",
        "khoa_thuc_hien": getattr(r, "khoa_thuc_hien", "") or "",
        "ma_may": getattr(r, "ma_may", "") or "",
    }


def _match_error_definition(r: Record, defs_by_code: dict):
    import re
    r_clean = re.sub(r'[^A-Z0-9]', '', str(r.maloi or "").upper())
    matched_defs = defs_by_code.get(r_clean)
    if not matched_defs:
        return None
    mota_up = str(r.motaloi or "").upper()
    for d in matched_defs:
        kw_up = str(d.keyword or "").strip().upper()
        if not kw_up:
            return d
        if kw_up in mota_up:
            return d
        if kw_up == "MA_MAY" and "MÃ MÁY" in mota_up:
            return d
    return None

def normalize_date_to_iso(d_str: str) -> str:
    if not d_str:
        return ""
    clean = "".join([c for c in str(d_str) if c.isdigit()])
    if len(clean) == 8:
        return f"{clean[0:4]}-{clean[4:6]}-{clean[6:8]}"
    return ""


def _load_listbh_for_sync_range(upload_dir: str, tu_date: datetime.date, den_date: datetime.date):
    """
    Nạp dữ liệu listbh.xlsx nguyên bản từ upload_dir và lọc theo khoảng ngày đối soát.
    Trả về tuple (df_for_compare, df_in_range, log_msg).
    """
    df_raw = excel_service.load_combined_listbh_for_range(upload_dir, tu_date, den_date)
    if df_raw.empty:
        return pd.DataFrame(), pd.DataFrame(), "Thông báo: Không tìm thấy tệp listbh.xlsx. Chạy đối soát không có listbh (không đánh dấu ca FAIL)."

    has_valid_dates = "_ngay" in df_raw.columns and df_raw["_ngay"].dropna().shape[0] > 0
    df_in_range = excel_service.filter_listbh_by_date(df_raw, tu_date, den_date)

    if df_in_range.empty:
        if not has_valid_dates:
            return df_raw, df_raw, f"Đọc listbh.xlsx thành công ({len(df_raw)} ca, không có cột ngày lọc)."
        return (
            pd.DataFrame(),
            pd.DataFrame(),
            "Thông báo: Tệp listbh.xlsx không chứa dữ liệu trong khoảng ngày đối soát. Chạy đối soát không có listbh (không đánh dấu ca FAIL mới)."
        )

    return df_raw, df_in_range, f"Đọc listbh.xlsx thành công: {len(df_raw)} ca (trong khoảng ngày: {len(df_in_range)} ca)."


def _save_and_archive_listbh(
    contents: bytes,
    upload_dir: str,
    db: Optional[Session] = None,
    preloaded_raw_df: Optional[pd.DataFrame] = None,
    preloaded_lb_df: Optional[pd.DataFrame] = None
) -> int:
    """Lưu nguyên bản byte gốc vào listbh.xlsx (không làm sai cấu trúc/nhân dòng) và gạch nợ (RESOLVED) ngay các ca FAIL/LOI đã gửi."""
    os.makedirs(upload_dir, exist_ok=True)
    excel_service.cleanup_legacy_monthly_listbh(upload_dir)

    master_path = os.path.join(upload_dir, "listbh.xlsx")
    tmp_path = f"{master_path}.{os.getpid()}.tmp.xlsx"
    try:
        with open(tmp_path, "wb") as f:
            f.write(contents)
        os.replace(tmp_path, master_path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass

    if SYNC_PROGRESS.get("active"):
        return 0

    resolved_count = 0
    try:
        df_for_reconcile = (
            preloaded_lb_df
            if (preloaded_lb_df is not None and not preloaded_lb_df.empty)
            else excel_service.load_combined_listbh_for_range(upload_dir)
        )
        if df_for_reconcile is not None and not df_for_reconcile.empty:
            owns_db = db is None
            target_db = db if db is not None else SessionLocal()
            try:
                resolved_count = compare_service.reconcile_pending_records_with_listbh(
                    target_db, df_for_reconcile, datetime.date.today()
                )
                cfg = target_db.query(AppConfig).first()
                if cfg:
                    cfg.last_resolved = target_db.query(Record).filter(Record.status == "RESOLVED").count()
                    target_db.commit()
            finally:
                if owns_db:
                    target_db.close()
    except Exception:
        pass
    return resolved_count

# ==========================================
# GLOBAL STATE FOR ASYNC SYNC PROGRESS
# ==========================================
SYNC_PROGRESS = {
    "active": False,
    "progress": 0,
    "status": "Idle",
    "logs": [],
    "should_stop": False
}

def run_sync_in_background(from_date: str, to_date: str, include_errors: bool = False):
    global SYNC_PROGRESS
    SYNC_PROGRESS["active"] = True
    SYNC_PROGRESS["progress"] = 5
    SYNC_PROGRESS["status"] = "Đang bắt đầu..."
    SYNC_PROGRESS["logs"] = ["Khởi chạy tiến trình đối soát & đồng bộ..."]
    if include_errors:
        SYNC_PROGRESS["logs"].append("Chế độ: đối soát kèm file lỗi HoSoLoiChiTiet.xlsx.")
    else:
        SYNC_PROGRESS["logs"].append("Chế độ: đối soát danh sách đã gửi để tìm ca FAIL, chưa dùng file lỗi.")
    
    db_gen = get_db()
    db = next(db_gen)
    try:
        if SYNC_PROGRESS.get("should_stop"):
            raise ValueError("Tiến trình bị dừng bởi người dùng.")

        cfg = db.query(AppConfig).first()
        if not cfg:
            SYNC_PROGRESS["active"] = False
            SYNC_PROGRESS["status"] = "Lỗi"
            SYNC_PROGRESS["logs"].append("Lỗi: Chưa cấu hình kết nối SQL Server HIS.")
            return
            
        if SYNC_PROGRESS.get("should_stop"):
            raise ValueError("Tiến trình bị dừng bởi người dùng.")

        SYNC_PROGRESS["progress"] = 15
        SYNC_PROGRESS["status"] = "Đang kết nối SQL Server HIS..."
        SYNC_PROGRESS["logs"].append("Đang kiểm tra kết nối LAN tới CSDL SQL Server...")
        
        password = decrypt_password(cfg.password) if cfg.password else ""
        cfg_dict = {
            "driver": cfg.driver,
            "server": cfg.server,
            "database": cfg.database,
            "auth": cfg.auth,
            "user": cfg.user,
            "password": password,
            "sp_op": cfg.sp_op,
            "sp_ip": cfg.sp_ip
        }
        
        if SYNC_PROGRESS.get("should_stop"):
            raise ValueError("Tiến trình bị dừng bởi người dùng.")

        SYNC_PROGRESS["progress"] = 30
        SYNC_PROGRESS["status"] = "Đang truy vấn SQL Server HIS..."
        SYNC_PROGRESS["logs"].append(f"Truy vấn stored procedure Ngoại trú và Nội trú từ {from_date} đến {to_date}...")
        
        def sync_log(msg):
            SYNC_PROGRESS["logs"].append(msg)
            his_service.safe_print(f"[*] [Sync] {msg}")

        try:
            df_sql = his_service.fetch_his_data(cfg_dict, from_date, to_date, log_callback=sync_log)
            if SYNC_PROGRESS.get("should_stop"):
                raise ValueError("Tiến trình bị dừng bởi người dùng.")
            SYNC_PROGRESS["logs"].append(f"Đã tải thành công tổng cộng {len(df_sql)} bản ghi từ CSDL HIS.")
        except Exception as e:
            if SYNC_PROGRESS.get("should_stop") or str(e) == "Tiến trình bị dừng bởi người dùng.":
                raise ValueError("Tiến trình bị dừng bởi người dùng.")
            SYNC_PROGRESS["active"] = False
            SYNC_PROGRESS["status"] = "Lỗi"
            SYNC_PROGRESS["logs"].append(f"Lỗi truy vấn HIS LAN: {str(e)}")
            return
            
        if SYNC_PROGRESS.get("should_stop"):
            raise ValueError("Tiến trình bị dừng bởi người dùng.")

        tu_date = datetime.datetime.strptime(from_date, "%Y%m%d").date()
        den_date = datetime.datetime.strptime(to_date, "%Y%m%d").date()
        
        SYNC_PROGRESS["progress"] = 55
        SYNC_PROGRESS["status"] = "Đang đọc danh sách BHYT..."
        df_listbh, df_listbh_kpi, lb_msg = _load_listbh_for_sync_range(UPLOAD_DIR, tu_date, den_date)
        SYNC_PROGRESS["logs"].append(lb_msg)
            
        if SYNC_PROGRESS.get("should_stop"):
            raise ValueError("Tiến trình bị dừng bởi người dùng.")

        SYNC_PROGRESS["progress"] = 75
        if include_errors:
            SYNC_PROGRESS["status"] = "Đang đọc tệp báo cáo lỗi..."
            loi_path = os.path.join(UPLOAD_DIR, "HoSoLoiChiTiet.xlsx")
            if os.path.exists(loi_path):
                df_hsloi = excel_service.load_hosoloichitiet(loi_path)
                SYNC_PROGRESS["logs"].append(f"Đọc HoSoLoiChiTiet.xlsx thành công. Có {len(df_hsloi)} lỗi chi tiết.")
            else:
                df_hsloi = pd.DataFrame()
                SYNC_PROGRESS["logs"].append("Cảnh báo: Đã bật dùng file lỗi nhưng chưa tìm thấy HoSoLoiChiTiet.xlsx.")
        else:
            df_hsloi = pd.DataFrame()
            SYNC_PROGRESS["status"] = "Bỏ qua file lỗi chi tiết..."
            SYNC_PROGRESS["logs"].append("Bỏ qua HoSoLoiChiTiet.xlsx. Các ca chưa có trong listbh và chưa có lỗi sẽ được xếp nhóm FAIL.")
            
        if SYNC_PROGRESS.get("should_stop"):
            raise ValueError("Tiến trình bị dừng bởi người dùng.")

        SYNC_PROGRESS["progress"] = 85
        SYNC_PROGRESS["status"] = "Đang chạy đối soát & lưu trữ vào SQLite..."
        SYNC_PROGRESS["logs"].append("Đang đối soát 2 chiều, kế thừa ghi chú và tự động duyệt...")
        
        ngay_doi_soat = datetime.date.today()
        stats = compare_service.process_comparison(db, df_sql, df_listbh, df_hsloi, ngay_doi_soat, include_errors=include_errors)
        if include_errors:
            SYNC_PROGRESS["status"] = "Đang tra cứu thông tin Mã máy (XML3_CV130)..."
            _enrich_ma_may_safe(db, force_refresh=False, log_callback=sync_log)
        save_last_kpis(db, stats, df_listbh_kpi, ngay_doi_soat)
        
        if SYNC_PROGRESS.get("should_stop"):
            raise ValueError("Tiến trình bị dừng bởi người dùng.")

        SYNC_PROGRESS["progress"] = 100
        SYNC_PROGRESS["status"] = "Hoàn tất"
        SYNC_PROGRESS["logs"].append(f"ĐỐI SOÁT HOÀN TẤT THÀNH CÔNG. Ghi nhận: Tổng ca: {stats['total']} | Lỗi BHYT: {stats['loi']} | FAIL: {stats['fail']} | Đã gửi: {stats['sent']}")
        SYNC_PROGRESS["active"] = False
        
    except Exception as e:
        SYNC_PROGRESS["active"] = False
        if SYNC_PROGRESS.get("should_stop") or str(e) == "Tiến trình bị dừng bởi người dùng.":
            SYNC_PROGRESS["status"] = "Đã dừng"
            SYNC_PROGRESS["logs"].append("Tiến trình đối soát đã DỪNG theo yêu cầu người dùng.")
        else:
            SYNC_PROGRESS["status"] = "Lỗi"
            SYNC_PROGRESS["logs"].append(f"Lỗi đối soát ngầm: {str(e)}")
    finally:
        db.close()

# 1. Khởi tạo cơ sở dữ liệu SQLite
Base.metadata.create_all(bind=engine)

# Tự động đồng bộ các cột mới và index trong CSDL SQLite nếu chưa tồn tại
from sqlalchemy import text
try:
    with engine.begin() as conn:
        res_cfg = conn.execute(text("PRAGMA table_info(app_config)")).fetchall()
        cols_cfg = [r[1] for r in res_cfg]
        if "auto_sync_enabled" not in cols_cfg:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN auto_sync_enabled BOOLEAN DEFAULT 0"))
        if "auto_sync_time" not in cols_cfg:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN auto_sync_time VARCHAR DEFAULT '00:30'"))
        if "last_sync_date" not in cols_cfg:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN last_sync_date DATE"))
        if "last_tong_sql" not in cols_cfg:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN last_tong_sql INTEGER DEFAULT 0"))
        if "last_tong_bh" not in cols_cfg:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN last_tong_bh INTEGER DEFAULT 0"))
        if "last_da_gui" not in cols_cfg:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN last_da_gui INTEGER DEFAULT 0"))
        if "last_loi" not in cols_cfg:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN last_loi INTEGER DEFAULT 0"))
        if "last_fail" not in cols_cfg:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN last_fail INTEGER DEFAULT 0"))
        if "last_resolved" not in cols_cfg:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN last_resolved INTEGER DEFAULT 0"))
        if "portal_url" not in cols_cfg:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN portal_url VARCHAR DEFAULT 'https://gdbhyt.baohiemxahoi.gov.vn/'"))
        if "portal_ma_cskcb" not in cols_cfg:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN portal_ma_cskcb VARCHAR DEFAULT '66232'"))
        if "portal_username" not in cols_cfg:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN portal_username VARCHAR DEFAULT '066091019320'"))
        if "portal_password" not in cols_cfg:
            conn.execute(text("ALTER TABLE app_config ADD COLUMN portal_password VARCHAR DEFAULT 'Nguyenhong123@'"))

        res_rec = conn.execute(text("PRAGMA table_info(records)")).fetchall()
        cols_rec = [r[1] for r in res_rec]
        if "his_unlock_status" not in cols_rec:
            conn.execute(text("ALTER TABLE records ADD COLUMN his_unlock_status VARCHAR DEFAULT 'NORMAL'"))
        if "tong_tien" not in cols_rec:
            conn.execute(text("ALTER TABLE records ADD COLUMN tong_tien FLOAT DEFAULT 0.0"))
        if "tien_bhyt" not in cols_rec:
            conn.execute(text("ALTER TABLE records ADD COLUMN tien_bhyt FLOAT DEFAULT 0.0"))
        for col_name in ("ma_dich_vu", "ten_dich_vu", "ngay_yl", "ngay_th_yl", "ngay_kq", "nguoi_thuc_hien", "khoa_thuc_hien", "ma_may"):
            if col_name not in cols_rec:
                conn.execute(text(f"ALTER TABLE records ADD COLUMN {col_name} VARCHAR DEFAULT ''"))

        res_arch = conn.execute(text("PRAGMA table_info(error_history_archive)")).fetchall()
        cols_arch = [r[1] for r in res_arch]
        if "tong_tien" not in cols_arch:
            conn.execute(text("ALTER TABLE error_history_archive ADD COLUMN tong_tien FLOAT DEFAULT 0.0"))
        if "tien_bhyt" not in cols_arch:
            conn.execute(text("ALTER TABLE error_history_archive ADD COLUMN tien_bhyt FLOAT DEFAULT 0.0"))
        for col_name in ("ma_dich_vu", "ten_dich_vu", "ngay_yl", "ngay_th_yl", "ngay_kq", "nguoi_thuc_hien", "khoa_thuc_hien", "ma_may"):
            if col_name not in cols_arch:
                conn.execute(text(f"ALTER TABLE error_history_archive ADD COLUMN {col_name} VARCHAR DEFAULT ''"))

        # Tự động tạo các Composite Index và Index đơn hiệu năng cao cho bảng records
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_records_type_status_ngay ON records (type_group, status, ngay_ra_vien)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_records_dept_type_status ON records (ten_khoa, type_group, status)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_records_khoa_thuc_hien ON records (khoa_thuc_hien)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_archive_khoa_thuc_hien ON error_history_archive (khoa_thuc_hien)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_records_status ON records (status)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_records_type_group ON records (type_group)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_records_ngay_ra_vien ON records (ngay_ra_vien)"))
except Exception as e:
    print(f"[*] [Migration warning] {str(e)}")

# Tự động dọn dẹp các bản ghi trùng lặp trong DB sau khi migration cột hoàn tất
try:
    from services.compare_service import deduplicate_database_records
    from database import SessionLocal
    db_clean = SessionLocal()
    try:
        deduplicate_database_records(db_clean)
    finally:
        db_clean.close()
except Exception as startup_dedup_err:
    print(f"[STARTUP] Loi khi tu dong don dep trung lap du lieu cu: {startup_dedup_err}")

app = FastAPI(
    title="CheckBHYT LAN WebApp",
    description="Hệ thống đối soát BHYT chạy mạng LAN nội bộ bệnh viện",
    version="2.0.0"
)

# Đăng ký module XML Validator V2 độc lập cho Tab 9
from xml_validator_v2.router import router as xml_v2_router
from xml_validator_v2.db import init_val_db
init_val_db()
app.include_router(xml_v2_router)

def save_last_kpis(db: Session, stats: dict, df_listbh: pd.DataFrame, ngay_doi_soat: datetime.date):
    """Lưu KPI lần đối soát gần nhất. Không dùng count(records) vì records chỉ lưu ca cần xử lý."""
    cfg = db.query(AppConfig).first()
    if not cfg:
        cfg = AppConfig()
        db.add(cfg)

    cfg.last_sync_date = ngay_doi_soat
    cfg.last_tong_sql = int(stats.get("total", 0))
    cfg.last_tong_bh = int(len(df_listbh)) if df_listbh is not None else 0
    cfg.last_da_gui = int(stats.get("sent", 0))
    cfg.last_loi = int(stats.get("loi", 0))
    cfg.last_fail = int(stats.get("fail", 0))
    cfg.last_resolved = db.query(Record).filter(Record.status == "RESOLVED").count()
    db.commit()

# 2. Tạo tài khoản admin mặc định & config mặc định khi khởi chạy
db = next(get_db())
try:
    # Seed tài khoản admin
    admin_user = db.query(User).filter(User.username == "admin").first()
    if not admin_user:
        hashed = hash_password("adminBHYT2026")
        new_admin = User(username="admin", password_hash=hashed, role="admin", department_name="")
        db.add(new_admin)
        db.commit()
        print("[*] Da tao tai khoan admin mac dinh: admin / adminBHYT2026")

    # Seed hoặc cập nhật cấu hình mặc định sang Stored Procedure Optimized mới
    cfg = db.query(AppConfig).first()
    if not cfg:
        new_cfg = AppConfig()
        db.add(new_cfg)
        db.commit()
        print("[*] Da khoi tao cau hinh CSDL HIS mac dinh.")
    else:
        if "095" in str(cfg.sp_op) or "096" in str(cfg.sp_op) or not cfg.sp_op:
            cfg.sp_op = "dbo.sp_BCVP_DsDeNghiThanhToanBHYT_NgoaiTru_Optimized"
        if "096" in str(cfg.sp_ip) or "095" in str(cfg.sp_ip) or not cfg.sp_ip:
            cfg.sp_ip = "dbo.sp_BCVP_DsDeNghiThanhToanBHYT_NoiTru_Optimized"
        db.commit()

    # Backfill dữ liệu lỗi lịch sử nếu bảng error_history_archive còn rỗng
    compare_service.backfill_archive_from_records(db)

    # Seed danh mục lỗi mẫu (bổ sung & cập nhật định dạng)
    from models import ErrorDefinition
    import re
    
    sample_errors = [
        ErrorDefinition(
            error_code="XML 5 (Diễn biến LS)", 
            keyword="DIEN_BIEN_LS", 
            root_cause="Bác sĩ hoặc điều dưỡng quên ghi chép diễn biến bệnh / phiếu chăm sóc hàng ngày", 
            resolution="Mở bệnh án HIS -> Tab Khám bệnh -> Điền đầy đủ Diễn biến lâm sàng rồi bấm Lưu", 
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 8 (Tóm tắt HSBA)", 
            keyword="TOMTAT_KQ", 
            root_cause="Thiếu tóm tắt kết quả cận lâm sàng quan trọng", 
            resolution="Nhập đầy đủ thông tin tóm tắt kết quả cận lâm sàng trên phần mềm HIS rồi cho ra viện lại", 
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 8 (Tóm tắt HSBA)", 
            keyword="MA_TTDV", 
            root_cause="Thiếu mã tương đương dịch vụ kỹ thuật hoặc thuốc", 
            resolution="Liên hệ phòng IT để cập nhật danh mục tương đương hoặc ánh xạ mã dịch vụ kỹ thuật", 
            requires_his_reset=False
        ),
        ErrorDefinition(
            error_code="XML 3 (Dịch vụ kỹ thuật)", 
            keyword="NGAY_TH_YL", 
            root_cause="Ngày thực hiện y lệnh bị trống hoặc sai định dạng", 
            resolution="Sửa lại ngày thực hiện y lệnh trên HIS cho khớp với ngày ra viện", 
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 1 (Tổng hợp KBCB)", 
            keyword="XML1", 
            root_cause="Thông tin XML1 (Tổng hợp) chưa chuẩn xác, sai lệch số tiền hoặc thẻ BHYT", 
            resolution="Kiểm tra lại thẻ BHYT của bệnh nhân hoặc tính toán lại chi phí trên HIS trước khi phê duyệt gửi cổng", 
            requires_his_reset=False
        ),
        ErrorDefinition(
            error_code="XML 3 (Dịch vụ kỹ thuật)", 
            keyword="NGAY_YL", 
            root_cause="Giờ cấp y lệnh (NGAY_YL ở XML3) nằm trước giờ vào viện (NGAY_VAO ở XML1, XML8), thường do gộp chi phí ngoại trú vào nội trú", 
            resolution="Điều chỉnh lại trường NGAY_VAO lùi về đúng thời điểm đón tiếp ở phòng khám. Đảm bảo: NGAY_VAO <= NGAY_YL <= NGAY_VAO_NOI_TRU", 
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 4 (Cận lâm sàng)", 
            keyword="NGAY_KQ", 
            root_cause="Khai báo kết quả cận lâm sàng (GIA_TRI) nhưng bỏ trống ngày kết quả (NGAY_KQ)", 
            resolution="Bắt buộc điền NGAY_KQ nếu đã có kết quả. Nếu phải chờ nuôi cấy lâu ngày, có thể để trống khi gửi thông tuyến nhưng bắt buộc nhập bổ sung trên cổng trước khi đề nghị giám định", 
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 2 (Chi tiết thuốc)", 
            keyword="MA_DICH_VU", 
            root_cause="Khai báo thuốc/máu ở XML 2 có kèm dịch vụ (ví dụ: 2.6.NAT hoặc thuốc cản quang), nhưng mã dịch vụ này không có mặt trong XML 3", 
            resolution="Bổ dung dịch vụ kỹ thuật tương ứng vào XML 3, đảm bảo mã bên XML 2 và XML 3 khớp nhau từng ký tự", 
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 1 (Tổng hợp KBCB)", 
            keyword="MA_LOAI_KCB", 
            root_cause="Mã loại KCB là nội trú (3, 4) nhưng hồ sơ thiếu file Giấy ra viện (XML 7) hoặc Tóm tắt HSBA (XML 8)", 
            resolution="Lập và trích xuất thêm XML 7 và XML 8. Nếu bệnh nhân thực tế là ngoại trú, hãy sửa MA_LOAI_KCB về 01 hoặc 02", 
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 2 (Chi tiết thuốc)", 
            keyword="T_BNCCT", 
            root_cause="Chênh lệch tiền cùng chi trả (T_BNCCT, T_BHTT) do sai số làm tròn khi nhân tỷ lệ % giữa HIS và Cổng giám định", 
            resolution="Sửa trực tiếp số tiền ở dòng bị báo lỗi theo đúng con số mà hệ thống giám định gợi ý (thường lệch 0.01 đồng). Đảm bảo T_BNCCT + T_BHTT = THANH_TIEN_BH", 
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 3 (Dịch vụ kỹ thuật)", 
            keyword="TT_THAU", 
            root_cause="Nhóm Vật tư y tế (MA_NHOM = 10 ở XML 3) bắt buộc phải có thông tin thầu", 
            resolution="Nhập chuẩn 4 định dạng thầu theo quy định (Số quyết định;Gói thầu;Nhóm thầu;Năm;Đơn vị đấu thầu)", 
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 7 (Giấy ra viện)", 
            keyword="NGAY_CT", 
            root_cause="Thiếu ngày ký chứng từ trên Giấy ra viện", 
            resolution="Cập nhật ngày chứng từ (NGAY_CT) trên Giấy ra viện bắt buộc phải trùng với ngày ra viện (NGAY_RA)", 
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 7 (Giấy ra viện)", 
            keyword="MA_DINH_CHI_THAI", 
            root_cause="Ghi nhận có đình chỉ thai (MA_DINH_CHI_THAI = 1) nhưng để trống tuần tuổi thai hoặc nguyên nhân", 
            resolution="Bắt buộc nhập tuần tuổi thai (TUOI_THAI từ 1 đến 42 tuần) và nguyên nhân đình chỉ (NGUYENNHAN_DINHCHI)", 
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 11 (Giấy nghỉ việc BHXH)", 
            keyword="SO_NGAY_NGHI", 
            root_cause="Khai báo số ngày nghỉ không khớp công thức (DEN_NGAY - TU_NGAY + 1) hoặc cấp quá 30 ngày/lần", 
            resolution="Cân chỉnh lại ngày bắt đầu (TU_NGAY) trùng ngày đến khám, ngày kết thúc và tổng số ngày cho khớp logic toán học", 
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 3 (Dịch vụ kỹ thuật)",
            keyword="MA_MAY",
            root_cause="Dịch vụ kỹ thuật thuộc danh mục bắt buộc có Mã máy đi kèm nhưng bị thiếu hoặc sai định dạng MA_MAY trên XML3",
            resolution="Kiểm tra Khoa thực hiện / Người thực hiện để gán đúng mã máy thiết bị trên HIS, sau đó xuất và gửi lại XML",
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 1 (Tổng hợp KBCB)",
            keyword="MA_DOITUONG_KCB",
            root_cause="Sai hoặc để trống mã đối tượng KCB theo Thông tư 01/2025/TT-BYT (mã 1.16 không thuộc PL2/TT01, mã 1.3 thiếu phiếu chuyển tuyến, hoặc trống mã)",
            resolution="Kiểm tra lại thông tin tiếp nhận, mã bệnh ICD (PL2/TT01), giấy chuyển tuyến hoặc giấy hẹn khám lại trên HIS rồi gửi lại XML",
            requires_his_reset=True
        ),
        ErrorDefinition(
            error_code="XML 1 (Tổng hợp KBCB)",
            keyword="MA_THE_BHYT",
            root_cause="Mã thẻ BHYT sai định dạng hoặc không khớp cấu trúc quy định",
            resolution="Kiểm tra và chuẩn hóa lại mã thẻ BHYT của bệnh nhân trên HIS",
            requires_his_reset=True
        )
    ]

    all_existing = db.query(ErrorDefinition).all()
    for sample in sample_errors:
        sample_clean = re.sub(r'[^A-Z0-9]', '', sample.error_code.upper())
        
        # Tìm xem từ khóa này đã có trong danh mục chưa
        existing = None
        for ed in all_existing:
            ed_clean = re.sub(r'[^A-Z0-9]', '', str(ed.error_code or "").upper())
            if ed_clean.startswith(sample_clean) or sample_clean.startswith(ed_clean):
                if ed.keyword == sample.keyword:
                    existing = ed
                    break
        
        if existing:
            # Cập nhật thông tin mới
            existing.error_code = sample.error_code
            existing.root_cause = sample.root_cause
            existing.resolution = sample.resolution
            existing.requires_his_reset = sample.requires_his_reset
        else:
            # Thêm mới nếu chưa có
            db.add(sample)
            
    db.commit()
    print("[*] Da dong bo va khoi tao danh muc huong dan loi theo quy dinh moi.")
finally:
    db.close()

# 3. Cấu hình Templates & Static files
# Tạo thư mục static trống nếu chưa tồn tại
os.makedirs(os.path.join(os.path.dirname(__file__), "static"), exist_ok=True)
templates = Jinja2Templates(directory=os.path.join(os.path.dirname(__file__), "templates"))


# ==========================================
# ROUTERS: RENDERING PAGES
# ==========================================

@app.get("/", response_class=HTMLResponse)
def root(request: Request, db: Session = Depends(get_db)):
    """Chuyển hướng trang dựa trên trạng thái đăng nhập"""
    username = request.cookies.get(SESSION_COOKIE_NAME)
    if not username:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    
    user = db.query(User).filter(User.username == username).first()
    if not user:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
        
    if user.role == "admin":
        return RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)
    return RedirectResponse(url="/department", status_code=status.HTTP_303_SEE_OTHER)


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    """Trang đăng nhập"""
    return templates.TemplateResponse(request=request, name="login.html")


@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request, user: User = Depends(require_admin)):
    """Bảng điều khiển dành cho phòng IT"""
    return templates.TemplateResponse(request=request, name="admin.html")


@app.get("/portal-automation", response_class=HTMLResponse)
def portal_automation_page(request: Request, user: User = Depends(require_admin)):
    """Màn hình chuyên biệt độc lập: Tự động hóa Cổng BHYT (Luồng B & Luồng C Mới)"""
    return templates.TemplateResponse(request=request, name="portal_automation.html")



@app.get("/department", response_class=HTMLResponse)
def department_page(request: Request, user: User = Depends(get_current_user)):
    """Bảng điều khiển dành cho các Khoa Lâm Sàng"""
    if user.role == "admin":
        return RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(request=request, name="department.html")


# ==========================================
# API: AUTHENTICATION
# ==========================================

@app.post("/auth/login")
def login(
    response: Response,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db)
):
    """Đăng nhập hệ thống & thiết lập Cookie"""
    user = db.query(User).filter(User.username == username).first()
    if not user or not verify_password(user.password_hash, password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tên đăng nhập hoặc mật khẩu không chính xác"
        )
        
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=username,
        httponly=True,
        max_age=86400 * 30  # Lưu session 30 ngày
    )
    return {"status": "success", "role": user.role}


@app.post("/auth/logout")
def logout():
    """Đăng xuất hệ thống & Xóa Cookie"""
    response = RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(SESSION_COOKIE_NAME)
    return response


@app.get("/auth/me")
def get_me(user: User = Depends(get_current_user)):
    """Lấy thông tin tài khoản đang đăng nhập"""
    return {
        "username": user.username,
        "role": user.role,
        "department_name": user.department_name
    }


# ==========================================
# API: DATABASE CONFIG & TEST (IT ONLY)
# ==========================================

@app.get("/api/config")
def get_config(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Lấy cấu hình kết nối SQL Server HIS hiện tại (ẩn mật khẩu thực tế)"""
    cfg = db.query(AppConfig).first()
    if not cfg:
        return None
    return {
        "driver": cfg.driver,
        "server": cfg.server,
        "database": cfg.database,
        "auth": cfg.auth,
        "user": cfg.user,
        "password": "••••••••" if cfg.password else "",
        "sp_op": cfg.sp_op,
        "sp_ip": cfg.sp_ip,
        "auto_sync_enabled": getattr(cfg, "auto_sync_enabled", False),
        "auto_sync_time": getattr(cfg, "auto_sync_time", "00:30")
    }


@app.post("/api/config")
def save_config(
    cfg_data: dict,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Cập nhật cấu hình CSDL HIS (mã hóa mật khẩu)"""
    cfg = db.query(AppConfig).first()
    if not cfg:
        cfg = AppConfig()
        db.add(cfg)

    cfg.driver = cfg_data.get("driver", cfg.driver)
    cfg.server = cfg_data.get("server", cfg.server)
    cfg.database = cfg_data.get("database", cfg.database)
    cfg.auth = cfg_data.get("auth", cfg.auth)
    cfg.user = cfg_data.get("user", cfg.user)
    
    new_pw = cfg_data.get("password", "")
    if new_pw and new_pw != "••••••••":
        cfg.password = encrypt_password(new_pw)
        
    cfg.sp_op = cfg_data.get("sp_op", cfg.sp_op)
    cfg.sp_ip = cfg_data.get("sp_ip", cfg.sp_ip)
    cfg.auto_sync_enabled = cfg_data.get("auto_sync_enabled", False)
    cfg.auto_sync_time = cfg_data.get("auto_sync_time", "00:30")

    db.commit()
    return {"status": "success"}


@app.get("/api/config/drivers")
def get_available_drivers(user: User = Depends(require_admin)):
    """Lấy danh sách các ODBC drivers đã cài đặt trên hệ thống máy chủ"""
    try:
        import pyodbc
        drivers = pyodbc.drivers()
    except Exception:
        drivers = []
    return {"drivers": drivers}


@app.post("/api/config/clear-cache")
def clear_his_cache(user: User = Depends(require_admin)):
    """Xóa toàn bộ các tệp cache truy vấn SQL Server HIS để giải phóng dung lượng và tải mới dữ liệu"""
    try:
        res = his_service.clear_sql_cache()
        del_count = res.get("deleted_count", 0)
        freed_kb = res.get("freed_kb", 0)
        return {
            "status": "success",
            "deleted_count": del_count,
            "freed_kb": freed_kb,
            "message": f"Đã dọn dẹp thành công {del_count} tệp cache ({freed_kb} KB)." if del_count > 0 else "Đã xóa sạch bộ đệm Cache SQL (Hiện không có tệp rác tồn đọng)."
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/error-definitions")
def get_error_definitions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Lấy danh sách danh mục hướng dẫn lỗi"""
    from models import ErrorDefinition
    defs = db.query(ErrorDefinition).all()
    return defs


@app.post("/api/error-definitions")
def save_error_definition(
    data: dict,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Thêm mới hoặc cập nhật một định nghĩa lỗi"""
    from models import ErrorDefinition
    def_id = data.get("id")
    if def_id:
        err_def = db.query(ErrorDefinition).filter(ErrorDefinition.id == def_id).first()
    else:
        err_def = None
        
    if not err_def:
        err_def = ErrorDefinition()
        db.add(err_def)
        
    err_def.error_code = data.get("error_code", "").strip()
    err_def.keyword = data.get("keyword", "").strip()
    err_def.root_cause = data.get("root_cause", "").strip()
    err_def.resolution = data.get("resolution", "").strip()
    err_def.requires_his_reset = data.get("requires_his_reset", False)
    
    db.commit()
    return {"status": "success", "id": err_def.id}


@app.delete("/api/error-definitions/{id}")
def delete_error_definition(
    id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Xóa một định nghĩa lỗi khỏi danh mục"""
    from models import ErrorDefinition
    err_def = db.query(ErrorDefinition).filter(ErrorDefinition.id == id).first()
    if not err_def:
        raise HTTPException(status_code=404, detail="Không tìm thấy lỗi cần xóa")
    db.delete(err_def)
    db.commit()
    return {"status": "success"}


@app.post("/api/records/{id}/toggle-his-unlock")
def toggle_record_his_unlock(
    id: int,
    action_type: str = Form(...), # 'UNLOCK' | 'CLOSE'
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Bật/Tắt trạng thái mở khóa bệnh án và sinh script TrangThai cho IT copy chạy trên SSMS"""
    record = db.query(Record).filter(Record.id == id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bệnh nhân này")
        
    ma_lk = record.ma_lk

    if action_type not in {"UNLOCK", "CLOSE"}:
        raise HTTPException(status_code=400, detail="Loại thao tác mở/khóa HIS không hợp lệ.")

    if resolve_loai_ca(record) != "Nội trú":
        raise HTTPException(status_code=400, detail="Script mở khóa bệnh án hiện chỉ áp dụng cho ca Nội trú.")

    sql_command = his_service.build_benhan_unlock_sql([ma_lk], action_type)

    if action_type == "UNLOCK":
        record.his_unlock_status = "UNLOCKED"
        log_action = "IT Admin sinh script đưa BenhAn.TrangThai về DaXuatVien để khoa sửa."
    else:
        record.his_unlock_status = "NORMAL"
        log_action = "IT Admin sinh script đưa BenhAn.TrangThai về DaThanhToan để khóa lại sau khi khoa sửa."
        
    new_log = RecordLog(
        record_id=record.id,
        username=user.username,
        action="CHANGE_STATUS",
        note=log_action
    )
    db.add(new_log)
    db.commit()
    
    return {
        "status": "success", 
        "his_unlock_status": record.his_unlock_status,
        "sql_command": sql_command
    }


@app.post("/api/admin/bulk-unlock")
def bulk_unlock_department_records(
    data: dict,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    IT sinh script mở khóa / khóa lại bệnh án hàng loạt theo khoa.
    Chỉ lấy các ca LOI chưa RESOLVED mà ErrorDefinition đánh dấu requires_his_reset=True.
    """
    department_name = data.get("department_name", "").strip()
    action_type = data.get("action_type", "").strip()  # 'UNLOCK' | 'CLOSE'
    
    if not department_name:
        raise HTTPException(status_code=400, detail="Chưa chọn khoa phòng.")
    if action_type not in {"UNLOCK", "CLOSE"}:
        raise HTTPException(status_code=400, detail="Loại thao tác không hợp lệ. Chỉ hỗ trợ UNLOCK hoặc CLOSE.")

    # 1. Lấy danh sách mã lỗi cần trả hồ sơ về khoa
    from models import ErrorDefinition
    reset_defs = db.query(ErrorDefinition).filter(
        ErrorDefinition.requires_his_reset == True
    ).all()
    
    if not reset_defs:
        return {
            "status": "success",
            "sql_command": "-- Chưa có mã lỗi nào được đánh dấu 'Cần trả hồ sơ về khoa' trong danh mục Hướng dẫn Lỗi.",
            "count": 0,
            "records": []
        }

    # 2. Lấy tất cả ca LOI chưa RESOLVED của khoa
    dept_records = db.query(Record).filter(
        Record.ten_khoa == department_name,
        Record.type_group == "LOI",
        Record.status != "RESOLVED"
    ).all()

    # 3. Lọc theo ErrorDefinition: chỉ lấy ca khớp mã lỗi + keyword (so khớp mềm dẻo)
    matched_records = []
    for r in dept_records:
        r_clean = re.sub(r'[^A-Z0-9]', '', str(r.maloi or "").upper())
        for d in reset_defs:
            d_clean = re.sub(r'[^A-Z0-9]', '', str(d.error_code or "").upper())
            if d_clean == r_clean or d_clean.startswith(r_clean):
                if not d.keyword or (d.keyword and r.motaloi and d.keyword in r.motaloi):
                    matched_records.append(r)
                    break

    if not matched_records:
        action_label = "mở khóa" if action_type == "UNLOCK" else "khóa lại"
        return {
            "status": "success",
            "sql_command": f"-- Không có ca nào trong khoa [{department_name}] cần {action_label} bệnh án.",
            "count": 0,
            "records": []
        }

    # 4. Lọc chỉ lấy nội trú (script mở khóa bệnh án chỉ áp dụng nội trú)
    noi_tru_records = [r for r in matched_records if resolve_loai_ca(r) == "Nội trú"]
    ngoai_tru_records = [r for r in matched_records if resolve_loai_ca(r) != "Nội trú"]

    keys = [r.ma_lk for r in noi_tru_records]
    sql_command = his_service.build_benhan_unlock_sql(keys, action_type) if keys else ""

    # Nếu có ca ngoại trú khớp ErrorDef nhưng không cần mở khóa, ghi chú thêm
    notes = []
    if ngoai_tru_records:
        notes.append(f"-- Lưu ý: Có {len(ngoai_tru_records)} ca ngoại trú cần sửa lỗi nhưng không cần mở khóa bệnh án.")
    if not keys:
        sql_command = "-- Không có ca nội trú nào cần mở khóa bệnh án trong khoa này."
        if notes:
            sql_command = "\n".join(notes) + "\n" + sql_command

    if keys:
        if notes:
            sql_command = "\n".join(notes) + "\n\n" + sql_command
            
        # 5. Cập nhật trạng thái mở khóa cho từng record
        new_status = "UNLOCKED" if action_type == "UNLOCK" else "NORMAL"
        action_label = "Trả hồ sơ về khoa (mở khóa bệnh án)" if action_type == "UNLOCK" else "Khóa lại bệnh án sau khi khoa sửa xong"
        
        for r in noi_tru_records:
            r.his_unlock_status = new_status
            log = RecordLog(
                record_id=r.id,
                username=user.username,
                action="CHANGE_STATUS",
                note=f"[Hàng loạt] {action_label}. Khoa: {department_name}"
            )
            db.add(log)
        db.commit()

    # Trả về thông tin ca đã xử lý để frontend hiển thị
    record_info = []
    for r in noi_tru_records:
        record_info.append({
            "ma_lk": r.ma_lk,
            "ho_ten": r.ho_ten,
            "ma_the": r.ma_the,
            "maloi": r.maloi,
            "motaloi": r.motaloi
        })

    return {
        "status": "success",
        "sql_command": sql_command,
        "count": len(noi_tru_records),
        "ngoai_tru_count": len(ngoai_tru_records),
        "records": record_info
    }


@app.get("/api/admin/dept-unlock-preview")
def preview_department_unlock(
    department_name: str,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Xem trước danh sách ca LOI của khoa và cờ requires_his_reset"""
    from models import ErrorDefinition
    reset_defs = db.query(ErrorDefinition).filter(
        ErrorDefinition.requires_his_reset == True
    ).all()

    dept_records = db.query(Record).filter(
        Record.ten_khoa == department_name,
        Record.type_group == "LOI",
        Record.status != "RESOLVED"
    ).all()

    matched = []
    for r in dept_records:
        requires_reset = False
        r_clean = re.sub(r'[^A-Z0-9]', '', str(r.maloi or "").upper())
        for d in reset_defs:
            d_clean = re.sub(r'[^A-Z0-9]', '', str(d.error_code or "").upper())
            if d_clean == r_clean or d_clean.startswith(r_clean):
                if not d.keyword or (d.keyword and r.motaloi and d.keyword in r.motaloi):
                    requires_reset = True
                    break
        matched.append({
            "id": r.id,
            "ma_lk": r.ma_lk,
            "ho_ten": r.ho_ten,
            "ma_the": r.ma_the,
            "maloi": r.maloi,
            "motaloi": r.motaloi,
            "loai_ca": resolve_loai_ca(r),
            "ngay_ra_vien": r.ngay_ra_vien.isoformat() if r.ngay_ra_vien else "",
            "his_unlock_status": r.his_unlock_status or "NORMAL",
            "requires_his_reset": requires_reset
        })

    noi_tru_reset = len([m for m in matched if m["loai_ca"] == "Nội trú" and m["requires_his_reset"]])

    return {
        "department_name": department_name,
        "total": len(matched),
        "noi_tru_reset": noi_tru_reset,
        "records": matched
    }

@app.post("/api/config/test-connection")
def test_his_connection(
    test_data: dict = None,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Kiểm tra kết nối CSDL HIS trên mạng LAN. Hỗ trợ cả test cấu hình lưu sẵn hoặc test cấu hình truyền trực tiếp từ UI"""
    cfg = db.query(AppConfig).first()
    
    if test_data:
        driver = test_data.get("driver")
        server = test_data.get("server")
        database = test_data.get("database")
        auth = test_data.get("auth")
        user_db = test_data.get("user")
        password_raw = test_data.get("password", "")
        
        if password_raw == "••••••••":
            password_plain = decrypt_password(cfg.password) if (cfg and cfg.password) else ""
        else:
            password_plain = password_raw
    else:
        if not cfg:
            raise HTTPException(status_code=400, detail="Chưa cấu hình thông tin kết nối")
        driver = cfg.driver
        server = cfg.server
        database = cfg.database
        auth = cfg.auth
        user_db = cfg.user
        password_plain = decrypt_password(cfg.password) if cfg.password else ""

    try:
        cfg_dict = {
            "driver": driver,
            "server": server,
            "database": database,
            "auth": auth,
            "user": user_db,
            "password": password_plain
        }
        success = his_service.test_connection(cfg_dict)
        return {"success": success}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==========================================
# API: EXCEL FILE UPLOADS (IT ONLY)
# ==========================================

@app.post("/api/upload/listbh")
async def upload_listbh(
    file: UploadFile = File(...),
    user: User = Depends(require_admin)
):
    """Tải lên file Excel danh sách BHYT đã gửi (chạy trên thread riêng và tự động gạch nợ FAIL/LOI)"""
    try:
        contents = await file.read()

        def _process_upload_listbh_sync():
            df_lb = excel_service.load_listbh(BytesIO(contents))
            resolved_count = _save_and_archive_listbh(
                contents, UPLOAD_DIR, preloaded_lb_df=df_lb
            )
            return len(df_lb), resolved_count

        row_count, resolved_count = await asyncio.to_thread(_process_upload_listbh_sync)
        return {
            "status": "success",
            "rows": row_count,
            "resolved_count": resolved_count,
            "filename": file.filename
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Lỗi đọc file Excel listbh: {str(e)}")


@app.post("/api/upload/loi")
async def upload_loi(
    file: UploadFile = File(...),
    user: User = Depends(require_admin)
):
    """Tải lên file Excel báo cáo lỗi chi tiết từ cổng BHYT và tự động cập nhật/ghép lỗi ngay lập tức"""
    try:
        contents = await file.read()
        username_str = user.username

        def _process_upload_loi_sync():
            df = excel_service.load_hosoloichitiet(BytesIO(contents))

            save_path = os.path.join(UPLOAD_DIR, "HoSoLoiChiTiet.xlsx")
            tmp_path = f"{save_path}.{os.getpid()}.tmp.xlsx"
            try:
                with open(tmp_path, "wb") as f:
                    f.write(contents)
                os.replace(tmp_path, save_path)
            finally:
                if os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except Exception:
                        pass

            updated_count = 0
            if not df.empty:
                local_db = SessionLocal()
                try:
                    last_record = local_db.query(Record).order_by(Record.ngay_doi_soat.desc()).first()
                    if last_record:
                        target_date = last_record.ngay_doi_soat
                        active_records_pre = local_db.query(Record).filter(
                            Record.ngay_doi_soat == target_date,
                            Record.status != "RESOLVED"
                        ).all()
                        trusted_keys_upload = {his_service.chuan_hoa_ma_lk(r.ma_lk).upper() for r in active_records_pre if r.ma_lk}
                        num_map_upload = excel_service.build_trusted_numeric_ma_lk_map(trusted_keys_upload)
                        error_map = {}
                        for _, row in df.iterrows():
                            lk = excel_service.resolve_ma_lk_against_trusted_set(row["MA_LK"], trusted_keys_upload, num_map_upload)
                            if not lk:
                                continue
                            maloi_u = str(row.get("MALOI", "") or "").strip().upper()
                            mota_clean = compare_service.clean_error_desc(str(row.get("MOTALOI", "") or ""))
                            err_key = (maloi_u, mota_clean.lower())
                            err_list = error_map.setdefault(lk, [])
                            if not any(item["err_key"] == err_key for item in err_list):
                                err_list.append({
                                    "err_key": err_key,
                                    "maloi": maloi_u,
                                    "motaloi": mota_clean,
                                    "ngay_ra": row.get("Ngày ra", None) if not pd.isna(row.get("Ngày ra")) else None,
                                })

                        recs_by_lk = {}
                        for r in active_records_pre:
                            rec_lk = his_service.chuan_hoa_ma_lk(r.ma_lk).upper()
                            if rec_lk:
                                recs_by_lk.setdefault(rec_lk, []).append(r)

                        for rec_lk, err_list in error_map.items():
                            lk_recs = recs_by_lk.get(rec_lk, [])
                            if not lk_recs:
                                continue
                            fail_recs = [r for r in lk_recs if r.type_group == "FAIL"]
                            loi_recs = [r for r in lk_recs if r.type_group == "LOI"]

                            loi_by_err_key = {}
                            for lr in loi_recs:
                                ek = (
                                    str(lr.maloi or "").strip().upper(),
                                    compare_service.clean_error_desc(str(lr.motaloi or "")).lower(),
                                )
                                loi_by_err_key.setdefault(ek, lr)

                            template_rec = fail_recs[0] if fail_recs else (loi_recs[0] if loi_recs else lk_recs[0])
                            fail_idx = 0

                            for err in err_list:
                                ek = err["err_key"]
                                existing_loi = loi_by_err_key.get(ek)
                                if existing_loi is not None:
                                    if err["ngay_ra"] and existing_loi.ngay_ra != err["ngay_ra"]:
                                        existing_loi.ngay_ra = err["ngay_ra"]
                                        updated_count += 1
                                    continue

                                if fail_idx < len(fail_recs):
                                    target_rec = fail_recs[fail_idx]
                                    fail_idx += 1
                                    target_rec.ma_lk = rec_lk
                                    target_rec.type_group = "LOI"
                                    target_rec.maloi = err["maloi"]
                                    target_rec.motaloi = err["motaloi"]
                                    target_rec.ngay_ra = err["ngay_ra"]
                                    updated_count += 1
                                    local_db.add(RecordLog(
                                        record_id=target_rec.id,
                                        username=username_str,
                                        action="CHANGE_STATUS",
                                        note=f"Tu dong ghep ma loi moi nap: {err['maloi']} - {err['motaloi']}"
                                    ))
                                    compare_service.sync_archive_error(local_db, target_rec)
                                    loi_by_err_key[ek] = target_rec
                                else:
                                    new_rec = Record(
                                        ma_lk=rec_lk,
                                        ho_ten=template_rec.ho_ten,
                                        ma_the=template_rec.ma_the,
                                        ten_khoa=template_rec.ten_khoa,
                                        ma_y_te=template_rec.ma_y_te,
                                        ngay_ra_vien=template_rec.ngay_ra_vien,
                                        loai_ca=template_rec.loai_ca,
                                        tong_tien=template_rec.tong_tien or 0.0,
                                        tien_bhyt=template_rec.tien_bhyt or 0.0,
                                        ngay_doi_soat=template_rec.ngay_doi_soat,
                                        status="PENDING",
                                        type_group="LOI",
                                        maloi=err["maloi"],
                                        motaloi=err["motaloi"],
                                        ngay_ra=err["ngay_ra"],
                                        note="",
                                    )
                                    local_db.add(new_rec)
                                    local_db.flush()
                                    updated_count += 1
                                    local_db.add(RecordLog(
                                        record_id=new_rec.id,
                                        username=username_str,
                                        action="CREATE",
                                        note=f"Tu dong bo sung dong loi moi nap: {err['maloi']} - {err['motaloi']}"
                                    ))
                                    compare_service.sync_archive_error(local_db, new_rec)
                                    loi_by_err_key[ek] = new_rec

                        local_db.commit()
                        compare_service.deduplicate_database_records(local_db)
                        _enrich_ma_may_safe(local_db, force_refresh=False)
                finally:
                    local_db.close()

            return len(df), updated_count

        row_count, updated_count = await asyncio.to_thread(_process_upload_loi_sync)
        return {
            "status": "success",
            "rows": row_count,
            "filename": file.filename,
            "updated_records": updated_count
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Lỗi đọc file Excel HoSoLoiChiTiet: {str(e)}")


# =========================================================================
# API: BHYT PORTAL AUTOMATION (V2 - DIRECT URL DOWNLOAD & NATIVE BROWSER)
# =========================================================================

@app.get("/api/automation/logs")
def get_automation_logs(user: User = Depends(require_admin)):
    """Lấy danh sách log tiến trình tự động hóa Cổng BHYT thời gian thực (JSON)"""
    return {"logs": [x["text"] if isinstance(x, dict) else str(x) for x in portal_logs[-60:]]}


@app.get("/api/automation/v2/logs")
async def stream_automation_logs(request: Request):
    """Server-Sent Events (SSE) để truyền log tiến trình thời gian thực lên giao diện web"""
    async def event_generator():
        last_id = 0
        while True:
            if await request.is_disconnected():
                break
            new_lines, last_id = get_portal_logs_since(last_id)
            for line in new_lines:
                yield f"data: {line}\n\n"
            await asyncio.sleep(0.5)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/api/automation/v2/stop")
async def stop_automation_flow(
    user: User = Depends(require_admin)
):
    """Dừng ngay lập tức tác vụ tự động hóa đang chạy"""
    success = portal_service.stop_current_flow()
    if success:
        return {"status": "success", "message": "Đã gửi lệnh dừng tiến trình thành công"}
    return {"status": "idle", "message": "Hiện không có tác vụ nào đang chạy"}


@app.post("/api/automation/v2/flow-c")
async def run_automation_v2_flow_c(
    data: dict,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    Kích hoạt Luồng C Mới: Tải trực tiếp siêu tốc qua Direct URL, gộp file & lọc trùng dòng.
    """
    ma_cskcb = str(data.get("maCoSoKCB", "")).strip() or "66232"
    username = str(data.get("username", "")).strip() or "066091019320"
    password = str(data.get("password", "")).strip()
    filter_col5 = str(data.get("filterCol5", "1")).strip()
    from_stt = int(data.get("fromSTT", 1))
    to_stt = int(data.get("toSTT", 100))
    client_token = str(data.get("clientToken", "")).strip()
    tai_canh_bao = bool(data.get("taiCanhBao", data.get("tai_canh_bao", True)))
    thang = data.get("thang", None)
    nam = data.get("nam", None)

    portal_service.update_config(ma_cskcb=ma_cskcb, username=username, password=password)

    try:
        add_portal_log(
            f"--- BẮT ĐẦU LUỒNG C MỚI (STT {from_stt} -> {to_stt}, Kèm HS cảnh báo: {'CÓ' if tai_canh_bao else 'KHÔNG'}) ---"
        )
        result = await asyncio.to_thread(
            portal_service.run_flow_c,
            from_stt,
            to_stt,
            filter_col5,
            add_portal_log,
            client_token,
            tai_canh_bao,
            thang,
            nam,
        )
        return {
            "status": result.get("status", "success"),
            "flow": "C",
            "downloaded_count": result.get("downloaded_count", 0),
            "failed_count": result.get("failed_count", 0),
            "failed_records": result.get("failed_records", []),
            "portal_total_items": result.get("portal_total_items"),
            "warning_enabled": result.get("warning_enabled", tai_canh_bao),
            "warning_rows": result.get("warning_rows", 0),
            "warning_error": result.get("warning_error", ""),
            "summary": result.get("summary", {}),
            "message": result.get("message", "Tải hoàn tất Luồng C.")
        }
    except Exception as e:
        add_portal_log(f"LỖI THỰC THI LUỒNG C: {str(e)}")
        return JSONResponse(status_code=500, content={"status": "error", "detail": str(e)})


@app.post("/api/automation/v2/flow-b")
async def run_automation_v2_flow_b(
    data: dict,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    Kích hoạt Luồng B Mới: Khởi chạy Chrome/Edge native tải trọn vẹn listbh.xlsx với timeout 1200s.
    """
    ma_cskcb = str(data.get("maCoSoKCB", "")).strip() or "66232"
    username = str(data.get("username", "")).strip() or "066091019320"
    password = str(data.get("password", "")).strip()
    client_token = str(data.get("clientToken", "")).strip()
    thang = data.get("thang", None)
    nam = data.get("nam", None)
    tai_chua_de_nghi = bool(data.get("taiChuaDeNghi", False) or data.get("tai_chua_de_nghi", False))

    portal_service.update_config(ma_cskcb=ma_cskcb, username=username, password=password)

    try:
        cur_m = thang or datetime.datetime.now().month
        add_portal_log(f"--- BẮT ĐẦU LUỒNG B (TẢI listbh.xlsx - THÁNG {cur_m}, GỘP CHƯA ĐỀ NGHỊ: {'CÓ' if tai_chua_de_nghi else 'KHÔNG'}) ---")
        result = await asyncio.to_thread(portal_service.run_flow_b, add_portal_log, client_token, thang, tai_chua_de_nghi, nam)
        resolved_count = 0
        if result.get("status") == "success":
            def _reconcile_flow_b_sync():
                df_combined = excel_service.load_combined_listbh_for_range(UPLOAD_DIR)
                if df_combined is None or df_combined.empty:
                    return 0
                local_db = SessionLocal()
                try:
                    cnt = compare_service.reconcile_pending_records_with_listbh(
                        local_db, df_combined, datetime.date.today()
                    )
                    cfg = local_db.query(AppConfig).first()
                    if cfg:
                        cfg.last_resolved = local_db.query(Record).filter(Record.status == "RESOLVED").count()
                        local_db.commit()
                    return cnt
                finally:
                    local_db.close()

            resolved_count = await asyncio.to_thread(_reconcile_flow_b_sync)
            if resolved_count > 0:
                add_portal_log(f"Đã tự động gạch nợ (RESOLVED) {resolved_count} ca FAIL/LOI từ listbh vừa tải.")
        return {
            "status": result.get("status", "success"),
            "flow": "B",
            "rows": result.get("rows", 0),
            "expected_rows": result.get("expected_rows"),
            "resolved_count": resolved_count,
            "month": result.get("month", cur_m),
            "year": result.get("year"),
            "merged": result.get("merged", tai_chua_de_nghi),
            "file_path": result.get("file_path", ""),
            "message": result.get("message", "Tải hoàn tất Luồng B.")
        }
    except Exception as e:
        add_portal_log(f"LỖI THỰC THI LUỒNG B: {str(e)}")
        return JSONResponse(status_code=500, content={"status": "error", "detail": str(e)})


@app.post("/api/automation/v2/submit-captcha")
async def submit_automation_captcha(
    data: dict,
    user: User = Depends(require_admin)
):
    """Nhận mã Captcha do người dùng nhập từ xa trên giao diện máy trạm"""
    captcha_val = str(data.get("captcha", "")).strip()
    if not captcha_val:
        return JSONResponse(status_code=400, content={"status": "error", "detail": "Mã Captcha không được để trống"})
    captcha_mgr.user_captcha_value = captcha_val
    captcha_mgr.waiting_event.set()
    return {"status": "success", "message": "Đã gửi mã Captcha lên máy chủ"}


@app.post("/api/automation/v2/refresh-captcha")
async def refresh_automation_captcha(
    user: User = Depends(require_admin)
):
    """Yêu cầu đổi mã Captcha mới trên Cổng BHYT"""
    captcha_mgr.refresh_event.set()
    return {"status": "success", "message": "Đã yêu cầu đổi mã Captcha"}


@app.post("/api/automation/v2/merge-only")
async def run_automation_v2_merge_only(user: User = Depends(require_admin)):
    """Gộp thủ công các file Excel có sẵn trong thư mục temp_errors."""
    from services.portal_automation import TEMP_ERROR_DIR, UPLOAD_DIR
    out_p = os.path.join(UPLOAD_DIR, "HoSoLoiChiTiet.xlsx")
    try:
        summary = await asyncio.to_thread(portal_service.merge_excel_files, TEMP_ERROR_DIR, out_p, add_portal_log)
        return {"status": "success", "summary": summary}
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "detail": str(e)})


@app.get("/api/automation/v2/download-file")
def download_automation_file(file_type: str = "error_detail", user: User = Depends(require_admin)):
    """Tải file Excel kết quả về máy trạm người dùng."""
    from services.portal_automation import UPLOAD_DIR
    if file_type == "listbh":
        fpath = os.path.join(UPLOAD_DIR, "listbh.xlsx")
        fname = "listbh.xlsx"
    else:
        fpath = os.path.join(UPLOAD_DIR, "HoSoLoiChiTiet.xlsx")
        fname = "HoSoLoiChiTiet.xlsx"

    if not os.path.exists(fpath):
        raise HTTPException(status_code=404, detail=f"Chưa có tệp {fname}. Vui lòng chạy tải trước.")

    return FileResponse(path=fpath, filename=fname, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.post("/api/automation/v2/import-to-system")
async def import_automation_to_system(
    data: dict,
    user: User = Depends(require_admin)
):
    """
    Tự động nạp file vừa tải (listbh.xlsx hoặc HoSoLoiChiTiet.xlsx) vào CSDL đối soát CHECKBHYT.
    Khoảng ngày đối soát lấy từ fromDate, toDate hoặc mặc định từ đầu tháng đến hôm qua (Today - 1 ngày).
    """
    flow = str(data.get("flow", "C")).upper()
    default_to = datetime.date.today() - datetime.timedelta(days=1)
    default_from = default_to.replace(day=1)

    from_date_raw = str(data.get("fromDate", "") or data.get("from_date", "")).strip()
    to_date_raw = str(data.get("toDate", "") or data.get("to_date", "")).strip()

    clean_from = from_date_raw.replace("-", "").replace("/", "") if from_date_raw else default_from.strftime("%Y%m%d")
    clean_to = to_date_raw.replace("-", "").replace("/", "") if to_date_raw else default_to.strftime("%Y%m%d")

    try:
        add_portal_log(f"Đang kích hoạt đối soát tự động với CSDL HIS cho khoảng ngày {clean_from} - {clean_to}...")
        include_errors = (flow == "C")

        def _run_import_compare_sync():
            local_db = SessionLocal()
            try:
                return compare_records(clean_from, clean_to, include_errors=include_errors, user=user, db=local_db)
            finally:
                local_db.close()

        compare_res = await asyncio.to_thread(_run_import_compare_sync)
        add_portal_log(f"Đối soát tự động hoàn tất thành công! ✅ (Tổng: {compare_res.get('total', 0)} ca, Đã gửi: {compare_res.get('sent', 0)}, Lỗi: {compare_res.get('loi', 0)}, Chưa gửi FAIL: {compare_res.get('fail', 0)})")
        return {
            "status": "success",
            "compare_result": compare_res,
            "from_date": clean_from,
            "to_date": clean_to,
            "message": f"Đã nạp file và đối soát thành công CSDL từ {clean_from} đến {clean_to}!"
        }
    except Exception as e:
        add_portal_log(f"Lỗi khi đối soát tự động: {str(e)}")
        return JSONResponse(status_code=500, content={"status": "error", "detail": str(e)})


@app.post("/api/automation/v2/upload-and-reconcile")
async def upload_and_reconcile_from_tool(
    file: UploadFile = File(...),
    flow: str = Form("C"),
    fromDate: Optional[str] = Form(None),
    toDate: Optional[str] = Form(None),
    from_date: Optional[str] = Form(None),
    to_date: Optional[str] = Form(None)
):
    """
    Nhận file tải về từ tool local runner (listbh.xlsx hoặc HoSoLoiChiTiet.xlsx),
    lưu vào thư mục uploaded_files và tự động kích hoạt đối soát với CSDL HIS theo khoảng ngày chỉ định.
    """
    from services.portal_automation import UPLOAD_DIR as PA_UPLOAD_DIR
    flow_upper = flow.upper()
    target_filename = "listbh.xlsx" if flow_upper == "B" else "HoSoLoiChiTiet.xlsx"
    dest_path = os.path.join(PA_UPLOAD_DIR, target_filename)

    content = await file.read()

    default_to = datetime.date.today() - datetime.timedelta(days=1)
    default_from = default_to.replace(day=1)

    from_raw = (fromDate or from_date or "").strip()
    to_raw = (toDate or to_date or "").strip()

    clean_from = from_raw.replace("-", "").replace("/", "") if from_raw else default_from.strftime("%Y%m%d")
    clean_to = to_raw.replace("-", "").replace("/", "") if to_raw else default_to.strftime("%Y%m%d")

    def _run_tool_upload_and_reconcile_sync():
        local_db = SessionLocal()
        try:
            if flow_upper == "B":
                _save_and_archive_listbh(content, PA_UPLOAD_DIR, db=local_db)
            else:
                tmp_path = f"{dest_path}.{os.getpid()}.tmp.xlsx"
                try:
                    with open(tmp_path, "wb") as f:
                        f.write(content)
                    os.replace(tmp_path, dest_path)
                finally:
                    if os.path.exists(tmp_path):
                        try:
                            os.remove(tmp_path)
                        except Exception:
                            pass

            admin_user = local_db.query(User).filter(User.role == "admin").first()
            if not admin_user:
                admin_user = local_db.query(User).first()

            include_errors = (flow_upper == "C")
            return compare_records(clean_from, clean_to, include_errors=include_errors, user=admin_user, db=local_db)
        finally:
            local_db.close()

    compare_res = await asyncio.to_thread(_run_tool_upload_and_reconcile_sync)
    return {
        "status": "success",
        "flow": flow,
        "filename": target_filename,
        "from_date": clean_from,
        "to_date": clean_to,
        "compare_result": compare_res,
        "message": f"Đã nhận file {target_filename} và hoàn tất đối soát CSDL từ {clean_from} đến {clean_to}!"
    }


@app.post("/api/automation/v2/upload-bc-and-reconcile")
async def upload_bc_and_reconcile_from_tool(
    listbh_file: UploadFile = File(...),
    loi_file: UploadFile = File(...),
    fromDate: Optional[str] = Form(None),
    toDate: Optional[str] = Form(None),
    from_date: Optional[str] = Form(None),
    to_date: Optional[str] = Form(None),
):
    """
    Nhận đồng thời cả listbh.xlsx (Luồng B) và HoSoLoiChiTiet.xlsx (Luồng C) từ tool runner,
    lưu an toàn vào uploaded_files và chạy đối soát CSDL 1 lần duy nhất (include_errors=True).
    """
    from services.portal_automation import UPLOAD_DIR as PA_UPLOAD_DIR

    content_b = await listbh_file.read()
    content_c = await loi_file.read()

    default_to = datetime.date.today() - datetime.timedelta(days=1)
    default_from = default_to.replace(day=1)

    from_raw = (fromDate or from_date or "").strip()
    to_raw = (toDate or to_date or "").strip()

    clean_from = from_raw.replace("-", "").replace("/", "") if from_raw else default_from.strftime("%Y%m%d")
    clean_to = to_raw.replace("-", "").replace("/", "") if to_raw else default_to.strftime("%Y%m%d")

    dest_loi_path = os.path.join(PA_UPLOAD_DIR, "HoSoLoiChiTiet.xlsx")

    def _run_bc_upload_and_reconcile_sync():
        local_db = SessionLocal()
        try:
            _save_and_archive_listbh(content_b, PA_UPLOAD_DIR, db=local_db)

            tmp_path = f"{dest_loi_path}.{os.getpid()}.tmp.xlsx"
            try:
                with open(tmp_path, "wb") as f:
                    f.write(content_c)
                os.replace(tmp_path, dest_loi_path)
            finally:
                if os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except Exception:
                        pass

            admin_user = local_db.query(User).filter(User.role == "admin").first()
            if not admin_user:
                admin_user = local_db.query(User).first()

            return compare_records(clean_from, clean_to, include_errors=True, user=admin_user, db=local_db)
        finally:
            local_db.close()

    compare_res = await asyncio.to_thread(_run_bc_upload_and_reconcile_sync)
    return {
        "status": "success",
        "flow": "BC",
        "from_date": clean_from,
        "to_date": clean_to,
        "compare_result": compare_res,
        "message": f"Đã nhận cả listbh.xlsx + HoSoLoiChiTiet.xlsx và hoàn tất đối soát CSDL từ {clean_from} đến {clean_to}!"
    }


# Fallback tương thích ngược cho các client cũ nếu có gọi endpoint cũ
@app.post("/api/automation/flow-b")
async def legacy_flow_b(data: dict, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return await run_automation_v2_flow_b(data, user, db)


@app.post("/api/automation/flow-c")
async def legacy_flow_c(data: dict, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return await run_automation_v2_flow_c(data, user, db)







@app.get("/api/client/config")
def get_client_config(db: Session = Depends(get_db)):
    """Trả về cấu hình Cổng BHYT để Client RPA Runner đồng bộ."""
    cfg = db.query(AppConfig).first()
    return {
        "portal_url": cfg.portal_url if cfg and cfg.portal_url else "https://gdbhyt.baohiemxahoi.gov.vn/",
        "portal_ma_cskcb": cfg.portal_ma_cskcb if cfg and cfg.portal_ma_cskcb else "66232",
        "portal_username": cfg.portal_username if cfg and cfg.portal_username else "066091019320",
        "portal_password": cfg.portal_password if cfg and cfg.portal_password else "Nguyenhong123@"
    }


# ==========================================

# API: CORRELATION & COMPARE ENGINE
# ==========================================

def validate_reconciliation_files(from_date: str, to_date: str, include_errors: bool):
    """Xác thực sự tồn tại và khoảng ngày của các file dữ liệu đầu vào (listbh.xlsx & HoSoLoiChiTiet.xlsx)"""
    # Chuẩn hóa khoảng ngày đối soát
    try:
        clean_from = from_date.replace('-', '').replace('/', '')
        clean_to = to_date.replace('-', '').replace('/', '')
        tu_date = datetime.datetime.strptime(clean_from, "%Y%m%d").date()
        den_date = datetime.datetime.strptime(clean_to, "%Y%m%d").date()
    except Exception:
        raise HTTPException(status_code=400, detail="Khoảng ngày đối soát đầu vào không hợp lệ.")

    # Nếu đối soát kèm lỗi, kiểm tra HoSoLoiChiTiet.xlsx
    if include_errors:
        loi_path = os.path.join(UPLOAD_DIR, "HoSoLoiChiTiet.xlsx")
        if not os.path.exists(loi_path):
            raise HTTPException(
                status_code=400, 
                detail="Chưa tải lên tệp lỗi chi tiết (HoSoLoiChiTiet.xlsx). Vui lòng upload trước khi chạy đối soát kèm lỗi."
            )
        try:
            df_hsloi = excel_service.load_hosoloichitiet(loi_path)
            if df_hsloi.empty:
                raise HTTPException(
                    status_code=400, 
                    detail="Tệp HoSoLoiChiTiet.xlsx đã tải lên trống hoặc không chứa dữ liệu hợp lệ."
                )
            
            # Lọc theo khoảng ngày nếu TẤT CẢ các dòng trong file lỗi đều có cột "Ngày ra" hợp lệ.
            # Tránh chặn nhầm khi HoSoLoiChiTiet.xlsx gộp giữa lỗi QĐ 3176 (không có Ngày ra) và DS cảnh báo (có Ngày ra hôm nay).
            if "Ngày ra" in df_hsloi.columns and df_hsloi["Ngày ra"].notna().all():
                mask = (df_hsloi["Ngày ra"] >= tu_date) & (df_hsloi["Ngày ra"] <= den_date)
                df_hsloi_filtered = df_hsloi.loc[mask]
                if df_hsloi_filtered.empty:
                    dates = df_hsloi["Ngày ra"].dropna()
                    if not dates.empty:
                        min_d = min(dates).strftime("%d/%m/%Y")
                        max_d = max(dates).strftime("%d/%m/%Y")
                        range_hint = f"Tệp lỗi chỉ chứa dữ liệu từ ngày {min_d} đến {max_d}."
                    else:
                        range_hint = "Tệp lỗi không chứa cột ngày tháng hợp lệ."
                    raise HTTPException(
                        status_code=400,
                        detail=f"Tệp HoSoLoiChiTiet.xlsx không chứa dữ liệu lỗi nào trong khoảng ngày đối soát {tu_date.strftime('%d/%m/%Y')} - {den_date.strftime('%d/%m/%Y')}. {range_hint} Vui lòng upload tệp lỗi đúng."
                    )
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Lỗi đọc kiểm tra tệp HoSoLoiChiTiet.xlsx: {str(e)}")


@app.get("/api/records/compare")
def compare_records(
    from_date: str,
    to_date: str,
    include_errors: bool = False,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Đồng bộ SQL HIS bệnh viện, so sánh danh sách và sinh dữ liệu đối soát (Giải mã mật khẩu HIS)"""
    validate_reconciliation_files(from_date, to_date, include_errors)
    cfg = db.query(AppConfig).first()
    if not cfg:
        raise HTTPException(status_code=400, detail="Vui lòng cấu hình kết nối SQL Server trước.")

    try:
        # 1. Truy vấn SQL Server HIS
        password_plain = decrypt_password(cfg.password) if cfg.password else ""
        cfg_dict = {
            "driver": cfg.driver,
            "server": cfg.server,
            "database": cfg.database,
            "auth": cfg.auth,
            "user": cfg.user,
            "password": password_plain,
            "sp_op": cfg.sp_op,
            "sp_ip": cfg.sp_ip
        }
        df_sql = his_service.fetch_his_data(cfg_dict, from_date, to_date, log_callback=lambda msg: his_service.safe_print(f"[*] [Compare] {msg}"))
        if df_sql.empty:
            raise HTTPException(status_code=400, detail="Stored Procedure HIS không trả về bản ghi nào trong khoảng ngày này.")

        # Parse ngày đối soát dạng yyyyMMdd thành datetime.date
        tu_date = datetime.datetime.strptime(from_date, "%Y%m%d").date()
        den_date = datetime.datetime.strptime(to_date, "%Y%m%d").date()

        # 2. Đọc danh sách listbh kết hợp các tháng và lọc kiểm tra khoảng ngày
        df_listbh, df_listbh_kpi, _ = _load_listbh_for_sync_range(UPLOAD_DIR, tu_date, den_date)

        # 3. Đọc file lỗi Excel tạm đã upload nếu người dùng chủ động bật
        if include_errors:
            loi_path = os.path.join(UPLOAD_DIR, "HoSoLoiChiTiet.xlsx")
            if os.path.exists(loi_path):
                df_hsloi = excel_service.load_hosoloichitiet(loi_path)
            else:
                df_hsloi = pd.DataFrame()
        else:
            df_hsloi = pd.DataFrame()

        # 4. Thực hiện đối soát thông minh
        ngay_doi_soat = datetime.date.today()
        stats = compare_service.process_comparison(db, df_sql, df_listbh, df_hsloi, ngay_doi_soat, include_errors=include_errors)
        if include_errors:
            _enrich_ma_may_safe(db, force_refresh=False)
        save_last_kpis(db, stats, df_listbh_kpi, ngay_doi_soat)
        
        return stats
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==========================================
# API: ASYNC PROGRESS BAR FOR RECONCILIATION
# ==========================================

@app.post("/api/sync/start")
def start_sync(
    from_date: str,
    to_date: str,
    background_tasks: BackgroundTasks,
    include_errors: bool = False,
    user: User = Depends(require_admin)
):
    """Kích hoạt tiến trình đối soát chạy ngầm bất đồng bộ"""
    validate_reconciliation_files(from_date, to_date, include_errors)
    global SYNC_PROGRESS
    if SYNC_PROGRESS["active"]:
        raise HTTPException(status_code=400, detail="Đang có một tiến trình đối soát khác chạy ngầm. Vui lòng đợi.")
        
    SYNC_PROGRESS["should_stop"] = False
    background_tasks.add_task(run_sync_in_background, from_date.replace('-', ''), to_date.replace('-', ''), include_errors)
    return {"status": "success", "message": "Đã bắt đầu đối soát chạy ngầm."}


@app.get("/api/sync/status")
def get_sync_status(user: User = Depends(require_admin)):
    """Lấy trạng thái & phần trăm tiến trình đối soát thời gian thực"""
    global SYNC_PROGRESS
    return SYNC_PROGRESS


@app.post("/api/sync/stop")
def stop_sync(user: User = Depends(require_admin)):
    """Dừng tiến trình đối soát đang chạy ngầm và ngắt các câu lệnh SQL đang thực thi"""
    global SYNC_PROGRESS
    if not SYNC_PROGRESS["active"]:
        return {"status": "success", "message": "Không có tiến trình đối soát nào đang chạy."}
        
    SYNC_PROGRESS["should_stop"] = True
    SYNC_PROGRESS["status"] = "Đang dừng..."
    SYNC_PROGRESS["logs"].append("Người dùng yêu cầu dừng đối soát. Đang ngắt kết nối SQL và dừng luồng...")
    
    # Ngắt các kết nối SQL đang hoạt động
    his_service.abort_all_queries()
    
    return {"status": "success", "message": "Đã gửi yêu cầu dừng đối soát."}


@app.get("/api/departments/unique")
def get_unique_departments(
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Lấy danh sách các tên khoa phòng duy nhất có trong dữ liệu đối soát (gồm cả Khoa điều trị & Khoa thực hiện)"""
    depts = db.query(Record.ten_khoa).distinct().all()
    depts_th = db.query(Record.khoa_thuc_hien).distinct().all()
    dept_set = {d[0] for d in depts if d[0]} | {d[0] for d in depts_th if d[0]}
    dept_names = list(dept_set)
    if not dept_names:
        dept_names = ["Khám bệnh", "Khoa Ngoại", "Khoa Nội", "Khoa Sản", "Khoa Nhi"]
    return sorted(dept_names)


# ==========================================
# API: CLINICAL DEPARTMENT (KHOA LÂM SÀNG)
# ==========================================

@app.get("/api/records/dept")
def get_department_records(
    status: str = "ALL",
    month: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Lấy danh sách các ca LỖI thuộc quản lý của khoa (cả Khoa điều trị và Khoa thực hiện)"""
    if not user.department_name:
        return []
        
    query = db.query(Record).filter(
        or_(Record.ten_khoa == user.department_name, Record.khoa_thuc_hien == user.department_name),
        Record.type_group == "LOI"
    )
    
    if status == "PENDING":
        query = query.filter(Record.status.in_(["PENDING", "WAITING_RESEND"]))
    elif status == "RESOLVED":
        query = query.filter(Record.status == "RESOLVED")
    elif status != "ALL":
        query = query.filter(Record.status == status)

    # Lọc theo tháng nếu có (format YYYY-MM)
    if month:
        try:
            year, mon = map(int, month.split("-"))
            month_start = datetime.date(year, mon, 1)
            if mon == 12:
                month_end = datetime.date(year + 1, 1, 1)
            else:
                month_end = datetime.date(year, mon + 1, 1)
            query = query.filter(
                Record.ngay_ra_vien >= month_start,
                Record.ngay_ra_vien < month_end
            )
        except (ValueError, TypeError):
            pass
        
    records = query.order_by(Record.status.asc(), Record.ngay_ra_vien.asc()).all()
    
    # Làm giàu dữ liệu hướng dẫn sửa lỗi từ danh mục (Tối ưu từ điển băm O(1))
    from models import ErrorDefinition
    import re
    defs = db.query(ErrorDefinition).all()
    defs_by_code = {}
    for d in defs:
        d_clean = re.sub(r'[^A-Z0-9]', '', str(d.error_code or "").upper())
        if d_clean:
            if d_clean not in defs_by_code:
                defs_by_code[d_clean] = []
            defs_by_code[d_clean].append(d)
    
    result = []
    for r in records:
        is_dt = (r.ten_khoa == user.department_name)
        is_th = (getattr(r, "khoa_thuc_hien", "") == user.department_name)
        if is_dt and is_th:
            dept_role = "Khoa điều trị & Thực hiện"
        elif is_th:
            dept_role = "Khoa thực hiện"
        else:
            dept_role = "Khoa điều trị"

        item = {
            "id": r.id,
            "ma_lk": r.ma_lk,
            "ho_ten": r.ho_ten,
            "ma_the": r.ma_the,
            "ten_khoa": r.ten_khoa,
            "ma_y_te": r.ma_y_te,
            "ngay_ra_vien": r.ngay_ra_vien,
            "ngay_ra": r.ngay_ra,
            "maloi": r.maloi,
            "motaloi": r.motaloi,
            "status": r.status,
            "note": r.note,
            "tong_tien": float(r.tong_tien or 0.0),
            "tien_bhyt": float(r.tien_bhyt or 0.0),
            "loai_ca": resolve_loai_ca(r),
            "dept_role": dept_role,
            "root_cause": "Chưa rõ nguyên nhân (Hệ thống tự động quét)",
            "resolution": "Chờ phòng IT bổ sung hướng dẫn chi tiết",
            "requires_his_reset": False
        }
        item.update(_record_detail_fields(r))
        
        matched_d = _match_error_definition(r, defs_by_code)
        if matched_d:
            item["root_cause"] = matched_d.root_cause
            item["resolution"] = matched_d.resolution
            item["requires_his_reset"] = matched_d.requires_his_reset
            item["maloi"] = matched_d.error_code
        result.append(item)
    return result


@app.get("/api/records/dept/stats")
def get_department_stats(
    month: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Thống kê theo tháng cho khoa lâm sàng (gồm cả Khoa điều trị và Khoa thực hiện)"""
    if not user.department_name:
        return {"month": month or "", "total_loi": 0, "resolved": 0, "pending": 0, "overdue_7_days": 0, "sync_count": 0}

    # Parse tháng, mặc định tháng hiện tại
    today = datetime.date.today()
    if month:
        try:
            year, mon = map(int, month.split("-"))
        except (ValueError, TypeError):
            year, mon = today.year, today.month
    else:
        year, mon = today.year, today.month
        month = f"{year:04d}-{mon:02d}"

    month_start = datetime.date(year, mon, 1)
    if mon == 12:
        month_end = datetime.date(year + 1, 1, 1)
    else:
        month_end = datetime.date(year, mon + 1, 1)

    dept_filter = or_(Record.ten_khoa == user.department_name, Record.khoa_thuc_hien == user.department_name)
    base_query = db.query(Record).filter(
        dept_filter,
        Record.type_group == "LOI",
        Record.ngay_ra_vien >= month_start,
        Record.ngay_ra_vien < month_end
    )

    all_records = base_query.all()
    total_loi = len(all_records)
    resolved = sum(1 for r in all_records if r.status == "RESOLVED")
    pending = total_loi - resolved

    # Đếm quá 7 ngày: chỉ tính ca chưa RESOLVED
    overdue_threshold = today - datetime.timedelta(days=7)
    overdue_7_days = sum(
        1 for r in all_records
        if r.status != "RESOLVED" and r.ngay_ra_vien and r.ngay_ra_vien <= overdue_threshold
    )

    # Đếm số lần đối soát có tạo record LOI thuộc khoa trong tháng
    sync_dates = db.query(Record.ngay_doi_soat).filter(
        dept_filter,
        Record.type_group == "LOI",
        Record.ngay_doi_soat >= month_start,
        Record.ngay_doi_soat < month_end
    ).distinct().all()
    sync_count = len(sync_dates)

    return {
        "month": month,
        "total_loi": total_loi,
        "resolved": resolved,
        "pending": pending,
        "overdue_7_days": overdue_7_days,
        "sync_count": sync_count
    }


@app.get("/api/export/dept/loi")
def export_department_loi(
    month: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Xuất file Excel danh sách lỗi BHYT của khoa theo tháng (cả Khoa điều trị và Khoa thực hiện)"""
    if not user.department_name:
        raise HTTPException(status_code=400, detail="Tài khoản chưa được gán khoa phòng.")

    today = datetime.date.today()
    if month:
        try:
            year, mon = map(int, month.split("-"))
        except (ValueError, TypeError):
            year, mon = today.year, today.month
    else:
        year, mon = today.year, today.month

    month_start = datetime.date(year, mon, 1)
    if mon == 12:
        month_end = datetime.date(year + 1, 1, 1)
    else:
        month_end = datetime.date(year, mon + 1, 1)

    records = db.query(Record).filter(
        or_(Record.ten_khoa == user.department_name, Record.khoa_thuc_hien == user.department_name),
        Record.type_group == "LOI",
        Record.status != "RESOLVED",
        Record.ngay_ra_vien >= month_start,
        Record.ngay_ra_vien < month_end
    ).order_by(Record.ngay_ra_vien.asc()).all()
    records = ma_may_lookup_service.deduplicate_loi_records(records)

    data = []
    for r in records:
        days_overdue = ""
        if r.ngay_ra_vien and r.status != "RESOLVED":
            diff = (today - r.ngay_ra_vien).days
            if diff >= 7:
                days_overdue = f"Quá {diff} ngày"
            elif diff >= 5:
                days_overdue = f"Cảnh báo {diff} ngày"

        data.append({
            "MA_LK": r.ma_lk,
            "Họ tên": r.ho_ten,
            "Mã thẻ BHYT": r.ma_the,
            "Khoa điều trị": r.ten_khoa or "",
            "Ngày ra viện": r.ngay_ra_vien,
            "Loại ca": resolve_loai_ca(r),
            "Mã lỗi": r.maloi,
            "Mô tả lỗi": r.motaloi,
            "Tên dịch vụ": getattr(r, "ten_dich_vu", "") or "",
            "Ngày y lệnh": getattr(r, "ngay_yl", "") or "",
            "Ngày kết quả": getattr(r, "ngay_kq", "") or "",
            "Người thực hiện": getattr(r, "nguoi_thuc_hien", "") or "",
            "Khoa thực hiện": getattr(r, "khoa_thuc_hien", "") or "",
            "Tổng tiền": float(r.tong_tien or 0.0),
            "Tiền BHYT": float(r.tien_bhyt or 0.0),
            "Cảnh báo": days_overdue,
            "Ghi chú": r.note or ""
        })

    df = pd.DataFrame(data)
    if not df.empty:
        mask_thau_thuoc = (
            df["Mã lỗi"].astype(str).str.upper().str.contains("TT_THAU|MA_THUOC", na=False) |
            df["Mô tả lỗi"].astype(str).str.upper().str.contains("TT_THAU|MA_THUOC", na=False)
        )
        df_thau_thuoc = df[mask_thau_thuoc]
        df_chung = df[~mask_thau_thuoc]
    else:
        df_thau_thuoc = pd.DataFrame(columns=df.columns)
        df_chung = df

    # Tính toán ngày bắt đầu và ngày kết thúc thực tế của tháng để hiển thị trên tên file (ví dụ: _0106_3006)
    end_of_month = month_end - datetime.timedelta(days=1)
    date_suffix = f"_{month_start.strftime('%d%m')}_{end_of_month.strftime('%d%m')}"

    dept_safe = user.department_name.replace(" ", "_").replace("/", "_")
    filename = f"LOI_BHYT_{dept_safe}{date_suffix}.xlsx"
    out_path = os.path.join(UPLOAD_DIR, filename)
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        df_chung.to_excel(writer, sheet_name="Lỗi chung", index=False)
        df_thau_thuoc.to_excel(writer, sheet_name="Lỗi thầu thuốc", index=False)
        excel_service.apply_text_format_to_ma_lk_columns(writer.sheets["Lỗi chung"])
        excel_service.apply_text_format_to_ma_lk_columns(writer.sheets["Lỗi thầu thuốc"])

    return FileResponse(
        out_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=filename
    )


# ==========================================
# API: IT ADMIN PROCESS (FAIL & REVIEW LIST)
# ==========================================

@app.get("/api/records/admin/sql")
def get_admin_sql_records(
    from_date: str,
    to_date: str,
    loai_ca: Optional[str] = None,
    ngay_ra_vien: Optional[str] = None,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Lấy danh sách dữ liệu bệnh nhân tải từ SQL HIS (dùng cache nếu có)"""
    cfg = db.query(AppConfig).first()
    if not cfg:
        raise HTTPException(status_code=400, detail="Chưa cấu hình kết nối SQL Server HIS.")
        
    try:
        password_plain = decrypt_password(cfg.password) if cfg.password else ""
        cfg_dict = {
            "driver": cfg.driver,
            "server": cfg.server,
            "database": cfg.database,
            "auth": cfg.auth,
            "user": cfg.user,
            "password": password_plain,
            "sp_op": cfg.sp_op,
            "sp_ip": cfg.sp_ip
        }
        
        # Gọi fetch_his_data để tận dụng tối đa cơ chế cache .pkl
        df = his_service.fetch_his_data(cfg_dict, from_date.replace('-', ''), to_date.replace('-', ''), log_callback=lambda msg: his_service.safe_print(f"[*] [AdminSQL] {msg}"))
        if df.empty:
            return []
            
        # Lọc loại ca
        if loai_ca and loai_ca != "All":
            df = df[df["Loại ca"] == loai_ca]
            
        # Lọc ngày ra viện (dạng YYYY-MM-DD)
        if ngay_ra_vien:
            try:
                dt_filter = datetime.datetime.strptime(ngay_ra_vien, "%Y-%m-%d").date()
                
                # So sánh an toàn cả dạng date/datetime/Timestamp lẫn chuỗi string, bỏ qua giá trị rỗng
                def match_date(val):
                    if pd.isna(val) or val is None:
                        return False
                    
                    # Nếu là Timestamp hoặc datetime.datetime (có thuộc tính date)
                    if hasattr(val, "date"):
                        try:
                            return val.date() == dt_filter
                        except Exception:
                            pass
                            
                    # Nếu là datetime.date
                    if isinstance(val, datetime.date):
                        return val == dt_filter
                        
                    # Fallback so sánh chuỗi
                    try:
                        val_str = str(val).split()[0].replace('/', '-').strip()
                        return val_str == ngay_ra_vien
                    except Exception:
                        return False
                    
                df = df[df["Ngày ra viện"].apply(match_date)]
            except Exception:
                pass
                
        # Sắp xếp và giới hạn tối đa 5000 bản ghi để trình duyệt chạy mượt mà
        df["Ngày ra viện"] = pd.to_datetime(df["Ngày ra viện"], errors="coerce")
        df = df.sort_values(by="Ngày ra viện", ascending=True)
        
        def safe_str(val) -> str:
            if val is None or pd.isna(val):
                return ""
            return str(val).encode('utf-8', errors='replace').decode('utf-8')

        records = []
        for _, r in df.iterrows():
            val = r.get("Ngày ra viện")
            dt_str = ""
            if pd.notna(val):
                try:
                    dt_str = val.strftime("%Y-%m-%d")
                except Exception:
                    dt_str = str(val).split()[0]
                    
            records.append({
                "loai_ca": safe_str(r.get("Loại ca", "Ngoại trú")),
                "ma_lk": safe_str(r.get("MA_LK", "")),
                "ho_ten": safe_str(r.get("Họ tên", "")),
                "ma_the": safe_str(r.get("Mã thẻ", "")),
                "ten_khoa": safe_str(r.get("Tên khoa", "")),
                "ma_y_te": safe_str(r.get("Mã y tế", "")),
                "ngay_ra_vien": safe_str(dt_str)
            })
        return records
    except Exception as e:
        error_msg = str(e).encode('utf-8', errors='replace').decode('utf-8')
        raise HTTPException(status_code=500, detail=error_msg)


@app.get("/api/records/admin/loi")
def get_admin_loi_records(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Lấy danh sách các ca LỖI chưa xử lý theo đợt đối soát để IT theo dõi, sửa lỗi"""
    query = db.query(Record).filter(
        Record.type_group == "LOI",
        Record.status != "RESOLVED"
    )
    
    fd = normalize_date_to_iso(from_date)
    if fd:
        query = query.filter(Record.ngay_ra_vien >= fd)
            
    td = normalize_date_to_iso(to_date)
    if td:
        query = query.filter(Record.ngay_ra_vien <= td)
        
    records = query.order_by(Record.status.asc(), Record.ngay_ra_vien.asc()).all()
    
    # Làm giàu dữ liệu hướng dẫn sửa lỗi từ danh mục (Tối ưu từ điển băm O(1))
    from models import ErrorDefinition
    import re
    defs = db.query(ErrorDefinition).all()
    defs_by_code = {}
    for d in defs:
        d_clean = re.sub(r'[^A-Z0-9]', '', str(d.error_code or "").upper())
        if d_clean:
            if d_clean not in defs_by_code:
                defs_by_code[d_clean] = []
            defs_by_code[d_clean].append(d)
    
    result = []
    for r in records:
        item = {
            "id": r.id,
            "ma_lk": r.ma_lk,
            "ho_ten": r.ho_ten,
            "ma_the": r.ma_the,
            "ten_khoa": r.ten_khoa,
            "ma_y_te": r.ma_y_te,
            "ngay_ra_vien": r.ngay_ra_vien,
            "ngay_ra": r.ngay_ra,
            "maloi": r.maloi,
            "motaloi": r.motaloi,
            "status": r.status,
            "note": r.note or "",
            "tong_tien": float(r.tong_tien or 0.0),
            "tien_bhyt": float(r.tien_bhyt or 0.0),
            "loai_ca": resolve_loai_ca(r),
            "root_cause": "Chưa rõ nguyên nhân (Hệ thống tự động quét)",
            "resolution": "Chờ phòng IT bổ sung hướng dẫn chi tiết",
            "requires_his_reset": False
        }
        item.update(_record_detail_fields(r))

        matched_d = _match_error_definition(r, defs_by_code)
        if matched_d:
            item["root_cause"] = matched_d.root_cause
            item["resolution"] = matched_d.resolution
            item["requires_his_reset"] = matched_d.requires_his_reset
            item["maloi"] = matched_d.error_code
        result.append(item)
    return result


@app.post("/api/records/admin/loi/enrich-ma-may")
async def enrich_admin_loi_ma_may(
    payload: Optional[dict] = None,
    user: User = Depends(require_admin),
):
    """Tra cứu lại/bổ sung thông tin dịch vụ, người thực hiện, khoa thực hiện từ XML3_CV130 cho các lỗi Mã máy."""
    body = payload or {}
    from_date = body.get("from_date")
    to_date = body.get("to_date")
    force_refresh = bool(body.get("force_refresh", True))

    def _run_enrich_sync():
        local_db = SessionLocal()
        try:
            query = local_db.query(Record).filter(
                Record.type_group == "LOI",
                Record.status != "RESOLVED",
            )
            fd = normalize_date_to_iso(from_date)
            if fd:
                query = query.filter(Record.ngay_ra_vien >= fd)
            td = normalize_date_to_iso(to_date)
            if td:
                query = query.filter(Record.ngay_ra_vien <= td)
            target_recs = query.all()
            cfg_dict = _build_his_cfg_dict(local_db)
            if not cfg_dict or not cfg_dict.get("server") or not cfg_dict.get("database"):
                raise ValueError("Chưa cấu hình kết nối SQL Server HIS (eHospital_ThienHanh).")
            return ma_may_lookup_service.enrich_ma_may_records(
                local_db,
                cfg_dict,
                records=target_recs,
                force_refresh=force_refresh,
            )
        finally:
            local_db.close()

    try:
        res = await asyncio.to_thread(_run_enrich_sync)
        return {
            "status": "success",
            "target_count": res.get("target_count", 0),
            "enriched_count": res.get("enriched_count", 0),
            "lookup_rows": res.get("lookup_rows", 0),
            "message": f"Đã tra cứu xong {res.get('enriched_count', 0)}/{res.get('target_count', 0)} dòng lỗi Mã máy (SQL trả về {res.get('lookup_rows', 0)} dòng).",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi tra cứu Mã máy SQL: {str(e)}")


@app.post("/api/records/admin/loi/reset-sql")
def generate_loi_reset_sql(
    payload: Optional[dict] = None,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    Sinh script SQL reset cờ xuất XML chỉ đọc cho các ca LỖI được chọn trên Tab 3.
    Tuyệt đối không làm thay đổi trạng thái Record, RecordLog, ErrorHistoryArchive hay dữ liệu HIS.
    """
    body = payload or {}
    raw_items = body.get("items") or []
    raw_ma_lks = body.get("ma_lks") or []

    unique_keys = []
    loai_by_key = {}

    def _register_entry(raw_lk, raw_loai=None):
        lk = his_service.chuan_hoa_ma_lk(raw_lk).upper()
        if not lk:
            return
        if lk not in loai_by_key:
            unique_keys.append(lk)
            loai_by_key[lk] = None
        loai_str = str(raw_loai or "").strip()
        if loai_str in ("Ngoại trú", "Nội trú") and not loai_by_key[lk]:
            loai_by_key[lk] = loai_str

    for entry in raw_items:
        if isinstance(entry, dict):
            _register_entry(entry.get("ma_lk"), entry.get("loai_ca"))
        else:
            _register_entry(entry, None)

    for raw_lk in raw_ma_lks:
        _register_entry(raw_lk, None)

    if not unique_keys:
        raise HTTPException(status_code=400, detail="Vui lòng chọn ít nhất 1 ca lỗi để sinh script reset.")

    missing_keys = [k for k in unique_keys if not loai_by_key.get(k)]
    if missing_keys:
        query_keys = set(missing_keys)
        for k in missing_keys:
            if "/CC" in k:
                query_keys.add(k.replace("/CC", "_CC"))
        db_recs = db.query(Record).filter(Record.ma_lk.in_(list(query_keys))).all()
        for rec in db_recs:
            rec_lk = his_service.chuan_hoa_ma_lk(rec.ma_lk).upper()
            if rec_lk in loai_by_key and not loai_by_key[rec_lk]:
                loai_by_key[rec_lk] = resolve_loai_ca(rec)

    ngoai_tru_keys = []
    noi_tru_keys = []
    for lk in unique_keys:
        resolved_loai = loai_by_key.get(lk) or ("Ngoại trú" if lk.startswith("TN.") else "Nội trú")
        if resolved_loai == "Ngoại trú":
            ngoai_tru_keys.append(lk)
        else:
            noi_tru_keys.append(lk)

    sql_command = his_service.build_combined_reset_sql(ngoai_tru_keys, noi_tru_keys)
    return {
        "success": True,
        "total_cases": len(ngoai_tru_keys) + len(noi_tru_keys),
        "ngoai_tru_count": len(ngoai_tru_keys),
        "noi_tru_count": len(noi_tru_keys),
        "sql_command": sql_command,
    }


@app.get("/api/records/admin/fail")
def get_admin_fail_records(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Lấy danh sách các ca FAIL (sắp xếp ngày ra viện xa nhất đến mới nhất) để IT sửa tay"""
    query = db.query(Record).filter(
        Record.type_group == "FAIL",
        Record.status != "RESOLVED"
    )
    
    fd = normalize_date_to_iso(from_date)
    if fd:
        query = query.filter(Record.ngay_ra_vien >= fd)
            
    td = normalize_date_to_iso(to_date)
    if td:
        query = query.filter(Record.ngay_ra_vien <= td)

    records = query.order_by(Record.ngay_ra_vien.asc()).all()
    
    for r in records:
        r.root_cause = ""
        r.resolution = ""
        r.requires_his_reset = False
    return records


@app.post("/api/records/{record_id}/admin-resolve")
def resolve_fail_record(
    record_id: int,
    data: dict,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """IT ghi chú và chủ động đánh dấu xử lý hoàn tất cho ca FAIL hoặc LỖI"""
    record = db.query(Record).filter(Record.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Hồ sơ không tồn tại.")

    note = data.get("note", "").strip()
    action = data.get("action", "resolve").strip()

    record.note = note
    if action == "edit":
        log_msg = f"IT cập nhật ghi chú. Nội dung: {note}"
        log_action = "EDIT_NOTE"
    else:
        record.status = "RESOLVED"
        record.his_unlock_status = "ADMIN_RESOLVED"
        log_msg = f"IT xác nhận xử lý thành công. Ghi chú: {note}"
        log_action = "CHANGE_STATUS"

    # Ghi log
    log = RecordLog(
        record_id=record.id,
        username=user.username,
        action=log_action,
        note=log_msg
    )
    db.add(log)
    db.commit()
    return {"status": "success"}


@app.get("/api/records/{ma_lk}/history")
def get_record_history(
    ma_lk: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Lấy toàn bộ lịch sử đối soát và xử lý lỗi theo mã liên kết ma_lk"""
    clean_lk = his_service.chuan_hoa_ma_lk(ma_lk).upper()
    records = db.query(Record).filter(func.upper(Record.ma_lk) == clean_lk).all()
    if not records:
        return {"ma_lk": clean_lk, "history": []}

    rec_ids = [r.id for r in records]
    logs = db.query(RecordLog).filter(RecordLog.record_id.in_(rec_ids)).order_by(RecordLog.created_at.desc()).all()

    history = []
    for log in logs:
        rec = next((r for r in records if r.id == log.record_id), None)
        history.append({
            "id": log.id,
            "record_id": log.record_id,
            "username": log.username,
            "action": log.action,
            "note": log.note,
            "created_at": log.created_at.strftime("%d/%m/%Y %H:%M:%S") if log.created_at else "",
            "maloi": rec.maloi if rec else "",
            "motaloi": rec.motaloi if rec else "",
            "type_group": rec.type_group if rec else "",
            "ngay_doi_soat": rec.ngay_doi_soat.strftime("%d/%m/%Y") if (rec and rec.ngay_doi_soat) else ""
        })
    return {"ma_lk": clean_lk, "history": history}


@app.post("/api/records/admin/fail/reset")
def run_bulk_fail_reset(
    loai: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """IT sinh SQL reset hàng loạt cho ca FAIL và chuyển sang trạng thái chờ gửi lại."""
    query = db.query(Record).filter(
        Record.type_group == "FAIL",
        Record.status.in_(["PENDING", "WAITING_RESEND"])
    )
    
    fd = normalize_date_to_iso(from_date)
    if fd:
        query = query.filter(Record.ngay_ra_vien >= fd)
            
    td = normalize_date_to_iso(to_date)
    if td:
        query = query.filter(Record.ngay_ra_vien <= td)

    all_fail_records = query.all()
    records = [r for r in all_fail_records if resolve_loai_ca(r) == loai]

    if not records:
        return {"success": True, "rowcount": 0, "message": "Không có ca FAIL nào đang chờ reset."}

    try:
        keys = [r.ma_lk for r in records]
        # Sinh câu lệnh SQL Reset hàng loạt
        sql_command = his_service.build_reset_sql(keys, loai)

        # Không đánh dấu RESOLVED ngay khi sinh SQL.
        # Các ca này chỉ hoàn tất khi lần đối soát sau thấy xuất hiện trong listbh.
        for r in records:
            r.status = "WAITING_RESEND"
            log = RecordLog(
                record_id=r.id,
                username=user.username,
                action="CHANGE_STATUS",
                note=f"IT lấy câu lệnh SQL reset hàng loạt ({loai}). Chờ hệ thống gửi XML bên ngoài gửi lại."
            )
            db.add(log)
            
        db.commit()
        return {"success": True, "rowcount": len(records), "sql_command": sql_command}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi xử lý hàng loạt: {str(e)}")


@app.post("/api/records/admin/fail/resolve-month")
def resolve_fail_by_month(
    data: dict,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """IT chốt sổ / đóng toàn bộ các ca FAIL tồn đọng thuộc một tháng cũ cụ thể (định dạng YYYY-MM)."""
    month_str = str(data.get("month", "") or "").strip()
    note = str(data.get("note", "") or "").strip() or f"IT chốt sổ đóng ca FAIL tồn đọng tháng {month_str}"
    try:
        year, mon = map(int, month_str.split("-"))
        month_start = datetime.date(year, mon, 1)
        month_end = datetime.date(year + 1, 1, 1) if mon == 12 else datetime.date(year, mon + 1, 1)
    except Exception:
        raise HTTPException(status_code=400, detail="Định dạng tháng không hợp lệ (cần YYYY-MM).")

    records = db.query(Record).filter(
        Record.type_group == "FAIL",
        Record.status != "RESOLVED",
        Record.ngay_ra_vien >= month_start,
        Record.ngay_ra_vien < month_end
    ).all()

    if not records:
        return {"status": "success", "resolved_count": 0, "message": f"Không có ca FAIL tồn đọng nào trong tháng {mon:02d}/{year}."}

    for r in records:
        r.status = "RESOLVED"
        r.his_unlock_status = "CLOSED_MONTH"
        r.note = f"{r.note} | {note}".strip(" | ") if r.note else note
        db.add(RecordLog(
            record_id=r.id,
            username=user.username,
            action="CHANGE_STATUS",
            note=note
        ))
    cfg = db.query(AppConfig).first()
    if cfg:
        db.flush()
        cfg.last_resolved = db.query(Record).filter(Record.status == "RESOLVED").count()
    db.commit()
    return {
        "status": "success",
        "resolved_count": len(records),
        "message": f"Đã chốt sổ đóng {len(records)} ca FAIL của tháng {mon:02d}/{year}."
    }


@app.get("/api/records/admin/fail/closed-months")
def get_closed_fail_months(
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Lấy danh sách các tháng đã chốt sổ đóng ca FAIL để cho phép IT mở lại kiểm tra."""
    rows = db.query(Record.ngay_ra_vien, Record.his_unlock_status, Record.note).filter(
        Record.type_group == "FAIL",
        Record.status == "RESOLVED",
        Record.ngay_ra_vien.isnot(None)
    ).all()

    counts = {}
    for ngay_rv, unlock_st, note in rows:
        if unlock_st == "ADMIN_RESOLVED":
            continue
        if unlock_st == "CLOSED_MONTH" or "chốt sổ" in str(note or "").lower():
            ym = ngay_rv.strftime("%Y-%m")
            counts[ym] = counts.get(ym, 0) + 1

    return {
        "closed_months": [
            {"month": ym, "count": cnt}
            for ym, cnt in sorted(counts.items(), reverse=True)
        ]
    }


def _reopen_fail_month_logic(
    db: Session,
    month_str: str,
    username: str,
    upload_dir: str = UPLOAD_DIR
) -> dict:
    """Xử lý mở lại sổ các ca FAIL đã chốt của một tháng cũ và đối chiếu lại với kho listbh."""
    month_str = str(month_str or "").strip()
    try:
        year, mon = map(int, month_str.split("-"))
        datetime.date(year, mon, 1)
    except Exception:
        raise HTTPException(status_code=400, detail="Định dạng tháng không hợp lệ (cần YYYY-MM).")

    df_listbh = excel_service.load_combined_listbh_for_range(upload_dir)
    res = compare_service.reopen_closed_month_with_listbh(
        db=db,
        year=year,
        mon=mon,
        df_listbh=df_listbh,
        username=username
    )
    reopened_count = res["reopened_count"]
    kept_resolved_count = res["kept_resolved_count"]

    cfg = db.query(AppConfig).first()
    if cfg:
        cfg.last_resolved = db.query(Record).filter(Record.status == "RESOLVED").count()
        db.commit()

    if reopened_count == 0 and kept_resolved_count == 0:
        return {
            "status": "success",
            "reopened_count": 0,
            "kept_resolved_count": 0,
            "message": f"Không có ca FAIL đã chốt sổ nào cần mở lại trong tháng {mon:02d}/{year}."
        }

    return {
        "status": "success",
        "reopened_count": reopened_count,
        "kept_resolved_count": kept_resolved_count,
        "message": (
            f"Đã mở lại sổ tháng {mon:02d}/{year}: khôi phục {reopened_count} ca FAIL chưa gửi "
            f"(giữ nguyên RESOLVED {kept_resolved_count} ca đã có trong listbh)."
        )
    }


@app.post("/api/records/admin/fail/reopen-month")
def reopen_fail_by_month(
    data: dict,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Mở lại sổ các ca FAIL đã chốt của một tháng cũ và đối chiếu lại ngay với kho listbh hiện có."""
    return _reopen_fail_month_logic(
        db=db,
        month_str=data.get("month", ""),
        username=user.username,
        upload_dir=UPLOAD_DIR
    )


@app.get("/api/records/kpi")
def get_global_kpis(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Lấy số liệu KPI tổng quan cho Dashboard (Lọc theo tháng đối soát gần nhất)"""
    cfg = db.query(AppConfig).first()
    tong_sql = 0
    tong_bh = 0
    da_gui = 0
    
    # Xác định mốc ngày gần nhất để lọc theo tháng
    last_record = db.query(Record.ngay_ra_vien, Record.ngay_doi_soat, Record.ngay_ra).order_by(Record.id.desc()).first()
    if last_record:
        ref_date = last_record[0] or last_record[1] or last_record[2] or datetime.date.today()
    else:
        ref_date = datetime.date.today()

    year = ref_date.year
    month = ref_date.month

    month_start = datetime.date(year, month, 1)
    if month == 12:
        month_end = datetime.date(year + 1, 1, 1)
    else:
        month_end = datetime.date(year, month + 1, 1)

    if cfg and getattr(cfg, "last_sync_date", None):
        tong_sql = getattr(cfg, "last_tong_sql", 0) or 0
        tong_bh = getattr(cfg, "last_tong_bh", 0) or 0
        da_gui = getattr(cfg, "last_da_gui", 0) or 0
    else:
        if last_record:
            # Lấy target_date là ngay_doi_soat của bản ghi gần nhất
            target_date = last_record[1] or datetime.date.today()
            base_query = db.query(Record).filter(Record.ngay_doi_soat == target_date)
            tong_sql = base_query.count()
            da_gui = base_query.filter(Record.status == "RESOLVED", Record.type_group != "LOI").count()

    from sqlalchemy import func
    date_field = func.coalesce(Record.ngay_ra_vien, Record.ngay_doi_soat, Record.ngay_ra)

    # Lọc số liệu động loi, fail, resolved thuộc khoảng ngày của tháng mục tiêu
    loi = db.query(Record.ma_lk).filter(
        Record.type_group == "LOI", 
        Record.status != "RESOLVED",
        date_field >= month_start,
        date_field < month_end
    ).distinct().count()

    fail = db.query(Record).filter(
        Record.type_group == "FAIL", 
        Record.status != "RESOLVED",
        date_field >= month_start,
        date_field < month_end
    ).count()

    resolved = db.query(Record).filter(
        Record.status == "RESOLVED",
        date_field >= month_start,
        date_field < month_end
    ).count()

    return {
        "tong_sql": tong_sql,
        "tong_bh": tong_bh,
        "da_gui": da_gui,
        "loi": loi,
        "fail": fail,
        "resolved": resolved
    }


# ==========================================
# API: REPORTS & EXPORTS
# ==========================================

@app.get("/api/reports/departments")
def get_department_breakdown(
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Thống kê chi tiết số lỗi theo từng khoa lâm sàng (Tối ưu hóa tốc độ tải)"""
    last_record = db.query(Record.ngay_doi_soat).order_by(Record.ngay_doi_soat.desc()).first()
    if not last_record:
        return []
        
    # Query chỉ lấy 2 cột ten_khoa và status để bypass ORM object instantiation overhead
    err_records = db.query(Record.ten_khoa, Record.status).filter(
        Record.type_group == "LOI",
        Record.status != "RESOLVED"
    ).all()
    
    # Tổng hợp bằng Python dict
    dept_map = {}
    for r_ten_khoa, r_status in err_records:
        dept = r_ten_khoa or "Chưa phân khoa"
        if dept not in dept_map:
            dept_map[dept] = {"ten_khoa": dept, "pending": 0, "waiting": 0, "total": 0}
        
        dept_map[dept]["total"] += 1
        if r_status == "PENDING":
            dept_map[dept]["pending"] += 1
        elif r_status in {"WAITING_REVIEW", "WAITING_RESEND"}:
            dept_map[dept]["waiting"] += 1
            
    return list(dept_map.values())


@app.get("/api/export/sql_list")
def export_sql_list(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    loai_ca: Optional[str] = None,
    ngay_ra_vien: Optional[str] = None,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Xuất file Excel chứa toàn bộ danh sách nạp từ HIS CSDL (dùng Cache theo khoảng ngày và bộ lọc)"""
    cfg = db.query(AppConfig).first()
    if not cfg:
        raise HTTPException(status_code=400, detail="Chưa cấu hình kết nối SQL Server HIS.")
        
    try:
        # 1. Xác định khoảng ngày đối soát
        clean_from = ""
        clean_to = ""
        if from_date and to_date:
            clean_from = from_date.replace('-', '').replace('/', '')
            clean_to = to_date.replace('-', '').replace('/', '')
        else:
            last_record = db.query(Record.ngay_doi_soat).order_by(Record.ngay_doi_soat.desc()).first()
            if last_record and last_record[0]:
                d_str = last_record[0].strftime("%Y%m%d")
                clean_from = d_str
                clean_to = d_str
            else:
                today_str = datetime.date.today().strftime("%Y%m%d")
                clean_from = today_str
                clean_to = today_str

        password_plain = decrypt_password(cfg.password) if cfg.password else ""
        cfg_dict = {
            "driver": cfg.driver,
            "server": cfg.server,
            "database": cfg.database,
            "auth": cfg.auth,
            "user": cfg.user,
            "password": password_plain,
            "sp_op": cfg.sp_op,
            "sp_ip": cfg.sp_ip
        }
        
        # 2. Đọc từ cache qua fetch_his_data
        df = his_service.fetch_his_data(cfg_dict, clean_from, clean_to)
        if df.empty:
            raise HTTPException(status_code=400, detail="Không có dữ liệu SQL HIS nào trong khoảng ngày đã chọn.")

        # 3. Áp dụng bộ lọc
        if loai_ca and loai_ca != "All":
            df = df[df["Loại ca"] == loai_ca]

        if ngay_ra_vien:
            try:
                dt_filter = datetime.datetime.strptime(ngay_ra_vien, "%Y-%m-%d").date()
                def match_date(val):
                    if pd.isna(val) or val is None:
                        return False
                    if hasattr(val, "date"):
                        try:
                            return val.date() == dt_filter
                        except Exception:
                            pass
                    if isinstance(val, datetime.date):
                        return val == dt_filter
                    try:
                        val_str = str(val).split()[0].replace('/', '-').strip()
                        return val_str == ngay_ra_vien
                    except Exception:
                        return False
                df = df[df["Ngày ra viện"].apply(match_date)]
            except Exception:
                pass

        if df.empty:
            raise HTTPException(status_code=400, detail="Không tìm thấy bản ghi SQL HIS nào khớp với bộ lọc xuất Excel.")

        # 4. Chuẩn hóa dữ liệu xuất
        def safe_str(val) -> str:
            if val is None or pd.isna(val):
                return ""
            return str(val).encode('utf-8', errors='replace').decode('utf-8')

        export_rows = []
        for _, r in df.iterrows():
            val_d = r.get("Ngày ra viện")
            d_fmt = ""
            if pd.notna(val_d):
                try:
                    if hasattr(val_d, "strftime"):
                        d_fmt = val_d.strftime("%d/%m/%Y")
                    else:
                        d_fmt = str(val_d).split()[0]
                except Exception:
                    d_fmt = str(val_d)

            export_rows.append({
                "Loại ca": safe_str(r.get("Loại ca", "Ngoại trú")),
                "MA_LK": safe_str(r.get("MA_LK", "")),
                "Họ tên": safe_str(r.get("Họ tên", "")),
                "Mã thẻ BHYT": safe_str(r.get("Mã thẻ", "")),
                "Tên khoa": safe_str(r.get("Tên khoa", "")),
                "Mã y tế / Số phiếu": safe_str(r.get("Mã y tế", "")),
                "Ngày ra viện": d_fmt
            })

        df_export = pd.DataFrame(export_rows)
        filename = f"DU_LIEU_SQL_HIS_{clean_from}_{clean_to}.xlsx"
        out_path = os.path.join(UPLOAD_DIR, filename)
        excel_service._write_df_preserving_text_excel(df_export, out_path)
        return FileResponse(out_path, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename=filename)
    except HTTPException:
        raise
    except Exception as e:
        error_msg = str(e).encode('utf-8', errors='replace').decode('utf-8')
        raise HTTPException(status_code=500, detail=f"Lỗi xuất Excel SQL HIS: {error_msg}")


@app.get("/api/export/fail")
def export_fail_list(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    include_resolved: bool = False,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Xuất file Excel danh sách các ca bị FAIL kèm ghi chú và trạng thái"""
    query = db.query(Record).filter(
        Record.type_group == "FAIL"
    )
    if not include_resolved:
        query = query.filter(Record.status != "RESOLVED")
    
    if from_date or to_date:
        fd = normalize_date_to_iso(from_date)
        if fd:
            query = query.filter(Record.ngay_ra_vien >= fd)
        td = normalize_date_to_iso(to_date)
        if td:
            query = query.filter(Record.ngay_ra_vien <= td)

    records = query.order_by(Record.ngay_ra_vien.asc()).all()
    
    data = []
    for r in records:
        data.append({
            "Loại ca": resolve_loai_ca(r),
            "MA_LK": r.ma_lk,
            "Họ tên": r.ho_ten,
            "Mã thẻ": r.ma_the,
            "Tên khoa": r.ten_khoa,
            "Mã y tế": r.ma_y_te,
            "Ngày ra viện": r.ngay_ra_vien,
            "Tổng tiền": float(r.tong_tien or 0.0),
            "Tiền BHYT": float(r.tien_bhyt or 0.0),
            "Ghi chú IT": r.note or ""
        })
        
    df = pd.DataFrame(data)
    date_suffix = ""
    # Trích xuất suffix ngày bắt đầu - ngày kết thúc
    fd_parsed = None
    td_parsed = None
    if from_date:
        fd_iso = normalize_date_to_iso(from_date)
        if fd_iso:
            try:
                fd_parsed = datetime.datetime.strptime(fd_iso, "%Y-%m-%d").date()
            except ValueError:
                pass
    if to_date:
        td_iso = normalize_date_to_iso(to_date)
        if td_iso:
            try:
                td_parsed = datetime.datetime.strptime(td_iso, "%Y-%m-%d").date()
            except ValueError:
                pass
                
    if fd_parsed and td_parsed:
        date_suffix = f"_{fd_parsed.strftime('%d%m')}_{td_parsed.strftime('%d%m')}"
    elif records:
        dates = [r.ngay_ra_vien for r in records if r.ngay_ra_vien]
        if dates:
            min_d = min(dates)
            max_d = max(dates)
            date_suffix = f"_{min_d.strftime('%d%m')}_{max_d.strftime('%d%m')}"

    filename = f"DANH_SACH_FAIL{date_suffix}.xlsx"
    out_path = os.path.join(UPLOAD_DIR, f"DANH_SACH_FAIL{date_suffix}_export.xlsx")
    excel_service._write_df_preserving_text_excel(df, out_path)
    return FileResponse(out_path, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename=filename)


@app.get("/api/export/loi")
def export_loi_list(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Xuất file Excel danh sách các ca bị LỖI chuẩn hóa 4 sheet (Lỗi chung, Vi tính, Lỗi thầu thuốc, Tra cứu)"""
    compare_service.deduplicate_database_records(db)
    query = db.query(Record).filter(
        Record.type_group == "LOI",
        Record.status != "RESOLVED"
    )
    
    if from_date or to_date:
        fd = normalize_date_to_iso(from_date)
        if fd:
            query = query.filter(Record.ngay_ra_vien >= fd)
        td = normalize_date_to_iso(to_date)
        if td:
            query = query.filter(Record.ngay_ra_vien <= td)
            
    records = query.order_by(Record.ngay_ra_vien.asc()).all()

    # Tự động tra cứu bổ sung cho các ca lỗi Mã máy chưa có thông tin chi tiết (best-effort)
    _enrich_ma_may_safe(db, records=records, force_refresh=False)

    date_suffix = ""
    fd_parsed = None
    td_parsed = None
    if from_date:
        fd_iso = normalize_date_to_iso(from_date)
        if fd_iso:
            try:
                fd_parsed = datetime.datetime.strptime(fd_iso, "%Y-%m-%d").date()
            except ValueError:
                pass
    if to_date:
        td_iso = normalize_date_to_iso(to_date)
        if td_iso:
            try:
                td_parsed = datetime.datetime.strptime(td_iso, "%Y-%m-%d").date()
            except ValueError:
                pass
                
    if fd_parsed and td_parsed:
        date_suffix = f"_{fd_parsed.strftime('%d%m')}_{td_parsed.strftime('%d%m')}"
    elif records:
        dates = [r.ngay_ra_vien for r in records if r.ngay_ra_vien]
        if dates:
            min_d = min(dates)
            max_d = max(dates)
            date_suffix = f"_{min_d.strftime('%d%m')}_{max_d.strftime('%d%m')}"

    filename = f"DANH_SACH_KEM_LOI{date_suffix}.xlsx"
    out_path = os.path.join(UPLOAD_DIR, f"DANH_SACH_KEM_LOI{date_suffix}_export.xlsx")
    ma_may_lookup_service.write_loi_4sheet_excel(records, out_path, resolve_loai_ca_fn=resolve_loai_ca)

    return FileResponse(out_path, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename=filename)


@app.get("/api/export/monthly_summary")
def export_monthly_summary(
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Xuất file Excel báo cáo tổng hợp số lượng ca XML và lỗi theo tháng (Tách sheet và top 10 lỗi)"""
    # 1. Đọc danh sách listbh kết hợp từ các tháng đã lưu trữ
    try:
        df_listbh = excel_service.load_combined_listbh_for_range(UPLOAD_DIR)
        if not df_listbh.empty:
            df_listbh["month"] = pd.to_datetime(df_listbh["_ngay"], errors="coerce").dt.strftime("%Y-%m")
            df_listbh = df_listbh.dropna(subset=["month"])
        else:
            df_listbh = pd.DataFrame(columns=["MA_LK", "_ngay", "month"])
    except Exception:
        df_listbh = pd.DataFrame(columns=["MA_LK", "_ngay", "month"])

    # 2. Truy vấn danh sách records tối ưu hóa để bypass ORM overhead
    records = db.query(
        Record.ma_lk,
        Record.type_group,
        Record.status,
        Record.ngay_ra_vien,
        Record.ngay_doi_soat,
        Record.ngay_ra,
        Record.maloi,
        Record.motaloi,
        Record.tong_tien,
        Record.tien_bhyt
    ).all()

    rec_data = []
    for r in records:
        date_val = r[3] or r[4] or r[5] # ngay_ra_vien, ngay_doi_soat, ngay_ra
        month_str = date_val.strftime("%Y-%m") if date_val else "Không rõ"
        rec_data.append({
            "ma_lk": r[0],
            "type_group": r[1],
            "status": r[2],
            "maloi": r[6] or "",
            "motaloi": r[7] or "",
            "tong_tien": float(r[8] or 0.0),
            "tien_bhyt": float(r[9] or 0.0),
            "month": month_str
        })
    df_rec = pd.DataFrame(rec_data)
    if df_rec.empty:
        df_rec = pd.DataFrame(columns=["ma_lk", "type_group", "status", "maloi", "motaloi", "tong_tien", "tien_bhyt", "month"])

    # 3. Lấy tất cả các tháng khả dụng
    all_months = set()
    if not df_listbh.empty:
        all_months.update(df_listbh["month"].unique())
    if not df_rec.empty:
        all_months.update(df_rec["month"].unique())
    all_months.discard("Không rõ")

    sorted_months = sorted(list(all_months), reverse=True)
    if not sorted_months:
        sorted_months = [datetime.date.today().strftime("%Y-%m")]

    filename = "BAO_CAO_TONG_HOP_THANG.xlsx"
    out_path = os.path.join(UPLOAD_DIR, filename)

    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        for m in sorted_months:
            parts = m.split("-")
            sheet_name = f"Tháng {parts[1]}-{parts[0]}" if len(parts) == 2 else f"Tháng {m}"

            # A. Tính toán số liệu tổng hợp của tháng
            sent_lks = set(df_listbh[df_listbh["month"] == m]["MA_LK"].unique()) if not df_listbh.empty else set()
            df_rec_m = df_rec[df_rec["month"] == m] if not df_rec.empty else pd.DataFrame()
            rec_lks = set(df_rec_m["ma_lk"].unique()) if not df_rec_m.empty else set()

            # Map ma_lk -> (tong_tien, tien_bhyt) từ các records duy nhất
            lk_money_map = {}
            if not df_rec_m.empty:
                for _, row in df_rec_m.iterrows():
                    lk = row["ma_lk"]
                    tt = float(row.get("tong_tien", 0.0) or 0.0)
                    tb = float(row.get("tien_bhyt", 0.0) or 0.0)
                    if lk not in lk_money_map:
                        lk_money_map[lk] = {"tong_tien": tt, "tien_bhyt": tb}
                    else:
                        if tt > lk_money_map[lk]["tong_tien"]:
                            lk_money_map[lk]["tong_tien"] = tt
                        if tb > lk_money_map[lk]["tien_bhyt"]:
                            lk_money_map[lk]["tien_bhyt"] = tb

            all_cases_lks = sent_lks | rec_lks
            total_cases_val = len(all_cases_lks)
            total_amount_val = sum(lk_money_map.get(lk, {}).get("tong_tien", 0.0) for lk in all_cases_lks)
            total_bhyt_val = sum(lk_money_map.get(lk, {}).get("tien_bhyt", 0.0) for lk in all_cases_lks)

            sent_cases_val = len(sent_lks)
            sent_amount_val = sum(lk_money_map.get(lk, {}).get("tong_tien", 0.0) for lk in sent_lks)
            sent_bhyt_val = sum(lk_money_map.get(lk, {}).get("tien_bhyt", 0.0) for lk in sent_lks)

            err_cases_val = 0
            err_amount_val = 0.0
            err_bhyt_val = 0.0
            err_resolved_val = 0
            err_resolved_amount_val = 0.0
            err_resolved_bhyt_val = 0.0
            total_errors_val = 0
            errors_resolved_val = 0
            fail_cases_val = 0
            fail_amount_val = 0.0
            fail_bhyt_val = 0.0
            fail_resolved_val = 0
            fail_resolved_amount_val = 0.0
            fail_resolved_bhyt_val = 0.0

            if not df_rec_m.empty:
                df_loi_m = df_rec_m[df_rec_m["type_group"] == "LOI"]
                loi_lks = set(df_loi_m["ma_lk"].unique())
                err_cases_val = len(loi_lks)
                err_amount_val = sum(lk_money_map.get(lk, {}).get("tong_tien", 0.0) for lk in loi_lks)
                err_bhyt_val = sum(lk_money_map.get(lk, {}).get("tien_bhyt", 0.0) for lk in loi_lks)

                loi_res_lks = set(df_loi_m[df_loi_m["status"] == "RESOLVED"]["ma_lk"].unique())
                err_resolved_val = len(loi_res_lks)
                err_resolved_amount_val = sum(lk_money_map.get(lk, {}).get("tong_tien", 0.0) for lk in loi_res_lks)
                err_resolved_bhyt_val = sum(lk_money_map.get(lk, {}).get("tien_bhyt", 0.0) for lk in loi_res_lks)

                total_errors_val = len(df_loi_m)
                errors_resolved_val = len(df_loi_m[df_loi_m["status"] == "RESOLVED"])

                # Chỉ tính các ca FAIL thực sự (loại trừ các ca thực chất là LOI)
                df_fail_m = df_rec_m[(df_rec_m["type_group"] == "FAIL") & (~df_rec_m["ma_lk"].isin(loi_lks))]
                fail_lks = set(df_fail_m["ma_lk"].unique())
                fail_cases_val = len(fail_lks)
                fail_amount_val = sum(lk_money_map.get(lk, {}).get("tong_tien", 0.0) for lk in fail_lks)
                fail_bhyt_val = sum(lk_money_map.get(lk, {}).get("tien_bhyt", 0.0) for lk in fail_lks)

                fail_res_lks = set(df_fail_m[df_fail_m["status"] == "RESOLVED"]["ma_lk"].unique()) | (fail_lks & sent_lks)
                fail_resolved_val = len(fail_res_lks)
                fail_resolved_amount_val = sum(lk_money_map.get(lk, {}).get("tong_tien", 0.0) for lk in fail_res_lks)
                fail_resolved_bhyt_val = sum(lk_money_map.get(lk, {}).get("tien_bhyt", 0.0) for lk in fail_res_lks)

            summary_data = {
                "Chỉ số đối soát": [
                    "Tổng số ca cần gửi",
                    "Số ca đã gửi",
                    "Số ca lỗi",
                    "Số ca lỗi đã từng xử lý",
                    "Tổng số lỗi phát sinh",
                    "Số lỗi đã xử lý",
                    "Số ca fail",
                    "Số ca fail đã xử lý"
                ],
                "Số lượng": [
                    total_cases_val,
                    sent_cases_val,
                    err_cases_val,
                    err_resolved_val,
                    total_errors_val,
                    errors_resolved_val,
                    fail_cases_val,
                    fail_resolved_val
                ],
                "Tổng chi phí (VNĐ)": [
                    total_amount_val,
                    sent_amount_val,
                    err_amount_val,
                    err_resolved_amount_val,
                    0,
                    0,
                    fail_amount_val,
                    fail_resolved_amount_val
                ],
                "Tiền BHYT chi trả (VNĐ)": [
                    total_bhyt_val,
                    sent_bhyt_val,
                    err_bhyt_val,
                    err_resolved_bhyt_val,
                    0,
                    0,
                    fail_bhyt_val,
                    fail_resolved_bhyt_val
                ]
            }
            df_summary = pd.DataFrame(summary_data)

            # B. Tính danh sách 10 lỗi thường gặp nhất trong tháng
            top_errs = pd.DataFrame(columns=["STT", "Mã lỗi", "Mô tả lỗi", "Số ca mắc"])
            if not df_rec_m.empty:
                df_loi_m = df_rec_m[df_rec_m["type_group"] == "LOI"]
                if not df_loi_m.empty:
                    top_errs = df_loi_m.groupby(["maloi", "motaloi"])["ma_lk"].nunique().reset_index()
                    top_errs.columns = ["Mã lỗi", "Mô tả lỗi", "Số ca mắc"]
                    top_errs = top_errs.sort_values(by="Số ca mắc", ascending=False).head(10)
                    top_errs.insert(0, "STT", range(1, len(top_errs) + 1))

            # Ghi tiêu đề báo cáo
            title_df = pd.DataFrame([[f"BÁO CÁO ĐỐI SOÁT BHYT - THÁNG {parts[1]}/{parts[0]}"]], columns=["TITLE"])
            title_df.to_excel(writer, sheet_name=sheet_name, startrow=0, startcol=0, header=False, index=False)

            # Ghi bảng 1
            pd.DataFrame([["1. SỐ LIỆU TỔNG HỢP"]]).to_excel(writer, sheet_name=sheet_name, startrow=2, startcol=0, header=False, index=False)
            df_summary.to_excel(writer, sheet_name=sheet_name, startrow=3, startcol=0, index=False)

            # Ghi bảng 2
            pd.DataFrame([["2. DANH SÁCH 10 LỖI THƯỜNG GẶP NHẤT"]]).to_excel(writer, sheet_name=sheet_name, startrow=13, startcol=0, header=False, index=False)
            top_errs.to_excel(writer, sheet_name=sheet_name, startrow=14, startcol=0, index=False)

            # Định dạng độ rộng cột và số tiền có định dạng phân cách
            ws = writer.sheets[sheet_name]
            ws.column_dimensions['A'].width = 30
            ws.column_dimensions['B'].width = 16
            ws.column_dimensions['C'].width = 25
            ws.column_dimensions['D'].width = 25

            for r_idx in range(5, 13):
                ws.cell(row=r_idx, column=2).number_format = '#,##0'
                ws.cell(row=r_idx, column=3).number_format = '#,##0'
                ws.cell(row=r_idx, column=4).number_format = '#,##0'

    return FileResponse(
        out_path, 
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", 
        filename=filename
    )


@app.get("/api/export/department_performance")
def export_department_performance(
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Xuất file Excel báo cáo phân tích thực hiện sửa lỗi theo khoa phòng ban và tháng (Tách sheet theo từng tháng)"""
    out_path = report_service.export_department_performance_multi_sheet(db, UPLOAD_DIR)
    filename = "BAO_CAO_KHOA_PHONG_THEO_THANG.xlsx"
    return FileResponse(
        out_path, 
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", 
        filename=filename
    )


# ----------------------------------------------------
# API: BÁO CÁO LỖI THEO NGÀY (PHƯƠNG ÁN A & WEBHOOK N8N)
# ----------------------------------------------------

@app.get("/api/reports/daily-errors")
def get_daily_errors_summary(
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Lấy dữ liệu JSON tổng hợp tình hình lỗi tồn đọng sau đối soát theo khoa phòng và ca quá hạn > 7 ngày"""
    summary_data = report_service.get_daily_error_summary_data(db)
    return summary_data


@app.get("/api/export/daily-errors")
def export_daily_errors_excel(
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Xuất file Excel báo cáo lỗi theo ngày: Khoa - Số ca lỗi - Số lỗi - Số ca lỗi quá hạn (> 7 ngày)"""
    out_path = report_service.generate_daily_error_excel(db, UPLOAD_DIR)
    filename = os.path.basename(out_path)
    return FileResponse(
        out_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=filename
    )


@app.get("/api/reports/daily-errors/preview-html")
def preview_daily_error_html(
    page: int = 1,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Trả về nội dung HTML thiết kế chuẩn iPhone 14 (390x844px) theo số trang để xem trước trực tiếp trên giao diện"""
    summary_data = report_service.get_daily_error_summary_data(db)
    html_content = report_service.generate_daily_error_html(summary_data, page=page)
    return HTMLResponse(content=html_content, status_code=200)


@app.post("/api/reports/daily-errors/webhook")
def trigger_daily_error_webhook(
    webhook_url: Optional[str] = None,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Gửi webhook POST chứa mã HTML hoàn chỉnh tới n8n (mặc định https://tool.thienhanhhospital.com/webhook/bvth-bhyt-baocao)"""
    target_url = webhook_url or report_service.DEFAULT_WEBHOOK_URL
    summary_data = report_service.get_daily_error_summary_data(db)
    result = report_service.send_daily_error_webhook(summary_data=summary_data, webhook_url=target_url)
    return result


# ==========================================
# API: USERS / DEPARTMENTS MANAGEMENT
# ==========================================

@app.get("/api/users")
def list_users(
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Lấy danh sách các tài khoản người dùng"""
    return db.query(User).all()


@app.post("/api/users")
def create_user(
    user_data: dict,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Tạo tài khoản khoa phòng mới"""
    username = user_data.get("username", "").strip()
    password = user_data.get("password", "")
    role = user_data.get("role", "user")
    dept = user_data.get("department_name", "").strip()

    if not username or not password:
        raise HTTPException(status_code=400, detail="Vui lòng nhập Tên đăng nhập và Mật khẩu.")

    existing = db.query(User).filter(User.username == username).first()
    if existing:
        raise HTTPException(status_code=400, detail="Tên đăng nhập đã tồn tại trên hệ thống.")

    hashed = hash_password(password)
    new_user = User(
        username=username,
        password_hash=hashed,
        role=role,
        department_name=dept if role == "user" else ""
    )
    db.add(new_user)
    db.commit()
    return {"status": "success"}


@app.delete("/api/users/{user_id}")
def delete_user(
    user_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Xóa tài khoản người dùng"""
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Không tìm thấy người dùng cần xóa.")

    if target.username == "admin":
        raise HTTPException(status_code=400, detail="Không thể xóa tài khoản admin hệ thống.")

    db.delete(target)
    db.commit()
    return {"status": "success"}


# ==========================================
# BACKGROUND AUTO-SYNC SCHEDULER & STARTUP
# ==========================================

async def auto_sync_scheduler():
    await asyncio.sleep(10)  # Chờ uvicorn khởi chạy hoàn tất
    print("[*] Tien trinh dong bo tu dong HIS ngam da duoc kich hoat.")
    while True:
        try:
            now = datetime.datetime.now()
            db_gen = get_db()
            db = next(db_gen)
            try:
                cfg = db.query(AppConfig).first()
                if cfg and getattr(cfg, "auto_sync_enabled", False):
                    target_time_str = getattr(cfg, "auto_sync_time", "00:30")
                    target_hr, target_min = map(int, target_time_str.split(":"))
                    
                    if now.hour == target_hr and now.minute == target_min:
                        print(f"[*] [Scheduler] Bat dau dong bo tu dong luc {target_time_str}...")
                        
                        to_dt = now.date() - datetime.timedelta(days=1)
                        from_dt = now.date() - datetime.timedelta(days=3)
                        from_date = from_dt.strftime("%Y%m%d")
                        to_date = to_dt.strftime("%Y%m%d")
                        
                        password = decrypt_password(cfg.password) if cfg.password else ""
                        cfg_dict = {
                            "driver": cfg.driver,
                            "server": cfg.server,
                            "database": cfg.database,
                            "auth": cfg.auth,
                            "user": cfg.user,
                            "password": password,
                            "sp_op": cfg.sp_op,
                            "sp_ip": cfg.sp_ip
                        }
                        
                        def run_sync_sync():
                            temp_db = next(get_db())
                            try:
                                df_sql = his_service.fetch_his_data(cfg_dict, from_date, to_date, log_callback=lambda msg: his_service.safe_print(f"[*] [Scheduler] {msg}"))
                                
                                df_listbh, df_listbh_kpi, _ = _load_listbh_for_sync_range(UPLOAD_DIR, from_dt, to_dt)
                                    
                                # Scheduler tự động chỉ đối soát SQL HIS với listbh để tìm FAIL.
                                # File lỗi chi tiết chỉ được dùng khi IT chủ động import/chạy lại.
                                df_hsloi = pd.DataFrame()
                                    
                                stats = compare_service.process_comparison(temp_db, df_sql, df_listbh, df_hsloi, now.date(), include_errors=False)
                                save_last_kpis(temp_db, stats, df_listbh_kpi, now.date())
                                print("[*] [Scheduler] Dong bo tu dong HIS thanh cong.")
                            except Exception as ex:
                                print(f"[!] [Scheduler] Loi khi thuc hien: {ex}")
                            finally:
                                temp_db.close()
                                
                        await asyncio.get_event_loop().run_in_executor(None, run_sync_sync)
                        await asyncio.sleep(65)  # Tránh kích hoạt lại trong cùng một phút
                        continue
            finally:
                db.close()
        except Exception as e:
            print(f"[!] Loi he thong Scheduler: {e}")
        await asyncio.sleep(30)  # Kế hoạch quét kiểm tra mỗi 30 giây


@app.on_event("startup")
async def startup_event():
    asyncio.create_task(auto_sync_scheduler())


# ==========================================
# PERMANENT ERROR ARCHIVE API ENDPOINTS
# ==========================================

@app.get("/api/archive/errors")
def get_archive_errors(
    thang: str = "all",
    ten_khoa: str = "all",
    status_val: str = "all",
    search: str = "",
    page: int = 1,
    limit: int = 50,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    query = db.query(ErrorHistoryArchive)
    
    if user.role != "admin" and user.department_name:
        query = query.filter(or_(ErrorHistoryArchive.ten_khoa == user.department_name, ErrorHistoryArchive.khoa_thuc_hien == user.department_name))
    elif ten_khoa != "all" and ten_khoa.strip():
        query = query.filter(ErrorHistoryArchive.ten_khoa == ten_khoa.strip())
        
    if thang != "all" and thang.strip():
        query = query.filter(ErrorHistoryArchive.thang_doi_soat == thang.strip())
        
    if status_val != "all" and status_val.strip():
        query = query.filter(ErrorHistoryArchive.status == status_val.strip())
        
    if search and search.strip():
        kw = f"%{search.strip()}%"
        query = query.filter(
            (ErrorHistoryArchive.ma_lk.ilike(kw)) |
            (ErrorHistoryArchive.ho_ten.ilike(kw)) |
            (ErrorHistoryArchive.maloi.ilike(kw)) |
            (ErrorHistoryArchive.motaloi.ilike(kw))
        )
        
    total_count = query.count()
    total_pages = (total_count + limit - 1) // limit if limit > 0 else 1
    
    items = query.order_by(ErrorHistoryArchive.first_detected_at.desc())\
                 .offset((page - 1) * limit)\
                 .limit(limit)\
                 .all()
                 
    result_items = []
    for item in items:
        result_items.append({
            "id": item.id,
            "ma_lk": item.ma_lk,
            "ho_ten": item.ho_ten or "",
            "ma_the": item.ma_the or "",
            "ten_khoa": item.ten_khoa or "",
            "loai_ca": item.loai_ca or "",
            "ma_y_te": item.ma_y_te or "",
            "ngay_ra_vien": item.ngay_ra_vien.strftime("%d/%m/%Y") if item.ngay_ra_vien else "",
            "maloi": item.maloi or "",
            "motaloi": item.motaloi or "",
            "ten_dich_vu": getattr(item, "ten_dich_vu", "") or "",
            "ngay_yl": getattr(item, "ngay_yl", "") or "",
            "ngay_kq": getattr(item, "ngay_kq", "") or "",
            "nguoi_thuc_hien": getattr(item, "nguoi_thuc_hien", "") or "",
            "khoa_thuc_hien": getattr(item, "khoa_thuc_hien", "") or "",
            "ngay_doi_soat": item.ngay_doi_soat.strftime("%d/%m/%Y") if item.ngay_doi_soat else "",
            "thang_doi_soat": item.thang_doi_soat or "",
            "tong_tien": float(item.tong_tien or 0.0),
            "tien_bhyt": float(item.tien_bhyt or 0.0),
            "status": item.status or "PENDING",
            "first_detected_at": item.first_detected_at.strftime("%d/%m/%Y %H:%M") if item.first_detected_at else "",
            "resolved_at": item.resolved_at.strftime("%d/%m/%Y %H:%M") if item.resolved_at else "",
            "resolved_by": item.resolved_by or "",
            "note_history": item.note_history or ""
        })
        
    return {
        "total": total_count,
        "page": page,
        "limit": limit,
        "total_pages": total_pages,
        "items": result_items
    }

@app.get("/api/archive/months")
def get_archive_months(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    query = db.query(ErrorHistoryArchive.thang_doi_soat).distinct()
    if user.role != "admin" and user.department_name:
        query = query.filter(or_(ErrorHistoryArchive.ten_khoa == user.department_name, ErrorHistoryArchive.khoa_thuc_hien == user.department_name))
    months = [r[0] for r in query.all() if r[0]]
    months.sort(reverse=True)
    return {"months": months}

@app.get("/api/archive/stats")
def get_archive_stats(
    thang: str = "all",
    ten_khoa: str = "all",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    query = db.query(ErrorHistoryArchive)
    if user.role != "admin" and user.department_name:
        query = query.filter(or_(ErrorHistoryArchive.ten_khoa == user.department_name, ErrorHistoryArchive.khoa_thuc_hien == user.department_name))
    elif ten_khoa != "all" and ten_khoa.strip():
        query = query.filter(ErrorHistoryArchive.ten_khoa == ten_khoa.strip())
        
    if thang != "all" and thang.strip():
        query = query.filter(ErrorHistoryArchive.thang_doi_soat == thang.strip())
        
    all_recs = query.all()
    total_errors = len(all_recs)
    resolved_errors = sum(1 for r in all_recs if r.status == "RESOLVED")
    pending_errors = total_errors - resolved_errors
    rate = round((resolved_errors / total_errors * 100), 1) if total_errors > 0 else 0.0
    
    # Tính tổng tiền lỗi theo ca duy nhất
    seen_lks = {}
    for r in all_recs:
        lk = r.ma_lk
        tt = float(r.tong_tien or 0.0)
        tb = float(r.tien_bhyt or 0.0)
        if lk not in seen_lks:
            seen_lks[lk] = {"tong_tien": tt, "tien_bhyt": tb}
        else:
            if tt > seen_lks[lk]["tong_tien"]:
                seen_lks[lk]["tong_tien"] = tt
            if tb > seen_lks[lk]["tien_bhyt"]:
                seen_lks[lk]["tien_bhyt"] = tb
                
    total_amount = sum(v["tong_tien"] for v in seen_lks.values())
    total_bhyt_amount = sum(v["tien_bhyt"] for v in seen_lks.values())

    from collections import Counter
    maloi_counter = Counter(r.maloi for r in all_recs if r.maloi)
    top_errors = [{"maloi": k, "count": v} for k, v in maloi_counter.most_common(10)]
    
    dept_map = {}
    for r in all_recs:
        kname = r.ten_khoa or "Chưa xác định"
        if kname not in dept_map:
            dept_map[kname] = {"total": 0, "resolved": 0, "pending": 0}
        dept_map[kname]["total"] += 1
        if r.status == "RESOLVED":
            dept_map[kname]["resolved"] += 1
        else:
            dept_map[kname]["pending"] += 1
            
    dept_breakdown = [
        {"ten_khoa": k, "total": v["total"], "resolved": v["resolved"], "pending": v["pending"]}
        for k, v in sorted(dept_map.items(), key=lambda x: x[1]["total"], reverse=True)
    ]
    
    return {
        "total_errors": total_errors,
        "resolved_errors": resolved_errors,
        "pending_errors": pending_errors,
        "resolution_rate": rate,
        "total_amount": total_amount,
        "total_bhyt_amount": total_bhyt_amount,
        "top_errors": top_errors,
        "dept_breakdown": dept_breakdown
    }

@app.get("/api/export/archive/errors")
def export_archive_errors(
    thang: str = "all",
    ten_khoa: str = "all",
    status_val: str = "all",
    search: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    query = db.query(ErrorHistoryArchive)
    if user.role != "admin" and user.department_name:
        query = query.filter(or_(ErrorHistoryArchive.ten_khoa == user.department_name, ErrorHistoryArchive.khoa_thuc_hien == user.department_name))
    elif ten_khoa != "all" and ten_khoa.strip():
        query = query.filter(ErrorHistoryArchive.ten_khoa == ten_khoa.strip())
        
    if thang != "all" and thang.strip():
        query = query.filter(ErrorHistoryArchive.thang_doi_soat == thang.strip())
        
    if status_val != "all" and status_val.strip():
        query = query.filter(ErrorHistoryArchive.status == status_val.strip())
        
    if search and search.strip():
        kw = f"%{search.strip()}%"
        query = query.filter(
            (ErrorHistoryArchive.ma_lk.ilike(kw)) |
            (ErrorHistoryArchive.ho_ten.ilike(kw)) |
            (ErrorHistoryArchive.maloi.ilike(kw)) |
            (ErrorHistoryArchive.motaloi.ilike(kw))
        )
        
    records = query.order_by(ErrorHistoryArchive.first_detected_at.desc()).all()
    
    rows = []
    for r in records:
        rows.append({
            "Mã liên kết": r.ma_lk,
            "Họ tên": r.ho_ten or "",
            "Mã thẻ BHYT": r.ma_the or "",
            "Khoa lâm sàng": r.ten_khoa or "",
            "Loại ca": r.loai_ca or "",
            "Mã y tế": r.ma_y_te or "",
            "Ngày ra viện": r.ngay_ra_vien.strftime("%d/%m/%Y") if r.ngay_ra_vien else "",
            "Tổng chi phí (VNĐ)": float(r.tong_tien or 0.0),
            "Tiền BHYT chi trả (VNĐ)": float(r.tien_bhyt or 0.0),
            "Mã lỗi": r.maloi or "",
            "Mô tả lỗi": r.motaloi or "",
            "Đợt đối soát": r.ngay_doi_soat.strftime("%d/%m/%Y") if r.ngay_doi_soat else "",
            "Tháng đối soát": r.thang_doi_soat or "",
            "Trạng thái": "Đã sửa (RESOLVED)" if r.status == "RESOLVED" else "Chưa sửa (" + str(r.status) + ")",
            "Thời điểm phát hiện": r.first_detected_at.strftime("%d/%m/%Y %H:%M") if r.first_detected_at else "",
            "Thời điểm sửa xong": r.resolved_at.strftime("%d/%m/%Y %H:%M") if r.resolved_at else "",
            "Người/HT duyệt": r.resolved_by or "",
            "Lịch sử ghi chú": r.note_history or ""
        })
        
    df = pd.DataFrame(rows)
    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name="LichSuLoiBHYT")
    output.seek(0)
    
    filename = f"BAO_CAO_LICHSU_LOI_BHYT_{thang.replace('-', '_')}.xlsx"
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@app.get("/api/client/download-runner")
def download_client_runner_package():
    """Tạo và tải về gói CheckBHYT_Client_Runner.zip cho máy trạm (kèm lõi RPA portal_automation.py)."""
    import zipfile
    client_dir = os.path.join(os.path.dirname(BASE_DIR), "client_runner")
    if not os.path.exists(client_dir):
        raise HTTPException(status_code=404, detail="Không tìm thấy thư mục client_runner")

    zip_buffer = BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for root, dirs, files in os.walk(client_dir):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git", "downloaded_temp", "browser_session")]
            for file in files:
                if file == "client_config.json":
                    continue
                if file.endswith((".py", ".bat", ".txt", ".json", ".md")):
                    file_path = os.path.join(root, file)
                    arcname = os.path.relpath(file_path, client_dir)
                    zip_file.write(file_path, arcname)

        core_rpa_path = os.path.join(BASE_DIR, "services", "portal_automation.py")
        if os.path.exists(core_rpa_path):
            zip_file.write(core_rpa_path, "portal_automation.py")

    zip_buffer.seek(0)
    return Response(
        content=zip_buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=CheckBHYT_Client_Runner.zip"}
    )






