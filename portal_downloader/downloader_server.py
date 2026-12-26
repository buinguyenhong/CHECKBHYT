import os
import sys
import time
import json
import asyncio
import datetime
import threading
import webbrowser
from typing import Dict, Any, List
import requests

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

# Cấu hình UTF-8 cho Windows Console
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

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_APP_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "web_app"))
if WEB_APP_DIR not in sys.path:
    sys.path.insert(0, WEB_APP_DIR)

from services.portal_automation import PortalAutomationService, CaptchaManager

DOWNLOADS_DIR = os.path.join(BASE_DIR, "downloads")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
SESSION_DIR = os.path.join(BASE_DIR, "browser_session")
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")

os.makedirs(DOWNLOADS_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(SESSION_DIR, exist_ok=True)
os.makedirs(TEMPLATES_DIR, exist_ok=True)

SESSION_FILE = os.path.join(SESSION_DIR, "portal_storage_state.json")
CONFIG_FILE = os.path.join(BASE_DIR, "tool_config.json")

_log_lock = threading.Lock()
_log_seq = 0
logs: List[Dict[str, Any]] = []


def add_log(msg: str):
    global _log_seq
    ts = datetime.datetime.now().strftime("%H:%M:%S")
    entry = f"[{ts}] {msg}"
    with _log_lock:
        _log_seq += 1
        logs.append({"id": _log_seq, "text": entry})
        if len(logs) > 500:
            logs.pop(0)
    print(f"[*] {entry}")


def get_logs_since(last_id: int = 0) -> List[Dict[str, Any]]:
    with _log_lock:
        if last_id <= 0:
            return list(logs[-200:])
        return [item for item in logs if item["id"] > last_id]


def load_config() -> dict:
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "server_url": "http://127.0.0.1:8000",
        "ma_cskcb": "66232",
        "username": "066091019320",
        "password": "",
        "portal_url": "https://gdbhyt.baohiemxahoi.gov.vn/"
    }


def save_config(cfg: dict):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        add_log(f"Lỗi lưu cấu hình: {e}")


# Lõi tự động hóa dùng chung từ web_app/services/portal_automation.py
captcha_mgr = CaptchaManager()
rpa_service = PortalAutomationService(
    session_file=SESSION_FILE,
    upload_dir=OUTPUT_DIR,
    temp_error_dir=DOWNLOADS_DIR,
    captcha_manager=captcha_mgr,
    default_log_func=add_log
)


def _sync_rpa_config(data: dict):
    rpa_service.update_config(
        base_url=str(data.get("portal_url", "") or "https://gdbhyt.baohiemxahoi.gov.vn/").strip(),
        ma_cskcb=str(data.get("maCoSoKCB", "") or "66232").strip(),
        username=str(data.get("username", "") or "066091019320").strip(),
        password=str(data.get("password", "") or "").strip()
    )


