#!/bin/bash
# CH Trucking launcher.
#  - Picks a Python whose Tk is 8.6+ (macOS's built-in Python has Tk 8.5, which shows a blank window).
#  - First launch: builds a private environment. Later launches: start immediately (no re-checking
#    imports, which used to add several seconds).
RES="$(cd "$(dirname "$0")/../Resources" && pwd)"
SUPPORT="$HOME/Library/Application Support/CH Trucking"
VENV="$SUPPORT/venv"
READY="$VENV/.hc-ready"
LOG="$HOME/Library/Logs/CH Trucking.log"
OLD_SUPPORT="$HOME/Library/Application Support/HC Driver"   # before the rename to CH Trucking
mkdir -p "$SUPPORT" "$(dirname "$LOG")"
if [ -d "$OLD_SUPPORT" ] && [ ! -f "$SUPPORT/config.json" ]; then
  for f in config.json routes.json stats.json trips.csv; do
    [ -f "$OLD_SUPPORT/$f" ] && cp -p "$OLD_SUPPORT/$f" "$SUPPORT/$f"
  done
fi
chmod 700 "$SUPPORT"
export HC_DATA_DIR="$SUPPORT"
exec >>"$LOG" 2>&1
echo "=== $(date) ==="

alert() { /usr/bin/osascript -e "display dialog \"$1\" with title \"CH Fishing\" buttons {\"OK\"} default button 1 with icon caution" >/dev/null; }
note()  { /usr/bin/osascript -e "display notification \"$1\" with title \"CH Fishing\""; }

# Renamed app: an older update installed us as "CH Trucking.app" - become "CH Fishing.app" and reopen.
BUNDLE="$(cd "$RES/../.." && pwd)"
if [[ "$BUNDLE" == */"CH Trucking.app" ]] && [[ "$BUNDLE" != *AppTranslocation* ]]; then
  NEWB="$(dirname "$BUNDLE")/CH Fishing.app"
  if [ ! -e "$NEWB" ] && mv "$BUNDLE" "$NEWB" 2>/dev/null; then
    # carry on as the renamed app in this same process ("open" would just find this one already running)
    exec "$NEWB/Contents/MacOS/CHTrucking"
  fi
fi

# Built-in installer: when opened from Downloads (or anywhere outside Applications), offer to install into
# Applications. Updates then replace that installed copy in place. Asked once; "Not now" is remembered.
BUNDLE="$(cd "$RES/../.." && pwd)"
case "$BUNDLE" in
  /Applications/*|"$HOME/Applications/"*) ;;
  *)
    # Opened straight from Downloads, macOS runs a hidden read-only copy ("AppTranslocation") that can never be
    # updated, so always offer to install in that case.
    if [ ! -f "$SUPPORT/.install-declined" ] || [[ "$BUNDLE" == *"/AppTranslocation/"* ]]; then
      ANSWER="$(/usr/bin/osascript -e 'button returned of (display dialog "Install CH Fishing in your Applications folder?\n\nIt will start from Launchpad and Spotlight, and in-app updates will keep it current." with title "CH Trucking" buttons {"Not now", "Install"} default button "Install" with icon note)' 2>/dev/null)"
      if [ "$ANSWER" = "Install" ]; then
        DEST="/Applications"
        [ -w "$DEST" ] || { DEST="$HOME/Applications"; mkdir -p "$DEST"; }
        rm -rf "$DEST/CH Fishing.app.new"
        if /usr/bin/ditto "$BUNDLE" "$DEST/CH Fishing.app.new"; then
          rm -rf "$DEST/CH Fishing.app" "$DEST/CH Trucking.app" && mv "$DEST/CH Fishing.app.new" "$DEST/CH Fishing.app"
          /usr/bin/xattr -dr com.apple.quarantine "$DEST/CH Fishing.app" 2>/dev/null
          note "Installed in $DEST. You can delete the downloaded copy."
          /usr/bin/open "$DEST/CH Fishing.app"
          exit 0
        else
          alert "Couldn't copy CH Fishing into $DEST. Drag it into Applications yourself, then open it from there."
        fi
      else
        touch "$SUPPORT/.install-declined"
      fi
    fi ;;
esac

STAMP="$(cat "$RES/requirements.txt" "$RES/requirements-ui.txt" 2>/dev/null | /sbin/md5 -q)"

if [ ! -x "$VENV/bin/python3" ] || [ "$(cat "$READY" 2>/dev/null)" != "$STAMP" ]; then
  PY=""
  CANDIDATES=(/Library/Frameworks/Python.framework/Versions/3.*/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 "$SUPPORT/python/bin/python3")
  # /usr/bin/python3 is only a stub that pops up "install developer tools" unless they're installed
  /usr/bin/xcode-select -p >/dev/null 2>&1 && CANDIDATES+=(/usr/bin/python3)
  for c in "${CANDIDATES[@]}"; do
    [ -x "$c" ] && "$c" -c "import tkinter, venv, sys; sys.exit(0 if tkinter.TkVersion >= 8.6 else 1)" 2>/dev/null && { PY="$c"; break; }
  done
  if [ -z "$PY" ]; then
    # No suitable Python: fetch a self-contained one (python-build-standalone, the builds uv uses) into our own
    # folder. No installer, no admin password. Only used if its SHA-256 matches what GitHub publishes for it.
    note "First launch: downloading Python (about a minute)…"
    TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
    case "$(uname -m)" in arm64) ARCH=aarch64 ;; *) ARCH=x86_64 ;; esac
    if /usr/bin/curl -fsSL --max-time 30 -H "Accept: application/vnd.github+json" \
         https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest -o "$TMP/release.json"; then
      PICK="$(/usr/bin/osascript -l JavaScript - "$TMP/release.json" "$ARCH" <<'JXA'
