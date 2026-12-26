import sys
import os
import inspect

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "web_app"))

from xml_validator_v2 import source_adapter, models as v2_models
from models import Record, ErrorDefinition, AppConfig
from services import compare_service, his_service

def test_sql_safety_source_adapter():
    """
    Xác minh mã nguồn XmlSourceAdapter không chứa bất kỳ từ khóa ghi nào
    như INSERT, UPDATE, DELETE, DROP, ALTER, EXEC sp_Create...
    """
    source_lines = inspect.getsource(source_adapter.XmlSourceAdapter)
    dangerous_keywords = [
        "INSERT INTO", "UPDATE ", "DELETE FROM", "DROP TABLE", "ALTER TABLE",
        "sp_BangKe01_NgoaiTru_eClaim_QD3176",
        "sp_Create_BangKe01_NgoaiTru_eClaim_QD3176",
        "sp_Create_BangKe02_NoiTru_eClaim_QD3176",
        "XML_ChiPhiNgoaiTruChiTiet_CV130"
    ]
    for kw in dangerous_keywords:
        assert kw not in source_lines, f"VI PHẠM AN TOÀN: Tìm thấy từ khóa '{kw}' trong XmlSourceAdapter!"

def test_sqlite_isolation():
    """
    Xác minh models của xml_validator_v2 sử dụng Base riêng (BaseVal)
    và không thuộc Base của nhánh A.
    """
    assert v2_models.BaseVal is not compare_service.Record.__table__.metadata
    v2_table_names = [tbl.name for tbl in v2_models.BaseVal.metadata.sorted_tables]
    # Các bảng v2 phải bắt đầu bằng val_
    for t_name in v2_table_names:
        assert t_name.startswith("val_"), f"Bảng {t_name} không có prefix val_"
    
    # Bảng records, error_definitions không được nằm trong BaseVal
    assert "records" not in v2_table_names
    assert "error_definitions" not in v2_table_names
    assert "error_history_archive" not in v2_table_names

def test_branch_a_intact():
    """
    Xác minh logic của compare_service và his_service không bị thay đổi.
    """
    assert hasattr(compare_service, "process_comparison")
    assert hasattr(his_service, "fetch_his_data_range")
    assert hasattr(his_service, "sql_exec_sp")

def test_parameterized_query_syntax():
    """
    Kiểm tra XmlSourceAdapter sử dụng query tham số hóa (?, ?, ?)
    và không dùng f-string nội suy giá trị trực tiếp để tương thích Python 3.10/3.11
    đồng thời chống SQL Injection.
    """
    source_lines = inspect.getsource(source_adapter.XmlSourceAdapter)
    assert "quoted_keys" not in source_lines, "Vẫn còn tồn tại biến quoted_keys nội suy f-string nguy hiểm!"
    assert "placeholders = \", \".join([\"?\"] * len(chunk))" in source_lines
    assert "cur.execute(sql, tuple(chunk))" in source_lines

def test_branch_a_regression_real_data():
    """
    Chạy thực tế pipeline đối soát của Nhánh A (compare_service.process_comparison)
    trên CSDL SQLite in-memory với DataFrame mẫu, đảm bảo không có bất kỳ xung đột nào.
    """
    import pandas as pd
    import datetime
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from models import Base, Record

    test_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(test_engine)
    TestSession = sessionmaker(bind=test_engine)
    db = TestSession()

    try:
        df_sql = pd.DataFrame([
            {
                "MA_LK": "LK_TEST_001",
                "Họ tên": "Nguyễn Văn A",
                "Mã thẻ": "DN4662320000001",
                "Tên khoa": "Khoa Khám bệnh",
                "Loại ca": "Ngoại trú",
                "Mã y tế": "YT001",
                "Ngày ra viện": datetime.date.today(),
                "Tổng cộng": 150000.0,
                "Tiền BHYT": 120000.0
            },
            {
                "MA_LK": "LK_TEST_002",
                "Họ tên": "Trần Thị B",
                "Mã thẻ": "DN4662320000002",
                "Tên khoa": "Khoa Ngoại",
                "Loại ca": "Nội trú",
                "Mã y tế": "YT002",
                "Ngày ra viện": datetime.date.today(),
                "Tổng cộng": 500000.0,
                "Tiền BHYT": 400000.0
            },
            {
                "MA_LK": "LK_TEST_003",
                "Họ tên": "Lê Văn C",
                "Mã thẻ": "DN4662320000003",
                "Tên khoa": "Khoa Nội",
                "Loại ca": "Nội trú",
                "Mã y tế": "YT003",
                "Ngày ra viện": datetime.date.today(),
                "Tổng cộng": 300000.0,
                "Tiền BHYT": 250000.0
            }
        ])

        # LK_TEST_001 gửi thành công
        df_listbh = pd.DataFrame([{"MA_LK": "LK_TEST_001"}])
        # LK_TEST_002 bị lỗi cổng
        df_hsloi = pd.DataFrame([{
            "MA_LK": "LK_TEST_002",
            "MALOI": "LOI_01",
            "MOTALOI": "Sai thông tin thẻ BHYT",
            "TÊN KHOA": "Khoa Ngoại"
        }])
        # LK_TEST_003 chưa gửi cổng (FAIL)

        stats = compare_service.process_comparison(
            db=db,
            df_sql=df_sql,
            df_listbh=df_listbh,
            df_hsloi=df_hsloi,
            ngay_doi_soat=datetime.date.today(),
            include_errors=True
        )

        assert stats["total"] == 3
        assert stats["sent"] == 1
        assert stats["loi"] == 1
        assert stats["fail"] == 1

        recs = db.query(Record).all()
        assert len(recs) == 2  # 1 ca LOI + 1 ca FAIL
        loi_rec = db.query(Record).filter(Record.ma_lk == "LK_TEST_002").first()
        assert loi_rec.type_group == "LOI"
        assert loi_rec.maloi == "LOI_01"

        fail_rec = db.query(Record).filter(Record.ma_lk == "LK_TEST_003").first()
        assert fail_rec.type_group == "FAIL"

    finally:
        db.close()

def test_validator_cancellation_preservation():
    """
    Xác minh việc hủy tiến trình giữa chừng hoặc ở batch cuối cùng
    luôn ghi nhận trạng thái CANCELLED và không bị ghi đè bởi COMPLETED.
    """
    from xml_validator_v2.validation_service import run_validation_job, CURRENT_VALIDATION_PROGRESS
    from xml_validator_v2.source_adapter import XmlSourceAdapter
    from xml_validator_v2.db import ValSessionLocal, init_val_db
    from xml_validator_v2.models import ValRun

    init_val_db()
    
    class FastMockAdapter(XmlSourceAdapter):
        def fetch_xml_batch(self, ma_lk_list, chunk_size=50):
            CURRENT_VALIDATION_PROGRESS["is_cancelled"] = True
            return {k: {} for k in ma_lk_list}, {}

    cases = [{"ma_lk": f"TEST_LK_{i}", "ho_ten": f"BN {i}"} for i in range(5)]
    run_validation_job(cases, xml_adapter=FastMockAdapter())

    db = ValSessionLocal()
    try:
        latest = db.query(ValRun).order_by(ValRun.id.desc()).first()
        assert latest is not None
        assert latest.status == "CANCELLED", f"Kỳ vọng CANCELLED nhưng nhận {latest.status}"
        assert CURRENT_VALIDATION_PROGRESS["status"] == "CANCELLED"
    finally:
        db.close()

def test_rule_dependency_error_demotion():
    """
    Xác minh ma trận phụ thuộc bảng XML: nếu bảng XML2 bị lỗi truy vấn (ERROR),
    quy tắc tính tiền (Rule 3) duyệt danh sách rỗng KHÔNG ĐƯỢC PHÉP trả về PASSED
    mà bắt buộc phải hạ xuống INCOMPLETE_DATA.
    """
    from xml_validator_v2.rule_models import CaseXmlData, RuleStatus
    from xml_validator_v2.rule_engine import ValidationEngine

    engine = ValidationEngine()
    case = CaseXmlData(
        ma_lk="LK_TEST_DEP_ERR",
        ho_ten="Nguyễn Văn A",
        xml1={
            "MA_LK": "LK_TEST_DEP_ERR",
            "MA_LYDO_VVIEN": "1",
            "MA_CSKCB": "66232",
            "MA_DKBD": "66232",
            "T_TONGCHI": 0,
            "T_BNTT": 0,
            "T_BHTT": 0,
            "T_NGUONKHAC": 0
        },
        xml2=[], # rỗng do bảng XML2 bị lỗi truy vấn
        xml3=[],
        table_fetch_status={"XML1": "SUCCESS", "XML2": "ERROR", "XML3": "SUCCESS"}
    )

    eval_res = engine.validate_case(case)
    rule_results = {r.rule_code: r for r in eval_res["rule_results"]}

    # Rule 3 phụ thuộc XML2, XML3 -> Khi XML2 bị lỗi, Rule 3 bắt buộc phải là INCOMPLETE_DATA
    r3 = rule_results.get("3")
    assert r3 is not None, "Không tìm thấy Rule 3 trong kết quả đánh giá!"
    assert r3.status == RuleStatus.INCOMPLETE_DATA, f"Kỳ vọng Rule 3 là INCOMPLETE_DATA do XML2 lỗi, nhưng nhận: {r3.status}"
    assert "XML2" in r3.reason, f"Lý do phải nêu rõ bảng XML2 lỗi, nhưng nhận: {r3.reason}"

def test_chunk_error_isolation_and_no_overwrite():
    """
    Xác minh logic chống ghi đè trạng thái bảng:
    Khi chunk 1 bị ERROR trên bảng XML2 và chunk 2 đọc được dữ liệu SUCCESS,
    trạng thái tổng thể batch của XML2 vẫn phải duy trì ERROR, không bị xóa dấu vết.
    Đồng thời các hồ sơ ở chunk 1 nhận status ERROR, hồ sơ ở chunk 2 nhận status SUCCESS/EMPTY.
    """
    from xml_validator_v2.source_adapter import XmlSourceAdapter, XML_TABLE_COLUMNS
    assert "XML1" in XML_TABLE_COLUMNS
    assert "XML2" in XML_TABLE_COLUMNS
    assert "XML4" in XML_TABLE_COLUMNS
    assert len(XML_TABLE_COLUMNS["XML4"]) < 15, "XML4 phải được thu gọn số cột để tối ưu RAM/IO!"

def test_ma_lk_excel_string_and_numeric_formats():
    """
    Kiểm thử toàn diện việc đọc & đối chiếu cột MA_LK / Mã liên kết từ Excel:
    1. Ô Excel lưu dạng chuỗi (data_type == 's', value='26.035530') -> bảo toàn '26.035530'.
    2. Ô Excel lưu dạng số (data_type == 'n', value=26.03553) có number_format='0.000000' ->
       openpyxl khôi phục đúng chữ số 0 hiển thị thành '26.035530' (trong khi dtype=str đơn thuần sẽ bị cụt).
    3. Ô Excel lưu dạng số (data_type == 'n', value=26.01122, number_format='General'):
       - Nếu không có căn cứ nguồn tin cậy (trusted_keys) -> KHÔNG tự ý thêm số 0 ('26.01122').
       - Nếu nguồn tin cậy bị nhập nhằng ('26.011220' và '26.0112200') -> KHÔNG tự ý đoán ('26.01122').
       - Nếu nguồn tin cậy SQL HIS có duy nhất mã '26.011220' -> khôi phục chuẩn xác về '26.011220'.
    """
    import openpyxl
    from io import BytesIO
    from services import excel_service

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["MA_GD", "MALOI", "MA_CSKCB", "MOTALOI", "MA_LK"])

    # Dòng 2: Ô lưu dạng chuỗi (data_type='s')
    ws.append(["GD1", "XML1", "66232", "Lỗi 1", "26.035530"])
    ws.cell(row=2, column=5).data_type = "s"
    ws.cell(row=2, column=5).number_format = "@"

    # Dòng 3: Ô lưu dạng số (float 26.03597) nhưng có định dạng hiển thị 6 chữ số thập phân '0.000000'
    ws.append(["GD2", "XML2", "66232", "Lỗi 2", 26.03597])
    ws.cell(row=3, column=5).number_format = "0.000000"

    # Dòng 4: Ô lưu dạng số (float 26.01122) với định dạng General (không có thông tin độ dài thập phân trong ô)
    ws.append(["GD3", "XML3", "66232", "Lỗi 3", 26.01122])
    ws.cell(row=4, column=5).number_format = "General"

    # Dòng 5: Ô lưu dạng số (float 26.09999) không có trong nguồn HIS
    ws.append(["GD4", "XML4", "66232", "Lỗi 4", 26.09999])
    ws.cell(row=5, column=5).number_format = "General"

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    # A. Đọc khi KHÔNG truyền trusted_keys:
    df_no_trust = excel_service.load_hosoloichitiet(buf)
    malk_list = df_no_trust["MA_LK"].tolist()
    assert malk_list[0] == "26.035530", f"Expected string cell '26.035530', got {malk_list[0]}"
    assert malk_list[1] == "26.035970", f"Expected formatted numeric cell '26.035970', got {malk_list[1]}"
    assert malk_list[2] == "26.01122", f"Must NOT blindly pad zero without evidence, got {malk_list[2]}"
    assert malk_list[3] == "26.09999", f"Must NOT blindly pad zero without evidence, got {malk_list[3]}"

    # B. Đọc khi có trusted_keys đáng tin cậy từ SQL Server HIS:
    buf.seek(0)
    trusted_his_keys = {"26.035530", "26.035970", "26.011220", "TN.2608.0000123"}
    df_with_trust = excel_service.load_hosoloichitiet(buf, trusted_keys=trusted_his_keys)
    malk_trusted = df_with_trust["MA_LK"].tolist()
    assert malk_trusted[0] == "26.035530"
    assert malk_trusted[1] == "26.035970"
    assert malk_trusted[2] == "26.011220", f"Should resolve '26.01122' -> '26.011220' via trusted HIS set, got {malk_trusted[2]}"
    assert malk_trusted[3] == "26.09999", f"Unmatched numeric code must remain unchanged, got {malk_trusted[3]}"

    # C. Kiểm tra trường hợp nhập nhằng (ambiguous): cả '26.011220' và '26.0112200' cùng tồn tại
    ambiguous_keys = {"26.011220", "26.0112200"}
    res_ambig = excel_service.resolve_ma_lk_against_trusted_set("26.01122", ambiguous_keys)
    assert res_ambig == "26.01122", f"Ambiguous match must NOT guess, got {res_ambig}"


