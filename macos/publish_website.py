#!/usr/bin/env python3
"""
Mirror the website into the website repository (e.g. a clone of sAqua23/fishinghc).

  python3 macos/publish_website.py ../fishinghc

Copies web/ (except the app download, which is gated on the server), the website-repo extras (README, SETUP, header files) and the
privacy/security/changelog docs, then DELETES anything in the target that's no longer part of the
site (old downloads, renamed files). The target's .git folder is never touched.
Review with `git status`, then commit and open a pull request.
"""
import filecmp
import json
import os
import re
import shutil
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
KEEP = {".git", ".github", "node_modules"}   # never deleted in the target
KEEP_PATHS = {os.path.join("server", "data")}   # admin data on a live server: never touched
KEEP_FILES = {".env", os.path.join("server", ".env")}   # your settings: never touched


def plan():
    """{relative path in target: source file}"""
    files = {}
    for base, rel_prefix in ((os.path.join(ROOT, "web"), ""), (os.path.join(ROOT, "website-repo"), "")):
        for dirpath, _, names in os.walk(base):
            for n in names:
                src = os.path.join(dirpath, n)
                rel = os.path.join(rel_prefix, os.path.relpath(src, base))
                # the app download is NOT published to the (public) repo: it's gated behind access codes
                # on the server; upload releases in the admin page instead
                if rel == "downloads.json" or rel.startswith("downloads" + os.sep):
                    continue
                files[rel] = src
    for name in ("PRIVACY.md", "SECURITY.md", "CHANGELOG.md"):
        files[name] = os.path.join(ROOT, name)
    files["SETUP.md"] = os.path.join(ROOT, "docs", "WEBSITE_SETUP.md")
    for n in ("server.js", "index.js"):                     # Node.js server (admin + status API)
        files[os.path.join("server", n)] = os.path.join(ROOT, "server", n)
    files["package.json"] = os.path.join(ROOT, "package.json")
    return files


def main():
    if len(sys.argv) != 2 or not os.path.isdir(os.path.join(sys.argv[1], ".git")):
        sys.exit("usage: publish_website.py <path to website git clone>")
    target = os.path.abspath(sys.argv[1])

    files = plan()

    # safety net: refuse to publish a dashboard that's missing its core parts
    required = {"app.js": ["async function open", "function connectRelay", "async function pollLive",
                           "function validate(", "function applyLife(", "URLSearchParams", "async function decrypt"],
                "index.html": ["dash.css", "app.js", "Content-Security-Policy", 'id="codeIn"'],
                "download.js": ["async function loadInfo", "api/download/unlock"],
                "admin.js": ["api/admin/login", "api/admin/codes"]}
    for name, needles in required.items():
        text = open(os.path.join(ROOT, "web", name), encoding="utf-8").read()
        missing = [n for n in needles if n not in text]
        if missing:
            sys.exit(f"web/{name} is missing {missing}: something broke it. Not publishing.")

    # ---- version rules: only the part that changed gets a new version ----
    def ver(path, pattern):
        try:
            m = re.search(pattern, open(path, encoding="utf-8").read())
            return m.group(1) if m else None
        except OSError:
            return None
    WEB_RE = r'WEB_VERSION = "(Web\.[\d.]+)"'
    new_web, old_web = ver(os.path.join(ROOT, "web", "app.js"), WEB_RE), ver(os.path.join(target, "app.js"), WEB_RE)
    not_versioned = {"changelog.json"}                      # changelog lists both parts
    def differs(rel):
        dst = os.path.join(target, rel)
        return not os.path.exists(dst) or not filecmp.cmp(files[rel], dst, shallow=False)
    web_changes = sorted(r for r in files if r not in not_versioned and not r.endswith(".md") and differs(r))
    web_changes += sorted(os.path.relpath(os.path.join(d, n), target) for d, _, ns in os.walk(target)
                          if ".git" not in d.split(os.sep) and "node_modules" not in d.split(os.sep)
                          for n in ns if not n.endswith(".md")
                          and os.path.relpath(os.path.join(d, n), target) not in files
                          and os.path.relpath(os.path.join(d, n), target) not in KEEP_FILES
                          and not os.path.relpath(os.path.join(d, n), target).startswith(os.path.join("server", "data")))
    if old_web and web_changes and new_web == old_web:
        sys.exit(f"Website files changed but the web version is still {new_web}:\n  " + "\n  ".join(web_changes[:15]) +
                 '\nBump it first:  python3 macos/bump_version.py web "Title" "What changed"')
    if old_web and new_web != old_web:
        print(f"Website: {old_web} -> {new_web}")
    elif not web_changes:
        print(f"Website files unchanged ({new_web}).")

    added = changed = removed = 0
    for rel, src in files.items():
        dst = os.path.join(target, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if not os.path.exists(dst):
            added += 1
        elif not filecmp.cmp(src, dst, shallow=False):
            changed += 1
        else:
            continue
        shutil.copy2(src, dst)
    for dirpath, dirnames, names in os.walk(target, topdown=True):
        dirnames[:] = [d for d in dirnames if not (dirpath == target and d in KEEP)
                       and os.path.relpath(os.path.join(dirpath, d), target) not in KEEP_PATHS]
        for n in names:
            rel = os.path.relpath(os.path.join(dirpath, n), target)
            if rel not in files and rel not in KEEP_FILES:
                os.remove(os.path.join(dirpath, n))
                removed += 1
    for dirpath, dirnames, names in os.walk(target, topdown=False):   # drop empty folders
        if dirpath != target and ".git" not in dirpath.split(os.sep) and not os.listdir(dirpath):
            os.rmdir(dirpath)
    print(f"Website mirrored to {target}: {added} added, {changed} updated, {removed} removed. "
          "App downloads are not published here: upload releases in the admin page.")


if __name__ == "__main__":
    main()
