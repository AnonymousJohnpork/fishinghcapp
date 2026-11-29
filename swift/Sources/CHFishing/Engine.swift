import Foundation
import Darwin

/// Starts the bundled fishing engine and talks to it over a private local socket (one JSON message per line).
/// If the engine stops unexpectedly it's started again (with a pause that grows if it keeps failing).
final class Engine {
    var onMessage: (([String: Any]) -> Void)?
    var onStatus: ((String) -> Void)?
    var onExit: ((Int32) -> Void)?

    let sockPath: String
    private(set) var proc: Process?
    private var fd: Int32 = -1
    private let io = DispatchQueue(label: "chfishing.engine.read")       // connect + read (blocks)
    private let wq = DispatchQueue(label: "chfishing.engine.write")      // writes
    private var quitting = false
    private var restarts: [Date] = []
    private var launchedAt = Date()

    init(sockPath: String? = nil) {
        let dir = AppInfo.dataDir
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true,
                                                 attributes: [.posixPermissions: 0o700])
        self.sockPath = sockPath ?? dir.appendingPathComponent("engine.sock").path
    }

    var pid: pid_t { proc?.processIdentifier ?? 0 }
    var connected: Bool { fd >= 0 }

    // ------------------------------------------------------------------ process
    func start() {
        quitting = false
        // a fishing engine left over from before (an update, a force quit) would block this one: stop it first
        io.async { [weak self] in
            Engine.stopLeftovers()
            DispatchQueue.main.async {
                guard let self = self, !self.quitting else { return }
                self.launch()
                self.io.async { [weak self] in self?.connectLoop() }
            }
        }
    }

    /// pids of fishing engines from this app (by their path) that aren't ours
    static func leftoverEngines(except mine: pid_t = 0) -> [pid_t] {
        let p = Process()
        let pipe = Pipe()
        p.executableURL = URL(fileURLWithPath: "/bin/ps")
        p.arguments = ["-axww", "-o", "pid=,command="]
        p.standardOutput = pipe
        p.standardError = FileHandle.nullDevice
        guard (try? p.run()) != nil else { return [] }
        let out = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        p.waitUntilExit()
        let me = ProcessInfo.processInfo.processIdentifier
        return out.split(separator: "\n").compactMap { line in
            let t = line.trimmingCharacters(in: .whitespaces)
            guard let sp = t.firstIndex(of: " "), let pid = pid_t(t[..<sp]) else { return nil }
            let cmd = t[sp...]
            guard pid != me, pid != mine, cmd.contains("CH Fishing Beta.app/Contents/Resources/engine/") else { return nil }
            return (cmd.contains("hc_driver.py") || cmd.contains("engine_launcher.sh")) ? pid : nil
        }
    }

    /// Asks leftover engines to stop (they save first), and makes them stop after 3 s.
    static func stopLeftovers(except mine: pid_t = 0) {
        let pids = leftoverEngines(except: mine)
        guard !pids.isEmpty else { return }
        Logs.write("crash.log", "=== \(AppInfo.version) Beta: stopped \(pids.count) leftover fishing engine(s) \(pids)")
        for pid in pids { kill(pid, SIGTERM) }
        let end = Date().addingTimeInterval(3)
        while Date() < end && pids.contains(where: { kill($0, 0) == 0 }) { usleep(100_000) }
        for pid in pids where kill(pid, 0) == 0 { kill(pid, SIGKILL) }
    }

    /// Stops the engine at once (no saving) - the Quit button when something is stuck.
    func forceStop() {
        quitting = true
        if let p = proc, p.isRunning { kill(p.processIdentifier, SIGKILL) }
        Engine.stopLeftovers()
    }

    private func launch() {
        let p = Process()
        let env = ProcessInfo.processInfo.environment
        var e = env
        e["HC_ENGINE"] = "1"
        e["HC_ENGINE_SOCK"] = sockPath
        e["CH_NATIVE_VERSION"] = AppInfo.version                   // the full window shows this app's version
        if let py = env["CH_ENGINE_PYTHON"], !py.isEmpty {         // automatic build check: use the CI's Python
            p.executableURL = URL(fileURLWithPath: py)
            p.arguments = ["-I", AppInfo.engineDir.appendingPathComponent("hc_driver.py").path]
            e["HC_DATA_DIR"] = env["HC_DATA_DIR"] ?? AppInfo.dataDir.path
        } else {
            p.executableURL = URL(fileURLWithPath: "/bin/bash")
            p.arguments = [AppInfo.engineDir.appendingPathComponent("engine_launcher.sh").path]
        }
        p.currentDirectoryURL = AppInfo.engineDir
        p.environment = e
        p.terminationHandler = { [weak self] pr in
            DispatchQueue.main.async { self?.exited(pr.terminationStatus) }
        }
        do {
            try p.run()
            proc = p
            launchedAt = Date()
        } catch {
            onStatus?("Couldn't start the fishing engine: \(error.localizedDescription)")
        }
    }

    private func exited(_ code: Int32) {
        closeSocket()
        onExit?(code)
        if quitting { return }
        if code == 3 {           // the older CH Fishing (vA) is running - it owns the data until it's closed
            // (the engine only looks at the process list, so waiting here never pops the vA window up)
            onStatus?("Quit CH Fishing (Alpha) first - then the Beta starts by itself.")
            DispatchQueue.main.asyncAfter(deadline: .now() + 5) { [weak self] in self?.restart() }
            return
        }
        if code == 6 {           // another of this app's engines is still running: stop it, start again
            onStatus?("Closing an older fishing engine…")
            io.async { [weak self] in
                Engine.stopLeftovers(except: self?.proc?.processIdentifier ?? 0)
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self?.restart() }
            }
            return
        }
        if code == 5 {           // its Qt package is missing from the shared Python setup
            onStatus?("The fishing engine is missing a package. Delete ~/Library/Application Support/CH Trucking/venv "
                      + "and open the Beta again (it sets it up again).")
            return
        }
        Logs.crash("the fishing engine stopped (code \(code))", details: Logs.tail("engine.log", lines: 30))
        restarts = restarts.filter { Date().timeIntervalSince($0) < 300 } + [Date()]
        let wait = min(60.0, pow(2.0, Double(restarts.count)))
        onStatus?("The fishing engine stopped (code \(code)) - starting it again in \(Int(wait)) s. "
                  + "Details: logs/engine.log")
        DispatchQueue.main.asyncAfter(deadline: .now() + wait) { [weak self] in self?.restart() }
    }

    private func restart() {
        guard !quitting, proc?.isRunning != true else { return }
        start()
    }

    /// Asks the engine to save and quit; calls done when it has (or after a time limit).
    func quit(done: @escaping () -> Void) {
        quitting = true
        guard let p = proc, p.isRunning else { done(); return }
        send(["cmd": "quit"])
        DispatchQueue.global().async {
            let end = Date().addingTimeInterval(15)                 // it sends your data to the website first
            while p.isRunning && Date() < end { usleep(100_000) }
            if p.isRunning {                                        // stuck: stop it - never leave it running
                Logs.crash("the fishing engine didn't quit in 15 s - stopped it",
                           details: Logs.tail("engine.log", lines: 20))
                p.terminate()
                let end2 = Date().addingTimeInterval(3)
                while p.isRunning && Date() < end2 { usleep(100_000) }
                if p.isRunning { kill(p.processIdentifier, SIGKILL) }
            }
            DispatchQueue.main.async { done() }
        }
    }

    // ------------------------------------------------------------------ socket
    private func connectLoop() {
        // the first start can take minutes (it sets up its Python packages once)
        let end = Date().addingTimeInterval(20 * 60)
        while Date() < end && !quitting {
            if let p = proc, !p.isRunning { return }
            let s = socket(AF_UNIX, SOCK_STREAM, 0)
            if s >= 0 {
                var on: Int32 = 1
                setsockopt(s, SOL_SOCKET, SO_NOSIGPIPE, &on, socklen_t(MemoryLayout<Int32>.size))
                var addr = sockaddr_un()
                addr.sun_family = sa_family_t(AF_UNIX)
                let bytes = Array(sockPath.utf8)
                let cap = MemoryLayout.size(ofValue: addr.sun_path)
                guard bytes.count < cap else { close(s); onStatusMain("Socket path too long"); return }
                withUnsafeMutableBytes(of: &addr.sun_path) { raw in
                    for (i, b) in bytes.enumerated() { raw[i] = b }
                    raw[bytes.count] = 0
                }
                addr.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
                let r = withUnsafePointer(to: &addr) {
                    $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                        Darwin.connect(s, $0, socklen_t(MemoryLayout<sockaddr_un>.size))
                    }
                }
                if r == 0 {
                    fd = s
                    readLoop(s)
                    return
                }
                close(s)
            }
            if Date().timeIntervalSince(launchedAt) > 8 {
                onStatusMain("Setting up the fishing engine… (the first start can take a few minutes)")
            }
            usleep(400_000)
        }
    }

    private func readLoop(_ s: Int32) {
        var buf = Data()
        var chunk = [UInt8](repeating: 0, count: 65536)
        while true {
            let n = read(s, &chunk, chunk.count)
            if n <= 0 { break }
            buf.append(contentsOf: chunk[0..<n])
            if buf.count > 1_000_000 { buf.removeAll() }
            while let nl = buf.firstIndex(of: 0x0A) {
                let line = buf.subdata(in: buf.startIndex..<nl)
                buf.removeSubrange(buf.startIndex...nl)
                if let obj = try? JSONSerialization.jsonObject(with: line) as? [String: Any] {
                    DispatchQueue.main.async { [weak self] in self?.onMessage?(obj) }
                }
            }
        }
        DispatchQueue.main.async { [weak self] in self?.closeSocket() }
        // engine still running but the connection dropped: connect again
        if !quitting, proc?.isRunning == true {
            usleep(500_000)
            connectLoop()
        }
    }

    private func closeSocket() {
        if fd >= 0 { close(fd); fd = -1 }
    }

    func send(_ obj: [String: Any]) {
        guard let d = try? JSONSerialization.data(withJSONObject: obj) else { return }
        var out = d
        out.append(0x0A)
        wq.async { [weak self] in
            guard let self = self, self.fd >= 0 else { return }
            out.withUnsafeBytes { raw in
                var off = 0
                while off < raw.count {
                    let n = write(self.fd, raw.baseAddress!.advanced(by: off), raw.count - off)
                    if n <= 0 { break }
                    off += n
                }
            }
        }
    }

    private func onStatusMain(_ s: String) {
        DispatchQueue.main.async { [weak self] in self?.onStatus?(s) }
    }
}
