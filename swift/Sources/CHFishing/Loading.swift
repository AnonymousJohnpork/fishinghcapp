import AppKit
import SwiftUI

/// The loading window: shown while the fishing engine starts, while the app saves and quits, and while it updates.
/// Always has a Quit button that works, even if the engine is stuck.
final class LoadingModel: ObservableObject {
    @Published var title = "Starting…"
    @Published var detail = ""
}

struct LoadingView: View {
    @ObservedObject var m: LoadingModel
    let quit: () -> Void
    var body: some View {
        VStack(spacing: 10) {
            if let icon = NSApp.applicationIconImage {
                Image(nsImage: icon).resizable().frame(width: 56, height: 56)
            }
            Text("CH Fishing Beta").font(.system(size: 15, weight: .semibold))
            Text(versionLabel(AppInfo.version)).font(.system(size: 11)).foregroundColor(.gray)
            ProgressView().progressViewStyle(.linear).frame(width: 220)
            Text(m.title).font(.system(size: 12, weight: .medium))
            if !m.detail.isEmpty {
                Text(m.detail).font(.system(size: 11)).foregroundColor(.gray).multilineTextAlignment(.center)
                    .lineLimit(3).frame(width: 260)
            }
            Button("Quit", action: quit).padding(.top, 2)
        }
        .padding(20)
        .frame(width: 320)
    }
}

final class LoadingWindow {
    let model = LoadingModel()
    private var window: NSPanel?
    var onQuit: (() -> Void)?

    func show(_ title: String, detail: String = "") {
        model.title = title
        model.detail = detail
        if window == nil {
            let w = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 320, height: 230),
                            styleMask: [.titled, .fullSizeContentView], backing: .buffered, defer: false)
            w.titleVisibility = .hidden
            w.titlebarAppearsTransparent = true
            w.isMovableByWindowBackground = true
            w.level = .floating
            w.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
            w.hidesOnDeactivate = false
            w.isReleasedWhenClosed = false
            w.contentView = NSHostingView(rootView: LoadingView(m: model, quit: { [weak self] in self?.onQuit?() }))
            w.center()
            window = w
        }
        window?.orderFrontRegardless()
    }

    func set(detail: String) { model.detail = detail }

    func hide() { window?.orderOut(nil) }

    var isVisible: Bool { window?.isVisible ?? false }
}
