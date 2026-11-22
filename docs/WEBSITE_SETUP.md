# Setting up the website

The website is plain files (HTML, CSS, JS, JSON). There's nothing to install and no database.
It only has to be served over **HTTPS**.

## Option A: GitHub Pages (free, easiest)
Your files are already in the `sAqua23/truckinghc` repository.
1. On GitHub, open the repo → **Settings** → **Pages**.
2. Under *Build and deployment*, set **Source: Deploy from a branch**, **Branch: `main`**, **Folder: `/ (root)`**, then **Save**.
3. Wait about a minute. Your site is at **https://saqua23.github.io/truckinghc/**
   - Dashboard: `https://saqua23.github.io/truckinghc/`
   - Download page: `https://saqua23.github.io/truckinghc/download.html`
4. Optional custom domain: in the same Pages screen enter it under *Custom domain*, add the DNS
   record GitHub shows you, and tick **Enforce HTTPS**.

GitHub Pages can't set custom response headers. The pages already include the important security
policy in their HTML, so that's fine.

## Option B: your own panel (Pterodactyl, cPanel, Plesk, a VPS…)
1. Create a website/static site on the panel with **HTTPS** (most panels offer free Let's Encrypt certificates; turn it on).
2. Upload **all files** from the `web/` folder (or the `truckinghc` repo) into the site's public folder
   (often `public_html`, `www` or `htdocs`), including the `downloads/` folder.
   - Or, if your panel supports Git: deploy from `https://github.com/sAqua23/truckinghc`, branch `main`.
3. Add these headers if your panel lets you (nginx example; Apache/cPanel users can use the `.htaccess` below):
   ```nginx
   add_header Content-Security-Policy "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self' https://ntfy.sh; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" always;
   add_header X-Content-Type-Options nosniff always;
   add_header X-Frame-Options DENY always;
   add_header Referrer-Policy no-referrer always;
   add_header Strict-Transport-Security "max-age=31536000" always;
   access_log off;
   ```
   Apache `.htaccess`:
   ```apache
   Header always set Content-Security-Policy "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self' https://ntfy.sh; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
   Header always set X-Content-Type-Options nosniff
   Header always set X-Frame-Options DENY
   Header always set Referrer-Policy no-referrer
   AddType application/manifest+json .webmanifest
   ```
4. Open `https://your-domain/` (dashboard) and `https://your-domain/download.html`.

## Option C: Pterodactyl, Node.js egg (recommended: includes the admin area)
The repo contains a small Node.js server (`server/server.js`, **no packages to install**) that serves the
website and adds the secure admin area, announcements, maintenance mode and anonymous stats.

1. **Create the server:** in the Pterodactyl admin panel, create a server with a **Node.js** egg (Node 18 or newer)
   and give it a port allocation.
2. **Get the files:**
   - *Egg with Git support* (most Node.js eggs have `GIT_ADDRESS` / `BRANCH` / `AUTO_UPDATE` startup variables):
     set Git repo `https://github.com/sAqua23/truckinghc`, branch `main`, **Auto Update on**. Every restart
     pulls the latest version.
   - *Otherwise:* upload all repo files with the File Manager or SFTP.
3. **Startup file:** set the egg's main file variable (often `JS_FILE` / `MAIN_FILE`) to **`index.js`**. No `npm install` is needed.
   The server uses the allocation port automatically (`SERVER_PORT`).
4. **Domain + HTTPS (required):** put **Cloudflare** in front (DNS `A` record → node IP, proxy on, SSL **Full**,
   Origin Rule → your allocation port) or a reverse proxy (Caddy: `your-domain { reverse_proxy 127.0.0.1:<port> }`).
   Then set `TRUST_PROXY=1` (see the `.env` step below) so login protection sees real visitors.
   **Cloudflare Tunnel (cloudflared):** in Cloudflare Zero Trust → Networks → Tunnels → your tunnel →
   *Public Hostname*, add your domain with service **HTTP** → `http://<node-ip or localhost>:<allocation port>`.
   HTTPS is handled by Cloudflare, so no ports need opening. Then in `.env` set `TRUST_PROXY=1` and
   `TRUSTED_PROXIES` to the address cloudflared connects from (the console prints it on the first visit). Make
   sure the allocation port isn't reachable from the internet directly (firewall it, or `HOST=127.0.0.1` when
   cloudflared runs on the same machine outside Docker).
4b. **Settings in `.env` (optional):** in the File Manager, copy **`.env.example`** to **`.env`** and edit it:
   ```
   PUBLIC_URL=https://your-domain.com
   TRUST_PROXY=1
   LOGIN_MAX_TRIES=5
   LOGIN_LOCK_MINUTES=15
   SESSION_IDLE_MINUTES=60
   ```
   `.env` is git-ignored (Auto Update never overwrites it), the server never serves it, and it's locked to
   owner-only permissions on start. Restart after editing. Real environment variables override `.env` values.
5. **Start the server.** The console prints:
   ```
   CH Trucking admin is not set up yet.
   Open https://<your-domain>/admin and enter this one-time setup code:
       ABCD-1234-EF56
   ```
   Open `https://your-domain/admin`, enter the code, choose a password (12+ characters) and add the key to an
   authenticator app (Google Authenticator, Authy, 1Password, Apple Passwords). Only someone with console
   access can do this.
6. **Point the Mac app at your server** (enables announcements, maintenance pause and stats in the app): edit
   `macos/site.json` → `"update_url": "https://your-domain/downloads.json"`, then rebuild the app.

