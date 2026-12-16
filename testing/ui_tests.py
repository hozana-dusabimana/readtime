"""Browser tests through the React interface (Playwright, Chromium 1366x768), with screenshots.
Usage: py ui_tests.py [FT-01 IT-03 ...]   (no IDs = all browser tests; ft01 / ui_ft01 also accepted)
Covers the UI parts of functional tests, the screen side of IT-03/IT-04/IT-12.
Screenshots: evidence/screenshots/EV-<test>-<n>.png
"""
import sys, os, re, csv, io, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
from rt import *  # noqa
from playwright.sync_api import sync_playwright, expect

WEB = os.environ.get("RT_WEB", "http://localhost:5500")
SHOTS = os.path.join(EVIDENCE, "screenshots")
os.makedirs(SHOTS, exist_ok=True)


def wanted_tests(args):
    """Turns what was typed (FT-01, ft01 or ui_ft01) into test function names. Unknown names stop the run
    before anything is recorded, so a typo never gives an empty '0 checks' run."""
    known = re.findall(r"^def (ui_\w+)\(ui, ev\)", open(__file__, encoding="utf-8").read(), re.M)
    chosen, unknown = set(), []
    for a in args:
        name = a.strip().lower().replace("-", "")
        name = name if name.startswith("ui_") else "ui_" + name
        (chosen.add(name) if name in known else unknown.append(a))
    if unknown:
        ids = ", ".join(sorted(k[3:5].upper() + "-" + k[5:] for k in known))
        print(f"No browser test for: {', '.join(unknown)}. Nothing was run or recorded.")
        print(f"Browser tests available: {ids}")
        print("Type the ID as in the report, e.g.  py ui_tests.py FT-01 IT-03  (ft01 and ui_ft01 also work).")
        sys.exit(2)
    return chosen


ONLY = wanted_tests(sys.argv[1:])
_problem = check_same_database()   # stop before any result is recorded if the setup is wrong
if _problem:
    print("Cannot run the UI tests: " + _problem)
    sys.exit(2)
R = Recorder("ui")
R.say(f"build under test: {os.popen('git -C .. rev-parse --short HEAD').read().strip()}")
ADMIN, ADMIN_U = login(*DEMO["admin"])
PROV_A, PA_U = login(*DEMO["provider"])
PA = PA_U["id"]
CHANNEL = os.environ.get("RT_CHANNEL")          # None = bundled Chromium, or "chrome" / "msedge"
WIDTH = int(os.environ.get("RT_WIDTH", "1366"))


def wd(n):
    d = today()
    while n:
        d += dt.timedelta(days=1)
        n -= d.isoweekday() <= 5
    return d


def shot(page, name):
    path = os.path.join(SHOTS, f"EV-{name}.png")
    page.screenshot(path=path, full_page=True)
    return f"screenshots/EV-{name}.png"


class UI:
    def __init__(self, pw):
        # RT_HEADED=1 shows the browser window; RT_SLOWMO=<ms> waits between actions so you can follow them
        opts = dict(headless=os.environ.get("RT_HEADED") != "1", slow_mo=int(os.environ.get("RT_SLOWMO", "0")))
        self.browser = pw.chromium.launch(channel=CHANNEL, **opts) if CHANNEL else pw.chromium.launch(**opts)

    def page(self):
        ctx = self.browser.new_context(viewport={"width": WIDTH, "height": 768}, accept_downloads=True,
                                       timezone_id="Africa/Kigali", locale="en-US")
        p = ctx.new_page()
        p.on("dialog", lambda d: d.accept())
        p.set_default_timeout(10000)
        return p

    def login(self, email, password=PW):
        p = self.page()
        p.goto(f"{WEB}/#/login")
        p.fill("#login-email", email)
        p.fill("#login-password", password)
        p.click("#login-button")
        p.wait_for_selector("#page-title")
        return p


def T(test_id, req, scenario, expected):
    """Decorator: runs a UI check, records PASS/FAIL with the screenshot list as evidence."""
    def wrap(fn):
        def go(ui):
            ev = []
            try:
                ok, actual = fn(ui, ev)
            except Exception as e:  # noqa
                ok, actual = False, f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"
            R.record(test_id, req, scenario, expected, actual, ok, evidence=", ".join(ev) or None)
        go.__name__ = fn.__name__
        TESTS.append(go)
        return go
    return wrap


TESTS = []


# ------------------------------------------------------------------ FR1
def signup_steps(p, name, email, pw, confirm=None):
    p.fill("#su-name", name); p.click("#su-next")
    p.fill("#su-email", email); p.click("#su-next")
    p.fill("#su-password", pw); p.fill("#su-confirm", confirm or pw); p.click("#su-next")


@T("FT-01", "FR1.1", "UI: sign up as client (name, email, password twice, review, Create account)",
   "Account created, logged in, Book Appointment opens")
