import SwiftUI

/// Full detail for one court case hit: all metadata, the complete available excerpt, every source link and
/// downloadable case documents (opinions, orders, RECAP filings, docket sheets), plus save/share actions.
struct CourtCaseDetailView: View {
    let hit: CourtHit
    @EnvironmentObject private var store: SherlockStore
    @State private var documents: [CaseDocument] = []
    @State private var pageText = ""
    @State private var docsError = ""
    @State private var loadingDocs = false
    @State private var loaded = false

    var body: some View {
        ZStack {
            AppBackground()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    headerCard
                    detailsCard
                    documentsCard
                    if !pageText.isEmpty { pageTextCard }
                    DocumentActions(title: "Save case summary", text: reportText,
                                    filenameHint: "Case summary \(hit.docket.isEmpty ? hit.title : hit.docket)")
                    AskAIButton(title: "Ask AI Lawyer about this case") {
                        store.openAI(label: "Court case — \(hit.docket.isEmpty ? hit.title : hit.docket) · \(hit.source)", context: reportText)
                    }
                    Text("Court records are public filings. Documents are published by the court, CourtListener/RECAP volunteers or the state appellate system — verify the docket with the official court and don't redistribute sealed, expunged or confidential material. This is legal information, not legal advice.")
                        .font(.system(size: 10.5, weight: .regular, design: .rounded))
                        .foregroundStyle(Color.textFaint)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
        }
        .navigationTitle("Case Details")
        .navigationBarTitleDisplayMode(.inline)
        .task { await loadPage() }
    }

    private var reportText: String {
        var lines = ["COURT CASE DETAILS", "Title: \(hit.title)"]
        let basic: [(String, String)] = [("Kind", hit.kind), ("Source", hit.source), ("Docket number", hit.docket), ("Date filed", hit.date),
                                         ("Citation", hit.citation), ("Status", hit.status), ("Case page", hit.url)]
        for (k, v) in basic where !v.isEmpty { lines.append("\(k): \(v)") }
        if !hit.snippet.isEmpty { lines.append("Excerpt: \(hit.snippet)") }
        if !documents.isEmpty {
            lines.append("Documents & links (\(documents.count)):")
            for d in documents { lines.append("- \(d.label): \(d.url)") }
        }
        if !pageText.isEmpty { lines.append("Case page excerpt (plain-text extract):\n\(String(pageText.prefix(3000)))") }
        lines.append("Verify with the official court docket. Court records are allegations and filings until decided; this is not legal advice.")
        return lines.joined(separator: "\n")
    }

    private var headerCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                if !hit.kind.isEmpty {
                    Text(hit.kind.uppercased())
                        .font(.system(size: 9.5, weight: .heavy, design: .rounded))
                        .foregroundStyle(Color.gold)
                        .padding(.horizontal, 7).padding(.vertical, 3)
                        .background(Capsule().fill(Color.gold.opacity(0.14)))
                }
                if !hit.source.isEmpty {
                    Text(hit.source.uppercased())
                        .font(.system(size: 9.5, weight: .heavy, design: .rounded))
                        .foregroundStyle(Color(hex: 0xBFDBFE))
                        .padding(.horizontal, 7).padding(.vertical, 3)
                        .background(Capsule().fill(Color(hex: 0x60A5FA).opacity(0.16)))
                }
                Spacer(minLength: 0)
            }
            Text(hit.title)
                .font(.system(size: 21, weight: .heavy, design: .rounded))
                .foregroundStyle(Color.textPrimary)
                .fixedSize(horizontal: false, vertical: true)
            if let url = URL(string: hit.url), !hit.url.isEmpty {
                Link(destination: url) {
                    Label(hit.source == "CourtListener" ? "Open case on CourtListener" : "Open case / docket page", systemImage: "arrow.up.right.square")
                        .font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                }
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 16)
    }

    private var detailsCard: some View {
        let rows: [(String, String)] = [("Kind", hit.kind), ("Source", hit.source), ("Docket number", hit.docket), ("Date filed", hit.date),
                                        ("Citation", hit.citation), ("Status", hit.status), ("Case page", hit.url)].filter { !$0.1.isEmpty }
        return VStack(alignment: .leading, spacing: 7) {
            Text("FULL CASE DETAILS")
                .font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color(hex: 0x60A5FA))
            ForEach(Array(rows.enumerated()), id: \.offset) { entry in
                HStack(alignment: .top, spacing: 8) {
                    Text(entry.element.0)
                        .font(.system(size: 11.5, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                        .frame(width: 104, alignment: .leading)
                    Text(entry.element.1)
                        .font(.system(size: 12.5, weight: .semibold, design: .rounded))
                        .foregroundStyle(Color.textPrimary)
                        .fixedSize(horizontal: false, vertical: true)
                        .textSelection(.enabled)
                }
            }
            if !hit.snippet.isEmpty {
                Rectangle().fill(Color.stroke.opacity(0.6)).frame(height: 1)
                Text("EXCERPT")
                    .font(.system(size: 9.5, weight: .heavy, design: .rounded)).tracking(1.1).foregroundStyle(Color.textMuted)
                Text(hit.snippet)
                    .font(.system(size: 12.5, weight: .regular, design: .rounded))
                    .foregroundStyle(Color.textSoft)
                    .fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
            }
        }
        .padding(13)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 14, fill: Color.surface2)
    }

    private var documentsCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Text("CASE DOCUMENTS & LINKS")
                    .font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color(hex: 0x60A5FA))
                Spacer()
                if loadingDocs { ProgressView().controlSize(.small).tint(Color.gold) }
            }
            Text("Download filings, opinions, orders and docket sheets to Saved Documents, then share them, preview them or open them in the Files app.")
                .font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                .fixedSize(horizontal: false, vertical: true)
            if !docsError.isEmpty {
                Text(docsError).font(.system(size: 11.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.amber)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if documents.isEmpty && !loadingDocs {
                Text("No direct document files were linked on this case page. Use “Open case” above to read the full record at the source.")
                    .font(.system(size: 12, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            ForEach(documents) { doc in
                DocumentLinkRow(label: doc.label, urlString: doc.url, primary: doc.isPDF)
            }
        }
        .padding(13)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 14)
    }

    private var pageTextCard: some View {
        VStack(alignment: .leading, spacing: 7) {
            Text("CASE PAGE — PLAIN-TEXT EXTRACT")
                .font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color.textMuted)
            Text(pageText)
                .font(.system(size: 12, weight: .regular, design: .rounded))
                .foregroundStyle(Color.textSoft)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
            Text("Extracted automatically from the public case page — formatting, footnotes and attachments are not included. Open the source for the authoritative document.")
                .font(.system(size: 10.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textFaint)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(13)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 14, fill: Color.surface2)
    }

    private func loadPage() async {
        guard !loaded else { return }
        loaded = true
        documents = CourtService.linkDocuments(for: hit)
        guard hit.url.lowercased().contains("courtlistener.com") else { return }
        loadingDocs = true
        let page = await CourtService.fetchCasePage(hit)
        if !page.text.isEmpty { pageText = page.text }
        if !page.error.isEmpty { docsError = "Could not load the full case page: \(page.error)" }
        for doc in page.documents where !documents.contains(where: { $0.url == doc.url }) {
            documents.append(doc)
        }
        loadingDocs = false
    }
}
