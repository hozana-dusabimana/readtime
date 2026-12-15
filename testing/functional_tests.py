"""Functional / black-box tests FT-01 to FT-76 through the REST API (testing plan section 5.5).

UI-only parts of a test case (messages under a field, buttons shown or hidden, tabs, print, CSV
download) are checked in ui_tests.py with screenshots; this file checks the server behaviour.
Run:  python -I functional_tests.py
"""
import sys, os, threading, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
from rt import *  # noqa: F401,F403

R = Recorder("functional")
S = {}  # shared state between tests


# Revenue oracle. Before the DF-05 fix appointments had no price column, so only s.price exists.
PRICE_SQL = "coalesce(a.price, s.price)" if scalar(
    "SELECT count(*) FROM information_schema.columns WHERE table_name='appointments' AND column_name='price'") == "1" else "s.price"


def workday(n):
    """n-th working day (Mon-Fri) after today, n = 1 is the next one."""
    d = today()
    while n > 0:
        d += dt.timedelta(days=1)
        if d.isoweekday() <= 5:
            n -= 1
    return d


def ins_appt(client_id, provider_id, service_id, start, minutes, status="BOOKED"):
    """Test-data setup: puts an appointment at a chosen time straight into the test database
    (needed for past appointments and appointments inside the 2-hour window, risk R4)."""
    end = start + dt.timedelta(minutes=minutes)
    return int(scalar(f"INSERT INTO appointments (client_id, provider_id, service_id, start_at, end_at, status) "
                      f"VALUES ({client_id},{provider_id},{service_id},'{start}','{end}','{status}') RETURNING id"))


# ---------------------------------------------------------------- setup
ADMIN, ADMIN_U = login(*DEMO["admin"])
PROV_A, PROV_A_U = login(*DEMO["provider"])
CLIENT_A, CLIENT_A_U = login(*DEMO["client"])
SERVICE_30 = 1   # General Consultation, 30 min, 10 000 RWF (seed)
R.say(f"build under test: {os.popen('git -C .. rev-parse --short HEAD').read().strip()}")

# ================================================================ FR1
def ft01():
    email = uniq("ft01")
    r = call("POST", "/api/register", body={"fullName": "Aline Ft01", "email": email, "password": PW})
    tok, u = login(email)
    me = call("GET", "/api/me", tok)
    ok = r.status == 200 and u["role"] == "CLIENT" and me.status == 200
    return ok, f"register {r.status}, role {u['role']}, /api/me {me.status} (UI landing page in UI-FT01)"
R.run("FT-01", "FR1.1", "Visitor signs up as client with valid data",
      "Account created, logged in, Book Appointment opens", ft01)


def ft02():
    email = uniq("ft02")
    biz = "Ft02 Salon " + email[5:11]
    r = call("POST", "/api/register/provider", body={"fullName": "Eric Ft02", "email": email, "password": PW,
                                                     "businessName": biz, "businessAddress": "KN 3 Rd, Kigali"})
    tok, u = login(email)
    linked = scalar(f"SELECT b.name FROM users u JOIN businesses b ON b.id=u.business_id WHERE u.email='{email}'")
    return (r.status == 200 and u["role"] == "PROVIDER" and linked == biz,
            f"register/provider {r.status}, role {u['role']}, linked business '{linked}'")
R.run("FT-02", "FR1.1", "Visitor signs up as provider with valid business",
      "Business and provider created together, Today's Schedule opens", ft02)


def reg(name, pw=PW, email=None):
    return call("POST", "/api/register", body={"fullName": name, "email": uniq("bva") if email is None else email, "password": pw})


def ft03():
    res = {n: reg("x" * n).status for n in (1, 2, 100, 101)}
    return res == {1: 400, 2: 200, 100: 200, 101: 400}, f"name length -> status {res}"
R.run("FT-03", "FR1.1", "Full name of 1, 2, 100, 101 characters (server side; field messages in UI-FT03)",
      "2 and 100 move on. 1 and 101 refused with the reason", ft03)


def ft04():
    res = {n: reg("Pw Test", "p" * n).status for n in (7, 8, 64, 65)}
    return res == {7: 400, 8: 200, 64: 200, 65: 400}, f"password length -> status {res} (mismatch check in UI-FT04)"
R.run("FT-04", "FR1.1", "Password of 7, 8, 64, 65 characters",
      "8 and 64 accepted. Others show the reason and stay", ft04)


def ft05():
    out = {}
    for e in ("clientreadytime.com", "client@readytimecom", "cli ent@readytime.com", ""):
        r = reg("Email Test", email=e)
        out[e or "<empty>"] = r.short()
    ok = all(v == "400 Please enter a valid email address." for v in out.values())
    return ok, str(out)
R.run("FT-05", "FR1.1", "Emails: no @, no dot after @, space inside, empty",
      "Each refused with the email message", ft05)


def ft06():
    def provider(bn, addr):
        return call("POST", "/api/register/provider", body={"fullName": "Biz Test", "email": uniq("ft06"),
                    "password": PW, "businessName": bn, "businessAddress": addr}).status
    names = {n: provider("b" * n, "KG 7 Ave") for n in (1, 2, 100, 101)}
    addrs = {n: provider("Biz Name", "a" * n) for n in (1, 2, 200, 201)}
    ok = names == {1: 400, 2: 200, 100: 200, 101: 400} and addrs == {1: 400, 2: 200, 200: 200, 201: 400}
    return ok, f"business name {names}, address {addrs}"
R.run("FT-06", "FR1.1", "Business name 1/2/100/101 and address 1/2/200/201 characters",
      "Only the in-range values move on", ft06)


def ft07():
    before = scalar("SELECT count(*) FROM users")
    r = reg("Duplicate", email="client@readytime.com")
    r2 = reg("Duplicate", email="  CLIENT@ReadyTime.com ")
    after = scalar("SELECT count(*) FROM users")
    ok = r.short() == "409 An account with this email already exists." and r2.status == 409 and before == after
    return ok, f"{r.short()}; upper-case variant {r2.status}; users {before} -> {after}"
R.run("FT-07", "FR1.1", "Sign up with client@readytime.com (already used)",
      "\"An account with this email already exists.\", nothing saved (row count unchanged)", ft07)


def ft08():
    roles = {k: login(*DEMO[k])[1]["role"] for k in ("admin", "provider", "client")}
    return roles == {"admin": "SYSTEM_ADMIN", "provider": "PROVIDER", "client": "CLIENT"}, \
        f"roles {roles} (first page and menu per role in UI-FT08)"
R.run("FT-08", "FR1.2, FR1.5", "Log in as admin, provider, client", "Each lands on its own first page with its own menu", ft08)


def ft09():
    a = call("POST", "/api/login", body={"email": "client@readytime.com", "password": "Wrong@1234"})
    b = call("POST", "/api/login", body={"email": "nobody@readytime.com", "password": "Wrong@1234"})
    ok = a.short() == b.short() == "401 Wrong email or password."
    return ok, f"wrong password: {a.short()} | unknown email: {b.short()}"