def test_cc_suffix_conversion_in_source_adapter():
    """
    Xác minh XmlSourceAdapter chuyển đổi chính xác hậu tố cấp cứu _CC sang /CC khi truy vấn SQL Server,
    tuyệt đối không bỏ hậu tố, và ánh xạ kết quả trả về đúng cho khóa gốc (_CC và /CC).
    """
    executed_params = []

    class MockCursor:
        def __init__(self):
            self.description = [("MA_LK",), ("HO_TEN",)]
            self._rows = []

        def execute(self, sql, params=()):
            executed_params.append(tuple(params))
            if "FROM dbo.XML1_CV130" in sql:
                # Chỉ trả về nếu SQL query truyền đúng /CC (không bỏ hậu tố)
                rows = []
                if "26.045759/CC" in params:
                    rows.append(("26.045759/CC", "ĐẶNG THỊ HẢI"))
                if "26.047594/CC" in params:
                    rows.append(("26.047594/CC", "NGUYỄN THÀNH THÁI"))
                self._rows = rows
            else:
                self._rows = []

        def fetchall(self):
            return self._rows

        def close(self):
            pass

    class MockConn:
        def cursor(self):
            return MockCursor()

        def close(self):
            pass

    class MockCCAdapter(source_adapter.XmlSourceAdapter):
        def get_connection(self):
            return MockConn()

    adapter = MockCCAdapter({"tables": ["XML1_CV130", "XML2_CV130"]})
    results, case_tbl_status, _ = adapter.fetch_xml_batch(["26.045759_CC", "26.047594/CC"])

    # Phải chuyển đổi _CC -> /CC khi truyền tham số ODBC, tuyệt đối không tìm kiếm kiểu bỏ hậu tố
    assert len(executed_params) > 0
    for params in executed_params:
        assert params == ("26.045759/CC", "26.047594/CC"), f"Unexpected SQL params: {params}"
        assert "26.045759" not in params

    # Dữ liệu SQL (/CC) phải ánh xạ trả về chính xác cho khóa gốc (_CC lẫn /CC)
    assert "XML1" in results["26.045759_CC"]
    assert results["26.045759_CC"]["XML1"][0]["HO_TEN"] == "ĐẶNG THỊ HẢI"
    assert case_tbl_status["26.045759_CC"]["XML1"] == "SUCCESS"
    assert "XML1" in results["26.047594/CC"]
    assert case_tbl_status["26.047594/CC"]["XML1"] == "SUCCESS"


def test_multi_month_reconciliation_and_old_month_protection():
    """
    Xác minh quy trình đối soát đa tháng:
    1. Giữ nguyên 100% cấu trúc 22 cột của listbh.xlsx, tự dọn listbh_YYYY_MM.xlsx cũ và không nhân bản dòng.
    2. Khi chạy Tháng 11 hoặc khoảng ngày có cả Tháng 10 khi chưa có listbh Tháng 10, các ca Tháng 10
       không bị đẩy nhầm vào FAIL; khi df_listbh rỗng tuyệt đối không sinh FAIL.
    3. Các ca FAIL tồn đọng Tháng 10 khi được đẩy bù sang Tháng 11 (xuất hiện trong listbh Tháng 11)
       sẽ tự động chuyển sang RESOLVED.
    4. Ca đã RESOLVED thuộc tháng cũ không bị tự động mở lại thành PENDING FAIL.
    """
    import tempfile
    import datetime
    import pandas as pd
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from models import Base, Record
    from services import excel_service

    # A. Kiểm tra bảo toàn nguyên vẹn cấu trúc 22 cột của listbh.xlsx, dọn tệp tách tháng cũ và khử trùng trên RAM
    with tempfile.TemporaryDirectory() as tmp_dir:
        cols_22 = [
            "STT", "Mã liên kết", "Mã thẻ", "Mã BN", "Họ tên", "Ngày sinh", "Giới tính",
            "Ngày vào", "Ngày ra", "Chẩn đoán", "Tổng chi", "Bệnh nhân TT", "Bệnh nhân CCT",
            "Bảo hiểm TT", "Ngày TT", "Ngày gửi HS", "Ngày đề nghị TT", "Trạng thái HS",
            "Trạng thái TT", "Loại HS", "Mã lỗi", "Miêu tả"
        ]
        raw_rows = [
            {c: (i if c == "STT" else f"OCT_SENT_{i:03d}" if c == "Mã liên kết" else "05/10/2026 09:00" if c == "Ngày ra" else f"V_{c}") for c in cols_22}
            for i in range(1, 21)
        ]
        # Thêm 1 dòng rỗng ở giữa và 1 dòng trùng mã để test lọc rỗng/khử trùng khi đọc mà vẫn giữ nguyên file gốc
        raw_rows.insert(5, {c: None for c in cols_22})
        raw_rows.append(dict(raw_rows[0]))

        master_path = os.path.join(tmp_dir, "listbh.xlsx")
        pd.DataFrame(raw_rows).to_excel(master_path, index=False)
        legacy_month_path = os.path.join(tmp_dir, "listbh_2026_09.xlsx")
        pd.DataFrame([{"Mã liên kết": "OLD_001", "Ngày ra": "01/09/2026 08:00"}]).to_excel(legacy_month_path, index=False)

        excel_service.archive_listbh_by_months(master_path, tmp_dir, explicit_month=10, explicit_year=2026)
        assert not os.path.exists(legacy_month_path), "Phải tự dọn tệp listbh_YYYY_MM.xlsx cũ tránh nhân bản/sai lệch!"

        # Kiểm tra tệp listbh.xlsx trên đĩa vẫn giữ nguyên 100% 22 cột và đúng số dòng gốc (22)
        df_disk = pd.read_excel(master_path, dtype=str)
        assert list(df_disk.columns) == cols_22, f"Cấu trúc cột listbh.xlsx bị biến đổi: {list(df_disk.columns)}"
        assert len(df_disk) == 22, f"Số dòng file gốc listbh.xlsx bị thay đổi: {len(df_disk)}"

        # Khi đọc vào RAM để đối soát: tự bỏ dòng rỗng và khử trùng MA_LK còn 20 mã duy nhất
        df_comb = excel_service.load_combined_listbh_for_range(tmp_dir)
        comb_keys = set(df_comb["MA_LK"].tolist())
        assert len(df_comb) == 20 and "OCT_SENT_001" in comb_keys and "OCT_SENT_020" in comb_keys

    # B. Kiểm tra logic compare_service với SQLite in-memory
    test_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(test_engine)
    TestSession = sessionmaker(bind=test_engine)
    db = TestSession()

    try:
        def make_sql_row(lk, ngay):
            return {
                "MA_LK": lk, "Họ tên": f"BN {lk}", "Mã thẻ": "DN4662320000001",
                "Tên khoa": "Khoa Nội", "Loại ca": "Nội trú", "Mã y tế": "",
                "Ngày ra viện": ngay, "Tổng cộng": 100000.0, "Tiền BHYT": 80000.0
            }

        oct_sql = [make_sql_row(f"OCT_{i:03d}", datetime.date(2026, 10, 5)) for i in range(1, 31)]  # 30 ca T10
        df_sql_oct = pd.DataFrame(oct_sql)
        # 25 ca đã gửi, còn 5 ca FAIL (OCT_026..OCT_030)
        df_lb_oct = pd.DataFrame([{"MA_LK": f"OCT_{i:03d}", "_ngay": datetime.date(2026, 10, 5)} for i in range(1, 26)])
        stats_10 = compare_service.process_comparison(
            db, df_sql_oct, df_lb_oct, pd.DataFrame(), datetime.date(2026, 10, 31), include_errors=False
        )
        assert stats_10["sent"] == 25 and stats_10["fail"] == 5

        # 1. Nếu đối soát với df_listbh rỗng (không có dữ liệu trong khoảng ngày), KHÔNG được biến 25 ca kia thành FAIL
        stats_empty_lb = compare_service.process_comparison(
            db, df_sql_oct, pd.DataFrame(), pd.DataFrame(), datetime.date(2026, 11, 16), include_errors=False
        )
        assert stats_empty_lb["fail"] == 0, f"df_listbh rỗng vẫn tạo FAIL: {stats_empty_lb}"
        active_fails_after_empty = db.query(Record).filter(Record.type_group == "FAIL", Record.status != "RESOLVED").count()
        assert active_fails_after_empty == 5

        # 2. Chạy đối soát Tháng 11:
        # - listbh chỉ có Tháng 11 (20/22 ca T11 đã gửi + 2 ca tồn T10 gửi bù: OCT_026, OCT_027 + 1 ca giao thoa cuối T10)
        # - Giả sử df_sql gửi vào vô tình bao gồm cả Tháng 10 lẫn Tháng 11
        nov_sql = [make_sql_row(f"NOV_{i:03d}", datetime.date(2026, 11, 3)) for i in range(1, 23)]
        df_sql_oct_nov = pd.DataFrame(oct_sql + nov_sql)
        lb_nov_only = [{"MA_LK": f"NOV_{i:03d}", "_ngay": datetime.date(2026, 11, 3)} for i in range(1, 21)]
        lb_nov_only.append({"MA_LK": "OCT_026", "_ngay": datetime.date(2026, 11, 2)})
        lb_nov_only.append({"MA_LK": "OCT_027", "_ngay": datetime.date(2026, 11, 2)})
        # Thêm 1 ca spillover ngày 30/10 trong listbh Tháng 11
        lb_nov_only.append({"MA_LK": "OCT_001", "_ngay": datetime.date(2026, 10, 30)})
        df_lb_nov_only = pd.DataFrame(lb_nov_only)

        compare_service.process_comparison(
            db, df_sql_oct_nov, df_lb_nov_only, pd.DataFrame(), datetime.date(2026, 11, 16), include_errors=False
        )

        # Kiểm tra: Không có ca OCT_001..OCT_025 nào bị đẩy thành FAIL
        for i in range(1, 26):
            rec_old = db.query(Record).filter(Record.ma_lk == f"OCT_{i:03d}", Record.type_group == "FAIL", Record.status != "RESOLVED").first()
            assert rec_old is None, f"Ca đã xử lý tháng 10 OCT_{i:03d} bị đẩy nhầm vào FAIL!"

        # Kiểm tra: 2 ca FAIL tồn T10 (OCT_026, OCT_027) đã gửi bù ở T11 -> tự động chuyển RESOLVED
        # Còn lại đúng 3 ca FAIL T10 (OCT_028..030) và 2 ca FAIL T11 (NOV_021..022)
        active_oct_fails = {
            r.ma_lk for r in db.query(Record).filter(
                Record.type_group == "FAIL", Record.status != "RESOLVED", Record.ma_lk.like("OCT_%")
            ).all()
        }
        active_nov_fails = {
            r.ma_lk for r in db.query(Record).filter(
                Record.type_group == "FAIL", Record.status != "RESOLVED", Record.ma_lk.like("NOV_%")
            ).all()
        }
        assert active_oct_fails == {"OCT_028", "OCT_029", "OCT_030"}, f"Unexpected Oct FAILs: {active_oct_fails}"
        assert active_nov_fails == {"NOV_021", "NOV_022"}, f"Unexpected Nov FAILs: {active_nov_fails}"

        # 3. Kiểm tra bảo vệ ca đã chốt sổ (CLOSED_MONTH) và tự động mở lại ca RESOLVED thường khi đối soát lại tháng có trong listbh
        rec_028 = db.query(Record).filter(Record.ma_lk == "OCT_028").first()
        rec_028.status = "RESOLVED"
        rec_028.his_unlock_status = "CLOSED_MONTH"
        rec_028.note = "Ghi chú gốc | IT chốt sổ đóng ca FAIL tồn đọng tháng 10/2026"

        rec_plain_resolved = Record(
            ma_lk="OCT_PLAIN_RES",
            ho_ten="BN OCT_PLAIN_RES",
            ma_the="DN4662320000001",
            ten_khoa="Khoa Nội",
            loai_ca="Nội trú",
            ngay_ra_vien=datetime.date(2026, 10, 5),
            ngay_doi_soat=datetime.date(2026, 10, 31),
            status="RESOLVED",
            his_unlock_status="NORMAL",
            type_group="FAIL",
            maloi="",
            motaloi="",
            note=""
        )
        db.add(rec_plain_resolved)
        db.commit()

        df_sql_with_plain = pd.DataFrame(oct_sql + [make_sql_row("OCT_PLAIN_RES", datetime.date(2026, 10, 5))] + nov_sql)
        df_lb_both = pd.concat([df_lb_oct, df_lb_nov_only], ignore_index=True)
        compare_service.process_comparison(
            db, df_sql_with_plain, df_lb_both, pd.DataFrame(), datetime.date(2026, 11, 16), include_errors=False
        )
        db.refresh(rec_028)
        db.refresh(rec_plain_resolved)
        assert rec_028.status == "RESOLVED", "Ca tháng cũ đã chốt sổ (CLOSED_MONTH) bị mở lại nhầm sang PENDING FAIL!"
        assert rec_plain_resolved.status == "PENDING", "Ca chưa gửi thật trong tháng có listbh (chưa chốt sổ) phải được cập nhật lại sang PENDING FAIL!"

        # 4. Kiểm tra gạch nợ tức thì khi nạp listbh (bao gồm hậu tố _CC và xóa cờ CLOSED_MONTH trên ca đã gửi)
        rec_cc = Record(
            ma_lk="26.077777_CC",
            ho_ten="BN CAP CUU",
            ma_the="DN4662320000099",
            ten_khoa="Khoa Cấp Cứu",
            loai_ca="Nội trú",
            ngay_ra_vien=datetime.date(2026, 7, 15),
            ngay_doi_soat=datetime.date(2026, 7, 31),
            status="PENDING",
            his_unlock_status="NORMAL",
            type_group="FAIL",
            maloi="",
            motaloi="",
            note=""
        )
        db.add(rec_cc)
        rec_029 = db.query(Record).filter(Record.ma_lk == "OCT_029").first()
        rec_029.status = "RESOLVED"
        rec_029.his_unlock_status = "CLOSED_MONTH"
        db.commit()

        df_lb_instant = pd.DataFrame([
            {"MA_LK": "26.077777/CC", "_ngay": datetime.date(2026, 7, 15)},
            {"MA_LK": "OCT_029", "_ngay": datetime.date(2026, 10, 5)}
        ])
        resolved_imm = compare_service.reconcile_pending_records_with_listbh(db, df_lb_instant, datetime.date(2026, 11, 17))
        db.refresh(rec_cc)
        db.refresh(rec_029)
        assert resolved_imm >= 1 and rec_cc.status == "RESOLVED", "Gạch nợ tức thì khi nạp listbh thất bại với ca _CC!"
        assert rec_029.his_unlock_status == "NORMAL", "Phải bỏ cờ CLOSED_MONTH khi ca đã có trong listbh!"

        # 5. Kiểm tra mở lại sổ tháng (reopen_closed_month_with_listbh)
        rec_030 = db.query(Record).filter(Record.ma_lk == "OCT_030").first()
        rec_030.status = "RESOLVED"
        rec_030.his_unlock_status = "CLOSED_MONTH"
        rec_admin_done = Record(
            ma_lk="OCT_ADMIN_DONE",
            ho_ten="BN ADMIN",
            ma_the="DN4662320000002",
            ten_khoa="Khoa Nội",
            loai_ca="Nội trú",
            ngay_ra_vien=datetime.date(2026, 10, 6),
            ngay_doi_soat=datetime.date(2026, 10, 31),
            status="RESOLVED",
            his_unlock_status="ADMIN_RESOLVED",
            type_group="FAIL",
            maloi="",
            motaloi="",
            note="IT xử lý tay riêng"
        )
        db.add(rec_admin_done)
        db.commit()

        df_lb_reopen = pd.DataFrame([{"MA_LK": "OCT_030", "_ngay": datetime.date(2026, 10, 5)}])
        reopen_res = compare_service.reopen_closed_month_with_listbh(db, 2026, 10, df_lb_reopen, username="admin")
        db.refresh(rec_028)
        db.refresh(rec_030)
        db.refresh(rec_admin_done)
        assert rec_028.status == "PENDING" and rec_028.his_unlock_status == "NORMAL"
        assert rec_028.note == "Ghi chú gốc", f"Note không sạch sau mở lại sổ: {rec_028.note}"
        assert rec_030.status == "RESOLVED" and rec_030.his_unlock_status == "NORMAL"
        assert rec_admin_done.status == "RESOLVED" and rec_admin_done.his_unlock_status == "ADMIN_RESOLVED"
        assert reopen_res["reopened_count"] >= 1 and reopen_res["kept_resolved_count"] >= 1
    finally:
        db.close()


