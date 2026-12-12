import datetime
import re
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from models import Record
from services import his_service, compare_service


def parse_ma_may_error_info(maloi: str, motaloi: str) -> Optional[Dict[str, Any]]:
    """
    Nhận diện bản ghi lỗi liên quan đến Mã máy (MA_MAY) và trích xuất:
    - ma_dich_vu: mã DVKT (nếu có trong MOTALOI)
    - stt: số thứ tự chi tiết sau cụm 'Chi tiết thứ <N>' (nếu có)
    - is_format_error: True nếu là lỗi sai định dạng MA_MAY
    """
    mota_str = str(motaloi or "").strip()
    maloi_str = str(maloi or "").strip()
    combined_upper = f"{maloi_str} {mota_str}".upper()

    if "MA_MAY" not in combined_upper and "MÃ MÁY" not in combined_upper:
        return None

    m_dv = re.search(r"DVKT\s+([0-9A-Za-z._-]+)\s+thuộc", mota_str, re.IGNORECASE)
    if not m_dv:
        m_dv = re.search(r"DVKT\s+([0-9A-Za-z._-]+)", mota_str, re.IGNORECASE)
    ma_dich_vu = m_dv.group(1).strip() if m_dv else ""

    m_stt = re.search(r"Chi\s*tiết\s*thứ\s*(\d+)", mota_str, re.IGNORECASE)
    stt = int(m_stt.group(1)) if m_stt else None

    is_format_error = "KHÔNG ĐÚNG ĐỊNH DẠNG" in combined_upper
    return {
        "ma_dich_vu": ma_dich_vu,
        "stt": stt,
        "is_format_error": is_format_error,
    }


def format_xml_datetime_str(val: Any) -> str:
    """Định dạng chuỗi thời gian XML (YYYYMMDDHHMM[SS] hoặc YYYYMMDD) sang dd/MM/yyyy HH:mm."""
    if val is None:
        return ""
    if isinstance(val, datetime.datetime):
        return val.strftime("%d/%m/%Y %H:%M")
    if isinstance(val, datetime.date):
        return val.strftime("%d/%m/%Y")

    s = str(val).strip()
    if not s or s.lower() in ("nan", "none", "null"):
        return ""
    if "/" in s and len(s) >= 10:
        return s

    digits = "".join(c for c in s if c.isdigit())
    if len(digits) >= 12:
        try:
            dt = datetime.datetime.strptime(digits[:12], "%Y%m%d%H%M")
            return dt.strftime("%d/%m/%Y %H:%M")
        except ValueError:
            pass
    if len(digits) == 8:
        try:
            dt = datetime.datetime.strptime(digits, "%Y%m%d")
            return dt.strftime("%d/%m/%Y")
        except ValueError:
            pass
    return s


def _expand_xml_ma_lk_variants(ma_lk: Any) -> List[str]:
    """
    Sinh các biến thể khóa MA_LK để truy vấn dbo.XML3_CV130 / dbo.XML1_CV130 bằng so sánh '=' (Index Seek).
    Trong XML3_CV130 của HIS, ca cấp cứu nội trú thường lưu hậu tố '_CC' (vd: 26.050164_CC)
    trong khi CheckBHYT chuẩn hóa '/CC' -> ưu tiên '_CC' trước rồi giữ '/CC' làm fallback.
    """
    slash_form = his_service.chuan_hoa_ma_lk(ma_lk).upper()
    if not slash_form:
        return []
    if "/CC" in slash_form:
        underscore_form = slash_form.replace("/CC", "_CC")
        return [underscore_form, slash_form]
    return [slash_form]


def classify_loi_sheet(maloi: str, motaloi: str) -> str:
    """
    Phân loại dòng lỗi cho báo cáo Excel 4 sheet:
    - 'Vi tính': lỗi lệch làm tròn tiền (T_BNCCT, T_BHTT, T_BNTT, T_TONGCHI, THANH_TIEN)
    - 'Lỗi thầu thuốc': lỗi liên quan TT_THAU / MA_THUOC
    - 'Lỗi chung': các lỗi còn lại
    """
    ml_up = str(maloi or "").upper()
    mt_up = str(motaloi or "").upper()

    if "CHƯA ĐÚNG VỚI" in mt_up and any(
        tok in mt_up for tok in ("T_BNCCT", "T_BHTT", "T_BNTT", "T_TONGCHI", "THANH_TIEN")
    ):
        return "Vi tính"

    if "TT_THAU" in ml_up or "MA_THUOC" in ml_up or "TT_THAU" in mt_up or "MA_THUOC" in mt_up:
        return "Lỗi thầu thuốc"

    return "Lỗi chung"


