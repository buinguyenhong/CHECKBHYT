import pandas as pd
import datetime
import re
from typing import Optional
from sqlalchemy import func
from sqlalchemy.orm import Session
from models import Record, RecordLog, ErrorHistoryArchive
from services.his_service import chuan_hoa_ma_lk
from services.excel_service import build_trusted_numeric_ma_lk_map, resolve_ma_lk_against_trusted_set

def sync_archive_error(
    db: Session,
    rec: Record,
    resolved: bool = False,
    resolved_by: str = "system",
    note: str = "",
    overwrite_service_details: bool = False,
):
    """Đồng bộ hoặc ghi mới bản ghi lỗi vào bảng lưu trữ vĩnh viễn error_history_archive."""
    if not rec or not rec.ma_lk:
        return
    
    rec_maloi = str(rec.maloi or "").strip().upper()
    if not rec_maloi and rec.type_group != "LOI":
        return

    rec_motaloi = clean_error_desc(str(rec.motaloi or ""))
    rec_motaloi_low = rec_motaloi.lower()
    thang_str = rec.ngay_doi_soat.strftime('%Y-%m') if rec.ngay_doi_soat else datetime.date.today().strftime('%Y-%m')

    # Tránh func.lower() của SQLite không chuyển chữ hoa có dấu tiếng Việt -> so khớp chính xác trong Python
    candidates = db.query(ErrorHistoryArchive).filter(
        ErrorHistoryArchive.ma_lk == rec.ma_lk,
        ErrorHistoryArchive.maloi == rec_maloi,
    ).all()
    arch = next(
        (c for c in candidates if clean_error_desc(str(c.motaloi or "")).lower() == rec_motaloi_low),
        None,
    )
    if arch is None and getattr(rec, "id", None) is not None:
        by_rid = db.query(ErrorHistoryArchive).filter(ErrorHistoryArchive.record_id == rec.id).first()
        if by_rid and clean_error_desc(str(by_rid.motaloi or "")).lower() == rec_motaloi_low:
            arch = by_rid

    target_status = "RESOLVED" if (resolved or rec.status == "RESOLVED") else rec.status

    if arch:
        arch.record_id = rec.id
        arch.ho_ten = rec.ho_ten or arch.ho_ten
        arch.ma_the = rec.ma_the or arch.ma_the
        arch.ten_khoa = rec.ten_khoa or arch.ten_khoa
        arch.loai_ca = rec.loai_ca or arch.loai_ca
        arch.ma_y_te = rec.ma_y_te or arch.ma_y_te
        arch.ngay_ra_vien = rec.ngay_ra_vien or arch.ngay_ra_vien
        if overwrite_service_details:
            if getattr(rec, "ma_dich_vu", ""):
                arch.ma_dich_vu = getattr(rec, "ma_dich_vu", "")
            arch.ten_dich_vu = getattr(rec, "ten_dich_vu", "") or ""
            arch.ngay_yl = getattr(rec, "ngay_yl", "") or ""
            arch.ngay_th_yl = getattr(rec, "ngay_th_yl", "") or ""
            arch.ngay_kq = getattr(rec, "ngay_kq", "") or ""
            arch.nguoi_thuc_hien = getattr(rec, "nguoi_thuc_hien", "") or ""
            arch.khoa_thuc_hien = getattr(rec, "khoa_thuc_hien", "") or ""
            arch.ma_may = getattr(rec, "ma_may", "") or ""
        else:
            arch.ma_dich_vu = getattr(rec, "ma_dich_vu", "") or arch.ma_dich_vu
            arch.ten_dich_vu = getattr(rec, "ten_dich_vu", "") or arch.ten_dich_vu
            arch.ngay_yl = getattr(rec, "ngay_yl", "") or arch.ngay_yl
            arch.ngay_th_yl = getattr(rec, "ngay_th_yl", "") or arch.ngay_th_yl
            arch.ngay_kq = getattr(rec, "ngay_kq", "") or arch.ngay_kq
            arch.nguoi_thuc_hien = getattr(rec, "nguoi_thuc_hien", "") or arch.nguoi_thuc_hien
            arch.khoa_thuc_hien = getattr(rec, "khoa_thuc_hien", "") or arch.khoa_thuc_hien
            arch.ma_may = getattr(rec, "ma_may", "") or arch.ma_may
        if rec.tong_tien is not None and rec.tong_tien > 0:
            arch.tong_tien = rec.tong_tien
        if rec.tien_bhyt is not None and rec.tien_bhyt > 0:
            arch.tien_bhyt = rec.tien_bhyt
        arch.status = target_status
        if target_status == "RESOLVED":
            if not arch.resolved_at:
                arch.resolved_at = datetime.datetime.utcnow()
            arch.resolved_by = resolved_by
        if note and note not in (arch.note_history or ""):
            arch.note_history = f"[{datetime.date.today().strftime('%d/%m/%Y')}] {note} | {arch.note_history or ''}".strip(" | ")
    else:
        new_arch = ErrorHistoryArchive(
            record_id=rec.id,
            ma_lk=rec.ma_lk,
            ho_ten=rec.ho_ten,
            ma_the=rec.ma_the,
            ten_khoa=rec.ten_khoa,
            loai_ca=rec.loai_ca,
            ma_y_te=rec.ma_y_te,
            ngay_ra_vien=rec.ngay_ra_vien,
            tong_tien=rec.tong_tien or 0.0,
            tien_bhyt=rec.tien_bhyt or 0.0,
            maloi=rec_maloi,
            motaloi=rec.motaloi,
            ma_dich_vu=getattr(rec, "ma_dich_vu", "") or "",
            ten_dich_vu=getattr(rec, "ten_dich_vu", "") or "",
            ngay_yl=getattr(rec, "ngay_yl", "") or "",
            ngay_th_yl=getattr(rec, "ngay_th_yl", "") or "",
            ngay_kq=getattr(rec, "ngay_kq", "") or "",
            nguoi_thuc_hien=getattr(rec, "nguoi_thuc_hien", "") or "",
            khoa_thuc_hien=getattr(rec, "khoa_thuc_hien", "") or "",
            ma_may=getattr(rec, "ma_may", "") or "",
            ngay_doi_soat=rec.ngay_doi_soat or datetime.date.today(),
            thang_doi_soat=thang_str,
            status=target_status,
            first_detected_at=datetime.datetime.utcnow(),
            resolved_at=datetime.datetime.utcnow() if target_status == "RESOLVED" else None,
            resolved_by=resolved_by if target_status == "RESOLVED" else None,
            note_history=f"[{datetime.date.today().strftime('%d/%m/%Y')}] {note}" if note else (rec.note or "")
        )
        db.add(new_arch)