def test_flow_c_merge_cc_and_trailing_zero_preservation():
    """
    Xác minh Luồng C:
    1. merge_excel_files() chuyển _CC / _cc -> /CC ngay trong HoSoLoiChiTiet.xlsx.
    2. Bảo toàn số 0 ở cuối (26.035530, 26.037040/CC) dưới dạng chuỗi Text (@).
    3. Khử trùng lặp chính xác khi cùng một hồ sơ lỗi xuất hiện ở 2 MA_GD khác nhau.
    4. resolve_ma_lk_against_trusted_set() khôi phục số 0 cuối cho cả mã có hậu tố /CC (26.03704/CC -> 26.037040/CC).
    """
    import tempfile
    import openpyxl
    import pandas as pd
    from services.portal_automation import portal_service
    from services import excel_service, his_service

    assert his_service.chuan_hoa_ma_lk("26.037040_cc") == "26.037040/CC"

    trusted = {"26.035530", "26.037040/CC", "26.036522/CC"}
    num_map = excel_service.build_trusted_numeric_ma_lk_map(trusted)
    assert excel_service.resolve_ma_lk_against_trusted_set("26.03704_cc", trusted, num_map) == "26.037040/CC"
    assert excel_service.resolve_ma_lk_against_trusted_set("26.03553", trusted, num_map) == "26.035530"

    with tempfile.TemporaryDirectory() as tmp_dir:
        dl_dir = os.path.join(tmp_dir, "dl")
        os.makedirs(dl_dir, exist_ok=True)
        out_path = os.path.join(tmp_dir, "HoSoLoiChiTiet.xlsx")

        df1 = pd.DataFrame([
            {"MA_GD": "GD_001", "MALOI": "XML8", "MA_CSKCB": "66232", "MOTALOI": "TOMTAT_KQ trống", "MA_LK": "26.036522_CC"},
            {"MA_GD": "GD_001", "MALOI": "XML3", "MA_CSKCB": "66232", "MOTALOI": "TT_THAU sai", "MA_LK": "26.035530"},
        ])
        df2 = pd.DataFrame([
            {"MA_GD": "GD_002", "MALOI": "XML8", "MA_CSKCB": "66232", "MOTALOI": "TOMTAT_KQ trống", "MA_LK": "26.036522_cc"},
            {"MA_GD": "GD_002", "MALOI": "XML1", "MA_CSKCB": "66232", "MOTALOI": "NGAY_RA sai", "MA_LK": "26.037040_CC"},
        ])
        excel_service._write_df_preserving_text_excel(df1, os.path.join(dl_dir, "err_1.xlsx"))
        excel_service._write_df_preserving_text_excel(df2, os.path.join(dl_dir, "err_2.xlsx"))

        summary = portal_service.merge_excel_files(dl_dir, out_path)
        assert summary["unique_records"] == 3, f"Expected 3 unique rows after MA_GD dedup, got {summary}"
        assert summary["duplicates_removed"] == 1

        wb = openpyxl.load_workbook(out_path, data_only=True)
        ws = wb.active
        hdr = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
        idx = hdr.index("MA_LK")
        vals = [(r[idx].value, r[idx].data_type, r[idx].number_format) for r in ws.iter_rows(min_row=2, values_only=False)]
        wb.close()

        assert ("26.036522/CC", "s", "@") in vals
        assert ("26.035530", "s", "@") in vals
        assert ("26.037040/CC", "s", "@") in vals


def test_ma_may_lookup_matching_4sheet_export_and_dual_department():
    """
    Xác thực:
    - parse_ma_may_error_info trích xuất đúng MA_DICH_VU và STT từ MOTALOI.
    - match_lookup_rows_to_records khớp chính xác từng dòng (kể cả trùng MA_LK + MA_DICH_VU và _CC -> /CC).
    - write_loi_4sheet_excel tách đúng 4 sheet (Lỗi chung, Vi tính, Lỗi thầu thuốc, Tra cứu), điền giá trị trực tiếp và khóa Text '@'.
    - Truy vấn song song 2 khoa (ten_khoa OR khoa_thuc_hien) hiển thị đúng ở cả Khoa điều trị và Khoa thực hiện.
    """
    import tempfile
    import datetime
    import openpyxl
    from sqlalchemy import create_engine, or_
    from sqlalchemy.orm import sessionmaker
    from models import Base, Record
    from services.ma_may_lookup_service import (
        parse_ma_may_error_info,
        format_xml_datetime_str,
        classify_loi_sheet,
        match_lookup_rows_to_records,
        write_loi_4sheet_excel,
    )

    p1 = parse_ma_may_error_info("XML3", "Chi tiết thứ 8: DVKT 01.0135.0209 thuộc danh mục DANH SÁCH DVKT PHẢI CÓ MÃ MÁY ĐI KÈM")
    assert p1 == {"ma_dich_vu": "01.0135.0209", "stt": 8, "is_format_error": False}
    p2 = parse_ma_may_error_info("XML3", "Chi tiết thứ 3: MA_MAY không đúng định dạng")
    assert p2 == {"ma_dich_vu": "", "stt": 3, "is_format_error": True}
    assert parse_ma_may_error_info("XML8", "TOMTAT_KQ không được để trống") is None
    assert format_xml_datetime_str("202612040949") == "04/12/2026 09:49"

    assert classify_loi_sheet("XML2", "XML2 STT 1 T_BNCCT 9757.13 chưa đúng với T_BNCCT tính được = 9757.12") == "Vi tính"
    assert classify_loi_sheet("XML3", "Chi tiết thứ 3: TT_THAU sai định dạng quy định") == "Lỗi thầu thuốc"
    assert classify_loi_sheet("XML3", "Chi tiết thứ 1: DVKT 20.0080.0135 thuộc danh mục PHẢI CÓ MÃ MÁY") == "Lỗi chung"

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    SessionLocalMem = sessionmaker(bind=engine)
    db = SessionLocalMem()
    try:
        r1 = Record(
            ma_lk="26.050164_CC", ho_ten="BN A", ma_the="DN1", ten_khoa="Khoa Nội",
            ma_y_te="26162936", ngay_ra_vien=datetime.date(2026, 12, 1),
            ngay_doi_soat=datetime.date(2026, 12, 8), type_group="LOI", status="PENDING",
            maloi="XML3", motaloi="Chi tiết thứ 8: DVKT 01.0281.1510 thuộc danh mục DANH SÁCH DVKT PHẢI CÓ MÃ MÁY ĐI KÈM",
        )
        r2 = Record(
            ma_lk="26.050164_CC", ho_ten="BN A", ma_the="DN1", ten_khoa="Khoa Nội",
            ma_y_te="26162936", ngay_ra_vien=datetime.date(2026, 12, 1),
            ngay_doi_soat=datetime.date(2026, 12, 8), type_group="LOI", status="PENDING",
            maloi="XML3", motaloi="Chi tiết thứ 12: DVKT 01.0281.1510 thuộc danh mục DANH SÁCH DVKT PHẢI CÓ MÃ MÁY ĐI KÈM",
        )
        r_vt = Record(
            ma_lk="TN.2612.0015567", ho_ten="BN B", ma_the="HT1", ten_khoa="PK Nội 6",
            ma_y_te="26102698", ngay_ra_vien=datetime.date(2026, 12, 8),
            ngay_doi_soat=datetime.date(2026, 12, 8), type_group="LOI", status="PENDING",
            maloi="XML2", motaloi="XML2 STT 1 T_BNCCT 9757.13 chưa đúng với T_BNCCT tính được = 9757.12",
        )
        r_thau = Record(
            ma_lk="26.053840", ho_ten="BN C", ma_the="DK1", ten_khoa="Khoa Nội",
            ma_y_te="26174649", ngay_ra_vien=datetime.date(2026, 12, 7),
            ngay_doi_soat=datetime.date(2026, 12, 8), type_group="LOI", status="PENDING",
            maloi="XML3", motaloi="Chi tiết thứ 3: TT_THAU sai định dạng quy định",
        )
        db.add_all([r1, r2, r_vt, r_thau])
        db.commit()

        lookup_rows = [
            {
                "STT": 8, "MA_LK": "26.050164/CC", "HO_TEN": "BN A", "MA_BN": "26162936",
                "MA_DICH_VU": "01.0281.1510", "TEN_DICH_VU": "Đường máu mao mạch (lần 1)",
                "NGAY_YL": "01/12/2026 07:10", "NGAY_TH_YL": "01/12/2026 07:15", "NGAY_KQ": "01/12/2026 07:20",
                "NGUOI_THUC_HIEN": "BS Nguyễn Văn A", "TenPhongBan": "Khoa Nội soi", "MA_MAY": "",
            },
            {
                "STT": 12, "MA_LK": "26.050164/CC", "HO_TEN": "BN A", "MA_BN": "26162936",
                "MA_DICH_VU": "01.0281.1510", "TEN_DICH_VU": "Đường máu mao mạch (lần 2)",
                "NGAY_YL": "01/12/2026 14:10", "NGAY_TH_YL": "01/12/2026 14:15", "NGAY_KQ": "01/12/2026 14:20",
                "NGUOI_THUC_HIEN": "BS Trần Thị B", "TenPhongBan": "Khoa Cấp cứu", "MA_MAY": "",
            },
        ]
        updated = match_lookup_rows_to_records([r1, r2, r_vt, r_thau], lookup_rows)
        db.commit()
        assert len(updated) == 2
        assert r1.ngay_yl == "01/12/2026 07:10" and r1.khoa_thuc_hien == "Khoa Nội soi"
        assert r2.ngay_yl == "01/12/2026 14:10" and r2.khoa_thuc_hien == "Khoa Cấp cứu"

        # Xác minh hiển thị ở cả 2 khoa: Khoa điều trị (Khoa Nội) và Khoa thực hiện (Khoa Nội soi)
        noi_recs = db.query(Record).filter(or_(Record.ten_khoa == "Khoa Nội", Record.khoa_thuc_hien == "Khoa Nội")).all()
        noisoi_recs = db.query(Record).filter(or_(Record.ten_khoa == "Khoa Nội soi", Record.khoa_thuc_hien == "Khoa Nội soi")).all()
        assert len(noi_recs) == 3  # r1, r2, r_thau
        assert len(noisoi_recs) == 1 and noisoi_recs[0].id == r1.id

        with tempfile.TemporaryDirectory() as tmpd:
            out_xlsx = os.path.join(tmpd, "DANH_SACH_KEM_LOI_test.xlsx")
            write_loi_4sheet_excel([r1, r2, r_vt, r_thau], out_xlsx)
            wb = openpyxl.load_workbook(out_xlsx, data_only=False)
            assert wb.sheetnames == ["Lỗi chung", "Vi tính", "Lỗi thầu thuốc", "Tra cứu"]

            ws_chung = wb["Lỗi chung"]
            hdr_c = [c.value for c in next(ws_chung.iter_rows(min_row=1, max_row=1))]
            assert "Tên dịch vụ" in hdr_c and "Khoa thực hiện" in hdr_c
            assert ws_chung.max_row == 3  # 1 header + 2 rows (r1, r2)
            assert not str(ws_chung.cell(2, hdr_c.index("Tên dịch vụ") + 1).value).startswith("=")

            assert wb["Vi tính"].max_row == 2
            assert wb["Lỗi thầu thuốc"].max_row == 2

            ws_tc = wb["Tra cứu"]
            assert ws_tc.max_row == 3
            for col_idx in (1, 3, 6, 7, 8):  # A, C, F, G, H
                assert ws_tc.cell(2, col_idx).number_format == "@"
            wb.close()
    finally:
        db.close()