def _row_dict_from_raw(row: tuple) -> Dict[str, Any]:
    stt_raw = row[0]
    try:
        stt_val = int(stt_raw) if stt_raw is not None and str(stt_raw).strip() != "" else None
    except Exception:
        stt_val = None

    ma_lk_sql = str(row[1] or "").strip()
    ma_lk_norm = his_service.chuan_hoa_ma_lk(ma_lk_sql).upper()
    return {
        "STT": stt_val,
        "MA_LK": ma_lk_norm,
        "HO_TEN": str(row[2] or "").strip(),
        "MA_BN": str(row[3] or "").strip(),
        "MA_DICH_VU": str(row[4] or "").strip(),
        "TEN_DICH_VU": str(row[5] or "").strip(),
        "NGAY_YL": format_xml_datetime_str(row[6]),
        "NGAY_TH_YL": format_xml_datetime_str(row[7]),
        "NGAY_KQ": format_xml_datetime_str(row[8]),
        "NGUOI_THUC_HIEN": str(row[9] or "").strip(),
        "TenPhongBan": str(row[10] or "").strip(),
        "MA_MAY": str(row[11] or "").strip(),
    }


def _query_split_xml_and_staff(
    his_conn,
    unique_pairs: List[Tuple[str, str]],
    unique_lks_only: List[str],
    include_non_empty_ma_may: bool,
    log: Callable[[str], None],
) -> List[Dict[str, Any]]:
    """
    Fallback khi XML3_CV130/XML1_CV130 nằm ở CSDL XML riêng (xml_db_config) còn NhanVien/DM_PhongBan nằm ở HIS.
    """
    try:
        from xml_validator_v2.source_adapter import XmlSourceAdapter
        adapter = XmlSourceAdapter()
        xml_conn = adapter.get_connection()
    except Exception as e:
        log(f"Không thể fallback sang CSDL XML riêng: {e}")
        return []

    raw_xml_rows: List[Tuple[Any, ...]] = []
    seen_row_keys = set()
    where_ma_may = "" if include_non_empty_ma_may else "WHERE (x.MA_MAY IS NULL OR LTRIM(RTRIM(x.MA_MAY)) = '')"

    try:
        cur_xml = xml_conn.cursor()
        try:
            for i in range(0, len(unique_pairs), 200):
                chunk = unique_pairs[i:i + 200]
                vals_sql = ", ".join(["(?, ?)"] * len(chunk))
                params = tuple(item for pair in chunk for item in pair)
                sql = f"""
                SELECT
                    x.STT, x.MA_LK, x1.HO_TEN, x1.MA_BN,
                    x.MA_DICH_VU, x.TEN_DICH_VU, x.NGAY_YL, x.NGAY_TH_YL, x.NGAY_KQ,
                    x.NGUOI_THUC_HIEN, x.MA_MAY
                FROM dbo.XML3_CV130 x WITH (NOLOCK)
                JOIN (VALUES {vals_sql}) AS ds (MA_LK, MA_DICH_VU)
                  ON x.MA_LK = ds.MA_LK AND x.MA_DICH_VU = ds.MA_DICH_VU
                LEFT JOIN dbo.XML1_CV130 x1 WITH (NOLOCK) ON x.MA_LK = x1.MA_LK
                {where_ma_may}
                ORDER BY x.MA_LK, x.MA_DICH_VU, x.NGAY_YL, x.STT
                """
                cur_xml.execute(sql, params)
                for r in cur_xml.fetchall():
                    rk = (his_service.chuan_hoa_ma_lk(r[1]).upper(), str(r[4] or "").strip(), str(r[0] or ""))
                    if rk not in seen_row_keys:
                        seen_row_keys.add(rk)
                        raw_xml_rows.append(tuple(r))

            for i in range(0, len(unique_lks_only), 200):
                chunk = unique_lks_only[i:i + 200]
                placeholders = ", ".join(["?"] * len(chunk))
                sql = f"""
                SELECT
                    x.STT, x.MA_LK, x1.HO_TEN, x1.MA_BN,
                    x.MA_DICH_VU, x.TEN_DICH_VU, x.NGAY_YL, x.NGAY_TH_YL, x.NGAY_KQ,
                    x.NGUOI_THUC_HIEN, x.MA_MAY
                FROM dbo.XML3_CV130 x WITH (NOLOCK)
                LEFT JOIN dbo.XML1_CV130 x1 WITH (NOLOCK) ON x.MA_LK = x1.MA_LK
                WHERE x.MA_LK IN ({placeholders})
                ORDER BY x.MA_LK, x.NGAY_YL, x.STT
                """
                cur_xml.execute(sql, tuple(chunk))
                for r in cur_xml.fetchall():
                    rk = (his_service.chuan_hoa_ma_lk(r[1]).upper(), str(r[4] or "").strip(), str(r[0] or ""))
                    if rk not in seen_row_keys:
                        seen_row_keys.add(rk)
                        raw_xml_rows.append(tuple(r))
        finally:
            cur_xml.close()
    finally:
        xml_conn.close()

    ho_chieu_list = list(dict.fromkeys(
        str(r[9] or "").strip() for r in raw_xml_rows if str(r[9] or "").strip()
    ))
    staff_map: Dict[str, Tuple[str, str]] = {}
    if ho_chieu_list:
        cur_his = his_conn.cursor()
        try:
            for i in range(0, len(ho_chieu_list), 200):
                chunk = ho_chieu_list[i:i + 200]
                placeholders = ", ".join(["?"] * len(chunk))
                sql_staff = f"""
                SELECT nv.HoChieu, nv.TenNhanVien, pb.TenPhongBan
                FROM dbo.NhanVien nv WITH (NOLOCK)
                LEFT JOIN dbo.DM_PhongBan pb WITH (NOLOCK) ON nv.PhongBan_ID = pb.PhongBan_Id
                WHERE nv.HoChieu IN ({placeholders})
                """
                cur_his.execute(sql_staff, tuple(chunk))
                for sr in cur_his.fetchall():
                    hc = str(sr[0] or "").strip()
                    if hc:
                        staff_map[hc.upper()] = (str(sr[1] or "").strip(), str(sr[2] or "").strip())
        finally:
            cur_his.close()

    out_rows: List[Dict[str, Any]] = []
    for r in raw_xml_rows:
        hc = str(r[9] or "").strip()
        ten_nv, ten_pb = staff_map.get(hc.upper(), (hc, ""))
        combined_tuple = (r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], ten_nv, ten_pb, r[10])
        out_rows.append(_row_dict_from_raw(combined_tuple))
    return out_rows


