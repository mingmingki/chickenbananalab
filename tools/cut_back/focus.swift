// Where the eye goes in a photo (Apple Vision, on this Mac). Prints: id, width, height, 68 column sums | 68 row sums of the attention map.
import Foundation; import Vision; import ImageIO
for f in CommandLine.arguments.dropFirst() {
  let u = URL(fileURLWithPath: f), r = VNGenerateAttentionBasedSaliencyImageRequest(), o = VNGenerateObjectnessBasedSaliencyImageRequest()
  try VNImageRequestHandler(url: u).perform([r, o])
  func sums(_ b: CVPixelBuffer) -> ([Float], [Float]) {
    CVPixelBufferLockBaseAddress(b, .readOnly); defer { CVPixelBufferUnlockBaseAddress(b, .readOnly) }
    let w = CVPixelBufferGetWidth(b), h = CVPixelBufferGetHeight(b), row = CVPixelBufferGetBytesPerRow(b) / 4, p = CVPixelBufferGetBaseAddress(b)!.assumingMemoryBound(to: Float32.self)
    var x = [Float](repeating: 0, count: w), y = [Float](repeating: 0, count: h); for j in 0..<h { for i in 0..<w { let v = p[j * row + i]; x[i] += v; y[j] += v } }; return (x, y) }
  let a = sums(r.results!.first!.pixelBuffer), b = sums(o.results!.first!.pixelBuffer)
  let line: [String: Any] = ["id": u.deletingPathExtension().lastPathComponent, "ax": a.0, "ay": a.1, "ox": b.0, "oy": b.1]
  print(String(data: try JSONSerialization.data(withJSONObject: line), encoding: .utf8)!)
}