def ui_ft01(ui, ev):
    p = ui.page(); p.goto(f"{WEB}/#/signup")
    signup_steps(p, "Aline Uwase", uniq("uift01"), PW)
    ev.append(shot(p, "FT01-1-review"))
    p.click("#su-create"); p.wait_for_selector("#page-title")
    ev.append(shot(p, "FT01-2-book-page"))
    title = p.inner_text("#page-title")
    return p.url.endswith("#/book") and "Book" in title, f"landed on {p.url.split('#')[1]} titled '{title}'"


@T("FT-02", "FR1.1", "UI: sign up as provider with business", "Business and provider created together, Today's Schedule opens")
def ui_ft02(ui, ev):
    p = ui.page(); p.goto(f"{WEB}/#/signup?as=provider")
    signup_steps(p, "Eric Mugisha", uniq("uift02"), PW)
    p.fill("#su-business", "Mugisha Barber Shop"); p.fill("#su-address", "KN 2 St, Nyamirambo"); p.click("#su-next")
    ev.append(shot(p, "FT02-1-review"))
    p.click("#su-create"); p.wait_for_selector("#page-title")
    ev.append(shot(p, "FT02-2-schedule"))
    return p.url.endswith("#/schedule"), f"landed on {p.url.split('#')[1]} titled '{p.inner_text('#page-title')}'"


@T("FT-03", "FR1.1", "UI: full name 1, 101 then 2 characters", "1 and 101 show the reason under the field and stay; 2 moves on")
def ui_ft03(ui, ev):
    p = ui.page(); p.goto(f"{WEB}/#/signup")
    p.fill("#su-name", "a"); p.click("#su-next")
    e1 = p.inner_text("#su-name-error"); ev.append(shot(p, "FT03-1-one-char"))
    p.fill("#su-name", "a" * 101); p.click("#su-next")
    e2 = p.inner_text("#su-name-error")
    p.fill("#su-name", "ab"); p.click("#su-next")
    moved = p.inner_text("h1")
    ok = e1 == e2 == "Name must be 2 to 100 characters." and moved == "Your email"
    return ok, f"1 char: '{e1}'; 101 chars: '{e2}'; 2 chars -> next step '{moved}'"


@T("FT-04", "FR1.1", "UI: password 7 characters, then two different entries", "Reason shown under the field, stays on the step")
def ui_ft04(ui, ev):
    p = ui.page(); p.goto(f"{WEB}/#/signup")
    p.fill("#su-name", "Pw Test"); p.click("#su-next"); p.fill("#su-email", uniq("pw")); p.click("#su-next")
    p.fill("#su-password", "1234567"); p.fill("#su-confirm", "1234567"); p.click("#su-next")
    e1 = p.inner_text("#su-password-error")
    p.fill("#su-password", "Passw0rd!23"); p.fill("#su-confirm", "Passw0rd!24"); p.click("#su-next")
    e2 = p.inner_text("#su-password-error"); ev.append(shot(p, "FT04-1-mismatch"))
    ok = e1 == "Password must be 8 to 64 characters." and e2 == "The two passwords are not the same."
    return ok, f"7 chars: '{e1}'; different entries: '{e2}'"


@T("FT-05", "FR1.1", "UI: email without @", "Refused with the email message under the field")
def ui_ft05(ui, ev):
    p = ui.page(); p.goto(f"{WEB}/#/signup")
    p.fill("#su-name", "Mail Test"); p.click("#su-next")
    p.fill("#su-email", "clientreadytime.com"); p.click("#su-next")
    e = p.inner_text("#su-email-error"); ev.append(shot(p, "FT05-1-email"))
    return e == "Please enter a valid email, like name@example.com.", f"'{e}'"


@T("FT-06", "FR1.1", "UI: business name of 1 character, address of 201", "Reasons shown, does not move on")
def ui_ft06(ui, ev):
    p = ui.page(); p.goto(f"{WEB}/#/signup?as=provider")
    signup_steps(p, "Biz Ui", uniq("biz"), PW)
    p.fill("#su-business", "b"); p.fill("#su-address", "a" * 201); p.click("#su-next")
    a, b = p.inner_text("#su-business-error"), p.inner_text("#su-address-error"); ev.append(shot(p, "FT06-1-business"))
    return "2 to 100" in a and "2 to 200" in b and p.inner_text("h1") == "Your business", f"'{a}' / '{b}'"


@T("FT-07", "FR1.1", "UI: sign up with client@readytime.com (already used)",
   "\"An account with this email already exists.\", back to the email step, nothing saved")
def ui_ft07(ui, ev):
    before = scalar("SELECT count(*) FROM users")
    p = ui.page(); p.goto(f"{WEB}/#/signup")
    signup_steps(p, "Duplicate Person", "client@readytime.com", PW)
    p.click("#su-create"); p.wait_for_selector("#su-email")
    e = p.inner_text("#su-email-error"); ev.append(shot(p, "FT07-1-duplicate"))
    after = scalar("SELECT count(*) FROM users")
    return e == "An account with this email already exists." and before == after, f"step '{p.inner_text('h1')}', message '{e}', users {before}->{after}"


