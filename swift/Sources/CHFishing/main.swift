// CH Fishing Beta (vB): the native Mac app. The fishing itself runs in the bundled engine (the tested Python
// code from vA); this app shows the floating panel, the on-screen statistics, the Dock / menu-bar icons, keeps
// secrets in the Keychain and installs its own updates.
import AppKit

if ProcessInfo.processInfo.environment["CH_SMOKE"] != nil {
    FileHandle.standardError.write("CH Fishing Beta \(AppInfo.version): build check \(ProcessInfo.processInfo.environment["CH_SMOKE"]!)\n".data(using: .utf8)!)
}
let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
_ = app.setActivationPolicy(.regular)
app.run()
