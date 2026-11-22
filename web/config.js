// Relay server that carries the encrypted session data.
// Default: the free public ntfy.sh. To self-host, run ntfy on your panel and put
// its https:// address here (and in the Content-Security-Policy in index.html,
// and in the Mac app's config.json "relay").
window.HC_CONFIG = Object.freeze({
  relay: "https://ntfy.sh"
});
