# Security

## Design
**Encryption**
- Session data uses AES-256-GCM, with a key from PBKDF2-SHA256 (150,000 rounds) over a random
  10-character code (~49 bits).
- Tampered or forged messages fail authentication and are ignored.

**Relay**
- Topic names are one-way hashes of the code.
- Only `https://` relays are accepted.

**Website**
- Static files only. No server code, no database, no cookies.
- A strict Content-Security-Policy allows only the site's own script (no inline scripts, no eval)
  and only one outside connection (the relay).
- Everything received is validated (fixed fields, types, lengths) and HTML-escaped before display.
- Session codes passed in a link are removed from the address bar right away. `Referrer-Policy: no-referrer`.

**Local Wi-Fi server (Mac app)**
- Answers private-network addresses only.
- Serves only the website's own files on a fixed whitelist, so no file paths reach the disk.
- Data needs the current session code (compared in constant time).
- Only GET is allowed, and requests are never logged.
- Security headers are sent: CSP, frame-deny, nosniff, no-referrer.

**Mac app**
- Runs Python in isolated mode (`-I`) inside its own virtual environment.
- No `eval`/`exec`, and no shell commands built from user input.
- Imported route files are cast to numbers.
- Settings folder permissions are `700`.

**Admin server** (`server/server.js`)
- Uses Node's built-in modules only.
- Only serves whitelisted site files, so server code, data and `.git` are never served.
- Login needs the password (scrypt, N=32768) plus a TOTP code (replay-protected).
- Setup needs a one-time code shown only in the server console.
- Login is locked for 15 minutes after 5 failures per IP, with a global throttle and a constant-time comparison.
- Sessions are random 256-bit tokens kept server-side; the cookie is HttpOnly, Secure, SameSite=Strict,
  `__Host-` prefixed, with a 1 h idle / 12 h maximum.
- Every change needs a same-origin check plus a custom header (CSRF protection).
- Size limits on all inputs. Release uploads are opened and checked: every file must be inside
  `CH Trucking.app/`, and the `APP_VERSION` inside must match.
- Data files are written atomically with mode 600, and nothing is logged.

## Reporting a problem
Please open a private security advisory on the GitHub repository rather than a public issue.
