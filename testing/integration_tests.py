"""Integration tests IT-01 to IT-14 (testing plan section 6.2), bottom-up:
repositories+PostgreSQL -> services+repositories -> controllers+exception handler -> HTTP/CORS.
IT-13 (component unavailable) and the screen part of IT-03/IT-04 are in ui_tests.py.
"""
import sys, os, threading, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
from rt import *  # noqa

R = Recorder("integration")
R.say(f"build under test: {os.popen('git -C .. rev-parse --short HEAD').read().strip()}")
ADMIN, ADMIN_U = login(*DEMO["admin"])
PROV_A, PA_U = login(*DEMO["provider"])
PA = PA_U["id"]
SVC = 1


def wd(n):
    d = today()
    while n:
        d += dt.timedelta(days=1)
        n -= d.isoweekday() <= 5
    return d


# ---------- step 1: repositories + PostgreSQL schema
def it09():
    day = wd(17)
    results = []
    for i in range(20):
        hh = f"{8 + (i // 2) % 4:02d}:{'00' if i % 2 == 0 else '30'}" if i < 8 else None
        # 20 different slots across 2 days so every repeat races on a fresh slot
        d = day if i < 10 else wd(18)
        slot_minutes = (i % 10) * 30
        start = dt.datetime.combine(d, dt.time(13, 0)) + dt.timedelta(minutes=slot_minutes) if slot_minutes < 240 \
            else dt.datetime.combine(d, dt.time(8, 0)) + dt.timedelta(minutes=slot_minutes - 240)
        c1, _, _ = new_client(f"IT09 a{i}")
        c2, _, _ = new_client(f"IT09 b{i}")
        out = []
        bar = threading.Barrier(2)

        def go(tok):
            bar.wait()
            out.append(call("POST", "/api/appointments", tok, {"serviceId": SVC, "startAt": start.isoformat(timespec='minutes')}).status)
        th = [threading.Thread(target=go, args=(t,)) for t in (c1, c2)]
        [t.start() for t in th]
        [t.join() for t in th]
        rows = int(scalar(f"SELECT count(*) FROM appointments WHERE provider_id={PA} AND start_at='{start}' AND status='BOOKED'"))
        results.append((sorted(out), rows))
    good = sum(r == ([200, 409], 1) for r in results)
    # direct SQL insert of an overlapping BOOKED row must be refused by the exclusion constraint
    s = dt.datetime.combine(day, dt.time(13, 0))
    code, msg = sql_raw(f"INSERT INTO appointments (client_id, provider_id, service_id, start_at, end_at) "
                        f"VALUES (3, {PA}, {SVC}, '{s + dt.timedelta(minutes=15)}', '{s + dt.timedelta(minutes=45)}')")
    ok = good == 20 and code != 0 and "no_overlapping_bookings" in msg
    return ok, f"{good}/20 repeats gave exactly one 200 + one 409 and one row; direct overlapping INSERT: {msg.splitlines()[0][:120]}"
R.run("IT-09", "FR6.4", "Two parallel POST /appointments x 20 repeats, row locks, DB constraint",
      "Every repeat: one 201/200 and one 409. Never two rows. Direct SQL insert of an overlap rejected by the constraint", it09)


def it02():
    before = scalar("SELECT count(*) FROM businesses")
    r = call("POST", "/api/register/provider", body={"fullName": "Rollback Test", "email": "provider@readytime.com",
                                                     "password": PW, "businessName": "Should Not Exist Ltd", "businessAddress": "Nowhere"})
    after = scalar("SELECT count(*) FROM businesses")
    ghost = scalar("SELECT count(*) FROM businesses WHERE name='Should Not Exist Ltd'")
    return r.status == 409 and before == after and ghost == "0", f"{r.short()}; businesses {before} -> {after}; orphan rows {ghost}"
R.run("IT-02", "FR1.1", "POST /api/register/provider with a used email and a new business name (one transaction)",
      "409. No new businesses row left behind", it02)


