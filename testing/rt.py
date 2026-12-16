"""Shared helpers for the ReadyTime API-level tests (functional, integration, system).

Every check is written as: expected result (copied from the testing plan, written before the run),
then the call, then record() which compares and stores PASS/FAIL with the actual result.
Results go to <evidence>/<suite>-results.json and a readable .txt log.
"""
import json, os, subprocess, sys, time, uuid, datetime as dt
from zoneinfo import ZoneInfo
import requests

API = os.environ.get("RT_API", "http://localhost:8080")
DB = os.environ.get("RT_DB", "readytime_test")
EVIDENCE = os.environ.get("RT_EVIDENCE", os.path.join(os.path.dirname(__file__), "..", "..", "final-project",
                                                      "final-report", "evidence"))
KIGALI = ZoneInfo("Africa/Kigali")
DEMO = {  # demo accounts published in the project README (local test database only)
    "admin": ("admin@readytime.com", "Admin@1234"),
    "provider": ("provider@readytime.com", "Provider@1234"),
    "client": ("client@readytime.com", "Client@1234"),
}
PW = "Passw0rd!23"   # password used for every account created by the tests


def _pgpass():
    cfg = os.path.join(os.path.dirname(__file__), "..", "backend", "config.properties")
    for line in open(cfg, encoding="utf-8"):
        if line.lower().startswith("db.password"):
            return line.split("=", 1)[1].strip()
    return ""


def sql(query):
    """Runs SQL on the test database and returns rows as lists of strings."""
    env = dict(os.environ, PGPASSWORD=_pgpass())
    out = subprocess.run(["psql", "-U", "postgres", "-h", "localhost", "-d", DB, "-tA", "-F", "|", "-c", query],
                         capture_output=True, text=True, env=env)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip())
    return [r.split("|") for r in out.stdout.strip().splitlines() if r]


def sql_raw(query):
    """Runs SQL and returns (returncode, stdout+stderr) without raising (used to test DB constraints)."""
    env = dict(os.environ, PGPASSWORD=_pgpass())
    out = subprocess.run(["psql", "-U", "postgres", "-h", "localhost", "-d", DB, "-tA", "-c", query],
                         capture_output=True, text=True, env=env)
    return out.returncode, (out.stdout + out.stderr).strip()


def scalar(query):
    rows = sql(query)
    return rows[0][0] if rows else None


class Resp:
    def __init__(self, r):
        self.status = r.status_code
        self.headers = r.headers
        self.text = r.text
        try:
            self.json = r.json()
        except ValueError:
            self.json = None

    @property
    def error(self):
        return self.json.get("error") if isinstance(self.json, dict) else None

    def short(self):
        body = self.error if self.error else (self.text[:160] if self.text else "")
        return f"{self.status} {body}".strip()


def call(method, path, token=None, body=None, raw=None, headers=None):
    h = dict(headers or {})
    if token:
        h["Authorization"] = "Bearer " + token
    kw = {"headers": h, "timeout": 30}
    if raw is not None:
        h["Content-Type"] = "application/json"
        kw["data"] = raw
    elif body is not None:
        kw["json"] = body
    return Resp(requests.request(method, API + path, **kw))


def login(email, password=PW):
    r = call("POST", "/api/login", body={"email": email, "password": password})
    if r.status != 200:
        raise RuntimeError(f"login {email} failed: {r.short()}")
    return r.json["token"], r.json["user"]


def uniq(prefix):
    return f"{prefix}.{uuid.uuid4().hex[:6]}@test.rw"


def new_client(name="Test Client"):
    email = uniq("client")
    r = call("POST", "/api/register", body={"fullName": name, "email": email, "password": PW})
    assert r.status == 200, r.short()
    tok, user = login(email)
    return tok, user, email


def check_same_database():
    """Returns None if the backend at API writes to database DB, else a message saying what is wrong.
    Tests that change data directly in SQL (e.g. expire a session) give false FAILs when the backend
    was started on another database (for example with run.ps1, which uses the normal 'readytime')."""
    try:
        email = uniq("dbcheck")
        r = requests.post(API + "/api/register", json={"fullName": "DB check", "email": email, "password": PW}, timeout=10)
    except requests.RequestException:
        return f"backend not reachable at {API} - start it with .\\scripts\\fresh_test_run.ps1"
    if r.status_code != 200:
        return f"could not register a check user on the backend (HTTP {r.status_code})"
    try:
        found = scalar(f"SELECT count(*) FROM users WHERE email='{email}'")
    except (RuntimeError, FileNotFoundError) as e:
        return f"cannot query database '{DB}' with psql: {e}"
    if found != "1":
        return (f"the backend is NOT using database '{DB}' (RT_DB). It was probably started with run.ps1 "
                f"(normal 'readytime' database). Close that backend window and run "
                f".\\scripts\\fresh_test_run.ps1, or set RT_DB to the backend's database.")
    return None