@T("FT-08", "FR1.2, FR1.5", "UI: log in as admin, provider, client", "Each lands on its own first page with its own menu")
def ui_ft08(ui, ev):
    out = {}
    for k, first in (("admin", "#/overview"), ("provider", "#/schedule"), ("client", "#/book")):
        p = ui.login(*DEMO[k])
        menu = [m.strip() for m in p.locator("#sidebar nav a").all_inner_texts()]
        ev.append(shot(p, f"FT08-{k}"))
        out[k] = (p.url.endswith(first), menu)
    ok = all(v[0] for v in out.values()) and "User Accounts" in out["admin"][1] and "User Accounts" not in out["client"][1] \
        and "Working Hours" in out["provider"][1] and "Book Appointment" in out["client"][1]
    return ok, "; ".join(f"{k}: first page ok={v[0]}, menu={v[1]}" for k, v in out.items())


@T("FT-09", "FR1.2", "UI: wrong password", "\"Wrong email or password.\" shown, no session")
def ui_ft09(ui, ev):
    p = ui.page(); p.goto(f"{WEB}/#/login")
    p.fill("#login-email", "client@readytime.com"); p.fill("#login-password", "Wrong@1234"); p.click("#login-button")
    p.wait_for_function("document.querySelector('#login-error').innerText.length > 0")
    e = p.inner_text("#login-error"); ev.append(shot(p, "FT09-1-wrong-password"))
    return e == "Wrong email or password." and p.evaluate("localStorage.getItem('readytimeToken')") is None, f"'{e}'"


@T("FT-11", "FR1.3", "UI: log out, then press Back", "Login page shown. Protected page not shown again")
def ui_ft11(ui, ev):
    tok, u, email = new_client("Logout Ui")
    p = ui.login(email)
    p.click("#logout-button"); p.wait_for_selector("#public-nav")
    p.go_back(); p.wait_for_timeout(800)
    ev.append(shot(p, "FT11-1-after-back"))
    sidebar = p.locator("#sidebar").count()
    return sidebar == 0 and p.evaluate("localStorage.getItem('readytimeToken')") is None, f"after Back: url {p.url.split('#')[1]}, sidebar visible={sidebar > 0}"


@T("FT-13", "FR1.4", "UI: change password with mismatched new entries, then with a wrong current password",
   "Mismatch shown under the field; \"Your current password is wrong.\"")
def ui_ft13(ui, ev):
    tok, u, email = new_client("Profile Ui")
    p = ui.login(email); p.goto(f"{WEB}/#/profile"); p.wait_for_selector("#password-form")
    fields = p.locator("#password-form input")
    fields.nth(0).fill(PW); fields.nth(1).fill("NewPassw0rd!"); fields.nth(2).fill("NewPassw0rd?")
    p.click("#save-password")
    e1 = p.inner_text("#p-confirm-error")
    fields.nth(0).fill("Wrong@12345"); fields.nth(2).fill("NewPassw0rd!")
    p.click("#save-password"); p.wait_for_selector("#message:not([hidden])")
    e2 = p.inner_text("#message"); ev.append(shot(p, "FT13-1-wrong-current"))
    return e1 == "The two passwords are not the same." and e2 == "Your current password is wrong.", f"'{e1}' / '{e2}'"


@T("FT-14", "FR1.5", "UI: client types the admin page address #/users", "Client's own first page shown instead")
def ui_ft14(ui, ev):
    p = ui.login(*DEMO["client"])
    p.goto(f"{WEB}/#/users"); p.wait_for_timeout(800)
    ev.append(shot(p, "FT14-1-redirect"))
    return p.url.endswith("#/book"), f"ended on {p.url.split('#')[1]}"


# ------------------------------------------------------------------ FR3 admin pages
@T("FT-24", "FR3.3", "UI: filter accounts by role, then search part of a name and part of an email",
   "List narrows while typing. Shows role, business, no-show count, status")
def ui_ft24(ui, ev):
    p = ui.login(*DEMO["admin"]); p.goto(f"{WEB}/#/users"); p.wait_for_selector(".role-filter")
    rows = lambda: p.locator("table tr").count() - 1
    total = rows()
    p.select_option(".role-filter", "PROVIDER"); prov = rows()
    p.select_option(".role-filter", ""); p.fill(".search", "grace"); g = rows()
    p.fill(".search", "provider@readytime"); e = rows(); ev.append(shot(p, "FT24-1-search"))
    db_prov = int(scalar("SELECT count(*) FROM users WHERE role='PROVIDER'"))
    ok = prov == db_prov and g >= 1 and e == 1 and total == int(scalar("SELECT count(*) FROM users"))
    return ok, f"all {total}; role=PROVIDER {prov} (DB {db_prov}); search 'grace' {g}; search 'provider@readytime' {e}"


@T("FT-26", "FR3.4", "UI: admin looks for Disable on own row", "No button on own row")
def ui_ft26(ui, ev):
    p = ui.login(*DEMO["admin"]); p.goto(f"{WEB}/#/users"); p.wait_for_selector(".role-filter")
    p.fill(".search", "admin@readytime.com")
    own_btn = p.locator(f"[data-user='{ADMIN_U['id']}']").count()
    you = p.locator("text=(you)").count(); ev.append(shot(p, "FT26-1-own-row"))
    return own_btn == 0 and you == 1, f"disable button on own row: {own_btn}, '(you)' label: {you}"


