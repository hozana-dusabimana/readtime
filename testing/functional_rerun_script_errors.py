"""Re-execution of FT-05 and FT-36 after correcting two errors in the TEST SCRIPT (not in ReadyTime):
FT-05 sent a generated email instead of "" ; FT-36 read the hours response with the wrong JSON shape."""
import sys, os, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
from rt import *
R = Recorder("functional")
R.say("re-execution of FT-05 and FT-36 after test-script corrections")
ADMIN, _ = login(*DEMO["admin"])

def ft05():
    out = {}
    for e in ("clientreadytime.com", "client@readytimecom", "cli ent@readytime.com", ""):
        out[e or "<empty>"] = call("POST", "/api/register", body={"fullName": "Email Test", "email": e, "password": PW}).short()
    return all(v == "400 Please enter a valid email address." for v in out.values()), str(out)
R.run("FT-05", "FR1.1", "Emails: no @, no dot after @, space inside, empty (re-run, script corrected)",
      "Each refused with the email message", ft05)

def ft36():
    email = uniq("providerd")
    biz = call("GET", "/api/businesses", ADMIN).json[-1]["id"]
    call("POST", f"/api/admin/businesses/{biz}/providers", ADMIN, {"fullName": "Dr. Dan Provider", "email": email, "password": PW})
    tok, u = login(email)
    H = lambda *p: {"hours": [{"dayOfWeek": d, "startTime": a, "endTime": b} for d, a, b in p]}
    call("PUT", f"/api/providers/{u['id']}/hours", tok, H((5, "08:00", "12:00"), (5, "13:00", "17:00")))
    svc = call("POST", f"/api/providers/{u['id']}/services", tok, {"name": "Consult D", "durationMinutes": 30, "price": 5000}).json["id"]
    ctok, _, _ = new_client("Client Ft36 rerun")
    fri = next_weekday(5)
    a = call("POST", "/api/appointments", ctok, {"serviceId": svc, "startAt": iso(fri, "15:00")}).json
    r = call("PUT", f"/api/providers/{u['id']}/hours", tok, H((5, "08:00", "12:00")))
    outside = [x["id"] for x in r.json["outsideNewHours"]]
    kept = scalar(f"SELECT status FROM appointments WHERE id={a['id']}")
    return r.status == 200 and a["id"] in outside and kept == "BOOKED", f"save {r.status}, listed outside={outside}, booking {a['id']} status {kept}"
R.run("FT-36", "FR5.3", "A booking exists Friday 15:00. Save Friday hours as 08:00 to 12:00 (re-run, script corrected)",
      "Hours saved, booking kept and listed as outside the new hours", ft36)
R.save()