def it10():
    ct, cu, _ = new_client("Client E (IT-10)")
    base = now().replace(second=0) - dt.timedelta(days=4)
    ids = [int(scalar(f"INSERT INTO appointments (client_id,provider_id,service_id,start_at,end_at) VALUES "
                      f"({cu['id']},{PA},{SVC},'{base + dt.timedelta(hours=i)}','{base + dt.timedelta(hours=i, minutes=30)}') RETURNING id"))
           for i in range(3)]
    trail = []
    for aid in ids:
        call("POST", f"/api/appointments/{aid}/status", PROV_A, {"status": "NO_SHOW"})
        st = scalar(f"SELECT status FROM appointments WHERE id={aid}")
        cnt, blk = sql(f"SELECT no_show_count, blocked FROM users WHERE id={cu['id']}")[0]
        trail.append((st, int(cnt), blk))
    nb = call("POST", "/api/appointments", ct, {"serviceId": SVC, "startAt": iso(wd(19), "09:00")})
    ok = trail == [("NO_SHOW", 1, "f"), ("NO_SHOW", 2, "f"), ("NO_SHOW", 3, "t")] and nb.status == 403
    return ok, f"(appointment status, users.no_show_count, users.blocked) after each call: {trail}; next booking {nb.status}"
R.run("IT-10", "FR8.1", "POST /appointments/{id}/status -> appointments + users updated together",
      "Status NO_SHOW and no_show_count +1 in the same transaction. Blocked = true at 3. Next booking 403", it10)

# ---------- step 2: services + repositories
def it07():
    em = uniq("it07")
    call("POST", "/api/admin/businesses/1/providers", ADMIN, {"fullName": "IT07 Provider", "email": em, "password": PW})
    tok, u = login(em)
    week = [{"dayOfWeek": d, "startTime": "08:00", "endTime": "12:00"} for d in range(1, 6)]
    a = call("PUT", f"/api/providers/{u['id']}/hours", tok, {"hours": week})
    rows1 = sql(f"SELECT day_of_week, start_time, end_time FROM working_hours WHERE provider_id={u['id']} ORDER BY 1")
    bad = week[:4] + [{"dayOfWeek": 5, "startTime": "12:00", "endTime": "09:00"}]
    b = call("PUT", f"/api/providers/{u['id']}/hours", tok, {"hours": bad})
    rows2 = sql(f"SELECT day_of_week, start_time, end_time FROM working_hours WHERE provider_id={u['id']} ORDER BY 1")
    ok = a.status == 200 and len(rows1) == 5 and b.status == 400 and rows2 == rows1
    return ok, f"valid week {a.status}, {len(rows1)} rows stored; bad week {b.short()}; rows unchanged={rows2 == rows1}"
R.run("IT-07", "FR5.1", "PUT /providers/{id}/hours -> working_hours (replace all periods in one go)",
      "Valid week fully replaced. Bad week refused and old rows still there", it07)


def it08():
    day = wd(17)
    hrs = sql(f"SELECT start_time, end_time FROM working_hours WHERE provider_id={PA} AND day_of_week={day.isoweekday()}")
    booked = sql(f"SELECT start_at, end_at FROM appointments WHERE provider_id={PA} AND status='BOOKED' AND start_at::date='{day}'")
    expect = []
    for s, e in hrs:
        t = dt.datetime.combine(day, dt.time.fromisoformat(s))
        end = dt.datetime.combine(day, dt.time.fromisoformat(e))
        while t + dt.timedelta(minutes=30) <= end:
            clash = any(t < dt.datetime.fromisoformat(b[1]) and dt.datetime.fromisoformat(b[0]) < t + dt.timedelta(minutes=30) for b in booked)
            if not clash and t > now():
                expect.append(t.isoformat(timespec="minutes"))
            t += dt.timedelta(minutes=30)
    got = call("GET", f"/api/services/{SVC}/slots?date={day}", ADMIN).json
    return sorted(expect) == got, f"{day}: {len(hrs)} stored periods, {len(booked)} bookings; hand-computed {len(expect)} slots, API {len(got)}, equal={sorted(expect) == got}"
R.run("IT-08", "FR6.2", "GET /services/{id}/slots -> SlotCalculator -> working_hours + appointments",
      "Returned list equals the list worked out by hand from the stored hours minus the bookings", it08)