# ------------------------------------------------------------------ FR5 hours page
@T("FT-33", "FR5.2", "UI: Working Hours page shows time per day and total per week",
   "Monday shows 8h, weekly total 44h for the seeded week")
def ui_ft33(ui, ev):
    p = ui.login(*DEMO["provider"]); p.goto(f"{WEB}/#/hours"); p.wait_for_selector(".week-row")
    mon = p.locator(".week-row").nth(0).locator(".total").inner_text()
    total = p.locator(".card-header strong").first.inner_text(); ev.append(shot(p, "FT33-1-hours"))
    return mon == "8h" and total == "44h", f"Monday '{mon}', weekly total '{total}'"


@T("FT-37", "FR5.2", "UI: change several days, press Discard changes", "Last saved hours shown again")
def ui_ft37(ui, ev):
    p = ui.login(*DEMO["provider"]); p.goto(f"{WEB}/#/hours"); p.wait_for_selector(".week-row")
    before = p.locator(".week-row .total").all_inner_texts()
    p.locator("[data-day-toggle='7']").evaluate("e => e.click()")
    p.locator("[data-day-toggle='1']").evaluate("e => e.click()")
    changed = p.locator(".week-row .total").all_inner_texts(); ev.append(shot(p, "FT37-1-changed"))
    p.click(".discard"); p.wait_for_timeout(800)
    after = p.locator(".week-row .total").all_inner_texts(); ev.append(shot(p, "FT37-2-discarded"))
    return changed != before and after == before, f"before {before}; edited {changed}; after discard {after}"


# ------------------------------------------------------------------ FR6 booking page
def open_book(p, day):
    p.goto(f"{WEB}/#/book"); p.wait_for_selector("#b-business")
    p.select_option("#b-business", "1"); p.wait_for_selector("[data-provider='2']")
    p.click("[data-provider='2']"); p.wait_for_timeout(300)
    p.click("[data-service='1']"); p.wait_for_timeout(500)
    while p.locator(f"[data-date='{day}']").count() == 0:
        p.click("#week-next"); p.wait_for_timeout(500)
    p.click(f"[data-date='{day}']"); p.wait_for_timeout(600)


@T("FT-38", "FR6.1, FR6.2", "UI: client chooses business, provider, service",
   "Only active services with duration and price. 7-day strip with free-slot counts")
def ui_ft38(ui, ev):
    tok, u, email = new_client("Book Ui 38")
    p = ui.login(email); open_book(p, wd(1))
    days = p.locator(".date-strip .day").count()
    counts = p.locator(".date-strip .day .open").all_inner_texts()
    services = p.locator("[data-service] .title").all_inner_texts(); ev.append(shot(p, "FT38-1-choose"))
    active_db = [r[0] for r in sql(f"SELECT name FROM services WHERE provider_id={PA} AND active ORDER BY name")]
    return days == 7 and sorted(services) == sorted(active_db), f"{days} days with counts {counts}; services shown {services}"


@T("FT-39", "FR6.2", "UI: choose a weekday", "Morning/afternoon groups. No 12:00 to 13:00 slots")
def ui_ft39(ui, ev):
    tok, u, email = new_client("Book Ui 39")
    p = ui.login(email); open_book(p, wd(2))
    labels = p.locator(".section-label").all_inner_texts()
    times = p.locator("[data-slot]").all_inner_texts(); ev.append(shot(p, "FT39-1-slots"))
    noon = [t for t in times if t.startswith("12:")]
    groups = [l for l in labels if "morning" in l.lower() or "afternoon" in l.lower()]
    return len(groups) == 2 and not noon, f"groups {groups}; {len(times)} slots; 12:xx slots {noon}"


@T("FT-42", "FR6.2", "UI: today + 30 selectable, today + 31 not", "+30 selectable, +31 not")
def ui_ft42(ui, ev):
    tok, u, email = new_client("Book Ui 42")
    p = ui.login(email); p.goto(f"{WEB}/#/book"); p.wait_for_selector("#b-business")
    p.select_option("#b-business", "1"); p.wait_for_timeout(600)
    d30, d31 = (today() + dt.timedelta(days=30)).isoformat(), (today() + dt.timedelta(days=31)).isoformat()
    for _ in range(6):
        if p.locator(f"[data-date='{d30}']").count():
            break
        if p.locator("#week-next").is_disabled():
            break
        p.click("#week-next"); p.wait_for_timeout(500)
    en30 = p.locator(f"[data-date='{d30}']").is_enabled()
    b31 = p.locator(f"[data-date='{d31}']")
    dis31 = b31.count() == 0 or b31.is_disabled()
    ev.append(shot(p, "FT42-1-last-week"))
    return en30 and dis31, f"{d30} enabled={en30}; {d31} disabled or not offered={dis31}; next-week button disabled={p.locator('#week-next').is_disabled()}"


