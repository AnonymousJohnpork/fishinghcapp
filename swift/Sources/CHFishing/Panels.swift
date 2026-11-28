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

struct TensionBar: View {
    let value: Double
    let mood: String?
    var color: Color {
        if mood == "run" { return Color(red: 0.94, green: 0.33, blue: 0.33) }
        if mood == "warn" || value > 0.75 { return Color(red: 0.94, green: 0.57, blue: 0.23) }
        return Color(red: 0.36, green: 0.82, blue: 0.55)
    }
    var body: some View {
        GeometryReader { g in
            ZStack(alignment: .leading) {
                Capsule().fill(Color.white.opacity(0.10))
                Capsule().fill(color).frame(width: max(0, min(1, value)) * g.size.width)
            }
        }
        .animation(.linear(duration: 0.12), value: value)
    }
}

struct MiniView: View {
    @ObservedObject var model: Model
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
            Text(model.status).font(.system(size: 11 * size)).foregroundColor(.gray).lineLimit(2)
                .frame(maxWidth: .infinity, alignment: .leading)
            TensionBar(value: model.tension, mood: model.mood).frame(height: 7)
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
    var tension: Double? = nil
    var mood: String? = nil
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
        if let t = tension {
            let w = bounds.width - 16
            let r = NSRect(x: 8, y: y + 2, width: w, height: max(5, px * 0.45))
            NSColor(white: 0, alpha: 0.55).setFill()
            NSBezierPath(roundedRect: r, xRadius: r.height / 2, yRadius: r.height / 2).fill()
            let col: NSColor = mood == "run" ? NSColor(srgbRed: 0.94, green: 0.33, blue: 0.33, alpha: 1)
                : (mood == "warn" || t > 0.75) ? NSColor(srgbRed: 0.94, green: 0.57, blue: 0.23, alpha: 1)
                : NSColor(srgbRed: 0.36, green: 0.82, blue: 0.55, alpha: 1)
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
