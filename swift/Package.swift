// swift-tools-version:5.9
// CH Fishing Beta - the native Mac app (vB). Build: swift build -c release (on a Mac with Xcode).
import PackageDescription

let package = Package(
    name: "CHFishing",
    platforms: [.macOS(.v13)],
    targets: [
        .executableTarget(name: "CHFishing", path: "Sources/CHFishing")
    ]
)