@T("FT-43", "FR6.3", "UI: select a time", "Summary shows date, time, business address and price matching the service")
def ui_ft43(ui, ev):
    tok, u, email = new_client("Book Ui 43")
    p = ui.login(email); open_book(p, wd(3))
    p.locator("[data-slot]").first.click(); p.wait_for_selector(".summary")
    s = p.inner_text(".summary"); ev.append(shot(p, "FT43-1-summary"))
    ok = "ReadyTime Demo Clinic" in s and "KG 7 Ave, Kigali" in s and "10,000 RWF" in s and "30 min" in s
    return ok, s.replace("\n", " | ")


@T("FT-44", "FR6.4", "UI: Confirm appointment", "Status Booked, My Appointments opens with it")
def ui_ft44(ui, ev):
    tok, u, email = new_client("Book Ui 44")
    p = ui.login(email); open_book(p, wd(3))
    p.locator("[data-slot]").nth(2).click(); p.click("#confirm-booking")
    p.wait_for_url(re.compile(r".*#/appointments")); p.wait_for_selector(".appt-card")
    ev.append(shot(p, "FT44-1-my-appointments"))
    badge = p.locator(".appt-card").first.inner_text()
    return "BOOKED" in badge.upper(), badge.replace("\n", " | ")[:160]


@T("FT-48", "FR6.4", "UI: double-click Confirm", "Double-click creates only one appointment")
def ui_ft48(ui, ev):
    tok, u, email = new_client("Book Ui 48")
    p = ui.login(email); open_book(p, wd(4))
    p.locator("[data-slot]").nth(5).click()
    p.dblclick("#confirm-booking"); p.wait_for_timeout(1500)
    rows = int(scalar(f"SELECT count(*) FROM appointments WHERE client_id={u['id']}"))
    ev.append(shot(p, "FT48-1-after-double-click"))
    return rows == 1, f"appointments created by the double-click: {rows}"


@T("IT-04", "FR6.4", "UI: client with 2 active appointments opens Book Appointment", "Limit shown on screen and Confirm disabled")
def ui_it04(ui, ev):
    tok, u, email = new_client("Two Active Ui")
    call("POST", "/api/appointments", tok, {"serviceId": 1, "startAt": iso(wd(5), "13:00")})
    call("POST", "/api/appointments", tok, {"serviceId": 1, "startAt": iso(wd(5), "13:30")})
    p = ui.login(email); open_book(p, wd(6))
    p.locator("[data-slot]").first.click()
    txt = p.inner_text("main"); dis = p.locator("#confirm-booking").is_disabled(); ev.append(shot(p, "IT04-1-limit"))
    return "You already have 2 active appointments." in txt and dis, f"message on screen={'You already have 2 active appointments.' in txt}, Confirm disabled={dis}"


# ------------------------------------------------------------------ FR7
@T("FT-50", "FR7.1", "UI: client opens My Appointments with an appointment starting in about 90 minutes",
   "Buttons disabled, 'less than 2 hours' shown")
def ui_ft50(ui, ev):
    ensure_business_b()   # normally made by the functional suite; created here when the UI suite runs on its own
    tok, u, email = new_client("Cutoff Ui")
    start = now().replace(second=0) + dt.timedelta(minutes=95)
    # provider B (Kigali Smile Dental Care) so the row cannot collide with Provider A's FT-50 test data
    pb, sb = sql("SELECT s.provider_id, s.id FROM services s WHERE s.name='Dental Check'")[0]
    scalar(f"INSERT INTO appointments (client_id,provider_id,service_id,start_at,end_at) VALUES ({u['id']},{pb},{sb},'{start}','{start + dt.timedelta(minutes=30)}') RETURNING id")
    p = ui.login(email); p.goto(f"{WEB}/#/appointments"); p.wait_for_selector(".appt-card")
    c = p.locator("[data-action='cancel']").first.is_disabled()
    r = p.locator("[data-action='reschedule']").first.is_disabled()
    txt = p.inner_text(".appt-card"); ev.append(shot(p, "FT50-1-cutoff"))
    return c and r and "Less than 2 hours left" in txt, f"cancel disabled={c}, reschedule disabled={r}, text: {'Less than 2 hours left' in txt}"


@T("FT-51", "FR7.2", "UI: client reschedules through the pop-up", "Time moved, still Booked")
def ui_ft51(ui, ev):
    tok, u, email = new_client("Resched Ui")
    a = call("POST", "/api/appointments", tok, {"serviceId": 1, "startAt": iso(wd(7), "15:00")}).json
    p = ui.login(email); p.goto(f"{WEB}/#/appointments"); p.wait_for_selector(".appt-card")
    p.click("[data-action='reschedule']"); p.wait_for_selector(".r-slots [data-start]")
    ev.append(shot(p, "FT51-1-modal"))
    target = p.locator(".r-slots [data-start]").first.get_attribute("data-start")
    p.locator(".r-slots [data-start]").first.click(); p.wait_for_timeout(1000)
    st = sql(f"SELECT start_at, status FROM appointments WHERE id={a['id']}")[0]
    ev.append(shot(p, "FT51-2-moved"))
    return st[0].startswith(target.replace("T", " ")) and st[1] == "BOOKED", f"moved to {st[0]}, status {st[1]}"


