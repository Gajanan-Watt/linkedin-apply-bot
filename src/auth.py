import time
from playwright.sync_api import Page


def ensure_logged_in(page: Page):
    print("[auth] Checking login status...")

    page.goto("https://www.linkedin.com/feed/", timeout=60000, wait_until="domcontentloaded")
    time.sleep(3)

    if "feed" in page.url:
        print("[auth] Already logged in.")
        return

    print("\n" + "=" * 55)
    print("[auth] Not logged in. Browser window is open.")
    print("       Log in using Google or email — whichever works.")
    print("       Take your time — no timeout here.")
    print("       Once you see your LinkedIn feed, press Enter.")
    print("=" * 55 + "\n")

    input("Press Enter once you are on your LinkedIn feed... ")

    # Don't navigate — OAuth may still be completing. Just wait and check.
    time.sleep(3)

    # If not on feed yet, wait up to 60s for it to land there
    for _ in range(20):
        if "feed" in page.url or "mynetwork" in page.url or "jobs" in page.url:
            break
        time.sleep(3)
    else:
        raise RuntimeError(f"[auth] Still not on feed after waiting. URL: {page.url}")

    print("[auth] Login confirmed. Session saved — won't need to log in again.")
