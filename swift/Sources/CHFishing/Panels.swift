import AppKit
import SwiftUI

/// A floating panel that macOS allows on top of a full-screen game: non-activating (clicking it doesn't take you
/// out of Roblox), on every Space, never hidden when another app is active.
final class FloatingPanel: NSPanel {
    init(clickThrough: Bool) {
        super.init(contentRect: NSRect(x: 0, y: 0, width: 340, height: 168),
                   styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        isFloatingPanel = true
        level = .popUpMenu                                   // above a full-screen game
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        hidesOnDeactivate = false
        becomesKeyOnlyIfNeeded = true
        isOpaque = false
        backgroundColor = .clear
        hasShadow = !clickThrough
        ignoresMouseEvents = clickThrough
        isMovable = false
        isReleasedWhenClosed = false
        animationBehavior = .none
    }

    override var canBecomeKey: Bool { !ignoresMouseEvents }
    override var canBecomeMain: Bool { false }

    /// Show without activating this app (Roblox keeps the keyboard).
    func showQuietly() {
        if !isVisible { orderFrontRegardless() }
    }

    func reassert() {
        level = .popUpMenu
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        if isVisible && !isOnActiveSpace { orderFrontRegardless() }
    }
}

// ---------------------------------------------------------------------------------------------- the small panel
struct PillStyle: ButtonStyle {
    let color: Color
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 11, weight: .semibold))
            .lineLimit(1)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 5)
            .background(RoundedRectangle(cornerRadius: 7).fill(color.opacity(configuration.isPressed ? 0.55 : 0.9)))
            .foregroundColor(.white)
    }
}

/// The tension bar's motion, shared by the small panel and the on-screen statistics.
/// Built like the vA app's smooth bar (60 frames a second, a critically damped spring, colours that fade, a calmer
/// colour must hold a moment), and better:
///   - fed every tension reading as it's taken (up to 60 a second), not the 10-a-second panel updates
///   - "smart": each reading carries the time it was taken, and the bar leads by how fast the tension is moving,
///     so it shows where the tension is NOW instead of trailing behind (capped, and dropped when readings stop)
///   - the spring's own lag is covered by the same lead, so it's quicker without overshooting
///   - sleeps when there's nothing to move
final class TensionSmoother: ObservableObject {
    static let green = NSColor(srgbRed: 0.30, green: 0.76, blue: 0.54, alpha: 1)     // #4cc38a, like the vA app
    static let orange = NSColor(srgbRed: 0.94, green: 0.57, blue: 0.23, alpha: 1)
    static let red = NSColor(srgbRed: 0.90, green: 0.33, blue: 0.29, alpha: 1)

    @Published private(set) var shown: Double = 0
    @Published private(set) var color: NSColor = TensionSmoother.green
    private(set) var on = false
    var onFrame: (() -> Void)?

    private var value = 0.0, at = 0.0                 // the newest reading and when it was taken (epoch s)
    private var slope = 0.0                           // tension per second (smoothed)
    private var vel = 0.0                             // the spring's speed
    private var mood = "reel", moodSince = 0.0
    private var target: NSColor = TensionSmoother.green
    private var timer: Timer?
    private var last = 0.0
    let stiffness = 34.0                              // vA app: 30

    /// A reading from the engine. `on` false = the fight is over (the bar goes back to empty).
    func feed(on: Bool, value v: Double, mood m: String?, at t: Double) {
        let v = max(0, min(1, v))
        if on && self.on && t > at {
            let dt = t - at
            if dt < 0.25 {
                let s = max(-4, min(4, (v - value) / dt))
                slope = slope * 0.45 + s * 0.55
            } else {
                slope = 0
            }
        } else {
            slope = 0
        }
        self.on = on
        value = on ? v : 0
        at = t
        setMood(on ? (m ?? "reel") : "reel", force: !on)
        wake()
    }

    /// Where the tension is now: the newest reading, moved on by how fast it's going for as long as the reading
    /// has been on its way (plus the spring's lag). Never further than 6% past the reading, nothing when stale.
    func aimed(now: Double) -> Double {
        guard on else { return 0 }
        let age = now - at
        if age > 0.25 { return value }                  // readings stopped coming: hold the last one
        let lead = max(0, min(0.09, age)) + 1.0 / stiffness
        return max(0, min(1, value + max(-0.06, min(0.06, slope * lead))))
    }

