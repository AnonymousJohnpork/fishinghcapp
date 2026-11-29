import AppKit
import Carbon

/// The app hotkeys (Settings > Keybinds: start / pause, stop, hide, stop recording), registered with macOS.
/// macOS then reports every press, even a quick tap and even while Roblox is in front, with no extra permission.
/// Only function keys are registered: a letter key would stop working for typing everywhere else (those stay
/// with the engine, which checks them itself).
final class HotKeys {
    static let actions = ["start", "stop", "hide", "record"]
    /// F1-F20 key codes
    static let functionKeys: Set<Int> = [122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111,
                                         105, 107, 113, 106, 64, 79, 80, 90]
    var onPress: ((String) -> Void)?
    private(set) var registered: [String: Int] = [:]        // action -> key code
    private var wanted: [String: Int] = [:]
    private var refs: [EventHotKeyRef] = []
    private var handler: EventHandlerRef?
    private static weak var shared: HotKeys?
    private static let signature: OSType = 0x4348_4648      // "CHFH"

    init() {
        HotKeys.shared = self
        var spec = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, event, _ -> OSStatus in
            var id = EventHotKeyID()
            let st = GetEventParameter(event, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID),
                                       nil, MemoryLayout<EventHotKeyID>.size, nil, &id)
            if st == noErr, id.signature == HotKeys.signature { HotKeys.shared?.fire(Int(id.id)) }
            return noErr
        }, 1, &spec, nil, &handler)
    }

    deinit { clear() }

    /// Registers the keys for these actions (action -> macOS key code). Returns true if what's registered changed.
    @discardableResult
    func set(_ codes: [String: Int]) -> Bool {
        if codes == wanted { return false }
        wanted = codes
        let before = registered
        clear()
        for (i, a) in HotKeys.actions.enumerated() {
            guard let c = codes[a], HotKeys.functionKeys.contains(c) else { continue }
            var ref: EventHotKeyRef?
            let id = EventHotKeyID(signature: HotKeys.signature, id: UInt32(i))
            // a key used by two actions, or taken by another app, fails here and stays with the engine's check
            if RegisterEventHotKey(UInt32(c), 0, id, GetApplicationEventTarget(), 0, &ref) == noErr, let r = ref {
                refs.append(r)
                registered[a] = c
            }
        }
        return registered != before
    }

    func clear() {
        for r in refs { UnregisterEventHotKey(r) }
        refs.removeAll()
        registered.removeAll()
    }

    private func fire(_ index: Int) {
        guard index >= 0, index < HotKeys.actions.count else { return }
        let a = HotKeys.actions[index]
        DispatchQueue.main.async { [weak self] in self?.onPress?(a) }
    }
}
