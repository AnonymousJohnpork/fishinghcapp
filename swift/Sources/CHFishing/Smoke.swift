import AppKit
import SwiftUI

/// Automatic build checks (CI):
///   CH_SMOKE=1  no engine: draws the panel / statistics / settings to PNGs and checks the native parts
///   CH_SMOKE=2  with the real engine (CH_ENGINE_PYTHON): live state over the socket, a setting round trip, quit
enum Smoke {
    static var passed = 0, failed = 0

    static func check(_ name: String, _ ok: Bool) {
        if ok { passed += 1 } else { failed += 1 }
        print((ok ? "PASS " : "FAIL ") + name)
        fflush(stdout)
    }

    static func out(_ name: String) -> URL {
        let dir = URL(fileURLWithPath: ProcessInfo.processInfo.environment["CH_SMOKE_OUT"] ?? "beta-preview")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir.appendingPathComponent(name)
    }

    static func finish() -> Never {
        print("\n\(passed) passed, \(failed) failed")
        fflush(stdout)
        exit(failed == 0 ? 0 : 1)
    }

    static let sample: [String: Any] = [
        "type": "state", "title": "Reeling in", "big": "12 caught", "status": "Holding the tension at 48%",
        "code": "Code P7PXE-WN97J", "tension": 0.48, "mood": NSNull(), "running": true, "manual": false,
        "keys": ["start": "F10", "stop": "F12"], "hidden": false, "full_open": false,
        "cfg": ["mini_on_roblox": true, "mini_pos": "Top right", "mini_size": "Medium", "overlay_on": true],
        "overlay": ["lines": [["12 fish · 31/h · 23m", "#ffffff"], ["Kept 3 · Dropped 8 · Away 1", "#d7dbe2"],
                              ["Next keeper ~6 min (9% a catch)", "#7be3ad"]],
                    "tension": 0.48, "px": 14, "backdrop": false, "rect": [40, 300, 294, 98]]]

