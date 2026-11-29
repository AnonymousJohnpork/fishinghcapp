import AppKit
import CryptoKit

/// Updates for the Beta (vB) from your website's beta channel:
///   1. reads downloads_beta.json (HTTPS only)
///   2. a newer vB version -> asks you
///   3. downloads the zip, checks its size, SHA-256 and Ed25519 signature (when the app has a public key),
///      that it holds only "CH Fishing Beta.app" and that the app inside is the version offered
///   4. after this app quits, swaps the app in place (keeping a backup until the new one is there) and reopens it.
final class Updater {
    struct Offer { let version, date: String; let url: URL; let size: Int; let sha256: String; let signature: String }

    private var site: [String: String] = [:]
    private var busy = false
    var onStatus: ((String) -> Void)?
    var onBusy: ((String?) -> Void)?                 // the loading window: shown while downloading / installing

    init() {
        if let u = Bundle.main.url(forResource: "site", withExtension: "json"),
           let d = try? Data(contentsOf: u), let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any] {
            for (k, v) in j { if let s = v as? String { site[k] = s } }
        }
    }

    var feed: URL? {
        guard let s = site["update_url"], let u = URL(string: s), u.scheme == "https" else { return nil }
        return u
    }

    private func request(_ url: URL) -> URLRequest {
        var r = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 30)
        r.setValue("ch-fishing-beta-updater/\(AppInfo.version)", forHTTPHeaderField: "User-Agent")
        if let k = site["update_key"], !k.isEmpty { r.setValue(k, forHTTPHeaderField: "X-CH-Update-Key") }
        return r
    }

    func check(manual: Bool, done: ((Offer?) -> Void)? = nil) {
        guard let feed = feed else {
            if manual { alert("Updates aren't set up in this build.") }
            return
        }
        URLSession.shared.dataTask(with: request(feed)) { data, resp, err in
            var offer: Offer? = nil
            var problem: String? = nil
            if let d = data, (resp as? HTTPURLResponse)?.statusCode == 200,
               let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
               let v = j["version"] as? String, parseVersion(v) != nil,
               let file = j["update_file"] as? String, !file.contains(".."),
               let url = URL(string: file, relativeTo: feed)?.absoluteURL, url.scheme == "https",
               let sha = j["update_sha256"] as? String, sha.count == 64 {
                if (j["paused"] as? Bool) == true { problem = "Updates are paused while the website is updated." }
                else if isNewer(v, than: AppInfo.version) {
                    offer = Offer(version: v, date: (j["date"] as? String) ?? "", url: url,
                                  size: (j["update_size"] as? Int) ?? 0, sha256: sha.lowercased(),
                                  signature: (j["signature"] as? String) ?? "")
                }
            } else {
                problem = err?.localizedDescription ?? "The website didn't answer with an update list."
            }
            DispatchQueue.main.async {
                done?(offer)
                if let o = offer { self.offer(o) }
                else if manual { self.alert(problem ?? "You're up to date (\(versionLabel(AppInfo.version))).") }
            }
        }.resume()
    }

    private func offer(_ o: Offer) {
        let a = NSAlert()
        a.messageText = "CH Fishing Beta \(versionLabel(o.version)) is available"
        a.informativeText = "You have \(versionLabel(AppInfo.version)). Install it now? The app restarts by itself; "
            + "fishing stops for a moment and your data stays on this Mac."
        a.addButton(withTitle: "Install")
        a.addButton(withTitle: "Later")
        NSApp.activate(ignoringOtherApps: true)
        if a.runModal() == .alertFirstButtonReturn { install(o) }
    }

    func install(_ o: Offer) {
        guard !busy else { return }
        busy = true
        onStatus?("Downloading \(o.version)…")
        onBusy?("Downloading \(versionLabel(o.version))…")
        Logs.write("update.log", "downloading \(o.version) (have \(AppInfo.version))")
        URLSession.shared.downloadTask(with: request(o.url)) { tmp, resp, err in
            do {
                guard let tmp = tmp, (resp as? HTTPURLResponse)?.statusCode == 200 else {
                    throw NSError(domain: "update", code: 1, userInfo: [NSLocalizedDescriptionKey:
                        err?.localizedDescription ?? "download failed (\((resp as? HTTPURLResponse)?.statusCode ?? 0))"])
                }
                let app = try self.verifyAndUnpack(tmp, o)
                DispatchQueue.main.async { self.swap(to: app) }
            } catch {
                DispatchQueue.main.async {
                    self.busy = false
                    self.onBusy?(nil)
                    Logs.write("update.log", "FAILED \(o.version): \(error.localizedDescription)")
                    self.alert("The update wasn't installed: \(error.localizedDescription)")
                }
            }
        }.resume()
    }

    private func fail(_ s: String) -> NSError { NSError(domain: "update", code: 2, userInfo: [NSLocalizedDescriptionKey: s]) }

    private func verifyAndUnpack(_ zip: URL, _ o: Offer) throws -> URL {
        let data = try Data(contentsOf: zip)
        if o.size > 0 && data.count != o.size { throw fail("its size doesn't match") }
        let hex = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        guard hex == o.sha256 else { throw fail("its fingerprint (SHA-256) doesn't match") }
        if let pubURL = Bundle.main.url(forResource: "update_key", withExtension: "pub"),
           let pubB64 = try? String(contentsOf: pubURL).trimmingCharacters(in: .whitespacesAndNewlines),
           let pub = Data(base64Encoded: pubB64) {
            guard let sig = Data(base64Encoded: o.signature),
                  let key = try? Curve25519.Signing.PublicKey(rawRepresentation: pub),
                  key.isValidSignature(sig, for: data) else { throw fail("its signature is missing or invalid") }
        }
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("chfishing-update-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/ditto")
        p.arguments = ["-x", "-k", zip.path, dir.path]
        try p.run()
        p.waitUntilExit()
        guard p.terminationStatus == 0 else { throw fail("the zip couldn't be opened") }
        let items = try FileManager.default.contentsOfDirectory(atPath: dir.path).filter { $0 != "__MACOSX" }
        guard items == ["CH Fishing Beta.app"] else { throw fail("the zip holds something other than CH Fishing Beta.app") }
        let app = dir.appendingPathComponent("CH Fishing Beta.app")
        // nothing inside may point outside the app
        if let en = FileManager.default.enumerator(at: app, includingPropertiesForKeys: [.isSymbolicLinkKey]) {
            for case let f as URL in en {
                if (try? f.resourceValues(forKeys: [.isSymbolicLinkKey]).isSymbolicLink) == true {
                    let dest = (try? FileManager.default.destinationOfSymbolicLink(atPath: f.path)) ?? "/"
                    if dest.hasPrefix("/") || dest.contains("..") { throw fail("the app contains a link outside itself") }
                }
            }
        }
        let info = app.appendingPathComponent("Contents/Info.plist")
        guard let plist = NSDictionary(contentsOf: info), (plist["CHVersion"] as? String) == o.version else {
            throw fail("the app inside isn't \(o.version)")
        }
        return app
    }

    /// Replace this app with the new one once it has quit, then open it.
    private func swap(to newApp: URL) {
        let current = Bundle.main.bundleURL
        let parent = current.deletingLastPathComponent()
        guard FileManager.default.isWritableFile(atPath: parent.path) else {
            busy = false
            onBusy?(nil)
            Logs.write("update.log", "FAILED: can't replace the app in \(parent.path)")
            alert("CH Fishing Beta can't replace itself where it is (\(parent.path)). Move it to Applications, "
                  + "open it from there and try again.")
            return
        }
        let log = Logs.url("update.log").path
        // waits for this app to quit (at most 60 s, then stops it), stops any fishing engine still running from
        // the old app, swaps, logs every step, reopens
        let script = """
        #!/bin/bash
        LOG="\(log)"; APP=\(ProcessInfo.processInfo.processIdentifier)
        echo "$(date '+%Y-%m-%d %H:%M:%S') swapping in the update" >> "$LOG"
        for i in $(seq 1 200); do kill -0 $APP 2>/dev/null || break; sleep 0.3; done
        kill -0 $APP 2>/dev/null && { echo "$(date '+%Y-%m-%d %H:%M:%S') the old app didn't quit - stopping it" >> "$LOG"; kill -9 $APP; sleep 0.5; }
        for p in $(/bin/ps -axww -o pid=,command= | /usr/bin/grep "CH Fishing Beta.app/Contents/Resources/engine/" | /usr/bin/grep -v grep | /usr/bin/awk '{print $1}'); do
          kill $p 2>/dev/null; sleep 1; kill -9 $p 2>/dev/null
        done
        OLD="\(current.path)"; NEW="\(newApp.path)"; BK="$OLD.previous"
        rm -rf "$BK"
        if mv "$OLD" "$BK" && /usr/bin/ditto "$NEW" "$OLD"; then
          /usr/bin/xattr -dr com.apple.quarantine "$OLD" 2>/dev/null
          rm -rf "$BK" "$(dirname "$NEW")"
          echo "$(date '+%Y-%m-%d %H:%M:%S') swapped" >> "$LOG"
        else
          rm -rf "$OLD"; mv "$BK" "$OLD"
          echo "$(date '+%Y-%m-%d %H:%M:%S') FAILED to swap - kept the old app" >> "$LOG"
        fi
        /usr/bin/open "$OLD"
        """
        let sURL = FileManager.default.temporaryDirectory.appendingPathComponent("chfishing-swap-\(UUID().uuidString).sh")
        do {
            try script.write(to: sURL, atomically: true, encoding: .utf8)
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/bin/bash")
            p.arguments = [sURL.path]
            try p.run()
        } catch {
            busy = false
            alert("The update couldn't be started: \(error.localizedDescription)")
            return
        }
        onStatus?("Installing the update - restarting…")
        onBusy?("Installing the update - restarting…")
        Logs.write("update.log", "installing - restarting")
        NSApp.terminate(nil)
    }

    private func alert(_ text: String) {
        let a = NSAlert()
        a.messageText = "CH Fishing Beta"
        a.informativeText = text
        NSApp.activate(ignoringOtherApps: true)
        a.runModal()
    }
}