R.run("FT-09", "FR1.2", "Right email + wrong password, unknown email",
      "Same text \"Wrong email or password.\" for both, no session", ft09)


def ft10():
    tok, u, email = new_client("Disabled Ft10")
    call("POST", f"/api/admin/users/{u['id']}/active", ADMIN, {"active": False})
    r = call("POST", "/api/login", body={"email": email, "password": PW})
    old = call("GET", "/api/me", tok)
    ok = r.status == 403 and "Contact the system admin" in (r.error or "") and old.status == 401
    return ok, f"login: {r.short()}; existing session: {old.short()}"
R.run("FT-10", "FR1.2", "Log in with a disabled account", "Told to contact the System Admin, no session", ft10)


def ft11():
    tok, u, _ = new_client("Logout Ft11")
    lo = call("POST", "/api/logout", tok)
    me = call("GET", "/api/me", tok)
    return lo.status == 200 and me.status == 401, f"logout {lo.status}; /api/me with old token: {me.short()} (Back button in UI-FT11)"
R.run("FT-11", "FR1.3", "Log out, then call /api/me with the old token", "API answers 401", ft11)


def ft12():
    tok, u, email = new_client("Profile Ft12")
    new_email = uniq("ft12new")
    a = call("PUT", "/api/me", tok, {"fullName": "Profile Renamed", "email": new_email})
    me = call("GET", "/api/me", tok).json
    b = call("PUT", "/api/me", tok, {"fullName": "Profile Renamed", "email": "provider@readytime.com"})
    ok = a.status == 200 and me["fullName"] == "Profile Renamed" and me["email"] == new_email and b.status == 409
    return ok, f"first save {a.status}, reloaded {me['fullName']}/{me['email']}; used email: {b.short()}"
R.run("FT-12", "FR1.4", "Change own name and email, then try an email used by another account",
      "First save kept and shown after reload. Second refused", ft12)


def ft13():
    tok, u, email = new_client("Password Ft13")
    wrong = call("PUT", "/api/me/password", tok, {"currentPassword": "Nope@12345", "newPassword": "NewPassw0rd!"})
    good = call("PUT", "/api/me/password", tok, {"currentPassword": PW, "newPassword": "NewPassw0rd!"})
    new_login = call("POST", "/api/login", body={"email": email, "password": "NewPassw0rd!"}).status
    old_login = call("POST", "/api/login", body={"email": email, "password": PW}).status
    ok = wrong.short() == "400 Your current password is wrong." and good.status == 200 and new_login == 200 and old_login == 401
    return ok, f"wrong current: {wrong.short()}; valid change {good.status}; new pw login {new_login}; old pw login {old_login} (mismatch in UI-FT13)"
R.run("FT-13", "FR1.4", "Change password with wrong current, then correctly",
      "\"Your current password is wrong.\". Valid change works, new password logs in, old one does not", ft13)


def ft14():
    r = call("GET", "/api/admin/users", CLIENT_A)
    return r.status == 403, f"client GET /api/admin/users: {r.short()} (page redirect in UI-FT14)"
R.run("FT-14", "FR1.5", "Client calls GET /api/admin/users", "API returns 403", ft14)

# ================================================================ FR2
def ft15():
    r = call("POST", "/api/admin/businesses", ADMIN, {"name": "Kigali Smile Dental", "address": "KN 5 Rd, Kigali"})
    S["biz_b"] = r.json["id"]
    listed = [b for b in call("GET", "/api/businesses", ADMIN).json if b["id"] == S["biz_b"]]
    return r.status == 200 and listed and listed[0]["active"], f"{r.status}, listed active={listed[0]['active'] if listed else None}"
R.run("FT-15", "FR2.1", "Admin adds business with valid name and address", "Business listed as Active", ft15)


def ft16():
    before = scalar("SELECT count(*) FROM businesses")
    out = [call("POST", "/api/admin/businesses", ADMIN, {"name": n, "address": a}).short()
           for n, a in (("b", "KG 7 Ave"), ("b" * 101, "KG 7 Ave"), ("Good Name", "a"), ("Good Name", "a" * 201))]
    after = scalar("SELECT count(*) FROM businesses")
    return all(o.startswith("400") for o in out) and before == after, f"{out}; businesses {before} -> {after}"
R.run("FT-16", "FR2.1", "Business name 1/101 and address 1/201 characters", "Reason shown, nothing saved", ft16)


def ft19():
    b = S["biz_b"]
    email = uniq("providerb")
    r = call("POST", f"/api/admin/businesses/{b}/providers", ADMIN, {"fullName": "Dr. Diane Provider", "email": email, "password": PW})
    S["prov_b_email"] = email
    S["prov_b"], S["prov_b_u"] = login(email)
    dup = call("POST", f"/api/admin/businesses/{b}/providers", ADMIN, {"fullName": "Dup", "email": email, "password": PW})
    none = call("POST", "/api/admin/businesses/9999/providers", ADMIN, {"fullName": "Ghost", "email": uniq("ghost"), "password": PW})
    ok = r.status == 200 and S["prov_b_u"]["businessId"] == b and dup.status == 409 and none.status == 404
    return ok, f"created {r.status} linked to {S['prov_b_u']['businessId']}; used email {dup.short()}; business 9999 {none.short()}"
R.run("FT-19", "FR2.4", "Add provider to Business B. Again with a used email. Via API with business id 9999",
      "Created and linked, email refused, 404 business not found", ft19)


def ft17():
    b = S["biz_b"]
    r = call("PUT", f"/api/admin/businesses/{b}", ADMIN, {"name": "Kigali Smile Dental Care", "address": "KN 5 Rd, Kiyovu"})
    seen = [x for x in call("GET", "/api/businesses", CLIENT_A).json if x["id"] == b]
    ok = r.status == 200 and seen and seen[0]["name"] == "Kigali Smile Dental Care" and seen[0]["address"] == "KN 5 Rd, Kiyovu"
    return ok, f"{r.status}; client sees {seen[0] if seen else None}"
R.run("FT-17", "FR2.2", "Edit name and address of Business B", "New values shown in the list and to clients", ft17)


# Provider B prepares hours (Mon-Fri 09:00-17:00) and a 30-min service so Business B can take bookings
call("PUT", f"/api/providers/{S['prov_b_u']['id']}/hours", S["prov_b"],
     {"hours": [{"dayOfWeek": d, "startTime": "09:00", "endTime": "17:00"} for d in range(1, 6)]})
S["svc_b"] = call("POST", f"/api/providers/{S['prov_b_u']['id']}/services", S["prov_b"],
                  {"name": "Dental Check", "durationMinutes": 30, "price": 8000}).json["id"]


