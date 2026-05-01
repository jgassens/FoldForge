// swift-tools-version: 6.0

import PackageDescription

let package = Package(
    name: "FoldForgeGUI",
    platforms: [
        .macOS(.v14)
    ],
    products: [
        .executable(name: "FoldForge", targets: ["FoldForge"])
    ],
    targets: [
        .executableTarget(
            name: "FoldForge",
            path: "Sources/FoldForge"
        ),
        .testTarget(
            name: "FoldForgeTests",
            dependencies: ["FoldForge"],
            path: "Tests/FoldForgeTests"
        ),
    ]
)
