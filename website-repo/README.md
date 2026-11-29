# CH Trucking: website

Website for **CH Trucking**: the home page (session code + download), the live session dashboard, the
download page, and a secure **admin area** (`/admin`).
Run it with the included Node.js server (no packages needed: `node index.js`) on a Pterodactyl Node.js egg,
or host the files statically (the admin area needs the Node.js server).

| Page | File |
|---|---|
| Home: session code + download, live dashboard | `index.html` |
| Admin (needs the Node.js server) | `admin.html` → `/admin` |
| Download the Mac app | `download.html` |

**Version:** Web.1.3.06 · latest Mac app: vA1.6.18.7 (see `changelog.json`)

## Setup
Full step-by-step guide (Pterodactyl, other panels, GitHub Pages): **[SETUP.md](SETUP.md)**.
Header files are included: `nginx-headers.conf` (nginx / Pterodactyl egg) and `.htaccess` (Apache).

## Updating
This repo is generated from the main CH Trucking project by `macos/publish_website.py`, which **mirrors**
the whole site and removes old files. The app download is **not** in this repo: it's gated behind access codes
and published from the admin page (*Publish a release*). Every pull request replaces the site
in full. After merging:
- **Pterodactyl with Git:** restart the server (or run your egg's pull) so it fetches `main`.
- **Manual upload:** delete the old files in the web folder (keep your server config), then upload everything.

The Mac app's updater reads `https://fishing.certifiedhomies.org/downloads.json` and downloads updates with
its built-in update key (`UPDATE_KEY` in `.env` must match).

## Hosting (panel, GitHub Pages, Netlify…)
Upload or serve all files in this repo as-is. **HTTPS is required**, because browsers only allow the
end-to-end decryption to run on secure pages.

Recommended response headers (nginx):
```nginx
add_header Content-Security-Policy "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self' https://ntfy.sh; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" always;
add_header X-Content-Type-Options nosniff always;
add_header X-Frame-Options DENY always;
add_header Referrer-Policy no-referrer always;
add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;
add_header Strict-Transport-Security "max-age=31536000" always;
access_log off;   # don't keep visitor IP logs
```

## Server settings: `.env`
Copy `.env.example` to `.env` and edit: `PUBLIC_URL`, `TRUST_PROXY`, login lockout and session times, `RELAY_URL`.
It's git-ignored and never served.

## Settings: `config.js`
- `relay`: the server that carries encrypted session data (default `https://ntfy.sh`). If you self-host
  ntfy, also change `connect-src` in `index.html` and in your headers.
- `downloadUrl`: leave empty to serve `downloads/CH_Trucking_mac.zip` from this site, or set a GitHub Release link.
- `githubUrl`: shows a "View on GitHub" button on the download page (empty = hidden).


See [PRIVACY.md](PRIVACY.md), [SECURITY.md](SECURITY.md) and [CHANGELOG.md](CHANGELOG.md).
