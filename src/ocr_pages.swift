import Foundation
import ImageIO
import Vision

// Input and output are JSON lines so one process handles the full local batch.
while let line = readLine() {
    var result: [String: Any] = [:]
    do {
        let input = try JSONDecoder().decode(String.self, from: Data(line.utf8))
        result["path"] = input
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.recognitionLanguages = ["en-US", "de-DE", "fr-FR", "it-IT"]
        request.usesLanguageCorrection = false
        let url = URL(fileURLWithPath: input)
        guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
              let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
            throw CocoaError(.fileReadCorruptFile)
        }
        let handler = VNImageRequestHandler(cgImage: image)
        try handler.perform([request])
        result["lines"] = (request.results ?? []).compactMap { observation -> [String: Any]? in
            guard let candidate = observation.topCandidates(1).first else { return nil }
            let box = observation.boundingBox
            return [
                "text": candidate.string,
                "confidence": candidate.confidence,
                "box": [box.minX, box.minY, box.width, box.height],
            ]
        }
    } catch {
        let details = error as NSError
        result["error"] = "\(details.domain) \(details.code): \(details.localizedDescription)"
    }
    if let data = try? JSONSerialization.data(withJSONObject: result),
       let output = String(data: data, encoding: .utf8) {
        FileHandle.standardOutput.write(Data((output + "\n").utf8))
    }
}
