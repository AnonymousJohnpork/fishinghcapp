import AppKit
import SwiftUI

final class AppDelegate: NSObject, NSApplicationDelegate {
    let model = Model()
    let bar = TensionSmoother()                      // the smooth tension bar (panel + statistics)
    let hotKeys = HotKeys()
    let loading = LoadingWindow()
    var quitAsked = false
    var activity: NSObjectProtocol?
    var lastAXCheck = Date.distantPast
    var engine: Engine!
    var updater = Updater()
    var panel: FloatingPanel!
    var overlay: FloatingPanel!
    let overlayView = OverlayView()
    var statusItem: NSStatusItem?
    var settingsWindow: NSWindow?
    var timer: Timer?
    var outOfDock = false
    var userHidden = false
    var secretsSynced = false
    var firstConnect = true
    var lastRects: [[Double]] = []
    var panelSize = ""

    // ------------------------------------------------------------------ start / quit
    func applicationDidFinishLaunching(_ n: Notification) {
        let env = ProcessInfo.processInfo.environment
        if let mode = env["CH_SMOKE"], !mode.isEmpty {
            Smoke.run(self, mode: mode)
            return
        }
        if Installer.offerMove() { NSApp.terminate(nil); return }
        Logs.installCrashLog()
        noteInstalledVersion()
        loading.onQuit = { [weak self] in self?.forceQuit() }
        loading.show("Starting the fishing engine…")
        // no App Nap while open: the bar animation and the hotkeys must stay on time with Roblox in front
        activity = ProcessInfo.processInfo.beginActivity(options: [.userInitiated, .latencyCritical],
                                                         reason: "Showing the fishing panel and handling your keys")
        hotKeys.onPress = { [weak self] a in self?.hotkey(a) }
        checkAccessibility(prompt: true)
        buildMenu()
        buildStatusItem()
        buildPanels()
        startEngine()
        timer = Timer.scheduledTimer(withTimeInterval: 0.4, repeats: true) { [weak self] _ in self?.tick() }
        updater.onStatus = { [weak self] s in self?.model.status = s }
        updater.onBusy = { [weak self] s in
            guard let self = self else { return }
            if let s = s { self.loading.show(s) } else if self.model.connected { self.loading.hide() }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 8) { [weak self] in self?.updater.check(manual: false) }
        Timer.scheduledTimer(withTimeInterval: 6 * 3600, repeats: true) { [weak self] _ in
            self?.updater.check(manual: false)
        }
    }

    func startEngine(sock: String? = nil) {
        engine = Engine(sockPath: sock)
        engine.onMessage = { [weak self] m in self?.handle(m) }
        engine.onStatus = { [weak self] s in
            self?.model.status = s
            self?.model.title = "CH Fishing Beta"
            if self?.model.connected != true { self?.loading.set(detail: s) }
        }
        engine.onExit = { [weak self] _ in
            self?.model.connected = false
            self?.secretsSynced = false
        }
        engine.start()
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard let e = engine else { return .terminateNow }
        if quitAsked { forceQuit(); return .terminateNow }   // asked again while saving: quit now
        quitAsked = true
        model.status = "Saving and sending your data…"
        if loading.isVisible && loading.model.title.hasPrefix("Installing") {
            loading.set(detail: "Saving your data first…")
        } else {
            loading.show("Saving your data…", detail: "Takes a few seconds. Press Quit to close right away.")
        }
        e.quit { NSApp.reply(toApplicationShouldTerminate: true) }
        return .terminateLater
    }

    func applicationWillTerminate(_ n: Notification) {
        Logs.quitCleanly()
    }

    /// Quit right away, whatever state the engine is in (the loading window's Quit, or Quit pressed twice).
    func forceQuit() {
        engine?.forceStop()
        Logs.quitCleanly()
        exit(0)
    }

    /// After an update: one line in update.log with the version now running.
    func noteInstalledVersion() {
        let key = "lastRunVersion"
        let last = UserDefaults.standard.string(forKey: key)
        if last != AppInfo.version {
            Logs.write("update.log", last == nil ? "installed \(AppInfo.version)"
                                                 : "updated \(last!) -> \(AppInfo.version)")
            UserDefaults.standard.set(AppInfo.version, forKey: key)
        }
    }