def ft18():
    b, svc = S["biz_b"], S["svc_b"]
    ctok, cu, _ = new_client("Client Ft18")
    S["ft18_client"] = ctok
    day = workday(2)
    booked = call("POST", "/api/appointments", ctok, {"serviceId": svc, "startAt": iso(day, "09:00")})
    S["ft18_appt"] = booked.json["id"]
    call("POST", f"/api/admin/businesses/{b}/active", ADMIN, {"active": False})
    hidden = all(x["id"] != b for x in call("GET", "/api/businesses", ctok).json)
    other, _, _ = new_client("Client Ft18b")
    refused = call("POST", "/api/appointments", other, {"serviceId": svc, "startAt": iso(day, "10:00")})
    kept = [a for a in call("GET", "/api/appointments", ctok).json if a["id"] == S["ft18_appt"]]
    S["ft18_day"] = day
    # FT-74 runs here, while Business B is suspended
    S["ft74"] = call("POST", f"/api/appointments/{S['ft18_appt']}/reschedule", ctok, {"startAt": iso(day, "11:00")})
    call("POST", f"/api/admin/businesses/{b}/active", ADMIN, {"active": True})
    visible = any(x["id"] == b for x in call("GET", "/api/businesses", ctok).json)
    ok = booked.status == 200 and hidden and refused.status == 409 and kept and kept[0]["status"] == "BOOKED" and visible
    return ok, (f"booking before {booked.status}; hidden while suspended={hidden}; new booking {refused.short()}; "
                f"existing booking still listed={bool(kept)}; visible after activate={visible}")
R.run("FT-18", "FR2.3", "Suspend Business B (which has a booking), then activate",
      "Hidden from clients, booking refused, existing booking still listed. Visible again after activate", ft18)


def ft74():
    r = S["ft74"]
    return r.status == 409, f"reschedule while business suspended: {r.short()}"
R.run("FT-74", "FR2.3, FR7.2", "Error guessing (added): client reschedules a booking of a SUSPENDED business to another time",
      "Refused (409, provider not taking bookings): SRS 4.2.2(4) says clients cannot book its providers while suspended", ft74)


def ft20():
    api = {b["id"]: b["active"] for b in call("GET", "/api/businesses", ADMIN).json}
    db = {int(r[0]): r[1] == "t" for r in sql("SELECT id, active FROM businesses")}
    return api == db, f"API {len(api)} businesses, DB {len(db)}, same ids and status={api == db} (provider column in UI)"
R.run("FT-20", "FR2.5", "Open Businesses", "Every business with its providers and status, matching the database", ft20)

# ================================================================ FR3
def ft21():
    res = {}
    for role, biz in (("CLIENT", None), ("PROVIDER", S["biz_b"]), ("SYSTEM_ADMIN", None)):
        email = uniq("ft21" + role.lower()[:4])
        r = call("POST", "/api/admin/users", ADMIN, {"fullName": f"Ft21 {role}", "email": email, "password": PW,
                                                     "role": role, "businessId": biz})
        res[role] = (r.status, login(email)[1]["role"] if r.status == 200 else None)
    ok = all(v[0] == 200 and v[1] == k for k, v in res.items())
    return ok, str(res)
R.run("FT-21", "FR3.1", "Admin registers a client, a provider (with business) and an admin",
      "All three created and can log in to their own pages", ft21)


def ft22():
    a = call("POST", "/api/admin/users", ADMIN, {"fullName": "No Biz", "email": uniq("nobiz"), "password": PW, "role": "PROVIDER"})
    b = call("POST", "/api/admin/users", ADMIN, {"fullName": "Used", "email": "client@readytime.com", "password": PW, "role": "CLIENT"})
    c = call("POST", "/api/admin/users", ADMIN, {"fullName": "Short Pw", "email": uniq("shortpw"), "password": "1234567", "role": "CLIENT"})
    ok = a.status == 400 and b.status == 409 and c.status == 400
    return ok, f"no business: {a.short()} | used email: {b.short()} | 7-char password: {c.short()}"
R.run("FT-22", "FR3.1", "Register provider with no business, used email, 7-char password", "Each refused with a message", ft22)


def ft23():
    email = uniq("ft23")
    u = call("POST", "/api/admin/users", ADMIN, {"fullName": "Ft23 Provider", "email": email, "password": PW,
                                                 "role": "PROVIDER", "businessId": 1}).json
    new_email = uniq("ft23edit")
    e1 = call("PUT", f"/api/admin/users/{u['id']}", ADMIN, {"fullName": "Ft23 Edited", "email": new_email,
                                                           "businessId": S["biz_b"], "newPassword": ""})
    keep = call("POST", "/api/login", body={"email": new_email, "password": PW}).status
    e2 = call("PUT", f"/api/admin/users/{u['id']}", ADMIN, {"fullName": "Ft23 Edited", "email": new_email,
                                                           "businessId": S["biz_b"], "newPassword": "Changed@123"})
    new = call("POST", "/api/login", body={"email": new_email, "password": "Changed@123"}).status
    j = e1.json
    ok = (e1.status == 200 and j["fullName"] == "Ft23 Edited" and j["businessId"] == S["biz_b"] and j["role"] == "PROVIDER"
          and keep == 200 and e2.status == 200 and new == 200)
    return ok, f"edit {e1.status} -> {j['fullName']}, business {j['businessId']}, role {j['role']}; empty pw keeps old: login {keep}; new pw login {new}"
R.run("FT-23", "FR3.2", "Edit name, email, business. Leave password empty. Then set a new password",
      "Changes saved. Role not editable. Empty password keeps old one. New password works", ft23)


def ft24():
    users = call("GET", "/api/admin/users", ADMIN).json
    fields = all(all(k in u for k in ("role", "noShowCount", "active", "blocked")) for u in users)
    return fields and len(users) == int(scalar("SELECT count(*) FROM users")), \
        f"{len(users)} accounts with role/no-show/status fields={fields} (filter and live search in UI-FT24)"
R.run("FT-24", "FR3.3", "Account list data (filter by role and search are client-side, see UI-FT24)",
      "List shows role, business, no-show count, status", ft24)


def ft25():
    tok, u, email = new_client("Client D (disable)")
    d = call("POST", f"/api/admin/users/{u['id']}/active", ADMIN, {"active": False})
    l1 = call("POST", "/api/login", body={"email": email, "password": PW}).status
    e = call("POST", f"/api/admin/users/{u['id']}/active", ADMIN, {"active": True})
    l2 = call("POST", "/api/login", body={"email": email, "password": PW}).status
    return d.status == 200 and l1 == 403 and e.status == 200 and l2 == 200, f"disable {d.status}, login {l1}; enable {e.status}, login {l2}"
R.run("FT-25", "FR3.4", "Disable Client D, try to log in. Enable, log in", "Login refused while disabled, works after enable", ft25)


def ft26():
    r = call("POST", f"/api/admin/users/{ADMIN_U['id']}/active", ADMIN, {"active": False})
    still = call("GET", "/api/me", ADMIN).status
    return r.error == "You cannot disable your own account." and still == 200, f"{r.short()}; admin session still works: {still} (no button: UI-FT26)"
R.run("FT-26", "FR3.4", "Admin sends the disable-self request through the API",
      "API refuses with \"You cannot disable your own account.\"", ft26)

# ================================================================ FR4
PA = PROV_A_U["id"]


