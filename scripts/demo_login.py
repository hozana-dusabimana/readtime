"""Demo: opens a visible browser, clicks "Log in" on the home page and types an email.
Needs the frontend running (npm run dev in frontend/, http://localhost:5500).
Run from the project root:  py scripts/demo_login.py            (uses hozan@gmail.com)
                            py scripts/demo_login.py other@mail.com
"""
import sys
from playwright.sync_api import sync_playwright

WEB = "http://localhost:5500"
EMAIL = sys.argv[1] if len(sys.argv) > 1 else "hozan@gmail.com"

with sync_playwright() as pw:
    # headless=False -> you can see the window; slow_mo=800 -> waits 0.8 s between actions so you can follow them
    browser = pw.chromium.launch(channel="chrome", headless=False, slow_mo=800)   # installed Google Chrome
    page = browser.new_page(viewport={"width": 1366, "height": 768})

    page.goto(WEB)                              # 1. open the home page
    page.click("#nav-login")                    # 2. click the "Log in" button in the top bar
    page.wait_for_url("**/login")               #    wait until the login page is open
    page.fill("#login-email", EMAIL)            # 3. type the email into the Email field

    print(f"Typed {EMAIL} into the Email field. Press Enter here to close the browser.")
    input()
    browser.close()
