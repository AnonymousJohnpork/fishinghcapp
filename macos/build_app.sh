#!/bin/bash
# Builds CH Fishing for distribution.
#   dist/CH Fishing.app         the app
#   dist/CH_Fishing_mac.zip    update package (used by the in-app updater)
#   dist/CH_Fishing.dmg        installer disk image, no unzipping needed (built on macOS only)
#   web/downloads/ + web/downloads.json   published for the website's Download page and the updater
set -euo pipefail
cd "$(dirname "$0")/.."

# version check: APP_VERSION must be the newest entry in web/changelog.json
python3 - <<'PY'
import json, re, sys
v = re.search(r'APP_VERSION = "([^"]+)"', open("app/hc_driver.py").read()).group(1)
latest = json.load(open("web/changelog.json"))["app"][0]["version"]
if v != latest:
    sys.exit(f"Version mismatch: APP_VERSION={v} but changelog latest={latest}. Add a changelog entry first.")
print("Building CH Fishing", v)
PY

APP="dist/CH Fishing.app/Contents"
rm -rf dist && mkdir -p "$APP/MacOS" "$APP/Resources/web"
cp app/*.py app/requirements.txt app/requirements-ui.txt "$APP/Resources/"
if [ -f app/update_key.pub ]; then cp app/update_key.pub "$APP/Resources/"; fi
# website address + update key the app uses. Automatic builds write it from the UPDATE_KEY secret.
if [ -n "${UPDATE_KEY:-}" ]; then
  python3 -c 'import json,os,sys; json.dump({"update_url": os.environ.get("UPDATE_URL","https://trucking.certifiedhomies.org/downloads.json"), "update_key": os.environ["UPDATE_KEY"]}, open(sys.argv[1],"w"), indent=2)' "$APP/Resources/site.json"
elif [ -f macos/site.json ]; then
  cp macos/site.json "$APP/Resources/site.json"
else
  cp macos/site.example.json "$APP/Resources/site.json"
fi
find web -maxdepth 1 -type f -exec cp {} "$APP/Resources/web/" \;   # site files only (no downloads/)
rm -f "$APP/Resources/web/downloads.json"
cp macos/Info.plist "$APP/Info.plist"
[ -f macos/icon/AppIcon.icns ] || python3 macos/make_icon.py
cp macos/icon/AppIcon.icns macos/icon/AppIcon.png "$APP/Resources/"
# version shown in Finder's Get Info
python3 - "$APP/Info.plist" <<'PY'
import re, sys
v = re.search(r'APP_VERSION = "vA([^"]+)"', open("app/hc_driver.py").read()).group(1)
p = sys.argv[1]; s = open(p).read()
s = re.sub(r"(<key>CFBundleVersion</key><string>)[^<]*", r"\g<1>" + v, s)
s = re.sub(r"(<key>CFBundleShortVersionString</key><string>)[^<]*", r"\g<1>A" + v, s)
open(p, "w").write(s)
PY
cp macos/launcher.sh "$APP/MacOS/CHTrucking"
chmod +x "$APP/MacOS/CHTrucking"
# ad-hoc signature (free, no Apple account): macOS remembers permissions for the app more reliably
if command -v codesign >/dev/null; then codesign --force --deep -s - "dist/CH Fishing.app" && echo "Signed (ad-hoc)"; fi
# The update zip keeps the app's old folder name inside ("CH Trucking.app") so apps installed before the
# rename can still update; the app renames itself to CH Fishing.app the first time it starts.
mkdir -p dist/zipstage && cp -R "dist/CH Fishing.app" "dist/zipstage/CH Trucking.app"
(cd dist/zipstage && zip -qry ../CH_Fishing_mac.zip "CH Trucking.app") && rm -rf dist/zipstage

# Installer disk image: open it, drag CH Fishing to Applications. Needs macOS (hdiutil).
if command -v hdiutil >/dev/null; then
  mkdir -p dist/dmg && cp -R "dist/CH Fishing.app" dist/dmg/ && ln -s /Applications dist/dmg/Applications
  hdiutil create -quiet -volname "CH Fishing" -srcfolder dist/dmg -ov -format UDZO dist/CH_Fishing.dmg
  rm -rf dist/dmg
else
  echo "(hdiutil not found: skipping the .dmg. Build on a Mac to make it.)"
fi
# Installer package: double-click, Continue, Install -> /Applications/CH Fishing.app. Needs macOS (pkgbuild).
if command -v pkgbuild >/dev/null; then
  V="$(python3 -c 'import re;print(re.search(r"APP_VERSION = \"vA([^\"]+)", open("app/hc_driver.py").read()).group(1))')"
  pkgbuild --quiet --component "dist/CH Fishing.app" --install-location /Applications \
           --identifier local.chtrucking --version "$V" dist/CH_Fishing_Installer.pkg
fi

# Publish to the website: web/downloads/ + web/downloads.json (+ signature if a signing key exists)
mkdir -p web/downloads
rm -f web/downloads/*
cp dist/CH_Fishing_mac.zip web/downloads/
if [ -f dist/CH_Fishing.dmg ]; then cp dist/CH_Fishing.dmg web/downloads/; fi
if [ -f dist/CH_Fishing_Installer.pkg ]; then cp dist/CH_Fishing_Installer.pkg web/downloads/; fi
python3 - <<'PY'
import base64, datetime, hashlib, json, os, re
v = re.search(r'APP_VERSION = "([^"]+)"', open("app/hc_driver.py").read()).group(1)
z, d = "web/downloads/CH_Fishing_mac.zip", "web/downloads/CH_Fishing.dmg"
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
page = d if os.path.exists(d) else z
info = {"version": v, "date": datetime.date.today().isoformat(),
        "file": page[4:], "size": os.path.getsize(page), "sha256": sha(page),
        "update_file": z[4:], "update_size": os.path.getsize(z), "update_sha256": sha(z)}
if os.path.exists("macos/signing_key.pem"):
    from cryptography.hazmat.primitives import serialization
    key = serialization.load_pem_private_key(open("macos/signing_key.pem", "rb").read(), None)
    info["signature"] = base64.b64encode(key.sign(open(z, "rb").read())).decode()
    print("Update signed")
json.dump(info, open("web/downloads.json", "w"), indent=2)
print("Download page file:", info["file"], " SHA-256", info["sha256"])
PY
python3 - <<'PY'
import json
r = json.load(open("web/changelog.json"))["app"][0]
notes = f"## {r['version']} - {r['title']}\n\n" + "\n".join("- " + c for c in r.get("changes", []))
notes += ("\n\n**Install:** open `CH_Fishing.dmg` and drag CH Fishing to Applications, or run "
          "`CH_Fishing_Installer.pkg`. To publish to your website, upload `CH_Fishing_mac.zip` in Admin -> Publish a release.")
open("dist/RELEASE_NOTES.md", "w").write(notes)
PY
echo "Done. Publish it: admin page -> Publish a release -> upload dist/CH_Fishing_mac.zip (and dist/CH_Fishing.dmg)."