def ft27():
    r = call("POST", f"/api/providers/{PA}/services", PROV_A, {"name": "Dental Cleaning", "durationMinutes": 45, "price": 20000})
    S["svc45"] = r.json["id"]
    seen = [s for s in call("GET", f"/api/providers/{PA}/services", CLIENT_A).json if s["id"] == S["svc45"]]
    ok = r.status == 200 and r.json["active"] and seen and seen[0]["durationMinutes"] == 45
    return ok, f"{r.status}, active={r.json['active']}, visible to client={bool(seen)}"
R.run("FT-27", "FR4.1", "Provider creates \"Dental Cleaning\", 45 min, 20 000 RWF", "Listed as available, visible to clients", ft27)


def ft28():
    def svc(name="Boundary Svc", d=30, p=1000):
        return call("POST", f"/api/providers/{PA}/services", PROV_A, {"name": name, "durationMinutes": d, "price": p})
    out = {"name1": svc("a").status, "name101": svc("a" * 101).status, "d4": svc(d=4).status, "d5": svc(d=5).status,
           "d480": svc(d=480).status, "d481": svc(d=481).status, "p-1": svc(p=-1).status, "p0": svc(p=0).status}
    exp = {"name1": 400, "name101": 400, "d4": 400, "d5": 200, "d480": 200, "d481": 400, "p-1": 400, "p0": 200}
    # switch the boundary services off again so they do not disturb later booking tests
    for s in call("GET", f"/api/providers/{PA}/services", PROV_A).json:
        if s["name"] == "Boundary Svc":
            call("PUT", f"/api/services/{s['id']}", PROV_A, {"name": s["name"], "durationMinutes": s["durationMinutes"],
                                                            "price": s["price"], "active": False})
    return out == exp, f"{out}"
R.run("FT-28", "FR4.1", "Name 1/101 chars. Duration 4, 5, 480, 481. Price minus 1 and 0",
      "5, 480 and price 0 accepted. The rest show the reason and save nothing", ft28)


def ft75():
    r = call("POST", f"/api/providers/{PA}/services", PROV_A, {"name": "Luxury Package", "durationMinutes": 60, "price": 100000000})
    return r.status == 400, f"price 100 000 000 RWF: {r.short()}"
R.run("FT-75", "FR4.1", "Error guessing (added): price of 100 000 000 RWF (larger than the NUMERIC(10,2) column)",
      "Refused with a clear 400 validation message, not a server error", ft75)


def ft29():
    s = call("POST", f"/api/providers/{PA}/services", PROV_A, {"name": "Physio Session", "durationMinutes": 30, "price": 12000}).json
    S["physio"] = s["id"]
    ctok, cu, _ = new_client("Client Ft29")
    day = workday(3)
    a1 = call("POST", "/api/appointments", ctok, {"serviceId": s["id"], "startAt": iso(day, "08:00")}).json
    up = call("PUT", f"/api/services/{s['id']}", PROV_A, {"name": "Physio Session", "durationMinutes": 60, "price": 18000, "active": True})
    c2, _, _ = new_client("Client Ft29b")
    a2 = call("POST", "/api/appointments", c2, {"serviceId": s["id"], "startAt": iso(day, "10:00")}).json
    old_len = (dt.datetime.fromisoformat(a1["endAt"]) - dt.datetime.fromisoformat(a1["startAt"])).seconds // 60
    new_len = (dt.datetime.fromisoformat(a2["endAt"]) - dt.datetime.fromisoformat(a2["startAt"])).seconds // 60
    S["ft29_old_appt"], S["ft29_client"] = a1["id"], cu
    ok = up.status == 200 and up.json["price"] == 18000 and old_len == 30 and new_len == 60
    return ok, f"update {up.status} price {up.json['price']}; existing booking {old_len} min; new booking {new_len} min"
R.run("FT-29", "FR4.2", "Change a booked service from 30 to 60 min and its price",
      "New bookings use 60 min and new price. The existing booking keeps its old time", ft29)


def ft76():
    """A visit is completed at the OLD price (12 000), then the provider changes the price."""
    svc = call("POST", f"/api/providers/{PA}/services", PROV_A, {"name": "Massage 30", "durationMinutes": 30, "price": 12000}).json
    ctok, cu, _ = new_client("Client Ft76")
    # Updated after DF-05 was fixed: the visit is BOOKED THROUGH THE API (so the app stores what it stores at
    # booking time), then moved into the past with SQL so it can be completed (risk R4). The first version
    # inserted the row with SQL, which bypasses the booking code and so cannot show the fix.
    day = workday(6)
    free = call("GET", f"/api/services/{svc['id']}/slots?date={day}", ctok).json
    aid = call("POST", "/api/appointments", ctok, {"serviceId": svc["id"], "startAt": free[-1]}).json["id"]
    start = now().replace(second=0, microsecond=0) - dt.timedelta(days=1, hours=2)
    sql(f"UPDATE appointments SET start_at='{start}', end_at='{start + dt.timedelta(minutes=30)}' WHERE id={aid} RETURNING 1")
    call("POST", f"/api/appointments/{aid}/status", PROV_A, {"status": "COMPLETED"})
    call("PUT", f"/api/services/{svc['id']}", PROV_A, {"name": "Massage 30", "durationMinutes": 30, "price": 18000, "active": True})
    rep = call("GET", f"/api/reports/appointments?from={start.date()}&to={start.date()}", PROV_A).json
    row = [r for r in rep["rows"] if r["id"] == aid]
    price = row[0]["price"] if row else None
    free2 = call("GET", f"/api/services/{svc['id']}/slots?date={day}", ctok).json
    new_id = call("POST", "/api/appointments", ctok, {"serviceId": svc["id"], "startAt": free2[0]}).json["id"]
    rep2 = call("GET", f"/api/reports/appointments?from={day}&to={day}", PROV_A).json
    new_price = next((r["price"] for r in rep2["rows"] if r["id"] == new_id), None)
    return price == 12000 and new_price == 18000, \
        f"report price for the visit completed at 12 000 RWF is now {price} RWF; a booking made after the change shows {new_price} RWF"
R.run("FT-76", "FR4.2, FR10.1", "Error guessing (added): report revenue of a visit completed BEFORE a price change",
      "Revenue keeps the price of the visit (12 000); only new bookings use the new price (SRS 4.4.2(3))", ft76)


def ft30():
    s = S["physio"]
    off = call("PUT", f"/api/services/{s}", PROV_A, {"name": "Physio Session", "durationMinutes": 60, "price": 18000, "active": False})
    hidden = all(x["id"] != s for x in call("GET", f"/api/providers/{PA}/services", CLIENT_A).json)
    ctok, _, _ = new_client("Client Ft30")
    b = call("POST", "/api/appointments", ctok, {"serviceId": s, "startAt": iso(workday(4), "08:00")})
    on = call("PUT", f"/api/services/{s}", PROV_A, {"name": "Physio Session", "durationMinutes": 60, "price": 18000, "active": True})
    b2 = call("POST", "/api/appointments", ctok, {"serviceId": s, "startAt": iso(workday(4), "08:00")})
    ok = off.status == 200 and hidden and b.status == 404 and on.status == 200 and b2.status == 200
    return ok, f"off {off.status}, hidden={hidden}, API booking {b.short()}; on {on.status}, booking {b2.status}"
