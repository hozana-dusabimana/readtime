"""IT-13 (component unavailable) and ST-14 (recovery). Run in phases because the backend is stopped and restarted
between them:
  python recovery_tests.py kill      -> starts a booking and kills the backend while it is in flight (ST-14 part 1)
  python recovery_tests.py down      -> frontend with the backend down (IT-13 part 1)
  python recovery_tests.py up        -> after restart: session kept, no half-saved booking (ST-14 part 2)
"""
import sys, os, json, threading, subprocess, time, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
from rt import *  # noqa

STATE_FILE = os.path.join(EVIDENCE, "recovery-state.json")
WEB = "http://localhost:5500"
phase = sys.argv[1]
R = Recorder("recovery")


def backend_pid():
    out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[1].endswith(":8080") and parts[3] == "LISTENING":
            return parts[4]
    return None


if phase == "kill":
    ctok, cu, email = new_client("Recovery Client")
    d = today() + dt.timedelta(days=1)
    while d.isoweekday() > 5:
        d += dt.timedelta(days=1)
    free = call("GET", f"/api/services/2/slots?date={d}", ctok).json
    pid = backend_pid()
    result = {}

    def book():
        try:
            r = call("POST", "/api/appointments", ctok, {"serviceId": 2, "startAt": free[0]})
            result["booking"] = r.short()
        except Exception as e:  # noqa
            result["booking"] = f"{type(e).__name__} (connection dropped)"
    t = threading.Thread(target=book)
    t.start()
    time.sleep(0.02)
    subprocess.run(["taskkill", "/PID", pid, "/F"], capture_output=True)
    t.join()
    json.dump(dict(token=ctok, client=cu["id"], email=email, slot=free[0], pid=pid, booking=result["booking"]), open(STATE_FILE, "w"))
    R.say(f"backend PID {pid} killed while POST /api/appointments for {free[0]} was in flight; client saw: {result['booking']}")

elif phase == "down":
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        p = b.new_page(viewport={"width": 1366, "height": 768})
        p.goto(f"{WEB}/#/login")
        p.fill("#login-email", "client@readytime.com"); p.fill("#login-password", "Client@1234"); p.click("#login-button")
        p.wait_for_function("document.querySelector('#login-error').innerText.length > 0", timeout=15000)
        msg = p.inner_text("#login-error")
        p.screenshot(path=os.path.join(EVIDENCE, "screenshots", "EV-IT13-1-backend-down.png"), full_page=True)
        blank = len(p.inner_text("body").strip()) < 20
        b.close()
    ok = "Cannot reach the backend" in msg and not blank
    R.record("IT-13", "NFR reliability", "Frontend with the backend stopped: visitor tries to log in",
             "Frontend shows a clear 'cannot reach server' type message, no blank page", f"message '{msg}', blank page={blank}", ok,
             evidence="screenshots/EV-IT13-1-backend-down.png")
    R.save()

elif phase == "up":
    st = json.load(open(STATE_FILE))
    me = call("GET", "/api/me", st["token"])
    rows = sql(f"SELECT id, start_at, end_at, status FROM appointments WHERE client_id={st['client']}")
    whole = all(r[3] == "BOOKED" and r[1] and r[2] for r in rows) and len(rows) <= 1
    again = call("POST", "/api/appointments", st["token"], {"serviceId": 2, "startAt": st["slot"]}) if not rows else None
    ok = me.status == 200 and whole and (rows or (again and again.status == 200))
    R.record("ST-14", "Recovery", "Backend killed (taskkill /F) during a booking request, then restarted; logged-in client continues",
             "No half-saved appointment. User stays logged in after backend restart (sessions are in the DB). App works again",
             f"client saw during the kill: {st['booking']}; rows for the client after restart: {rows} (all complete={whole}); "
             f"same token after restart -> /api/me {me.status}; booking after restart: {again.short() if again else 'not needed, first booking was committed'}",
             ok)
    R.save()
