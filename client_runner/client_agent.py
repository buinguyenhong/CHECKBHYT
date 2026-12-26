import sys
import os
import time
import json
import datetime
import requests
import threading
import urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import tkinter as tk
from tkinter import messagebox

# Cấu hình UTF-8 cho Windows console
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
if os.path.exists(os.path.join(WEB_APP_DIR, "services", "portal_automation.py")):
    if WEB_APP_DIR not in sys.path:
        sys.path.insert(0, WEB_APP_DIR)
    from services.portal_automation import PortalAutomationService, CaptchaManager
else:
    if BASE_DIR not in sys.path:
        sys.path.insert(0, BASE_DIR)
    from portal_automation import PortalAutomationService, CaptchaManager

CONFIG_FILE = os.path.join(BASE_DIR, "client_config.json")
SESSION_DIR = os.path.join(BASE_DIR, "browser_session")
TEMP_DIR = os.path.join(BASE_DIR, "downloaded_temp")
TEMP_ERROR_DIR = os.path.join(TEMP_DIR, "temp_errors")

os.makedirs(SESSION_DIR, exist_ok=True)
os.makedirs(TEMP_DIR, exist_ok=True)
os.makedirs(TEMP_ERROR_DIR, exist_ok=True)

SESSION_FILE = os.path.join(SESSION_DIR, "portal_storage_state.json")

def parse_date_info(date_val):
    """Parse date string into components and standard formats."""
    if not date_val:
        d_obj = datetime.date.today()
    elif isinstance(date_val, (datetime.date, datetime.datetime)):
        d_obj = date_val if isinstance(date_val, datetime.date) else date_val.date()
    else:
        clean = str(date_val).strip().replace('-', '/').replace('.', '/')
        d_obj = None
        for fmt in ["%Y/%m/%d", "%d/%m/%Y", "%Y%m%d"]:
            try:
                d_obj = datetime.datetime.strptime(clean, fmt).date()
                break
            except Exception:
                pass
        if not d_obj:
            d_obj = datetime.date.today()
            
    return {
        "year": d_obj.year,
        "month": d_obj.month, # 1-12
        "day": d_obj.day,
        "d_str": d_obj.strftime("%d/%m/%Y"), # 01/08/2026
        "iso": d_obj.strftime("%Y-%m-%d")    # 2026-08-01
    }

ACTIVE_CLIENT_GUI = None


class ClientAgentHTTPHandler(BaseHTTPRequestHandler):
    """
    HTTP Server cục bộ lắng nghe tại 127.0.0.1:8765 / 0.0.0.0:8765 cho phép WebApp trên trình duyệt
    tự động phát hiện và kích hoạt Chromium trực tiếp trên màn hình Máy trạm.
    """
    def log_message(self, format, *args):
        pass  # Tắt log stdout mặc định

    def end_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, Authorization, X-Requested-With, Access-Control-Request-Private-Network')
        self.send_header('Access-Control-Allow-Private-Network', 'true')
        self.send_header('Access-Control-Max-Age', '86400')
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        global ACTIVE_CLIENT_GUI
        url_parsed = urllib.parse.urlparse(self.path)
        path = url_parsed.path

        if path == '/api/ping':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.end_headers()
            is_running = ACTIVE_CLIENT_GUI.is_running if ACTIVE_CLIENT_GUI else False
            res = {
                "status": "ok",
                "app": "CheckBHYT Client Runner",
                "version": "2.0",
                "is_running": is_running,
                "server_url": ACTIVE_CLIENT_GUI.server_url.get() if ACTIVE_CLIENT_GUI else ""
            }
            self.wfile.write(json.dumps(res, ensure_ascii=False).encode('utf-8'))

        elif path == '/api/logs':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.end_headers()
            logs = ACTIVE_CLIENT_GUI.recent_logs[-80:] if ACTIVE_CLIENT_GUI else []
            res = {"logs": logs}
            self.wfile.write(json.dumps(res, ensure_ascii=False).encode('utf-8'))

        elif path == '/api/status':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.end_headers()
            if ACTIVE_CLIENT_GUI:
                res = {
                    "is_running": ACTIVE_CLIENT_GUI.is_running,
                    "last_status": ACTIVE_CLIENT_GUI.last_status
                }
            else:
                res = {"is_running": False, "last_status": {"status": "idle"}}
            self.wfile.write(json.dumps(res, ensure_ascii=False).encode('utf-8'))

        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        global ACTIVE_CLIENT_GUI
        url_parsed = urllib.parse.urlparse(self.path)
        path = url_parsed.path

        content_length = int(self.headers.get('Content-Length', 0))
        post_data = self.rfile.read(content_length).decode('utf-8') if content_length > 0 else "{}"
        try:
            body = json.loads(post_data)
        except Exception:
            body = {}

        if path in ['/api/run-flow-b', '/api/run-flow-c']:
            if not ACTIVE_CLIENT_GUI:
                self.send_response(500)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.end_headers()
                self.wfile.write(json.dumps({"status": "error", "message": "Client GUI chưa sẵn sàng."}, ensure_ascii=False).encode('utf-8'))
                return

            if ACTIVE_CLIENT_GUI.is_running:
                self.send_response(400)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.end_headers()
                self.wfile.write(json.dumps({"status": "busy", "message": "Tiến trình RPA đang chạy trên máy trạm. Vui lòng chờ hoàn thành."}, ensure_ascii=False).encode('utf-8'))
                return

            from_d = body.get("from_date", "").strip()
            to_d = body.get("to_date", "").strip()
            srv = body.get("server_url", "").strip()
            thang = body.get("thang", None)
            nam = body.get("nam", None)
            tai_chua_de_nghi = bool(body.get("taiChuaDeNghi", False) or body.get("tai_chua_de_nghi", False))
            from_stt = body.get("fromSTT", body.get("from_stt", None))
            to_stt = body.get("toSTT", body.get("to_stt", None))
            filter_col5 = body.get("filterCol5", body.get("filter_col5", "1"))
            tai_canh_bao = bool(body.get("taiCanhBao", body.get("tai_canh_bao", True)))

            if path == '/api/run-flow-b':
                ACTIVE_CLIENT_GUI.trigger_flow_from_web(
                    'B', from_d, to_d, srv, thang=thang, nam=nam, tai_chua_de_nghi=tai_chua_de_nghi
                )
                self.send_response(200)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.end_headers()
                self.wfile.write(json.dumps({"status": "started", "flow": "B", "message": "Đã khởi chạy Luồng B trên máy trạm!"}, ensure_ascii=False).encode('utf-8'))
            else:
                ACTIVE_CLIENT_GUI.trigger_flow_from_web(
                    'C', from_d, to_d, srv, thang=thang, nam=nam,
                    from_stt=from_stt, to_stt=to_stt, filter_col5=filter_col5, tai_canh_bao=tai_canh_bao
                )
                self.send_response(200)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.end_headers()
                self.wfile.write(json.dumps({"status": "started", "flow": "C", "message": "Đã khởi chạy Luồng C trên máy trạm!"}, ensure_ascii=False).encode('utf-8'))
        else:
            self.send_response(404)
            self.end_headers()