    private func setMood(_ m: String, force: Bool = false) {
        let m = ["reel", "warn", "run"].contains(m) ? m : "reel"
        let now = ProcessInfo.processInfo.systemUptime
        let rank = ["reel": 0, "warn": 1, "run": 2]
        // danger shows at once; a calmer colour has to hold for a moment so one odd frame can't flicker
        if !force && m != mood && rank[m]! < rank[mood]! && now - moodSince < 0.25 { return }
        if m != mood { mood = m; moodSince = now }
    }

    private func wake() {
        guard timer == nil else { return }
        last = ProcessInfo.processInfo.systemUptime
        let t = Timer(timeInterval: 1.0 / 60.0, repeats: true) { [weak self] _ in self?.frame() }
        t.tolerance = 0
        RunLoop.main.add(t, forMode: .common)
        timer = t
    }

    private func frame() {
        let up = ProcessInfo.processInfo.systemUptime
        let dt = min(0.1, max(0.001, up - last))
        last = up
        let goal = aimed(now: Date().timeIntervalSince1970)
        // critically damped spring (small steps: stays stable if a frame comes late)
        var x = shown, v = vel
        let steps = Int(dt / 0.004) + 1, h = dt / Double(steps), w = stiffness
        for _ in 0..<steps {
            let a = -w * w * (x - goal) - 2 * w * v
            v += a * h
            x += v * h
        }
        if abs(x - goal) < 0.0005 && abs(v) < 0.001 { x = goal; v = 0 }
        vel = v
        let newShown = max(0, min(1, x))
        // colour: the game's mood, orange near the red line; fades over ~0.18 s
        target = mood == "run" ? TensionSmoother.red : (mood == "warn" || newShown > 0.75) ? TensionSmoother.orange
            : TensionSmoother.green
        let k = 1 - pow(0.001, dt / 0.18)
        let c = color.usingColorSpace(.sRGB) ?? color, g = target.usingColorSpace(.sRGB) ?? target
        let mixed = NSColor(srgbRed: c.redComponent + (g.redComponent - c.redComponent) * k,
                            green: c.greenComponent + (g.greenComponent - c.greenComponent) * k,
                            blue: c.blueComponent + (g.blueComponent - c.blueComponent) * k, alpha: 1)
        let still = v == 0 && abs(g.redComponent - mixed.redComponent) < 0.002
            && abs(g.greenComponent - mixed.greenComponent) < 0.002 && abs(g.blueComponent - mixed.blueComponent) < 0.002
        if newShown != shown { shown = newShown }
        color = still ? g : mixed
        onFrame?()
        if still && !on && shown == 0 {                 // nothing left to move: sleep until the next reading
            timer?.invalidate()
            timer = nil
        }
    }
}

struct TensionBar: View {
    @ObservedObject var smoother: TensionSmoother
    var body: some View {
        GeometryReader { g in
            ZStack(alignment: .leading) {
                Capsule().fill(Color.white.opacity(0.10))
                Capsule()
                    .fill(LinearGradient(colors: [Color(nsColor: TensionSmoother.green), Color(nsColor: smoother.color)],
                                         startPoint: .leading, endPoint: .trailing))
                    .frame(width: max(0, min(1, smoother.shown)) * g.size.width)
                Rectangle()                              // the game's red line (where the fish gets away)
                    .fill(Color(nsColor: TensionSmoother.red))
                    .frame(width: 2)
                    .offset(x: g.size.width * 0.965 - 1)
            }
        }
    }
}

struct MiniView: View {
    @ObservedObject var model: Model
    let bar: TensionSmoother
    let act: (String) -> Void
    let size: CGFloat