def backfill_archive_from_records(db: Session):
    """Backfill dữ liệu từ bảng records sang error_history_archive nếu bảng archive còn rỗng."""
    try:
        count = db.query(ErrorHistoryArchive).count()
        if count > 0:
            return
        
        loi_records = db.query(Record).filter(Record.type_group == "LOI").all()
        for rec in loi_records:
            sync_archive_error(db, rec, resolved=(rec.status == "RESOLVED"), resolved_by="system", note=rec.note)
        db.commit()
        print(f"[ARCHIVE BACKFILL] Da backfill {len(loi_records)} ban ghi loi sang error_history_archive.")
    except Exception as e:
        print(f"[ARCHIVE BACKFILL] Loi backfill archive: {str(e)}")
        db.rollback()


def _compute_covered_months(df_listbh: pd.DataFrame) -> set:
    """
    Xác định các tháng thực sự được bao phủ bởi df_listbh dựa trên phân bố ngày ra (_ngay).
    Tránh trường hợp một vài ca nội trú xuất viện cuối tháng trước (ngày > 15, tỷ lệ < 20%)
    làm hệ thống hiểu nhầm cả tháng trước cũng đã có listbh đầy đủ.
    """
    if df_listbh is None or df_listbh.empty or "_ngay" not in df_listbh.columns:
        return set()

    counts: dict = {}
    min_day: dict = {}
    for d_val in df_listbh["_ngay"].dropna():
        dt = d_val.date() if isinstance(d_val, datetime.datetime) else (d_val if isinstance(d_val, datetime.date) else None)
        if not dt:
            continue
        ym = (dt.year, dt.month)
        counts[ym] = counts.get(ym, 0) + 1
        if ym not in min_day or dt.day < min_day[ym]:
            min_day[ym] = dt.day

    if not counts:
        return set()

    max_cnt = max(counts.values())
    covered = set()
    for ym, cnt in counts.items():
        if (min_day.get(ym, 31) <= 15 and cnt >= 0.05 * max_cnt) or cnt >= 0.2 * max_cnt:
            covered.add(ym)
    return covered


def clean_error_desc(text: str) -> str:
    """Chuẩn hóa chuỗi mô tả lỗi: xóa khoảng trắng thừa, newline, tab và chuyển thành chuỗi sạch."""
    if not text:
        return ""
    text = re.sub(r'\s+', ' ', text)
    return text.strip()