### Access codes (download gate)
Downloads are **whitelisted**: only people with an access code issued by an admin can open the Download page
or get the app file.
- **Admin → Access codes → Generate code:** the server creates a random 12-character code (e.g. `K7P3-QX9M-RT2W`).
  Give it a label, plus an optional expiry in days and an optional use limit. It's shown once, and only its
  fingerprint is stored. Custom or guessable codes aren't possible.
- **Replace:** issues a new random code with the same label and settings, with the expiry restarting from today.
  The old code, and every download it unlocked, stops working at once. Use it if a code leaks.
- **Revoke / Delete:** switch a code off, or remove it.
- A visitor enters the code on the Download page, which unlocks downloads in that browser for 24 hours.
  10 wrong tries locks that visitor out for 15 minutes.

**Installed apps still update without a code:** they send the app's built-in **update key**. Put the same key
in the server's `.env`:
```
UPDATE_KEY=<the "update_key" value from the app's macos/site.json>
DEPLOY_KEY=<optional: long random value, same as the DEPLOY_KEY secret in the truckinghc-app GitHub repo>
```
The admin page shows whether the key comes from `.env`.

The app file is **not** stored in the public GitHub repo (it would bypass the gate). Publish releases with
*Publish a release* in the admin page.

### Admin area (`/admin`)
- **Stats:** active sessions, downloads, app starts, update checks, page views (counts only).
- **Announcement:** shown at the top of the website and in the Mac app.
- **Maintenance mode:** the website shows a maintenance page and the app stops offering updates. Admin keeps working.
- **Access codes:** generate random download codes (optional expiry and use limit), replace, revoke or delete them, and see how often each was used.
- **Publish a release:** upload `CH_Trucking_mac.zip` (+ `.dmg`) from `build_app.sh` with the version and notes. The
  server checks the version inside the zip, publishes it, and adds the changelog entry. Apps update within 6 hours.
- **Changelog editor** and **change password**.
Admin data (password hash, uploads, stats) is stored in `server/data/`. It's git-ignored, so pulls and pull
requests never touch it. **Back this folder up.** To reset the admin login, stop the server, delete
`server/data/admin.json`, and start it again for a new setup code.

### Security built in
- **Login:** password (scrypt hash) + authenticator code (each code can only be used once).
- **Lockout:** 15 minutes after 5 wrong tries.
- **Session:** a cookie scripts can't read (HttpOnly, Secure, SameSite=Strict); 1 h idle / 12 h maximum.
- **Request protection:** a cross-site request forgery check on every change, and a strict content security policy.
- **No outside packages:** nothing third-party to be compromised.

## Option D: Pterodactyl nginx egg (static only, no admin area)
1. Upload all repo files to the egg's web folder (often `webroot/`), including `downloads/`. With Git support,
   use `https://github.com/sAqua23/truckinghc`, branch `main`.
2. Paste the lines from **`nginx-headers.conf`** into the egg's nginx config (often `nginx/conf.d/default.conf`)
   inside `server { }`, and block the server folder: `location /server/ { deny all; }`. Restart.
3. Domain + HTTPS as in Option C, step 4.

## Point the app's updater at your site (Option B, C or D)
The app checks `https://raw.githubusercontent.com/sAqua23/truckinghc/main/downloads.json` by default,
so updates work as soon as you push a new version to that repo. If you host the downloads on your own
domain instead, change `"update_url"` in the app's `config.json`
(`~/Library/Application Support/CH Trucking/config.json`) to `https://your-domain/downloads.json`.

## Updating the site (always replace everything)
Each update replaces the **whole** site, including `downloads/`, and removes files that are gone.
- **Pull request flow (recommended):** the maintainer runs `python3 macos/publish_website.py <website clone>`,
  which mirrors the site and deletes stale files, then opens a pull request. You merge it.
- **Pterodactyl with Git:** after merging, restart the server (Auto Update pulls `main`). Git applies deletions
  too, so old downloads disappear. `server/data/` (admin data) is never touched.
- **Or publish from the admin area:** *Publish a release* uploads a new app version without GitHub.
- **Pterodactyl / panel by hand:** in the File Manager, delete everything in the web folder (not the
  `nginx/` config), then upload all files from the repo again, including `downloads/`.
- **Caching:** the headers include `Cache-Control: no-cache`, so visitors see the new version straight away.
  If you use Cloudflare, purge its cache after updating (Caching → Purge Everything).

## Publishing a new app version
1. Add the release at the top of `"app"` in `web/changelog.json`, and bump `APP_VERSION` in `app/hc_driver.py`.
2. On your Mac, run `./macos/build_app.sh`. It makes the `.dmg`, the update `.zip` and `web/downloads.json`.
3. In the admin page, *Publish a release*: upload `dist/CH_Trucking_mac.zip` (and `dist/CH_Trucking.dmg`) with the
   version and notes. Everyone's app shows **Update available** within 6 hours, or straight away from
   *Check for updates*. (Website changes still go through `publish_website.py` + a pull request.)

## Check it works
- The dashboard shows *Web.1.0.01* at the bottom and the changelog loads.
- The Download page shows the version, size and fingerprint, and the button downloads the file.
- Start a session in the Mac app, type the code on your phone: it should say **Live**.

## Optional: MySQL storage
The app syncs its learned memory and all-time stats to your site (encrypted with each user's session code).
By default they're files in `server/data/`. To keep them in MySQL instead, add to `.env`:

```
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=chfishing
MYSQL_PASSWORD=your-password
MYSQL_DATABASE=chfishing
```

and make sure `npm install` has run (the Pterodactyl Node egg does it; it installs the optional `mysql2`
package from package.json). The server creates its table (`ch_store`) by itself and falls back to files if
MySQL can't be reached. The database only ever holds encrypted data.
