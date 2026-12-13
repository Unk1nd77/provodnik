// swift-tools-version: 6.4

import PackageDescription



let package = Package(
    name: "Shop",
    dependencies: [
        .package(url: "https://github.com/apple/swift-log", from: "1.6.0")
    ],
    targets: [
        .target(name: "ShopCore"),
        .executableTarget(
            name: "Shop",
            dependencies: ["ShopCore", .product(name: "Logging", package: "swift-log")],

        ),
        .testTarget(name: "ShopCoreTests", dependencies: ["ShopCore"]),
    ]
)
