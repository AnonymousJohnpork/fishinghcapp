"""
CI check for engine mode (the fishing side inside the native vB app): starts it without windows, connects like the
native app does, and checks the conversation: hello, live state, settings, the Telegram token moving from the
config file to the Keychain (and out of the file), the full window opening, and a clean quit.
Run on a Mac with the app's packages installed:  python tests/engine_check.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
data = tempfile.mkdtemp(prefix="chengine-")
sock = os.path.join(tempfile.mkdtemp(prefix="chs-"), "e.sock")
json.dump({"telegram_token": "123456:SECRETTOKEN", "mode": "Fishing"}, open(os.path.join(data, "config.json"), "w"))
env = dict(os.environ, HC_ENGINE="1", HC_ENGINE_SOCK=sock, HC_DATA_DIR=data, QT_QPA_PLATFORM="offscreen",
           PYTHONUNBUFFERED="1", PYTHONFAULTHANDLER="1")
p = subprocess.Popen([sys.executable, "hc_driver.py"], cwd=os.path.join(ROOT, "app"), env=env,
                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
ok, fails = [], []


def check(name, cond):
    (ok if cond else fails).append(name)
    print(("PASS " if cond else "FAIL ") + name)


c = None
t0 = time.time()
while time.time() - t0 < 60:
    if p.poll() is not None:
        break
    try:
        c = socket.socket(socket.AF_UNIX)
        c.connect(sock)
        break
    except OSError:
        c = None
        time.sleep(0.5)
check("engine starts and opens its private socket", c is not None)
if c is None:
    if p.poll() is None:                      # stuck: dump where every thread is (faulthandler), then stop it
        import signal
        p.send_signal(signal.SIGABRT)
        time.sleep(2)
        p.kill()
    print(p.stdout.read()[-6000:])
    sys.exit(1)
c.settimeout(10)
buf = b""
msgs = []


def read_until(pred, secs=10):
    global buf
    end = time.time() + secs
    while time.time() < end:
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            m = json.loads(line)
            msgs.append(m)
            if pred(m):
                return m
        try:
            chunk = c.recv(65536)
        except socket.timeout:
            break
        if not chunk:
            break
        buf += chunk
    return None


def send(obj):
    c.sendall((json.dumps(obj) + "\n").encode())


hello = read_until(lambda m: m.get("type") == "hello")
check("hello with the engine's version", bool(hello and str(hello.get("version", "")).startswith("vA")))
sec = read_until(lambda m: m.get("type") == "secret")
check("the Telegram token from the config file is handed to the Keychain", bool(sec and sec.get("value") == "123456:SECRETTOKEN"))
st = read_until(lambda m: m.get("type") == "state")
check("live state for the native panel", bool(st and "title" in st and "tension" in st and "cfg" in st))
send({"cmd": "secret", "key": "telegram_token", "value": "123456:SECRETTOKEN"})
send({"cmd": "keychain_ok"})
send({"cmd": "set_cfg", "key": "mini_pos", "value": "Bottom left"})
send({"cmd": "set_cfg", "key": "mode", "value": "Driving"})          # not allowed from outside
time.sleep(1.5)
cfg = json.load(open(os.path.join(data, "config.json")))
check("token no longer in the config file once the Keychain has it", not cfg.get("telegram_token"))
check("panel setting saved", cfg.get("mini_pos") == "Bottom left")
check("other settings can't be changed over the socket", cfg.get("mode") == "Fishing")
st2 = read_until(lambda m: m.get("type") == "state" and m.get("cfg", {}).get("mini_pos") == "Bottom left")
check("state shows the new setting", st2 is not None)
send({"cmd": "show_full"})
st3 = read_until(lambda m: m.get("type") == "state" and m.get("full_open"))
check("full window opens on request", st3 is not None)
send({"cmd": "ping"})
check("ping answered", read_until(lambda m: m.get("type") == "pong") is not None)
send({"cmd": "quit"})
try:
    code = p.wait(30)
except subprocess.TimeoutExpired:
    p.kill()
    code = None
check("quits cleanly when the native app asks", code == 0)
out = p.stdout.read() if p.stdout else ""
if fails:
    print(out[-3000:])
print(f"\n{len(ok)} passed, {len(fails)} failed")
sys.exit(1 if fails else 0)