def deduplicate_database_records(db: Session):
    """
    Quét và loại bỏ các bản ghi trùng lặp (trùng ma_lk, maloi, motaloi sau khi chuẩn hóa)
    trong bảng records. Giữ lại bản ghi tốt nhất và xóa các bản ghi trùng khác.
    """
    try:
        # Lấy tất cả records nhóm LOI
        records = db.query(Record).filter(Record.type_group == "LOI").all()
        
        # Nhóm theo (ma_lk, normalized_maloi, normalized_motaloi)
        grouped = {}
        for rec in records:
            ma_lk = chuan_hoa_ma_lk(rec.ma_lk).upper()
            maloi = str(rec.maloi or "").strip().upper()
            motaloi = clean_error_desc(str(rec.motaloi or "")).lower()
            
            key = (ma_lk, maloi, motaloi)
            if key not in grouped:
                grouped[key] = []
            grouped[key].append(rec)
        
        deleted_count = 0
        modified_count = 0
        service_detail_fields = (
            "ma_dich_vu", "ten_dich_vu", "ngay_yl", "ngay_th_yl",
            "ngay_kq", "nguoi_thuc_hien", "khoa_thuc_hien", "ma_may",
        )
        for key, rec_list in grouped.items():
            if len(rec_list) > 1:
                # Sắp xếp ưu tiên: đã có tra cứu MA_MAY -> PENDING -> ngày cập nhật mới nhất
                rec_list.sort(
                    key=lambda r: (
                        1 if (
                            getattr(r, "ten_dich_vu", "")
                            or getattr(r, "khoa_thuc_hien", "")
                            or getattr(r, "nguoi_thuc_hien", "")
                            or getattr(r, "ma_may", "")
                        ) else 0,
                        1 if r.status == "PENDING" else 0,
                        r.updated_at or datetime.datetime.min,
                    ),
                    reverse=True,
                )

                keep_rec = rec_list[0]
                for dup_rec in rec_list[1:]:
                    if dup_rec.note:
                        if not keep_rec.note:
                            keep_rec.note = dup_rec.note
                        elif dup_rec.note not in keep_rec.note:
                            keep_rec.note = f"{keep_rec.note} | {dup_rec.note}".strip(" | ")
                    for sf in service_detail_fields:
                        if not getattr(keep_rec, sf, "") and getattr(dup_rec, sf, ""):
                            setattr(keep_rec, sf, getattr(dup_rec, sf))
                    db.delete(dup_rec)
                    deleted_count += 1
            else:
                keep_rec = rec_list[0]

            # Chuẩn hóa thông tin bản ghi được giữ lại (kể cả chuẩn hóa _CC -> /CC)
            normalized_maloi = key[1]
            normalized_motaloi = clean_error_desc(keep_rec.motaloi or "")
            normalized_ma_lk = key[0]
            
            if keep_rec.maloi != normalized_maloi or keep_rec.motaloi != normalized_motaloi or keep_rec.ma_lk != normalized_ma_lk:
                keep_rec.maloi = normalized_maloi
                keep_rec.motaloi = normalized_motaloi
                keep_rec.ma_lk = normalized_ma_lk
                modified_count += 1

        # Chuẩn hóa và khử trùng lặp cho nhóm FAIL
        fail_records = db.query(Record).filter(Record.type_group == "FAIL").all()
        fail_grouped = {}
        for rec in fail_records:
            norm_lk = chuan_hoa_ma_lk(rec.ma_lk).upper()
            if norm_lk not in fail_grouped:
                fail_grouped[norm_lk] = []
            fail_grouped[norm_lk].append(rec)

        for norm_lk, rec_list in fail_grouped.items():
            if len(rec_list) > 1:
                rec_list.sort(
                    key=lambda r: (1 if r.status != "RESOLVED" else 0, r.updated_at or datetime.datetime.min),
                    reverse=True
                )
                keep_rec = rec_list[0]
                for dup_rec in rec_list[1:]:
                    if dup_rec.note:
                        if not keep_rec.note:
                            keep_rec.note = dup_rec.note
                        elif dup_rec.note not in keep_rec.note:
                            keep_rec.note = f"{keep_rec.note} | {dup_rec.note}".strip(" | ")
                    if keep_rec.status == "RESOLVED" and dup_rec.his_unlock_status in ("CLOSED_MONTH", "ADMIN_RESOLVED"):
                        if keep_rec.his_unlock_status not in ("CLOSED_MONTH", "ADMIN_RESOLVED"):
                            keep_rec.his_unlock_status = dup_rec.his_unlock_status
                    db.delete(dup_rec)
                    deleted_count += 1
            else:
                keep_rec = rec_list[0]
            if norm_lk and keep_rec.ma_lk != norm_lk:
                keep_rec.ma_lk = norm_lk
                modified_count += 1

        # Xử lý dọn dẹp ma_y_te bị nhầm thành ma_lk ở đợt nạp trước
        corrupted_recs = db.query(Record).filter(Record.ma_y_te != "").all()
        for rec in corrupted_recs:
            if rec.ma_y_te and (
                rec.ma_y_te.strip().upper().startswith("TN.") or
                (rec.ma_lk and chuan_hoa_ma_lk(rec.ma_y_te).upper() == chuan_hoa_ma_lk(rec.ma_lk).upper())
            ):
                rec.ma_y_te = ""
                modified_count += 1

        if deleted_count > 0 or modified_count > 0:
            db.commit()
            print(f"[DEDUPLICATE] Da tu dong xoa {deleted_count} ban ghi va chuan hoa {modified_count} ban ghi trong DB.")
    except Exception as e:
        print(f"[DEDUPLICATE] Loi khi don dep trung lap: {str(e)}")
        db.rollback()


def reconcile_pending_records_with_listbh(
    db: Session,
    df_listbh: pd.DataFrame,
    ngay_doi_soat: Optional[datetime.date] = None
) -> int:
    """
    Gạch nợ (RESOLVED) ngay các hồ sơ FAIL / LOI đang tồn đọng trong CSDL khi MA_LK xuất hiện trong df_listbh,
    đồng thời giải phóng cờ CLOSED_MONTH nếu ca đó thực tế đã được gửi thành công lên cổng.
    """
    if df_listbh is None or df_listbh.empty or "MA_LK" not in df_listbh.columns:
        return 0

    candidates = db.query(Record).filter(
        (Record.status != "RESOLVED") | (Record.his_unlock_status == "CLOSED_MONTH")
    ).all()
    if not candidates:
        return 0

    candidate_keys = {chuan_hoa_ma_lk(r.ma_lk).upper() for r in candidates if r.ma_lk}
    if not candidate_keys:
        return 0

    num_map = build_trusted_numeric_ma_lk_map(candidate_keys)
    sent_keys = {
        k for k in (
            resolve_ma_lk_against_trusted_set(x, candidate_keys, num_map)
            for x in df_listbh["MA_LK"].dropna().astype(str)
        ) if k
    }
    if not sent_keys:
        return 0

    target_date = ngay_doi_soat or datetime.date.today()
    d_moi_str = target_date.strftime("%d/%m/%Y")
    resolved_count = 0
    changed = False

    for rec in candidates:
        rec_lk = chuan_hoa_ma_lk(rec.ma_lk).upper()
        if rec_lk not in sent_keys:
            continue
        if rec.status != "RESOLVED":
            rec.status = "RESOLVED"
            rec.his_unlock_status = "NORMAL"
            d_cu_str = rec.ngay_doi_soat.strftime("%d/%m/%Y") if rec.ngay_doi_soat else "trước đó"
            log_text = (
                f"Hệ thống tự động duyệt: Ca bệnh (đợt {d_cu_str}) "
                f"đã xuất hiện trong danh sách BHYT đã gửi (đối soát ngày {d_moi_str})."
            )
            db.add(RecordLog(
                record_id=rec.id,
                username="system",
                action="CHANGE_STATUS",
                note=log_text
            ))
            sync_archive_error(db, rec, resolved=True, resolved_by="system", note=log_text)
            resolved_count += 1
            changed = True
        elif rec.his_unlock_status == "CLOSED_MONTH":
            rec.his_unlock_status = "NORMAL"
            changed = True

    if changed:
        db.commit()
    return resolved_count


