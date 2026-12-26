import datetime
import re
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from models import Record
from services import his_service, compare_service


MA_MAY_ERROR_KEYWORDS = (
    "MA_MAY",
    "MÃ MÁY",
    "MA MAY",
    "MAMAY",
    "MÃ THIẾT BỊ",
)

MA_MAY_NON_EMPTY_ERROR_MARKERS = (
    "KHÔNG ĐÚNG ĐỊNH DẠNG",
    "SAI ĐỊNH DẠNG",
    "KHÔNG HỢP LỆ",
    "CHƯA CÓ TRONG DANH MỤC",
    "KHÔNG CÓ TRONG DANH MỤC",
    "KHÔNG TỒN TẠI",
    "HẾT HIỆU LỰC",
    "CHƯA ĐĂNG KÝ",
    "CHƯA ĐƯỢC PHÊ DUYỆT",
    "SAI MÃ MÁY",
    "KHÔNG THUỘC DANH MỤC MÁY",
    "KHÔNG KHỚP",
)


def _is_valid_dv_code(token: str) -> bool:
    """Mã DVKT hợp lệ phải có chữ số và dấu phân tách (vd 01.0281.1510), loại bỏ chữ thường bị bắt nhầm ('ph', 'kh', 'k')."""
    tok = str(token or "").strip()
    if not tok or not any(c.isdigit() for c in tok):
        return False
    return re.fullmatch(r"[0-9A-Za-z]+(?:[._-][0-9A-Za-z]+)+", tok) is not None


def _is_empty_ma_may(val: Any) -> bool:
    s = str(val or "").strip().lower()
    return s in ("", "0", "-", "null", "none", "nan")


def _xml_datetime_sort_key(val: Any) -> str:
    """Chuẩn hóa mốc thời gian (YYYYMMDDHHMM hoặc dd/MM/yyyy HH:mm) thành YYYYMMDDHHMM để sort chuẩn."""
    if val is None:
        return "999999999999"
    if isinstance(val, datetime.datetime):
        return val.strftime("%Y%m%d%H%M")
    if isinstance(val, datetime.date):
        return val.strftime("%Y%m%d0000")

    s = str(val).strip()
    if not s or s.lower() in ("nan", "none", "null"):
        return "999999999999"

    for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
        try:
            dt = datetime.datetime.strptime(s, fmt)
            return dt.strftime("%Y%m%d%H%M")
        except ValueError:
            pass

    digits = "".join(c for c in s if c.isdigit())
    if len(digits) >= 12:
        return digits[:12]
    if len(digits) == 8:
        return f"{digits}0000"
    return "999999999999"


def _normalize_cchn_key(val: Any) -> str:
    """Chuẩn hóa mã CCHN để so khớp không phân biệt hoa thường và đồng nhất 'Ð' (U+00D0) với 'Đ' (U+0110)."""
    return str(val or "").strip().upper().replace("\u00d0", "Đ").replace("\u0110", "Đ")


def _split_cchn_tokens(raw_cchn: Any) -> List[str]:
    """Tách chuỗi nhiều mã CCHN ngăn cách bởi ';', giữ nguyên thứ tự và khử trùng trong cùng 1 chuỗi."""
    s = str(raw_cchn or "").strip()
    if not s:
        return []
    tokens: List[str] = []
    seen = set()
    for part in s.split(";"):
        tok = part.strip()
        if not tok:
            continue
        key = _normalize_cchn_key(tok)
        if key not in seen:
            seen.add(key)
            tokens.append(tok)
    return tokens


def _expand_cchn_query_variants(tokens: List[str]) -> List[str]:
    """Sinh biến thể giữ nguyên và hoán đổi 'Ð' (U+00D0) <-> 'Đ' (U+0110) để truy vấn HoChieu an toàn mọi collation."""
    variants: List[str] = []
    seen = set()
    for tok in tokens:
        for cand in (
            tok,
            tok.replace("\u00d0", "\u0110"),
            tok.replace("\u0110", "\u00d0"),
        ):
            if cand and cand not in seen:
                seen.add(cand)
                variants.append(cand)
    return variants


