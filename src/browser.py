from contextlib import contextmanager
from playwright.sync_api import sync_playwright, Page
from src.paths import BROWSER_PROFILE_DIR

_LAUNCH_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--disable-infobars",
    "--no-sandbox",
]
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


@contextmanager
def browser_page() -> Page:
    """
    Yields a single Playwright page backed by a persistent Chrome profile.
    Login state is preserved across runs — the profile directory is the session store.
    """
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=BROWSER_PROFILE_DIR,
            headless=False,
            args=_LAUNCH_ARGS,
            user_agent=_USER_AGENT,
            viewport={"width": 1280, "height": 800},
        )
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        context.set_default_timeout(120000)
        page = context.new_page()
        try:
            yield page
        finally:
            context.close()