# ------------------------------------------------------------------ FR8 / FR9
@T("FT-58", "FR8.2", "UI: Moderation tabs Flagged, Blocked, All and search by name",
   "Each filter lists the right clients with count and status")
def ui_ft58(ui, ev):
    # precondition: at least one blocked (so also flagged) client named "Client D". The functional suite unblocks its
    # Client D in FT-59, so when there is none (UI suite alone, or after FT-59) one is prepared here in SQL.
    if int(scalar("SELECT count(*) FROM users WHERE role='CLIENT' AND blocked")) == 0:
        _, cd, _ = new_client("Client D (moderation UI)")
        sql(f"UPDATE users SET no_show_count=3, blocked=true WHERE id={cd['id']} RETURNING 1")
    p = ui.login(*DEMO["admin"]); p.goto(f"{WEB}/#/moderation"); p.wait_for_selector("[data-tab='FLAGGED']")
    rows = lambda: max(p.locator("table tr").count() - 1, 0)   # an empty tab shows a message, no table = 0 rows
    res = {}
    for t in ("FLAGGED", "BLOCKED", "ALL"):
        p.click(f"[data-tab='{t}']"); p.wait_for_timeout(300); res[t] = rows()
        ev.append(shot(p, f"FT58-{t.lower()}"))
    p.fill(".search", "Client D"); res["search"] = rows()
    db = {"FLAGGED": int(scalar("SELECT count(*) FROM users WHERE role='CLIENT' AND (blocked OR no_show_count>0)")),
          "BLOCKED": int(scalar("SELECT count(*) FROM users WHERE role='CLIENT' AND blocked")),
          "ALL": int(scalar("SELECT count(*) FROM users WHERE role='CLIENT'"))}
    ok = all(res[k] == db[k] for k in db) and res["search"] >= 1
    return ok, f"screen {res} vs SQL {db}"


@T("FT-60", "FR9.1", "UI: client opens All, Active, Past", "Correct cards per tab. Active and no-show counts")
def ui_ft60(ui, ev):
    tok, u, email = new_client("Tabs Ui")
    call("POST", "/api/appointments", tok, {"serviceId": 1, "startAt": iso(wd(8), "16:00")})
    past = now().replace(second=0) - dt.timedelta(days=5)
    aid = scalar(f"INSERT INTO appointments (client_id,provider_id,service_id,start_at,end_at,status) VALUES ({u['id']},{PA},1,'{past}','{past + dt.timedelta(minutes=30)}','COMPLETED') RETURNING id")
    p = ui.login(email); p.goto(f"{WEB}/#/appointments"); p.wait_for_selector(".appt-card")
    res = {}
    for t in ("ALL", "ACTIVE", "PAST"):
        p.click(f"[data-tab='{t}']"); p.wait_for_timeout(300); res[t] = p.locator(".appt-card").count()
    head = p.inner_text(".card-header p"); ev.append(shot(p, "FT60-1-past-tab"))
    return res == {"ALL": 2, "ACTIVE": 1, "PAST": 1} and head.startswith("1 active"), f"cards {res}; header '{head}'"


@T("FT-61", "FR9.2", "UI: provider uses Previous, Next, Today and status tabs",
   "Right day's appointments. Counts for today, upcoming, waiting for attendance, no-shows match the data")
def ui_ft61(ui, ev):
    p = ui.login(*DEMO["provider"]); p.goto(f"{WEB}/#/schedule"); p.wait_for_selector(".day-input")
    vals = p.locator(".stat-value").all_inner_texts()
    rows = call("GET", "/api/appointments", PROV_A).json
    n, t = now().isoformat(timespec="seconds"), today().isoformat()
    exp = [sum(a["startAt"][:10] == t and a["status"] != "CANCELLED" for a in rows),
           sum(a["status"] == "BOOKED" and a["startAt"] > n for a in rows),
           sum(a["status"] == "BOOKED" and a["startAt"] <= n for a in rows),
           sum(a["status"] == "NO_SHOW" for a in rows)]
    d0 = p.input_value(".day-input"); p.click(".day-next"); d1 = p.input_value(".day-input")
    p.click(".day-prev"); p.click(".day-prev"); d2 = p.input_value(".day-input"); p.click(".day-today"); d3 = p.input_value(".day-input")
    p.click("[data-tab='NO_SHOW']"); ev.append(shot(p, "FT61-1-schedule"))
    ok = [int(v) for v in vals] == exp and d0 == d3 == t and d1 > d0 > d2
    return ok, f"cards {vals} vs computed {exp}; day nav {d0} -> next {d1} -> prev x2 {d2} -> today {d3}"