def _fetch_staff_map_from_his(
    his_conn,
    raw_cchn_values: List[str],
) -> Dict[str, Tuple[str, str]]:
    """
    Truy vấn ánh xạ HoChieu -> (TenNhanVien, TenPhongBan) trên HIS cho danh sách chuỗi CCHN (hỗ trợ ekip nhiều mã ';').
    Khóa trả về được chuẩn hóa qua _normalize_cchn_key() để tránh lệch 'Ð' (U+00D0) vs 'Đ' (U+0110).
    """
    all_tokens: List[str] = []
    seen_norm = set()
    for raw_val in raw_cchn_values:
        for tok in _split_cchn_tokens(raw_val):
            nk = _normalize_cchn_key(tok)
            if nk not in seen_norm:
                seen_norm.add(nk)
                all_tokens.append(tok)

    query_variants = _expand_cchn_query_variants(all_tokens)
    staff_map: Dict[str, Tuple[str, str]] = {}
    if not query_variants:
        return staff_map

    cur_his = his_conn.cursor()
    try:
        try:
            cur_his.timeout = his_service.SQL_QUERY_TIMEOUT_SECONDS
        except Exception:
            pass
        for i in range(0, len(query_variants), 200):
            chunk = query_variants[i:i + 200]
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
                if not hc:
                    continue
                hc_key = _normalize_cchn_key(hc)
                ten_nv_val = str(sr[1] or "").strip()
                ten_pb_val = str(sr[2] or "").strip()
                prev = staff_map.get(hc_key)
                if prev is None:
                    staff_map[hc_key] = (ten_nv_val, ten_pb_val)
                else:
                    prev_nv, prev_pb = prev
                    if not prev_pb and ten_pb_val:
                        staff_map[hc_key] = (ten_nv_val or prev_nv, ten_pb_val)
                    elif not prev_nv and ten_nv_val:
                        staff_map[hc_key] = (ten_nv_val, prev_pb)
    finally:
        cur_his.close()
    return staff_map


def _resolve_ekip_display(
    raw_cchn: Any,
    staff_map: Dict[str, Tuple[str, str]],
) -> Tuple[str, str]:
    """
    Giải mã chuỗi CCHN (1 mã hoặc nhiều mã nối ';') theo Phương án 2:
    - Người thực hiện: nối tên tất cả thành viên trong ekip bằng '; ' (giữ nguyên mã nếu chưa có trong NhanVien).
    - Khoa thực hiện: lấy phòng ban của thành viên đầu tiên trong ekip có dữ liệu TenPhongBan.
    """
    tokens = _split_cchn_tokens(raw_cchn)
    if not tokens:
        return "", ""
    display_names: List[str] = []
    khoa_th = ""
    for tok in tokens:
        info = staff_map.get(_normalize_cchn_key(tok))
        if info:
            ten_nv, ten_pb = info
            display_names.append(ten_nv or tok)
            if not khoa_th and ten_pb:
                khoa_th = ten_pb
        else:
            display_names.append(tok)
    return "; ".join(display_names), khoa_th