def query_ma_may_details_from_his(
    cfg_dict: dict,
    ma_lk_dv_pairs: List[Tuple[str, str]],
    ma_lk_only_list: Optional[List[str]] = None,
    include_non_empty_ma_may: bool = False,
    log_callback: Optional[Callable[[str], None]] = None,
) -> List[Dict[str, Any]]:
    """
    Truy vấn chi tiết dịch vụ & người thực hiện/khoa thực hiện từ XML3_CV130 trên SQL Server HIS (Read-Only).
    XML3_CV130 lưu ca cấp cứu dạng _CC nên truy vấn cả biến thể _CC và /CC fallback;
    kết quả trả về được _row_dict_from_raw() chuẩn hóa về /CC để khớp Record.ma_lk.
    Fallback sang CSDL XML nếu HIS không chứa bảng XML3_CV130.
    """
    def log(msg: str):
        if log_callback:
            try:
                log_callback(msg)
            except Exception:
                pass
        else:
            his_service.safe_print(f"[*] [MaMayLookup] {msg}")

    unique_pairs: List[Tuple[str, str]] = []
    seen_pairs = set()
    for lk, dv in ma_lk_dv_pairs:
        dv_clean = str(dv or "").strip()
        if not dv_clean:
            continue
        for xml_lk in _expand_xml_ma_lk_variants(lk):
            if (xml_lk, dv_clean) not in seen_pairs:
                seen_pairs.add((xml_lk, dv_clean))
                unique_pairs.append((xml_lk, dv_clean))

    unique_lks_only: List[str] = []
    seen_lks = set()
    for lk in (ma_lk_only_list or []):
        for xml_lk in _expand_xml_ma_lk_variants(lk):
            if xml_lk not in seen_lks:
                seen_lks.add(xml_lk)
                unique_lks_only.append(xml_lk)

    if not unique_pairs and not unique_lks_only:
        return []

    conn = his_service.get_conn(cfg_dict)
    rows_out: List[Dict[str, Any]] = []
    seen_row_keys = set()
    where_ma_may = "" if include_non_empty_ma_may else "WHERE (x.MA_MAY IS NULL OR LTRIM(RTRIM(x.MA_MAY)) = '')"

    try:
        cur = conn.cursor()
        try:
            try:
                cur.timeout = his_service.SQL_QUERY_TIMEOUT_SECONDS
            except Exception:
                pass

            for i in range(0, len(unique_pairs), 200):
                chunk = unique_pairs[i:i + 200]
                vals_sql = ", ".join(["(?, ?)"] * len(chunk))
                params = tuple(item for pair in chunk for item in pair)
                sql = f"""
                SELECT
                    x.STT,
                    x.MA_LK,
                    x1.HO_TEN,
                    x1.MA_BN,
                    x.MA_DICH_VU,
                    x.TEN_DICH_VU,
                    x.NGAY_YL,
                    x.NGAY_TH_YL,
                    x.NGAY_KQ,
                    COALESCE(NULLIF(LTRIM(RTRIM(nv.TenNhanVien)), ''), x.NGUOI_THUC_HIEN) AS NGUOI_THUC_HIEN,
                    pb.TenPhongBan,
                    x.MA_MAY
                FROM dbo.XML3_CV130 x WITH (NOLOCK)
                JOIN (VALUES {vals_sql}) AS ds (MA_LK, MA_DICH_VU)
                  ON x.MA_LK = ds.MA_LK
                 AND x.MA_DICH_VU = ds.MA_DICH_VU
                LEFT JOIN dbo.XML1_CV130 x1 WITH (NOLOCK) ON x.MA_LK = x1.MA_LK
                LEFT JOIN dbo.NhanVien nv WITH (NOLOCK) ON x.NGUOI_THUC_HIEN = nv.HoChieu AND x.NGUOI_THUC_HIEN <> ''
                LEFT JOIN dbo.DM_PhongBan pb WITH (NOLOCK) ON nv.PhongBan_ID = pb.PhongBan_Id
                {where_ma_may}
                ORDER BY x.MA_LK, x.MA_DICH_VU, x.NGAY_YL, x.STT
                """
                cur.execute(sql, params)
                for r in cur.fetchall():
                    item = _row_dict_from_raw(tuple(r))
                    rk = (item["MA_LK"], item["MA_DICH_VU"], item["STT"])
                    if rk not in seen_row_keys:
                        seen_row_keys.add(rk)
                        rows_out.append(item)

            for i in range(0, len(unique_lks_only), 200):
                chunk = unique_lks_only[i:i + 200]
                placeholders = ", ".join(["?"] * len(chunk))
                sql_lk_only = f"""
                SELECT
                    x.STT,
                    x.MA_LK,
                    x1.HO_TEN,
                    x1.MA_BN,
                    x.MA_DICH_VU,
                    x.TEN_DICH_VU,
                    x.NGAY_YL,
                    x.NGAY_TH_YL,
                    x.NGAY_KQ,
                    COALESCE(NULLIF(LTRIM(RTRIM(nv.TenNhanVien)), ''), x.NGUOI_THUC_HIEN) AS NGUOI_THUC_HIEN,
                    pb.TenPhongBan,
                    x.MA_MAY
                FROM dbo.XML3_CV130 x WITH (NOLOCK)
                LEFT JOIN dbo.XML1_CV130 x1 WITH (NOLOCK) ON x.MA_LK = x1.MA_LK
                LEFT JOIN dbo.NhanVien nv WITH (NOLOCK) ON x.NGUOI_THUC_HIEN = nv.HoChieu AND x.NGUOI_THUC_HIEN <> ''
                LEFT JOIN dbo.DM_PhongBan pb WITH (NOLOCK) ON nv.PhongBan_ID = pb.PhongBan_Id
                WHERE x.MA_LK IN ({placeholders})
                ORDER BY x.MA_LK, x.NGAY_YL, x.STT
                """
                cur.execute(sql_lk_only, tuple(chunk))
                for r in cur.fetchall():
                    item = _row_dict_from_raw(tuple(r))
                    rk = (item["MA_LK"], item["MA_DICH_VU"], item["STT"])
                    if rk not in seen_row_keys:
                        seen_row_keys.add(rk)
                        rows_out.append(item)

        except Exception as err:
            err_msg = str(err)
            if "Invalid object name" in err_msg and "XML3_CV130" in err_msg:
                log("CSDL HIS không chứa XML3_CV130, chuyển sang truy vấn chéo từ cấu hình CSDL XML...")
                rows_out = _query_split_xml_and_staff(
                    conn, unique_pairs, unique_lks_only, include_non_empty_ma_may, log
                )
            else:
                raise
        finally:
            cur.close()
    finally:
        conn.close()
        his_service.discard_conn(conn)

    return rows_out


