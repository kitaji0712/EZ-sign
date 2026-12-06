// 予定と課題の JSON から、EZ Sign（4.2 インチ、400×300、黒・白・黄・赤）用の PNG を作る。
// 公式アプリで書き込む前提なので、最初から 4 色だけで描き、文字はアンチエイリアスしない。
//
// 使い方: swift tools/daily-board/render.swift 入力.json 出力.png
// 入力の形は tools/daily-board/README.md を参照。Mac 専用（CoreText / ImageIO を使う）。

import CoreGraphics
import CoreText
import Foundation
import ImageIO
import UniformTypeIdentifiers

let width = 400
let height = 300

struct Board: Decodable {
    struct Item: Decodable {
        var time: String?
        var text: String
        /// "black"（既定）/ "red" / "yellow"
        var color: String?
    }
    struct Section: Decodable {
        var title: String
        var items: [Item]
    }
    var header: String
    var note: String?
    var sections: [Section]
}

enum Ink {
    static let black = CGColor(red: 0, green: 0, blue: 0, alpha: 1)
    static let white = CGColor(red: 1, green: 1, blue: 1, alpha: 1)
    static let yellow = CGColor(red: 1, green: 1, blue: 0, alpha: 1)
    static let red = CGColor(red: 1, green: 0, blue: 0, alpha: 1)
}

let args = CommandLine.arguments
guard args.count == 3 else {
    FileHandle.standardError.write("使い方: swift render.swift 入力.json 出力.png\n".data(using: .utf8)!)
    exit(2)
}
let board = try JSONDecoder().decode(Board.self, from: Data(contentsOf: URL(fileURLWithPath: args[1])))

let space = CGColorSpaceCreateDeviceRGB()
let ctx = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4,
                    space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
ctx.setShouldAntialias(false)
ctx.setAllowsAntialiasing(false)
ctx.setShouldSmoothFonts(false)
ctx.setAllowsFontSmoothing(false)
ctx.setShouldSubpixelPositionFonts(false)
ctx.setShouldSubpixelQuantizeFonts(false)
ctx.setFillColor(Ink.white)
ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))

func font(_ size: CGFloat, bold: Bool) -> CTFont {
    CTFontCreateWithName((bold ? "HiraginoSans-W6" : "HiraginoSans-W4") as CFString, size, nil)
}

/// 上端 y（上から数える）に文字を描き、描いた幅を返す。maxWidth を超えたら「…」で切る。
@discardableResult
func draw(_ text: String, x: CGFloat, top: CGFloat, size: CGFloat, bold: Bool = false,
          color: CGColor = Ink.black, maxWidth: CGFloat = .greatestFiniteMagnitude) -> CGFloat {
    let attrs: [CFString: Any] = [kCTFontAttributeName: font(size, bold: bold), kCTForegroundColorAttributeName: color]
    var line = CTLineCreateWithAttributedString(CFAttributedStringCreate(nil, text as CFString, attrs as CFDictionary))
    if CGFloat(CTLineGetTypographicBounds(line, nil, nil, nil)) > maxWidth {
        let ellipsis = CTLineCreateWithAttributedString(CFAttributedStringCreate(nil, "…" as CFString, attrs as CFDictionary))
        line = CTLineCreateTruncatedLine(line, Double(maxWidth), .end, ellipsis) ?? line
    }
    var ascent: CGFloat = 0
    let w = CGFloat(CTLineGetTypographicBounds(line, &ascent, nil, nil))
    ctx.textPosition = CGPoint(x: x.rounded(), y: (CGFloat(height) - top - ascent).rounded())
    CTLineDraw(line, ctx)
    return w
}

func fill(_ rect: CGRect, _ color: CGColor) {
    ctx.setFillColor(color)
    ctx.fill(CGRect(x: rect.minX, y: CGFloat(height) - rect.maxY, width: rect.width, height: rect.height))
}