@T("FT-62", "FR9.3", "UI: admin opens Overview", "Totals equal SQL counts")
def ui_ft62(ui, ev):
    p = ui.login(*DEMO["admin"]); p.wait_for_selector(".stat-value")
    vals = [v.strip() for v in p.locator(".stat-value").all_inner_texts()[:4]]
    exp = [scalar("SELECT count(*) FROM users"), scalar("SELECT count(*) FROM businesses"),
           scalar("SELECT count(*) FROM users WHERE role='CLIENT' AND blocked"), scalar("SELECT count(*) FROM appointments")]
    ev.append(shot(p, "FT62-1-overview"))
    return vals == exp, f"screen {vals} vs SQL {exp} (users, businesses, blocked clients, appointments)"


# ------------------------------------------------------------------ FR10 reports
@T("FT-64", "FR10.1", "UI: provider report", "Only provider's appointments, no per-provider block")
def ui_ft64(ui, ev):
    p = ui.login(*DEMO["provider"]); p.goto(f"{WEB}/#/reports"); p.wait_for_selector("#r-title")
    prov = p.locator("#by-provider").count(); ev.append(shot(p, "FT64-1-provider-report"))
    q = ui.login(*DEMO["admin"]); q.goto(f"{WEB}/#/reports"); q.wait_for_selector("#r-title")
    adm = q.locator("#by-provider").count()
    return prov == 0 and adm == 1, f"per-provider table: provider view {prov}, admin view {adm}"


@T("FT-65", "FR10.1", "UI: each preset Today, Last 7 days, This month, Last 30 days, Next 30 days",
   "Start and end dates set correctly relative to the run date")
def ui_ft65(ui, ev):
    p = ui.login(*DEMO["admin"]); p.goto(f"{WEB}/#/reports"); p.wait_for_selector("#r-title")
    t = today(); D = dt.timedelta
    exp = {"today": (t, t), "7": (t - D(days=6), t), "month": (t.replace(day=1), t), "30": (t - D(days=29), t), "next30": (t, t + D(days=29))}
    got = {}
    for k in exp:
        p.click(f"[data-preset='{k}']"); p.wait_for_timeout(600)
        got[k] = (p.input_value("#r-from"), p.input_value("#r-to"))
    ok = all(got[k] == (a.isoformat(), b.isoformat()) for k, (a, b) in exp.items())
    ev.append(shot(p, "FT65-1-next30"))
    return ok, f"run date {t}: {got}"


@T("FT-66", "FR10.1", "UI: end date before start date, then a 367-day period", "Reason shown and previous report kept")
def ui_ft66(ui, ev):
    p = ui.login(*DEMO["admin"]); p.goto(f"{WEB}/#/reports"); p.wait_for_selector("#r-title")
    before = p.inner_text("#r-title")
    p.fill("#r-from", "2026-12-10"); p.fill("#r-to", "2026-12-09"); p.click("#r-run")
    p.wait_for_selector("#message:not([hidden])"); m1 = p.inner_text("#message"); ev.append(shot(p, "FT66-1-end-before-start"))
    p.wait_for_timeout(5200)
    p.fill("#r-from", "2026-01-01"); p.fill("#r-to", "2027-01-02"); p.click("#r-run")
    p.wait_for_selector("#message:not([hidden])"); m2 = p.inner_text("#message")
    after = p.inner_text("#r-title")
    return m1 == "The end date must be on or after the start date." and m2 == "A report can cover at most 366 days." and before == after, \
        f"'{m1}' / '{m2}'; report title before '{before}', after '{after}'"


@T("FT-67", "FR10.2", "UI: Download CSV for a period with data (deviation: plan period 24-30 Nov holds no test data)",
   "File readytime-report-<from>-to-<to>.csv. Rows and totals match the screen")
def ui_ft67(ui, ev):
    frm, to = (today() - dt.timedelta(days=7)).isoformat(), (today() + dt.timedelta(days=30)).isoformat()
    p = ui.login(*DEMO["admin"]); p.goto(f"{WEB}/#/reports"); p.wait_for_selector("#r-title")
    p.fill("#r-from", frm); p.fill("#r-to", to); p.click("#r-run"); p.wait_for_timeout(1200)
    screen_rows = p.locator("#r-rows tr").count() - 1
    with p.expect_download() as d:
        p.click("#r-csv")
    f = d.value
    path = os.path.join(EVIDENCE, f.suggested_filename); f.save_as(path)
    data = list(csv.reader(io.StringIO(open(path, encoding="utf-8-sig").read())))
    api_rows = len(call("GET", f"/api/reports/appointments?from={frm}&to={to}", ADMIN).json["rows"])
    S_IT12.update(csv=len(data) - 1, screen=screen_rows, api=api_rows,
                  sql=int(scalar(f"SELECT count(*) FROM appointments WHERE start_at >= '{frm}' AND start_at < '{dt.date.fromisoformat(to) + dt.timedelta(days=1)}'")))
    ev.append(shot(p, "FT67-1-report")); ev.append(f.suggested_filename)
    ok = f.suggested_filename == f"readytime-report-{frm}-to-{to}.csv" and len(data) - 1 == screen_rows == api_rows
    return ok, f"file {f.suggested_filename}; CSV data rows {len(data) - 1}, screen rows {screen_rows}, API rows {api_rows}; header {data[0]}"


