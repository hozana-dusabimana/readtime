"""Overall system tests ST-01 to ST-17 (testing plan section 7.3) on the integrated build.
Journeys run in real installed browsers (Chrome / Edge) through Playwright; measurements with Python.
Usage: python -I system_tests.py [ST-01 ST-02 ...]
Needs: the backend on RT_API (default http://localhost:8080) using the database RT_DB, psql, and for the
browser journeys the frontend on http://localhost:5500. Start them with scripts\fresh_test_run.ps1.
"""
import sys, os, re, time, threading, statistics, subprocess, datetime as dt
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from rt import *  # noqa
import requests
from playwright.sync_api import sync_playwright

WEB = "http://localhost:5500"
ONLY = {a.upper() for a in sys.argv[1:]}
KNOWN = {"ST-01", "ST-02", "ST-03", "ST-04", "ST-05", "ST-06", "ST-07", "ST-08", "ST-09", "ST-10", "ST-11", "ST-12",
         "ST-13", "ST-16", "ST-17"}
NO_BROWSER = {"ST-06", "ST-08", "ST-10", "ST-12", "ST-13", "ST-16", "ST-17"}   # these never open a browser


def preflight():
    """Checks everything the tests need before anything is recorded; stops with a clear message instead of a traceback."""
    problems = []
    unknown = sorted(ONLY - KNOWN)
    if unknown:
        problems.append(f"Unknown test ID(s): {', '.join(unknown)}. Valid: {', '.join(sorted(KNOWN))}. "
                        "(ST-14 is in recovery_tests.py and ST-15 in accessibility_tests.py.)")
    try:
        requests.get(f"{API}/api/me", timeout=5)
    except requests.exceptions.RequestException:
        problems.append(f"The backend is not running at {API}. From the ReadyTime folder run "
                        ".\\scripts\\fresh_test_run.ps1 -Suite integration and keep the BACKEND window open.")
    try:
        scalar("SELECT 1")
    except FileNotFoundError:
        problems.append("psql was not found. Add the PostgreSQL bin folder (with psql.exe) to PATH.")
    except Exception as e:  # noqa: BLE001
        problems.append(f"Cannot open the database '{DB}' with psql: {str(e).splitlines()[0] if str(e) else e}. "
                        "Set RT_DB to the database the backend uses (fresh_test_run.ps1 uses readytime_test).")
    if not problems:
        wrong_db = check_same_database()
        if wrong_db:
            problems.append(wrong_db[0].upper() + wrong_db[1:])
    needs_browser = not ONLY or bool(ONLY - NO_BROWSER)
    if needs_browser:
        try:
            requests.get(WEB, timeout=5)
        except requests.exceptions.RequestException:
            problems.append(f"The frontend is not running at {WEB} (needed by the browser journeys). "
                            "In ReadyTime\\frontend run: npm run dev")
    if problems:
        print("\nCannot start the system tests:")
        for p in problems:
            print("  - " + p)
        print("Nothing was run or recorded.\n")
        sys.exit(2)


