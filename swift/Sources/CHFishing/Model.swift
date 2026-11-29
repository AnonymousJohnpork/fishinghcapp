import AppKit
import Combine

/// Version and paths of this app.
enum AppInfo {
    static var version: String {
        (Bundle.main.object(forInfoDictionaryKey: "CHVersion") as? String) ?? "vB0.0.00"
    }
    static var dataDir: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
        return base.appendingPathComponent("CH Trucking", isDirectory: true)   // shared with the vA app
    }
    static var engineDir: URL {
        Bundle.main.resourceURL!.appendingPathComponent("engine", isDirectory: true)
    }
    static var logFile: URL {
        FileManager.default.urls(for: .libraryDirectory, in: .userDomainMask).first!
            .appendingPathComponent("Logs/CH Fishing Beta.log")
    }
}

/// "vB1.0.00" / "vB1.0.00.2" -> [1, 0, 0, 2]; nil if it isn't a vB version.
func parseVersion(_ v: String, prefix: String = "vB") -> [Int]? {
    guard v.hasPrefix(prefix) else { return nil }
    let parts = v.dropFirst(prefix.count).split(separator: ".").map { Int($0) }
    guard parts.count == 3 || parts.count == 4, parts.allSatisfy({ $0 != nil }) else { return nil }
    var n = parts.map { $0! }
    if n.count == 3 { n.append(0) }
    return n
}

func isNewer(_ a: String, than b: String) -> Bool {
    guard let x = parseVersion(a), let y = parseVersion(b) else { return false }
    return y.lexicographicallyPrecedes(x)
}

/// "vB1.0.00.2" -> "vB1.0.00.2 (Patch Note #2)"
func versionLabel(_ v: String) -> String {
    let p = v.split(separator: ".")
    return p.count == 4 ? "\(v) (Patch Note #\(p[3]))" : v
}

func colorFromHex(_ s: String) -> NSColor {
    var h = s.trimmingCharacters(in: .whitespaces)
    if h.hasPrefix("#") { h.removeFirst() }
    guard h.count == 6, let n = UInt32(h, radix: 16) else { return .white }
    return NSColor(srgbRed: CGFloat((n >> 16) & 0xff) / 255, green: CGFloat((n >> 8) & 0xff) / 255,
                   blue: CGFloat(n & 0xff) / 255, alpha: 1)
}

/// What the panel shows - filled from the engine's state messages.
final class Model: ObservableObject {
    @Published var title = "Starting…"
    @Published var big = ""
    @Published var status = "Opening the fishing engine…"
    @Published var code = ""
    @Published var tension: Double = 0
    @Published var mood: String? = nil
    @Published var running = false
    @Published var manual = false
    @Published var startKey = "F10"
    @Published var stopKey = "F12"
    @Published var connected = false
    @Published var warning = ""                      // shown instead of the status (e.g. a missing permission)
    var codes: [String: Int] = [:]                   // app hotkeys: action -> macOS key code
    var hidden = false
    var fullOpen = false
    @Published var cfg: [String: Any] = [:]
    var overlay: [String: Any]? = nil
    var lastState = Date.distantPast

    func apply(_ m: [String: Any]) {
        lastState = Date()
        if let v = m["title"] as? String, v != title { title = v }
        if let v = m["big"] as? String, v != big { big = v }
        if let v = m["status"] as? String, v != status { status = v }
        if let v = m["code"] as? String, v != code { code = v }
        if let v = (m["tension"] as? NSNumber)?.doubleValue { tension = v }
        let md = m["mood"] as? String
        if md != mood { mood = md }
        if let v = m["running"] as? Bool, v != running { running = v }
        if let v = m["manual"] as? Bool, v != manual { manual = v }
        if let k = m["keys"] as? [String: Any] {
            if let s = k["start"] as? String, s != startKey { startKey = s }
            if let s = k["stop"] as? String, s != stopKey { stopKey = s }
        }
        if let c = m["codes"] as? [String: Any] {
            codes = c.compactMapValues { ($0 as? NSNumber)?.intValue }
        }
        hidden = (m["hidden"] as? Bool) ?? false
        fullOpen = (m["full_open"] as? Bool) ?? false
        if let c = m["cfg"] as? [String: Any], !NSDictionary(dictionary: c).isEqual(to: cfg) { cfg = c }
        overlay = m["overlay"] as? [String: Any]
        if !connected { connected = true }
    }

    func cfgBool(_ k: String, _ def: Bool) -> Bool { (cfg[k] as? Bool) ?? def }
    func cfgString(_ k: String, _ def: String) -> String { (cfg[k] as? String) ?? def }
}