class ClientRPAGui:
    def __init__(self, root):
        global ACTIVE_CLIENT_GUI
        ACTIVE_CLIENT_GUI = self

        self.root = root
        self.root.title("CheckBHYT - Client RPA Runner (Local Web Bridge)")
        self.root.geometry("720x790")
        self.root.resizable(False, False)

        # Trạng thái thời gian thực phục vụ WebApp Bridge
        self.is_running = False
        self.recent_logs = []
        self.last_status = {"status": "idle", "flow": None, "message": "Sẵn sàng", "error": None}

        # Màu sắc Glassmorphic Dark-Theme
        self.bg_color = "#0b1329"
        self.card_bg = "#1e293b"
        self.text_main = "#f8fafc"
        self.text_sec = "#94a3b8"
        self.accent_blue = "#3b82f6"
        self.accent_green = "#10b981"
        self.accent_orange = "#f59e0b"
        self.accent_red = "#ef4444"

        self.root.configure(bg=self.bg_color)

        # Variables (Mặc định Từ ngày = đầu tháng, Đến ngày = hôm qua)
        default_to = datetime.date.today() - datetime.timedelta(days=1)
        default_from = default_to.replace(day=1)
        self.server_url = tk.StringVar(value="http://127.0.0.1:8000")
        self.from_date = tk.StringVar(value=default_from.strftime("%Y-%m-%d"))
        self.to_date = tk.StringVar(value=default_to.strftime("%Y-%m-%d"))
        self.status_msg = tk.StringVar(value="Sẵn sàng thực thi.")
        self.portal_cskcb = tk.StringVar(value="66232")
        self.portal_user = tk.StringVar(value="066091019320")
        self.portal_pass = tk.StringVar(value="Nguyenhong123@")
        self.portal_url = tk.StringVar(value="https://gdbhyt.baohiemxahoi.gov.vn/")
        self.b_thang = tk.StringVar(value=str(default_to.month))
        self.b_nam = tk.StringVar(value=str(default_to.year))
        self.b_tai_chua_de_nghi = tk.BooleanVar(value=False)
        self.c_from_stt = tk.StringVar(value="1")
        self.c_to_stt = tk.StringVar(value="100")
        self.c_tai_canh_bao = tk.BooleanVar(value=True)

        self._log_lock = threading.Lock()
        self.rpa_service = PortalAutomationService(
            session_file=SESSION_FILE,
            upload_dir=TEMP_DIR,
            temp_error_dir=TEMP_ERROR_DIR,
            captcha_manager=CaptchaManager(),
            default_log_func=self.log,
        )

        self.load_config()
        self.create_widgets()
        self.start_http_bridge()

    def start_http_bridge(self):
        """Khởi chạy HTTP Bridge Server nền tại cổng 8765"""
        def run_server():
            for host in ['0.0.0.0', '127.0.0.1']:
                try:
                    server = ThreadingHTTPServer((host, 8765), ClientAgentHTTPHandler)
                    self.log(f"Local Web Bridge đã sẵn sàng tại {host}:8765 ✅")
                    server.serve_forever()
                    break
                except Exception as e:
                    self.log(f"Lưu ý Local Bridge ({host}:8765): {e}")

        t = threading.Thread(target=run_server, daemon=True)
        t.start()

    def trigger_flow_from_web(
        self,
        flow_type: str,
        from_d: str,
        to_d: str,
        server_url: str,
        thang=None,
        nam=None,
        tai_chua_de_nghi=False,
        from_stt=None,
        to_stt=None,
        filter_col5="1",
        tai_canh_bao=True,
    ):
        """WebApp kích hoạt chạy Luồng B hoặc C từ xa trên máy trạm này"""
        if from_d:
            self.root.after(0, lambda: self.from_date.set(from_d))
        if to_d:
            self.root.after(0, lambda: self.to_date.set(to_d))
        if server_url:
            self.root.after(0, lambda: self.server_url.set(server_url))
        if thang is not None:
            self.root.after(0, lambda: self.b_thang.set(str(thang)))
        if nam is not None:
            self.root.after(0, lambda: self.b_nam.set(str(nam)))
        if from_stt is not None:
            self.root.after(0, lambda: self.c_from_stt.set(str(from_stt)))
        if to_stt is not None:
            self.root.after(0, lambda: self.c_to_stt.set(str(to_stt)))

        self.save_config()
        self.root.after(0, lambda: self._set_action_buttons_state(tk.DISABLED))

        self.is_running = True
        self.last_status = {
            "status": "running",
            "flow": flow_type,
            "message": f"Đang chạy Luồng {flow_type} từ WebApp...",
            "error": None
        }

        if flow_type == 'B':
            threading.Thread(
                target=self._run_flow_b_worker,
                kwargs={"is_from_web": True, "thang": thang, "nam": nam, "tai_chua_de_nghi": tai_chua_de_nghi},
                daemon=True,
            ).start()
        else:
            self.root.after(0, lambda: self.c_tai_canh_bao.set(bool(tai_canh_bao)))
            threading.Thread(
                target=self._run_flow_c_worker,
                kwargs={
                    "is_from_web": True,
                    "from_stt": from_stt,
                    "to_stt": to_stt,
                    "filter_col5": filter_col5,
                    "tai_canh_bao": bool(tai_canh_bao),
                    "thang": thang,
                    "nam": nam,
                },
                daemon=True,
            ).start()

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                    self.server_url.set(cfg.get("server_url", "http://127.0.0.1:8000"))
                    default_to = datetime.date.today() - datetime.timedelta(days=1)
                    default_from = default_to.replace(day=1)
                    cur_ym_prefix = default_to.strftime("%Y-%m-")
                    saved_from = str(cfg.get("from_date", "") or "").strip()
                    if saved_from.startswith(cur_ym_prefix):
                        self.from_date.set(saved_from)
                    else:
                        self.from_date.set(default_from.strftime("%Y-%m-%d"))
                    self.to_date.set(default_to.strftime("%Y-%m-%d"))
                    self.portal_cskcb.set(cfg.get("portal_cskcb", "66232"))
                    self.portal_user.set(cfg.get("portal_user", "066091019320"))
                    self.portal_pass.set(cfg.get("portal_pass", "Nguyenhong123@"))
                    self.portal_url.set(cfg.get("portal_url", "https://gdbhyt.baohiemxahoi.gov.vn/"))
                    self.c_tai_canh_bao.set(bool(cfg.get("c_tai_canh_bao", True)))
            except Exception:
                pass

    def save_config(self):
        cfg = {
            "server_url": self.server_url.get().strip(),
            "from_date": self.from_date.get().strip(),
            "to_date": self.to_date.get().strip(),
            "portal_cskcb": self.portal_cskcb.get().strip(),
            "portal_user": self.portal_user.get().strip(),
            "portal_pass": self.portal_pass.get().strip(),
            "portal_url": self.portal_url.get().strip(),
            "c_tai_canh_bao": bool(self.c_tai_canh_bao.get()),
        }
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=4)
        except Exception:
            pass

    def log(self, text):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        entry = f"[{ts}] {text}"
        with self._log_lock:
            self.recent_logs.append(entry)
            if len(self.recent_logs) > 500:
                self.recent_logs.pop(0)

        def _append_ui():
            try:
                if hasattr(self, "txt_log"):
                    self.txt_log.configure(state=tk.NORMAL)
                    self.txt_log.insert(tk.END, entry + "\n")
                    self.txt_log.see(tk.END)
                    self.txt_log.configure(state=tk.DISABLED)
            except Exception:
                pass

        try:
            if threading.current_thread() is threading.main_thread():
                _append_ui()
                self.root.update_idletasks()
            else:
                self.root.after(0, _append_ui)
        except Exception:
            pass

    def create_widgets(self):
        # Header
        hdr = tk.Frame(self.root, bg=self.bg_color)
        hdr.pack(fill=tk.X, padx=25, pady=(15, 10))

        tk.Label(hdr, text="CheckBHYT - Client RPA Runner", font=("Segoe UI", 16, "bold"), bg=self.bg_color, fg=self.accent_blue).pack(anchor=tk.W)
        tk.Label(hdr, text="Công cụ tự động hóa Cổng BHYT chạy trực tiếp trên Máy trạm & tự động đẩy file lên Server", font=("Segoe UI", 9), bg=self.bg_color, fg=self.text_sec).pack(anchor=tk.W)

        # Card 1: Server Config
        card1 = tk.Frame(self.root, bg=self.card_bg, padx=15, pady=12)
        card1.pack(fill=tk.X, padx=25, pady=(0, 10))

        tk.Label(card1, text="1. ĐỊA CHỈ MÁY CHỦ WEBAPP (SERVER LAN URL)", font=("Segoe UI", 9, "bold"), bg=self.card_bg, fg=self.text_sec).pack(anchor=tk.W)
        
        srv_frame = tk.Frame(card1, bg=self.card_bg)
        srv_frame.pack(fill=tk.X, pady=(4, 0))

        ent_srv = tk.Entry(srv_frame, textvariable=self.server_url, font=("Segoe UI", 10, "bold"), bg="#0f172a", fg="#60a5fa", insertbackground=self.text_main, bd=1, relief=tk.SOLID)
        ent_srv.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4)

        btn_fetch = tk.Button(srv_frame, text="Đồng bộ cấu hình từ Server", command=self.fetch_server_config, font=("Segoe UI", 8, "bold"), bg="#334155", fg=self.text_main, bd=0, cursor="hand2")
        btn_fetch.pack(side=tk.RIGHT, padx=(8, 0), ipady=4, ipadx=8)

        # Card 2: Date Range
        card2 = tk.Frame(self.root, bg=self.card_bg, padx=15, pady=12)
        card2.pack(fill=tk.X, padx=25, pady=(0, 10))

        tk.Label(card2, text="2. KHOẢNG NGÀY ĐỐI SOÁT & CẤU HÌNH LUỒNG B", font=("Segoe UI", 9, "bold"), bg=self.card_bg, fg=self.text_sec).pack(anchor=tk.W)

        date_frame = tk.Frame(card2, bg=self.card_bg)
        date_frame.pack(fill=tk.X, pady=(4, 0))

        tk.Label(date_frame, text="Từ ngày:", font=("Segoe UI", 9), bg=self.card_bg, fg=self.text_main).pack(side=tk.LEFT)
        tk.Entry(date_frame, textvariable=self.from_date, font=("Segoe UI", 10), bg="#0f172a", fg=self.text_main, insertbackground=self.text_main, bd=1, relief=tk.SOLID, width=12).pack(side=tk.LEFT, padx=(5, 10), ipady=3)

        tk.Label(date_frame, text="Đến ngày:", font=("Segoe UI", 9), bg=self.card_bg, fg=self.text_main).pack(side=tk.LEFT)
        tk.Entry(date_frame, textvariable=self.to_date, font=("Segoe UI", 10), bg="#0f172a", fg=self.text_main, insertbackground=self.text_main, bd=1, relief=tk.SOLID, width=12).pack(side=tk.LEFT, padx=(5, 15), ipady=3)

        # Cấu hình riêng cho Luồng B
        tk.Label(date_frame, text="Tháng (B):", font=("Segoe UI", 9, "bold"), bg=self.card_bg, fg="#38bdf8").pack(side=tk.LEFT)
        tk.Entry(date_frame, textvariable=self.b_thang, font=("Segoe UI", 10, "bold"), bg="#0f172a", fg="#38bdf8", insertbackground=self.text_main, bd=1, relief=tk.SOLID, width=3, justify="center").pack(side=tk.LEFT, padx=(4, 8), ipady=3)

        tk.Label(date_frame, text="Năm:", font=("Segoe UI", 9, "bold"), bg=self.card_bg, fg="#38bdf8").pack(side=tk.LEFT)
        tk.Entry(date_frame, textvariable=self.b_nam, font=("Segoe UI", 10, "bold"), bg="#0f172a", fg="#38bdf8", insertbackground=self.text_main, bd=1, relief=tk.SOLID, width=5, justify="center").pack(side=tk.LEFT, padx=(4, 10), ipady=3)

        chk_chua = tk.Checkbutton(date_frame, text="Tải gộp Chưa ĐN", variable=self.b_tai_chua_de_nghi, font=("Segoe UI", 8, "bold"), bg=self.card_bg, fg="#cbd5e1", selectcolor="#0f172a", activebackground=self.card_bg, activeforeground="#ffffff")
        chk_chua.pack(side=tk.LEFT)

        stt_frame = tk.Frame(card2, bg=self.card_bg)
        stt_frame.pack(fill=tk.X, pady=(6, 0))
        tk.Label(stt_frame, text="Luồng C - Từ STT:", font=("Segoe UI", 8), bg=self.card_bg, fg=self.text_sec).pack(side=tk.LEFT)
        tk.Entry(stt_frame, textvariable=self.c_from_stt, font=("Segoe UI", 9), bg="#0f172a", fg=self.text_main, insertbackground=self.text_main, bd=1, relief=tk.SOLID, width=6, justify="center").pack(side=tk.LEFT, padx=(5, 10), ipady=2)
        tk.Label(stt_frame, text="Đến STT:", font=("Segoe UI", 8), bg=self.card_bg, fg=self.text_sec).pack(side=tk.LEFT)
        tk.Entry(stt_frame, textvariable=self.c_to_stt, font=("Segoe UI", 9), bg="#0f172a", fg=self.text_main, insertbackground=self.text_main, bd=1, relief=tk.SOLID, width=6, justify="center").pack(side=tk.LEFT, padx=(5, 12), ipady=2)
        chk_cb = tk.Checkbutton(stt_frame, text="Tải kèm HS cảnh báo", variable=self.c_tai_canh_bao, font=("Segoe UI", 8, "bold"), bg=self.card_bg, fg="#fbbf24", selectcolor="#0f172a", activebackground=self.card_bg, activeforeground="#ffffff")
        chk_cb.pack(side=tk.LEFT)

        # Card 3: Action Buttons
        card3 = tk.Frame(self.root, bg=self.card_bg, padx=15, pady=12)
        card3.pack(fill=tk.X, padx=25, pady=(0, 10))

        tk.Label(card3, text="3. KÍCH HOẠT TỰ ĐỘNG HÓA TẠI MÁY NÀY", font=("Segoe UI", 9, "bold"), bg=self.card_bg, fg=self.accent_orange).pack(anchor=tk.W, pady=(0, 8))

        btn_box = tk.Frame(card3, bg=self.card_bg)
        btn_box.pack(fill=tk.X)

        self.btn_flow_b = tk.Button(
            btn_box, 
            text="🤖 Chạy Luồng B\n(Tải DS đã gửi & Đối soát)", 
            command=self.start_flow_b, 
            font=("Segoe UI", 9, "bold"), 
            bg=self.accent_blue, 
            fg=self.text_main, 
            activebackground="#2563eb", 
            activeforeground="white", 
            bd=0, 
            cursor="hand2"
        )
        self.btn_flow_b.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=8, padx=(0, 5))

        self.btn_flow_c = tk.Button(
            btn_box, 
            text="⚠️ Chạy Luồng C\n(Tải DS lỗi 3176 & Đối soát)", 
            command=self.start_flow_c, 
            font=("Segoe UI", 9, "bold"), 
            bg="#d97706", 
            fg=self.text_main, 
            activebackground="#b45309", 
            activeforeground="white", 
            bd=0, 
            cursor="hand2"
        )
        self.btn_flow_c.pack(side=tk.RIGHT, fill=tk.X, expand=True, ipady=8, padx=(5, 0))

        self.btn_flow_bc = tk.Button(
            card3,
            text="🚀 Chạy gộp B + C + Đối soát (Luồng B >> Luồng C >> Nạp CSDL 1 lần)",
            command=self.start_flow_bc,
            font=("Segoe UI", 9, "bold"),
            bg=self.accent_green,
            fg=self.text_main,
            activebackground="#059669",
            activeforeground="white",
            bd=0,
            cursor="hand2"
        )
        self.btn_flow_bc.pack(fill=tk.X, pady=(8, 0), ipady=7)

        # Card 4: Realtime Log Console
        card4 = tk.Frame(self.root, bg=self.card_bg, padx=15, pady=10)
        card4.pack(fill=tk.BOTH, expand=True, padx=25, pady=(0, 15))

        tk.Label(card4, text="TIẾN TRÌNH THỰC THI (LOG CONSOLE)", font=("Segoe UI", 9, "bold"), bg=self.card_bg, fg=self.text_sec).pack(anchor=tk.W, pady=(0, 5))

        log_inner = tk.Frame(card4, bg=self.card_bg)
        log_inner.pack(fill=tk.BOTH, expand=True)

        self.txt_log = tk.Text(log_inner, height=10, bg="#0f172a", fg=self.accent_green, bd=1, relief=tk.SOLID, font=("Consolas", 9), wrap=tk.WORD)
        self.txt_log.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        sbar = tk.Scrollbar(log_inner, command=self.txt_log.yview)
        sbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.txt_log.configure(yscrollcommand=sbar.set)

        self.log("CheckBHYT Client RPA Runner đã sẵn sàng.")
        self.log("Trình duyệt Chromium sẽ mở trực tiếp trên màn hình máy này khi bấm nút.")

    def fetch_server_config(self):
        srv = self.server_url.get().strip().rstrip("/")
        try:
            self.log(f"Đang kết nối đến máy chủ: {srv}...")
            r = requests.get(f"{srv}/api/client/config", timeout=5)
            if r.status_code == 200:
                data = r.json()
                if data.get("portal_cskcb"): self.portal_cskcb.set(data["portal_cskcb"])
                if data.get("portal_username"): self.portal_user.set(data["portal_username"])
                if data.get("portal_password"): self.portal_pass.set(data["portal_password"])
                if data.get("portal_url"): self.portal_url.set(data["portal_url"])
                self.save_config()
                self.log("Đồng bộ cấu hình từ Server thành công! ✅")
                messagebox.showinfo("Thành công", "Đã đồng bộ thông tin tài khoản Cổng BHYT từ máy chủ!")
            else:
                self.log(f"Máy chủ phản hồi mã {r.status_code}.")
        except Exception as e:
            self.log(f"Lỗi kết nối máy chủ: {e}")
            messagebox.showwarning("Lỗi kết nối", f"Không thể kết nối tới {srv}. Vui lòng kiểm tra địa chỉ IP Server.")

    def _sync_rpa_config(self):
        self.rpa_service.update_config(
            base_url=self.portal_url.get().strip(),
            ma_cskcb=self.portal_cskcb.get().strip(),
            username=self.portal_user.get().strip(),
            password=self.portal_pass.get().strip(),
        )

    def _set_action_buttons_state(self, state):
        for btn in (getattr(self, "btn_flow_b", None), getattr(self, "btn_flow_c", None), getattr(self, "btn_flow_bc", None)):
            if btn is not None:
                try:
                    btn.configure(state=state)
                except Exception:
                    pass

    def start_flow_b(self):
        self.save_config()
        self._set_action_buttons_state(tk.DISABLED)
        self.is_running = True
        self.last_status = {"status": "running", "flow": "B", "message": "Đang khởi chạy Luồng B...", "error": None}
        threading.Thread(
            target=self._run_flow_b_worker,
            kwargs={
                "is_from_web": False,
                "thang": self.b_thang.get().strip(),
                "nam": self.b_nam.get().strip(),
                "tai_chua_de_nghi": bool(self.b_tai_chua_de_nghi.get())
            },
            daemon=True
        ).start()

    def _run_flow_b_worker(self, is_from_web: bool = False, thang=None, nam=None, tai_chua_de_nghi: bool = False):
        from_d = self.from_date.get().strip()
        to_d = self.to_date.get().strip()
        srv = self.server_url.get().strip().rstrip("/")
        clean_from = from_d.replace('-', '').replace('/', '')
        clean_to = to_d.replace('-', '').replace('/', '')
        use_thang = thang if (thang is not None and str(thang).strip()) else self.b_thang.get().strip()
        use_nam = nam if (nam is not None and str(nam).strip()) else self.b_nam.get().strip()

        self.is_running = True
        self._sync_rpa_config()
        self.last_status = {
            "status": "running",
            "flow": "B",
            "message": f"Đang chạy Luồng B (Tháng {use_thang}/{use_nam}, Tải gộp Chưa ĐN: {tai_chua_de_nghi})...",
            "error": None
        }
        self.log(f"=== BẮT ĐẦU LUỒNG B (THÁNG {use_thang}/{use_nam} - TẢI GỘP CHƯA ĐN: {tai_chua_de_nghi}) ===")

        try:
            res = self.rpa_service.run_flow_b(
                log_func=self.log,
                client_token="",
                thang=use_thang,
                tai_chua_de_nghi=bool(tai_chua_de_nghi),
                nam=use_nam,
            )
            if res.get("status") != "success":
                msg = res.get("message", "Luồng B không hoàn tất.")
                self.last_status = {"status": res.get("status", "error"), "flow": "B", "message": msg, "error": msg}
                return

            dest_final = res.get("file_path") or os.path.join(TEMP_DIR, "listbh.xlsx")
            row_count = res.get("rows", 0)
            target_month = res.get("month", use_thang)

            if is_from_web and srv:
                self.log(f"Đang gửi kết quả về WebApp Server ({clean_from} - {clean_to})...")
                with open(dest_final, "rb") as f:
                    resp = requests.post(
                        f"{srv}/api/automation/v2/upload-and-reconcile",
                        data={"flow": "B", "fromDate": clean_from, "toDate": clean_to},
                        files={"file": ("listbh.xlsx", f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                        timeout=600,
                    )
                if resp.status_code != 200:
                    raise Exception(f"Máy chủ trả về mã {resp.status_code}: {resp.text}")
                self.log("Đã gửi listbh.xlsx và đối soát trên WebApp thành công ✅")

            self.last_status = {
                "status": "success",
                "flow": "B",
                "message": f"Tải thành công {row_count} bản ghi danh sách đề nghị thanh toán Tháng {target_month}.",
                "error": None
            }
            self.log(f"=== HOÀN THÀNH LUỒNG B: {row_count} BẢN GHI (THÁNG {target_month}) ===")

        except Exception as e:
            self.last_status = {"status": "error", "flow": "B", "message": str(e), "error": str(e)}
            self.log(f"LỖI LUỒNG B: {str(e)}")
            if not is_from_web:
                self.root.after(0, lambda err=str(e): messagebox.showerror("Lỗi Luồng B", err))
        finally:
            self.is_running = False
            self.root.after(0, lambda: self._set_action_buttons_state(tk.NORMAL))

    def start_flow_c(self):
        self.save_config()
        self._set_action_buttons_state(tk.DISABLED)
        self.is_running = True
        self.last_status = {"status": "running", "flow": "C", "message": "Đang khởi chạy Luồng C...", "error": None}
        threading.Thread(
            target=self._run_flow_c_worker,
            kwargs={"is_from_web": False},
            daemon=True,
        ).start()

    def _run_flow_c_worker(self, is_from_web: bool = False, from_stt=None, to_stt=None, filter_col5="1", tai_canh_bao=None, thang=None, nam=None):
        from_d = self.from_date.get().strip()
        to_d = self.to_date.get().strip()
        srv = self.server_url.get().strip().rstrip("/")
        clean_from = from_d.replace('-', '').replace('/', '')
        clean_to = to_d.replace('-', '').replace('/', '')

        try:
            use_from_stt = int(from_stt if from_stt is not None else self.c_from_stt.get().strip() or 1)
        except Exception:
            use_from_stt = 1
        try:
            use_to_stt = int(to_stt if to_stt is not None else self.c_to_stt.get().strip() or 100)
        except Exception:
            use_to_stt = 100
        use_filter_col5 = str(filter_col5 if filter_col5 is not None else "1").strip()
        use_tai_cb = bool(self.c_tai_canh_bao.get()) if tai_canh_bao is None else bool(tai_canh_bao)
        use_thang = thang if (thang is not None and str(thang).strip()) else self.b_thang.get().strip()
        use_nam = nam if (nam is not None and str(nam).strip()) else self.b_nam.get().strip()

        self.is_running = True
        self._sync_rpa_config()
        self.last_status = {"status": "running", "flow": "C", "message": "Đang chạy Luồng C (Tải danh sách lỗi chi tiết)...", "error": None}
        self.log(f"=== BẮT ĐẦU LUỒNG C (STT {use_from_stt} -> {use_to_stt}, Kèm HS cảnh báo: {'CÓ' if use_tai_cb else 'KHÔNG'}) ===")

        try:
            res = self.rpa_service.run_flow_c(
                from_stt=use_from_stt,
                to_stt=use_to_stt,
                filter_col5=use_filter_col5,
                log_func=self.log,
                client_token="",
                tai_canh_bao=use_tai_cb,
                thang=use_thang,
                nam=use_nam,
            )
            flow_status = res.get("status", "success")
            if flow_status == "stopped":
                self.last_status = {"status": "stopped", "flow": "C", "message": res.get("message", "Đã dừng."), "error": None}
                return

            merged_file = res.get("file_path") or os.path.join(TEMP_DIR, "HoSoLoiChiTiet.xlsx")
            failed_cnt = res.get("failed_count", 0)

            self.log(f"Đang đẩy file {merged_file} lên máy chủ {srv} để đối soát...")
            with open(merged_file, "rb") as f:
                r_sync = requests.post(
                    f"{srv}/api/automation/v2/upload-and-reconcile",
                    data={"flow": "C", "fromDate": clean_from, "toDate": clean_to},
                    files={"file": ("HoSoLoiChiTiet.xlsx", f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                    timeout=600,
                )

            if r_sync.status_code == 200:
                res_data = r_sync.json()
                base_msg = res_data.get('message', 'Thành công')
                if flow_status == "partial":
                    warn_msg = f"CẢNH BÁO: Có {failed_cnt} gói lỗi tải thất bại! Đã đối soát phần còn lại: {base_msg}"
                    self.last_status = {"status": "partial", "flow": "C", "message": warn_msg, "error": warn_msg}
                    self.log(f"⚠️ {warn_msg}")
                    if not is_from_web:
                        self.root.after(0, lambda m=warn_msg: messagebox.showwarning("Cảnh báo Luồng C", m))
                else:
                    self.last_status = {"status": "success", "flow": "C", "message": base_msg, "error": None}
                    self.log("=== ĐỐI SOÁT C HOÀN TẤT THÀNH CÔNG! ✅ ===")
                    self.log(f"Kết quả: {base_msg}")
                    if not is_from_web:
                        self.root.after(0, lambda m=base_msg: messagebox.showinfo("Thành công", f"Đã hoàn thành Đối soát C trên máy chủ!\n{m}"))
            else:
                err_text = r_sync.text
                self.last_status = {"status": "error", "flow": "C", "message": f"Máy chủ trả về lỗi: {err_text}", "error": err_text}
                self.log(f"Lỗi đối soát: {err_text}")
                if not is_from_web:
                    self.root.after(0, lambda m=err_text: messagebox.showerror("Lỗi đối soát", f"Máy chủ trả về lỗi: {m}"))

        except Exception as e:
            self.last_status = {"status": "error", "flow": "C", "message": str(e), "error": str(e)}
            self.log(f"LỖI THỰC THI: {e}")
            if not is_from_web:
                self.root.after(0, lambda m=str(e): messagebox.showerror("Lỗi", f"Lỗi Luồng C: {m}"))
        finally:
            self.is_running = False
            self.root.after(0, lambda: self._set_action_buttons_state(tk.NORMAL))

    def start_flow_bc(self):
        self.save_config()
        self._set_action_buttons_state(tk.DISABLED)
        self.is_running = True
        self.last_status = {"status": "running", "flow": "BC", "message": "Đang khởi chạy chuỗi B + C + Đối soát...", "error": None}
        threading.Thread(
            target=self._run_flow_bc_worker,
            daemon=True,
        ).start()

    def _run_flow_bc_worker(self):
        from_d = self.from_date.get().strip()
        to_d = self.to_date.get().strip()
        srv = self.server_url.get().strip().rstrip("/")
        clean_from = from_d.replace('-', '').replace('/', '')
        clean_to = to_d.replace('-', '').replace('/', '')
        use_thang = self.b_thang.get().strip()
        use_nam = self.b_nam.get().strip()
        tai_chua = bool(self.b_tai_chua_de_nghi.get())

        try:
            use_from_stt = int(self.c_from_stt.get().strip() or 1)
        except Exception:
            use_from_stt = 1
        try:
            use_to_stt = int(self.c_to_stt.get().strip() or 100)
        except Exception:
            use_to_stt = 100

        self.is_running = True
        self._sync_rpa_config()
        self.log(f"=== BẮT ĐẦU CHUỖI B >> C >> ĐỐI SOÁT (B: Tháng {use_thang}/{use_nam} | C: STT {use_from_stt}-{use_to_stt}) ===")

        try:
            # Bước 1/3: Luồng B
            self.log("▶ Bước 1/3: Chạy Luồng B...")
            res_b = self.rpa_service.run_flow_b(
                log_func=self.log,
                client_token="",
                thang=use_thang,
                tai_chua_de_nghi=tai_chua,
                nam=use_nam,
            )
            if res_b.get("status") != "success":
                msg_b = res_b.get("message", "Luồng B không hoàn tất.")
                self.last_status = {"status": res_b.get("status", "error"), "flow": "BC", "message": msg_b, "error": msg_b}
                return

            path_b = res_b.get("file_path") or os.path.join(TEMP_DIR, "listbh.xlsx")
            rows_b = res_b.get("rows", 0)

            # Bước 2/3: Luồng C
            use_tai_cb = bool(self.c_tai_canh_bao.get())
            self.log(f"▶ Bước 2/3: Chạy Luồng C (Kèm HS cảnh báo: {'CÓ' if use_tai_cb else 'KHÔNG'})...")
            res_c = self.rpa_service.run_flow_c(
                from_stt=use_from_stt,
                to_stt=use_to_stt,
                filter_col5="1",
                log_func=self.log,
                client_token="",
                tai_canh_bao=use_tai_cb,
                thang=use_thang,
                nam=use_nam,
            )
            status_c = res_c.get("status", "success")
            if status_c not in ("success", "partial"):
                msg_c = res_c.get("message", "Luồng C không hoàn tất.")
                self.last_status = {"status": status_c, "flow": "BC", "message": msg_c, "error": msg_c}
                return

            is_partial = (status_c == "partial")
            failed_cnt = res_c.get("failed_count", 0)
            path_c = res_c.get("file_path") or os.path.join(TEMP_DIR, "HoSoLoiChiTiet.xlsx")

            # Bước 3/3 (Phương án 2): Gửi đồng thời cả 2 tệp lên Server để đối soát 1 lần
            self.log(f"▶ Bước 3/3: Đẩy cả listbh.xlsx ({rows_b} ca) + HoSoLoiChiTiet.xlsx lên {srv} để đối soát...")
            with open(path_b, "rb") as fb, open(path_c, "rb") as fc:
                r_sync = requests.post(
                    f"{srv}/api/automation/v2/upload-bc-and-reconcile",
                    data={"fromDate": clean_from, "toDate": clean_to},
                    files={
                        "listbh_file": ("listbh.xlsx", fb, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                        "loi_file": ("HoSoLoiChiTiet.xlsx", fc, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                    },
                    timeout=600,
                )

            if r_sync.status_code != 200:
                raise Exception(f"Máy chủ trả về mã {r_sync.status_code}: {r_sync.text}")

            res_data = r_sync.json()
            base_msg = res_data.get("message", "Hoàn tất")
            if is_partial:
                warn_msg = f"CẢNH BÁO: Luồng C thiếu {failed_cnt} gói lỗi! Đã đối soát phần còn lại: {base_msg}"
                self.last_status = {"status": "partial", "flow": "BC", "message": warn_msg, "error": warn_msg}
                self.log(f"⚠️ {warn_msg}")
                self.root.after(0, lambda m=warn_msg: messagebox.showwarning("Hoàn tất B+C (Có cảnh báo)", m))
            else:
                self.last_status = {"status": "success", "flow": "BC", "message": base_msg, "error": None}
                self.log(f"=== HOÀN TẤT TOÀN BỘ CHUỖI B + C + ĐỐI SOÁT! ✅ ({base_msg}) ===")
                self.root.after(0, lambda m=base_msg: messagebox.showinfo("Hoàn tất B + C + Đối soát", m))
        except Exception as e:
            self.last_status = {"status": "error", "flow": "BC", "message": str(e), "error": str(e)}
            self.log(f"LỖI CHUỖI B + C: {e}")
            self.root.after(0, lambda m=str(e): messagebox.showerror("Lỗi chuỗi B + C", m))
        finally:
            self.is_running = False
            self.root.after(0, lambda: self._set_action_buttons_state(tk.NORMAL))


if __name__ == "__main__":
    root = tk.Tk()
    app = ClientRPAGui(root)
    root.mainloop()