preflight()
SHOTS = os.path.join(EVIDENCE, "screenshots")
os.makedirs(SHOTS, exist_ok=True)
R = Recorder("system")
# the hash is read from this script's own repository, whatever folder the script is started from
BUILD = subprocess.run(["git", "-C", HERE, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip() or "unknown"
R.say(f"build under test: {BUILD}")
ADMIN, ADMIN_U = login(*DEMO["admin"])
PROV_A, PA_U = login(*DEMO["provider"])
PA = PA_U["id"]
STATE = {}


def wd(n):
    d = today()
    while n:
        d += dt.timedelta(days=1)
        n -= d.isoweekday() <= 5
    return d


def shot(p, name):
    p.screenshot(path=os.path.join(SHOTS, f"EV-{name}.png"), full_page=True)
    return f"screenshots/EV-{name}.png"


def test(tid, req, scenario, env, expected):
    def wrap(fn):
        def go():
            if ONLY and tid not in ONLY:
                return
            ev = []
            try:
                res = fn(ev)
                ok, actual = res[0], res[1]
                status = res[2] if len(res) > 2 else None
            except Exception as e:  # noqa
                ok, actual, status = False, f"{type(e).__name__}: {str(e).splitlines()[0][:220]}", None
            R.record(tid, req, f"{scenario} [{env}]", expected, actual, ok, evidence=", ".join(ev) or None, status=status)
        TESTS.append(go)
        return go
    return wrap


TESTS = []
PWR = None   # Playwright handle
PW_ = PW    # test account password from rt.py


def browser(channel):
    # RT_HEADED=1 shows the browser window; RT_SLOWMO=<ms> waits between actions so you can follow them
    return PWR.chromium.launch(channel=channel, headless=os.environ.get("RT_HEADED") != "1",
                               slow_mo=int(os.environ.get("RT_SLOWMO", "0")))


def page(b, width=1366):
    ctx = b.new_context(viewport={"width": width, "height": 800}, timezone_id="Africa/Kigali", accept_downloads=True)
    p = ctx.new_page()
    p.on("dialog", lambda d: d.accept())
    p.set_default_timeout(10000)
    return p


def do_login(p, email, password):
    p.goto(f"{WEB}/#/login")
    p.fill("#login-email", email); p.fill("#login-password", password); p.click("#login-button")
    p.wait_for_selector("#page-title")


def client_journey(channel, tag, width=1366):
    """ST-01 / ST-11: sign up, book, see it, reschedule, cancel, log out (screenshot + URL kept if a step fails)."""
    holder = {}
    try:
        return _client_journey(channel, tag, width, holder)
    except Exception as e:
        p = holder.get("page")
        where = ""
        if p:
            p.screenshot(path=os.path.join(SHOTS, f"EV-ST{tag}-failure.png"), full_page=True)
            where = f" at {p.url.split('#')[-1]}"
        raise RuntimeError(f"{str(e).splitlines()[0]}{where} (screenshot EV-ST{tag}-failure.png)") from e


def _client_journey(channel, tag, width, holder):
    b = browser(channel)
    p = page(b, width)
    holder["page"] = p
    ev, notes = [], []
    p.on("console", lambda m: notes.append("console: " + m.text) if m.type == "error" else None)
    email = uniq("st" + tag)
    p.goto(f"{WEB}/#/signup")
    p.fill("#su-name", f"Journey {tag}"); p.click("#su-next")
    p.fill("#su-email", email); p.click("#su-next")
    p.fill("#su-password", PW_); p.fill("#su-confirm", PW_); p.click("#su-next")
    p.click("#su-create"); p.wait_for_url(re.compile(".*#/book"))
    day = wd(9)
    p.select_option("#b-business", "1"); p.wait_for_selector("[data-provider='2']")
    p.click("[data-provider='2']"); p.wait_for_timeout(300); p.click("[data-service='1']"); p.wait_for_timeout(500)
    while p.locator(f"[data-date='{day}']").count() == 0:
        p.click("#week-next"); p.wait_for_timeout(500)
    p.click(f"[data-date='{day}']"); p.wait_for_timeout(600)
    before = p.locator(f"[data-date='{day}'] .open").inner_text()
    slot = p.locator("[data-slot]").nth(3).get_attribute("data-slot")
    p.locator("[data-slot]").nth(3).click(); ev.append(shot(p, f"ST{tag}-1-summary"))
    p.click("#confirm-booking"); p.wait_for_selector(".appt-card")
    notes.append(f"booked {slot}; day showed '{before}' before")
    ev.append(shot(p, f"ST{tag}-2-booked"))
    active1 = p.inner_text(".card-header p")
    p.click("[data-action='reschedule']"); p.wait_for_selector(".r-slots [data-start]")
    new = p.locator(".r-slots [data-start]").nth(1).get_attribute("data-start")
    p.locator(".r-slots [data-start]").nth(1).click(); p.wait_for_timeout(1000)
    moved = new[11:16] in p.inner_text(".appt-card")
    p.click("[data-action='cancel']"); p.wait_for_timeout(1000)
    ev.append(shot(p, f"ST{tag}-3-cancelled"))
    p.click("[data-tab='PAST']"); p.wait_for_timeout(300)
    cancelled = "CANCELLED" in p.inner_text(".appt-card").upper()
    free_again = new in call("GET", f"/api/services/1/slots?date={day}", ADMIN).json
    widths = p.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    scroll_ok = widths[0] <= widths[1]
    notes.append(f"page width {widths[0]} px in a {widths[1]} px window")
    if width < 900:
        p.click("#menu-button"); p.wait_for_timeout(400)          # narrow screens: the sidebar opens from the menu button
    p.click("#logout-button"); p.wait_for_selector("#public-nav")
    version = b.version
    b.close()
    ok = active1.startswith("1 active") and moved and cancelled and free_again
    return ok, (f"{'; '.join(notes)}; after booking '{active1}'; rescheduled to {new} shown={moved}; cancelled={cancelled}; "
                f"slot free again={free_again}; no horizontal scroll at {width}px={scroll_ok}; logged out; browser {version}"), ev, scroll_ok



@test("ST-01", "FR1, FR6, FR7, FR9.1", "Client journey: sign up, book, see it, reschedule, cancel, log out", "Google Chrome (installed), new client",
      "Every step works, slot freed after cancel, counts correct throughout")
def st01(ev):
    ok, actual, e, _ = client_journey("chrome", "01")
    ev += e
    return ok, actual


@test("ST-02", "FR1, FR4, FR5, FR8, FR10", "Provider journey: sign up with business, add 2 services, set hours, receive a booking, mark completed, see revenue",
      "Chrome, new provider + new client", "Booking appears in schedule. Revenue equals the service price")
def st02(ev):
    b = browser("chrome"); p = page(b)
    email = uniq("st02prov")
    p.goto(f"{WEB}/#/signup?as=provider")
    p.fill("#su-name", "Dr. Journey Provider"); p.click("#su-next"); p.fill("#su-email", email); p.click("#su-next")
    p.fill("#su-password", PW_); p.fill("#su-confirm", PW_); p.click("#su-next")
    p.fill("#su-business", "Journey Physio Centre"); p.fill("#su-address", "KG 11 Ave, Kacyiru"); p.click("#su-next")
    p.click("#su-create"); p.wait_for_url(re.compile(".*#/schedule"))
    p.click("#sidebar >> text=Working Hours"); p.wait_for_selector(".week-row")
    for d in range(1, 6):
        p.locator(f"[data-day-toggle='{d}']").evaluate("e => e.click()")
    p.click(".save"); p.wait_for_timeout(800); ev.append(shot(p, "ST02-1-hours"))
    p.click("#sidebar >> text=My Services"); p.wait_for_selector(".add-service")
    for name, mins, price in (("Physiotherapy 45", "45", "15000"), ("Sports Massage", "60", "20000")):
        p.click(".add-service"); p.wait_for_selector(".modal form")
        p.fill(".modal input[name='name']", name); p.fill(".modal input[name='durationMinutes']", mins); p.fill(".modal input[name='price']", price)
        p.click(".modal form button:not(.secondary)"); p.wait_for_timeout(800)
    ev.append(shot(p, "ST02-2-services"))
    ptok, pu = login(email)
    svcs = {s["name"]: s for s in call("GET", f"/api/providers/{pu['id']}/services", ptok).json}
    ctok, cu, _ = new_client("ST02 client")
    a = call("POST", "/api/appointments", ctok, {"serviceId": svcs["Physiotherapy 45"]["id"], "startAt": iso(wd(2), "09:45")}).json
    STATE["st02"] = dict(provider=pu["id"], email=email, appt=a["id"])
    # time simulation (risk R4): the visit is moved to two hours ago so it can be marked
    past = now().replace(second=0) - dt.timedelta(hours=2)
    sql(f"UPDATE appointments SET start_at='{past}', end_at='{past + dt.timedelta(minutes=45)}' WHERE id={a['id']} RETURNING 1")
    p.click("#sidebar >> text=All Bookings"); p.wait_for_selector("[data-action='COMPLETED']")
    ev.append(shot(p, "ST02-3-bookings"))
    p.click("[data-action='COMPLETED']"); p.wait_for_timeout(1000)
    p.click("#sidebar >> text=Reports"); p.wait_for_selector("#r-title")
    p.click("[data-preset='today']"); p.wait_for_timeout(800)
    revenue = p.locator(".stat-value").nth(3).inner_text(); ev.append(shot(p, "ST02-4-report"))
    b.close()
    return revenue == "15,000 RWF" and len(svcs) == 2, f"2 services created {list(svcs)}; booking {a['id']} completed; report revenue '{revenue}'"


@test("ST-03", "FR2, FR3, FR9.3", "Admin journey: add business, add provider, register client, check Overview, disable and enable the client",
      "Microsoft Edge (installed), seeded admin", "Overview totals change by exactly what was added")
def st03(ev):
    b = browser("msedge"); p = page(b)
    do_login(p, *DEMO["admin"])
    vals0 = [int(v) for v in p.locator(".stat-value").all_inner_texts()[:2]]
    p.click("#sidebar >> text=Businesses"); p.click("#add-business"); p.wait_for_selector(".modal form")
    p.fill(".modal input[name='name']", "Journey Beauty Salon"); p.fill(".modal input[name='address']", "KN 82 St, Remera")
    p.click(".modal form button:not(.secondary)"); p.wait_for_timeout(800)
    bid = int(scalar("SELECT max(id) FROM businesses WHERE name='Journey Beauty Salon'"))
    p.click(f"[data-add-provider='{bid}']"); p.wait_for_selector(".modal form")
    p.fill(".modal input[name='fullName']", "Journey Stylist"); p.fill(".modal input[name='email']", uniq("st03prov"))
    p.fill(".modal input[name='password']", PW_); p.click(".modal form button:not(.secondary)"); p.wait_for_timeout(800)
    ev.append(shot(p, "ST03-1-businesses"))
    p.click("#sidebar >> text=User Accounts"); p.click("#add-user"); p.wait_for_selector(".modal form")
    cemail = uniq("st03client")
    p.select_option(".modal select[name='role']", "CLIENT")
    p.fill(".modal input[name='fullName']", "Journey Walk-in Client"); p.fill(".modal input[name='email']", cemail)
    p.fill(".modal input[name='password']", PW_); p.click(".modal form button:not(.secondary)"); p.wait_for_timeout(800)
    cid = int(scalar(f"SELECT id FROM users WHERE email='{cemail}'"))
    p.fill(".search", cemail); p.click(f"[data-user='{cid}']"); p.wait_for_timeout(800)
    dis = call("POST", "/api/login", body={"email": cemail, "password": PW_}).status
    ev.append(shot(p, "ST03-2-disabled"))
    p.click(f"[data-user='{cid}']"); p.wait_for_timeout(800)
    en = call("POST", "/api/login", body={"email": cemail, "password": PW_}).status
    p.click("#sidebar >> text=Overview"); p.wait_for_timeout(800)
    vals1 = [int(v) for v in p.locator(".stat-value").all_inner_texts()[:2]]
    ev.append(shot(p, "ST03-3-overview"))
    b.close()
    ok = vals1[0] - vals0[0] == 2 and vals1[1] - vals0[1] == 1 and dis == 403 and en == 200
    return ok, f"users {vals0[0]} -> {vals1[0]}, businesses {vals0[1]} -> {vals1[1]}; login while disabled {dis}, after enable {en}"


@test("ST-04", "FR8", "Three no-shows block a client, admin unblocks, client books again", "readytime_test, Client F, Chrome for provider and admin screens",
      "Blocked after the 3rd, can book after reset")
def st04(ev):
    ctok, cu, cemail = new_client("Client F (ST-04)")
    base = now().replace(second=0) - dt.timedelta(days=6)
    for i in range(3):
        scalar(f"INSERT INTO appointments (client_id,provider_id,service_id,start_at,end_at) VALUES ({cu['id']},{PA},1,'{base + dt.timedelta(hours=i)}','{base + dt.timedelta(hours=i, minutes=30)}') RETURNING id")
    b = browser("chrome"); p = page(b)
    do_login(p, *DEMO["provider"])
    p.click("#sidebar >> text=All Bookings"); p.wait_for_selector("table")
    for i in range(3):
        row = p.locator("tr", has_text="Client F (ST-04)").filter(has=p.locator("[data-action='NO_SHOW']")).first
        row.locator("[data-action='NO_SHOW']").click(); p.wait_for_timeout(900)
    ev.append(shot(p, "ST04-1-no-shows"))
    blocked = call("POST", "/api/appointments", ctok, {"serviceId": 1, "startAt": iso(wd(10), "10:00")})
    q = page(b); do_login(q, *DEMO["admin"]); q.click("#sidebar >> text=Client Moderation")
    q.click("[data-tab='BLOCKED']"); q.fill(".search", "Client F"); ev.append(shot(q, "ST04-2-blocked"))
    q.click(f"[data-unblock='{cu['id']}']"); q.wait_for_timeout(900)
    after = call("POST", "/api/appointments", ctok, {"serviceId": 1, "startAt": iso(wd(10), "10:00")})
    b.close()
    return blocked.status == 403 and after.status == 200, f"booking while blocked: {blocked.short()}; after Unblock & reset: {after.status}"


@test("ST-05", "FR2.3, FR6", "Suspend a business with bookings, client tries to book, reactivate", "Edge, Business B (Kigali Smile Dental Care)",
      "Hidden and refused while suspended, old bookings kept, normal after")
def st05(ev):
    biz = ensure_business_b()
    svc = int(scalar(f"SELECT s.id FROM services s JOIN users u ON u.id=s.provider_id WHERE u.business_id={biz} AND s.active LIMIT 1"))
    booked_before = int(scalar(f"SELECT count(*) FROM appointments a JOIN users u ON u.id=a.provider_id WHERE u.business_id={biz} AND a.status='BOOKED'"))
    b = browser("msedge"); p = page(b); do_login(p, *DEMO["admin"])
    p.click("#sidebar >> text=Businesses"); p.click(f"[data-business='{biz}']"); p.wait_for_timeout(800)
    ev.append(shot(p, "ST05-1-suspended"))
    ctok, cu, cemail = new_client("ST05 client")
    q = page(b); do_login(q, cemail, PW_)
    options = q.locator("#b-business option").all_inner_texts(); ev.append(shot(q, "ST05-2-client-view"))
    r = call("POST", "/api/appointments", ctok, {"serviceId": svc, "startAt": iso(wd(11), "09:00")})
    kept = int(scalar(f"SELECT count(*) FROM appointments a JOIN users u ON u.id=a.provider_id WHERE u.business_id={biz} AND a.status='BOOKED'"))
    p.click(f"[data-business='{biz}']"); p.wait_for_timeout(800)
    r2 = call("POST", "/api/appointments", ctok, {"serviceId": svc, "startAt": iso(wd(11), "09:00")})
    b.close()
    hidden = not any("Kigali Smile" in o for o in options)
    return hidden and r.status == 409 and kept == booked_before and r2.status == 200, \
        f"hidden in client's list={hidden}; booking while suspended {r.short()}; booked rows kept {kept}/{booked_before}; after reactivation {r2.status}"


@test("ST-06", "FR6.4", "Two people on two machines confirm the same slot at the same moment", "Laptop + classmate's laptop on the same Wi-Fi",
      "Exactly one booking")
def st06(ev):
    return False, ("Not executed: a second machine was not available in the test session. The same race was covered "
                   "on one machine by FT-47 (2 browsers' requests released together) and IT-09 (20 repeats), both PASS."), "BLOCKED"


@test("ST-07", "FR10", "After ST-01 to ST-06, produce admin and provider reports and CSV figures", "Period covering the test days",
      "Figures agree with what was done in ST-01 to ST-06")
def st07(ev):
    st = STATE.get("st02") or {}
    frm, to = today() - dt.timedelta(days=30), today() + dt.timedelta(days=30)
    rep = call("GET", f"/api/reports/appointments?from={frm}&to={to}", ADMIN).json
    db = {r[0]: int(r[1]) for r in sql(f"SELECT status, count(*) FROM appointments WHERE start_at >= '{frm}' AND start_at < '{to + dt.timedelta(days=1)}' GROUP BY status")}
    t = rep["totals"]
    same = t["booked"] == db.get("BOOKED", 0) and t["completed"] == db.get("COMPLETED", 0) and t["cancelled"] == db.get("CANCELLED", 0) and t["noShow"] == db.get("NO_SHOW", 0)
    prov_ok = True
    if st:
        ptok, _ = login(st["email"])
        pr = call("GET", f"/api/reports/appointments?from={frm}&to={to}", ptok).json["totals"]
        prov_ok = pr["completed"] == 1 and float(pr["revenue"]) == 15000.0
    return same and prov_ok, f"admin totals {t} vs SQL {db}; ST-02 provider report: 1 completed, revenue 15 000 = {prov_ok}"


ADMIN_ENDPOINTS = [("GET", "/api/admin/users"), ("POST", "/api/admin/users"), ("PUT", "/api/admin/users/3"), ("POST", "/api/admin/users/3/unblock"),
                   ("POST", "/api/admin/users/3/active"), ("POST", "/api/admin/businesses"), ("PUT", "/api/admin/businesses/1"),
                   ("POST", "/api/admin/businesses/1/active"), ("POST", "/api/admin/businesses/1/providers")]
ALL_PROTECTED = ADMIN_ENDPOINTS + [("GET", "/api/me"), ("PUT", "/api/me"), ("PUT", "/api/me/password"),
                                   ("GET", "/api/businesses"), ("GET", "/api/businesses/1/providers"), ("GET", "/api/providers/2/services"),
                                   ("POST", "/api/providers/2/services"), ("PUT", "/api/services/1"), ("GET", "/api/providers/2/hours"),
                                   ("PUT", "/api/providers/2/hours"), ("GET", "/api/services/1/slots?date=2027-01-05"), ("GET", "/api/appointments"),
                                   ("POST", "/api/appointments"), ("POST", "/api/appointments/1/cancel"), ("POST", "/api/appointments/1/reschedule"),
                                   ("POST", "/api/appointments/1/status"), ("GET", "/api/reports/appointments?from=2026-12-01&to=2026-12-31")]


@test("ST-08", "Security (access)", "Client and provider tokens against every admin endpoint; no token against every protected endpoint; "
      "client changes another client's appointment; provider edits another provider's hours", "Python requests, 3 roles",
      "All refused with 401/403, no data changed")
def st08(ev):
    ctok, cu, _ = new_client("ST08 client")
    pb = uniq("st08provb")
    call("POST", "/api/admin/businesses/1/providers", ADMIN, {"fullName": "ST08 Provider B", "email": pb, "password": PW_})
    pb_tok = login(pb)[0]
    before = scalar("SELECT md5(string_agg(u::text, ',' ORDER BY id)) FROM users u") + scalar("SELECT md5(string_agg(b::text, ',' ORDER BY id)) FROM businesses b")
    bad = []
    for tok, who in ((ctok, "client"), (PROV_A, "provider")):
        for m, path in ADMIN_ENDPOINTS:
            r = call(m, path, tok, {"active": False, "name": "x", "address": "y", "fullName": "x", "email": "x@x.rw", "password": "Passw0rd!", "role": "CLIENT"})
            if r.status != 403:
                bad.append((who, m, path, r.status))
    for m, path in ALL_PROTECTED:
        r = call(m, path, None, {})
        if r.status != 401:
            bad.append(("no token", m, path, r.status))
    other_id = scalar(f"SELECT min(id) FROM appointments WHERE status='BOOKED' AND client_id <> {cu['id']}")
    other = call("POST", f"/api/appointments/{other_id}/cancel", ctok)
    hours = call("PUT", f"/api/providers/{PA}/hours", pb_tok, {"hours": [{"dayOfWeek": 1, "startTime": "08:00", "endTime": "09:00"}]})
    after = scalar("SELECT md5(string_agg(u::text, ',' ORDER BY id)) FROM users u") + scalar("SELECT md5(string_agg(b::text, ',' ORDER BY id)) FROM businesses b")
    ok = not bad and other.status == 403 and hours.status == 403 and before == after
    return ok, (f"{2 * len(ADMIN_ENDPOINTS)} role checks + {len(ALL_PROTECTED)} no-token checks, unexpected answers: {bad}; "
                f"other client's appointment: {other.status}; other provider's hours: {hours.status}; users/businesses unchanged={before == after}")


@test("ST-09", "Security (input, password storage)", "Name <script>alert(1)</script>; search and email \"' OR 1=1 --\"; inspect users table",
      "Sign-up, admin search, login", "Script shown as text, never run; no SQL error; only salted hashes stored")
def st09(ev):
    xss = "<script>alert(1)</script>"
    email = uniq("xss")
    r = call("POST", "/api/register", body={"fullName": xss, "email": email, "password": PW_})
    inj = call("POST", "/api/login", body={"email": "' OR 1=1 --", "password": "' OR 1=1 --"})
    inj2 = call("POST", "/api/login", body={"email": "admin@readytime.com' --", "password": "x"})
    b = browser("chrome"); p = page(b)
    fired = []
    p.on("dialog", lambda d: (fired.append(d.message), d.dismiss()))
    do_login(p, *DEMO["admin"]); p.click("#sidebar >> text=User Accounts"); p.fill(".search", "script")
    p.wait_for_timeout(800)
    shown = xss in p.inner_text("table"); ev.append(shot(p, "ST09-1-xss-as-text"))
    p.fill(".search", "' OR 1=1 --"); p.wait_for_timeout(300)
    rows = max(0, p.locator("table tr").count() - 1)
    b.close()
    hashes = sql("SELECT password_hash FROM users")
    plain = [h for (h,) in hashes if ":" not in h or h in ("Admin@1234", "Provider@1234", "Client@1234", PW_)]
    ok = r.status == 200 and inj.status == 401 and inj2.status == 401 and shown and not fired and rows == 0 and not plain
    return ok, (f"script name stored ({r.status}) and shown as text={shown}, dialogs fired={fired}; SQL-like logins {inj.status}/{inj2.status}; "
                f"search \"' OR 1=1 --\" rows {rows}; {len(hashes)} stored passwords, unsalted/plain {len(plain)}")


def timed(fn):
    t = time.perf_counter(); r = fn(); return (time.perf_counter() - t) * 1000, r


def load(fn, users=20, loops=10):
    times, errors = [], 0
    def worker(i):
        nonlocal errors
        out = []
        for j in range(loops):
            ms, r = timed(lambda: fn(i, j))
            out.append(ms)
            if r.status >= 500:
                errors += 1
        return out
    with ThreadPoolExecutor(users) as ex:
        for lst in ex.map(worker, range(users)):
            times += lst
    times.sort()
    p95 = times[int(len(times) * 0.95) - 1]
    return dict(n=len(times), p50=round(statistics.median(times)), p95=round(p95), max=round(times[-1]), errors=errors)


@test("ST-10", "Performance", "20 concurrent users x 10 loops on free slots, booking (+cancel) and a 366-day report",
      "Python ThreadPoolExecutor (JMeter not installed, see limitation), same laptop runs DB, API and load",
      "95th percentile under 2 s for slots and booking, under 3 s for the report")
def st10(ev):
    clients = [new_client(f"Load {i}")[0] for i in range(20)]
    day = wd(14)
    slots = load(lambda i, j: call("GET", f"/api/services/1/slots?date={day + dt.timedelta(days=j % 3)}", clients[i]))
    def book(i, j):
        start = dt.datetime.combine(wd(15 + j % 5), dt.time(8, 0)) + dt.timedelta(minutes=30 * (i % 16) + (60 if i % 16 >= 8 else 0))
        r = call("POST", "/api/appointments", clients[i], {"serviceId": 1, "startAt": start.isoformat(timespec="minutes")})
        if r.status == 200:
            call("POST", f"/api/appointments/{r.json['id']}/cancel", clients[i])
        return r
    booking = load(book)
    report = load(lambda i, j: call("GET", "/api/reports/appointments?from=2026-01-01&to=2027-01-01", ADMIN))
    ok = slots["p95"] < 2000 and booking["p95"] < 2000 and report["p95"] < 3000 and not (slots["errors"] or booking["errors"] or report["errors"])
    import json as _j
    open(os.path.join(EVIDENCE, "EV-ST10-performance.json"), "w").write(_j.dumps(dict(slots=slots, booking=booking, report=report), indent=1))
    ev.append("EV-ST10-performance.json")
    return ok, f"slots {slots}; booking {booking}; 366-day report {report} (milliseconds)"


@test("ST-11", "Compatibility", "ST-01 journey repeated in Edge; Book page at 375 px width", "Edge (installed) 1366 px and Chrome at 375 px",
      "Same behaviour everywhere. No horizontal scroll at 375 px")
def st11(ev):
    ok1, a1, e1, _ = client_journey("msedge", "11e")
    ok2, a2, e2, scroll = client_journey("chrome", "11m", width=375)
    ev += e1 + e2
    return ok1 and ok2 and scroll, f"Edge: {a1} || Chrome 375 px: {a2}"


@test("ST-12", "Usability", "Three classmates do three tasks without help", "Chrome, fresh accounts", "All tasks finished, booking in under 3 minutes")
def st12(ev):
    return False, "Not run in this session: needs three classmates as participants. Script prepared in Appendix (usability session sheet).", "NOT RUN"


@test("ST-13", "Reliability", "Book and cancel 50 times by script, then check the database", "Client B (new), readytime_test",
      "0 errors, 50 Cancelled rows, no Booked leftovers")
def st13(ev):
    ctok, cu, _ = new_client("Client B (ST-13)")
    errors, msgs = 0, []
    for i in range(50):
        free = call("GET", f"/api/services/3/slots?date={wd(1 + i % 10)}", ctok).json
        r = call("POST", "/api/appointments", ctok, {"serviceId": 3, "startAt": free[i % len(free)]})
        if r.status != 200:
            errors += 1; msgs.append(r.short()); continue
        c = call("POST", f"/api/appointments/{r.json['id']}/cancel", ctok)
        errors += c.status != 200
    rows = dict(sql(f"SELECT status, count(*) FROM appointments WHERE client_id={cu['id']} GROUP BY status"))
    return errors == 0 and rows == {"CANCELLED": "50"}, f"errors {errors} {msgs}; rows by status {rows}"


@test("ST-16", "Data integrity", "SQL checks after all system tests", "readytime_test",
      "No overlapping Booked rows per provider. Every provider has a business. Blocked exactly when no_show_count >= 3. "
      "Appointment end = start + service duration (unless the service duration was edited later)")
def st16(ev):
    overlaps = scalar("SELECT count(*) FROM appointments a JOIN appointments b ON a.provider_id=b.provider_id AND a.id<b.id "
                      "AND a.status='BOOKED' AND b.status='BOOKED' AND a.start_at<b.end_at AND b.start_at<a.end_at")
    nobiz = scalar("SELECT count(*) FROM users WHERE role='PROVIDER' AND business_id IS NULL")
    blk = scalar("SELECT count(*) FROM users WHERE role='CLIENT' AND blocked <> (no_show_count >= 3)")
    dur = sql("SELECT a.id, s.name, extract(epoch from a.end_at-a.start_at)/60, s.duration_minutes FROM appointments a JOIN services s ON s.id=a.service_id "
              "WHERE extract(epoch from a.end_at-a.start_at)/60 <> s.duration_minutes")
    edited = [d for d in dur if d[1] != "Physio Session"]
    ok = overlaps == "0" and nobiz == "0" and blk == "0" and not edited
    return ok, f"overlapping BOOKED pairs {overlaps}; providers without business {nobiz}; blocked flag inconsistent {blk}; " \
               f"duration mismatches {len(dur)} (all from FT-29 'Physio Session' edited 30->60 min: {not edited})"


@test("ST-17", "Security (logs)", "Inspect the backend console log after the first start (added during execution)", "backend log of build under test",
      "No password appears in the log")
def st17(ev):
    path = os.path.join(EVIDENCE, "logs", f"backend-build-{BUILD}.log")
    if not os.path.exists(path):
        return False, (f"not executed: backend log {path} not found. Start the backend with "
                       "scripts\\fresh_test_run.ps1, which saves this log, then run ST-17 again."), "BLOCKED"
    raw = open(path, "rb").read()
    # PowerShell's Tee-Object writes UTF-16; decode by BOM so a password can never be missed because of the encoding
    enc = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    log = raw.decode(enc, errors="ignore")
    found = [w for w in ("Admin@1234",) if w in log]
    line = next((l for l in log.splitlines() if "Created first system admin" in l), "")
    ev.append(f"logs/backend-build-{BUILD}.log")
    return not found, f"log line: '{re.sub('Admin@1234', '<password>', line[-80:])}'; password text present={bool(found)}"


if __name__ == "__main__":
    with sync_playwright() as pw:
        PWR = pw
        for t in TESTS:
            t()
    R.save()
