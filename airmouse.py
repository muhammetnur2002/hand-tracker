"""El Air Mouse — Windows 10/11, Python 3.10+, no pip dependencies.
Keep index.html alongside this file. Run: py airmouse.py
Physical Esc or Ctrl+C disables control. No external network or file access.
"""
import ctypes
import http.server
import json
import math
import pathlib
import secrets
import sys
import threading
import time
import webbrowser

HOST = "127.0.0.1"
TOKEN = secrets.token_urlsafe(32)
LOCK = threading.RLock()
ARMED = False
DOWN = False
LAST = 0.0
USER = None
PORT = 0
PAGE = b""

def mouse_flag(flag):
    USER.mouse_event(flag, 0, 0, 0, 0)

def release():
    global DOWN
    if DOWN:
        try:
            mouse_flag(0x0004)
        finally:
            DOWN = False

def disarm():
    global ARMED
    release()
    ARMED = False

def position(x, y):
    if type(x) not in (int, float) or type(y) not in (int, float):
        raise ValueError("Invalid cursor position")
    if not (math.isfinite(x) and math.isfinite(y) and 0 <= x <= 1 and 0 <= y <= 1):
        raise ValueError("Invalid cursor position")
    # Use the primary display; DPI awareness avoids scaled coordinates.
    w, h = USER.GetSystemMetrics(0), USER.GetSystemMetrics(1)
    if not USER.SetCursorPos(round(x * (w - 1)), round(y * (h - 1))):
        raise OSError("SetCursorPos failed")

def apply(msg):
    global ARMED, DOWN, LAST
    kind = msg.get("type")
    with LOCK:
        if kind == "disarm":
            disarm()
            return
        if not ARMED:
            raise PermissionError("Not armed")
        if kind == "release":
            release()
            LAST = time.monotonic()
            return
        if kind not in ("move", "down", "up", "click", "double"):
            raise ValueError("Unknown gesture")
        position(msg.get("x"), msg.get("y"))
        if kind == "down" and not DOWN:
            mouse_flag(0x0002)
            DOWN = True
        elif kind == "up":
            release()
        elif kind in ("click", "double"):
            release()
            for i in range(2 if kind == "double" else 1):
                if i:
                    time.sleep(.065)
                    if USER.GetAsyncKeyState(0x1B) & 0x8000:
                        disarm()
                        break
                mouse_flag(0x0002)
                DOWN = True
                release()
        LAST = time.monotonic()

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass
    def reply(self, status, body=b"", content_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            try: self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError): pass
    def valid_host(self):
        return self.headers.get("Host") == f"{HOST}:{PORT}"
    def do_GET(self):
        if not self.valid_host():
            self.reply(403)
        elif self.path.split("?", 1)[0] in ("/", "/index.html"):
            self.reply(200, PAGE, "text/html; charset=utf-8")
        else:
            self.reply(404)
    def do_POST(self):
        global ARMED, LAST
        if (not self.valid_host()
            or self.headers.get("Origin") != f"http://{HOST}:{PORT}"
            or not secrets.compare_digest(self.headers.get("X-El-Token", ""), TOKEN)):
            self.reply(403)
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 1024:
                raise ValueError("Invalid length")
            msg = json.loads(self.rfile.read(n))
            if not isinstance(msg, dict):
                raise ValueError("Invalid message")
            if self.path == "/api/arm":
                with LOCK:
                    release()
                    ARMED = True
                    LAST = time.monotonic()
                self.reply(200, b'{"ok":true}')
            elif self.path == "/api/gesture":
                apply(msg)
                self.reply(200, b'{"ok":true}')
            else:
                self.reply(404)
        except PermissionError:
            self.reply(409)
        except (ValueError, TypeError, OSError):
            with LOCK: disarm()
            self.reply(400)

def watchdog(stop):
    while not stop.wait(.05):
        with LOCK:
            if ARMED and USER.GetAsyncKeyState(0x1B) & 0x8000: # physical Esc
                disarm()
            elif ARMED and DOWN and time.monotonic() - LAST > .75:
                release()

def main():
    global USER, PORT, PAGE
    if sys.platform != "win32":
        raise SystemExit("Windows 10/11 only.")
    file = pathlib.Path(__file__).with_name("index.html")
    if not file.is_file():
        raise SystemExit("Keep index.html in the same folder as airmouse.py.")
    html = file.read_text(encoding="utf-8")
    if 'id="nativeMode"' not in html:
        raise SystemExit("Download El v4 index.html.")
    PAGE = html.replace("</head>", f'<meta name="el-bridge-token" content="{TOKEN}"></head>', 1).encode()
    USER = ctypes.windll.user32
    try: USER.SetProcessDPIAware()
    except Exception: pass
    server = http.server.ThreadingHTTPServer((HOST, 0), Handler)
    PORT = server.server_address[1]
    stop = threading.Event()
    threading.Thread(target=watchdog, args=(stop,), daemon=True).start()
    url = f"http://{HOST}:{PORT}/"
    print("El Air Mouse:", url, "\nKeep this window open. Esc = stop mouse; Ctrl+C = exit.")
    webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        stop.set()
        with LOCK: disarm()
        server.server_close()

if __name__ == "__main__":
    main()