/// Offers to put the app in Applications when it's opened from Downloads (so updates can replace it).
enum Installer {
    static func offerMove() -> Bool {
        let b = Bundle.main.bundleURL.path
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        if b.hasPrefix("/Applications/") || b.hasPrefix(home + "/Applications/") { return false }
        let key = "declinedMoveToApplications"
        if UserDefaults.standard.bool(forKey: key) && !b.contains("/AppTranslocation/") { return false }
        let a = NSAlert()
        a.messageText = "Install CH Fishing Beta in your Applications folder?"
        a.informativeText = "It will start from Launchpad and Spotlight, and updates will keep it current."
        a.addButton(withTitle: "Install")
        a.addButton(withTitle: "Not now")
        NSApp.activate(ignoringOtherApps: true)
        guard a.runModal() == .alertFirstButtonReturn else {
            UserDefaults.standard.set(true, forKey: key)
            return false
        }
        var destDir = URL(fileURLWithPath: "/Applications")
        if !FileManager.default.isWritableFile(atPath: destDir.path) {
            destDir = URL(fileURLWithPath: home + "/Applications")
            try? FileManager.default.createDirectory(at: destDir, withIntermediateDirectories: true)
        }
        let dest = destDir.appendingPathComponent("CH Fishing Beta.app")
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/bash")
        p.arguments = ["-c", "rm -rf \"$2\" && /usr/bin/ditto \"$1\" \"$2\" && /usr/bin/xattr -dr com.apple.quarantine \"$2\"; "
                       + "while kill -0 $3 2>/dev/null; do sleep 0.3; done; /usr/bin/open \"$2\"",
                       "x", Bundle.main.bundleURL.path, dest.path, String(ProcessInfo.processInfo.processIdentifier)]
        do { try p.run() } catch { return false }
        return true            // the copy opens by itself; this one quits
    }
}
