import Combine
import Foundation

/// A file saved in the app's Documents folder (visible in the Files app as Sherlock › Sherlock Downloads).
struct SavedDocument: Identifiable, Hashable {
    let url: URL
    let name: String
    let size: Int64
    let modified: Date

    var id: String { url.path }
    var ext: String { url.pathExtension.lowercased() }

    var isPDF: Bool { ext == "pdf" }
    var isAudio: Bool { ["mp3", "aac", "m4a", "wav", "ogg", "opus"].contains(ext) }
    var isImage: Bool { ["png", "jpg", "jpeg", "gif", "webp", "heic"].contains(ext) }

    var kind: String {
        if isPDF { return "PDF document" }
        if isAudio { return "Audio clip" }
        if isImage { return "Image" }
        switch ext {
        case "txt", "md": return "Text report"
        case "csv": return "CSV data"
        case "json": return "JSON data"
        case "html", "htm": return "Web page"
        case "zip": return "Archive"
        case "doc", "docx": return "Word document"
        default: return ext.isEmpty ? "File" : ext.uppercased() + " file"
        }
    }

    var sizeText: String { ByteCountFormatter.string(fromByteCount: size, countStyle: .file) }

    var dateText: String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateStyle = .medium
        f.timeStyle = .short
        return f.string(from: modified)
    }

    init(url: URL) {
        self.url = url
        self.name = url.lastPathComponent
        let values = try? url.resourceValues(forKeys: [.fileSizeKey, .contentModificationDateKey])
        self.size = Int64(values?.fileSize ?? 0)
        self.modified = values?.contentModificationDate ?? Date.distantPast
    }
}

/// Downloads and stores documents, reports and audio clips on-device.
@MainActor
final class DocumentStore: ObservableObject {
    static let shared = DocumentStore()

    @Published private(set) var files: [SavedDocument] = []

    let directory: URL
    private let maxDownloadBytes = 90_000_000