R.run("FT-30", "FR4.3", "Switch a service off, client looks for it, book it via API, switch on",
      "Hidden, API booking refused. Bookable again after switching on", ft30)


def ft31():
    before = scalar(f"SELECT name||price FROM services WHERE id={SERVICE_30}")
    r = call("PUT", f"/api/services/{SERVICE_30}", S["prov_b"], {"name": "Hacked", "durationMinutes": 5, "price": 1, "active": True})
    after = scalar(f"SELECT name||price FROM services WHERE id={SERVICE_30}")
    return r.status == 403 and before == after, f"{r.short()}; service unchanged={before == after}"
R.run("FT-31", "FR4.2", "Provider B sends PUT /api/services/{id of Provider A's service}", "403, service unchanged", ft31)


def ft32():
    mine = call("GET", f"/api/providers/{PA}/services", PROV_A).json
    db = int(scalar(f"SELECT count(*) FROM services WHERE provider_id={PA}"))
    own = all(s["providerId"] == PA for s in mine)
    has_inactive = any(not s["active"] for s in mine)
    return len(mine) == db and own and has_inactive, f"{len(mine)} of {db} own services incl. switched-off ones={has_inactive}"
R.run("FT-32", "FR4.4", "Open Services", "Own services only, with duration, price and status", ft32)

# ================================================================ FR5 (Provider C, created for hours tests)
pc_email = uniq("providerc")
call("POST", f"/api/admin/businesses/{S['biz_b']}/providers", ADMIN, {"fullName": "Dr. Claude Provider", "email": pc_email, "password": PW})
PROV_C, PROV_C_U = login(pc_email)
PC = PROV_C_U["id"]


def hours(*periods):
    return {"hours": [{"dayOfWeek": d, "startTime": s, "endTime": e} for d, s, e in periods]}


