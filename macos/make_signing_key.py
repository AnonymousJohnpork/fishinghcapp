#!/usr/bin/env python3
"""
One-time: create the key that signs app updates (Ed25519).

  python3 macos/make_signing_key.py

  - macos/signing_key.pem  PRIVATE key. Keep it secret and backed up. It's git-ignored; never upload it.
  - app/update_key.pub     public key, built into the app.

From then on build_app.sh signs every update, and the app refuses any update without a valid
signature, even if someone takes over the website or the GitHub repo.
"""
import base64
import os
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
priv_path = os.path.join(root, "macos", "signing_key.pem")
pub_path = os.path.join(root, "app", "update_key.pub")
if os.path.exists(priv_path):
    sys.exit("macos/signing_key.pem already exists. Not overwriting (apps already out there trust it).")
key = Ed25519PrivateKey.generate()
fd = os.open(priv_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "wb") as f:
    f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption()))
pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
with open(pub_path, "w") as f:
    f.write(base64.b64encode(pub).decode() + "\n")
print("Created macos/signing_key.pem (secret) and app/update_key.pub. Rebuild the app.")
