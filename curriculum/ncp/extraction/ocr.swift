// OCR page images with Apple Vision; writes <image>.json with word boxes in image pixel coords.
// Usage: ocr <image.png> [...]
import AppKit
import Foundation
import Vision

struct Word: Codable { let t: String; let x0: Double; let y0: Double; let x1: Double; let y1: Double; let line: Int }

for path in CommandLine.arguments.dropFirst() {
    let url = URL(fileURLWithPath: path)
    guard let img = NSImage(contentsOf: url),
          let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
        FileHandle.standardError.write("cannot read \(path)\n".data(using: .utf8)!)
        continue
    }
    let W = Double(cg.width), H = Double(cg.height)
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.usesLanguageCorrection = true
    req.recognitionLanguages = ["en-US"]
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    do { try handler.perform([req]) } catch {
        FileHandle.standardError.write("ocr failed \(path)\n".data(using: .utf8)!)
        continue
    }
    var words: [Word] = []
    var lineNo = 0
    for obs in req.results ?? [] {
        guard let cand = obs.topCandidates(1).first else { continue }
        let s = cand.string
        lineNo += 1
        var idx = s.startIndex
        while idx < s.endIndex {
            while idx < s.endIndex && s[idx] == " " { idx = s.index(after: idx) }
            if idx >= s.endIndex { break }
            var end = idx
            while end < s.endIndex && s[end] != " " { end = s.index(after: end) }
            let r = idx..<end
            if let box = try? cand.boundingBox(for: r) {
                let bb = box.boundingBox
                words.append(Word(t: String(s[r]), x0: bb.minX * W, y0: (1 - bb.maxY) * H,
                                  x1: bb.maxX * W, y1: (1 - bb.minY) * H, line: lineNo))
            }
            idx = end
        }
    }
    let out = url.deletingPathExtension().appendingPathExtension("json")
    let data = try! JSONEncoder().encode(words)
    try! data.write(to: out)
}
