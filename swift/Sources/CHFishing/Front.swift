import AppKit
import CoreGraphics

/// What's in front, and where Roblox is (screen coordinates: top-left origin, as the engine uses).
enum Front {
    static func frontApp() -> NSRunningApplication? { NSWorkspace.shared.frontmostApplication }

    static func robloxInFront() -> Bool {
        (frontApp()?.localizedName ?? "").lowercased().contains("roblox")
    }

    /// The biggest on-screen Roblox window (top-left origin), or nil.
    static func robloxWindow() -> CGRect? {
        guard let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
                as? [[String: Any]] else { return nil }
        var best: CGRect? = nil
        for w in list {
            let owner = (w[kCGWindowOwnerName as String] as? String ?? "").lowercased()
            guard owner.contains("roblox"), (w[kCGWindowLayer as String] as? Int ?? 1) == 0,
                  let b = w[kCGWindowBounds as String] as? [String: Any],
                  let r = CGRect(dictionaryRepresentation: b as CFDictionary), r.width > 200, r.height > 150
            else { continue }
            if best == nil || r.width * r.height > best!.width * best!.height { best = r }
        }
        return best
    }

    /// Roblox covering a whole screen (its own full-screen Space).
    static func robloxFullscreen() -> Bool {
        guard let r = robloxWindow() else { return false }
        return NSScreen.screens.contains { abs($0.frame.width - r.width) <= 2 && r.height >= $0.frame.height - 2 }
    }

    /// Top-left-origin rect -> AppKit (bottom-left origin) rect.
    static func toCocoa(_ r: CGRect) -> NSRect {
        let h = NSScreen.screens.first?.frame.height ?? r.maxY
        return NSRect(x: r.minX, y: h - r.minY - r.height, width: r.width, height: r.height)
    }

    /// AppKit rect -> top-left-origin rect.
    static func toTopLeft(_ r: NSRect) -> CGRect {
        let h = NSScreen.screens.first?.frame.height ?? r.maxY
        return CGRect(x: r.minX, y: h - r.maxY, width: r.width, height: r.height)
    }

    /// The screen Roblox is on (else the main one).
    static func gameScreen() -> NSScreen? {
        if let r = robloxWindow() {
            let c = toCocoa(r)
            let mid = NSPoint(x: c.midX, y: c.midY)
            if let s = NSScreen.screens.first(where: { $0.frame.contains(mid) }) { return s }
        }
        return NSScreen.main ?? NSScreen.screens.first
    }
}
