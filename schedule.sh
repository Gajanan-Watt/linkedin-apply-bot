#!/bin/bash
# Install or uninstall the 2-hour LaunchAgent.
# Usage: bash schedule.sh [install|uninstall|status|run-now]

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
PLIST_DST="$HOME/Library/LaunchAgents/com.linkedin.applybot.plist"
LABEL="com.linkedin.applybot"

case "${1:-install}" in

  install)
    mkdir -p "$PROJECT_DIR/logs"
    # Generate plist with paths resolved from PROJECT_DIR at install time
    cat > "$PLIST_DST" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$LABEL</string>

    <key>ProgramArguments</key>
    <array>
        <string>$PROJECT_DIR/venv/bin/python</string>
        <string>$PROJECT_DIR/runner.py</string>
    </array>

    <key>EnvironmentVariables</key>
    <dict>
        <key>RUN_MODE</key>
        <string>once</string>
        <key>PATH</key>
        <string>/usr/local/bin:/usr/bin:/bin:/opt/homebrew/bin</string>
    </dict>

    <key>WorkingDirectory</key>
    <string>$PROJECT_DIR</string>

    <!-- Run every 2 hours -->
    <key>StartInterval</key>
    <integer>7200</integer>

    <key>StandardOutPath</key>
    <string>$PROJECT_DIR/logs/launchagent.log</string>
    <key>StandardErrorPath</key>
    <string>$PROJECT_DIR/logs/launchagent.log</string>

    <key>RunAtLoad</key>
    <false/>
</dict>
</plist>
EOF
    launchctl load "$PLIST_DST"
    echo "Scheduled — bot will run every 2 hours automatically."
    echo "   Project → $PROJECT_DIR"
    echo "   Logs    → $PROJECT_DIR/logs/"
    ;;

  uninstall)
    launchctl unload "$PLIST_DST" 2>/dev/null
    rm -f "$PLIST_DST"
    echo "Unscheduled — LaunchAgent removed."
    ;;

  status)
    launchctl list | grep "$LABEL" && echo "Running" || echo "Not scheduled"
    ;;

  run-now)
    launchctl start "$LABEL"
    echo "Triggered one run now."
    ;;

  *)
    echo "Usage: bash schedule.sh [install|uninstall|status|run-now]"
    ;;
esac