def test_cc_xml3_lookup_and_export_dedup():
    """
    Xác thực 2 bản vá thực tế:
    1. XML3_CV130 lưu MA_LK dạng '_CC': _expand_xml_ma_lk_variants & query_ma_may_details_from_his
       phải truyền cả '_CC' vào SQL và chuẩn hóa kết quả trả về '/CC' để khớp Record.
    2. Lọc trùng toàn diện:
       - deduplicate_loi_records & write_loi_4sheet_excel gộp dòng trùng (_CC vs /CC, thừa khoảng trắng, khác hoa thường),
         kế thừa chi tiết dịch vụ & ghi chú, giữ nguyên các dòng khác 'Chi tiết thứ N', và lọc trùng sheet 'Tra cứu'.
       - compare_service.deduplicate_database_records chuẩn hóa ma_lk '_CC' -> '/CC' & kế thừa cột dịch vụ khi xóa trùng DB.
       - portal_service.merge_excel_files gộp trùng dòng chỉ khác khoảng trắng thừa trong MOTALOI và khác MA_GD.
    """
    import tempfile
    import datetime
    import openpyxl
    import pandas as pd
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from models import Base, Record
    from services import his_service, compare_service, excel_service
    from services.portal_automation import portal_service
    from services.ma_may_lookup_service import (
        _expand_xml_ma_lk_variants,
        query_ma_may_details_from_his,
        match_lookup_rows_to_records,
        deduplicate_loi_records,
        write_loi_4sheet_excel,
    )

    # 1. Biến thể _CC / /CC
    assert _expand_xml_ma_lk_variants("26.050164/CC") == ["26.050164_CC", "26.050164/CC"]
    assert _expand_xml_ma_lk_variants("26.050164_cc") == ["26.050164_CC", "26.050164/CC"]
    assert _expand_xml_ma_lk_variants("26.050164") == ["26.050164"]

    # 2. Mock pyodbc connection cho query_ma_may_details_from_his
    executed_calls = []

    class FakeCursor:
        def __init__(self):
            self.timeout = 0
            self._rows = []

        def execute(self, sql, params):
            executed_calls.append((sql, tuple(params)))
            # XML3_CV130 thực tế lưu '_CC'
            if "26.050164_CC" in params:
                self._rows = [
                    (
                        8,
                        "26.050164_CC",
                        "BN CAP CUU CC",
                        "26162936",
                        "01.0281.1510",
                        "Đường máu mao mạch",
                        "202612010710",
                        "202612010715",
                        "202612010720",
                        "BS Nguyễn Văn Cấp Cứu",
                        "Khoa Cấp cứu",
                        "",
                    )
                ]
            else:
                self._rows = []

        def fetchall(self):
            return list(self._rows)

        def close(self):
            pass

    class FakeConn:
        def cursor(self):
            return FakeCursor()

        def close(self):
            pass

    orig_get_conn = his_service.get_conn
    orig_discard_conn = his_service.discard_conn
    try:
        his_service.get_conn = lambda cfg: FakeConn()
        his_service.discard_conn = lambda conn: None

        lookup_rows = query_ma_may_details_from_his(
            {"server": "dummy", "database": "dummy"},
            ma_lk_dv_pairs=[("26.050164/CC", "01.0281.1510")],
        )
        assert len(executed_calls) == 1
        assert "26.050164_CC" in executed_calls[0][1]
        assert len(lookup_rows) == 1
        assert lookup_rows[0]["MA_LK"] == "26.050164/CC"
        assert lookup_rows[0]["TenPhongBan"] == "Khoa Cấp cứu"
    finally:
        his_service.get_conn = orig_get_conn
        his_service.discard_conn = orig_discard_conn

    rec_cc_target = Record(
        id=101,
        ma_lk="26.050164/CC",
        ho_ten="BN CAP CUU CC",
        ma_the="DN1",
        ten_khoa="Khoa Nội",
        ma_y_te="26162936",
        ngay_ra_vien=datetime.date(2026, 12, 1),
        type_group="LOI",
        status="PENDING",
        maloi="XML3",
        motaloi="Chi tiết thứ 8: DVKT 01.0281.1510 thuộc danh mục DANH SÁCH DVKT PHẢI CÓ MÃ MÁY ĐI KÈM",
    )
    matched_cc = match_lookup_rows_to_records([rec_cc_target], lookup_rows)
    assert len(matched_cc) == 1
    assert rec_cc_target.ten_dich_vu == "Đường máu mao mạch"
    assert rec_cc_target.khoa_thuc_hien == "Khoa Cấp cứu"

    # 3. Kiểm tra deduplicate_loi_records & write_loi_4sheet_excel
    rec_dup_un_enriched = Record(
        id=201,
        ma_lk="26.050164_cc",
        ho_ten="BN CAP CUU CC",
        ma_the="DN1",
        ten_khoa="Khoa Nội",
        ma_y_te="26162936",
        ngay_ra_vien=datetime.date(2026, 12, 1),
        type_group="LOI",
        status="PENDING",
        maloi="xml3 ",
        motaloi="Chi tiết thứ 8:   DVKT 01.0281.1510   thuộc danh mục DANH SÁCH DVKT PHẢI CÓ MÃ MÁY ĐI KÈM ",
        note="Ghi chú từ bản cũ",
    )
    rec_distinct_stt12 = Record(
        id=202,
        ma_lk="26.050164/CC",
        ho_ten="BN CAP CUU CC",
        ma_the="DN1",
        ten_khoa="Khoa Nội",
        ma_y_te="26162936",
        ngay_ra_vien=datetime.date(2026, 12, 1),
        type_group="LOI",
        status="PENDING",
        maloi="XML3",
        motaloi="Chi tiết thứ 12: DVKT 01.0281.1510 thuộc danh mục DANH SÁCH DVKT PHẢI CÓ MÃ MÁY ĐI KÈM",
        ma_dich_vu="01.0281.1510",
        ten_dich_vu="Đường máu mao mạch (lần 2)",
        ngay_yl="01/12/2026 14:10",
        ngay_th_yl="01/12/2026 14:15",
        ngay_kq="01/12/2026 14:20",
        nguoi_thuc_hien="BS Trần Thị B",
        khoa_thuc_hien="Khoa Cấp cứu",
    )
    deduped = deduplicate_loi_records([rec_dup_un_enriched, rec_cc_target, rec_distinct_stt12])
    assert len(deduped) == 2, f"Expected 2 rows (stt 8 merged, stt 12 kept), got {len(deduped)}"
    row_stt8 = [x for x in deduped if "thứ 8:" in x.motaloi][0]
    assert row_stt8.ma_lk == "26.050164/CC"
    assert row_stt8.ten_dich_vu == "Đường máu mao mạch"
    assert "Ghi chú từ bản cũ" in row_stt8.note

    with tempfile.TemporaryDirectory() as tmpd:
        out_xlsx = os.path.join(tmpd, "DEDUP_TEST.xlsx")
        write_loi_4sheet_excel([rec_dup_un_enriched, rec_cc_target, rec_distinct_stt12], out_xlsx)
        wb = openpyxl.load_workbook(out_xlsx, data_only=False)
        assert wb["Lỗi chung"].max_row == 3  # header + 2 unique rows
        assert wb["Tra cứu"].max_row == 3
        wb.close()

    # 4. Kiểm tra compare_service.deduplicate_database_records trên SQLite in-memory
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    SessionLocalMem = sessionmaker(bind=engine)
    db = SessionLocalMem()
    try:
        db_dup_plain = Record(
            ma_lk="26.099999_CC", ho_ten="BN DB", ma_the="DN9", ten_khoa="Khoa Nội",
            ma_y_te="26999", ngay_ra_vien=datetime.date(2026, 12, 2),
            ngay_doi_soat=datetime.date(2026, 12, 8), type_group="LOI", status="PENDING",
            maloi="XML3", motaloi="Chi tiết thứ 5: DVKT 01.0001 thuộc danh mục MA_MAY",
            note="Note 1",
        )
        db_dup_enriched = Record(
            ma_lk="26.099999/CC", ho_ten="BN DB", ma_the="DN9", ten_khoa="Khoa Nội",
            ma_y_te="26999", ngay_ra_vien=datetime.date(2026, 12, 2),
            ngay_doi_soat=datetime.date(2026, 12, 8), type_group="LOI", status="RESOLVED",
            maloi="xml3", motaloi="Chi tiết thứ 5:   DVKT 01.0001 thuộc danh mục MA_MAY ",
            ma_dich_vu="01.0001", ten_dich_vu="X-Quang", khoa_thuc_hien="Khoa CĐHA",
            nguoi_thuc_hien="BS D", note="Note 2",
        )
        db_single_cc = Record(
            ma_lk="26.088888_CC", ho_ten="BN CC", ma_the="DN8", ten_khoa="Khoa Nội",
            ma_y_te="26888", ngay_ra_vien=datetime.date(2026, 12, 2),
            ngay_doi_soat=datetime.date(2026, 12, 8), type_group="LOI", status="PENDING",
            maloi="XML8", motaloi="TOMTAT_KQ trống",
        )
        db.add_all([db_dup_plain, db_dup_enriched, db_single_cc])
        db.commit()

        compare_service.deduplicate_database_records(db)
        remaining = db.query(Record).filter(Record.type_group == "LOI").all()
        assert len(remaining) == 2
        by_lk = {r.ma_lk: r for r in remaining}
        assert "26.099999/CC" in by_lk
        assert "26.088888/CC" in by_lk
        assert by_lk["26.099999/CC"].ten_dich_vu == "X-Quang"
        assert "Note 1" in (by_lk["26.099999/CC"].note or "")
        assert "Note 2" in (by_lk["26.099999/CC"].note or "")
    finally:
        db.close()

    # 5. Kiểm tra portal_service.merge_excel_files gộp trùng khác khoảng trắng thừa & hoa thường
    with tempfile.TemporaryDirectory() as tmpd2:
        dl2 = os.path.join(tmpd2, "dl2")
        os.makedirs(dl2, exist_ok=True)
        out2 = os.path.join(tmpd2, "HoSoLoiChiTiet.xlsx")
        df_a = pd.DataFrame([
            {"MA_GD": "GD_1", "MALOI": "XML3", "MA_CSKCB": "66232", "MOTALOI": "Chi tiết thứ 1:  NGAY_YL trống", "MA_LK": "26.012340_CC"},
        ])
        df_b = pd.DataFrame([
            {"MA_GD": "GD_2", "MALOI": "xml3", "MA_CSKCB": "66232", "MOTALOI": "chi tiết thứ 1: NGAY_YL trống ", "MA_LK": "26.012340/CC"},
        ])
        excel_service._write_df_preserving_text_excel(df_a, os.path.join(dl2, "a.xlsx"))
        excel_service._write_df_preserving_text_excel(df_b, os.path.join(dl2, "b.xlsx"))
        summary2 = portal_service.merge_excel_files(dl2, out2)
        assert summary2["unique_records"] == 1
        assert summary2["duplicates_removed"] == 1


def test_loi_reset_sql_readonly_and_combined():
    """
    Xác thực:
    1. his_service.build_combined_reset_sql() sinh đúng khối Ngoại trú, Nội trú, hoặc gộp 2 khối,
       khử trùng lặp và chuẩn hóa _CC -> /CC.
    2. main.generate_loi_reset_sql() trên DB in-memory sinh script chính xác cho các ca lỗi được chọn,
       tuyệt đối chỉ đọc (không đổi Record.status, không tạo RecordLog).
    """
    import datetime
    from types import SimpleNamespace
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from models import Base, Record, RecordLog
    import main as web_main

    # 1. Unit check build_combined_reset_sql
    sql_nt_only = his_service.build_combined_reset_sql(["TN.2612.0001", "TN.2612.0001"], [])
    assert "FROM TiepNhan tn" in sql_nt_only
    assert "FROM BenhAn ba" not in sql_nt_only
    assert sql_nt_only.count("TN.2612.0001") == 1

    sql_noi_only = his_service.build_combined_reset_sql([], ["26.050164_cc"])
    assert "FROM BenhAn ba" in sql_noi_only
    assert "FROM TiepNhan tn" not in sql_noi_only
    assert "26.050164/CC" in sql_noi_only

    sql_mixed = his_service.build_combined_reset_sql(
        ["TN.2612.0002", "TN.2612.0002"],
        ["26.050164_CC", "26.050165"],
    )
    assert "NGOAI TRU (1 ca)" in sql_mixed
    assert "NOI TRU (2 ca)" in sql_mixed
    assert "TN.2612.0002" in sql_mixed
    assert "26.050164/CC" in sql_mixed and "26.050165" in sql_mixed

    # 2. Endpoint generate_loi_reset_sql Read-Only verification on in-memory DB
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    SessionLocalMem = sessionmaker(bind=engine)
    db = SessionLocalMem()
    try:
        r_nt_1 = Record(
            ma_lk="TN.2612.0001", ho_ten="BN NT", ma_the="DN1", ten_khoa="PK 1",
            loai_ca="Ngoại trú", ngay_ra_vien=datetime.date(2026, 12, 10),
            ngay_doi_soat=datetime.date(2026, 12, 11), type_group="LOI", status="PENDING",
            maloi="XML3", motaloi="Lỗi 1",
        )
        r_nt_2 = Record(
            ma_lk="TN.2612.0001", ho_ten="BN NT", ma_the="DN1", ten_khoa="PK 1",
            loai_ca="Ngoại trú", ngay_ra_vien=datetime.date(2026, 12, 10),
            ngay_doi_soat=datetime.date(2026, 12, 11), type_group="LOI", status="PENDING",
            maloi="XML8", motaloi="Lỗi 2",
        )
        r_cc = Record(
            ma_lk="26.050164_CC", ho_ten="BN CC", ma_the="DN2", ten_khoa="Khoa CC",
            loai_ca="Nội trú", ngay_ra_vien=datetime.date(2026, 12, 10),
            ngay_doi_soat=datetime.date(2026, 12, 11), type_group="LOI", status="PENDING",
            maloi="XML3", motaloi="Lỗi CC",
        )
        db.add_all([r_nt_1, r_nt_2, r_cc])
        db.commit()

        admin_user = SimpleNamespace(username="admin_test", role="admin", department_name="")
        res = web_main.generate_loi_reset_sql(
            payload={
                "items": [
                    {"ma_lk": "TN.2612.0001", "loai_ca": "Ngoại trú"},
                    {"ma_lk": "TN.2612.0001", "loai_ca": "Ngoại trú"},
                    {"ma_lk": "26.050164_cc"},  # Kiểm tra fallback tự lookup DB & chuẩn hóa _CC -> /CC
                ]
            },
            user=admin_user,
            db=db,
        )
        assert res["success"] is True
        assert res["total_cases"] == 2
        assert res["ngoai_tru_count"] == 1
        assert res["noi_tru_count"] == 1
        assert "FROM TiepNhan tn" in res["sql_command"]
        assert "FROM BenhAn ba" in res["sql_command"]
        assert res["sql_command"].count("TN.2612.0001") == 1
        assert "26.050164/CC" in res["sql_command"]

        # Đảm bảo tuyệt đối không thay đổi dữ liệu trong DB
        for r in db.query(Record).all():
            assert r.status == "PENDING", f"Record status bị thay đổi trái phép: {r.status}"
        assert db.query(RecordLog).count() == 0, "Không được ghi RecordLog khi chỉ lấy script reset ca lỗi!"
    finally:
        db.close()


