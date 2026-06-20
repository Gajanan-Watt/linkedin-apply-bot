#!/bin/bash
# Called automatically by runner.py when it hits an unknown crash.
# Invokes Claude Code CLI to read the log, diagnose, fix code, and rerun.

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_FILE="$PROJECT_DIR/logs/bot.log"

echo "[auto_fix] Unknown crash detected. Invoking Claude to diagnose and fix..."
echo "[auto_fix] Log: $LOG_FILE"

claude --allowedTools "Read,Edit,Write,Bash" \
  --output-format text \
  -p "You are maintaining a LinkedIn job application bot at $PROJECT_DIR.

The bot just crashed. Read the last 100 lines of $LOG_FILE to find the root cause.

Then:
1. Fix the bug in the source code (files are in $PROJECT_DIR/src/)
2. Run: cd $PROJECT_DIR && pkill -f 'chrome-mac/Chromium' 2>/dev/null; sleep 2 && RUN_MODE=once python runner.py

If the crash is a transient network/modal issue (not a code bug), just rerun without changes.
Be concise — fix and run, don't explain."

EXIT=$?
echo "[auto_fix] Claude exited with code $EXIT"
exit $EXIT
