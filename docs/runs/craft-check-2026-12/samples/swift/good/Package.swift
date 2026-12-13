// swift-tools-version: 6.4

import PackageDescription

let strict: [SwiftSetting] = [.treatAllWarnings(as: .error)]

let package = Package(
    name: "Shop",
    dependencies: [
        .package(url: "https://github.com/apple/swift-log", from: "1.6.0")
    ],
    targets: [
        .target(name: "ShopCore", swiftSettings: strict),
        .executableTarget(
            name: "Shop",
            dependencies: ["ShopCore", .product(name: "Logging", package: "swift-log")],
            swiftSettings: strict
        ),
        .testTarget(name: "ShopCoreTests", dependencies: ["ShopCore"], swiftSettings: strict),
    ]
)
