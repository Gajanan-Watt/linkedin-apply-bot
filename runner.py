"""
Self-healing bot runner.

Usage:
    python runner.py          # full scheduled mode (every 2 hrs)
    RUN_MODE=once python runner.py   # run once across all jobs

What it does:
  - Runs main.py as a subprocess
  - Detects known crash patterns and auto-fixes them
  - Retries up to MAX_RETRIES times per run
  - Writes everything to logs/bot.log so issues are diagnosable
"""

import os
import re
import sys
import time
import subprocess
import signal
from datetime import datetime

MAX_RETRIES   = 4
LOG_DIR       = os.path.join(os.path.dirname(__file__), "logs")
LOG_FILE      = os.path.join(LOG_DIR, "bot.log")
VENV_PYTHON   = os.path.join(os.path.dirname(__file__), "venv", "bin", "python")
PYTHON        = VENV_PYTHON if os.path.exists(VENV_PYTHON) else sys.executable


# ── known error patterns and their auto-fixes ────────────────────────────────

def fix_stale_browser(output: str) -> bool:
    """Kill any Chromium process holding the profile lock, then wait."""
    print("[runner] Killing stale Chromium process...")
    os.system("pkill -f 'chrome-mac/Chromium' 2>/dev/null")
    time.sleep(3)
    # Also remove the SingletonLock file if present
    lock = os.path.join(os.path.dirname(__file__), "browser_profile", "SingletonLock")
    if os.path.exists(lock):
        os.remove(lock)
        print("[runner] Removed SingletonLock.")
    return True


def fix_modal_not_opening(output: str) -> bool:
    """Modal didn't open — wait longer before retry (LinkedIn may have rate-limited)."""
    print("[runner] Modal issue — waiting 30s before retry...")
    time.sleep(30)
    return True


def fix_network_error(output: str) -> bool:
    print("[runner] Network error — waiting 60s before retry...")
    time.sleep(60)
    return True


def fix_groq_error(output: str) -> bool:
    """Groq API error — add the missing question to pre_answered or skip."""
    # Extract which question failed from log
    match = re.search(r"\[form\] Field fill error \((.+?)\):", output)
    if match:
        q = match.group(1)
        print(f"[runner] Groq failed on question: '{q}'")
        print(f"[runner] Add it to config/profile.yaml pre_answered_questions to avoid Groq.")
    time.sleep(5)
    return True


# Priority order matters — first match wins
KNOWN_ERRORS = [
    (r"Opening in existing browser session|TargetClosedError|Target page.*has been closed|SingletonLock", fix_stale_browser),
    (r"modal did not open|Modal iframe did not load",                                                      fix_modal_not_opening),
    (r"net::ERR_|TimeoutError|Connection refused|ConnectionError",                                         fix_network_error),
    (r"Client\.__init__.*proxies|groq.*error|GROQ",                                                       fix_groq_error),
]


# ── logging ───────────────────────────────────────────────────────────────────

def log(msg: str):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line)
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")


def log_block(label: str, text: str):
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(LOG_FILE, "a") as f:
        f.write(f"\n{'='*60}\n{label}\n{'='*60}\n{text}\n")


# ── run one attempt ───────────────────────────────────────────────────────────

def run_once(env: dict) -> tuple[int, str]:
    """Run main.py, return (exit_code, combined_output)."""
    proc = subprocess.Popen(
        [PYTHON, "main.py"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        cwd=os.path.dirname(__file__),
    )

    lines = []
    try:
        for line in proc.stdout:
            print(line, end="")   # show live in terminal
            lines.append(line)
        proc.wait()
    except KeyboardInterrupt:
        proc.send_signal(signal.SIGINT)
        proc.wait()
        raise

    return proc.returncode, "".join(lines)


# ── diagnose unknown failure ──────────────────────────────────────────────────

def summarise_failure(output: str):
    """Log the failure tail, then hand off to Claude for autonomous fix."""
    tail = "\n".join(output.splitlines()[-60:])
    log("Unknown error — invoking Claude auto-fix.")
    log_block("FAILURE TAIL", tail)

    auto_fix = os.path.join(os.path.dirname(__file__), "auto_fix.sh")
    if os.path.exists(auto_fix):
        log("Running auto_fix.sh → Claude will diagnose, fix, and rerun.")
        os.execv("/bin/bash", ["/bin/bash", auto_fix])
        # os.execv replaces this process — nothing below runs
    else:
        print(f"\nUnknown error. Full log: {LOG_FILE}")


# ── main loop ─────────────────────────────────────────────────────────────────

def main():
    env = {**os.environ}

    # Pass through env vars set before calling runner.py
    for key in ("RUN_MODE", "JOB_URL"):
        if key in os.environ:
            env[key] = os.environ[key]

    log(f"Runner started. RUN_MODE={env.get('RUN_MODE','schedule')} JOB_URL={env.get('JOB_URL','')}")

    for attempt in range(1, MAX_RETRIES + 1):
        log(f"Attempt {attempt}/{MAX_RETRIES}")
        log_block(f"ATTEMPT {attempt} START", "")

        try:
            code, output = run_once(env)
        except KeyboardInterrupt:
            log("Interrupted by user.")
            sys.exit(0)

        log_block(f"ATTEMPT {attempt} OUTPUT", output)

        if code == 0:
            log("Bot finished successfully.")
            return

        # Daily limit hit — treat as clean exit, don't retry
        if "daily Easy Apply limit hit" in output or "daily_limit_reached" in output:
            log("LinkedIn daily Easy Apply limit reached — stopping gracefully.")
            return

        # Check applied count — partial success is still useful
        applied = len(re.findall(r"\[form\] Submitted:", output))
        failed  = len(re.findall(r"FAILED|failed", output))
        log(f"Exit code {code}. Applied this run: {applied}. Failures: {failed}.")

        if attempt == MAX_RETRIES:
            summarise_failure(output)
            sys.exit(1)

        # Match against known error patterns
        fixed = False
        for pattern, fix_fn in KNOWN_ERRORS:
            if re.search(pattern, output, re.IGNORECASE):
                log(f"Detected pattern: '{pattern}' — applying auto-fix.")
                fix_fn(output)
                fixed = True
                break

        if not fixed:
            summarise_failure(output)
            sys.exit(1)

        log(f"Retrying in 5s...")
        time.sleep(5)

    log("All retries exhausted.")
    sys.exit(1)


if __name__ == "__main__":
    main()
