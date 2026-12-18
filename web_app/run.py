import sys
import os
import socket
import datetime

_LOG_STREAM_HANDLES = []


def ensure_std_streams(log_path: str = None):
    """Đảm bảo sys.stdout và sys.stderr không bị None khi chạy ngầm qua pythonw.exe / Task Scheduler."""
    os.environ["PYTHONIOENCODING"] = "utf-8"
    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("PYTHONUNBUFFERED", "1")

    if sys.stdout is not None and sys.stderr is not None:
        return

    if not log_path:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        log_path = os.path.join(project_root, "web_app_server.log")

    try:
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
        stream = open(log_path, "a", encoding="utf-8", errors="replace", buffering=1)
        _LOG_STREAM_HANDLES.append(stream)
    except Exception:
        stream = open(os.devnull, "w", encoding="utf-8", errors="replace")
        _LOG_STREAM_HANDLES.append(stream)

    wrote_header = False
    if sys.stdout is None:
        sys.stdout = stream
        wrote_header = True
    if sys.stderr is None:
        sys.stderr = stream
        wrote_header = True

    if wrote_header:
        try:
            stream.write(
                f"\n--- AUTOSTART PYTHONW ({sys.executable}): "
                f"{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ---\n"
            )
            stream.flush()
        except Exception:
            pass


ensure_std_streams()

# Tự động cấu hình mã hóa UTF-8 trên Windows để không bị lỗi Unicode charmap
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

# Hướng dẫn IT cài đặt nếu thiếu thư viện

try:
    import fastapi
    import uvicorn
    import sqlalchemy
    import jinja2
    import pandas
except ImportError as e:
    print("[ERROR] THIEU THU VIEN HOAC PHU THUOC!")
    print(f"Chi tiet loi: {e}")
    print("\nVui long cai dat thu vien bang lenh:")
    print("  pip install -r requirements.txt")
    sys.exit(1)

def get_lan_ip():
    """
    Tự động quét và lấy địa chỉ IP LAN hiện tại của máy chủ host
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # Không cần kết nối thật, chỉ lấy IP interface hoạt động
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
    except Exception:
        # Fallback về localhost nếu không có mạng
        ip = '127.0.0.1'
    finally:
        s.close()
    return ip

if __name__ == "__main__":
    app_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(app_dir)
    sys.path.insert(0, app_dir)
    
    # Hỗ trợ truyền tham số --port hoặc biến môi trường BHYT_PORT từ công cụ Launcher
    import argparse
    parser = argparse.ArgumentParser(description="Khởi chạy CheckBHYT WebApp")
    parser.add_argument("--port", type=int, default=int(os.environ.get("BHYT_PORT", 8000)), help="Cổng chạy dịch vụ")
    parser.add_argument("--reload", action="store_true", help="Bật chế độ tự động tải lại khi sửa code (chỉ dùng cho dev)")
    args = parser.parse_known_args()[0]
    
    lan_ip = get_lan_ip()
    port = args.port
    
    print("==================================================================")
    print("   HE THONG DOI SOAT BHYT MANG NOI BO (LAN WEBAPP) - BNH          ")
    print("==================================================================")
    print(f"[*] May chu dang khoi chay tai IP LAN: {lan_ip}")
    print(f"[*] Cac khoa lam sang truy cap qua dia chi:")
    print(f"    http://{lan_ip}:{port}")
    print("------------------------------------------------------------------")
    print("[*] Tai khoan admin mac dinh:")
    print("   - Username: admin")
    print("   - Password: adminBHYT2026")
    print("   (Vui long dang nhap bang quyen IT de cau hinh SQL HIS va tao tk)")
    print("==================================================================")
    print("Khoi dong may chu uvicorn...")
    
    # Mặc định tắt reload khi chạy ổn định để tránh nhân bản worker gây tranh chấp cổng
    is_reload = bool(args.reload or os.environ.get("BHYT_RELOAD") == "1")
    use_colors = bool(getattr(sys.stdout, "isatty", lambda: False)())
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=is_reload, use_colors=use_colors)