def reopen_closed_month_with_listbh(
    db: Session,
    year: int,
    mon: int,
    df_listbh: Optional[pd.DataFrame],
    username: str = "system"
) -> dict:
    """
    Mở lại sổ các ca FAIL đã chốt của một tháng (trừ ADMIN_RESOLVED từng ca) và đối chiếu lại với df_listbh:
    - Ca đã có trong df_listbh: giữ RESOLVED, đưa his_unlock_status về NORMAL.
    - Ca chưa có trong df_listbh: khôi phục về PENDING để hiển thị lại trong danh sách FAIL.
    """
    month_start = datetime.date(year, mon, 1)
    month_end = datetime.date(year + 1, 1, 1) if mon == 12 else datetime.date(year, mon + 1, 1)

    records = db.query(Record).filter(
        Record.type_group == "FAIL",
        Record.status == "RESOLVED",
        Record.ngay_ra_vien >= month_start,
        Record.ngay_ra_vien < month_end
    ).all()

    eligible = [r for r in records if r.his_unlock_status != "ADMIN_RESOLVED"]
    if not eligible:
        return {"reopened_count": 0, "kept_resolved_count": 0}

    record_keys = {chuan_hoa_ma_lk(r.ma_lk).upper() for r in eligible if r.ma_lk}
    sent_keys = set()
    if df_listbh is not None and not df_listbh.empty and "MA_LK" in df_listbh.columns and record_keys:
        num_map = build_trusted_numeric_ma_lk_map(record_keys)
        sent_keys = {
            k for k in (
                resolve_ma_lk_against_trusted_set(x, record_keys, num_map)
                for x in df_listbh["MA_LK"].dropna().astype(str)
            ) if k
        }

    reopened_count = 0
    kept_resolved_count = 0
    for r in eligible:
        rec_lk = chuan_hoa_ma_lk(r.ma_lk).upper()
        if rec_lk in sent_keys:
            r.his_unlock_status = "NORMAL"
            kept_resolved_count += 1
        else:
            r.status = "PENDING"
            r.his_unlock_status = "NORMAL"
            if r.note:
                clean_parts = [p.strip() for p in r.note.split("|") if p.strip() and "chốt sổ" not in p.lower()]
                r.note = " | ".join(clean_parts)
            db.add(RecordLog(
                record_id=r.id,
                username=username,
                action="CHANGE_STATUS",
                note=f"IT mở lại sổ tháng {mon:02d}/{year}: hồ sơ chưa có trong danh sách BHYT đã gửi."
            ))
            reopened_count += 1

    db.commit()
    return {
        "reopened_count": reopened_count,
        "kept_resolved_count": kept_resolved_count
    }