    var body: some View {
        VStack(alignment: .leading, spacing: 4 * size) {
            if !model.code.isEmpty {
                Text(model.code).font(.system(size: 10 * size)).foregroundColor(.gray).lineLimit(1)
            }
            HStack(alignment: .firstTextBaseline) {
                Text(model.title).font(.system(size: 13 * size, weight: .semibold)).lineLimit(1)
                Spacer(minLength: 4)
                Text(model.big).font(.system(size: 15 * size, weight: .bold)).monospacedDigit().lineLimit(1)
            }
            Text(model.warning.isEmpty ? model.status : model.warning).font(.system(size: 11 * size))
                .foregroundColor(model.warning.isEmpty ? .gray : Color(nsColor: TensionSmoother.orange)).lineLimit(2)
                .frame(maxWidth: .infinity, alignment: .leading)
            TensionBar(smoother: bar).frame(height: 7)
            HStack(spacing: 6) {
                Button("Start (\(model.startKey))") { act("start") }.buttonStyle(PillStyle(color: Color(red: 0.18, green: 0.62, blue: 0.40)))
                Button("Stop (\(model.stopKey))") { act("stop") }.buttonStyle(PillStyle(color: Color(red: 0.75, green: 0.25, blue: 0.27)))
            }
            HStack(spacing: 6) {
                Button(model.manual ? "Auto" : "Manual") { act("manual") }.buttonStyle(PillStyle(color: Color.white.opacity(0.16)))
                Button("⤢ Full") { act("show_full") }.buttonStyle(PillStyle(color: Color.white.opacity(0.16)))
                Button("Hide") { act("hide") }.buttonStyle(PillStyle(color: Color.white.opacity(0.16)))
            }
        }
        .foregroundColor(.white)
        .padding(10)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(RoundedRectangle(cornerRadius: 12).fill(Color(red: 0.08, green: 0.09, blue: 0.11).opacity(0.95)))
        .overlay(RoundedRectangle(cornerRadius: 12).stroke(Color.white.opacity(0.09), lineWidth: 1))
        .environment(\.colorScheme, .dark)
    }
}

// ---------------------------------------------------------------------------------- on-screen statistics
/// White text with a dark outline (reads on any scenery) and a small tension bar; click-through.
final class OverlayView: NSView {
    var lines: [(String, NSColor)] = []
    var tension: Double? = nil                       // nil = no tension bar in the statistics
    var mood: String? = nil
    var bar: TensionSmoother? = nil                  // the smooth reading (the engine's value is the fallback)
    var px: CGFloat = 14
    var backdrop = false

    override var isFlipped: Bool { true }
    override var isOpaque: Bool { false }

    override func draw(_ dirtyRect: NSRect) {
        NSColor.clear.setFill()
        dirtyRect.fill()
        if backdrop {
            NSColor(white: 0, alpha: 0.38).setFill()
            NSBezierPath(roundedRect: bounds, xRadius: 8, yRadius: 8).fill()
        }
        let font = NSFont.systemFont(ofSize: px, weight: .semibold)
        var y: CGFloat = 8
        for (t, c) in lines {
            // a dark outline first (stroke only, drawn outside the letters), then the coloured letters on top
            let outline: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: NSColor.clear,
                                                          .strokeColor: NSColor(white: 0, alpha: 0.85), .strokeWidth: 5.0]
            let fill: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: c]
            (t as NSString).draw(at: NSPoint(x: 8, y: y), withAttributes: outline)
            (t as NSString).draw(at: NSPoint(x: 8, y: y), withAttributes: fill)
            y += px * 1.55
        }
        if let t0 = tension {
            let smooth = bar.map { $0.on || $0.shown > 0 } ?? false
            let t = smooth ? bar!.shown : t0
            let w = bounds.width - 16
            let r = NSRect(x: 8, y: y + 2, width: w, height: max(5, px * 0.45))
            NSColor(white: 0, alpha: 0.55).setFill()
            NSBezierPath(roundedRect: r, xRadius: r.height / 2, yRadius: r.height / 2).fill()
            let col: NSColor = smooth ? bar!.color : mood == "run" ? TensionSmoother.red
                : (mood == "warn" || t > 0.75) ? TensionSmoother.orange : TensionSmoother.green
            col.setFill()
            let f = NSRect(x: r.minX, y: r.minY, width: w * CGFloat(max(0, min(1, t))), height: r.height)
            NSBezierPath(roundedRect: f, xRadius: r.height / 2, yRadius: r.height / 2).fill()
        }
    }

    func setContent(_ d: [String: Any]) {
        lines = ((d["lines"] as? [[Any]]) ?? []).compactMap { pair in
            guard pair.count == 2, let t = pair[0] as? String else { return nil }
            return (t, colorFromHex((pair[1] as? String) ?? "#ffffff"))
        }
        tension = (d["tension"] as? NSNumber)?.doubleValue
        mood = d["mood"] as? String
        if let p = (d["px"] as? NSNumber)?.doubleValue { px = CGFloat(p) }
        backdrop = (d["backdrop"] as? Bool) ?? false
        needsDisplay = true
    }
}

/// Renders a view to PNG (automatic build check screenshots).
func snapshot(_ view: NSView, to url: URL) -> Bool {
    view.layoutSubtreeIfNeeded()
    guard let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return false }
    view.cacheDisplay(in: view.bounds, to: rep)
    guard let png = rep.representation(using: .png, properties: [:]) else { return false }
    return (try? png.write(to: url)) != nil
}