    static func run(_ d: AppDelegate, mode: String) {
        if mode == "2" { return runLive(d) }
        // versions
        check("vB versions read and compared (patch notes after their version)",
              parseVersion("vB1.0.00") == [1, 0, 0, 0] && parseVersion("vB1.0.00.2") == [1, 0, 0, 2]
              && parseVersion("vA1.6.18") == nil && isNewer("vB1.0.01", than: "vB1.0.00")
              && isNewer("vB1.0.00.1", than: "vB1.0.00") && !isNewer("vB1.0.00", than: "vB1.0.00.1")
              && isNewer("vB1.1.00", than: "vB1.0.99"))
        check("patch-note label", versionLabel("vB1.0.00.2") == "vB1.0.00.2 (Patch Note #2)"
              && versionLabel("vB1.0.00") == "vB1.0.00")
        check("this build knows its version", parseVersion(AppInfo.version) != nil)
        // Keychain (a separate test entry, removed again)
        Keychain.service = "CH Fishing Smoke Test"
        let kOK = Keychain.set("telegram_token", "123:abc") && Keychain.get("telegram_token") == "123:abc"
            && Keychain.set("telegram_token", "") && Keychain.get("telegram_token") == nil
        check("Keychain: save, read, remove", kOK)
        Keychain.service = "CH Fishing"
        // coordinates
        let r = CGRect(x: 40, y: 300, width: 294, height: 98)
        check("screen coordinates convert both ways", Front.toTopLeft(Front.toCocoa(r)) == r)
        // state + windows
        d.model.apply(sample)
        check("engine state fills the panel", d.model.title == "Reeling in" && d.model.big == "12 caught"
              && abs(d.model.tension - 0.48) < 0.001 && d.model.connected)
        // smooth tension bar: leads by the tension's speed, capped; holds when readings stop; empty when off
        let sm = TensionSmoother(), t0 = Date().timeIntervalSince1970
        sm.feed(on: true, value: 0.2, mood: nil, at: t0)
        sm.feed(on: true, value: 0.4, mood: "reel", at: t0 + 0.05)
        let lead = sm.aimed(now: t0 + 0.05)
        check("tension bar leads a rising reading a little (\(lead))", lead > 0.4 && lead <= 0.4601)
        check("tension bar holds the last reading when they stop", abs(sm.aimed(now: t0 + 1) - 0.4) < 1e-9)
        sm.feed(on: false, value: 0, mood: nil, at: t0 + 0.1)
        check("tension bar empties when the fight ends", sm.aimed(now: t0 + 0.1) == 0)
        // hotkeys: function keys are registered with macOS, letter keys never are
        let hk = HotKeys()
        hk.set(["start": 109, "stop": 111, "hide": 101, "record": 100])
        check("hotkeys F10 / F12 / F9 / F8 registered with macOS (\(hk.registered))", hk.registered.count == 4)
        hk.set(["start": 5, "stop": 111])
        check("a letter key is never registered (typing keeps working)", hk.registered == ["stop": 111])
        hk.clear()
        // logs folder: a line written can be read back; the loading window shows and hides
        Logs.write("smoke-test.log", "hello from the build check")
        check("logs folder: write and read back", Logs.tail("smoke-test.log", lines: 2).contains("hello from the build check"))
        try? FileManager.default.removeItem(at: Logs.url("smoke-test.log"))
        d.loading.show("Starting the fishing engine…", detail: "Setting up (first start only)")
        check("loading window shows while starting", d.loading.isVisible)
        d.buildPanels()
        d.bar.feed(on: true, value: 0.48, mood: nil, at: Date().timeIntervalSince1970)
        check("small panel is a non-activating floating panel over full-screen apps",
              d.panel.styleMask.contains(.nonactivatingPanel) && d.panel.collectionBehavior.contains(.fullScreenAuxiliary)
              && d.panel.collectionBehavior.contains(.canJoinAllSpaces) && !d.panel.hidesOnDeactivate
              && d.panel.level == .popUpMenu)
        check("statistics are click-through", d.overlay.ignoresMouseEvents && !d.overlay.canBecomeKey)
        d.placePanel(force: true)
        check("panel sized from settings (Medium 340x168)", d.panel.frame.size == NSSize(width: 340, height: 168))
        d.model.cfg["mini_size"] = "Large"
        d.placePanel(force: true)
        check("panel size follows the setting (Large 400x196)", d.panel.frame.size == NSSize(width: 400, height: 196))
        d.model.cfg["mini_size"] = "Medium"
        d.placePanel(force: true)
        d.panel.orderFrontRegardless()
        d.updateOverlay()
        check("statistics shown where the engine placed them", d.overlay.isVisible && d.overlay.frame.width == 294)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) {
            check("tension bar glided to the reading (\(d.bar.shown))", abs(d.bar.shown - 0.48) < 0.03)
            check("panel screenshot", snapshot(d.panel.contentView!, to: out("beta-panel.png")))
            let lv = NSHostingView(rootView: LoadingView(m: d.loading.model, quit: {}))
            lv.frame = NSRect(x: 0, y: 0, width: 320, height: 240)
            check("loading window screenshot", snapshot(lv, to: out("beta-loading.png")))
            d.loading.hide()
            // the overlay is transparent: draw it on a dark sample backdrop for the screenshot
            let bg = NSView(frame: NSRect(x: 0, y: 0, width: 320, height: 120))
            bg.wantsLayer = true
            bg.layer?.backgroundColor = NSColor(srgbRed: 0.25, green: 0.35, blue: 0.45, alpha: 1).cgColor
            let ov = OverlayView(frame: NSRect(x: 10, y: 10, width: 294, height: 98))
            ov.setContent(sample["overlay"] as! [String: Any])
            bg.addSubview(ov)
            check("statistics screenshot", snapshot(bg, to: out("beta-overlay.png")))
            let sv = NSHostingView(rootView: SettingsView(model: d.model, set: { _, _ in }, saveToken: { _ in true },
                                                          openFull: {}))
            sv.frame = NSRect(x: 0, y: 0, width: 460, height: 640)
            let w = NSWindow(contentRect: sv.frame, styleMask: [.titled], backing: .buffered, defer: false)
            w.contentView = sv
            w.orderFrontRegardless()
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
                check("settings screenshot", snapshot(sv, to: out("beta-settings.png")))
                finish()
            }
        }
    }

    /// With the real engine: hello, live state, a setting round trip, a clean quit.
    static func runLive(_ d: AppDelegate) {
        d.buildPanels()
        d.startEngine(sock: ProcessInfo.processInfo.environment["CH_SMOKE_SOCK"])
        var waited = 0.0
        Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { t in
            waited += 0.5
            if d.model.connected && Date().timeIntervalSince(d.model.lastState) < 2 {
                t.invalidate()
                check("engine started and sends live state", !d.model.title.isEmpty)
                check("engine sends the hotkey codes (\(d.model.codes))", d.model.codes["start"] == 109
                      && d.model.codes["stop"] == 111 && d.model.codes["hide"] == 101)
                d.setCfg("mini_pos", "Bottom left")
                DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
                    check("setting sent to the engine and confirmed back", d.model.cfgString("mini_pos", "") == "Bottom left")
                    d.placePanel(force: true)
                    d.panel.orderFrontRegardless()
                    DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
                        check("panel screenshot with live engine state",
                              snapshot(d.panel.contentView!, to: out("beta-panel-live.png")))
                        d.setCfg("mini_pos", "Top right")
                        let t0 = Date()
                        d.engine.quit {
                            check("engine saved and quit when asked", Date().timeIntervalSince(t0) < 25
                                  && d.engine.proc?.isRunning != true)
                            finish()
                        }
                    }
                }
            } else if waited > 120 {
                t.invalidate()
                check("engine started and sends live state (waited 120 s; last status: \(d.model.status))", false)
                finish()
            }
        }
    }
}