def it11():
    biz = call("POST", "/api/admin/businesses", ADMIN, {"name": "IT11 Spa", "address": "KG 9 Ave"}).json["id"]
    em = uniq("it11")
    call("POST", f"/api/admin/businesses/{biz}/providers", ADMIN, {"fullName": "IT11 Provider", "email": em, "password": PW})
    tok, u = login(em)
    call("PUT", f"/api/providers/{u['id']}/hours", tok, {"hours": [{"dayOfWeek": d, "startTime": "09:00", "endTime": "12:00"} for d in range(1, 6)]})
    svc = call("POST", f"/api/providers/{u['id']}/services", tok, {"name": "Spa", "durationMinutes": 60, "price": 15000}).json["id"]
    ct, _, _ = new_client("IT11 client")
    before = len(call("GET", f"/api/services/{svc}/slots?date={wd(2)}", ct).json)
    call("POST", f"/api/admin/businesses/{biz}/active", ADMIN, {"active": False})
    hidden = all(b["id"] != biz for b in call("GET", "/api/businesses", ct).json)
    after = call("GET", f"/api/services/{svc}/slots?date={wd(2)}", ct).json
    bk = call("POST", "/api/appointments", ct, {"serviceId": svc, "startAt": iso(wd(2), "09:00")})
    call("POST", f"/api/admin/businesses/{biz}/active", ADMIN, {"active": True})
    ok = hidden and before > 0 and after == [] and bk.status == 409
    return ok, f"hidden from /api/businesses={hidden}; slots {before} -> {len(after)}; booking {bk.short()}"
R.run("IT-11", "FR2.3", "Admin business toggle seen by the catalog and slot endpoints",
      "/api/businesses hides it. Slots for its services empty. Booking 409", it11)


def it12():
    frm, to = today() - dt.timedelta(days=7), today() + dt.timedelta(days=30)
    rep = call("GET", f"/api/reports/appointments?from={frm}&to={to}", ADMIN).json
    db = {r[0]: int(r[1]) for r in sql(f"SELECT status, count(*) FROM appointments WHERE start_at >= '{frm}' AND start_at < '{to + dt.timedelta(days=1)}' GROUP BY status")}
    t = rep["totals"]
    api = {"BOOKED": t["booked"], "COMPLETED": t["completed"], "CANCELLED": t["cancelled"], "NO_SHOW": t["noShow"]}
    ok = all(api[k] == db.get(k, 0) for k in api) and len(rep["rows"]) == sum(db.values())
    return ok, f"API {api} vs SQL {db}; rows {len(rep['rows'])} (CSV rows compared in UI-IT12)"
R.run("IT-12", "FR10.1, FR10.2", "/reports/appointments -> ReportRepository SQL (screen/CSV part in UI tests)",
      "Screen totals = SQL count per status = CSV rows", it12)

# ---------- step 3: controllers + ApiExceptionHandler + CurrentUserResolver
def it01():
    email = uniq("it01b")
    r = call("POST", "/api/register", body={"fullName": "IT01 Client", "email": email, "password": PW})
    stored = scalar(f"SELECT password_hash FROM users WHERE email='{email}'")
    role = scalar(f"SELECT role FROM users WHERE email='{email}'")
    lg = call("POST", "/api/login", body={"email": email, "password": PW})
    tok = lg.json.get("token") if isinstance(lg.json, dict) else None
    me = call("GET", "/api/me", tok)
    salted = ":" in stored and PW not in stored
    user_back = isinstance(r.json, dict) and r.json.get("email") == email and "passwordHash" not in r.json
    ok = r.status in (200, 201) and user_back and role == "CLIENT" and salted and lg.status == 200 and tok and me.status == 200 \
        and me.json.get("email") == email
    return ok, (f"POST /api/register -> {r.status}, user returned={user_back}, role={role}; stored salt:hash={salted}, "
                f"plain password stored={PW in stored}; POST /api/login -> {lg.status}, token issued={bool(tok)}; "
                f"Bearer /api/me -> {me.status} {me.json.get('email') == email and 'same user' or me.json}")


R.run("IT-01", "FR1.1", "Signup.jsx -> POST /api/register -> AuthService -> users, then POST /api/login (expected result corrected after DF-06)",
      "Register succeeds and returns the new Client user without the hash. Users row has a salt:hash value, never the plain password. "
      "Login with the same details issues a token that works as Bearer on /api/me", it01)


