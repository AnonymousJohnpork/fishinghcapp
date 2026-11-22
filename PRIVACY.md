# Privacy

CH Trucking is built to collect as little as possible.

## What the app and website do NOT collect or send
- No IP addresses: the app and website never record, log or send them
- No Roblox username, user ID, chat, player list, or screenshots
- No account, email, phone number, device ID, location, or analytics/tracking
- No third-party fonts, scripts, ads or trackers on the website

## What is sent, and to whom
Only while a session is running, the app sends game-only numbers: state (e.g. "Driving"), trailer
load %, fuel %, speed, contract price/distance, trip times and earnings, and short event messages
(e.g. "Delivered +$1,250").

- **Dashboard data** is **end-to-end encrypted** (AES-256-GCM) with a key made from your session
  code. The relay (ntfy.sh, or your own server) only sees scrambled data, stored for up to 12 hours.
  The relay address is a one-way hash of the code, so the relay can't work out the code.
- **Push alerts** (optional, for the ntfy phone app) are short plain-text messages with no
  personal data. You can turn them off: set `"push_alerts": false` in `config.json`.
- **Local data** (trip history, settings) stays on your Mac in
  `~/Library/Application Support/CH Trucking/` and is never uploaded.

## Website admin stats (only if you run the CH Trucking Node.js server)
- The app can send an anonymous "app running" ping: its version, and a random number per driving session
  (not the session code, not linked to anything). It's on by default and can be turned off with
  `"anonymous_stats": false` in `config.json`.
- The server keeps **counts only**: page views, downloads, app starts, update checks and sessions per day, plus
  sessions per version. Active-session numbers live only in memory and are gone after 15 minutes.
- For the admin login only, the server keeps visitor IP addresses **in memory** for up to 30 minutes, to block
  password guessing. They're never written to disk or logged.

## Things outside this project's control
Any server you connect to can see the network address of the device connecting to it. That's
how the internet works:
- ntfy.sh: see its own privacy policy. For full control, self-host ntfy (see README) and turn off its access logs.
- Your website host/panel: turn off access logs (`access_log off;`) if you don't want visitor IPs kept.

## Session codes
Codes are random, 10 characters long, and stop working when the session ends. Anyone you give a
code to can see that session's stats until it ends. "Remember on this device" in the website is
off by default.
