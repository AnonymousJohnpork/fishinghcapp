# CH Trucking

Auto-driving helper for trucking contracts in the Roblox game **Harrison County** (macOS), plus a
private live dashboard for your phone or computer.

> ⚠️ Automating gameplay may break the Harrison County server rules and Roblox's Terms of Use.
> You use this at your own risk. Your account could be banned.

## What's in this repo

```
app/      Mac app (Python): reads the screen, drives, logs trips, sends encrypted session data
web/          Website / phone web-app (static HTML + CSS + JS). Host it anywhere, separately from the app
server/       Node.js server for the website: secure admin area, announcements, maintenance, stats (no packages)
website-repo/ Extra files for the website repo: README, nginx/Apache header files, index.js entry
macos/    Script that packages app/ + web/ into "CH Trucking.app"
docs/     User guide
```

The **website is completely separate** from the app. It's plain static files with no server code
and no database. The app and the website never talk directly. The app publishes **encrypted**
snapshots to a relay (ntfy), and the website reads and decrypts them using the session code you type in.

```
 Mac app ──(AES-256-GCM encrypted)──▶ relay (ntfy.sh or your own) ──▶ website (decrypts with your code)
    └──── home Wi-Fi only: also serves web/ at http://<mac-ip>:8765 ────▶ phone on the same Wi-Fi
```

## Features

- Follows the in-game GPS route on the minimap, sticks to the real road, and keeps right
- Speed limits (reads SPEED LIMIT signs and the red speedometer), slows down for curves and warning signs
- Stops at stop signs, red lights (or set it to run reds) and flashing railroad crossings
- Steers around trees, backs up when stuck, and turns around / reverses (F = shift down, R = shift up)
- Trip mode: waits for the trailer to load, takes over, and logs the delivery and earnings when unloaded
- Fuel alerts, temporary session codes, live dashboard, push alerts (ntfy app)

## Build the Mac app

On a Mac:
```bash
./macos/build_app.sh          # -> dist/CH Trucking.app  and  dist/CH_Trucking_mac.zip
```
This makes `dist/CH_Trucking.dmg` (installer: open it and drag to Applications, no unzipping), the update
package `dist/CH_Trucking_mac.zip`, and publishes both to `web/downloads/` with `web/downloads.json`.
The first launch sets up a private Python environment (needs Python 3 from python.org and internet once).

### In-app updates
The app checks `update_url` (default: `downloads.json` in the `sAqua23/truckinghc` repo) at start and every
6 hours, shows an **Update available** banner, and on *Install update* downloads, verifies and swaps the app,
then restarts. For signed updates (recommended), run once on your Mac: `python3 macos/make_signing_key.py`.
This creates a secret `macos/signing_key.pem` (git-ignored; back it up) and `app/update_key.pub`. After
that, the app only installs updates signed with your key.
Allow **Screen Recording** and **Accessibility** when macOS asks. See [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

## Website setup

Step by step for GitHub Pages or your own panel: see **[docs/WEBSITE_SETUP.md](docs/WEBSITE_SETUP.md)**.

## Publishing the website
`python3 macos/publish_website.py ../truckinghc` mirrors `web/` (including `downloads/`) plus the website's
README, SETUP, header files and docs into a clone of the website repo, and **deletes stale files**, so every
update replaces the whole site. Then commit on a branch and open a pull request.

## Download page

The website has a **Download** page (`web/download.html`). Running `./macos/build_app.sh` also copies the
app to `web/downloads/CH_Trucking_mac.zip` and writes `web/downloads.json` with its version, size, date and
SHA-256 fingerprint. Upload the whole `web/` folder to your panel and the page updates by itself.
To host the zip on **GitHub Releases** instead, attach it to a release and set `downloadUrl` (and `githubUrl`)
in `web/config.js`. `web/downloads/` is git-ignored so the binary isn't committed.

## Host the website (your panel, GitHub Pages, Netlify…)

Upload the contents of `web/` to any static host. Requirements:
- **HTTPS is required.** Browsers only allow the decryption code to run on secure pages.
- No server-side code, PHP, or database is needed.

Recommended response headers to set on your panel (nginx example):
```nginx
add_header Content-Security-Policy "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self' https://ntfy.sh; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" always;
add_header X-Content-Type-Options nosniff always;
add_header X-Frame-Options DENY always;
add_header Referrer-Policy no-referrer always;
add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;
add_header Strict-Transport-Security "max-age=31536000" always;
access_log off;   # don't keep visitor IP logs
```

### Use your own relay (optional, most private)
By default, data goes through the free public relay **ntfy.sh**. It only ever sees encrypted data.
To run your own instead, install [ntfy](https://docs.ntfy.sh/install/) on your panel (Docker:
`binwiederhier/ntfy`), put it behind HTTPS, then change the address in three places:
1. `web/config.js` → `relay`
2. `web/index.html` → `connect-src` in the Content-Security-Policy (and in your panel headers)
3. the Mac app's `config.json` → `"relay"` (in `~/Library/Application Support/CH Trucking/`)

## Versions & changelog

| Part | Version | Where it's set |
|---|---|---|
| Mac app | **vA1.4.05** | `APP_VERSION` in `app/hc_driver.py` |
| Website | **Web.1.1.05** | `WEB_VERSION` in `web/app.js` |

The changelog lives in **`web/changelog.json`**. The website shows it in its *Changelog* panel. When a Mac app
connects, the website shows that app's version and an **Update available** badge if the changelog has a newer one.
To release a new app version: add an entry at the top of `"app"` in `web/changelog.json`, bump `APP_VERSION`,
then run `./macos/build_app.sh`. The build stops if the two don't match. Version format: `vA<major>.<minor>.<patch, 2 digits>`
for the app and `Web.<major>.<minor>.<patch, 2 digits>` for the website. See also [CHANGELOG.md](CHANGELOG.md).

## Privacy & security

See [PRIVACY.md](PRIVACY.md) and [SECURITY.md](SECURITY.md). In short: no accounts, no tracking,
no IP logging, no personal information sent, end-to-end encrypted session data, and expiring codes.

## Automatic builds (GitHub Actions)
Every push builds the Mac app on GitHub's Macs (`.github/workflows/build.yml`):
1. compiles the code and runs the driving simulation (`tests/drive_sim.py`)
2. opens the app's window off-screen and saves screenshots of every page (artifact **ui-screenshots**)
3. builds `CH_Trucking_mac.zip` (update package), `CH_Trucking.dmg` and `CH_Trucking_Installer.pkg`, ad-hoc signed

Download them from the run's **Artifacts**, or see the window screenshots on the `ci-preview` branch. A commit on main whose message contains `[release]` (or a tag like `vA1.3.02`) also creates a GitHub Release and publishes it to the website.
Repository secrets (Settings -> Secrets and variables -> Actions):
- **UPDATE_KEY**: same value as `UPDATE_KEY` in the website's `.env` (built apps can download updates)
- **DEPLOY_KEY**: same value as `DEPLOY_KEY` in the website's `.env` (optional). With it, pushing a tag like `vA1.3.00`
  publishes that version to the website automatically, and installed apps offer the update.