def match_lookup_rows_to_records(records: List[Record], lookup_rows: List[Dict[str, Any]]) -> List[Record]:
    """
    Khớp danh sách kết quả tra cứu từ XML3_CV130 vào từng bản ghi Record theo 2 tầng:
    1. Khớp chính xác theo (MA_LK, MA_DICH_VU, STT) hoặc (MA_LK, STT).
    2. Fallback theo thứ tự xuất hiện (MA_LK, MA_DICH_VU) giống logic COUNTIFS + INDEX/MATCH.
    Trả về danh sách các bản ghi Record đã được cập nhật.
    """
    if not records or not lookup_rows:
        return []

    sorted_rows = sorted(
        lookup_rows,
        key=lambda x: (
            str(x.get("MA_LK") or "").upper(),
            str(x.get("MA_DICH_VU") or ""),
            str(x.get("NGAY_YL") or ""),
            int(x.get("STT") or 0),
        ),
    )

    used_indices = set()
    by_lk_dv_stt: Dict[Tuple[str, str, int], List[int]] = {}
    by_lk_stt: Dict[Tuple[str, int], List[int]] = {}
    by_lk_dv: Dict[Tuple[str, str], List[int]] = {}

    for idx, row in enumerate(sorted_rows):
        lk = his_service.chuan_hoa_ma_lk(row.get("MA_LK")).upper()
        dv = str(row.get("MA_DICH_VU") or "").strip()
        stt = row.get("STT")
        if lk and dv:
            by_lk_dv.setdefault((lk, dv), []).append(idx)
        if lk and stt is not None:
            by_lk_stt.setdefault((lk, int(stt)), []).append(idx)
            if dv:
                by_lk_dv_stt.setdefault((lk, dv, int(stt)), []).append(idx)

    parsed_recs = []
    for rec in records:
        info = parse_ma_may_error_info(rec.maloi, rec.motaloi)
        if not info:
            continue
        lk = his_service.chuan_hoa_ma_lk(rec.ma_lk).upper()
        dv = info["ma_dich_vu"] or str(getattr(rec, "ma_dich_vu", "") or "").strip()
        parsed_recs.append((rec, lk, dv, info["stt"], info["is_format_error"]))

    # Ưu tiên khớp các dòng có STT trước, sau đó theo MA_LK, MA_DICH_VU, id
    parsed_recs.sort(key=lambda x: (0 if x[3] is not None else 1, x[1], x[2], x[3] or 0, getattr(x[0], "id", 0) or 0))

    updated_records: List[Record] = []

    def _pick_unused(candidates: List[int], is_format_err: bool) -> Optional[int]:
        # Nếu là lỗi thiếu mã máy (không phải sai định dạng), ưu tiên dòng có MA_MAY rỗng trước
        if not is_format_err:
            for c_idx in candidates:
                if c_idx not in used_indices and not str(sorted_rows[c_idx].get("MA_MAY") or "").strip():
                    return c_idx
        for c_idx in candidates:
            if c_idx not in used_indices:
                return c_idx
        return None

    for rec, lk, dv, stt, is_fmt_err in parsed_recs:
        picked_idx = None

        # Tầng 1: Khớp chính xác theo STT
        if stt is not None:
            if dv:
                picked_idx = _pick_unused(by_lk_dv_stt.get((lk, dv, stt), []), is_fmt_err)
            if picked_idx is None:
                picked_idx = _pick_unused(by_lk_stt.get((lk, stt), []), is_fmt_err)

        # Tầng 2: Fallback theo thứ tự xuất hiện (COUNTIFS)
        if picked_idx is None and dv:
            picked_idx = _pick_unused(by_lk_dv.get((lk, dv), []), is_fmt_err)

        if picked_idx is None:
            continue

        used_indices.add(picked_idx)
        row = sorted_rows[picked_idx]

        rec.ma_dich_vu = row.get("MA_DICH_VU") or dv or ""
        rec.ten_dich_vu = row.get("TEN_DICH_VU") or ""
        rec.ngay_yl = row.get("NGAY_YL") or ""
        rec.ngay_th_yl = row.get("NGAY_TH_YL") or ""
        rec.ngay_kq = row.get("NGAY_KQ") or ""
        rec.nguoi_thuc_hien = row.get("NGUOI_THUC_HIEN") or ""
        rec.khoa_thuc_hien = row.get("TenPhongBan") or ""
        rec.ma_may = row.get("MA_MAY") or ""
        updated_records.append(rec)

    return updated_records