def now():
    return dt.datetime.now(KIGALI).replace(tzinfo=None, microsecond=0)


def today():
    return now().date()


def next_weekday(weekday, min_days=1):
    """Next date (at least min_days from today) whose isoweekday() == weekday (1 = Monday)."""
    d = today() + dt.timedelta(days=min_days)
    while d.isoweekday() != weekday:
        d += dt.timedelta(days=1)
    return d


def iso(d, hhmm):
    return f"{d.isoformat()}T{hhmm}"


class Recorder:
    def __init__(self, suite):
        # RT_PHASE=regression keeps the after-fix results in their own files (<suite>-regression-results.json)
        phase = os.environ.get("RT_PHASE")
        self.suite = f"{suite}-{phase}" if phase else suite
        self.rows = []
        os.makedirs(EVIDENCE, exist_ok=True)
        self.log = open(os.path.join(EVIDENCE, f"{self.suite}-log.txt"), "a", encoding="utf-8")
        self.say(f"=== {self.suite} run started {now()} (Kigali), API {API}, database {DB}")

    def say(self, text):
        print(text)
        self.log.write(text + "\n")
        self.log.flush()

    def record(self, test_id, req, scenario, expected, actual, ok, evidence=None, status=None):
        st = status or ("PASS" if ok else "FAIL")
        self.rows.append(dict(id=test_id, req=req, scenario=scenario, expected=expected, actual=actual,
                              status=st, evidence=evidence or f"{self.suite}-log.txt", time=str(now())))
        self.say(f"[{st}] {test_id} ({req}) {scenario}\n    expected: {expected}\n    actual:   {actual}")

    def run(self, test_id, req, scenario, expected, fn):
        """fn returns (ok, actual_text). Exceptions are recorded as FAIL with the exception text."""
        try:
            ok, actual = fn()
        except AssertionError as e:
            ok, actual = False, f"assertion: {e}"
        except Exception as e:  # noqa: BLE001
            ok, actual = False, f"{type(e).__name__}: {e}"
        self.record(test_id, req, scenario, expected, actual, ok)

    def save(self):
        path = os.path.join(EVIDENCE, f"{self.suite}-results.json")
        old = []
        if os.path.exists(path):
            old = json.load(open(path, encoding="utf-8"))
        json.dump(old + self.rows, open(path, "w", encoding="utf-8"), indent=1)
        p = sum(r["status"] == "PASS" for r in self.rows)
        f = sum(r["status"] == "FAIL" for r in self.rows)
        self.say(f"=== {self.suite}: {len(self.rows)} checks, {p} PASS, {f} FAIL")


def weekdays_ahead(n):
    """The date n working days (Mon-Fri) after today."""
    d = today()
    while n:
        d += dt.timedelta(days=1)
        n -= d.isoweekday() <= 5
    return d


def ensure_business_b():
    """Precondition shared by ST-05 and UI-FT50: Business B (Kigali Smile Dental Care) with a provider, hours Mon-Fri
    09-17, the 'Dental Check' service and at least one Booked visit. functional_tests.py normally creates it
    (FT-15, FT-17, FT-19); when another suite runs on its own fresh database it is created here the same way."""
    admin = login(*DEMO["admin"])[0]
    biz = scalar("SELECT id FROM businesses WHERE name='Kigali Smile Dental Care'")
    if biz is None:
        biz = call("POST", "/api/admin/businesses", admin, {"name": "Kigali Smile Dental Care", "address": "KN 5 Rd, Kiyovu"}).json["id"]
        email = uniq("providerb")
        call("POST", f"/api/admin/businesses/{biz}/providers", admin, {"fullName": "Dr. Diane Provider", "email": email, "password": PW})
        ptok, pu = login(email)
        call("PUT", f"/api/providers/{pu['id']}/hours", ptok,
             {"hours": [{"dayOfWeek": d, "startTime": "09:00", "endTime": "17:00"} for d in range(1, 6)]})
        call("POST", f"/api/providers/{pu['id']}/services", ptok, {"name": "Dental Check", "durationMinutes": 30, "price": 8000})
    biz = int(biz)
    call("POST", f"/api/admin/businesses/{biz}/active", admin, {"active": True})   # a stopped earlier run may have left it suspended
    booked = int(scalar(f"SELECT count(*) FROM appointments a JOIN users u ON u.id=a.provider_id WHERE u.business_id={biz} AND a.status='BOOKED'"))
    if booked == 0:
        svc = int(scalar(f"SELECT s.id FROM services s JOIN users u ON u.id=s.provider_id WHERE u.business_id={biz} AND s.active LIMIT 1"))
        call("POST", "/api/appointments", new_client("ST05 existing booking")[0], {"serviceId": svc, "startAt": iso(weekdays_ahead(12), "10:00")})
    return biz
