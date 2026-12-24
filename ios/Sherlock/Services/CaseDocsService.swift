import Foundation

// MARK: - Case documents (court filings, opinions, orders, docket sheets)

struct CaseDocument: Identifiable, Hashable {
    let id = UUID()
    let label: String
    let url: String
    let note: String

    var isPDF: Bool { url.lowercased().contains(".pdf") }

    var hostPath: String {
        guard let u = URL(string: url) else { return url }
        let host = u.host ?? ""
        let path = u.path
        let full = path.isEmpty || path == "/" ? host : host + path
        return full.count > 70 ? String(full.prefix(68)) + "…" : full
    }
}

extension CourtService {
    /// NC Appellate rows store document links as "label — url"; split them back apart.
    static func splitExtraLink(_ raw: String) -> (label: String, url: String) {
        if let r = raw.range(of: " — ", options: .backwards) {
            let label = String(raw[..<r.lowerBound]).trimmingCharacters(in: .whitespacesAndNewlines)
            let url = String(raw[r.upperBound...]).trimmingCharacters(in: .whitespacesAndNewlines)
            if url.lowercased().hasPrefix("http") { return (label, url) }
        }
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.lowercased().hasPrefix("http") { return ("Court document", trimmed) }
        return ("", "")
    }

    /// All source links already present on a search hit: case page, docket sheet, orders and filed documents.
    static func linkDocuments(for hit: CourtHit) -> [CaseDocument] {
        var out: [CaseDocument] = []
        func add(_ label: String, _ url: String, _ note: String) {
            let u = url.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !u.isEmpty, !out.contains(where: { $0.url == u }) else { return }
            out.append(CaseDocument(label: label, url: u, note: note))
        }
        if !hit.url.isEmpty {
            add(hit.source == "CourtListener" ? "Case page on CourtListener" : (hit.kind == "Opinion" ? "Case opinion page" : "Case page / docket search"), hit.url, hit.source)
        }
        if !hit.docketSheetURL.isEmpty { add("Docket sheet", hit.docketSheetURL, "NC Appellate Courts") }
        if !hit.ordersURL.isEmpty { add("Orders", hit.ordersURL, "NC Appellate Courts") }
        for extra in hit.extraLinks {
            let parts = splitExtraLink(extra)
            if !parts.url.isEmpty {
                add(parts.label.isEmpty ? "Filed document" : parts.label, parts.url, "NC Appellate Courts")
            }
        }
        return out
    }

    /// Pull links to downloadable filings/opinions/orders from CourtListener case HTML.
    static func parseCaseDocuments(html: String, pageURL: String) -> [CaseDocument] {
        guard let base = URL(string: pageURL) else { return [] }
        var out: [CaseDocument] = []
        var seen = Set<String>()
        for m in html.allMatches("<a[^>]+href=\"([^\"]+)\"[^>]*>([\\s\\S]*?)</a>") {
            let rawHref = AppHTTP.decodeEntities(m[1]).trimmingCharacters(in: .whitespacesAndNewlines)
            var label = AppHTTP.collapse(AppHTTP.htmlToText(m[2]))
            guard !rawHref.isEmpty, !rawHref.hasPrefix("#"), !rawHref.lowercased().hasPrefix("javascript:"), !rawHref.lowercased().hasPrefix("mailto:") else { continue }
            guard let abs = URL(string: rawHref, relativeTo: base)?.absoluteURL else { continue }
            let u = abs.absoluteString
            let lower = u.lowercased()
            let labelLower = label.lowercased()
            if lower.contains("/static/") || lower.contains(".css") || lower.contains(".js") || lower.contains(".ico") || lower.contains(".svg") || lower.contains(".woff") || lower.contains("opensearch") || lower.contains("/feed/") || lower.contains("rss") { continue }
            let isPDF = lower.contains(".pdf") || labelLower.contains("download pdf") || labelLower.contains("pdf")
            let isRecapPath = lower.contains("/recap/")
            let isRecapDoc = isRecapPath && (lower.contains("/documents/") || isPDF || labelLower.contains("download"))
            let labelledDownload = labelLower.contains("download") && (isPDF || lower.contains("/recap/") || lower.contains("/documents/"))
            guard isPDF || isRecapDoc || labelledDownload else { continue }
            guard !seen.contains(u) else { continue }
            seen.insert(u)
            if labelLower.contains("download") && isPDF {
                let file = abs.lastPathComponent
                if !file.isEmpty { label = "\(label.isEmpty ? "Download PDF" : label) · \(file)" }
            }
            if label.isEmpty { label = isPDF ? "Download PDF" : "Case document" }
            out.append(CaseDocument(label: String(label.prefix(150)), url: u, note: isPDF ? "PDF" : "Court document"))
            if out.count >= 40 { break }
        }
        return out
    }

    /// Fetch a CourtListener case/opinion/docket page: returns downloadable documents and a plain-text extract of the page.
    static func fetchCasePage(_ hit: CourtHit) async -> (documents: [CaseDocument], text: String, error: String) {
        guard let url = URL(string: hit.url), !hit.url.isEmpty, url.scheme?.hasPrefix("http") == true else {
            return ([], "", "No case page URL is available.")
        }
        do {
            let (status, data) = try await AppHTTP.get(hit.url, headers: CourtService.webHeaders, timeout: 34)
            guard status == 200 else { return ([], "", "The case page answered HTTP \(status).") }
            let html = String(data: data, encoding: .utf8) ?? String(decoding: data, as: UTF8.self)
            let docs = parseCaseDocuments(html: html, pageURL: hit.url)
            var text = AppHTTP.htmlToText(html)
            if text.count > 6500 { text = String(text.prefix(6500)) + "…" }
            return (docs, text, "")
        } catch {
            return ([], "", error.localizedDescription)
        }
    }
}
