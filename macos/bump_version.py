#!/usr/bin/env python3
"""
Bump ONE part's version and add its changelog entry. Only the part you changed gets a new version.

  python3 macos/bump_version.py web "Short title" "Change one" "Change two"
  python3 macos/bump_version.py app "Short title" "Change one" ...
  python3 macos/bump_version.py web --minor "Title" "..."     # 1.0.03 -> 1.1.00   (--major: -> 2.0.00)
  python3 macos/bump_version.py app --patch-note "Title" "..." # vA1.6.18 -> vA1.6.18.1 (Patch Note 1), .1 -> .2
  python3 macos/bump_version.py beta "Title" "..."             # the native Beta app: vB1.0.00 -> vB1.0.01
  python3 macos/bump_version.py beta --set vB1.0.00 "Title" "..."   # (first Beta / a chosen number)
                                                               # the next normal bump goes vA1.6.18.x -> vA1.6.19

  web  = website pages, scripts, styles, the Node.js server, setup files     -> Web.X.Y.ZZ
  app  = the Mac app (anything in app/ or macos/ that ships in the app)      -> vA X.Y.ZZ
  beta = the native Mac app (swift/) with the engine inside                  -> vB X.Y.ZZ

Updates every place the version lives:
  app: app/hc_driver.py APP_VERSION, web/changelog.json "app", CHANGELOG.md, README tables
  web: web/app.js + web/download.js WEB_VERSION, package.json, web/changelog.json "web", CHANGELOG.md, README tables
"""
import datetime
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
P = lambda *a: os.path.join(ROOT, *a)


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def write(p, s):
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)


def bump(nums, kind):
    if kind == "patch-note":                       # vA1.6.18 -> vA1.6.18.1, vA1.6.18.1 -> vA1.6.18.2
        return tuple(nums[:3]) + ((nums[3] + 1) if len(nums) > 3 else 1,)
    major, minor, patch = nums[:3]
    if kind == "major":
        return major + 1, 0, 0
    if kind == "minor":
        return major, minor + 1, 0
    if patch >= 99:
        return major, minor + 1, 0
    return major, minor, patch + 1


def current(part):
    if part == "beta":
        m = re.fullmatch(r"vB(\d+)\.(\d+)\.(\d{2})(?:\.(\d+))?", read(P("swift", "VERSION")).strip())
        return m.groups()[:3] + ((m.group(4),) if m.group(4) else ())
    if part == "app":
        m = re.search(r'APP_VERSION = "vA(\d+)\.(\d+)\.(\d{2})(?:\.(\d+))?"', read(P("app", "hc_driver.py")))
        return m.groups()[:3] + ((m.group(4),) if m.group(4) else ())
    return re.search(r'WEB_VERSION = "Web\.(\d+)\.(\d+)\.(\d{2})"', read(P("web", "app.js"))).groups()


def regen_changelog_md(cl):
    md = "# Changelog\n\nThe website shows this from `changelog.json`, which is the source of truth.\n"
    for part, label in (("beta", "Mac app Beta (native, vB)"), ("app", "Mac app"), ("web", "Website")):
        if part not in cl:
            continue
        md += f"\n## {label}\n"
        for r in cl[part]:
            md += f"\n### {r['version']} ({r['date']}): {r['title']}\n" + "".join(f"- {c}\n" for c in r["changes"])
    write(P("CHANGELOG.md"), md)


def main():
    args = sys.argv[1:]
    if not args or args[0] not in ("app", "web", "beta"):
        sys.exit(__doc__)
    part = args.pop(0)
    kind = "patch"
    forced = None
    if args and args[0] == "--set" and part == "beta":
        args.pop(0)
        forced = args.pop(0)
        if not re.fullmatch(r"vB\d{1,3}\.\d{1,3}\.\d{2}(\.\d{1,2})?", forced):
            sys.exit("--set needs a version like vB1.0.00")
    if args and args[0] in ("--minor", "--major", "--patch-note"):
        kind = args.pop(0)[2:]
        if kind == "patch-note" and part not in ("app", "beta"):
            sys.exit("--patch-note is for the Mac app")
    if len(args) < 2:
        sys.exit("Give a title and at least one change, e.g.:\n  python3 macos/bump_version.py web \"Admin fixes\" \"Fixed login on Safari\"")
    title, changes = args[0], args[1:]

    old = tuple(int(x) for x in current(part))
    new = bump(old, kind)
    pre = {"app": "vA", "beta": "vB"}.get(part)
    fmt = (lambda t: f"{pre}{t[0]}.{t[1]}.{t[2]:02d}" + (f".{t[3]}" if len(t) > 3 else "")) if pre else (lambda t: f"Web.{t[0]}.{t[1]}.{t[2]:02d}")
    old_v, new_v = fmt(old), fmt(new)
    if forced:
        new_v = forced

    if part == "beta":
        write(P("swift", "VERSION"), new_v + "\n")
    elif part == "app":
        p = P("app", "hc_driver.py")
        write(p, read(p).replace(f'APP_VERSION = "{old_v}"', f'APP_VERSION = "{new_v}"', 1))
    else:
        for p in (P("web", "app.js"), P("web", "download.js")):
            write(p, read(p).replace(f'const WEB_VERSION = "{old_v}";', f'const WEB_VERSION = "{new_v}";'))
        pkg = json.loads(read(P("package.json")))
        pkg["version"] = f"{new[0]}.{new[1]}.{new[2]}"
        write(P("package.json"), json.dumps(pkg, indent=2) + "\n")

    cl = json.loads(read(P("web", "changelog.json")))
    cl.setdefault(part, [])
    cl[part] = [r for r in cl[part] if r["version"] != new_v]
    cl[part].insert(0, {"version": new_v, "date": datetime.date.today().isoformat(), "title": title, "changes": changes})
    write(P("web", "changelog.json"), json.dumps(cl, indent=2) + "\n")
    regen_changelog_md(cl)

    if part == "beta":
        print(f"Mac app Beta: {old_v} -> {new_v}  (the other parts' versions are unchanged)")
        print("Next: ./macos/build_beta.sh (on a Mac), or push with [beta] in the commit message")
        return
    # README tables / version lines
    p = P("README.md")
    label = "Mac app" if part == "app" else "Website"
    write(p, re.sub(rf"(\| {label} \| \*\*)[^*]+(\*\*)", rf"\g<1>{new_v}\g<2>", read(p)))
    p = P("website-repo", "README.md")
    s = read(p)
    s = re.sub(r"(latest Mac app: )vA[\d.]+", rf"\g<1>{cl['app'][0]['version']}", s)
    s = re.sub(r"(\*\*Version:\*\* )Web\.[\d.]+", rf"\g<1>{cl['web'][0]['version']}", s)
    write(p, s)

    print(f"{label}: {old_v} -> {new_v}  (the other part's version is unchanged)")
    if part == "app":
        print("Next: ./macos/build_app.sh, then python3 macos/publish_website.py <website clone>")
    else:
        print("Next: python3 macos/publish_website.py <website clone>")


if __name__ == "__main__":
    main()