def enrich_ma_may_records(
    db: Session,
    cfg_dict: Optional[dict],
    records: Optional[List[Record]] = None,
    force_refresh: bool = False,
    log_callback: Optional[Callable[[str], None]] = None,
) -> Dict[str, int]:
    """
    Tự động nhận diện các bản ghi lỗi MA_MAY, truy vấn XML3_CV130 từ SQL Server HIS
    và cập nhật TenDichVu, NgayYL, NgayTHYL, NgayKQ, NguoiThucHien, KhoaThucHien, MaMay.
    """
    def log(msg: str):
        if log_callback:
            try:
                log_callback(msg)
            except Exception:
                pass
        else:
            his_service.safe_print(f"[*] [EnrichMaMay] {msg}")

    if records is None:
        records = (
            db.query(Record)
            .filter(Record.type_group == "LOI", Record.status != "RESOLVED")
            .all()
        )

    target_records: List[Record] = []
    pairs: List[Tuple[str, str]] = []
    lks_only: List[str] = []
    include_non_empty = False
    dirty_dv_only = False

    for rec in records:
        info = parse_ma_may_error_info(rec.maloi, rec.motaloi)
        if not info:
            continue
        if info["ma_dich_vu"] and not getattr(rec, "ma_dich_vu", ""):
            rec.ma_dich_vu = info["ma_dich_vu"]
            dirty_dv_only = True

        has_enriched = bool(
            getattr(rec, "ten_dich_vu", "")
            or getattr(rec, "khoa_thuc_hien", "")
            or getattr(rec, "nguoi_thuc_hien", "")
        )
        if not force_refresh and has_enriched:
            continue

        target_records.append(rec)
        if info["is_format_error"]:
            include_non_empty = True
        if info["ma_dich_vu"]:
            pairs.append((rec.ma_lk, info["ma_dich_vu"]))
        else:
            lks_only.append(rec.ma_lk)
            include_non_empty = True

    if not target_records:
        if dirty_dv_only:
            db.commit()
        return {"target_count": 0, "enriched_count": 0, "lookup_rows": 0}

    if not cfg_dict or not cfg_dict.get("server") or not cfg_dict.get("database"):
        if dirty_dv_only:
            db.commit()
        return {"target_count": len(target_records), "enriched_count": 0, "lookup_rows": 0}

    lookup_rows = query_ma_may_details_from_his(
        cfg_dict,
        ma_lk_dv_pairs=pairs,
        ma_lk_only_list=lks_only,
        include_non_empty_ma_may=include_non_empty,
        log_callback=log,
    )
    updated_records = match_lookup_rows_to_records(target_records, lookup_rows)

    for rec in updated_records:
        compare_service.sync_archive_error(
            db,
            rec,
            resolved=(rec.status == "RESOLVED"),
            resolved_by="system",
        )

    if updated_records or dirty_dv_only:
        db.commit()

    log(f"Đã tra cứu tự động thông tin Mã máy cho {len(updated_records)}/{len(target_records)} dòng lỗi ({len(lookup_rows)} dòng từ SQL).")
    return {
        "target_count": len(target_records),
        "enriched_count": len(updated_records),
        "lookup_rows": len(lookup_rows),
    }


