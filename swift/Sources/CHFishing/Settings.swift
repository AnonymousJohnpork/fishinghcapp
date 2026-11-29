import AppKit
import SwiftUI

/// The native settings: the small panel, the on-screen statistics and the Telegram token (Keychain).
/// Everything else is in the full window ("All settings…").
struct SettingsView: View {
    @ObservedObject var model: Model
    let set: (String, Any) -> Void
    let saveToken: (String) -> Bool
    let openFull: () -> Void
    @State private var token: String = Keychain.get("telegram_token") ?? ""
    @State private var tokenNote = ""

    static let spots = ["Top right", "Top left", "Bottom right", "Bottom left"]
    static let sizes = ["Small", "Medium", "Large"]
    static let overlaySpots = ["Left", "Right", "Top"]

    private func bool(_ k: String, _ d: Bool) -> Binding<Bool> {
        Binding(get: { model.cfgBool(k, d) }, set: { set(k, $0) })
    }
    private func pick(_ k: String, _ d: String) -> Binding<String> {
        Binding(get: { model.cfgString(k, d) }, set: { set(k, $0) })
    }

    var body: some View {
        Form {
            Section(header: Text("Small panel")) {
                Toggle("Show with Roblox", isOn: bool("mini_on_roblox", true))
                Picker("Corner", selection: pick("mini_pos", "Top right")) {
                    ForEach(Self.spots, id: \.self) { Text($0) }
                }
                Picker("Size", selection: pick("mini_size", "Medium")) {
                    ForEach(Self.sizes, id: \.self) { Text($0) }
                }
                Toggle("Over full-screen Roblox", isOn: bool("over_fullscreen", true))
            }
            Section(header: Text("On-screen stats")) {
                Toggle("Show while fishing", isOn: bool("overlay_on", true))
                Picker("Where", selection: pick("overlay_pos", "Left")) {
                    ForEach(Self.overlaySpots, id: \.self) { Text($0) }
                }
                Picker("Text size", selection: pick("overlay_size", "Medium")) {
                    ForEach(Self.sizes, id: \.self) { Text($0) }
                }
                Toggle("Dark backdrop", isOn: bool("overlay_backdrop", false))
            }
            Section(header: Text("Telegram alerts")) {
                SecureField("Bot token", text: $token)
                HStack {
                    Button("Save") {
                        tokenNote = saveToken(token) ? "Saved." : "Couldn't save it."
                    }
                    Text(tokenNote).foregroundColor(.secondary).font(.caption)
                }
                Text("Kept in your Keychain. Pair it in All settings.")
                    .font(.caption).foregroundColor(.secondary)
            }
            Section {
                Button("All settings…", action: openFull)
                Button("Open logs folder") { Logs.openFolder() }
                Text("Version \(versionLabel(AppInfo.version)) · Beta").font(.caption).foregroundColor(.secondary)
            }
        }
        .formStyle(.grouped)
        .frame(width: 460)
    }
}
