"""
HTTPS for the app. Pythons from python.org / python-build-standalone don't use the Mac's certificates, so
every HTTPS request fails with "certificate verify failed" (shown as URLError). This module builds a
certificate-checking SSL context from, in order:
  1. certifi (if installed)
  2. the Mac's own trusted root certificates (exported once with the built-in `security` tool)
  3. Python's defaults
Certificates are always checked; this never turns verification off.
"""
import os
import ssl
import subprocess
import threading
import urllib.request

_ctx = None
_lock = threading.Lock()
_CACHE = os.path.join(os.environ.get("HC_DATA_DIR", os.path.expanduser("~")), ".ca-roots.pem")
_KEYCHAINS = ("/System/Library/Keychains/SystemRootCertificates.keychain", "/Library/Keychains/System.keychain")


def _mac_roots():
    """PEM text of the Mac's trusted roots, cached for a week. None if unavailable."""
    try:
        import time
        if os.path.isfile(_CACHE) and time.time() - os.path.getmtime(_CACHE) < 7 * 86400 \
                and os.path.getsize(_CACHE) > 10000:
            return _CACHE
        pem = ""
        for kc in _KEYCHAINS:
            if os.path.exists(kc):
                r = subprocess.run(["/usr/bin/security", "find-certificate", "-a", "-p", kc],
                                   capture_output=True, text=True, timeout=20)
                pem += r.stdout
        if pem.count("BEGIN CERTIFICATE") < 10:
            return None
        tmp = _CACHE + ".tmp"
        with open(tmp, "w") as f:
            f.write(pem)
        os.replace(tmp, _CACHE)
        return _CACHE
    except (OSError, subprocess.SubprocessError):
        return None


def context():
    global _ctx
    with _lock:
        if _ctx is not None:
            return _ctx
        ctx = ssl.create_default_context()
        loaded = False
        try:
            import certifi
            ctx.load_verify_locations(certifi.where())
            loaded = True
        except (ImportError, OSError, ssl.SSLError):
            pass
        if not loaded:
            path = _mac_roots()
            if path:
                try:
                    ctx.load_verify_locations(path)
                except (OSError, ssl.SSLError):
                    pass
        _ctx = ctx
        return ctx


def urlopen(req, timeout=20):
    return urllib.request.urlopen(req, timeout=timeout, context=context())


def describe(e):
    """Short, human reason for a network error."""
    reason = getattr(e, "reason", e)
    text = str(reason)
    if isinstance(reason, ssl.SSLError) or "CERTIFICATE" in text.upper():
        return "certificate problem"
    if "nodename" in text or "Name or service" in text or "getaddrinfo" in text:
        return "no internet / site not found"
    if "timed out" in text.lower():
        return "timed out"
    if "refused" in text.lower():
        return "site is down"
    code = getattr(e, "code", None)
    if code:
        return f"site answered {code}"
    return text[:60] or type(e).__name__


def explain(e, url):
    """Plain reason an update check failed, naming the website and whether it's the site or the internet."""
    import socket
    import urllib.parse
    host = urllib.parse.urlparse(url or "").hostname or "the website"
    why = describe(e)
    if why == "no internet / site not found":
        try:
            socket.getaddrinfo("github.com", 443)
            return (f"{host} can't be found (its web address isn't working - the website's DNS or Cloudflare "
                    "tunnel is down). Your internet is fine.")
        except OSError:
            return "no internet connection."
    return f"{host}: {why}."