S_IT12 = {}


@T("IT-12", "FR10.1, FR10.2", "Screen rows = SQL count = CSV rows for the same period", "Same numbers everywhere")
def ui_it12(ui, ev):
    ev.append("functional/ui logs")
    return len(set(S_IT12.values())) == 1 and S_IT12, f"{S_IT12}"


@T("FT-68", "FR10.2", "UI: Print (print preview emulated)", "Report only, no menus or buttons")
def ui_ft68(ui, ev):
    p = ui.login(*DEMO["admin"]); p.goto(f"{WEB}/#/reports"); p.wait_for_selector("#r-title")
    p.emulate_media(media="print")
    side, btn = p.locator("#sidebar").is_visible(), p.locator("#r-csv").is_visible()
    title = p.locator("#r-title").is_visible(); ev.append(shot(p, "FT68-1-print"))
    p.pdf(path=os.path.join(EVIDENCE, "EV-FT68-report-print.pdf")); ev.append("EV-FT68-report-print.pdf")
    return not side and not btn and title, f"sidebar visible={side}, buttons visible={btn}, report visible={title}"


# ------------------------------------------------------------------ FR11 public pages
@T("FT-70", "FR11.1", "UI: visitor opens the site", "Home with Home, How it works, For businesses, Log in, Get started")
def ui_ft70(ui, ev):
    p = ui.page(); p.goto(WEB); p.wait_for_selector("#public-nav")
    nav = p.inner_text("#public-nav"); ev.append(shot(p, "FT70-1-home"))
    ok = all(x in nav for x in ("Home", "How it works", "For businesses", "Log in", "Get started"))
    return ok, nav.replace("\n", " | ")


@T("FT-71", "FR11.1", "UI: open How it works and For businesses", "Each page shown")
def ui_ft71(ui, ev):
    p = ui.page(); p.goto(WEB); p.wait_for_selector("#public-nav")
    p.click("#public-nav >> text=How it works"); p.wait_for_timeout(400); a = p.url; h1 = p.inner_text("#app")[:40]; ev.append(shot(p, "FT71-1-how"))
    p.click("#public-nav >> text=For businesses"); p.wait_for_timeout(400); b = p.url; h2 = p.inner_text("#app")[:40]; ev.append(shot(p, "FT71-2-business"))
    return a.endswith("#/how-it-works") and b.endswith("#/for-business"), f"{a.split('#')[1]} '{h1}'; {b.split('#')[1]} '{h2}'"


@T("FT-72", "FR11.1", "UI: Get started, Register as a provider", "Client sign-up, provider sign-up")
def ui_ft72(ui, ev):
    p = ui.page(); p.goto(WEB); p.wait_for_selector("#nav-signup")
    p.click("#nav-signup"); p.wait_for_timeout(400); a = p.inner_text(".step-title")
    p.goto(f"{WEB}/#/for-business"); p.click("#provider-signup"); p.wait_for_timeout(400); b = p.inner_text(".step-title")
    ev.append(shot(p, "FT72-1-provider-signup"))
    return "client" in a.lower() and "service provider" in b.lower(), f"Get started -> '{a}'; Register as a provider -> '{b}'"


@T("FT-73", "FR11.1", "UI: open /does-not-exist", "Home page shown")
def ui_ft73(ui, ev):
    p = ui.page(); p.goto(f"{WEB}/#/does-not-exist"); p.wait_for_timeout(600)
    ev.append(shot(p, "FT73-1-unknown"))
    return p.url.rstrip("/").endswith("#"), f"ended on '{p.url}'"


# ------------------------------------------------------------------ IT-03 screen side
@T("IT-03", "FR1.3", "UI: session expires (expires_at set to the past) while the user is inside the app, user opens another page",
   "Next call 401. Frontend clears the token and shows the login page")
def ui_it03(ui, ev):
    tok, u, email = new_client("Expiry Ui")
    p = ui.login(email)
    token = p.evaluate("localStorage.getItem('readytimeToken')")
    sql(f"UPDATE sessions SET expires_at = now() - interval '1 minute' WHERE token='{token}' RETURNING 1")
    p.click("#sidebar >> text=My Appointments"); p.wait_for_timeout(1500)
    msg = p.inner_text("#message") if p.locator("#message:not([hidden])").count() else ""
    still_in = p.locator("#sidebar").count() > 0
    kept = p.evaluate("localStorage.getItem('readytimeToken')") is not None
    ev.append(shot(p, "IT03-1-after-expiry"))
    p.reload(); p.wait_for_timeout(1500)
    after_reload = p.locator("#sidebar").count() == 0
    ev.append(shot(p, "IT03-2-after-reload"))
    ok = not still_in and not kept
    return ok, f"in-app navigation: still on app page={still_in}, message '{msg}', token still stored={kept}; after a full reload login page shown={after_reload}"


if __name__ == "__main__":
    with sync_playwright() as pw:
        ui = UI(pw)
        for t in TESTS:
            if not ONLY or t.__name__ in ONLY:
                t(ui)
        ui.browser.close()
    R.save()
