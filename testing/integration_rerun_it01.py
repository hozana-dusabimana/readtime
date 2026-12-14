"""Re-execution of IT-01 with a corrected expected result (DF-06 closed as Rejected).

The first run expected "201 with token and user" from POST /api/register. That came from my testing plan,
not from the SRS. SRS FR1.1 only says the system "shall log the new user in once the account is created".
ReadyTime does this in two calls: /api/register returns 200 with the user, then Signup.jsx calls /api/login
with the same credentials. The corrected expected result checks that chain, the salted hash and the Bearer token.
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from rt import *  # noqa

R = Recorder("integration")
R.say(f"build under test: {os.popen('git -C .. rev-parse --short HEAD').read().strip()}")
R.say("re-execution of IT-01 with the expected result corrected to match SRS FR1.1 (DF-06 rejected)")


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


R.run("IT-01", "FR1.1", "Signup.jsx -> POST /api/register -> AuthService -> users, then POST /api/login (re-run, expected result corrected)",
      "Register succeeds and returns the new Client user without the hash. Users row has a salt:hash value, never the plain password. "
      "Login with the same details issues a token that works as Bearer on /api/me", it01)
R.save()