# =========================================================================
# FASTAPI LOCAL SERVER
# =========================================================================
app = FastAPI(title="CheckBHYT Local Portal Downloader")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", response_class=HTMLResponse)
def get_index():
    index_path = os.path.join(TEMPLATES_DIR, "index.html")
    if os.path.exists(index_path):
        with open(index_path, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>CheckBHYT Local Downloader Sẵn sàng.</h1>"


@app.get("/api/config")
def get_current_config():
    return load_config()


@app.post("/api/config")
def save_current_config(cfg: dict):
    save_config(cfg)
    return {"status": "success"}


@app.get("/api/logs")
async def get_logs_stream(request: Request):
    async def event_generator():
        last_id = 0
        while True:
            if await request.is_disconnected():
                break
            new_items = get_logs_since(last_id)
            if new_items:
                for it in new_items:
                    yield f"data: {it['text']}\n\n"
                    last_id = max(last_id, it["id"])
            await asyncio.sleep(0.5)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/api/stop")
async def handle_stop():
    stopped = rpa_service.stop_current_flow()
    return {"status": "success", "stopped": stopped, "message": "Đã gửi lệnh dừng tiến trình."}


@app.post("/api/flow-c")
async def handle_flow_c(data: dict):
    if rpa_service.is_busy:
        raise HTTPException(status_code=400, detail="Hệ thống đang chạy một tác vụ khác. Vui lòng chờ hoàn thành!")
    save_config(data)
    _sync_rpa_config(data)
    from_stt = int(data.get("fromSTT", 1))
    to_stt = int(data.get("toSTT", 100))
    filter_col5 = str(data.get("filterCol5", "1")).strip()
    tai_canh_bao = bool(data.get("taiCanhBao", data.get("tai_canh_bao", True)))
    thang = data.get("thang", None)
    nam = data.get("nam", None)
    try:
        result = await asyncio.to_thread(
            rpa_service.run_flow_c,
            from_stt,
            to_stt,
            filter_col5,
            add_log,
            "",
            tai_canh_bao,
            thang,
            nam,
        )
        result["flow"] = "C"
        return result
    except Exception as e:
        add_log(f"❌ Lỗi thực thi Luồng C: {e}")
        return JSONResponse(status_code=500, content={"status": "error", "detail": str(e)})


@app.post("/api/flow-b")
async def handle_flow_b(data: dict):
    if rpa_service.is_busy:
        raise HTTPException(status_code=400, detail="Hệ thống đang chạy một tác vụ khác. Vui lòng chờ hoàn thành!")
    save_config(data)
    _sync_rpa_config(data)
    thang = data.get("thang", None)
    nam = data.get("nam", None)
    tai_chua_de_nghi = bool(data.get("taiChuaDeNghi", False) or data.get("tai_chua_de_nghi", False))
    try:
        result = await asyncio.to_thread(
            rpa_service.run_flow_b,
            add_log,
            "",
            thang,
            tai_chua_de_nghi,
            nam
        )
        result["flow"] = "B"
        return result
    except Exception as e:
        add_log(f"❌ Lỗi thực thi Luồng B: {e}")
        return JSONResponse(status_code=500, content={"status": "error", "detail": str(e)})


@app.post("/api/submit-captcha")
async def handle_submit_captcha(data: dict):
    """Nhận mã Captcha do người dùng nhập từ giao diện web"""
    captcha_val = str(data.get("captcha", "")).strip()
    if not captcha_val:
        raise HTTPException(status_code=400, detail="Mã Captcha không được để trống")
    captcha_mgr.user_captcha_value = captcha_val
    captcha_mgr.waiting_event.set()
    return {"status": "success", "message": "Đã gửi mã Captcha"}


@app.post("/api/refresh-captcha")
async def handle_refresh_captcha():
    """Yêu cầu đổi mã Captcha mới trên Cổng BHYT"""
    captcha_mgr.refresh_event.set()
    return {"status": "success", "message": "Đã yêu cầu đổi mã Captcha"}


@app.post("/api/merge-only")
async def handle_merge_only():
    final_output = os.path.join(OUTPUT_DIR, "HoSoLoiChiTiet.xlsx")
    try:
        summary = await asyncio.to_thread(rpa_service.merge_excel_files, DOWNLOADS_DIR, final_output, add_log)
        return {"status": "success", "summary": summary}
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "detail": str(e)})