def parse_ma_may_error_info(maloi: str, motaloi: str) -> Optional[Dict[str, Any]]:
    """
    Nhận diện bản ghi lỗi liên quan đến Mã máy (MA_MAY) và trích xuất:
    - ma_dich_vu: mã DVKT (nếu có trong MOTALOI)
    - stt: số thứ tự chi tiết sau cụm 'Chi tiết thứ <N>' hoặc 'STT <N>' (nếu có)
    - is_format_error: True nếu lỗi thuộc nhóm bản ghi có sẵn MA_MAY trên XML (sai định dạng/danh mục...)
    """
    mota_str = str(motaloi or "").strip()
    maloi_str = str(maloi or "").strip()
    combined_upper = f"{maloi_str} {mota_str}".upper()

    # Loại trừ các dòng từ Danh sách Hồ sơ cảnh báo (mã 258 không kèm mã DVKT cụ thể -> không tra cứu SQL XML3_CV130)
    if "DS CẢNH BÁO" in combined_upper:
        return None

    if not any(kw in combined_upper for kw in MA_MAY_ERROR_KEYWORDS):
        return None

    ma_dich_vu = ""
    dv_patterns = (
        r"DVKT\s+([0-9A-Za-z._-]+)\s+thuộc",
        r"(?:DVKT|Dịch\s*vụ\s*kỹ\s*thuật|Mã\s*dịch\s*vụ|MA_DICH_VU)\s*[:=\-]?\s*[\[\(]?([0-9A-Za-z._-]+)[\]\)]?",
        r"\b(\d{2}\.\d{3,4}\.\d{3,4}(?:\.[0-9A-Za-z]+)?)\b",
    )
    for pat in dv_patterns:
        for m_dv in re.finditer(pat, mota_str, re.IGNORECASE):
            cand = m_dv.group(1).strip().rstrip(".,;:)]-_")
            if _is_valid_dv_code(cand):
                ma_dich_vu = cand
                break
        if ma_dich_vu:
            break

    if maloi_str.upper() == "258" and not ma_dich_vu:
        return None

    m_stt = re.search(r"Chi\s*tiết\s*thứ\s*(\d+)", mota_str, re.IGNORECASE)
    if not m_stt:
        m_stt = re.search(r"\bSTT\s*[:=]?\s*(\d+)", mota_str, re.IGNORECASE)
    stt = int(m_stt.group(1)) if m_stt else None

    is_format_error = any(marker in combined_upper for marker in MA_MAY_NON_EMPTY_ERROR_MARKERS)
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
    his_cfg: Optional[dict] = None,
    queried_norm_pairs: Optional[set] = None,
) -> List[Dict[str, Any]]:
    """
    Fallback khi XML3_CV130/XML1_CV130 nằm ở CSDL XML riêng (vd: eHospital_ThienHanh_XML)
    còn NhanVien/DM_PhongBan nằm ở HIS (eHospital_ThienHanh).
    Giữ nguyên 1-1 mọi dòng từ XML3_CV130 (không gộp theo STT vì ca Nội trú luôn có STT=0).
    """
    xml_conn = None
    used_his_get_conn = False
    try:
        from xml_validator_v2.source_adapter import XmlSourceAdapter
        adapter = XmlSourceAdapter()
        xml_conn = adapter.get_connection()
    except Exception as e:
        if his_cfg and his_cfg.get("server") and his_cfg.get("database"):
            db_name = str(his_cfg.get("database") or "").strip()
            xml_db = db_name if db_name.upper().endswith("_XML") else f"{db_name}_XML"
            fallback_cfg = dict(his_cfg)
            fallback_cfg["database"] = xml_db
            try:
                log(f"Kết nối cấu hình XML riêng lỗi ({e}), thử kết nối kế thừa từ HIS sang '{xml_db}'...")
                xml_conn = his_service.get_conn(fallback_cfg)
                used_his_get_conn = True
            except Exception as e2:
                log(f"Không thể fallback sang CSDL XML riêng ('{xml_db}'): {e2}")
                return []
        else:
            log(f"Không thể fallback sang CSDL XML riêng: {e}")
            return []

    raw_xml_rows: List[Tuple[Any, ...]] = []
    q_pairs = queried_norm_pairs or set()
    where_ma_may = "" if include_non_empty_ma_may else "WHERE (x.MA_MAY IS NULL OR LTRIM(RTRIM(x.MA_MAY)) = '')"

    try:
        cur_xml = xml_conn.cursor()
        try:
            try:
                cur_xml.timeout = his_service.SQL_QUERY_TIMEOUT_SECONDS
            except Exception:
                pass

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
                OUTER APPLY (
                    SELECT TOP 1 x1_in.HO_TEN, x1_in.MA_BN
                    FROM dbo.XML1_CV130 x1_in WITH (NOLOCK)
                    WHERE x1_in.MA_LK = x.MA_LK
                ) x1
                {where_ma_may}
                ORDER BY x.MA_LK, x.MA_DICH_VU, x.NGAY_YL, x.STT
                """
                cur_xml.execute(sql, params)
                for r in cur_xml.fetchall():
                    raw_xml_rows.append(tuple(r))

            for i in range(0, len(unique_lks_only), 200):
                chunk = unique_lks_only[i:i + 200]
                placeholders = ", ".join(["?"] * len(chunk))
                lk_where_extra = "" if include_non_empty_ma_may else "AND (x.MA_MAY IS NULL OR LTRIM(RTRIM(x.MA_MAY)) = '')"
                sql = f"""
                SELECT
                    x.STT, x.MA_LK, x1.HO_TEN, x1.MA_BN,
                    x.MA_DICH_VU, x.TEN_DICH_VU, x.NGAY_YL, x.NGAY_TH_YL, x.NGAY_KQ,
                    x.NGUOI_THUC_HIEN, x.MA_MAY
                FROM dbo.XML3_CV130 x WITH (NOLOCK)
                OUTER APPLY (
                    SELECT TOP 1 x1_in.HO_TEN, x1_in.MA_BN
                    FROM dbo.XML1_CV130 x1_in WITH (NOLOCK)
                    WHERE x1_in.MA_LK = x.MA_LK
                ) x1
                WHERE x.MA_LK IN ({placeholders})
                {lk_where_extra}
                ORDER BY x.MA_LK, x.NGAY_YL, x.STT
                """
                cur_xml.execute(sql, tuple(chunk))
                for r in cur_xml.fetchall():
                    rt = tuple(r)
                    row_lk = his_service.chuan_hoa_ma_lk(rt[1]).upper()
                    row_dv = str(rt[4] or "").strip()
                    if (row_lk, row_dv) not in q_pairs:
                        raw_xml_rows.append(rt)
        finally:
            cur_xml.close()
    finally:
        xml_conn.close()
        if used_his_get_conn:
            his_service.discard_conn(xml_conn)

    raw_cchn_values = [str(r[9] or "").strip() for r in raw_xml_rows if str(r[9] or "").strip()]
    staff_map = _fetch_staff_map_from_his(his_conn, raw_cchn_values)

    out_rows: List[Dict[str, Any]] = []
    for r in raw_xml_rows:
        ten_nv_joined, ten_pb = _resolve_ekip_display(r[9], staff_map)
        combined_tuple = (r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], ten_nv_joined, ten_pb, r[10])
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
    Truy vấn chi tiết dịch vụ & người thực hiện/khoa thực hiện từ XML3_CV130 trên SQL Server (Read-Only).
    - Mặc định lọc cứng WHERE (x.MA_MAY IS NULL OR LTRIM(RTRIM(x.MA_MAY)) = '') cho nghiệp vụ lỗi thiếu mã máy.
    - XML3_CV130 lưu ca cấp cứu dạng _CC nên truy vấn cả biến thể _CC và /CC fallback;
      kết quả trả về được _row_dict_from_raw() chuẩn hóa về /CC để khớp Record.ma_lk.
    - Dùng OUTER APPLY TOP 1 chống nhân bản JOIN nhưng giữ nguyên 1-1 mọi dòng XML3_CV130
      (tuyệt đối không gộp theo STT vì ca Nội trú luôn có STT=0).
    - Tự động tách ekip nhiều CCHN ngăn cách bởi ';' (chuẩn hóa 'Ð' U+00D0 <-> 'Đ' U+0110) và fallback sang CSDL XML.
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

    queried_norm_pairs = {
        (his_service.chuan_hoa_ma_lk(lk).upper(), dv)
        for lk, dv in unique_pairs
    }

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
                    COALESCE(NULLIF(LTRIM(RTRIM(stf.TenNhanVien)), ''), x.NGUOI_THUC_HIEN) AS NGUOI_THUC_HIEN,
                    stf.TenPhongBan,
                    x.MA_MAY
                FROM dbo.XML3_CV130 x WITH (NOLOCK)
                JOIN (VALUES {vals_sql}) AS ds (MA_LK, MA_DICH_VU)
                  ON x.MA_LK = ds.MA_LK
                 AND x.MA_DICH_VU = ds.MA_DICH_VU
                OUTER APPLY (
                    SELECT TOP 1 x1_in.HO_TEN, x1_in.MA_BN
                    FROM dbo.XML1_CV130 x1_in WITH (NOLOCK)
                    WHERE x1_in.MA_LK = x.MA_LK
                ) x1
                OUTER APPLY (
                    SELECT TOP 1 nv_in.TenNhanVien, pb_in.TenPhongBan
                    FROM dbo.NhanVien nv_in WITH (NOLOCK)
                    LEFT JOIN dbo.DM_PhongBan pb_in WITH (NOLOCK) ON nv_in.PhongBan_ID = pb_in.PhongBan_Id
                    WHERE x.NGUOI_THUC_HIEN <> '' AND nv_in.HoChieu = x.NGUOI_THUC_HIEN
                    ORDER BY CASE WHEN NULLIF(LTRIM(RTRIM(pb_in.TenPhongBan)), '') IS NOT NULL THEN 0 ELSE 1 END, nv_in.TenNhanVien
                ) stf
                {where_ma_may}
                ORDER BY x.MA_LK, x.MA_DICH_VU, x.NGAY_YL, x.STT
                """
                cur.execute(sql, params)
                for r in cur.fetchall():
                    rows_out.append(_row_dict_from_raw(tuple(r)))

            for i in range(0, len(unique_lks_only), 200):
                chunk = unique_lks_only[i:i + 200]
                placeholders = ", ".join(["?"] * len(chunk))
                lk_where_extra = "" if include_non_empty_ma_may else "AND (x.MA_MAY IS NULL OR LTRIM(RTRIM(x.MA_MAY)) = '')"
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
                    COALESCE(NULLIF(LTRIM(RTRIM(stf.TenNhanVien)), ''), x.NGUOI_THUC_HIEN) AS NGUOI_THUC_HIEN,
                    stf.TenPhongBan,
                    x.MA_MAY
                FROM dbo.XML3_CV130 x WITH (NOLOCK)
                OUTER APPLY (
                    SELECT TOP 1 x1_in.HO_TEN, x1_in.MA_BN
                    FROM dbo.XML1_CV130 x1_in WITH (NOLOCK)
                    WHERE x1_in.MA_LK = x.MA_LK
                ) x1
                OUTER APPLY (
                    SELECT TOP 1 nv_in.TenNhanVien, pb_in.TenPhongBan
                    FROM dbo.NhanVien nv_in WITH (NOLOCK)
                    LEFT JOIN dbo.DM_PhongBan pb_in WITH (NOLOCK) ON nv_in.PhongBan_ID = pb_in.PhongBan_Id
                    WHERE x.NGUOI_THUC_HIEN <> '' AND nv_in.HoChieu = x.NGUOI_THUC_HIEN
                    ORDER BY CASE WHEN NULLIF(LTRIM(RTRIM(pb_in.TenPhongBan)), '') IS NOT NULL THEN 0 ELSE 1 END, nv_in.TenNhanVien
                ) stf
                WHERE x.MA_LK IN ({placeholders})
                {lk_where_extra}
                ORDER BY x.MA_LK, x.NGAY_YL, x.STT
                """
                cur.execute(sql_lk_only, tuple(chunk))
                for r in cur.fetchall():
                    item = _row_dict_from_raw(tuple(r))
                    if (item["MA_LK"], item["MA_DICH_VU"]) not in queried_norm_pairs:
                        rows_out.append(item)

            # Bổ sung giải mã ekip nhiều CCHN (ngăn cách ';') hoặc lệch ký tự 'Ð'/'Đ' khi chạy nhánh 1 DB
            rows_needing_ekip = [
                r for r in rows_out
                if (";" in (r.get("NGUOI_THUC_HIEN") or ""))
                or (
                    (r.get("NGUOI_THUC_HIEN") or "")
                    and not (r.get("TenPhongBan") or "")
                    and ("/" in r["NGUOI_THUC_HIEN"] or "-" in r["NGUOI_THUC_HIEN"])
                )
            ]
            if rows_needing_ekip:
                try:
                    staff_map = _fetch_staff_map_from_his(
                        conn, [r["NGUOI_THUC_HIEN"] for r in rows_needing_ekip]
                    )
                    if staff_map:
                        for r in rows_needing_ekip:
                            ten_nv_joined, ten_pb = _resolve_ekip_display(r["NGUOI_THUC_HIEN"], staff_map)
                            if ten_nv_joined:
                                r["NGUOI_THUC_HIEN"] = ten_nv_joined
                            if ten_pb:
                                r["TenPhongBan"] = ten_pb
                except Exception as ekip_err:
                    log(f"Không thể tra cứu bổ sung ekip nhiều CCHN: {ekip_err}")

        except Exception as err:
            err_msg = str(err)
            if "Invalid object name" in err_msg and "XML3_CV130" in err_msg:
                log("CSDL HIS không chứa XML3_CV130, chuyển sang truy vấn chéo từ cấu hình CSDL XML...")
                rows_out = _query_split_xml_and_staff(
                    conn,
                    unique_pairs,
                    unique_lks_only,
                    include_non_empty_ma_may,
                    log,
                    his_cfg=cfg_dict,
                    queried_norm_pairs=queried_norm_pairs,
                )
            else:
                raise
        finally:
            cur.close()
    finally:
        conn.close()
        his_service.discard_conn(conn)

    return rows_out


def match_lookup_rows_to_records(
    records: List[Record],
    lookup_rows: List[Dict[str, Any]],
    already_assigned_records: Optional[List[Record]] = None,
) -> List[Record]:
    """
    Khớp 1-1 chặt chẽ danh sách kết quả tra cứu từ XML3_CV130 vào từng bản ghi Record theo nguyên lý COUNTIFS:
    - 'Chi tiết thứ N' trên Cổng BHYT không trùng với x.STT (ca Nội trú luôn có STT=0 trong XML3_CV130),
      vì vậy khớp tuần tự 1-1 theo thứ tự thời gian (NGAY_YL, NGAY_TH_YL, NGAY_KQ, STT) trong từng cặp (MA_LK, MA_DICH_VU).
    - Lỗi thiếu MA_MAY TUYỆT ĐỐI chỉ khớp dòng có MA_MAY rỗng, không bao giờ bốc dòng đã có MA_MAY hợp lệ.
    - Bản ghi không có MA_DICH_VU: chỉ tra theo (MA_LK, STT) khi STT > 0, không ghép bừa theo MA_LK.
    - Nếu truyền already_assigned_records, giữ chỗ trước cho các dòng SQL đã gắn để tránh gán trùng 1 dòng cho nhiều record.
    Trả về danh sách các bản ghi Record đã được cập nhật.
    """
    if not records or not lookup_rows:
        return []

    sorted_rows = sorted(
        lookup_rows,
        key=lambda x: (
            his_service.chuan_hoa_ma_lk(x.get("MA_LK")).upper(),
            str(x.get("MA_DICH_VU") or "").strip(),
            _xml_datetime_sort_key(x.get("NGAY_YL")),
            _xml_datetime_sort_key(x.get("NGAY_TH_YL")),
            _xml_datetime_sort_key(x.get("NGAY_KQ")),
            int(x.get("STT") or 0),
        ),
    )

    used_indices = set()
    by_lk_stt: Dict[Tuple[str, int], List[int]] = {}
    by_lk_dv: Dict[Tuple[str, str], List[int]] = {}

    for idx, row in enumerate(sorted_rows):
        lk = his_service.chuan_hoa_ma_lk(row.get("MA_LK")).upper()
        dv = str(row.get("MA_DICH_VU") or "").strip()
        stt = row.get("STT")
        if lk and dv:
            by_lk_dv.setdefault((lk, dv), []).append(idx)
        if lk and stt is not None and int(stt) > 0:
            by_lk_stt.setdefault((lk, int(stt)), []).append(idx)

    def _pick_unused(
        candidates: List[int],
        is_format_err: bool,
    ) -> Optional[int]:
        if is_format_err:
            # Lỗi sai định dạng/danh mục: ưu tiên dòng có sẵn MA_MAY trên XML
            for c_idx in candidates:
                if c_idx not in used_indices and not _is_empty_ma_may(sorted_rows[c_idx].get("MA_MAY")):
                    return c_idx
            for c_idx in candidates:
                if c_idx not in used_indices:
                    return c_idx
            return None
        # Lỗi thiếu mã máy: TUYỆT ĐỐI chỉ chọn dòng có MA_MAY rỗng
        for c_idx in candidates:
            if c_idx not in used_indices and _is_empty_ma_may(sorted_rows[c_idx].get("MA_MAY")):
                return c_idx
        return None

    # Giữ chỗ 1-1 cho các bản ghi đã tra cứu từ trước (khi force_refresh=False) để tránh bốc lại dòng SQL cũ
    for prev_rec in (already_assigned_records or []):
        prev_info = parse_ma_may_error_info(prev_rec.maloi, prev_rec.motaloi)
        if not prev_info:
            continue
        p_lk = his_service.chuan_hoa_ma_lk(prev_rec.ma_lk).upper()
        p_dv = (str(getattr(prev_rec, "ma_dich_vu", "") or "").strip() or prev_info["ma_dich_vu"]).strip()
        p_stt = prev_info["stt"]
        p_fmt = prev_info["is_format_error"]

        pool = (
            by_lk_dv.get((p_lk, p_dv), [])
            if (p_lk and p_dv)
            else by_lk_stt.get((p_lk, p_stt), [])
            if (p_lk and p_stt is not None and p_stt > 0)
            else []
        )
        if not pool:
            continue

        p_ngay_yl = str(getattr(prev_rec, "ngay_yl", "") or "").strip()
        p_ten_dv = str(getattr(prev_rec, "ten_dich_vu", "") or "").strip()
        p_nguoi_th = str(getattr(prev_rec, "nguoi_thuc_hien", "") or "").strip()
        p_khoa_th = str(getattr(prev_rec, "khoa_thuc_hien", "") or "").strip()

        matched_prev_idx = None
        for c_idx in pool:
            if c_idx in used_indices:
                continue
            cand = sorted_rows[c_idx]
            if (
                (not p_ngay_yl or str(cand.get("NGAY_YL") or "").strip() == p_ngay_yl)
                and (not p_ten_dv or str(cand.get("TEN_DICH_VU") or "").strip() == p_ten_dv)
                and (not p_nguoi_th or str(cand.get("NGUOI_THUC_HIEN") or "").strip() == p_nguoi_th)
                and (not p_khoa_th or str(cand.get("TenPhongBan") or "").strip() == p_khoa_th)
            ):
                matched_prev_idx = c_idx
                break

        if matched_prev_idx is None:
            matched_prev_idx = _pick_unused(pool, p_fmt)
        if matched_prev_idx is not None:
            used_indices.add(matched_prev_idx)

    parsed_recs = []
    for rec in records:
        info = parse_ma_may_error_info(rec.maloi, rec.motaloi)
        if not info:
            continue
        lk = his_service.chuan_hoa_ma_lk(rec.ma_lk).upper()
        dv = info["ma_dich_vu"] or str(getattr(rec, "ma_dich_vu", "") or "").strip()
        parsed_recs.append((rec, lk, dv, info["stt"], info["is_format_error"]))

    # Sắp xếp ổn định theo (MA_LK, MA_DICH_VU, thứ tự 'Chi tiết thứ N' nếu có, id)
    parsed_recs.sort(key=lambda x: (x[1], x[2], 0 if x[3] is not None else 1, x[3] or 0, getattr(x[0], "id", 0) or 0))

    updated_records: List[Record] = []

    def _assign_match(rec: Record, dv: str, picked_idx: int) -> None:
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

    # Khớp tuần tự 1-1 (COUNTIFS) trong phạm vi từng cặp (MA_LK, MA_DICH_VU)
    for rec, lk, dv, stt, is_fmt_err in parsed_recs:
        if dv:
            candidates = by_lk_dv.get((lk, dv), [])
        elif stt is not None and stt > 0:
            candidates = by_lk_stt.get((lk, stt), [])
        else:
            continue
        if not candidates:
            continue
        picked_idx = _pick_unused(candidates, is_fmt_err)
        if picked_idx is not None:
            _assign_match(rec, dv, picked_idx)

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
    already_assigned_records: List[Record] = []
    pairs: List[Tuple[str, str]] = []
    lks_only: List[str] = []
    dirty_db_state = False

    for rec in records:
        info = parse_ma_may_error_info(rec.maloi, rec.motaloi)
        if not info:
            continue

        parsed_dv = info["ma_dich_vu"]
        if parsed_dv and getattr(rec, "ma_dich_vu", "") != parsed_dv and (
            force_refresh or not getattr(rec, "ma_dich_vu", "")
        ):
            rec.ma_dich_vu = parsed_dv
            dirty_db_state = True

        has_enriched = bool(
            getattr(rec, "ten_dich_vu", "")
            or getattr(rec, "khoa_thuc_hien", "")
            or getattr(rec, "nguoi_thuc_hien", "")
            or getattr(rec, "ma_may", "")
        )
        if not force_refresh and has_enriched:
            already_assigned_records.append(rec)
            continue

        target_records.append(rec)
        dv_for_query = parsed_dv or str(getattr(rec, "ma_dich_vu", "") or "").strip()
        if dv_for_query:
            pairs.append((rec.ma_lk, dv_for_query))
        else:
            lks_only.append(rec.ma_lk)

    if not target_records:
        if dirty_db_state:
            db.commit()
        return {"target_count": 0, "enriched_count": 0, "lookup_rows": 0}

    if not cfg_dict or not cfg_dict.get("server") or not cfg_dict.get("database"):
        if dirty_db_state:
            db.commit()
        return {"target_count": len(target_records), "enriched_count": 0, "lookup_rows": 0}

    cleared_records: List[Record] = []
    if force_refresh:
        for rec in target_records:
            had_value = False
            for fld in (
                "ten_dich_vu",
                "ngay_yl",
                "ngay_th_yl",
                "ngay_kq",
                "nguoi_thuc_hien",
                "khoa_thuc_hien",
                "ma_may",
            ):
                if getattr(rec, fld, ""):
                    setattr(rec, fld, "")
                    dirty_db_state = True
                    had_value = True
            if had_value:
                cleared_records.append(rec)

    need_non_empty = False
    for _rec_check in (target_records + already_assigned_records):
        _info_check = parse_ma_may_error_info(_rec_check.maloi, _rec_check.motaloi)
        if _info_check and _info_check["is_format_error"]:
            need_non_empty = True
            break

    lookup_rows = query_ma_may_details_from_his(
        cfg_dict,
        ma_lk_dv_pairs=pairs,
        ma_lk_only_list=lks_only,
        include_non_empty_ma_may=need_non_empty,
        log_callback=log,
    )
    updated_records = match_lookup_rows_to_records(
        target_records,
        lookup_rows,
        already_assigned_records=already_assigned_records if not force_refresh else None,
    )

    updated_ids = {id(r) for r in updated_records}
    archive_sync_records = list(updated_records) + [r for r in cleared_records if id(r) not in updated_ids]
    for rec in archive_sync_records:
        compare_service.sync_archive_error(
            db,
            rec,
            resolved=(rec.status == "RESOLVED"),
            resolved_by="system",
            overwrite_service_details=force_refresh,
        )

    if updated_records or dirty_db_state:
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
                motaloi,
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
        return (rv_str, str(item["MA_LK"] or ""), _xml_datetime_sort_key(item.get("Ngày y lệnh")))

    chung_rows.sort(key=_sort_chung_key)
    tracuu_rows.sort(key=lambda x: (str(x["MA_LK"] or ""), str(x["MA_DICH_VU"] or ""), _xml_datetime_sort_key(x.get("NGAY_YL"))))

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

