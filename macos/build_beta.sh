#!/bin/bash
# Builds CH Fishing Beta (vB): the native Swift app with the fishing engine inside.
#   dist-beta/CH Fishing Beta.app
#   dist-beta/CH_Fishing_Beta_mac.zip      update package (the Beta's updater + the website's Beta download)
#   dist-beta/CH_Fishing_Beta.dmg          disk image (macOS only)
# Needs a Mac with Xcode (GitHub's Mac runners have it).
set -euo pipefail
cd "$(dirname "$0")/.."

VER="$(tr -d '[:space:]' < swift/VERSION)"
python3 - "$VER" <<'PY'
import json, re, sys
v = sys.argv[1]
if not re.fullmatch(r"vB\d{1,3}\.\d{1,3}\.\d{2}(\.\d{1,2})?", v):
    sys.exit(f"swift/VERSION must look like vB1.0.00 (got {v})")
beta = json.load(open("web/changelog.json")).get("beta") or []
if not beta or beta[0]["version"] != v:
    sys.exit(f"Add a changelog entry for {v} at the top of \"beta\" in web/changelog.json first.")
print("Building CH Fishing Beta", v)
PY

OUT="dist-beta"
APP="$OUT/CH Fishing Beta.app/Contents"
rm -rf "$OUT" && mkdir -p "$APP/MacOS" "$APP/Resources/engine/web"

# the native app (universal: Apple silicon + Intel)
swift build -c release --package-path swift --arch arm64 --arch x86_64
BIN="$(swift build -c release --package-path swift --arch arm64 --arch x86_64 --show-bin-path)/CHFishing"
cp "$BIN" "$APP/MacOS/CHFishing"

# Info.plist with the version
NUM="${VER#vB}"
sed -e "s/__VERSION__/$VER/" -e "s/__SHORT__/B$NUM/" -e "s/__NUM__/$NUM/" swift/Info.plist > "$APP/Info.plist"
printf '%s\n' "$VER" > "$APP/Resources/VERSION"

# the fishing engine: the tested vA code + its launcher (same private Python environment and data as vA)
cp app/*.py app/requirements.txt app/requirements-ui.txt "$APP/Resources/engine/"
cp macos/engine_launcher.sh "$APP/Resources/engine/engine_launcher.sh"
chmod +x "$APP/Resources/engine/engine_launcher.sh"
find web -maxdepth 1 -type f -exec cp {} "$APP/Resources/engine/web/" \;
rm -f "$APP/Resources/engine/web/downloads.json"
[ -f macos/icon/AppIcon.icns ] || python3 macos/make_icon.py
cp macos/icon/AppIcon.icns "$APP/Resources/"
cp macos/icon/AppIcon.png "$APP/Resources/engine/"

# website address + update key: the engine uses the main site link (stats, memory); the app the Beta channel
SITE="${SITE_URL:-https://fishing.certifiedhomies.org}"
python3 - "$APP" "$SITE" <<'PY'
import json, os, sys
app, site = sys.argv[1], sys.argv[2].rstrip("/")
key = os.environ.get("UPDATE_KEY", "")
if not key and os.path.exists("macos/site.json"):
    key = json.load(open("macos/site.json")).get("update_key", "")
json.dump({"update_url": site + "/downloads.json", "update_key": key}, open(app + "/Resources/engine/site.json", "w"), indent=2)
json.dump({"update_url": site + "/downloads_beta.json", "update_key": key}, open(app + "/Resources/site.json", "w"), indent=2)
print("Update key:", "found" if key else "missing")
PY
if [ -f app/update_key.pub ]; then
  cp app/update_key.pub "$APP/Resources/"; cp app/update_key.pub "$APP/Resources/engine/"
fi

# ad-hoc signature (free): macOS keeps its permissions for the app more reliably
codesign --force --deep -s - "$OUT/CH Fishing Beta.app" && echo "Signed (ad-hoc)"

(cd "$OUT" && /usr/bin/ditto -c -k --keepParent "CH Fishing Beta.app" CH_Fishing_Beta_mac.zip)
if command -v hdiutil >/dev/null; then
  mkdir -p "$OUT/dmg" && cp -R "$OUT/CH Fishing Beta.app" "$OUT/dmg/" && ln -s /Applications "$OUT/dmg/Applications"
  hdiutil create -quiet -volname "CH Fishing Beta" -srcfolder "$OUT/dmg" -ov -format UDZO "$OUT/CH_Fishing_Beta.dmg"
  rm -rf "$OUT/dmg"
fi

# release notes + signature (if a signing key exists) for publishing
python3 - "$VER" <<'PY'
import base64, json, os, sys
v = sys.argv[1]
r = json.load(open("web/changelog.json"))["beta"][0]
notes = f"## {v} - {r['title']} (Beta)\n\n" + "\n".join("- " + c for c in r.get("changes", []))
notes += "\n\n**Install:** open `CH_Fishing_Beta.dmg` and drag CH Fishing Beta to Applications. It runs next to the stable app (not at the same time)."
open("dist-beta/RELEASE_NOTES.md", "w").write(notes)
if os.path.exists("macos/signing_key.pem"):
    from cryptography.hazmat.primitives import serialization
    key = serialization.load_pem_private_key(open("macos/signing_key.pem", "rb").read(), None)
    open("dist-beta/signature.txt", "w").write(base64.b64encode(key.sign(open("dist-beta/CH_Fishing_Beta_mac.zip", "rb").read())).decode())
PY
ls -la "$OUT"