function run(argv) {
  ObjC.import("Foundation");
  const txt = $.NSString.alloc.initWithContentsOfFileEncodingError(argv[0], $.NSUTF8StringEncoding, null).js;
  const rel = JSON.parse(txt), arch = argv[1];
  const ok = n => new RegExp("^cpython-3\\.(12|13)\\.\\d+\\+\\d+-" + arch + "-apple-darwin-install_only\\.tar\\.gz$").test(n);
  const assets = (rel.assets || []).filter(a => ok(a.name)).sort((a, b) => (a.name.includes("3.12.") ? 0 : 1) - (b.name.includes("3.12.") ? 0 : 1));
  if (!assets.length) return "";
  const a = assets[0];
  const sums = (rel.assets || []).find(x => x.name === "SHA256SUMS");
  const single = (rel.assets || []).find(x => x.name === a.name + ".sha256");
  const digest = (a.digest || "").startsWith("sha256:") ? a.digest.slice(7) : "";
  return [a.browser_download_url, a.name, digest, sums ? sums.browser_download_url : "", single ? single.browser_download_url : ""].join("\t");
}
JXA
)"
      IFS=$'\t' read -r URL NAME SHA SUMS_URL ONE_URL <<<"$PICK"
      if [ -z "$SHA" ] && [ -n "$SUMS_URL" ]; then
        SHA="$(/usr/bin/curl -fsSL --max-time 30 "$SUMS_URL" | awk -v n="$NAME" '$2==n || $2=="*"n {print $1}')"
      fi
      if [ -z "$SHA" ] && [ -n "$ONE_URL" ]; then
        SHA="$(/usr/bin/curl -fsSL --max-time 30 "$ONE_URL" | awk '{print $1}')"
      fi
      case "$URL" in https://github.com/*) ;; *) URL="" ;; esac
      if [ -n "$URL" ] && [[ "$SHA" =~ ^[a-f0-9]{64}$ ]] && \
         /usr/bin/curl -fL --max-time 600 -o "$TMP/python.tar.gz" "$URL" && \
         [ "$(/usr/bin/shasum -a 256 "$TMP/python.tar.gz" | awk '{print $1}')" = "$SHA" ]; then
        rm -rf "$SUPPORT/python" && /usr/bin/tar -xzf "$TMP/python.tar.gz" -C "$SUPPORT" && \
        "$SUPPORT/python/bin/python3" -c "import tkinter, venv, sys; sys.exit(0 if tkinter.TkVersion >= 8.6 else 1)" 2>/dev/null && \
        PY="$SUPPORT/python/bin/python3"
        echo "Installed private Python: $NAME"
      else
        echo "Python download could not be verified (url=$URL sha=${SHA:-none})"
      fi
    fi
  fi
  if [ -z "$PY" ]; then
    alert "CH Fishing couldn't set up Python automatically (it needs internet the first time).\n\nInstall Python 3 from python.org (macOS installer), then open CH Trucking again."
    open "https://www.python.org/downloads/macos/"
    exit 1
  fi
  note "First launch: setting up (about a minute)…"
  rm -rf "$VENV"
  "$PY" -m venv "$VENV" && "$VENV/bin/python3" -m pip install --upgrade pip -q && \
  "$VENV/bin/python3" -m pip install -q --only-binary=:all: -r "$RES/requirements.txt"
  # New interface (Qt). Optional: if it can't install, the app still opens with the classic window.
  [ -f "$RES/requirements-ui.txt" ] && \
    "$VENV/bin/python3" -m pip install -q --only-binary=:all: -r "$RES/requirements-ui.txt" || true
  if ! "$VENV/bin/python3" -c "import tkinter, mss, numpy, PIL, Quartz, Vision, qrcode, cryptography" 2>/dev/null; then
    alert "Setup failed (it needs internet the first time).\n\nDetails are in ~/Library/Logs/CH Trucking.log"
    exit 1
  fi
  echo "$STAMP" > "$READY"
fi

"$VENV/bin/python3" -I "$RES/hc_driver.py" || alert "CH Fishing closed with an error.\n\nDetails are in ~/Library/Logs/CH Trucking.log"