def deduplicate_loi_records(records: List[Any]) -> List[Any]:
    """
    Khử trùng danh sách bản ghi lỗi khi xuất Excel mà không làm biến đổi ORM Record gốc trong session.
    Nhóm theo (chuan_hoa_ma_lk(ma_lk).upper(), maloi.upper(), clean_error_desc(motaloi).lower())
    để giữ nguyên các dòng khác 'Chi tiết thứ N' nhưng gộp sạch dòng trùng lặp.
    """
    if not records:
        return []

    grouped: Dict[Tuple[str, str, str], List[Any]] = {}
    for rec in records:
        norm_lk = his_service.chuan_hoa_ma_lk(getattr(rec, "ma_lk", "")).upper()
        norm_maloi = str(getattr(rec, "maloi", "") or "").strip().upper()
        norm_mota_clean = compare_service.clean_error_desc(str(getattr(rec, "motaloi", "") or ""))
        key = (norm_lk, norm_maloi, norm_mota_clean.lower())
        grouped.setdefault(key, []).append(rec)

    deduped: List[Any] = []
    inherit_fields = (
        "ho_ten", "ma_the", "ten_khoa", "loai_ca", "ma_y_te",
        "ngay_ra_vien", "ngay_ra",
        "ma_dich_vu", "ten_dich_vu", "ngay_yl", "ngay_th_yl",
        "ngay_kq", "nguoi_thuc_hien", "khoa_thuc_hien", "ma_may",
        "tong_tien", "tien_bhyt", "status",
    )

    for (norm_lk, norm_maloi, _), rec_list in grouped.items():
        if len(rec_list) > 1:
            rec_list_sorted = sorted(
                rec_list,
                key=lambda r: (
                    1 if (
                        getattr(r, "ten_dich_vu", "")
                        or getattr(r, "khoa_thuc_hien", "")
                        or getattr(r, "nguoi_thuc_hien", "")
                        or getattr(r, "ma_may", "")
                    ) else 0,
                    1 if getattr(r, "status", "") == "PENDING" else 0,
                    1 if getattr(r, "note", "") else 0,
                    getattr(r, "updated_at", None) or datetime.datetime.min,
                    getattr(r, "id", 0) or 0,
                ),
                reverse=True,
            )
        else:
            rec_list_sorted = rec_list

        best = rec_list_sorted[0]
        snapshot_data: Dict[str, Any] = {
            "id": getattr(best, "id", None),
            "ma_lk": norm_lk,
            "maloi": norm_maloi,
            "motaloi": compare_service.clean_error_desc(str(getattr(best, "motaloi", "") or "")),
        }
        for fld in inherit_fields:
            val = getattr(best, fld, None)
            if val in (None, "", 0, 0.0):
                for sib in rec_list_sorted[1:]:
                    sib_val = getattr(sib, fld, None)
                    if sib_val not in (None, "", 0, 0.0):
                        val = sib_val
                        break
            snapshot_data[fld] = val

        notes: List[str] = []
        seen_notes = set()
        for item in rec_list_sorted:
            raw_note = str(getattr(item, "note", "") or "").strip()
            if not raw_note:
                continue
            for part in raw_note.split("|"):
                p = part.strip()
                if p and p not in seen_notes:
                    seen_notes.add(p)
                    notes.append(p)
        snapshot_data["note"] = " | ".join(notes)

        deduped.append(SimpleNamespace(**snapshot_data))

    return deduped