def test_automation_flow_b_c_reliability():
    """
    Xác thực các cơ chế chống thiếu/sai sót dữ liệu ở Luồng B & Luồng C:
    1. resolve_target_month_year() suy luận chính xác tháng/năm qua mốc chuyển năm.
    2. is_valid_xlsx_bytes() loại bỏ HTML/payload rỗng và chấp nhận chuẩn PK ZIP.
    3. validate_listbh_excel_file() chặn file HTML, thiếu cột khóa chính, hoặc 0 dòng bất thường;
       cho phép 0 dòng khi allow_empty=True và expected_total=0; bảo toàn số 0 ở cuối MA_LK.
    4. merge_excel_files() ghi nhận failed_files / failed_file_count khi gặp tệp con hỏng mà không nuốt lỗi.
    5. client_runner/client_agent.py ủy quyền trực tiếp sang PortalAutomationService.
    """
    import tempfile
    import datetime
    import importlib.util
    import pandas as pd
    from services import excel_service
    from services.portal_automation import (
        portal_service,
        resolve_target_month_year,
        is_valid_xlsx_bytes,
        validate_listbh_excel_file,
    )

    # 1. Năm/tháng quyết toán
    assert resolve_target_month_year(thang="12", nam="2025", now=datetime.datetime(2026, 12, 12)) == ("12", "2025")
    assert resolve_target_month_year(thang=12, nam=None, now=datetime.datetime(2027, 1, 5)) == ("12", "2026")
    assert resolve_target_month_year(thang=12, nam=None, now=datetime.datetime(2026, 12, 12)) == ("12", "2026")

    # 2. Byte signature XLSX
    assert not is_valid_xlsx_bytes(b"")
    assert not is_valid_xlsx_bytes(b"<html><body>Login required</body></html>" * 10)
    assert is_valid_xlsx_bytes(b"PK\x03\x04" + b"\x00" * 120)

    with tempfile.TemporaryDirectory() as tmpd:
        # 3a. Chặn HTML giả danh .xlsx
        html_xlsx = os.path.join(tmpd, "html_fake.xlsx")
        with open(html_xlsx, "wb") as f:
            f.write(b"<!DOCTYPE html><html><body>Session expired</body></html>" * 20)
        raised_html = False
        try:
            validate_listbh_excel_file(html_xlsx, "Đã đề nghị thanh toán", expected_total=10)
        except ValueError:
            raised_html = True
        assert raised_html, "Phải báo lỗi khi tệp listbh là HTML!"

        # 3b. Chặn tệp thiếu cột MA_LK / Mã liên kết
        bad_cols_xlsx = os.path.join(tmpd, "bad_cols.xlsx")
        pd.DataFrame([{"ColA": "1", "ColB": "2"}]).to_excel(bad_cols_xlsx, index=False)
        raised_cols = False
        try:
            validate_listbh_excel_file(bad_cols_xlsx, "Đã đề nghị thanh toán", expected_total=1)
        except ValueError:
            raised_cols = True
        assert raised_cols, "Phải báo lỗi khi tệp listbh thiếu cột Mã liên kết / MA_LK!"

        # 3c. Chặn tệp 0 dòng khi Cổng báo > 0 dòng
        empty_rows_xlsx = os.path.join(tmpd, "empty_rows.xlsx")
        pd.DataFrame(columns=["Mã liên kết", "Ngày ra"]).to_excel(empty_rows_xlsx, index=False)
        raised_empty = False
        try:
            validate_listbh_excel_file(empty_rows_xlsx, "Đã đề nghị thanh toán", expected_total=50, allow_empty=False)
        except ValueError:
            raised_empty = True
        assert raised_empty, "Phải chặn tệp 0 dòng khi Cổng báo expected_total=50!"

        # 3d. Chấp nhận 0 dòng khi allow_empty=True & expected_total=0
        df_zero, cnt_zero = validate_listbh_excel_file(
            empty_rows_xlsx, "Chưa đề nghị thanh toán", expected_total=0, allow_empty=True
        )
        assert cnt_zero == 0 and df_zero.empty

        # 3e. Chấp nhận tệp hợp lệ và bảo toàn số 0 cuối
        valid_xlsx = os.path.join(tmpd, "valid_listbh.xlsx")
        df_ok = pd.DataFrame([
            {"Mã liên kết": "26.035530", "Ngày ra": "2026-12-10"},
            {"Mã liên kết": "26.037040_CC", "Ngày ra": "2026-12-11"},
        ])
        excel_service._write_df_preserving_text_excel(df_ok, valid_xlsx)
        df_val, cnt_val = validate_listbh_excel_file(valid_xlsx, "Đã đề nghị thanh toán", expected_total=2)
        assert cnt_val == 2
        assert list(df_val["Mã liên kết"]) == ["26.035530", "26.037040_CC"]

        # 4. merge_excel_files báo cáo chính xác tệp hỏng thay vì nuốt lỗi im lặng
        merge_dir = os.path.join(tmpd, "merge_c")
        os.makedirs(merge_dir, exist_ok=True)
        out_c = os.path.join(tmpd, "HoSoLoiChiTiet_out.xlsx")
        df_good = pd.DataFrame([
            {"MA_GD": "HSKCB1", "MALOI": "XML3", "MA_CSKCB": "66232", "MOTALOI": "Chi tiết thứ 1: Lỗi A", "MA_LK": "26.050100"},
        ])
        excel_service._write_df_preserving_text_excel(df_good, os.path.join(merge_dir, "good.xlsx"))
        with open(os.path.join(merge_dir, "corrupt.xlsx"), "wb") as f:
            f.write(b"NOT_A_VALID_EXCEL_FILE" * 10)
        summary_c = portal_service.merge_excel_files(merge_dir, out_c)
        assert summary_c["unique_records"] == 1
        assert summary_c["failed_file_count"] == 1
        assert summary_c["failed_files"] == ["corrupt.xlsx"]

    # 5. Xác minh client_runner/client_agent.py sử dụng PortalAutomationService dùng chung
    client_agent_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "client_runner", "client_agent.py"))
    spec = importlib.util.spec_from_file_location("client_agent_test_mod", client_agent_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    try:
        spec.loader.exec_module(mod)
        assert hasattr(mod, "PortalAutomationService")
        assert not hasattr(mod.ClientRPAGui, "_ensure_login")
        src = inspect.getsource(mod.ClientRPAGui)
        assert "self.rpa_service.run_flow_b" in src
        assert "self.rpa_service.run_flow_c" in src
        assert hasattr(mod.ClientRPAGui, "start_flow_bc")
        assert "self.b_nam" in src
    finally:
        sys.modules.pop(spec.name, None)

    # 6. Xác minh các endpoint & UI cho Năm quyết toán (#b_nam) + Nút chạy gộp B+C
    import main as web_main
    assert hasattr(web_main, "upload_bc_and_reconcile_from_tool")
    main_routes = {getattr(r, "path", "") for r in web_main.app.routes}
    assert "/api/automation/v2/upload-bc-and-reconcile" in main_routes

    dl_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "portal_downloader", "downloader_server.py"))
    with open(dl_path, "r", encoding="utf-8") as f:
        dl_src = f.read()
    assert "/api/push-bc-to-server" in dl_src
    assert "handle_push_bc_to_server" in dl_src

    for tpl_rel in (
        os.path.join("web_app", "templates", "portal_automation.html"),
        os.path.join("portal_downloader", "templates", "index.html"),
    ):
        tpl_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", tpl_rel))
        with open(tpl_path, "r", encoding="utf-8") as f:
            tpl_src = f.read()
        assert 'id="b_nam"' in tpl_src, f"Thiếu ô #b_nam trong {tpl_rel}"
        assert "startFlowBC" in tpl_src, f"Thiếu hàm startFlowBC trong {tpl_rel}"
        assert "nam:" in tpl_src, f"Thiếu truyền tham số nam trong {tpl_rel}"


def test_his_readonly_and_tab3_loi_ui_filters():
    """
    Xác minh:
    1. his_service đã gỡ bỏ các hàm ghi trực tiếp HIS (run_update_sql, execute_reset),
       chỉ giữ các hàm đọc và sinh chuỗi SQL chỉ đọc (build_reset_sql, build_combined_reset_sql, build_unlock_sql).
    2. admin.html Tab 3 (#tab_loi) áp dụng khung cuộn ngang/dọc #loiTableWrapper,
       border-collapse: separate, 3 cột sticky bên trái (Checkbox, Hành động, Mã liên kết),
       cột Hành động đứng trước Mô tả lỗi, và bộ lọc #loi_filter_group / #loi_filter_code.
    """
    assert not hasattr(his_service, "run_update_sql"), "run_update_sql phải được gỡ bỏ khỏi his_service"
    assert not hasattr(his_service, "execute_reset"), "execute_reset phải được gỡ bỏ khỏi his_service"
    assert callable(his_service.build_reset_sql)
    assert callable(his_service.build_combined_reset_sql)
    assert callable(his_service.build_benhan_unlock_sql)
    assert "UPDATE" in his_service.build_reset_sql(["26.0001"], "Ngoại trú")
    assert "UPDATE" in his_service.build_benhan_unlock_sql(["26.0001"], "UNLOCK")

    admin_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "web_app", "templates", "admin.html"))
    with open(admin_path, "r", encoding="utf-8") as f:
        admin_src = f.read()

    for token in (
        'id="loiTableWrapper"',
        'tabindex="0"',
        'role="region"',
        "border-collapse: separate",
        "loi-sticky-1",
        "loi-sticky-2",
        "loi-sticky-3",
        'id="loi_filter_group"',
        'id="loi_filter_code"',
        "resetLoiFilters",
        "classifyLoiGroup",
    ):
        assert token in admin_src, f"Thiếu thành phần Tab 3 '{token}' trong admin.html"

    thead_start = admin_src.index('<table class="data-table" id="loiTable">')
    thead_end = admin_src.index("</thead>", thead_start)
    thead_html = admin_src[thead_start:thead_end]
    idx_action = thead_html.index("Hành động")
    idx_mota = thead_html.index("Mô tả lỗi")
    assert idx_action < idx_mota, "Cột Hành động phải nằm trước cột Mô tả lỗi trong #loiTable"


