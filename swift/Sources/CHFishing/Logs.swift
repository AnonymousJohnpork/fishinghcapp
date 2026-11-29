import AppKit
import Darwin

/// The logs folder (~/Library/Application Support/CH Trucking/logs), shared with the fishing engine:
/// fights.log, inventory.log, push.log, update.log, crash.log, engine.log. Logs past 200 KB move to <name>.old.
enum Logs {
    static var dir: URL {
        let d = AppInfo.dataDir.appendingPathComponent("logs", isDirectory: true)
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true,
                                                 attributes: [.posixPermissions: 0o700])
        return d
    }

    static func url(_ name: String) -> URL { dir.appendingPathComponent(name) }

    private static let stamp: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd HH:mm:ss"
        return f
    }()

    /// One line (with the time) at the end of a log. Never throws.
    static func write(_ name: String, _ text: String) {
        let u = url(name)
        let fm = FileManager.default
        if let size = (try? fm.attributesOfItem(atPath: u.path))?[.size] as? Int, size > 200_000 {
            let old = u.appendingPathExtension("old")
            try? fm.removeItem(at: old)
            try? fm.moveItem(at: u, to: old)
        }
        let line = "\(stamp.string(from: Date())) \(text)\n"
        guard let data = line.data(using: .utf8) else { return }
        if let h = try? FileHandle(forWritingTo: u) {
            h.seekToEndOfFile()
            h.write(data)
            try? h.close()
        } else {
            try? data.write(to: u)
        }
    }

    /// Last lines of a log (for crash reports).
    static func tail(_ name: String, lines n: Int = 30) -> String {
        guard let s = try? String(contentsOf: url(name), encoding: .utf8) else { return "" }
        return s.split(separator: "\n", omittingEmptySubsequences: false).suffix(n).joined(separator: "\n")
    }

    static func crash(_ what: String, details: String = "") {
        write("crash.log", "=== \(AppInfo.version) Beta: \(what)" + (details.isEmpty ? "" : "\n\(details)"))
    }

    // ------------------------------------------------------------------ crashes of this app
    private static var running: URL { dir.appendingPathComponent(".running") }

    /// Records crashes in crash.log: uncaught exceptions, hard crashes (signals), and a session that ended without
    /// quitting (force quit, power loss, a hang) - noticed at the next start.
    static func installCrashLog() {
        if FileManager.default.fileExists(atPath: running.path) {
            crash("the last session ended without quitting (crash, force quit or the Mac turned off)")
        }
        try? AppInfo.version.write(to: running, atomically: true, encoding: .utf8)
        NSSetUncaughtExceptionHandler { e in
            Logs.crash("crash (uncaught \(e.name.rawValue))",
                       details: "\(e.reason ?? "")\n" + e.callStackSymbols.prefix(40).joined(separator: "\n"))
        }
        crashFD = open(url("crash.log").path, O_WRONLY | O_APPEND | O_CREAT, 0o600)
        let msg = "=== \(AppInfo.version) Beta: hard crash (signal) - see the macOS crash report for details\n"
        crashMsg = strdup(msg)
        crashLen = strlen(crashMsg!)
        for s in [SIGSEGV, SIGBUS, SIGILL, SIGFPE, SIGTRAP, SIGABRT] {
            signal(s) { sig in
                if crashFD >= 0, let m = crashMsg { _ = Darwin.write(crashFD, m, crashLen) }
                signal(sig, SIG_DFL)                     // then crash as usual (macOS writes its crash report)
                raise(sig)
            }
        }
    }

    /// A clean quit: not a crash next time.
    static func quitCleanly() {
        try? FileManager.default.removeItem(at: running)
    }

    static func openFolder() {
        NSWorkspace.shared.open(dir)
    }
}

// for the signal handler (it may only use plain memory and write())
private var crashFD: Int32 = -1
private var crashMsg: UnsafeMutablePointer<CChar>? = nil
private var crashLen: Int = 0
