import AppKit
import Foundation

// Usage: swift generate_icon.swift <base_icns> <badge_text> <hex_color> <output_icns>
guard CommandLine.arguments.count >= 5 else {
    fputs("Usage: swift generate_icon.swift <base_icns> <badge_text> <hex_color> <output_icns>\n", stderr)
    exit(1)
}

let baseIcnsPath = CommandLine.arguments[1]
let badgeText = CommandLine.arguments[2]
let hexColor = CommandLine.arguments[3]
let outputIcnsPath = CommandLine.arguments[4]

func colorFromHex(_ hex: String) -> NSColor {
    var cleaned = hex.trimmingCharacters(in: .whitespacesAndNewlines)
    if cleaned.hasPrefix("#") {
        cleaned.removeFirst()
    }
    if cleaned.count == 3 {
        let chars = Array(cleaned)
        cleaned = String([chars[0], chars[0], chars[1], chars[1], chars[2], chars[2]])
    }
    guard cleaned.count == 6, let rgb = UInt64(cleaned, radix: 16) else {
        return NSColor(srgbRed: 0.145, green: 0.388, blue: 0.922, alpha: 1.0)
    }
    let r = CGFloat((rgb >> 16) & 0xFF) / 255.0
    let g = CGFloat((rgb >> 8) & 0xFF) / 255.0
    let b = CGFloat(rgb & 0xFF) / 255.0
    return NSColor(srgbRed: r, green: g, blue: b, alpha: 1.0)
}

guard let baseImage = NSImage(contentsOfFile: baseIcnsPath) else {
    fputs("Failed to load base icns: \(baseIcnsPath)\n", stderr)
    exit(2)
}

let badgeColor = colorFromHex(hexColor)

func renderIconPNG(pixelSize: Int, to url: URL) throws {
    let px = CGFloat(pixelSize)
    guard let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil,
        pixelsWide: pixelSize,
        pixelsHigh: pixelSize,
        bitsPerSample: 8,
        samplesPerPixel: 4,
        hasAlpha: true,
        isPlanar: false,
        colorSpaceName: .deviceRGB,
        bytesPerRow: 0,
        bitsPerPixel: 0
    ) else {
        throw NSError(domain: "IconGen", code: 1, userInfo: [NSLocalizedDescriptionKey: "Cannot create bitmap rep"])
    }

    NSGraphicsContext.saveGraphicsState()
    guard let ctx = NSGraphicsContext(bitmapImageRep: rep) else {
        NSGraphicsContext.restoreGraphicsState()
        throw NSError(domain: "IconGen", code: 2, userInfo: [NSLocalizedDescriptionKey: "Cannot create graphics context"])
    }
    NSGraphicsContext.current = ctx
    ctx.imageInterpolation = .high

    // 1. Base official app icon
    baseImage.draw(
        in: NSRect(x: 0, y: 0, width: px, height: px),
        from: .zero,
        operation: .sourceOver,
        fraction: 1.0
    )

    // 2. High-contrast bottom-right rounded pill badge
    let charCount = badgeText.count
    let badgeHeight = max(px * 0.34, 6.0)
    let widthRatio: CGFloat
    if charCount <= 1 {
        widthRatio = 0.36
    } else if charCount == 2 {
        widthRatio = 0.52
    } else {
        widthRatio = min(0.78, 0.30 + CGFloat(charCount) * 0.115)
    }
    let badgeWidth = max(px * widthRatio, badgeHeight)
    let margin = px * 0.04
    let badgeRect = NSRect(
        x: px - badgeWidth - margin,
        y: margin,
        width: badgeWidth,
        height: badgeHeight
    )
    let radius = badgeHeight * 0.38

    let shadow = NSShadow()
    shadow.shadowColor = NSColor(calibratedWhite: 0.0, alpha: 0.42)
    shadow.shadowBlurRadius = max(1.0, px * 0.035)
    shadow.shadowOffset = NSSize(width: 0, height: -max(0.5, px * 0.012))

    NSGraphicsContext.saveGraphicsState()
    shadow.set()
    let bgPath = NSBezierPath(roundedRect: badgeRect, xRadius: radius, yRadius: radius)
    badgeColor.setFill()
    bgPath.fill()
    NSGraphicsContext.restoreGraphicsState()

    let borderWidth = max(1.0, px * 0.024)
    let borderPath = NSBezierPath(roundedRect: badgeRect, xRadius: radius, yRadius: radius)
    borderPath.lineWidth = borderWidth
    NSColor.white.withAlphaComponent(0.95).setStroke()
    borderPath.stroke()

    // 3. Crisp bold CJK / Latin badge typography
    if pixelSize >= 32 {
        var fontSize = badgeHeight * (charCount <= 2 ? 0.56 : 0.46)
        let fontName = "PingFangSC-Semibold"
        var font = NSFont(name: fontName, size: fontSize) ?? NSFont.boldSystemFont(ofSize: fontSize)

        let paragraph = NSMutableParagraphStyle()
        paragraph.alignment = .center

        var attrs: [NSAttributedString.Key: Any] = [
            .font: font,
            .foregroundColor: NSColor.white,
            .paragraphStyle: paragraph
        ]
        var textSize = (badgeText as NSString).size(withAttributes: attrs)
        let maxTextWidth = badgeWidth - borderWidth * 2.4
        if textSize.width > maxTextWidth && textSize.width > 0 {
            fontSize = fontSize * (maxTextWidth / textSize.width)
            font = NSFont(name: fontName, size: fontSize) ?? NSFont.boldSystemFont(ofSize: fontSize)
            attrs[.font] = font
            textSize = (badgeText as NSString).size(withAttributes: attrs)
        }

        let opticalOffset = badgeHeight * 0.02
        let textRect = NSRect(
            x: badgeRect.origin.x,
            y: badgeRect.origin.y + (badgeRect.height - textSize.height) / 2.0 - opticalOffset,
            width: badgeRect.width,
            height: textSize.height
        )
        (badgeText as NSString).draw(in: textRect, withAttributes: attrs)
    }

    ctx.flushGraphics()
    NSGraphicsContext.restoreGraphicsState()

    guard let pngData = rep.representation(using: .png, properties: [:]) else {
        throw NSError(domain: "IconGen", code: 3, userInfo: [NSLocalizedDescriptionKey: "PNG encode failed"])
    }
    try pngData.write(to: url)
}

let fm = FileManager.default
let tempDir = fm.temporaryDirectory.appendingPathComponent("codex_icon_\(UUID().uuidString)")
let iconsetDir = tempDir.appendingPathComponent("AppIcon.iconset")
try fm.createDirectory(at: iconsetDir, withIntermediateDirectories: true)

defer {
    try? fm.removeItem(at: tempDir)
}

let specs: [(String, Int)] = [
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
    ("icon_512x512@2x.png", 1024),
]

for (filename, size) in specs {
    try renderIconPNG(pixelSize: size, to: iconsetDir.appendingPathComponent(filename))
}

let outURL = URL(fileURLWithPath: outputIcnsPath)
try fm.createDirectory(at: outURL.deletingLastPathComponent(), withIntermediateDirectories: true)

let proc = Process()
proc.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
proc.arguments = ["-c", "icns", iconsetDir.path, "-o", outURL.path]
try proc.run()
proc.waitUntilExit()

if proc.terminationStatus != 0 {
    fputs("iconutil failed with exit code \(proc.terminationStatus)\n", stderr)
    exit(proc.terminationStatus)
}