@app.get("/api/download-file")
def handle_download_file(file_type: str = "error_detail"):
    if file_type == "listbh":
        fp = os.path.join(OUTPUT_DIR, "listbh.xlsx")
        fn = "listbh.xlsx"
    else:
        fp = os.path.join(OUTPUT_DIR, "HoSoLoiChiTiet.xlsx")
        fn = "HoSoLoiChiTiet.xlsx"

    if not os.path.exists(fp):
        raise HTTPException(status_code=404, detail=f"Chưa có tệp {fn}. Vui lòng chạy tải trước.")

    return FileResponse(path=fp, filename=fn, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.post("/api/push-to-server")
async def handle_push_to_server(data: dict):
    """Gửi tệp đã tải lên máy chủ CHECKBHYT và kích hoạt đối soát tự động"""
    server_url = str(data.get("server_url", "")).strip().rstrip("/") or "http://127.0.0.1:8000"
    flow = str(data.get("flow", "C")).upper()
    from_date = str(data.get("fromDate", "") or data.get("from_date", "")).strip()
    to_date = str(data.get("toDate", "") or data.get("to_date", "")).strip()

    target_filename = "listbh.xlsx" if flow == "B" else "HoSoLoiChiTiet.xlsx"
    file_path = os.path.join(OUTPUT_DIR, target_filename)

    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail=f"Không tìm thấy tệp {target_filename} để gửi. Hãy chạy tải trước.")

    date_hint = f" (Đối soát CSDL: {from_date} đến {to_date})" if from_date and to_date else ""
    add_log(f"📤 Đang gửi tệp {target_filename} lên máy chủ CHECKBHYT ({server_url}){date_hint}...")

    upload_endpoint = f"{server_url}/api/automation/v2/upload-and-reconcile"

    def do_upload():
        with open(file_path, "rb") as f:
            files = {"file": (target_filename, f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
            form_payload = {
                "flow": flow,
                "fromDate": from_date,
                "toDate": to_date
            }
            return requests.post(upload_endpoint, files=files, data=form_payload, timeout=600)

    try:
        resp = await asyncio.to_thread(do_upload)
        if resp.status_code == 200:
            res_data = resp.json()
            add_log(f"✅ Gửi tệp thành công! Máy chủ đã hoàn tất đối soát CSDL: {res_data.get('message', '')}")
            return {"status": "success", "server_response": res_data}
        raise Exception(f"Máy chủ phản hồi mã {resp.status_code}: {resp.text}")
    except Exception as e:
        add_log(f"❌ Lỗi gửi tệp lên máy chủ: {e}")
        return JSONResponse(status_code=500, content={"status": "error", "detail": str(e)})


@app.post("/api/push-bc-to-server")
async def handle_push_bc_to_server(data: dict):
    """Gửi đồng thời cả listbh.xlsx (Luồng B) và HoSoLoiChiTiet.xlsx (Luồng C) lên máy chủ CHECKBHYT để đối soát 1 lần."""
    server_url = str(data.get("server_url", "")).strip().rstrip("/") or "http://127.0.0.1:8000"
    from_date = str(data.get("fromDate", "") or data.get("from_date", "")).strip()
    to_date = str(data.get("toDate", "") or data.get("to_date", "")).strip()

    path_b = os.path.join(OUTPUT_DIR, "listbh.xlsx")
    path_c = os.path.join(OUTPUT_DIR, "HoSoLoiChiTiet.xlsx")

    if not os.path.exists(path_b):
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp listbh.xlsx. Hãy chạy Luồng B trước.")
    if not os.path.exists(path_c):
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp HoSoLoiChiTiet.xlsx. Hãy chạy Luồng C trước.")

    date_hint = f" (Đối soát CSDL: {from_date} đến {to_date})" if from_date and to_date else ""
    add_log(f"📤 Đang gửi đồng thời listbh.xlsx + HoSoLoiChiTiet.xlsx lên máy chủ CHECKBHYT ({server_url}){date_hint}...")

    upload_endpoint = f"{server_url}/api/automation/v2/upload-bc-and-reconcile"

    def do_upload_bc():
        with open(path_b, "rb") as fb, open(path_c, "rb") as fc:
            files = {
                "listbh_file": ("listbh.xlsx", fb, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                "loi_file": ("HoSoLoiChiTiet.xlsx", fc, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            }
            form_payload = {
                "fromDate": from_date,
                "toDate": to_date,
            }
            return requests.post(upload_endpoint, files=files, data=form_payload, timeout=600)

    try:
        resp = await asyncio.to_thread(do_upload_bc)
        if resp.status_code == 200:
            res_data = resp.json()
            add_log(f"✅ Đã đẩy cả 2 tệp và đối soát CSDL hoàn tất: {res_data.get('message', '')}")
            return {"status": "success", "server_response": res_data}
        raise Exception(f"Máy chủ phản hồi mã {resp.status_code}: {resp.text}")
    except Exception as e:
        add_log(f"❌ Lỗi gửi đồng thời B+C lên máy chủ: {e}")
        return JSONResponse(status_code=500, content={"status": "error", "detail": str(e)})


def open_browser():
    time.sleep(1.2)
    webbrowser.open("http://localhost:8765")


if __name__ == "__main__":
    add_log("=======================================================")
    add_log("🚀 KHỞI ĐỘNG CÔNG CỤ TẢI & GỘP HỒ SƠ BHYT (CHẠY TRỰC TIẾP)")
    add_log("🌐 Giao diện trực quan sẵn sàng tại: http://localhost:8765")
    add_log("=======================================================")

    threading.Thread(target=open_browser, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