def it03():
    ct, cu, _ = new_client("IT03 Session")
    ok1 = call("GET", "/api/me", ct).status
    sql(f"UPDATE sessions SET expires_at = now() - interval '1 minute' WHERE token='{ct}' RETURNING 1")
    r = call("GET", "/api/me", ct)
    return ok1 == 200 and r.short() == "401 Please log in first.", f"before {ok1}; after expires_at set to the past: {r.short()} (frontend part in UI-IT03)"
R.run("IT-03", "FR1.3", "sessions table -> CurrentUserResolver: expired session",
      "Next call 401 (frontend clears token and shows login: UI-IT03)", it03)


def it04():
    dup = call("POST", "/api/register", body={"fullName": "Dup", "email": "client@readytime.com", "password": PW})
    ct, cu, _ = new_client("IT04 two active")
    call("POST", "/api/appointments", ct, {"serviceId": SVC, "startAt": iso(wd(20), "08:00")})
    call("POST", "/api/appointments", ct, {"serviceId": SVC, "startAt": iso(wd(20), "08:30")})
    third = call("POST", "/api/appointments", ct, {"serviceId": SVC, "startAt": iso(wd(20), "09:00")})
    shape = lambda r: r.json is not None and list(r.json.keys()) == ["error"] and r.headers.get("Content-Type", "").startswith("application/json")
    ok = dup.status == 409 and third.status == 409 and shape(dup) and shape(third)
    return ok, f"{dup.status} {dup.text} | {third.status} {third.text}"
R.run("IT-04", "FR1.1, FR6.4", "AppException -> ApiExceptionHandler -> JSON (screen part in UI-IT04)",
      "JSON {\"error\": \"...\"} with 409", it04)


def it05():
    ct, _, _ = new_client("IT05")
    a = call("POST", "/api/appointments", ct, raw="{serviceId: 1,")
    b = call("POST", f"/api/providers/{PA}/services", PROV_A, raw='{"name":"X service","durationMinutes":"abc","price":5}')
    c = call("POST", "/api/appointments", ct, raw="")
    d = call("POST", "/api/appointments", ct, raw='{"serviceId":1,"startAt":"tomorrow 9am"}')
    leaks = [r.text for r in (a, b, c, d) if any(w in r.text for w in ("Exception", "SQL", "at com.", "org.springframework"))]
    ok = all(r.status == 400 for r in (a, b, c, d)) and not leaks
    return ok, f"broken JSON: {a.short()} | duration \"abc\": {b.short()} | missing body: {c.short()} | bad date: {d.short()} | leaks: {leaks}"
R.run("IT-05", "all", "Controllers -> ApiExceptionHandler: malformed input",
      "400 with a readable message. No stack trace or SQL in the response", it05)


def it06():
    ct, _, _ = new_client("IT06")
    no = call("GET", "/api/admin/users")
    cl = call("GET", "/api/admin/users", ct)
    pr = call("GET", "/api/admin/users", PROV_A)
    ok = no.status == 401 and cl.status == 403 and pr.status == 403
    return ok, f"no token {no.status}, client {cl.status}, provider {pr.status} (page redirect in UI-FT14)"
R.run("IT-06", "FR1.5", "routes.jsx guard + Access on server: role checks", "401. 403. 403", it06)

# ---------- step 4: browser <-> API
def it14():
    ok_origin = "http://localhost:5500"
    bad_origin = "http://localhost:3000"
    pre = lambda o: call("OPTIONS", "/api/appointments", headers={"Origin": o, "Access-Control-Request-Method": "POST",
                                                                  "Access-Control-Request-Headers": "authorization,content-type"})
    a, b = pre(ok_origin), pre(bad_origin)
    a_h, b_h = a.headers.get("Access-Control-Allow-Origin"), b.headers.get("Access-Control-Allow-Origin")
    ok = a.status == 200 and a_h == ok_origin and b_h is None and b.status == 403
    return ok, f"preflight from :5500 -> {a.status}, Allow-Origin={a_h}; from :3000 -> {b.status}, Allow-Origin={b_h} (backend started with CORS_ORIGIN=http://localhost:5500)"
R.run("IT-14", "NFR security", "Browser -> API (CORS_ORIGIN)", "5500 allowed. Other origin blocked by the browser", it14)

R.save()
