"""ST-15 accessibility: (1) book an appointment with the keyboard only, (2) Lighthouse accessibility score
on Login, Book and My Appointments (target 90 or more), run in a logged-in Chrome over the DevTools port."""
import sys, os, json, subprocess, tempfile, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
from rt import *  # noqa
from playwright.sync_api import sync_playwright

WEB = "http://localhost:5500"
R = Recorder("system")
R.say(f"build under test: {os.popen('git -C .. rev-parse --short HEAD').read().strip()} (accessibility)")
SHOTS = os.path.join(EVIDENCE, "screenshots")


def wd(n):
    d = today()
    while n:
        d += dt.timedelta(days=1)
        n -= d.isoweekday() <= 5
    return d


def tab_to(p, selector, limit=250):
    for _ in range(limit):
        p.keyboard.press("Tab")
        if p.evaluate(f"document.activeElement && document.activeElement.matches({json.dumps(selector)})"):
            return True
    raise RuntimeError(f"could not reach {selector} with Tab")


ctok, cu, email = new_client("Keyboard User")
results = {}
with sync_playwright() as pw:
    port = 9333
    ctx = pw.chromium.launch_persistent_context(tempfile.mkdtemp(), channel="chrome", headless=True,
                                                args=[f"--remote-debugging-port={port}"], viewport={"width": 1366, "height": 768})
    p = ctx.new_page()
    p.on("dialog", lambda d: d.accept())
    # ---- part 1: keyboard only
    p.goto(f"{WEB}/#/login")
    tab_to(p, "#login-email"); p.keyboard.type(email)
    tab_to(p, "#login-password"); p.keyboard.type(PW); p.keyboard.press("Enter")
    p.wait_for_url("**/#/book")
    p.wait_for_selector("#b-business")
    tab_to(p, "#b-business"); p.keyboard.type("ReadyTime Demo"); p.wait_for_timeout(900)
    tab_to(p, "[data-provider='2']"); p.keyboard.press("Enter"); p.wait_for_timeout(500)
    tab_to(p, "[data-service='1']"); p.keyboard.press("Enter"); p.wait_for_timeout(700)
    day = wd(3).isoformat()
    while not p.locator(f"[data-date='{day}']").count():
        tab_to(p, "#week-next"); p.keyboard.press("Enter"); p.wait_for_timeout(600)
    tab_to(p, f"[data-date='{day}']"); p.keyboard.press("Enter"); p.wait_for_timeout(700)
    tab_to(p, "[data-slot]"); p.keyboard.press("Enter"); p.wait_for_timeout(300)
    tab_to(p, "#confirm-booking")
    p.screenshot(path=os.path.join(SHOTS, "EV-ST15-1-keyboard-focus-confirm.png"))
    p.keyboard.press("Enter")
    p.wait_for_url("**/#/appointments")
    booked = int(scalar(f"SELECT count(*) FROM appointments WHERE client_id={cu['id']} AND status='BOOKED'"))
    results["keyboard"] = booked == 1
    # ---- part 2: Lighthouse in the same (logged-in) browser
    scores = {}
    for name, url in (("my-appointments", f"{WEB}/#/appointments"), ("book", f"{WEB}/#/book"), ("login", None)):
        if url is None:   # log out so the login page can be audited
            p.evaluate("localStorage.clear()")
            url = f"{WEB}/#/login"
        out = os.path.join(EVIDENCE, f"EV-ST15-lighthouse-{name}.json")
        subprocess.run(f'npx -y lighthouse@12 "{url}" --port={port} --disable-storage-reset --only-categories=accessibility '
                       f'--output=json --output-path="{out}" --quiet --form-factor=desktop --screenEmulation.disabled',
                       shell=True, capture_output=True, text=True, timeout=240)
        rep = json.load(open(out, encoding="utf-8"))
        score = round(rep["categories"]["accessibility"]["score"] * 100)
        failed = [a["id"] for a in rep["audits"].values() if a.get("score") == 0 and a.get("scoreDisplayMode") == "binary"]
        scores[name] = (score, failed)
    ctx.close()

ok = results["keyboard"] and all(s[0] >= 90 for s in scores.values())
R.record("ST-15", "Accessibility", "Keyboard-only booking (Tab / Enter / typing only) and Lighthouse 12 accessibility on Login, Book, My Appointments [Chrome]",
         "Booking possible without a mouse. Score of 90 or more on each page",
         f"keyboard-only booking completed={results['keyboard']}; Lighthouse scores {{page: (score, failed audits)}} = {scores}", ok,
         evidence="screenshots/EV-ST15-1-keyboard-focus-confirm.png, EV-ST15-lighthouse-*.json")
R.save()