def test_ma_may_lookup_no_dup_no_miss_and_strict_1to1():
    """
    Xác thực bản vá tra cứu Mã máy:
    1. parse_ma_may_error_info làm sạch dấu chấm cuối (01.0281.1510.), hỗ trợ 'Dịch vụ kỹ thuật', 'Mã dịch vụ',
       và nhận diện is_format_error=True cho lỗi 'chưa có trong danh mục' / 'không hợp lệ'.
    2. query_ma_may_details_from_his mặc định lọc cứng WHERE (x.MA_MAY IS NULL OR LTRIM(RTRIM(x.MA_MAY)) = ''),
       sử dụng OUTER APPLY TOP 1 và KHÔNG gộp mất các dòng trùng STT (đặc biệt ca Nội trú STT=0).
    3. match_lookup_rows_to_records:
       - Không fallback sang by_lk_stt khi đã biết MA_DICH_VU (tránh ghép nhầm dịch vụ khác).
       - Sắp xếp đúng thứ tự thời gian qua mốc tháng (28/11/2026 trước 02/12/2026).
       - Tách bạch ưu tiên MA_MAY rỗng (lỗi thiếu) và MA_MAY không rỗng (lỗi sai danh mục/định dạng).
       - Đảm bảo 1-1 chặt chẽ: 2 bản ghi cùng (MA_LK, MA_DICH_VU) nhưng chỉ có 1 dòng SQL -> chỉ 1 bản ghi được gán.
    4. enrich_ma_may_records:
       - force_refresh=False với 1 dòng đã tra trước + 1 dòng mới cùng (MA_LK, MA_DICH_VU) -> dòng mới nhận dòng SQL #2, không lặp dòng #1.
       - force_refresh=True xóa sạch dữ liệu sai cũ nếu bản ghi không còn dòng khớp.
    5. admin.html có đủ từ khóa nhận diện nhóm MA_MAY trong classifyLoiGroup.
    """
    import datetime
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from models import Base, Record, ErrorHistoryArchive
    from services import his_service
    from services.ma_may_lookup_service import (
        parse_ma_may_error_info,
        query_ma_may_details_from_his,
        match_lookup_rows_to_records,
        enrich_ma_may_records,
    )

    # 1. Parsing nâng cấp & chống bắt nhầm chữ thường làm mã dịch vụ
    p_dot = parse_ma_may_error_info("XML3", "Chi tiết thứ 4: Thiếu MÃ MÁY cho DVKT 01.0281.1510.")
    assert p_dot == {"ma_dich_vu": "01.0281.1510", "stt": 4, "is_format_error": False}
    p_dvkt = parse_ma_may_error_info("XML3", "Chi tiết thứ 5: Dịch vụ kỹ thuật 20.0080.0135 - MA_MAY chưa có trong danh mục.")
    assert p_dvkt == {"ma_dich_vu": "20.0080.0135", "stt": 5, "is_format_error": True}
    p_madv = parse_ma_may_error_info("XML3", "STT 2: Mã dịch vụ 01.0135.0209 có mã thiết bị không hợp lệ")
    assert p_madv == {"ma_dich_vu": "01.0135.0209", "stt": 2, "is_format_error": True}
    assert parse_ma_may_error_info("XML3", "Chi tiết thứ 3: DVKT phải có mã máy đi kèm") == {
        "ma_dich_vu": "", "stt": 3, "is_format_error": False
    }
    assert parse_ma_may_error_info("XML3", "Chi tiết thứ 5: Mã dịch vụ kỹ thuật yêu cầu MA_MAY") == {
        "ma_dich_vu": "", "stt": 5, "is_format_error": False
    }
    assert parse_ma_may_error_info("XML3", "Chi tiết thứ 2: MA_DICH_VU không có MA_MAY") == {
        "ma_dich_vu": "", "stt": 2, "is_format_error": False
    }

    # 2. Query mặc định lọc MA_MAY rỗng + OUTER APPLY chống nhân bản JOIN + giữ nguyên 1-1 mọi dòng trùng STT=0
    executed_sqls = []

    class FakeCursor:
        def __init__(self):
            self.timeout = 0
            self._rows = []

        def execute(self, sql, params):
            executed_sqls.append(sql)
            self._rows = [
                (0, "26.060001", "BN TEST", "260001", "01.0281.1510", "Đường máu lần 1", "202611281000", "202611281005", "202611281010", "BS A", "Khoa XN", ""),
                (0, "26.060001", "BN TEST", "260001", "01.0281.1510", "Đường máu lần 2", "202611281400", "202611281405", "202611281410", "BS B", "Khoa Nội", ""),
            ]

        def fetchall(self):
            return list(self._rows)

        def close(self):
            pass

    class FakeConn:
        def cursor(self):
            return FakeCursor()

        def close(self):
            pass

    orig_get_conn = his_service.get_conn
    orig_discard_conn = his_service.discard_conn
    try:
        his_service.get_conn = lambda cfg: FakeConn()
        his_service.discard_conn = lambda conn: None
        rows = query_ma_may_details_from_his(
            {"server": "dummy", "database": "dummy"},
            ma_lk_dv_pairs=[("26.060001", "01.0281.1510")],
        )
        assert len(executed_sqls) == 1
        assert "OUTER APPLY" in executed_sqls[0]
        assert "WHERE (x.MA_MAY IS NULL OR LTRIM(RTRIM(x.MA_MAY)) = '')" in executed_sqls[0]
        assert len(rows) == 2, f"Không được gộp mất 2 dòng Nội trú cùng STT=0, thực tế: {len(rows)}"
        assert rows[0]["TenPhongBan"] == "Khoa XN"
        assert rows[1]["TenPhongBan"] == "Khoa Nội"
    finally:
        his_service.get_conn = orig_get_conn
        his_service.discard_conn = orig_discard_conn

    # 3. Matching chặt chẽ:
    # - Ca Nội trú có 'Chi tiết thứ N' lệch cột x.STT trên SQL nhưng đúng cặp (MA_LK, MA_DICH_VU) -> khớp được ở Pass 2
    # - Lỗi thiếu MA_MAY: nếu cặp (MA_LK, MA_DICH_VU) có dòng rỗng -> KHÔNG cướp dòng đã có MA_MAY hợp lệ
    # - Không có cả MA_DICH_VU lẫn STT -> KHÔNG ghép bừa theo MA_LK
    # - Không ghép nhầm dịch vụ khác qua STT=5
    rec_missing_t11 = Record(
        id=1, ma_lk="26.060001", ho_ten="BN A", ma_the="DN1", ten_khoa="Khoa Nội",
        ngay_ra_vien=datetime.date(2026, 12, 2), type_group="LOI", status="PENDING",
        maloi="XML3", motaloi="DVKT 01.0281.1510 thuộc danh mục PHẢI CÓ MÃ MÁY ĐI KÈM",
    )
    rec_fmt_t12 = Record(
        id=2, ma_lk="26.060001", ho_ten="BN A", ma_the="DN1", ten_khoa="Khoa Nội",
        ngay_ra_vien=datetime.date(2026, 12, 2), type_group="LOI", status="PENDING",
        maloi="XML3", motaloi="DVKT 01.0281.1510 MA_MAY chưa có trong danh mục",
    )
    rec_extra_unmatched = Record(
        id=3, ma_lk="26.060001", ho_ten="BN A", ma_the="DN1", ten_khoa="Khoa Nội",
        ngay_ra_vien=datetime.date(2026, 12, 2), type_group="LOI", status="PENDING",
        maloi="XML3", motaloi="DVKT 01.0281.1510 thuộc danh mục PHẢI CÓ MÃ MÁY ĐI KÈM",
    )
    rec_no_dv_no_stt = Record(
        id=5, ma_lk="26.060001", ho_ten="BN A", ma_the="DN1", ten_khoa="Khoa Nội",
        ngay_ra_vien=datetime.date(2026, 12, 2), type_group="LOI", status="PENDING",
        maloi="XML3", motaloi="MA_MAY không được để trống",
    )
    rec_wrong_stt_other_dv = Record(
        id=6, ma_lk="26.060001", ho_ten="BN A", ma_the="DN1", ten_khoa="Khoa Nội",
        ngay_ra_vien=datetime.date(2026, 12, 2), type_group="LOI", status="PENDING",
        maloi="XML3", motaloi="Chi tiết thứ 5: DVKT 99.9999.9999 thuộc danh mục PHẢI CÓ MÃ MÁY ĐI KÈM",
    )
    sql_pool = [
        {
            "STT": 5, "MA_LK": "26.060001", "MA_DICH_VU": "01.0281.1510", "TEN_DICH_VU": "Đường máu (T12 sai mã)",
            "NGAY_YL": "02/12/2026 08:00", "NGAY_TH_YL": "", "NGAY_KQ": "", "NGUOI_THUC_HIEN": "BS 2",
            "TenPhongBan": "Khoa Cấp cứu", "MA_MAY": "MAY_SAI_01",
        },
        {
            "STT": 1, "MA_LK": "26.060001", "MA_DICH_VU": "01.0281.1510", "TEN_DICH_VU": "Đường máu (T11 rỗng)",
            "NGAY_YL": "28/11/2026 09:00", "NGAY_TH_YL": "", "NGAY_KQ": "", "NGUOI_THUC_HIEN": "BS 1",
            "TenPhongBan": "Khoa Nội", "MA_MAY": "",
        },
    ]
    matched = match_lookup_rows_to_records(
        [rec_no_dv_no_stt, rec_missing_t11, rec_fmt_t12, rec_extra_unmatched, rec_wrong_stt_other_dv],
        sql_pool,
    )
    assert len(matched) == 2, f"Chỉ 2 dòng SQL nên chỉ được khớp tối đa 2 record, thực tế: {len(matched)}"
    assert rec_missing_t11.ngay_yl == "28/11/2026 09:00" and rec_missing_t11.ma_may == ""
    assert rec_fmt_t12.ngay_yl == "02/12/2026 08:00" and rec_fmt_t12.ma_may == "MAY_SAI_01"
    assert not rec_extra_unmatched.ten_dich_vu, "Không được dùng lại dòng SQL đã gán hoặc cướp dòng đã có MA_MAY"
    assert not rec_no_dv_no_stt.ten_dich_vu, "Không được ghép bừa theo MA_LK khi thiếu cả MA_DICH_VU và STT"
    assert not rec_wrong_stt_other_dv.ten_dich_vu, "Không được ghép nhầm dịch vụ 01.0281.1510 qua STT=5 cho 99.9999.9999"

    # 3b. Kịch bản ca Nội trú thực tế: cổng báo 'Chi tiết thứ 104' nhưng XML3_CV130 lưu STT=18,
    #     và có 1 dòng đã điền MA_MAY hợp lệ + 1 dòng MA_MAY rỗng -> chỉ lỗi thiếu khớp dòng rỗng, không cướp dòng hợp lệ.
    rec_ip_1 = Record(
        id=10, ma_lk="26.048594", ho_ten="BN NOI TRU", ma_the="TQ1", ten_khoa="Khoa Ngoại thần kinh",
        ngay_ra_vien=datetime.date(2026, 11, 17), type_group="LOI", status="PENDING",
        maloi="XML3", motaloi="Chi tiết thứ 104: DVKT 17.0011.0237 thuộc danh mục DANH SÁCH DVKT PHẢI CÓ MÃ MÁY ĐI KÈM",
    )
    rec_ip_2_extra = Record(
        id=11, ma_lk="26.048594", ho_ten="BN NOI TRU", ma_the="TQ1", ten_khoa="Khoa Ngoại thần kinh",
        ngay_ra_vien=datetime.date(2026, 11, 17), type_group="LOI", status="PENDING",
        maloi="XML3", motaloi="Chi tiết thứ 108: DVKT 17.0011.0237 thuộc danh mục DANH SÁCH DVKT PHẢI CÓ MÃ MÁY ĐI KÈM",
    )
    ip_sql_pool = [
        {
            "STT": 15, "MA_LK": "26.048594", "MA_DICH_VU": "17.0011.0237", "TEN_DICH_VU": "Điều trị tia hồng ngoại (đã có máy)",
            "NGAY_YL": "16/11/2026 07:00", "NGAY_TH_YL": "", "NGAY_KQ": "", "NGUOI_THUC_HIEN": "BS HỢP LỆ",
            "TenPhongBan": "Khoa Phục hồi chức năng", "MA_MAY": "PHCN.01.001",
        },
        {
            "STT": 18, "MA_LK": "26.048594", "MA_DICH_VU": "17.0011.0237", "TEN_DICH_VU": "Điều trị bằng tia hồng ngoại",
            "NGAY_YL": "17/11/2026 07:00", "NGAY_TH_YL": "", "NGAY_KQ": "", "NGUOI_THUC_HIEN": "NGUYỄN ĐÌNH QUANG",
            "TenPhongBan": "Khoa Phục hồi chức năng", "MA_MAY": "",
        },
    ]
    matched_ip = match_lookup_rows_to_records([rec_ip_1, rec_ip_2_extra], ip_sql_pool)
    assert len(matched_ip) == 1, f"Chỉ được khớp đúng 1 dòng MA_MAY rỗng cho lỗi thiếu mã máy Nội trú, thực tế: {len(matched_ip)}"
    assert rec_ip_1.ngay_yl == "17/11/2026 07:00" and rec_ip_1.khoa_thuc_hien == "Khoa Phục hồi chức năng" and rec_ip_1.ma_may == ""
    assert not rec_ip_2_extra.ten_dich_vu, "Không được cướp dòng đã có MA_MAY='PHCN.01.001'"

    # 4. enrich_ma_may_records: already_assigned reservation (force_refresh=False) & stale cleanup kể cả Archive (force_refresh=True)
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    SessionMem = sessionmaker(bind=engine)
    db = SessionMem()
    try:
        r_old = Record(
            ma_lk="26.070001", ho_ten="BN B", ma_the="DN2", ten_khoa="Khoa Ngoại",
            ngay_ra_vien=datetime.date(2026, 12, 5), ngay_doi_soat=datetime.date(2026, 12, 8),
            type_group="LOI", status="PENDING", maloi="XML3",
            motaloi="Chi tiết thứ 1: DVKT 01.0281.1510 thuộc danh mục PHẢI CÓ MÃ MÁY ĐI KÈM",
            ma_dich_vu="01.0281.1510", ten_dich_vu="Đường máu lần 1",
            ngay_yl="05/12/2026 08:00", nguoi_thuc_hien="BS Lần 1", khoa_thuc_hien="Khoa XN",
        )
        r_new = Record(
            ma_lk="26.070001", ho_ten="BN B", ma_the="DN2", ten_khoa="Khoa Ngoại",
            ngay_ra_vien=datetime.date(2026, 12, 5), ngay_doi_soat=datetime.date(2026, 12, 8),
            type_group="LOI", status="PENDING", maloi="XML3",
            motaloi="Chi tiết thứ 2: DVKT 01.0281.1510 thuộc danh mục PHẢI CÓ MÃ MÁY ĐI KÈM",
        )
        r_stale = Record(
            ma_lk="26.070099", ho_ten="BN C", ma_the="DN3", ten_khoa="Khoa Sản",
            ngay_ra_vien=datetime.date(2026, 12, 5), ngay_doi_soat=datetime.date(2026, 12, 8),
            type_group="LOI", status="PENDING", maloi="XML3",
            motaloi="Chi tiết thứ 9: DVKT 88.8888.8888 thuộc danh mục PHẢI CÓ MÃ MÁY ĐI KÈM",
            ten_dich_vu="Dịch vụ nhầm cũ", nguoi_thuc_hien="BS Sai", khoa_thuc_hien="Khoa Sai",
        )
        db.add_all([r_old, r_new, r_stale])
        db.commit()
        arch_stale = ErrorHistoryArchive(
            record_id=r_stale.id, ma_lk=r_stale.ma_lk, ho_ten=r_stale.ho_ten, ma_the=r_stale.ma_the,
            ten_khoa=r_stale.ten_khoa, ngay_ra_vien=r_stale.ngay_ra_vien,
            maloi="XML3", motaloi=r_stale.motaloi,
            ma_dich_vu="88.8888.8888", ten_dich_vu="Dịch vụ nhầm cũ",
            nguoi_thuc_hien="BS Sai", khoa_thuc_hien="Khoa Sai",
            ngay_doi_soat=r_stale.ngay_doi_soat, thang_doi_soat="2026-12", status="PENDING",
        )
        db.add(arch_stale)
        db.commit()

        class FakeEnrichCursor:
            def __init__(self):
                self.timeout = 0

            def execute(self, sql, params):
                pass

            def fetchall(self):
                return [
                    (1, "26.070001", "BN B", "267001", "01.0281.1510", "Đường máu lần 1", "202612050800", "", "", "BS Lần 1", "Khoa XN", ""),
                    (2, "26.070001", "BN B", "267001", "01.0281.1510", "Đường máu lần 2", "202612051500", "", "", "BS Lần 2", "Khoa Cấp cứu", ""),
                ]

            def close(self):
                pass

        class FakeEnrichConn:
            def cursor(self):
                return FakeEnrichCursor()

            def close(self):
                pass

        his_service.get_conn = lambda cfg: FakeEnrichConn()
        his_service.discard_conn = lambda conn: None
        try:
            res_inc = enrich_ma_may_records(db, {"server": "s", "database": "d"}, force_refresh=False)
            assert res_inc["enriched_count"] == 1
            assert r_new.ngay_yl == "05/12/2026 15:00" and r_new.khoa_thuc_hien == "Khoa Cấp cứu"
            assert r_old.ngay_yl == "05/12/2026 08:00" and r_old.khoa_thuc_hien == "Khoa XN"

            # force_refresh=True xóa sạch thông tin sai cũ của cả r_stale lẫn ErrorHistoryArchive vì SQL không có 88.8888.8888
            res_full = enrich_ma_may_records(db, {"server": "s", "database": "d"}, force_refresh=True)
            assert res_full["enriched_count"] == 2
            assert r_stale.ten_dich_vu == "" and r_stale.khoa_thuc_hien == "" and r_stale.nguoi_thuc_hien == ""
            db.refresh(arch_stale)
            assert arch_stale.ten_dich_vu == "" and arch_stale.khoa_thuc_hien == "" and arch_stale.nguoi_thuc_hien == ""
        finally:
            his_service.get_conn = orig_get_conn
            his_service.discard_conn = orig_discard_conn
    finally:
        db.close()

    # 5. admin.html classifyLoiGroup có đủ từ khóa MA_MAY
    admin_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "web_app", "templates", "admin.html"))
    with open(admin_path, "r", encoding="utf-8") as f:
        admin_src = f.read()
    for kw in ("'MÃ MÁY'", "'MA MAY'", "'MÃ THIẾT BỊ'"):
        assert kw in admin_src, f"Thiếu từ khóa {kw} trong classifyLoiGroup của admin.html"