    private init() {
        let base = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSTemporaryDirectory())
        directory = base.appendingPathComponent("Sherlock Downloads", isDirectory: true)
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        refresh()
    }

    func refresh() {
        let urls = (try? FileManager.default.contentsOfDirectory(at: directory, includingPropertiesForKeys: [.fileSizeKey, .contentModificationDateKey, .isRegularFileKey], options: [.skipsHiddenFiles])) ?? []
        var list: [SavedDocument] = []
        for url in urls {
            let vals = try? url.resourceValues(forKeys: [.isRegularFileKey])
            if vals?.isRegularFile == false { continue }
            list.append(SavedDocument(url: url))
        }
        files = list.sorted { $0.modified > $1.modified }
    }

    var totalSize: Int64 { files.reduce(Int64(0)) { $0 + $1.size } }
    var totalSizeText: String { ByteCountFormatter.string(fromByteCount: totalSize, countStyle: .file) }

    @discardableResult
    func save(data: Data, filename: String) -> URL? {
        let target = uniqueURL(named: Self.sanitize(filename))
        do {
            try data.write(to: target, options: .atomic)
            refresh()
            return target
        } catch {
            return nil
        }
    }

    @discardableResult
    func saveText(_ text: String, filename: String) -> URL? {
        let name = filename.lowercased().hasSuffix(".txt") ? filename : filename + ".txt"
        return save(data: Data(text.utf8), filename: name)
    }

    func delete(_ doc: SavedDocument) {
        try? FileManager.default.removeItem(at: doc.url)
        refresh()
    }

    /// Downloads any public URL (court PDF/opinion, official record page, scanned document) into the Documents folder.
    func download(urlString: String, suggestedName: String? = nil) async -> Result<URL, Error> {
        guard let url = URL(string: urlString.trimmingCharacters(in: .whitespacesAndNewlines)) else {
            return .failure(NSError(domain: "Download", code: 1, userInfo: [NSLocalizedDescriptionKey: "That link is not a valid URL."]))
        }
        guard let scheme = url.scheme?.lowercased(), scheme == "http" || scheme == "https" else {
            return .failure(NSError(domain: "Download", code: 2, userInfo: [NSLocalizedDescriptionKey: "Only http and https links can be downloaded."]))
        }
        var request = URLRequest(url: url)
        request.timeoutInterval = 60
        request.setValue(AppHTTP.userAgent, forHTTPHeaderField: "User-Agent")
        request.setValue("*/*", forHTTPHeaderField: "Accept")
        do {
            let (tempURL, response) = try await URLSession.shared.download(for: request)
            let http = response as? HTTPURLResponse
            let code = http?.statusCode ?? 0
            guard (200..<400).contains(code) else {
                return .failure(NSError(domain: "Download", code: code, userInfo: [NSLocalizedDescriptionKey: "The server answered HTTP \(code) — the document may require a login or no longer be posted."]))
            }
            let size = Int64((try? tempURL.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0)
            guard size > 0 else {
                return .failure(NSError(domain: "Download", code: 3, userInfo: [NSLocalizedDescriptionKey: "The server returned an empty file."]))
            }
            guard size <= Int64(maxDownloadBytes) else {
                return .failure(NSError(domain: "Download", code: 4, userInfo: [NSLocalizedDescriptionKey: "That file is larger than 90 MB and was not downloaded."]))
            }
            let rawName = suggestedName ?? http?.suggestedFilename ?? url.lastPathComponent
            let fullName = Self.ensureExtension(name: rawName, url: url, mime: http?.mimeType ?? "")
            let target = uniqueURL(named: Self.sanitize(fullName))
            try FileManager.default.moveItem(at: tempURL, to: target)
            refresh()
            return .success(target)
        } catch {
            return .failure(error)
        }
    }

    // MARK: File naming

    static func sanitize(_ raw: String) -> String {
        var s = raw.replacingOccurrences(of: "\\s+", with: " ", options: .regularExpression)
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let bad = CharacterSet(charactersIn: "/\\:*?\"<>|\n\r\t")
        s = s.components(separatedBy: bad).joined(separator: "-")
        while s.contains("--") { s = s.replacingOccurrences(of: "--", with: "-") }
        if s.count > 130 {
            let ext = (s as NSString).pathExtension
            let base = (s as NSString).deletingPathExtension
            s = String(base.prefix(105)) + (ext.isEmpty ? "" : "." + ext)
        }
        return s.isEmpty ? "document" : s
    }

    private func uniqueURL(named name: String) -> URL {
        let ns = name as NSString
        let base = ns.deletingPathExtension
        let ext = ns.pathExtension
        var candidate = directory.appendingPathComponent(name)
        var i = 2
        while FileManager.default.fileExists(atPath: candidate.path) {
            let next = "\(base) (\(i))" + (ext.isEmpty ? "" : "." + ext)
            candidate = directory.appendingPathComponent(next)
            i += 1
        }
        return candidate
    }

    static func ensureExtension(name: String, url: URL, mime: String) -> String {
        let m = mime.lowercased()
        let mimeExt: String?
        if m.contains("pdf") { mimeExt = "pdf" }
        else if m.contains("html") || m.contains("xhtml") { mimeExt = "html" }
        else if m.contains("plain") { mimeExt = "txt" }
        else if m.contains("json") { mimeExt = "json" }
        else if m.contains("csv") { mimeExt = "csv" }
        else if m.contains("mpeg") || m.contains("mp3") { mimeExt = "mp3" }
        else if m.contains("mp4") || m.contains("m4a") { mimeExt = "m4a" }
        else if m.contains("aac") { mimeExt = "aac" }
        else if m.contains("ogg") || m.contains("opus") { mimeExt = "ogg" }
        else if m.contains("zip") { mimeExt = "zip" }
        else if m.contains("png") { mimeExt = "png" }
        else if m.contains("jpeg") || m.contains("jpg") { mimeExt = "jpg" }
        else { mimeExt = nil }

        var n = name.trimmingCharacters(in: .whitespacesAndNewlines)
        if n.isEmpty { n = url.lastPathComponent }
        if n.isEmpty { n = "download" }
        let ext = (n as NSString).pathExtension.lowercased()
        let dynamicExts = ["php", "aspx", "ashx", "do", "cgi", "action", "jsp", "asp"]
        if let mimeExt {
            if ext.isEmpty || dynamicExts.contains(ext) || (ext != mimeExt && !(mimeExt == "html" && ext == "htm")) {
                let base = (n as NSString).deletingPathExtension
                n = (base.isEmpty ? "download" : base) + "." + mimeExt
            }
        } else if ext.isEmpty {
            let uext = url.pathExtension.lowercased()
            n += "." + (uext.isEmpty ? "html" : uext)
        }
        return n
    }
}