// 見出し（黒地に白文字）
let headerHeight: CGFloat = 30
fill(CGRect(x: 0, y: 0, width: width, height: Int(headerHeight)), Ink.black)
draw(board.header, x: 8, top: 5, size: 20, bold: true, color: Ink.white, maxWidth: 270)
if let note = board.note {
    let w = CGFloat(CTLineGetTypographicBounds(CTLineCreateWithAttributedString(CFAttributedStringCreate(
        nil, note as CFString, [kCTFontAttributeName: font(13, bold: true)] as CFDictionary)), nil, nil, nil))
    draw(note, x: CGFloat(width) - 8 - w, top: 9, size: 13, bold: true, color: Ink.white)
}

// 本文
let rowHeight: CGFloat = 18
let titleHeight: CGFloat = 20
let timeWidth: CGFloat = 80
var y = headerHeight + 4
let bottom = CGFloat(height) - 2
outer: for section in board.sections {
    guard y + titleHeight + rowHeight <= bottom else { break }
    draw(section.title, x: 6, top: y + 2, size: 14, bold: true)
    fill(CGRect(x: 6, y: Int(y + titleHeight) - 2, width: width - 12, height: 2), Ink.black)
    y += titleHeight + 2
    if section.items.isEmpty {
        draw("なし", x: 12, top: y + 2, size: 14)
        y += rowHeight
    }
    for (index, item) in section.items.enumerated() {
        let left = section.items.count - index
        // 最後の 1 行に入りきらない分は「ほか N 件」とまとめる
        if left > 1 && y + rowHeight * 2 > bottom {
            draw("ほか \(left) 件", x: 10 + timeWidth, top: y + 2, size: 14, bold: true)
            break outer
        }
        guard y + rowHeight <= bottom else { break outer }
        let colorName = item.color ?? "black"
        var ink = Ink.black
        if colorName == "yellow" {
            // 黄色の字は白地で読めないので、行を黄色で塗って黒で書く
            fill(CGRect(x: 4, y: Int(y), width: width - 8, height: Int(rowHeight) - 1), Ink.yellow)
        } else if colorName == "red" {
            ink = Ink.red
        }
        if let time = item.time {
            draw(time, x: 10, top: y + 2, size: 14, bold: true, color: ink, maxWidth: timeWidth - 6)
        }
        draw(item.text, x: 10 + timeWidth, top: y + 2, size: 14, bold: colorName == "red", color: ink,
             maxWidth: CGFloat(width) - 16 - timeWidth)
        y += rowHeight
    }
    y += 4
}

// 4 色に寄せる（念のため。アンチエイリアスなしでも中間色が出たら一番近い色にする）
let palette: [(UInt8, UInt8, UInt8)] = [(0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0)]
let ptr = ctx.data!.assumingMemoryBound(to: UInt8.self)
for i in 0..<(width * height) {
    let r = Int(ptr[i * 4]), g = Int(ptr[i * 4 + 1]), b = Int(ptr[i * 4 + 2])
    let best = palette.min { a, c in
        let da = (r - Int(a.0)) * (r - Int(a.0)) + (g - Int(a.1)) * (g - Int(a.1)) + (b - Int(a.2)) * (b - Int(a.2))
        let dc = (r - Int(c.0)) * (r - Int(c.0)) + (g - Int(c.1)) * (g - Int(c.1)) + (b - Int(c.2)) * (b - Int(c.2))
        return da < dc
    }!
    ptr[i * 4] = best.0; ptr[i * 4 + 1] = best.1; ptr[i * 4 + 2] = best.2; ptr[i * 4 + 3] = 255
}

let out = URL(fileURLWithPath: args[2])
let dest = CGImageDestinationCreateWithURL(out as CFURL, UTType.png.identifier as CFString, 1, nil)!
CGImageDestinationAddImage(dest, ctx.makeImage()!, nil)
guard CGImageDestinationFinalize(dest) else { exit(1) }
print("書き出しました: \(out.path)")