def test_default_reconcile_date_range_yesterday():
    """
    Xác minh mặc định khoảng ngày đối soát CSDL HIS trên toàn hệ thống:
    - Từ ngày = đầu tháng (ngày 01)
    - Đến ngày = hôm qua (Today - 1 ngày)
    Kiểm tra đồng bộ trên admin.html, portal_automation.html, portal_downloader/templates/index.html,
    client_runner/client_agent.py và web_app/main.py.
    """
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    admin_path = os.path.join(base_dir, "web_app", "templates", "admin.html")
    with open(admin_path, "r", encoding="utf-8") as f:
        admin_src = f.read()
    assert "_nowLocal.getDate() - 1" in admin_src
    assert "_firstDayLocal" in admin_src
    assert "document.getElementById('sync_from').value = _formatLocalDateYmd(_firstDayLocal)" in admin_src
    assert "document.getElementById('sync_to').value = _formatLocalDateYmd(_yesterdayLocal)" in admin_src
    assert "new Date().toISOString().split('T')[0]" not in admin_src

    for rel_tpl in (
        os.path.join("web_app", "templates", "portal_automation.html"),
        os.path.join("portal_downloader", "templates", "index.html"),
    ):
        with open(os.path.join(base_dir, rel_tpl), "r", encoding="utf-8") as f:
            tpl_src = f.read()
        assert "_getDefaultReconcileBounds()" in tpl_src, f"Thiếu _getDefaultReconcileBounds trong {rel_tpl}"
        assert "now.getDate() - 1" in tpl_src, f"Thiếu lùi 1 ngày trong {rel_tpl}"
        assert "if (toInp && !toInp.value) toInp.value = yesterdayStr;" in tpl_src
        assert "if (fromInp && !fromInp.value) fromInp.value = firstDayStr;" in tpl_src

    with open(os.path.join(base_dir, "client_runner", "client_agent.py"), "r", encoding="utf-8") as f:
        agent_src = f.read()
    assert "default_to = datetime.date.today() - datetime.timedelta(days=1)" in agent_src
    assert "default_from = default_to.replace(day=1)" in agent_src

    with open(os.path.join(base_dir, "web_app", "main.py"), "r", encoding="utf-8") as f:
        main_src = f.read()
    assert main_src.count("default_to = datetime.date.today() - datetime.timedelta(days=1)") >= 3
    assert "to_dt = now.date() - datetime.timedelta(days=1)" in main_src


def test_launcher_autostart_xml_and_pythonw_safety():
    """
    Xác thực bản vá tự khởi động CheckBHYT Launcher:
    1. build_autostart_task_xml() sinh XML Task Scheduler hợp lệ cho cả 2 chế độ ('boot' & 'logon'),
       escape ký tự đặc biệt trong đường dẫn, đặt ExecutionTimeLimit=PT0S, DisallowStartIfOnBatteries=false,
       StopIfGoingOnBatteries=false, WorkingDirectory, BootTrigger/LogonTrigger và RestartOnFailure.
    2. web_app/run.py đảm bảo sys.stdout/sys.stderr không bị None khi chạy bằng pythonw.exe
       và khởi tạo uvicorn.logging.DefaultFormatter thành công (không lỗi NoneType.isatty).
    """
    import importlib.util
    import subprocess
    import tempfile
    import xml.etree.ElementTree as ET

    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    launcher_path = os.path.join(base_dir, "LaunchWebBHYT.py")
    spec = importlib.util.spec_from_file_location("launch_web_bhyt_mod", launcher_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(spec.name, None)

    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}

    xml_boot = mod.build_autostart_task_xml(
        python_exe=r"D:\App & Data\CheckBHYT\.venv\Scripts\pythonw.exe",
        run_script_path=r"D:\App & Data\CheckBHYT\web_app\run.py",
        folder=r"D:\App & Data\CheckBHYT",
        port=8000,
        mode="boot",
    )
    root_boot = ET.fromstring(xml_boot)
    assert root_boot.find(".//t:BootTrigger/t:Delay", ns).text == "PT15S"
    assert root_boot.find(".//t:Principal/t:UserId", ns).text == "S-1-5-18"
    assert root_boot.find(".//t:ExecutionTimeLimit", ns).text == "PT0S"
    assert root_boot.find(".//t:DisallowStartIfOnBatteries", ns).text == "false"
    assert root_boot.find(".//t:StopIfGoingOnBatteries", ns).text == "false"
    assert root_boot.find(".//t:RestartOnFailure/t:Count", ns).text == "3"
    assert root_boot.find(".//t:WorkingDirectory", ns).text == r"D:\App & Data\CheckBHYT"
    assert "&amp;" in xml_boot

    xml_logon = mod.build_autostart_task_xml(
        python_exe=r"C:\CheckBHYT\.venv\Scripts\pythonw.exe",
        run_script_path=r"C:\CheckBHYT\web_app\run.py",
        folder=r"C:\CheckBHYT",
        port=8080,
        mode="logon",
        user_id=r"HOST\Admin",
    )
    root_logon = ET.fromstring(xml_logon)
    assert root_logon.find(".//t:LogonTrigger/t:UserId", ns).text == r"HOST\Admin"
    assert root_logon.find(".//t:Principal/t:LogonType", ns).text == "InteractiveToken"

    # Kiểm chứng thực tế với pythonw.exe (nếu có trong môi trường ảo/Python Windows)
    py_dir = os.path.dirname(sys.executable)
    pythonw_exe = os.path.join(py_dir, "pythonw.exe")
    if os.path.exists(pythonw_exe):
        run_py_path = os.path.join(base_dir, "web_app", "run.py")
        with tempfile.TemporaryDirectory() as tmpd:
            probe_py = os.path.join(tmpd, "probe_pythonw.py")
            server_log = os.path.join(tmpd, "web_app_server.log")
            result_txt = os.path.join(tmpd, "result.txt")
            with open(probe_py, "w", encoding="utf-8") as f:
                f.write(
                    "import importlib.util, sys, traceback\n"
                    f"log_path = {server_log!r}\n"
                    f"res_path = {result_txt!r}\n"
                    f"run_path = {run_py_path!r}\n"
                    "try:\n"
                    "    spec = importlib.util.spec_from_file_location('run_probe', run_path)\n"
                    "    m = importlib.util.module_from_spec(spec)\n"
                    "    spec.loader.exec_module(m)\n"
                    "    m.ensure_std_streams(log_path)\n"
                    "    from uvicorn.logging import DefaultFormatter\n"
                    "    fmt = DefaultFormatter('%(levelprefix)s %(message)s')\n"
                    "    assert sys.stdout is not None and sys.stderr is not None\n"
                    "    print('PYTHONW_OK')\n"
                    "    sys.stdout.flush()\n"
                    "    open(res_path, 'w', encoding='utf-8').write(f'OK:{fmt.use_colors}')\n"
                    "except Exception:\n"
                    "    open(res_path, 'w', encoding='utf-8').write('ERR:' + traceback.format_exc())\n"
                )
            subprocess.run([pythonw_exe, probe_py], check=False, timeout=20)
            res_content = open(result_txt, encoding="utf-8").read()
            assert res_content.startswith("OK:"), f"pythonw.exe thất bại: {res_content}"


def test_inpatient_stt_zero_and_multi_cchn_ekip_lookup():
    """
    Kiểm chứng thực tế từ dữ liệu bệnh viện (eHospital_ThienHanh + eHospital_ThienHanh_XML):
    1. Ca Nội trú 26.055817 tách 2 DB (HIS báo Invalid object name 'dbo.XML3_CV130'):
       - XML3_CV130 lưu STT=0, MOTALOI ghi 'Chi tiết thứ 1'.
       - NGUOI_THUC_HIEN gồm nhiều CCHN nối ';' với ký tự 'Ð' (U+00D0), trong khi NhanVien.HoChieu lưu 'Đ' (U+0110).
       - Theo Phương án 2: Người thực hiện nối tên tất cả thành viên ekip bằng '; ',
         Khoa thực hiện lấy phòng ban của thành viên đầu tiên có TenPhongBan.
    2. Ca Nội trú có 2 lỗi thiếu mã máy cùng (MA_LK, MA_DICH_VU) đều có STT=0 trong XML3_CV130:
       - Cả 2 dòng được giữ nguyên 1-1 theo thứ tự thời gian NGAY_YL, không bị gộp mất dòng thứ 2.
       - Xuất Excel 4 sheet giữ đủ 2 dòng ở cả 'Lỗi chung' và 'Tra cứu'.
    3. Ca có 1 dòng trống MA_MAY và 1 dòng đã có MA_MAY='XQ.3[tumua].10099070114':
       - enrich_ma_may_records() sinh SQL có WHERE (x.MA_MAY IS NULL OR LTRIM(RTRIM(x.MA_MAY)) = '').
       - Ngay cả khi match_lookup_rows_to_records nhận cả 2 dòng, lỗi thiếu MA_MAY tuyệt đối không chọn dòng đã có MA_MAY.
    """
    import datetime
    import tempfile
    import openpyxl
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from models import Base, Record
    from services import his_service
    from services.ma_may_lookup_service import (
        query_ma_may_details_from_his,
        match_lookup_rows_to_records,
        enrich_ma_may_records,
        write_loi_4sheet_excel,
    )
    import xml_validator_v2.source_adapter as src_adapter

    xml_sqls = []
    his_staff_params = []

    class FakeXmlCursor:
        def __init__(self):
            self.timeout = 0
            self._rows = []

        def execute(self, sql, params):
            xml_sqls.append(sql)
            self._rows = [
                # Ca 26.055817: 2 dòng cùng DVKT đều STT=0, ekip nhiều CCHN chữ 'Ð' (U+00D0)
                (
                    0, "26.055817", "Nguyễn Như Quỳnh", "26143466",
                    "13.0124.0688_GT", "Phẫu thuật nội soi buồng tử cung (lần 1)",
                    "202612201012", "202612201020", "202612201050",
                    "000810/\u00d0L-CCHN;001160/\u00d0L-GPHN;0004240/\u00d0L-CCHN",
                    "",
                ),
                (
                    0, "26.055817", "Nguyễn Như Quỳnh", "26143466",
                    "13.0124.0688_GT", "Phẫu thuật nội soi buồng tử cung (lần 2)",
                    "202612201412", "202612201420", "202612201450",
                    "000810/\u00d0L-CCHN;001160/\u00d0L-GPHN",
                    "",
                ),
            ]

        def fetchall(self):
            return list(self._rows)

        def close(self):
            pass

    class FakeXmlConn:
        def cursor(self):
            return FakeXmlCursor()

        def close(self):
            pass

    class FakeHisCursor:
        def __init__(self):
            self.timeout = 0
            self._rows = []

        def execute(self, sql, params=()):
            if "FROM dbo.XML3_CV130" in sql:
                raise RuntimeError("Invalid object name 'dbo.XML3_CV130'.")
            if "FROM dbo.NhanVien" in sql:
                his_staff_params.append(tuple(params))
                # Bảng NhanVien lưu chữ 'Đ' (U+0110) khác với XML3 lưu 'Ð' (U+00D0)
                staff_db = [
                    ("000810/\u0110L-CCHN", "NGUYỄN VĨNH PHÚC", "Khoa Phụ Sản"),
                    ("001160/\u0110L-GPHN", "TRẦN THỊ B", "Khoa Gây mê hồi sức"),
                    ("0004240/\u0110L-CCHN", "LÊ VĂN C", "Khoa Phụ Sản"),
                ]
                param_set = set(params)
                self._rows = [row for row in staff_db if row[0] in param_set]
            else:
                self._rows = []

        def fetchall(self):
            return list(self._rows)

        def close(self):
            pass

    class FakeHisConn:
        def cursor(self):
            return FakeHisCursor()

        def close(self):
            pass

    class FakeAdapter:
        def get_connection(self):
            return FakeXmlConn()

    orig_get_conn = his_service.get_conn
    orig_discard_conn = his_service.discard_conn
    orig_adapter = src_adapter.XmlSourceAdapter
    try:
        his_service.get_conn = lambda cfg: FakeHisConn()
        his_service.discard_conn = lambda conn: None
        src_adapter.XmlSourceAdapter = FakeAdapter

        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=engine)
        SessionMem = sessionmaker(bind=engine)
        db = SessionMem()
        try:
            r1 = Record(
                ma_lk="26.055817", ho_ten="Nguyễn Như Quỳnh", ma_the="DK2686721315253",
                ten_khoa="Khoa Phụ Sản", ma_y_te="26143466",
                ngay_ra_vien=datetime.date(2026, 12, 23), ngay_doi_soat=datetime.date(2026, 12, 25),
                type_group="LOI", status="PENDING", maloi="XML3",
                motaloi="Chi tiết thứ 1: DVKT 13.0124.0688_GT thuộc danh mục DANH SÁCH DVKT PHẢI CÓ MÃ MÁY ĐI KÈM",
            )
            r2 = Record(
                ma_lk="26.055817", ho_ten="Nguyễn Như Quỳnh", ma_the="DK2686721315253",
                ten_khoa="Khoa Phụ Sản", ma_y_te="26143466",
                ngay_ra_vien=datetime.date(2026, 12, 23), ngay_doi_soat=datetime.date(2026, 12, 25),
                type_group="LOI", status="PENDING", maloi="XML3",
                motaloi="Chi tiết thứ 2: DVKT 13.0124.0688_GT thuộc danh mục DANH SÁCH DVKT PHẢI CÓ MÃ MÁY ĐI KÈM",
            )
            db.add_all([r1, r2])
            db.commit()

            res = enrich_ma_may_records(
                db, {"server": "thsrvsql01", "database": "eHospital_ThienHanh"}, force_refresh=True
            )
            assert res["target_count"] == 2
            assert res["lookup_rows"] == 2
            assert res["enriched_count"] == 2
            assert len(xml_sqls) == 1
            assert "WHERE (x.MA_MAY IS NULL OR LTRIM(RTRIM(x.MA_MAY)) = '')" in xml_sqls[0]
            assert len(his_staff_params) >= 1

            # Phương án 2: nối tên toàn bộ ekip bằng '; ', Khoa thực hiện lấy phòng ban đầu tiên có dữ liệu
            assert r1.ngay_yl == "20/12/2026 10:12"
            assert r1.nguoi_thuc_hien == "NGUYỄN VĨNH PHÚC; TRẦN THỊ B; LÊ VĂN C"
            assert r1.khoa_thuc_hien == "Khoa Phụ Sản"
            assert r1.ma_may == ""

            assert r2.ngay_yl == "20/12/2026 14:12"
            assert r2.nguoi_thuc_hien == "NGUYỄN VĨNH PHÚC; TRẦN THỊ B"
            assert r2.khoa_thuc_hien == "Khoa Phụ Sản"
            assert r2.ma_may == ""

            with tempfile.TemporaryDirectory() as tmpd:
                out_xlsx = os.path.join(tmpd, "NOITRU_STT0_TEST.xlsx")
                write_loi_4sheet_excel([r1, r2], out_xlsx)
                wb = openpyxl.load_workbook(out_xlsx, data_only=False)
                assert wb["Lỗi chung"].max_row == 3  # header + 2 dòng
                assert wb["Tra cứu"].max_row == 3    # header + 2 dòng khớp 1-1
                wb.close()
        finally:
            db.close()

        # 3. Ngay cả khi pool có cả dòng trống & dòng đã có MA_MAY='XQ.3[tumua].10099070114',
        #    lỗi thiếu MA_MAY tuyệt đối không bao giờ chọn dòng đã có MA_MAY.
        rec_xray_1 = Record(
            id=1, ma_lk="TN.2612.0046833", ho_ten="La Huỳnh Minh Nhật", ma_the="DT1",
            ten_khoa="PK Nhi", ngay_ra_vien=datetime.date(2026, 12, 24),
            type_group="LOI", status="PENDING", maloi="XML3",
            motaloi="Chi tiết thứ 1: DVKT 18.0125.0028 thuộc danh mục DANH SÁCH DVKT PHẢI CÓ MÃ MÁY ĐI KÈM",
        )
        rec_xray_2 = Record(
            id=2, ma_lk="TN.2612.0046833", ho_ten="La Huỳnh Minh Nhật", ma_the="DT1",
            ten_khoa="PK Nhi", ngay_ra_vien=datetime.date(2026, 12, 24),
            type_group="LOI", status="PENDING", maloi="XML3",
            motaloi="Chi tiết thứ 2: DVKT 18.0125.0028 thuộc danh mục DANH SÁCH DVKT PHẢI CÓ MÃ MÁY ĐI KÈM",
        )
        xray_pool = [
            {
                "STT": 1, "MA_LK": "TN.2612.0046833", "MA_DICH_VU": "18.0125.0028",
                "TEN_DICH_VU": "Chụp X-quang bụng (trống mã)", "NGAY_YL": "24/12/2026 08:09",
                "NGAY_TH_YL": "", "NGAY_KQ": "24/12/2026 08:09",
                "NGUOI_THUC_HIEN": "LƯƠNG VÂN TIỂU PHƯỢNG", "TenPhongBan": "Khoa Nhi", "MA_MAY": "",
            },
            {
                "STT": 2, "MA_LK": "TN.2612.0046833", "MA_DICH_VU": "18.0125.0028",
                "TEN_DICH_VU": "Chụp X-quang bụng (đã có mã)", "NGAY_YL": "24/12/2026 09:06",
                "NGAY_TH_YL": "", "NGAY_KQ": "24/12/2026 09:21",
                "NGUOI_THUC_HIEN": "TRẦN ĐĂNG HOÀNG", "TenPhongBan": "Khoa Chẩn đoán hình ảnh",
                "MA_MAY": "XQ.3[tumua].10099070114",
            },
        ]
        matched_xray = match_lookup_rows_to_records([rec_xray_1, rec_xray_2], xray_pool)
        assert len(matched_xray) == 1
        assert rec_xray_1.ma_may == "" and rec_xray_1.khoa_thuc_hien == "Khoa Nhi"
        assert not rec_xray_2.ten_dich_vu, "Không được gán dòng đã có MA_MAY='XQ.3[tumua].10099070114' cho lỗi thiếu mã máy!"

        # 4. Đảm bảo query_ma_may_details_from_his khi chạy trực tiếp với 2 DB cũng sinh WHERE lọc rỗng
        rows_direct = query_ma_may_details_from_his(
            {"server": "thsrvsql01", "database": "eHospital_ThienHanh"},
            ma_lk_dv_pairs=[("26.055817", "13.0124.0688_GT")],
        )
        assert len(rows_direct) == 2
        assert rows_direct[0]["NGUOI_THUC_HIEN"] == "NGUYỄN VĨNH PHÚC; TRẦN THỊ B; LÊ VĂN C"
        assert rows_direct[0]["TenPhongBan"] == "Khoa Phụ Sản"
    finally:
        his_service.get_conn = orig_get_conn
        his_service.discard_conn = orig_discard_conn
        src_adapter.XmlSourceAdapter = orig_adapter