    /// Dock icon clicked while open: the full window (all settings).
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showFull()
        return false
    }

    // ------------------------------------------------------------------ messages from the engine
    func handle(_ m: [String: Any]) {
        switch m["type"] as? String {
        case "hello":
            model.engineVersion = (m["version"] as? String) ?? ""
            secretsSynced = false
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { [weak self] in
                self?.syncSecrets()
                self?.sendHotkeys()                      // a fresh engine: tell it which keys come from here
            }
        case "bar":
            bar.feed(on: (m["on"] as? Bool) ?? false, value: (m["v"] as? NSNumber)?.doubleValue ?? 0,
                     mood: m["mood"] as? String, at: (m["at"] as? NSNumber)?.doubleValue ?? Date().timeIntervalSince1970)
        case "secret":
            guard let k = m["key"] as? String, let v = m["value"] as? String else { return }
            if !secretsSynced {
                // moving it out of the old settings file: only if the Keychain doesn't have one already
                if (Keychain.get(k) ?? "").isEmpty { Keychain.set(k, v) }
            } else {
                Keychain.set(k, v)                       // you typed a new one in the full window
            }
        case "state":
            model.apply(m)
            if loading.isVisible && !quitAsked { loading.hide() }
            if hotKeys.set(model.codes) { sendHotkeys() }
            if firstConnect {
                firstConnect = false
                if !Front.robloxInFront() { showFull() }     // like the vA app: its window on first start
            }
            updateOverlay()
        case "error":
            NSLog("engine: \(m["text"] ?? "")")
        default:
            break
        }
    }

    func syncSecrets() {
        guard engine.connected else { return }
        let works = Keychain.set("probe", "1") && Keychain.set("probe", "")
        if let v = Keychain.get("telegram_token"), !v.isEmpty {
            engine.send(["cmd": "secret", "key": "telegram_token", "value": v])
        }
        if works { engine.send(["cmd": "keychain_ok"]) }   // the engine then drops it from the settings file
        secretsSynced = true
    }

    func sendHotkeys() {
        engine?.send(["cmd": "hotkeys", "actions": Array(hotKeys.registered.keys).sorted()])
    }

    /// An app hotkey pressed (registered with macOS: every press arrives, even a quick tap).
    func hotkey(_ a: String) {
        if a == "hide" {                                 // the small panel is this app's: hide / show it here
            if userHidden || model.hidden {
                togglePanel()
            } else {
                userHidden = true
                panel.orderOut(nil)
                engine.send(["cmd": "hide_full"])
            }
            return
        }
        engine.send(["cmd": "hotkey", "action": a])
    }

    /// The engine presses keys and the reel button as this app: macOS needs Accessibility allowed for it
    /// (for CH Fishing Beta - allowing the older CH Fishing app doesn't count).
    func checkAccessibility(prompt: Bool = false) {
        lastAXCheck = Date()
        let ok: Bool
        if prompt {
            let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
            ok = AXIsProcessTrustedWithOptions(opts)
        } else {
            ok = AXIsProcessTrusted()
        }
        let w = ok ? "" : "Turn on CH Fishing Beta in System Settings → Privacy & Security → Accessibility."
        if model.warning != w { model.warning = w }
    }

    func act(_ what: String) {
        switch what {
        case "hide":
            userHidden = true
            panel.orderOut(nil)
        case "show_full":
            showFull()
        default:
            engine.send(["cmd": what])
        }
    }

    func showFull() {
        guard engine?.connected == true else { model.status = "The fishing engine is still starting…"; return }
        panel.orderOut(nil)
        engine.send(["cmd": "show_full"])
    }

    func setCfg(_ k: String, _ v: Any) {
        model.cfg[k] = v
        engine.send(["cmd": "set_cfg", "key": k, "value": v])
        if k == "mini_pos" || k == "mini_size" { placePanel(force: true) }
    }

    // ------------------------------------------------------------------ windows
    func buildPanels() {
        panel = FloatingPanel(clickThrough: false)
        overlay = FloatingPanel(clickThrough: true)
        overlay.contentView = overlayView
        overlayView.bar = bar
        bar.onFrame = { [weak self] in                    // the statistics' bar moves with the panel's, 60x a second
            guard let s = self, s.overlay.isVisible, s.overlayView.tension != nil else { return }
            s.overlayView.needsDisplay = true
        }
        rebuildPanelContent()
    }

    func rebuildPanelContent() {
        let size = model.cfgString("mini_size", "Medium")
        panelSize = size
        let scale: CGFloat = size == "Small" ? 0.92 : size == "Large" ? 1.15 : 1.0
        panel.contentView = NSHostingView(rootView: MiniView(model: model, bar: bar, act: { [weak self] in self?.act($0) },
                                                             size: scale))
    }

    func placePanel(force: Bool = false) {
        let size = model.cfgString("mini_size", "Medium")
        if size != panelSize { rebuildPanelContent() }
        let dims: [String: NSSize] = ["Small": NSSize(width: 300, height: 150), "Medium": NSSize(width: 340, height: 168),
                                      "Large": NSSize(width: 400, height: 196)]
        let d = dims[size] ?? dims["Medium"]!
        guard let scr = Front.gameScreen() else { return }
        let v = scr.visibleFrame
        let spot = model.cfgString("mini_pos", "Top right")
        let x = spot.hasSuffix("left") ? v.minX : v.maxX - d.width
        let y = spot.hasPrefix("Top") ? v.maxY - d.height : v.minY
        let f = NSRect(x: x, y: y, width: d.width, height: d.height)
        if force || panel.frame != f { panel.setFrame(f, display: true) }
    }

    func updateOverlay() {
        guard let o = model.overlay,
              let r = (o["rect"] as? [Any])?.compactMap({ ($0 as? NSNumber)?.doubleValue }), r.count == 4 else {
            if overlay.isVisible { overlay.orderOut(nil) }
            return
        }
        overlayView.setContent(o)
        let f = Front.toCocoa(CGRect(x: r[0], y: r[1], width: r[2], height: r[3]))
        if overlay.frame != f { overlay.setFrame(f, display: true) }
        overlay.showQuietly()
    }

    /// Every 0.4 s: show / hide the panel, Dock presence, keep the windows in front, tell the engine where they are.
    func tick() {
        let front = Front.frontApp()
        let fpid = front?.processIdentifier ?? 0
        let roblox = Front.robloxInFront()
        let hidden = userHidden || model.hidden
        let want = roblox && !hidden && (model.connected ? model.cfgBool("mini_on_roblox", true) : true)
        if want {
            placePanel()
            panel.showQuietly()
            panel.reassert()
        } else if panel.isVisible && fpid != ProcessInfo.processInfo.processIdentifier {
            panel.orderOut(nil)
        }
        if overlay.isVisible { overlay.reassert() }
        // macOS only lets an app's windows sit over ANOTHER app's full-screen Space while it's out of the Dock
        let away = roblox && (panel.isVisible || overlay.isVisible) && model.cfgBool("over_fullscreen", true)
        if away != outOfDock {
            outOfDock = away
            _ = NSApp.setActivationPolicy(away ? .accessory : .regular)
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) { [weak self] in
                guard let self = self else { return }
                if self.panel.isVisible { self.panel.orderFrontRegardless() }
                if self.overlay.isVisible { self.overlay.orderFrontRegardless() }
            }
        }
        // the engine never reads these windows' text as the game's
        var rects: [[Double]] = []
        for w in [panel!, overlay!] where w.isVisible {
            let r = Front.toTopLeft(w.frame)
            rects.append([Double(r.minX), Double(r.minY), Double(r.width), Double(r.height)])
        }
        if rects != lastRects {
            lastRects = rects
            engine?.send(["cmd": "own_rects", "rects": rects])
        }
        updateStatusMenu()
        if Date().timeIntervalSince(lastAXCheck) > 2 { checkAccessibility() }
    }

    // ------------------------------------------------------------------ menus
    func buildMenu() {
        let main = NSMenu()
        let appItem = NSMenuItem()
        main.addItem(appItem)
        let m = NSMenu()
        m.addItem(withTitle: "About CH Fishing Beta", action: #selector(about), keyEquivalent: "").target = self
        m.addItem(withTitle: "Check for Updates…", action: #selector(checkUpdates), keyEquivalent: "").target = self
        m.addItem(withTitle: "Open Logs Folder", action: #selector(openLogs), keyEquivalent: "").target = self
        m.addItem(.separator())
        m.addItem(withTitle: "Settings…", action: #selector(openSettings), keyEquivalent: ",").target = self
        m.addItem(withTitle: "All Settings (Full Window)", action: #selector(menuFull), keyEquivalent: "").target = self
        m.addItem(.separator())
        m.addItem(withTitle: "Hide CH Fishing Beta", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        m.addItem(withTitle: "Quit CH Fishing Beta", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = m
        let editItem = NSMenuItem()
        main.addItem(editItem)
        let e = NSMenu(title: "Edit")
        e.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        e.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        e.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        e.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = e
        NSApp.mainMenu = main
    }

    var showItem: NSMenuItem?

    func buildStatusItem() {
        let si = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let img = NSImage(systemSymbolName: "fish", accessibilityDescription: "CH Fishing Beta") {
            img.isTemplate = true
            si.button?.image = img
        } else {
            si.button?.title = "🎣"
        }
        let m = NSMenu()
        let show = NSMenuItem(title: "Hide the small panel", action: #selector(togglePanel), keyEquivalent: "")
        show.target = self
        m.addItem(show)
        showItem = show
        m.addItem(withTitle: "Open the full window", action: #selector(menuFull), keyEquivalent: "").target = self
        m.addItem(.separator())
        m.addItem(withTitle: "Start fishing", action: #selector(menuStart), keyEquivalent: "").target = self
        m.addItem(withTitle: "Stop", action: #selector(menuStop), keyEquivalent: "").target = self
        m.addItem(.separator())
        m.addItem(withTitle: "Settings…", action: #selector(openSettings), keyEquivalent: "").target = self
        m.addItem(withTitle: "Check for Updates…", action: #selector(checkUpdates), keyEquivalent: "").target = self
        m.addItem(withTitle: "Open Logs Folder", action: #selector(openLogs), keyEquivalent: "").target = self
        m.addItem(.separator())
        m.addItem(withTitle: "Quit CH Fishing Beta", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "")
        si.menu = m
        statusItem = si
    }

    func updateStatusMenu() {
        let hidden = userHidden || model.hidden
        let t = hidden ? "Show the small panel" : "Hide the small panel"
        if showItem?.title != t { showItem?.title = t }
    }

    @objc func togglePanel() {
        if userHidden || model.hidden {
            userHidden = false
            if model.hidden { engine.send(["cmd": "set_hidden", "value": false]) }
        } else {
            userHidden = true
            panel.orderOut(nil)
        }
    }
    @objc func menuFull() { showFull() }
    @objc func menuStart() { engine.send(["cmd": "start"]) }
    @objc func menuStop() { engine.send(["cmd": "stop"]) }
    @objc func checkUpdates() { updater.check(manual: true) }
    @objc func openLogs() { Logs.openFolder() }

    @objc func about() {
        NSApp.activate(ignoringOtherApps: true)
        NSApp.orderFrontStandardAboutPanel(options: [
            .applicationName: "CH Fishing Beta",
            .applicationVersion: versionLabel(AppInfo.version),
            .version: "Fishing engine \(model.engineVersion)"])
    }

    @objc func openSettings() {
        if settingsWindow == nil {
            let v = SettingsView(model: model, set: { [weak self] k, val in self?.setCfg(k, val) },
                                 saveToken: { [weak self] t in
                                     guard Keychain.set("telegram_token", t) else { return false }
                                     self?.engine.send(["cmd": "secret", "key": "telegram_token", "value": t])
                                     return true
                                 },
                                 openFull: { [weak self] in self?.showFull() })
            let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 460, height: 640),
                             styleMask: [.titled, .closable], backing: .buffered, defer: false)
            w.title = "CH Fishing Beta Settings"
            w.contentView = NSHostingView(rootView: v)
            w.isReleasedWhenClosed = false
            w.center()
            settingsWindow = w
        }
        NSApp.activate(ignoringOtherApps: true)
        settingsWindow?.makeKeyAndOrderFront(nil)
    }
}