def write_loi_4sheet_excel(
    records: List[Any],
    out_path: str,
    resolve_loai_ca_fn: Optional[Callable[[Any], str]] = None,
) -> None:
    """
    Xuất danh sách lỗi chuẩn hóa 4 sheet (tự động khử trùng lặp đầu ra):
    1. 'Lỗi chung' (17 cột, điền giá trị trực tiếp từ DB đã tra cứu, sắp xếp theo Ngày ra viện -> MA_LK -> Ngày y lệnh)
    2. 'Vi tính' (lỗi lệch làm tròn T_BNCCT/T_BHTT/T_BNTT...)
    3. 'Lỗi thầu thuốc' (lỗi TT_THAU / MA_THUOC)
    4. 'Tra cứu' (11 cột chuẩn script tra cứu XML3_CV130, format Text '@' cho các cột MA_LK, MA_BN, NGAY_YL, NGAY_TH_YL, NGAY_KQ)
    """
    import pandas as pd
    from services import excel_service

    records = deduplicate_loi_records(records)

    def _get_loai_ca(r):
        if resolve_loai_ca_fn:
            return resolve_loai_ca_fn(r)
        val = getattr(r, "loai_ca", "")
        if not val or str(val).strip().lower() in ("nan", "none", ""):
            return "Ngoại trú" if str(getattr(r, "ma_lk", "") or "").startswith("TN.") else "Nội trú"
        return str(val).strip()

    chung_rows = []
    vitinh_rows = []
    thau_rows = []
    tracuu_rows = []
    seen_tracuu = set()

    for r in records:
        loai_ca = _get_loai_ca(r)
        ma_lk = getattr(r, "ma_lk", "") or ""
        ho_ten = getattr(r, "ho_ten", "") or ""
        ma_the = getattr(r, "ma_the", "") or ""
        ten_khoa = getattr(r, "ten_khoa", "") or ""
        ma_y_te = getattr(r, "ma_y_te", "") or ""
        ngay_rv = getattr(r, "ngay_ra_vien", None)
        ngay_ra = getattr(r, "ngay_ra", None)
        maloi = getattr(r, "maloi", "") or ""
        motaloi = getattr(r, "motaloi", "") or ""
        tong_tien = float(getattr(r, "tong_tien", 0.0) or 0.0)
        tien_bhyt = float(getattr(r, "tien_bhyt", 0.0) or 0.0)
        note = getattr(r, "note", "") or ""

        ma_dv = getattr(r, "ma_dich_vu", "") or ""
        ten_dv = getattr(r, "ten_dich_vu", "") or ""
        ngay_yl = getattr(r, "ngay_yl", "") or ""
        ngay_th_yl = getattr(r, "ngay_th_yl", "") or ""
        ngay_kq = getattr(r, "ngay_kq", "") or ""
        nguoi_th = getattr(r, "nguoi_thuc_hien", "") or ""
        khoa_th = getattr(r, "khoa_thuc_hien", "") or ""
        ma_may = getattr(r, "ma_may", "") or ""

        sheet_cat = classify_loi_sheet(maloi, motaloi)
        if sheet_cat == "Vi tính":
            vitinh_rows.append({
                "Loại ca": loai_ca,
                "MA_LK": ma_lk,
                "Họ tên": ho_ten,
                "Mã thẻ": ma_the,
                "Tên khoa": ten_khoa,
                "Mã y tế": ma_y_te,
                "Ngày ra viện": ngay_rv,
                "MALOI": maloi,
                "MOTALOI": motaloi,
                "Tổng tiền": tong_tien,
                "Tiền BHYT": tien_bhyt,
            })
        elif sheet_cat == "Lỗi thầu thuốc":
            thau_rows.append({
                "Loại ca": loai_ca,
                "MA_LK": ma_lk,
                "Họ tên": ho_ten,
                "Mã thẻ": ma_the,
                "Tên khoa": ten_khoa,
                "Mã y tế": ma_y_te,
                "Ngày ra viện": ngay_rv,
                "Ngày ra": ngay_ra,
                "MALOI": maloi,
                "MOTALOI": motaloi,
                "Tổng tiền": tong_tien,
                "Tiền BHYT": tien_bhyt,
                "Ý kiến khoa giải trình": note,
            })
        else:
            chung_rows.append({
                "Loại ca": loai_ca,
                "MA_LK": ma_lk,
                "Họ tên": ho_ten,
                "Mã thẻ": ma_the,
                "Tên khoa": ten_khoa,
                "Mã y tế": ma_y_te,
                "Ngày ra viện": ngay_rv,
                "MALOI": maloi,
                "MOTALOI": motaloi,
                "Tổng tiền": tong_tien,
                "Tiền BHYT": tien_bhyt,
                "Tên dịch vụ": ten_dv,
                "Ngày y lệnh": ngay_yl,
                "Ngày kết quả": ngay_kq,
                "Người thực hiện": nguoi_th,
                "Khoa thực hiện": khoa_th,
                "Ý kiến khoa giải trình": note,
            })

        info_mm = parse_ma_may_error_info(maloi, motaloi)
        if info_mm or ten_dv or khoa_th or nguoi_th:
            ma_dv_val = ma_dv or (info_mm["ma_dich_vu"] if info_mm else "")
            tc_key = (
                ma_lk.upper(),
                ma_dv_val,
                ten_dv,
                ngay_yl,
                ngay_th_yl,
                ngay_kq,
                nguoi_th,
                khoa_th,
                ma_may,
            )
            if tc_key not in seen_tracuu:
                seen_tracuu.add(tc_key)
                tracuu_rows.append({
                    "MA_LK": ma_lk,
                    "HO_TEN": ho_ten,
                    "MA_BN": str(ma_y_te or ""),
                    "MA_DICH_VU": ma_dv_val,
                    "TEN_DICH_VU": ten_dv,
                    "NGAY_YL": ngay_yl,
                    "NGAY_TH_YL": ngay_th_yl,
                    "NGAY_KQ": ngay_kq,
                    "NGUOI_THUC_HIEN": nguoi_th,
                    "TenPhongBan": khoa_th,
                    "MA_MAY": ma_may,
                })

    # Sắp xếp sheet 'Lỗi chung': Ngày ra viện -> MA_LK -> Ngày y lệnh
    def _sort_chung_key(item):
        rv = item["Ngày ra viện"]
        rv_str = rv.strftime("%Y%m%d") if hasattr(rv, "strftime") else str(rv or "99999999")
        return (rv_str, str(item["MA_LK"] or ""), str(item["Ngày y lệnh"] or ""))

    chung_rows.sort(key=_sort_chung_key)
    tracuu_rows.sort(key=lambda x: (str(x["MA_LK"] or ""), str(x["MA_DICH_VU"] or ""), str(x["NGAY_YL"] or "")))

    cols_chung = [
        "Loại ca", "MA_LK", "Họ tên", "Mã thẻ", "Tên khoa", "Mã y tế",
        "Ngày ra viện", "MALOI", "MOTALOI", "Tổng tiền", "Tiền BHYT",
        "Tên dịch vụ", "Ngày y lệnh", "Ngày kết quả", "Người thực hiện",
        "Khoa thực hiện", "Ý kiến khoa giải trình",
    ]
    cols_vitinh = [
        "Loại ca", "MA_LK", "Họ tên", "Mã thẻ", "Tên khoa", "Mã y tế",
        "Ngày ra viện", "MALOI", "MOTALOI", "Tổng tiền", "Tiền BHYT",
    ]
    cols_thau = [
        "Loại ca", "MA_LK", "Họ tên", "Mã thẻ", "Tên khoa", "Mã y tế",
        "Ngày ra viện", "Ngày ra", "MALOI", "MOTALOI", "Tổng tiền",
        "Tiền BHYT", "Ý kiến khoa giải trình",
    ]
    cols_tracuu = [
        "MA_LK", "HO_TEN", "MA_BN", "MA_DICH_VU", "TEN_DICH_VU",
        "NGAY_YL", "NGAY_TH_YL", "NGAY_KQ", "NGUOI_THUC_HIEN", "TenPhongBan", "MA_MAY",
    ]

    df_chung = pd.DataFrame(chung_rows, columns=cols_chung)
    df_vitinh = pd.DataFrame(vitinh_rows, columns=cols_vitinh)
    df_thau = pd.DataFrame(thau_rows, columns=cols_thau)
    df_tracuu = pd.DataFrame(tracuu_rows, columns=cols_tracuu)

    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        df_chung.to_excel(writer, sheet_name="Lỗi chung", index=False)
        df_vitinh.to_excel(writer, sheet_name="Vi tính", index=False)
        df_thau.to_excel(writer, sheet_name="Lỗi thầu thuốc", index=False)
        df_tracuu.to_excel(writer, sheet_name="Tra cứu", index=False)

        for sname in ("Lỗi chung", "Vi tính", "Lỗi thầu thuốc"):
            excel_service.apply_text_format_to_ma_lk_columns(writer.sheets[sname])

        # Sheet 'Tra cứu': khóa định dạng Text '@' cho cột MA_LK (A), MA_BN (C), NGAY_YL (F), NGAY_TH_YL (G), NGAY_KQ (H)
        ws_tc = writer.sheets["Tra cứu"]
        text_cols_tc = {1, 3, 6, 7, 8}  # A, C, F, G, H
        for col_idx in text_cols_tc:
            for row in ws_tc.iter_rows(min_row=2, min_col=col_idx, max_col=col_idx, values_only=False):
                cell = row[0]
                if cell.value is not None:
                    cell.value = str(cell.value)
                cell.number_format = "@"