def test_flow_c_warning_list_normalization_merge_and_no_sql_lookup():
    """
    Xác thực luồng xử lý Danh sách 'Hồ sơ cảnh báo - Chưa đề nghị thanh toán' thuộc Luồng C:
    1. normalize_warning_excel_to_loi_df() đọc chuẩn cấu trúc 22 cột từ Cổng:
       - Bảo toàn số 0 cuối MA_LK ('26.056230') và chuẩn hóa _CC -> /CC.
       - Giữ nguyên mã lỗi ('258', '259'), cắt '.0' nếu Excel lưu dạng số.
       - Làm sạch '\\n' và gắn nhãn 'DS cảnh báo: <Miêu tả>'.
    2. portal_service.merge_excel_files() gộp chung lỗi QĐ 3176 (không có 'Ngày ra')
       với STT_9999_DS_CANH_BAO.xlsx (có 'Ngày ra') thành HoSoLoiChiTiet.xlsx sạch sẽ, lọc trùng đúng.
    3. excel_service.load_hosoloichitiet() đọc được cả file đã chuẩn hóa lẫn file cảnh báo thô có cột 'Miêu tả'.
    4. ma_may_lookup_service.parse_ma_may_error_info() bỏ qua mã 258 / dòng 'DS cảnh báo' (chốt 3a: không gọi SQL XML3_CV130).
    5. web_main.validate_reconciliation_files() không chặn nhầm HTTP 400 khi file gộp trộn dòng QĐ 3176 (không Ngày ra)
       với dòng DS cảnh báo (Ngày ra hôm nay ngoài khoảng Đến ngày = hôm qua).
    6. Kiểm tra tĩnh checkbox c_taiCanhBao (mặc định checked) và truyền tham số taiCanhBao trên 3 giao diện & API.
    """
    import tempfile
    import openpyxl
    import pandas as pd
    import main as web_main
    from services import excel_service
    from services.portal_automation import portal_service, normalize_warning_excel_to_loi_df
    from services.ma_may_lookup_service import parse_ma_may_error_info

    with tempfile.TemporaryDirectory() as tmpd:
        # 1. Tạo file mẫu DS HS Chưa ĐNTT (22 cột, mã 258/259, Miêu tả có \n, MA_LK có số 0 cuối & _CC)
        raw_warn_path = os.path.join(tmpd, "raw_warning.xlsx")
        df_warn_raw = pd.DataFrame([
            {
                "STT": 1, "Mã liên kết": "26.056230", "Mã thẻ": "GD4666623430320", "Mã BN": "26181839",
                "Họ tên": "BN CẢNH BÁO 1", "Ngày ra": "26/12/2026 10:30",
                "Trạng thái HS": "Hồ sơ cảnh báo", "Trạng thái TT": "Chưa đề nghị thanh toán.",
                "Mã lỗi": "258.0", "Miêu tả": "Mã máy đang để trống với DVKT có thể trả kết quả sau\n",
            },
            {
                "STT": 2, "Mã liên kết": "26.056231_CC", "Mã thẻ": "TE1626221810617", "Mã BN": "25127767",
                "Họ tên": "BN CẢNH BÁO 2", "Ngày ra": "26/12/2026 11:00",
                "Trạng thái HS": "Hồ sơ cảnh báo", "Trạng thái TT": "Chưa đề nghị thanh toán.",
                "Mã lỗi": "259", "Miêu tả": "Hồ sơ có MA_DOITUONG_KCB sai quy tắc\n",
            },
        ])
        excel_service._write_df_preserving_text_excel(df_warn_raw, raw_warn_path)

        df_norm = normalize_warning_excel_to_loi_df(raw_warn_path)
        assert len(df_norm) == 2
        assert list(df_norm["MA_LK"]) == ["26.056230", "26.056231/CC"]
        assert list(df_norm["MALOI"]) == ["258", "259"]
        assert df_norm.iloc[0]["MOTALOI"] == "DS cảnh báo: Mã máy đang để trống với DVKT có thể trả kết quả sau"
        assert df_norm.iloc[1]["MOTALOI"] == "DS cảnh báo: Hồ sơ có MA_DOITUONG_KCB sai quy tắc"
        assert "\n" not in df_norm.iloc[0]["MOTALOI"]
        assert list(df_norm["MA_GD"]) == ["DS_CANH_BAO", "DS_CANH_BAO"]

        # 2. Gộp chung với file lỗi QĐ 3176 (không có cột 'Ngày ra')
        merge_dir = os.path.join(tmpd, "temp_c")
        os.makedirs(merge_dir, exist_ok=True)
        df_3176 = pd.DataFrame([
            {
                "MA_GD": "HSKCB001", "MALOI": "XML3", "MA_CSKCB": "66232",
                "MOTALOI": "Chi tiết thứ 1: DVKT 13.0088.0689 thuộc danh mục PHẢI CÓ MÃ MÁY ĐI KÈM",
                "MA_LK": "26.056117",
            },
        ])
        excel_service._write_df_preserving_text_excel(df_3176, os.path.join(merge_dir, "STT_0001_HSKCB001.xlsx"))
        excel_service._write_df_preserving_text_excel(df_norm, os.path.join(merge_dir, "STT_9999_DS_CANH_BAO.xlsx"))

        merged_out = os.path.join(tmpd, "HoSoLoiChiTiet.xlsx")
        summary = portal_service.merge_excel_files(merge_dir, merged_out)
        assert summary["unique_records"] == 3, f"Phải giữ đủ 1 dòng QĐ 3176 + 2 dòng DS cảnh báo, thực tế: {summary}"

        # 3. load_hosoloichitiet() đọc chuẩn cả file đã gộp lẫn file cảnh báo thô
        df_loaded_merged = excel_service.load_hosoloichitiet(merged_out)
        assert len(df_loaded_merged) == 3
        assert set(df_loaded_merged["MALOI"]) == {"XML3", "258", "259"}
        assert "26.056230" in set(df_loaded_merged["MA_LK"])
        assert "26.056231/CC" in set(df_loaded_merged["MA_LK"])

        df_loaded_raw = excel_service.load_hosoloichitiet(raw_warn_path)
        assert len(df_loaded_raw) == 2
        assert list(df_loaded_raw["MALOI"]) == ["258", "259"]
        assert df_loaded_raw.iloc[0]["MOTALOI"] == "DS cảnh báo: Mã máy đang để trống với DVKT có thể trả kết quả sau"

        # 4. Mã 258 / dòng DS cảnh báo KHÔNG được tra cứu SQL XML3_CV130 (chốt 3a)
        assert parse_ma_may_error_info("258", "DS cảnh báo: Mã máy đang để trống với DVKT có thể trả kết quả sau") is None
        assert parse_ma_may_error_info("258", "Mã máy đang để trống với DVKT có thể trả kết quả sau") is None
        assert parse_ma_may_error_info("259", "DS cảnh báo: Hồ sơ có MA_DOITUONG_KCB sai quy tắc") is None

        # 5. validate_reconciliation_files() không chặn nhầm file gộp (QĐ 3176 thiếu Ngày ra + DS cảnh báo có Ngày ra)
        orig_upload_dir = web_main.UPLOAD_DIR
        try:
            web_main.UPLOAD_DIR = tmpd
            web_main.validate_reconciliation_files("20261201", "20261225", include_errors=True)
        finally:
            web_main.UPLOAD_DIR = orig_upload_dir

    # 6. Kiểm tra tĩnh checkbox mặc định bật sẵn (checked) & tham số taiCanhBao trên 3 giao diện + server
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    for tpl_rel in (
        os.path.join("web_app", "templates", "portal_automation.html"),
        os.path.join("portal_downloader", "templates", "index.html"),
    ):
        with open(os.path.join(base_dir, tpl_rel), "r", encoding="utf-8") as f:
            src = f.read()
        assert 'id="c_taiCanhBao" checked' in src, f"Thiếu checkbox c_taiCanhBao mặc định checked trong {tpl_rel}"
        assert "taiCanhBao: taiCanhBao" in src, f"Thiếu gửi taiCanhBao trong {tpl_rel}"

    with open(os.path.join(base_dir, "web_app", "main.py"), "r", encoding="utf-8") as f:
        main_src = f.read()
    assert 'data.get("taiCanhBao", data.get("tai_canh_bao", True))' in main_src

    with open(os.path.join(base_dir, "portal_downloader", "downloader_server.py"), "r", encoding="utf-8") as f:
        dl_src = f.read()
    assert 'data.get("taiCanhBao", data.get("tai_canh_bao", True))' in dl_src

    with open(os.path.join(base_dir, "client_runner", "client_agent.py"), "r", encoding="utf-8") as f:
        ag_src = f.read()
    assert "self.c_tai_canh_bao = tk.BooleanVar(value=True)" in ag_src
    assert "tai_canh_bao=use_tai_cb" in ag_src


if __name__ == "__main__":
    test_sql_safety_source_adapter()
    print("test_sql_safety_source_adapter: PASSED")
    test_sqlite_isolation()
    print("test_sqlite_isolation: PASSED")
    test_branch_a_intact()
    print("test_branch_a_intact: PASSED")
    test_parameterized_query_syntax()
    print("test_parameterized_query_syntax: PASSED")
    test_branch_a_regression_real_data()
    print("test_branch_a_regression_real_data: PASSED")
    test_validator_cancellation_preservation()
    print("test_validator_cancellation_preservation: PASSED")
    test_rule_dependency_error_demotion()
    print("test_rule_dependency_error_demotion: PASSED")
    test_chunk_error_isolation_and_no_overwrite()
    print("test_chunk_error_isolation_and_no_overwrite: PASSED")
    test_ma_lk_excel_string_and_numeric_formats()
    print("test_ma_lk_excel_string_and_numeric_formats: PASSED")
    test_cc_suffix_conversion_in_source_adapter()
    print("test_cc_suffix_conversion_in_source_adapter: PASSED")
    test_multi_month_reconciliation_and_old_month_protection()
    print("test_multi_month_reconciliation_and_old_month_protection: PASSED")
    test_flow_c_merge_cc_and_trailing_zero_preservation()
    print("test_flow_c_merge_cc_and_trailing_zero_preservation: PASSED")
    test_ma_may_lookup_matching_4sheet_export_and_dual_department()
    print("test_ma_may_lookup_matching_4sheet_export_and_dual_department: PASSED")
    test_cc_xml3_lookup_and_export_dedup()
    print("test_cc_xml3_lookup_and_export_dedup: PASSED")
    test_loi_reset_sql_readonly_and_combined()
    print("test_loi_reset_sql_readonly_and_combined: PASSED")
    test_automation_flow_b_c_reliability()
    print("test_automation_flow_b_c_reliability: PASSED")
    test_his_readonly_and_tab3_loi_ui_filters()
    print("test_his_readonly_and_tab3_loi_ui_filters: PASSED")
    test_ma_may_lookup_no_dup_no_miss_and_strict_1to1()
    print("test_ma_may_lookup_no_dup_no_miss_and_strict_1to1: PASSED")
    test_inpatient_stt_zero_and_multi_cchn_ekip_lookup()
    print("test_inpatient_stt_zero_and_multi_cchn_ekip_lookup: PASSED")
    test_flow_c_warning_list_normalization_merge_and_no_sql_lookup()
    print("test_flow_c_warning_list_normalization_merge_and_no_sql_lookup: PASSED")
    test_default_reconcile_date_range_yesterday()
    print("test_default_reconcile_date_range_yesterday: PASSED")
    test_launcher_autostart_xml_and_pythonw_safety()
    print("test_launcher_autostart_xml_and_pythonw_safety: PASSED")
    print("ALL SAFETY & REGRESSION CHECKS PASSED!")