def process_comparison(
    db: Session,
    df_sql: pd.DataFrame,
    df_listbh: pd.DataFrame,
    df_hsloi: pd.DataFrame,
    ngay_doi_soat: datetime.date,
    include_errors: bool = False
) -> dict:
    """
    Thực hiện đối soát giữa SQL HIS, danh sách gửi BHYT và file báo cáo lỗi.
    Áp dụng các quy tắc tự động duyệt và kế thừa ghi chú xử lý.
    """
    # Tự động dọn dẹp các bản ghi trùng lặp trong DB trước khi chạy đối soát mới
    deduplicate_database_records(db)

    if df_sql.empty:
        return {"total": 0, "loi": 0, "fail": 0, "sent": 0}

    # Dọn dẹp các ca FAIL cũ/mã lỗi từ lượt chạy trước thuộc cùng khoảng ngày nhưng không thuộc SQL HIS hiện tại
    current_sql_keys = set(df_sql["MA_LK"].dropna().astype(str).map(lambda x: chuan_hoa_ma_lk(x).upper()))
    sql_dates = []
    if "Ngày ra viện" in df_sql.columns:
        for d in df_sql["Ngày ra viện"].dropna():
            if isinstance(d, datetime.datetime):
                sql_dates.append(d.date())
            elif isinstance(d, datetime.date):
                sql_dates.append(d)
            elif isinstance(d, str):
                try:
                    sql_dates.append(pd.to_datetime(d).date())
                except Exception:
                    pass
    min_d, max_d = None, None
    if sql_dates:
        min_d = min(sql_dates)
        max_d = max(sql_dates)
            
        obsolete_fails = db.query(Record).filter(
            Record.type_group == "FAIL",
            Record.status != "RESOLVED",
            Record.ngay_ra_vien >= min_d,
            Record.ngay_ra_vien <= max_d
        ).all()
        
        for obs in obsolete_fails:
            if chuan_hoa_ma_lk(obs.ma_lk).upper() not in current_sql_keys:
                db.delete(obs)
        db.commit()

    # 1. Chuyển tập hợp danh sách đã gửi thành set để tìm kiếm nhanh O(1)
    sent_keys = set()
    if df_listbh is not None and not df_listbh.empty:
        sent_num_map = build_trusted_numeric_ma_lk_map(current_sql_keys)
        sent_keys = set(
            df_listbh["MA_LK"].dropna().astype(str).map(
                lambda x: resolve_ma_lk_against_trusted_set(x, current_sql_keys, sent_num_map)
            )
        )

    # 1.1. Tự động gạch nợ (RESOLVED) các ca FAIL / LOI tồn đọng nếu đã xuất hiện trong listbh kỳ mới/hiện tại
    if df_listbh is not None and not df_listbh.empty:
        reconcile_pending_records_with_listbh(db, df_listbh, ngay_doi_soat)

    # 2. Xây dựng bản đồ lỗi (ma_lk -> DANH SÁCH các dòng lỗi chi tiết đã lọc trùng)
    error_map = {}
    if df_hsloi is not None and not df_hsloi.empty:
        err_num_map = build_trusted_numeric_ma_lk_map(current_sql_keys)
        for _, row in df_hsloi.iterrows():
            pass
            lk = resolve_ma_lk_against_trusted_set(row["MA_LK"], current_sql_keys, err_num_map)
            if lk:
                maloi = str(row.get("MALOI", "")).strip().upper()
                motaloi = clean_error_desc(str(row.get("MOTALOI", "")))
                ngay_ra = row.get("Ngày ra", None) if not pd.isna(row.get("Ngày ra")) else None
                
                if lk not in error_map:
                    error_map[lk] = []
                
                # Tránh trùng lặp ngay trong danh sách đầu vào từ file Excel của cùng 1 hồ sơ
                if not any(item["maloi"] == maloi and item["motaloi"].lower() == motaloi.lower() for item in error_map[lk]):
                    error_map[lk].append({
                        "maloi": maloi,
                        "motaloi": motaloi,
                        "ngay_ra": ngay_ra
                    })

    # 2.1. Tự động xử lý & dọn dẹp các ca LOI không còn trong SQL HIS thuộc cùng khoảng ngày đối soát
    if (include_errors or (df_hsloi is not None and not df_hsloi.empty)) and sql_dates and min_d and max_d:
        obsolete_loi = db.query(Record).filter(
            Record.type_group == "LOI",
            Record.status != "RESOLVED",
            Record.ngay_ra_vien >= min_d,
            Record.ngay_ra_vien <= max_d
        ).all()
        
        for rec in obsolete_loi:
            rec_lk = chuan_hoa_ma_lk(rec.ma_lk).upper()
            if rec_lk not in current_sql_keys:
                d_moi_str = ngay_doi_soat.strftime('%d/%m/%Y')
                d_cu_str = rec.ngay_doi_soat.strftime('%d/%m/%Y') if rec.ngay_doi_soat else "trước đó"
                
                # TH1: Ca đã được gửi thành công lên cổng BHYT
                if rec_lk in sent_keys:
                    rec.status = "RESOLVED"
                    note_text = f"Hệ thống tự động duyệt: Ca bệnh đã gửi thành công lên cổng BHYT (đối soát ngày {d_moi_str})."
                    log = RecordLog(
                        record_id=rec.id,
                        username="system",
                        action="CHANGE_STATUS",
                        note=note_text
                    )
                    db.add(log)
                    sync_archive_error(db, rec, resolved=True, resolved_by="system", note=note_text)
                
                # TH2: Thỏa mãn đồng thời cả 3 điều kiện:
                # - Không có trong SQL HIS (không cần gửi BHYT nữa)
                # - Không có trong danh sách gửi thành công
                # - Không còn trong tệp lỗi chi tiết BHYT (đã rút/hủy hoặc cổng không còn ghi nhận lỗi)
                # => Tự động ẩn khỏi danh sách lỗi tác nghiệp và chuyển lưu trữ vĩnh viễn (RESOLVED).
                elif rec_lk not in error_map:
                    rec.status = "RESOLVED"
                    note_text = f"Tự động ẩn/đóng: Hồ sơ (đợt {d_cu_str}) không còn trong SQL HIS, không có trong DS gửi thành công và không còn lỗi trên cổng BHYT (đối soát {d_moi_str})."
                    log = RecordLog(
                        record_id=rec.id,
                        username="system",
                        action="CHANGE_STATUS",
                        note=note_text
                    )
                    db.add(log)
                    sync_archive_error(db, rec, resolved=True, resolved_by="system", note=note_text)
                
                # TH3: Không có trong SQL HIS nhưng CỔNG BHYT VẪN BÁO LỖI (hồ sơ rác trên cổng)
                else:
                    warn_text = "Cảnh báo: Hồ sơ không còn trong SQL HIS nhưng cổng BHYT vẫn báo lỗi. Cần kiểm tra và hủy hồ sơ trên cổng BHYT."
                    if warn_text not in (rec.note or ""):
                        rec.note = f"{rec.note} | {warn_text}".strip(" | ") if rec.note else warn_text
        db.commit()

    stats = {"total": len(df_sql), "loi": 0, "fail": 0, "sent": 0}

    # Danh mục lỗi đã biết (cho việc tự động thu thập lỗi mới)
    from models import ErrorDefinition
    known_defs = {(ed.error_code, ed.keyword) for ed in db.query(ErrorDefinition).all()}
    KEYWORDS = [
        "DIEN_BIEN_LS", "TOMTAT_KQ", "NGAY_TH_YL", "MA_TTDV", "PP_DIEUTRI", 
        "MA_BENH_CHINH", "MA_BENH_KT", "CHAN_DOAN_RV", "CHAN_DOAN_VAO", "NAM_QT", "THANG_QT", 
        "NGAY_RA", "NGAY_VAO", "NGAY_YL", "NGAY_KQ", "NGAY_CT", "NGAY_TTOAN", "NGUOI_THUC_HIEN", 
        "MA_LOAI_KCB", "MA_BS_DOC_KQ", "KET_LUAN", "MA_BAC_SI", "MA_THUOC", "MA_VAT_TU", 
        "CAN_NANG", "GT_THE_DEN", "GT_THE_TU", "MA_DKBD", "MA_NOI_DEN", "SO_NGAY_DTRI", 
        "T_BNTT", "T_BNCCT", "T_BHTT", "THANH_TIEN_BH", "MA_GIUONG", "MA_NHOM", "TEN_DICH_VU", 
        "TT_THAU", "THOI_DIEM_DBLS", "NGOAITRU_TUNGAY", "QT_BENHLY", "LAN_SINH", "MATINH_CU_TRU", 
        "MA_THE_TAM", "NGAY_SINH_CON", "SO_CCCD_NND", "SO_CCCD", "HO_TEN", "MA_THE", "MA_THE_BHYT", "MA_DICH_VU",
        "MA_MAY", "MÃ MÁY", "MA_DOITUONG_KCB",
        "XML1", "XML2", "XML3", "XML4", "XML5", "XML7", "XML8", "XML9", "XML11", "XML13"
    ]

    covered_months = _compute_covered_months(df_listbh)
    ref_end_date = max_d or ngay_doi_soat
    ref_ym = (ref_end_date.year, ref_end_date.month)

    # Nạp 1 lần toàn bộ bản ghi Record vào RAM để tra cứu O(1), tránh hàng chục nghìn SELECT trong vòng lặp
    all_existing_recs = db.query(Record).all()
    all_records_by_lk = {}
    fail_record_by_lk = {}
    loi_records_by_lk = {}
    for rec in all_existing_recs:
        rk = chuan_hoa_ma_lk(rec.ma_lk).upper()
        if not rk:
            continue
        all_records_by_lk.setdefault(rk, []).append(rec)
        if rec.type_group == "FAIL" and rk not in fail_record_by_lk:
            fail_record_by_lk[rk] = rec
        elif rec.type_group == "LOI":
            loi_records_by_lk.setdefault(rk, []).append(rec)

    # 3. Quét từng hồ sơ trong CSDL HIS
    for _, row in df_sql.iterrows():
        ma_lk = chuan_hoa_ma_lk(row["MA_LK"]).upper()
        if not ma_lk:
            continue

        # Kiểm tra xem ca này đã được gửi BHYT thành công hay chưa
        is_sent = (ma_lk in sent_keys)
        has_error = (ma_lk in error_map)

        # Dữ liệu đối soát hành chính với cơ chế fallback thông minh nếu bị NaN/nan
        loai_ca_val = row.get("Loại ca")
        if pd.isna(loai_ca_val) or str(loai_ca_val).strip().lower() in ["nan", "", "none"]:
            loai_ca = "Ngoại trú" if str(ma_lk).startswith("TN.") else "Nội trú"
        else:
            loai_ca = str(loai_ca_val).strip()

        ho_ten = str(row.get("Họ tên", ""))
        ma_the = str(row.get("Mã thẻ", ""))
        ten_khoa = str(row.get("Tên khoa", ""))
        ma_y_te = str(row.get("Mã y tế", ""))
        ngay_ra_vien = row.get("Ngày ra viện", None) if not pd.isna(row.get("Ngày ra viện")) else None
        
        tong_tien_val = row.get("Tổng cộng", 0.0)
        try:
            tong_tien = float(tong_tien_val) if not pd.isna(tong_tien_val) else 0.0
        except Exception:
            tong_tien = 0.0
            
        tien_bhyt_val = row.get("Tiền BHYT", 0.0)
        try:
            tien_bhyt = float(tien_bhyt_val) if not pd.isna(tien_bhyt_val) else 0.0
        except Exception:
            tien_bhyt = 0.0

        if is_sent:
            # Quy tắc 4: Tự động chuyển thành RESOLVED cho toàn bộ bản ghi lỗi/fail cũ của ma_lk này
            existing_records = all_records_by_lk.get(ma_lk, [])
            for rec in existing_records:
                if tong_tien > 0:
                    rec.tong_tien = tong_tien
                if tien_bhyt > 0:
                    rec.tien_bhyt = tien_bhyt
                if rec.status != "RESOLVED":
                    rec.status = "RESOLVED"
                    rec.his_unlock_status = "NORMAL" # Reset trạng thái mở khóa khi đã gửi thành công
                    d_cu_str = rec.ngay_doi_soat.strftime('%d/%m/%Y') if rec.ngay_doi_soat else "trước đó"
                    d_moi_str = ngay_doi_soat.strftime('%d/%m/%Y')
                    log_text = f"Hệ thống tự động duyệt: Ca bệnh đã gửi thành công lên cổng BHYT (đối soát ngày {d_moi_str})."
                    if rec.type_group == "LOI" and rec.maloi:
                        log_text += f" Lỗi [{rec.maloi}] (xuất hiện đợt {d_cu_str}) đã được sửa thành công."
                    else:
                        log_text += f" Ca FAIL (đợt {d_cu_str}) đã được khắc phục."
                    log = RecordLog(
                        record_id=rec.id,
                        username="system",
                        action="CHANGE_STATUS",
                        note=log_text
                    )
                    db.add(log)
                    sync_archive_error(db, rec, resolved=True, resolved_by="system", note=log_text)
                elif rec.his_unlock_status == "CLOSED_MONTH":
                    rec.his_unlock_status = "NORMAL"
            stats["sent"] += 1
        else:
            # Chưa gửi thành công:
            if not has_error:
                # Nếu không có tệp listbh đầu vào hoặc listbh rỗng, không đánh dấu FAIL, tránh sai lệch hàng loạt.
                if df_listbh is None or df_listbh.empty:
                    continue
                # Bảo vệ tháng cũ: chỉ đánh dấu FAIL khi tháng ra viện của hồ sơ nằm trong phạm vi tháng của listbh
                if covered_months and isinstance(ngay_ra_vien, datetime.date):
                    if (ngay_ra_vien.year, ngay_ra_vien.month) not in covered_months:
                        continue
                # Không có lỗi chi tiết -> Bản ghi hành chính thuộc nhóm FAIL (IT xử lý)
                type_group = "FAIL"
                
                # Biến cờ đánh dấu nếu ca này từng có lỗi cũ được sửa
                had_previous_active_errors = False
                prev_error_dates = []
                
                if include_errors:
                    existing_loi_records = [
                        r for r in loi_records_by_lk.get(ma_lk, [])
                        if r.status != "RESOLVED"
                    ]
                    if existing_loi_records:
                        had_previous_active_errors = True
                        for loi_rec in existing_loi_records:
                            loi_rec.status = "RESOLVED"
                            d_cu_str = loi_rec.ngay_doi_soat.strftime('%d/%m/%Y') if loi_rec.ngay_doi_soat else "trước đó"
                            prev_error_dates.append(d_cu_str)
                            note_text = f"Đã sửa lỗi cũ (đợt đối soát {d_cu_str}): Lỗi [{loi_rec.maloi}] không còn xuất hiện trong tệp lỗi chi tiết. Ca chuyển sang danh sách FAIL chờ đẩy lại."
                            log = RecordLog(
                                record_id=loi_rec.id,
                                username="system",
                                action="CHANGE_STATUS",
                                note=note_text
                            )
                            db.add(log)
                            sync_archive_error(db, loi_rec, resolved=True, resolved_by="system", note=note_text)
                
                existing_record = fail_record_by_lk.get(ma_lk)
                
                dates_str = ", ".join(sorted(list(set(prev_error_dates))))
                note_val = f"đã sửa lỗi cũ (đợt {dates_str})" if had_previous_active_errors else ""
                
                if existing_record:
                    # Khóa bảo vệ ca đã chốt sổ / IT xử lý tay hoặc ca đã RESOLVED của tháng không nằm trong phạm vi listbh
                    is_manually_closed = (
                        existing_record.his_unlock_status in ("CLOSED_MONTH", "ADMIN_RESOLVED")
                        or "chốt sổ" in (existing_record.note or "").lower()
                    )
                    rec_ym = (
                        (ngay_ra_vien.year, ngay_ra_vien.month)
                        if isinstance(ngay_ra_vien, datetime.date)
                        else None
                    )
                    is_old_resolved = (
                        existing_record.status == "RESOLVED"
                        and not had_previous_active_errors
                        and (
                            is_manually_closed
                            or (rec_ym is not None and rec_ym not in covered_months and rec_ym < ref_ym)
                        )
                    )
                    if is_old_resolved:
                        continue

                    stats["fail"] += 1
                    existing_record.ho_ten = ho_ten
                    existing_record.ma_the = ma_the
                    existing_record.ten_khoa = ten_khoa
                    existing_record.ma_y_te = ma_y_te
                    existing_record.ngay_ra_vien = ngay_ra_vien
                    existing_record.loai_ca = loai_ca
                    existing_record.tong_tien = tong_tien
                    existing_record.tien_bhyt = tien_bhyt
                    existing_record.ngay_doi_soat = ngay_doi_soat
                    if note_val:
                        if existing_record.note and note_val not in existing_record.note:
                            existing_record.note = f"{existing_record.note} | {note_val}".strip(" | ")
                        elif not existing_record.note:
                            existing_record.note = note_val
                    
                    # Nếu ca FAIL này trước đó đã gửi thành công nay bị mở lại
                    if existing_record.status == "RESOLVED":
                        existing_record.status = "PENDING"
                        existing_record.his_unlock_status = "NORMAL"
                        log = RecordLog(
                            record_id=existing_record.id,
                            username="system",
                            action="CHANGE_STATUS",
                            note="He thong tu dong mo lai: Ca benh chua gui duoc cong BHYT"
                        )
                        db.add(log)
                else:
                    stats["fail"] += 1
                    new_rec = Record(
                        ma_lk=ma_lk,
                        ho_ten=ho_ten,
                        ma_the=ma_the,
                        ten_khoa=ten_khoa,
                        ma_y_te=ma_y_te,
                        ngay_ra_vien=ngay_ra_vien,
                        loai_ca=loai_ca,
                        tong_tien=tong_tien,
                        tien_bhyt=tien_bhyt,
                        ngay_doi_soat=ngay_doi_soat,
                        status="PENDING",
                        type_group="FAIL",
                        maloi="",
                        motaloi="",
                        ngay_ra=None,
                        note=note_val
                    )
                    log_entry = RecordLog(
                        username="system",
                        action="CREATE",
                        note=f"Khoi tao doi soat ngay {ngay_doi_soat.strftime('%d/%m/%Y')}. Nhom: FAIL" + (f" ({note_val})" if note_val else "")
                    )
                    new_rec.logs.append(log_entry)
                    db.add(new_rec)
                    fail_record_by_lk[ma_lk] = new_rec
                    all_records_by_lk.setdefault(ma_lk, []).append(new_rec)
            else:
                # Có lỗi chi tiết -> TẠO 1 BẢN GHI RIÊNG BIỆT CHO MỖI DÒNG LỖI!
                # Khi đã có lỗi chi tiết, hồ sơ không còn thuộc định nghĩa FAIL
                # (có trong SQL, chưa có listbh, và chưa có danh sách lỗi).
                existing_fail_records = [
                    r for r in all_records_by_lk.get(ma_lk, [])
                    if r.type_group == "FAIL" and r.status != "RESOLVED"
                ]
                for fail_rec in existing_fail_records:
                    fail_rec.status = "RESOLVED"
                    log = RecordLog(
                        record_id=fail_rec.id,
                        username="system",
                        action="CHANGE_STATUS",
                        note="He thong tu dong dong nhom FAIL: Ho so da co trong danh sach loi chi tiet BHYT"
                    )
                    db.add(log)
 
                # Load tất cả bản ghi LOI đã có của ma_lk này để so khớp mềm dẻo trên bộ nhớ (tránh trùng do hoa thường/khoảng trắng)
                existing_loi_records = loi_records_by_lk.setdefault(ma_lk, [])
 
                if include_errors:
                    # Tự động đóng các bản ghi lỗi cũ không còn xuất hiện trong danh sách lỗi mới
                    for rec in existing_loi_records:
                        if rec.status != "RESOLVED":
                            rec_maloi = str(rec.maloi or "").strip().upper()
                            rec_motaloi = clean_error_desc(str(rec.motaloi or ""))
                            
                            found_in_new = False
                            for err_detail in error_map[ma_lk]:
                                new_maloi = err_detail["maloi"]
                                new_motaloi = err_detail["motaloi"]
                                if rec_maloi == new_maloi and rec_motaloi.lower() == new_motaloi.lower():
                                    found_in_new = True
                                    break
                            
                            if not found_in_new:
                                rec.status = "RESOLVED"
                                d_cu_str = rec.ngay_doi_soat.strftime('%d/%m/%Y') if rec.ngay_doi_soat else "trước đó"
                                new_codes = ", ".join(sorted(list(set([e["maloi"] for e in error_map[ma_lk] if e["maloi"]]))))
                                note_text = f"Đã sửa lần 1: Lỗi [{rec.maloi}] (từ đợt đối soát {d_cu_str}) đã khắc phục. Đợt này phát sinh lỗi mới: [{new_codes}]."
                                log = RecordLog(
                                    record_id=rec.id,
                                    username="system",
                                    action="CHANGE_STATUS",
                                    note=note_text
                                )
                                db.add(log)
                                sync_archive_error(db, rec, resolved=True, resolved_by="system", note=note_text)

                stats["loi"] += 1
                for err_detail in error_map[ma_lk]:
                    maloi = err_detail["maloi"]
                    motaloi = err_detail["motaloi"]
                    ngay_ra = err_detail["ngay_ra"]
                    
                    # A. Tự động thu thập mẫu lỗi mới chưa có trong danh mục hướng dẫn
                    kw = None
                    for k in KEYWORDS:
                        if k in motaloi:
                            kw = k
                            break
                    
                    is_known = False
                    maloi_clean = re.sub(r'[^A-Z0-9]', '', maloi.upper())
                    for ed_code, ed_kw in known_defs:
                        ed_clean = re.sub(r'[^A-Z0-9]', '', str(ed_code or "").upper())
                        if (ed_clean == maloi_clean or ed_clean.startswith(maloi_clean)) and ed_kw == kw:
                            is_known = True
                            break
                            
                    if not is_known and (maloi or kw):
                        new_def = ErrorDefinition(
                            error_code=maloi,
                            keyword=kw,
                            root_cause="Chưa rõ nguyên nhân (Hệ thống tự động quét)",
                            resolution="Chờ phòng IT bổ sung hướng dẫn chi tiết",
                            requires_his_reset=False
                        )
                        db.add(new_def)
                        db.flush()
                        known_defs.add((maloi, kw))

                    # B. Tìm hoặc tạo Record cho dòng lỗi cụ thể này bằng cách so khớp mềm trên bộ nhớ
                    existing_record = None
                    for rec in existing_loi_records:
                        rec_maloi = str(rec.maloi or "").strip().upper()
                        rec_motaloi = clean_error_desc(str(rec.motaloi or ""))
                        if rec_maloi == maloi and rec_motaloi.lower() == motaloi.lower():
                            existing_record = rec
                            # Cập nhật và chuẩn hóa luôn thông tin lỗi trong DB
                            rec.maloi = maloi
                            rec.motaloi = motaloi
                            break
                    
                    if existing_record:
                        existing_record.ho_ten = ho_ten
                        existing_record.ma_the = ma_the
                        existing_record.ten_khoa = ten_khoa
                        existing_record.ma_y_te = ma_y_te
                        existing_record.ngay_ra_vien = ngay_ra_vien
                        existing_record.loai_ca = loai_ca
                        existing_record.tong_tien = tong_tien
                        existing_record.tien_bhyt = tien_bhyt
                        existing_record.ngay_doi_soat = ngay_doi_soat
                        existing_record.type_group = "LOI"
                        
                        if existing_record.status == "RESOLVED":
                            existing_record.status = "PENDING"
                            log = RecordLog(
                                record_id=existing_record.id,
                                username="system",
                                action="CHANGE_STATUS",
                                note="He thong tu dong mo lai: Loi chua duoc khac phuc va chua gui thanh cong"
                            )
                            db.add(log)
                        sync_archive_error(db, existing_record)
                    else:
                        new_rec = Record(
                            ma_lk=ma_lk,
                            ho_ten=ho_ten,
                            ma_the=ma_the,
                            ten_khoa=ten_khoa,
                            ma_y_te=ma_y_te,
                            ngay_ra_vien=ngay_ra_vien,
                            loai_ca=loai_ca,
                            tong_tien=tong_tien,
                            tien_bhyt=tien_bhyt,
                            ngay_doi_soat=ngay_doi_soat,
                            status="PENDING",
                            type_group="LOI",
                            maloi=maloi,
                            motaloi=motaloi,
                            ngay_ra=ngay_ra,
                            note=""
                        )
                        db.add(new_rec)
                        db.flush()
                        
                        # Thêm bản ghi mới vào map bộ nhớ để tránh tạo trùng nếu lặp lại
                        existing_loi_records.append(new_rec)
                        all_records_by_lk.setdefault(ma_lk, []).append(new_rec)
                        
                        log_entry = RecordLog(
                            record_id=new_rec.id,
                            username="system",
                            action="CREATE",
                            note=f"Khoi tao doi soat ngay {ngay_doi_soat.strftime('%d/%m/%Y')}. Nhom: LOI (Ma loi: {maloi})"
                        )
                        db.add(log_entry)
                        sync_archive_error(db, new_rec)

    db.commit()
    return stats
