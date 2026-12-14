"""Second, independent reproduction of each suspected defect before it is logged (plan 9.1)."""
import sys, os, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
from rt import *
R = Recorder("defect-reproduction")
ADMIN, _ = login(*DEMO["admin"])
PROV_A, PA_U = login(*DEMO["provider"])
PA = PA_U["id"]

def wd(n):
    d = today()
    while n:
        d += dt.timedelta(days=1); n -= d.isoweekday() <= 5
    return d

def df03():
    biz = call("POST", "/api/admin/businesses", ADMIN, {"name": "Repro Salon", "address": "KK 15 Rd"}).json["id"]
    em = uniq("repro"); call("POST", f"/api/admin/businesses/{biz}/providers", ADMIN, {"fullName": "Repro Provider", "email": em, "password": PW})
    pt, pu = login(em)
    call("PUT", f"/api/providers/{pu['id']}/hours", pt, {"hours": [{"dayOfWeek": d, "startTime": "09:00", "endTime": "17:00"} for d in range(1, 6)]})
    svc = call("POST", f"/api/providers/{pu['id']}/services", pt, {"name": "Haircut", "durationMinutes": 30, "price": 5000}).json["id"]
    ct, _, _ = new_client("Repro Client")
    a = call("POST", "/api/appointments", ct, {"serviceId": svc, "startAt": iso(wd(3), "09:00")}).json
    call("POST", f"/api/admin/businesses/{biz}/active", ADMIN, {"active": False})
    newbook = call("POST", "/api/appointments", ct, {"serviceId": svc, "startAt": iso(wd(3), "10:00")})
    r = call("POST", f"/api/appointments/{a['id']}/reschedule", ct, {"startAt": iso(wd(4), "14:00")})
    after = sql(f"SELECT start_at, status FROM appointments WHERE id={a['id']}")[0]
    call("POST", f"/api/admin/businesses/{biz}/active", ADMIN, {"active": True})
    return r.status == 409, f"new booking while suspended: {newbook.short()} | reschedule while suspended: {r.status}, row now {after}"
R.run("DF-03 repro (FT-74)", "FR2.3", "reschedule with a suspended business", "409 refused", df03)

def df04():
    out = {p: call("POST", f"/api/providers/{PA}/services", PROV_A, {"name": "Repro Price", "durationMinutes": 30, "price": p}).short()
           for p in (99999999.99, 100000000, 1e12)}
    ok = all(v.startswith("400") for v in out.values())
    return ok, str(out)
R.run("DF-04 repro (FT-75)", "FR4.1", "prices 99 999 999.99 / 100 000 000 / 10^12", "largest storable accepted, bigger ones 400", df04)

def df05():
    svc = call("POST", f"/api/providers/{PA}/services", PROV_A, {"name": "Repro Massage", "durationMinutes": 30, "price": 10000}).json
    ct, cu, _ = new_client("Repro Ft76")
    start = now().replace(second=0) - dt.timedelta(days=3)
    aid = int(scalar(f"INSERT INTO appointments (client_id,provider_id,service_id,start_at,end_at) VALUES ({cu['id']},{PA},{svc['id']},'{start}','{start + dt.timedelta(minutes=30)}') RETURNING id"))
    call("POST", f"/api/appointments/{aid}/status", PROV_A, {"status": "COMPLETED"})
    r1 = call("GET", f"/api/reports/appointments?from={start.date()}&to={start.date()}", PROV_A).json
    call("PUT", f"/api/services/{svc['id']}", PROV_A, {"name": "Repro Massage", "durationMinutes": 30, "price": 1, "active": True})
    r2 = call("GET", f"/api/reports/appointments?from={start.date()}&to={start.date()}", PROV_A).json
    b, a = r1["totals"]["revenue"], r2["totals"]["revenue"]
    return a == b, f"revenue for {start.date()} before price change {b}, after changing the price to 1 RWF: {a}"
R.run("DF-05 repro (FT-76)", "FR10.1", "revenue of past completed visit after price change", "unchanged", df05)
R.save()