def ft33():
    r = call("PUT", f"/api/providers/{PC}/hours", PROV_C, hours((2, "08:00", "12:00"), (2, "13:00", "17:00")))
    got = call("GET", f"/api/providers/{PC}/hours", PROV_C).json
    mins = sum((dt.datetime.strptime(h["endTime"], "%H:%M") - dt.datetime.strptime(h["startTime"], "%H:%M")).seconds // 60 for h in got)
    return r.status == 200 and len(got) == 2 and mins == 480, f"save {r.status}; stored {got}; total {mins / 60} h (day/week display in UI-FT33)"
R.run("FT-33", "FR5.1, FR5.2", "Tuesday 08:00 to 12:00 and 13:00 to 17:00, save", "Saved, day shows 8 h, weekly total updated correctly", ft33)


def ft34():
    a = call("PUT", f"/api/providers/{PC}/hours", PROV_C, hours((2, "10:00", "10:00")))
    b = call("PUT", f"/api/providers/{PC}/hours", PROV_C, hours((2, "14:00", "13:00")))
    still = len(call("GET", f"/api/providers/{PC}/hours", PROV_C).json)
    return a.status == 400 and b.status == 400 and still == 2, f"{a.short()} | {b.short()} | stored periods still {still}"
R.run("FT-34", "FR5.1", "Period 10:00 to 10:00 and 14:00 to 13:00", "Reason shown, nothing saved (reload shows the old hours)", ft34)


def ft35():
    a = call("PUT", f"/api/providers/{PC}/hours", PROV_C, hours((3, "08:00", "12:00"), (3, "11:00", "14:00")))
    b = call("PUT", f"/api/providers/{PC}/hours", PROV_C, hours((3, "08:00", "12:00"), (3, "12:00", "13:00")))
    return a.status == 400 and b.status == 200, f"overlap: {a.short()} | touching: {b.status}"
R.run("FT-35", "FR5.1", "08:00-12:00 with 11:00-14:00 on one day. Then 08:00-12:00 with 12:00-13:00",
      "First refused (overlap), second accepted (touching)", ft35)


def ft36():
    call("PUT", f"/api/providers/{PC}/hours", PROV_C, hours((5, "08:00", "12:00"), (5, "13:00", "17:00")))
    svc = call("POST", f"/api/providers/{PC}/services", PROV_C, {"name": "Consult C", "durationMinutes": 30, "price": 5000}).json["id"]
    ctok, _, _ = new_client("Client Ft36")
    fri = next_weekday(5)
    a = call("POST", "/api/appointments", ctok, {"serviceId": svc, "startAt": iso(fri, "15:00")}).json
    r = call("PUT", f"/api/providers/{PC}/hours", PROV_C, hours((5, "08:00", "12:00")))
    outside = [x["id"] for x in r.json["outsideNewHours"]] if r.status == 200 else r.short()
    kept = scalar(f"SELECT status FROM appointments WHERE id={a['id']}")
    return r.status == 200 and a["id"] in outside and kept == "BOOKED", f"save {r.status}, listed outside={outside}, booking status {kept}"
R.run("FT-36", "FR5.3", "A booking exists Friday 15:00. Save Friday hours as 08:00 to 12:00",
      "Hours saved, booking kept and listed as outside the new hours", ft36)

# ================================================================ FR6
def ft38():
    biz = call("GET", "/api/businesses", CLIENT_A).json
    provs = call("GET", "/api/businesses/1/providers", CLIENT_A).json
    svcs = call("GET", f"/api/providers/{PA}/services", CLIENT_A).json
    ok = all(b["active"] for b in biz) and provs and all(s["active"] for s in svcs) and all("price" in s and "durationMinutes" in s for s in svcs)
    return ok, f"{len(biz)} active businesses, {len(provs)} provider(s) in clinic, {len(svcs)} active services with duration+price (7-day strip in UI-FT38)"
R.run("FT-38", "FR6.1, FR6.2", "Client chooses business, provider, service", "Only active services with duration and price", ft38)


def slots(svc, day, tok=None):
    return call("GET", f"/api/services/{svc}/slots?date={day}", tok or CLIENT_A).json


def ft39():
    day = workday(1)
    s = slots(SERVICE_30, day)
    in_break = [x for x in s if "T12:" in x]
    t = slots(SERVICE_30, today())
    past = [x for x in t if dt.datetime.fromisoformat(x) <= now()]
    return not in_break and not past and len(s) == 16, f"{day}: {len(s)} slots, in 12:00-13:00 break: {in_break}; today: {len(t)} slots, past ones: {past}"
R.run("FT-39", "FR6.2", "Choose a weekday, then today", "No 12:00 to 13:00 slots. Today shows only future times", ft39)


def ft40():
    # Corrected 2026-12-15: the first version always used the NEXT Monday. When the suite runs on a Tuesday,
    # FT-30 books 08:00-09:00 on that same Monday (workday(4)), so 08:00 and 08:45 were correctly hidden and
    # FT-40 failed on its own test data. FT-40 now uses the first Monday in the 30-day window with no bookings
    # for this provider, so the check is about slot stepping (A1, A2) only.
    mon = next_weekday(1)
    while scalar(f"SELECT count(*) FROM appointments WHERE provider_id={PA} AND status='BOOKED' AND start_at::date='{mon}'") != "0":
        mon += dt.timedelta(days=7)
    morning = [x[11:16] for x in slots(S["svc45"], mon) if x[11:16] < "12:00"]
    return morning == ["08:00", "08:45", "09:30", "10:15", "11:00"], f"{mon} morning: {morning}"
R.run("FT-40", "FR6.2", "45-min service, Monday 08:00 to 12:00 morning", "08:00, 08:45, 09:30, 10:15, 11:00 and no 11:45 (A1, A2)", ft40)


def ft41():
    day = workday(5)
    before = slots(SERVICE_30, day)
    a = call("POST", "/api/appointments", CLIENT_A, {"serviceId": SERVICE_30, "startAt": iso(day, "09:00")})
    S["clientA_appt"] = a.json["id"]
    cb, _, _ = new_client("Client B Ft41")
    after = slots(SERVICE_30, day, cb)
    return a.status == 200 and iso(day, "09:00") not in after and len(after) == len(before) - 1, \
        f"book {a.status}; 09:00 visible to Client B: {iso(day, '09:00') in after}; count {len(before)} -> {len(after)}"
R.run("FT-41", "FR6.2", "Client A books 09:00. Client B opens the same day", "09:00 no longer shown to Client B. Day count drops by one", ft41)


def ft42():
    d30, d31 = today() + dt.timedelta(days=30), today() + dt.timedelta(days=31)
    s30, s31 = slots(SERVICE_30, d30), slots(SERVICE_30, d31)
    ctok, _, _ = new_client("Client Ft42")
    r = call("POST", "/api/appointments", ctok, {"serviceId": SERVICE_30, "startAt": iso(d31, "09:00")})
    return len(s30) > 0 and s31 == [] and r.short() == "400 You can book at most 30 days ahead.", \
        f"today+30 ({d30}) {len(s30)} slots; today+31 ({d31}) {len(s31)} slots; POST +31: {r.short()}"
R.run("FT-42", "FR6.2", "Pick today + 30 and today + 31. POST a booking for today + 31",
      "+30 selectable, +31 not. API 400 \"at most 30 days ahead\"", ft42)


def ft44():
    ctok, cu, _ = new_client("Client Ft44")
    r = call("POST", "/api/appointments", ctok, {"serviceId": SERVICE_30, "startAt": iso(workday(5), "10:00")})
    mine = call("GET", "/api/appointments", ctok).json
    return r.status == 200 and r.json["status"] == "BOOKED" and any(a["id"] == r.json["id"] for a in mine), \
        f"{r.status} status {r.json.get('status')}; in My Appointments={any(a['id'] == r.json['id'] for a in mine)}"
R.run("FT-44", "FR6.4", "Confirm appointment", "Status Booked, My Appointments opens with it", ft44)


def ft45():
    ctok, cu, _ = new_client("Client B Ft45")
    t, d2 = workday(6), workday(7)
    s2 = call("POST", "/api/appointments", ctok, {"serviceId": SERVICE_30, "startAt": iso(t, "09:00")})
    s3 = call("POST", "/api/appointments", ctok, {"serviceId": SERVICE_30, "startAt": iso(t, "10:00")})
    active = sum(a["status"] == "BOOKED" for a in call("GET", "/api/appointments", ctok).json)
    s5 = call("POST", "/api/appointments", ctok, {"serviceId": SERVICE_30, "startAt": iso(d2, "09:00")})
    rows = int(scalar(f"SELECT count(*) FROM appointments WHERE client_id={cu['id']}"))
    c = call("POST", f"/api/appointments/{s3.json['id']}/cancel", ctok)
    s7 = call("POST", "/api/appointments", ctok, {"serviceId": SERVICE_30, "startAt": iso(d2, "09:00")})
    ok = (s2.status == s3.status == 200 and active == 2 and
          s5.short() == "409 You already have 2 active appointments. Cancel one or wait until it is over." and rows == 2
          and c.status == 200 and s7.status == 200)
    return ok, f"steps 2,3: {s2.status},{s3.status}; active {active}; step 5: {s5.short()}; rows {rows}; cancel {c.status}; step 7: {s7.status}"
R.run("FT-45", "FR6.4", "Third booking while 2 are active (full case in plan 5.4)", "Refused with the 2-active message, succeeds after a cancel", ft45)


def ft47():
    day = workday(8)
    c1, _, _ = new_client("Race 1")
    c2, _, _ = new_client("Race 2")
    res = []
    bar = threading.Barrier(2)

    def go(tok):
        bar.wait()
        res.append(call("POST", "/api/appointments", tok, {"serviceId": SERVICE_30, "startAt": iso(day, "11:00")}).short())
    th = [threading.Thread(target=go, args=(t,)) for t in (c1, c2)]
    [x.start() for x in th]
    [x.join() for x in th]
    rows = int(scalar(f"SELECT count(*) FROM appointments WHERE provider_id={PA} AND start_at='{day} 11:00' AND status='BOOKED'"))
    ok = sorted(r[:3] for r in res) == ["200", "409"] and rows == 1 and any("already booked" in r for r in res)
    return ok, f"{res}; booked rows for the slot: {rows}"
R.run("FT-47", "FR6.4", "Two clients, same slot, Confirm at the same time", "One Booked, the other \"This time slot is already booked.\"", ft47)


def ft48():
    ctok, cu, _ = new_client("Client Ft48")
    day = workday(9)
    a = call("POST", "/api/appointments", ctok, {"serviceId": SERVICE_30, "startAt": iso(day, "08:10")})
    b = call("POST", "/api/appointments", ctok, {"serviceId": SERVICE_30, "startAt": iso(day, "12:00")})
    res = []
    bar = threading.Barrier(2)

    def go():
        bar.wait()
        res.append(call("POST", "/api/appointments", ctok, {"serviceId": SERVICE_30, "startAt": iso(day, "14:00")}).status)
    th = [threading.Thread(target=go) for _ in range(2)]
    [x.start() for x in th]
    [x.join() for x in th]
    rows = int(scalar(f"SELECT count(*) FROM appointments WHERE client_id={cu['id']}"))
    msg = "400 This is not a valid slot in the provider's working hours."
    return a.short() == msg and b.short() == msg and rows == 1, f"08:10: {a.short()} | 12:00: {b.short()} | double submit {sorted(res)}, rows {rows}"
R.run("FT-48", "FR6.4", "POST booking at 08:10 (off grid) and 12:00 (break). Double-click Confirm",
      "Both 400 not a valid slot. Double-click creates only one appointment", ft48)

# ================================================================ FR7
def ft49():
    ctok, cu, _ = new_client("Client Ft49")
    day = workday(10)
    a = call("POST", "/api/appointments", ctok, {"serviceId": SERVICE_30, "startAt": iso(day, "15:00")}).json
    c = call("POST", f"/api/appointments/{a['id']}/cancel", ctok)
    free = iso(day, "15:00") in slots(SERVICE_30, day)
    return c.status == 200 and c.json["status"] == "CANCELLED" and free, f"cancel {c.status} -> {c.json['status']}; slot free again={free}"
R.run("FT-49", "FR7.1", "Client cancels an appointment 1 day ahead or more", "Status Cancelled, slot appears free again", ft49)


def ft50():
    ctok, cu, _ = new_client("Client Ft50")
    start = now().replace(second=0) + dt.timedelta(minutes=90)
    aid = ins_appt(cu["id"], PA, SERVICE_30, start, 30)
    S["ft50"] = (ctok, aid)
    r = call("POST", f"/api/appointments/{aid}/cancel", ctok)
    return r.short() == "409 Appointments can only be cancelled at least 2 hours before they start.", \
        f"appointment at {start} (about 90 min ahead): {r.short()} (disabled buttons in UI-FT50)"
R.run("FT-50", "FR7.1", "Client tries to cancel one starting in about 90 minutes (API)", "API refuses with the 2-hour message", ft50)


def ft51():
    ctok, cu, _ = new_client("Client Ft51")
    day = workday(11)
    a = call("POST", "/api/appointments", ctok, {"serviceId": SERVICE_30, "startAt": iso(day, "13:00")}).json
    r = call("POST", f"/api/appointments/{a['id']}/reschedule", ctok, {"startAt": iso(day, "14:30")})
    s = slots(SERVICE_30, day)
    ok = r.status == 200 and r.json["startAt"] == iso(day, "14:30") and r.json["status"] == "BOOKED" and iso(day, "13:00") in s
    return ok, f"{r.status} new start {r.json.get('startAt')} status {r.json.get('status')}; old 13:00 free={iso(day, '13:00') in s}"
R.run("FT-51", "FR7.2", "Client reschedules to another free slot of the same service", "Time moved, old slot free, still Booked", ft51)


def ft52():
    ctok, aid = S["ft50"]
    a = call("POST", f"/api/appointments/{aid}/reschedule", ctok, {"startAt": iso(workday(12), "09:00")})
    c2, cu2, _ = new_client("Client Ft52")
    day = workday(12)
    mine = call("POST", "/api/appointments", c2, {"serviceId": SERVICE_30, "startAt": iso(day, "10:00")}).json
    taken = call("POST", "/api/appointments", CLIENT_A, {"serviceId": SERVICE_30, "startAt": iso(day, "11:00")})
    S["clientA_appt2"] = taken.json.get("id")
    b = call("POST", f"/api/appointments/{mine['id']}/reschedule", c2, {"startAt": iso(day, "11:00")})
    ok = (a.short() == "409 Appointments can only be rescheduled at least 2 hours before they start."
          and b.short() == "409 This time slot is already booked.")
    return ok, f"within 2 h: {a.short()} | onto taken slot: {b.short()}"
R.run("FT-52", "FR7.2", "Reschedule within 2 hours. Reschedule onto a taken slot (API)",
      "Refused with the cutoff message, refused with already booked", ft52)


def ft53():
    ctok, cu, _ = new_client("Client Ft53")
    base = now().replace(second=0)
    a1 = ins_appt(cu["id"], PA, SERVICE_30, base + dt.timedelta(minutes=30), 30)
    a2 = ins_appt(cu["id"], PA, SERVICE_30, base + dt.timedelta(minutes=60), 30)
    c = call("POST", f"/api/appointments/{a1}/cancel", PROV_A)
    r = call("POST", f"/api/appointments/{a2}/reschedule", PROV_A, {"startAt": iso(workday(13), "16:00")})
    return c.status == 200 and r.status == 200, f"provider cancel at ~30 min: {c.short()[:40]} | reschedule at ~60 min: {r.short()[:40]}"
R.run("FT-53", "FR7.1, FR7.2", "Provider cancels and reschedules appointments starting within 2 hours", "Both allowed", ft53)


def ft54():
    ctok, cu, _ = new_client("Client Ft54")
    a = call("POST", "/api/appointments", ctok, {"serviceId": SERVICE_30, "startAt": iso(workday(13), "08:00")}).json
    call("POST", f"/api/appointments/{a['id']}/cancel", ctok)
    again = call("POST", f"/api/appointments/{a['id']}/cancel", ctok)
    other, _, _ = new_client("Client B Ft54")
    steal = call("POST", f"/api/appointments/{S['clientA_appt']}/cancel", other)
    ok = again.status == 409 and again.error.startswith("Only BOOKED appointments can be changed") and steal.status == 403
    return ok, f"cancel twice: {again.short()} | other client's id: {steal.short()}"
R.run("FT-54", "FR7.1, FR7.2", "Cancel an already Cancelled one. Client B cancels Client A's appointment by id",
      "\"Only BOOKED appointments can be changed...\", 403 not allowed", ft54)

# ================================================================ FR8
def ft55():
    ctok, cu, _ = new_client("Client Ft55")
    start = now().replace(second=0) - dt.timedelta(hours=3)
    aid = ins_appt(cu["id"], PA, SERVICE_30, start, 30)
    r = call("POST", f"/api/appointments/{aid}/status", PROV_A, {"status": "COMPLETED"})
    rep = call("GET", f"/api/reports/appointments?from={start.date()}&to={start.date()}", PROV_A).json
    counted = any(x["id"] == aid and x["status"] == "COMPLETED" for x in rep["rows"])
    return r.status == 200 and r.json["status"] == "COMPLETED" and counted, f"{r.status} -> {r.json.get('status')}; in report as completed={counted}"
R.run("FT-55", "FR8.1", "Mark completed after start", "Status Completed, revenue counts it", ft55)


def ft56():
    ctok, cu, _ = new_client("Client Ft56")
    a = call("POST", "/api/appointments", ctok, {"serviceId": SERVICE_30, "startAt": iso(workday(14), "09:00")}).json
    c = call("POST", f"/api/appointments/{a['id']}/status", PROV_A, {"status": "COMPLETED"})
    n = call("POST", f"/api/appointments/{a['id']}/status", PROV_A, {"status": "NO_SHOW"})
    msg = "409 You can only mark an appointment after its start time."
    return c.short() == msg and n.short() == msg, f"completed: {c.short()} | no-show: {n.short()}"
R.run("FT-56", "FR8.1", "Mark completed or no-show before start", "\"You can only mark an appointment after its start time.\"", ft56)


def ft57():
    dtok, du, demail = new_client("Client D")
    S["client_d"] = (dtok, du, demail)
    future = call("POST", "/api/appointments", dtok, {"serviceId": SERVICE_30, "startAt": iso(workday(15), "09:00")}).json
    base = now().replace(second=0) - dt.timedelta(days=2)
    past = [ins_appt(du["id"], PA, SERVICE_30, base + dt.timedelta(hours=i), 30) for i in range(3)]
    seen = []
    for aid in past:
        call("POST", f"/api/appointments/{aid}/status", PROV_A, {"status": "NO_SHOW"})
        u = [x for x in call("GET", "/api/admin/users", ADMIN).json if x["id"] == du["id"]][0]
        seen.append((u["noShowCount"], u["blocked"]))
    kept = scalar(f"SELECT status FROM appointments WHERE id={future['id']}")
    ok = seen == [(1, False), (2, False), (3, True)] and kept == "BOOKED"
    return ok, f"(count, blocked) after each no-show: {seen}; future booking {kept}"
R.run("FT-57", "FR8.1", "Client D gets no-show 1, 2, 3 (Client D has one future booking)",
      "Count 1 and 2 flagged, not blocked. At 3 blocked. Future booking kept", ft57)


def ft46():
    dtok = S["client_d"][0]
    r = call("POST", "/api/appointments", dtok, {"serviceId": SERVICE_30, "startAt": iso(workday(16), "09:00")})
    return r.status == 403 and "blocked" in (r.error or ""), f"{r.short()}"
R.run("FT-46", "FR6.4, FR8.1", "Blocked client tries to book (run after FT-57 made Client D blocked)", "Refused with the blocked message", ft46)


def ft58():
    users = call("GET", "/api/admin/users", ADMIN).json
    flagged = [u for u in users if u["role"] == "CLIENT" and 0 < u["noShowCount"] < 3]
    blocked = [u for u in users if u["role"] == "CLIENT" and u["blocked"]]
    db_blocked = int(scalar("SELECT count(*) FROM users WHERE role='CLIENT' AND blocked"))
    return len(blocked) == db_blocked and len(blocked) >= 1, f"API: {len(flagged)} flagged, {len(blocked)} blocked; DB blocked {db_blocked} (filters/search in UI-FT58)"
R.run("FT-58", "FR8.2", "Moderation data: flagged / blocked clients with counts", "Each filter lists the right clients with count and status", ft58)


def ft59():
    dtok, du, _ = S["client_d"]
    r = call("POST", f"/api/admin/users/{du['id']}/unblock", ADMIN)
    u = [x for x in call("GET", "/api/admin/users", ADMIN).json if x["id"] == du["id"]][0]
    b = call("POST", "/api/appointments", dtok, {"serviceId": SERVICE_30, "startAt": iso(workday(16), "09:30")})
    ok = r.status == 200 and u["noShowCount"] == 0 and not u["blocked"] and b.status == 200
    return ok, f"unblock {r.status}; count {u['noShowCount']}, blocked {u['blocked']}; booking {b.status}"
R.run("FT-59", "FR8.3", "Unblock & reset Client D, then Client D books", "Count 0, not blocked, booking succeeds", ft59)

# ================================================================ FR9 / FR10
def ft62():
    users = call("GET", "/api/admin/users", ADMIN).json
    appts = call("GET", "/api/appointments", ADMIN).json
    api_counts = {r: sum(u["role"] == r for u in users) for r in ("CLIENT", "PROVIDER", "SYSTEM_ADMIN")}
    db_counts = {r[0]: int(r[1]) for r in sql("SELECT role, count(*) FROM users GROUP BY role")}
    api_st = {s: sum(a["status"] == s for a in appts) for s in ("BOOKED", "CANCELLED", "COMPLETED", "NO_SHOW")}
    db_st = {r[0]: int(r[1]) for r in sql("SELECT status, count(*) FROM appointments GROUP BY status")}
    ok = api_counts == db_counts and all(api_st[k] == db_st.get(k, 0) for k in api_st)
    S["overview_expected"] = dict(roles=db_counts, status=db_st)
    return ok, f"API roles {api_counts} vs SQL {db_counts}; API statuses {api_st} vs SQL {db_st} (on-screen totals in UI-FT62)"
R.run("FT-62", "FR9.3", "Admin opens Overview (data the page is built from)", "Totals equal SQL counts per role, appointments per status", ft62)


def ft63():
    frm, to = today() - dt.timedelta(days=29), today()
    rep = call("GET", f"/api/reports/appointments?from={frm}&to={to}", ADMIN).json
    db = {r[0]: int(r[1]) for r in sql(f"SELECT status, count(*) FROM appointments WHERE start_at >= '{frm}' AND start_at < '{to + dt.timedelta(days=1)}' GROUP BY status")}
    # oracle updated with the DF-05 fix: a completed visit is worth the price stored at booking (s.price for older rows)
    rev = float(scalar(f"SELECT coalesce(sum({PRICE_SQL}),0) FROM appointments a JOIN services s ON s.id=a.service_id WHERE a.status='COMPLETED' AND a.start_at >= '{frm}' AND a.start_at < '{to + dt.timedelta(days=1)}'"))
    t = rep["totals"]
    att = t["completed"] + t["noShow"]
    rate = round(t["noShow"] * 100 / att, 1) if att else 0
    ok = (t["booked"] == db.get("BOOKED", 0) and t["completed"] == db.get("COMPLETED", 0) and t["cancelled"] == db.get("CANCELLED", 0)
          and t["noShow"] == db.get("NO_SHOW", 0) and float(t["revenue"]) == rev and t["noShowRate"] == rate
          and len(rep["byProvider"]) >= 1 and len(rep["byService"]) >= 1 and len(rep["rows"]) == t["total"])
    return ok, f"totals {t}; SQL {db}, revenue {rev}; byProvider {len(rep['byProvider'])}, byService {len(rep['byService'])}, rows {len(rep['rows'])}"
R.run("FT-63", "FR10.1", "Admin report, Last 30 days",
      "Counts per status, no-show rate, revenue of completed only, per provider, per service, list", ft63)


def ft64():
    frm, to = today() - dt.timedelta(days=29), today() + dt.timedelta(days=30)
    rep = call("GET", f"/api/reports/appointments?from={frm}&to={to}", PROV_A).json
    others = [r for r in rep["rows"] if r["providerId"] != PA]
    return not others and rep["totals"]["total"] > 0, f"{rep['totals']['total']} rows, rows of other providers: {len(others)} (per-provider block hidden: UI-FT64)"
R.run("FT-64", "FR10.1", "Provider A report, same period", "Only Provider A's appointments", ft64)


def ft66():
    a = call("GET", "/api/reports/appointments?from=2026-12-10&to=2026-12-09", ADMIN)
    b = call("GET", "/api/reports/appointments?from=2026-01-01&to=2027-01-01", ADMIN)
    c = call("GET", "/api/reports/appointments?from=2026-01-01&to=2027-01-02", ADMIN)
    ok = a.status == 400 and b.status == 200 and c.short() == "400 A report can cover at most 366 days."
    return ok, f"end before start: {a.short()} | 366 days: {b.status} | 367 days: {c.short()}"
R.run("FT-66", "FR10.1", "End before start, 366 days inclusive, 367 days inclusive",
      "Reason shown, 366 accepted, 367 refused (A6)", ft66)


def ft69():
    r = call("GET", f"/api/reports/appointments?from={today()}&to={today()}", CLIENT_A)
    return r.status == 403, r.short()
R.run("FT-69", "FR10.1", "Client calls GET /api/reports/appointments", "403", ft69)

R.save()
