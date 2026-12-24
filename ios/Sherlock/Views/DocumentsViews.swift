import QuickLook
import SwiftUI
import UIKit

// MARK: - Keyboard helper

/// Resigns the first responder (used by keyboard "Done" toolbars above number pads).
func dismissKeyboard() {
    UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
}

// MARK: - Quick Look preview

struct URLBox: Identifiable {
    let url: URL
    var id: String { url.path + "|" + url.lastPathComponent }
}

struct QuickLookPreview: UIViewControllerRepresentable {
    let url: URL

    func makeCoordinator() -> Coordinator { Coordinator(url: url) }

    func makeUIViewController(context: Context) -> QLPreviewController {
        let controller = QLPreviewController()
        controller.dataSource = context.coordinator
        return controller
    }

    func updateUIViewController(_ uiViewController: QLPreviewController, context: Context) {}

    final class Coordinator: NSObject, QLPreviewControllerDataSource {
        let url: URL
        init(url: URL) { self.url = url }
        func numberOfPreviewItems(in controller: QLPreviewController) -> Int { 1 }
        func previewController(_ controller: QLPreviewController, previewItemAt index: Int) -> QLPreviewItem { url as NSURL }
    }
}

// MARK: - Reusable document action buttons

private func docPill(_ title: String, _ symbol: String, _ tint: Color, filled: Bool = false) -> some View {
    Label(title, systemImage: symbol)
        .font(.system(size: 12, weight: .bold, design: .rounded))
        .foregroundStyle(filled ? Color.inkOnGold : tint)
        .padding(.horizontal, 10)
        .frame(height: 34)
        .background(
            RoundedRectangle(cornerRadius: 10, style: .continuous)
                .fill(filled ? tint : tint.opacity(0.12))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 10, style: .continuous)
                .stroke(tint.opacity(filled ? 0 : 0.4), lineWidth: 1)
        )
}

/// Save a generated report as a text file and/or download the original document, with Share and Preview.
struct DocumentActions: View {
    let title: String
    var text: String = ""
    var filenameHint: String = ""
    var remoteURL: String? = nil
    var remoteLabel: String = "Download original"

    @StateObject private var store = DocumentStore.shared
    @State private var textFile: URL?
    @State private var remoteFile: URL?
    @State private var busy = false
    @State private var message = ""
    @State private var previewTarget: URLBox?

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if !text.isEmpty || remoteURL != nil {
                if !text.isEmpty {
                    HStack(spacing: 7) {
                        if let file = textFile {
                            ShareLink(item: file) { docPill("Share", "square.and.arrow.up", .mint) }
                                .buttonStyle(.plain)
                            Button { previewTarget = URLBox(url: file) } label: {
                                docPill("Preview", "eye", .textSoft)
                            }.buttonStyle(.plain)
                        } else {
                            Button { saveText() } label: {
                                docPill(title, "square.and.arrow.down", .gold, filled: true)
                            }.buttonStyle(.plain)
                        }
                    }
                }
                if let remoteURL, !remoteURL.isEmpty {
                    HStack(spacing: 7) {
                        if let file = remoteFile {
                            ShareLink(item: file) { docPill("Share", "square.and.arrow.up", .mint) }
                                .buttonStyle(.plain)
                            Button { previewTarget = URLBox(url: file) } label: {
                                docPill("Preview", "eye", .textSoft)
                            }.buttonStyle(.plain)
                        } else if busy {
                            HStack(spacing: 7) {
                                ProgressView().controlSize(.small).tint(Color.gold)
                                Text("Downloading…").font(.system(size: 12.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textMuted)
                            }
                        } else {
                            Button { downloadRemote(remoteURL) } label: {
                                docPill(remoteLabel, "arrow.down.circle", .gold)
                            }.buttonStyle(.plain)
                        }
                    }
                }
            }
            if !message.isEmpty {
                Text(message)
                    .font(.system(size: 11.5, weight: .semibold, design: .rounded))
                    .foregroundStyle(message.hasPrefix("Saved") || message.hasPrefix("Downloaded") ? Color.mint : Color(hex: 0xFCA5A5))
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .sheet(item: $previewTarget) { box in
            QuickLookPreview(url: box.url).ignoresSafeArea()
        }
    }

    private func saveText() {
        let stamp = DocumentStore.dateStamp()
        let base = filenameHint.isEmpty ? title : filenameHint
        let name = DocumentStore.sanitize("\(base) \(stamp).txt")
        if let url = DocumentStore.shared.saveText(text, filename: name) {
            textFile = url
            message = "Saved \(url.lastPathComponent) to Saved Documents."
        } else {
            message = "Could not save the report on this device."
        }
    }

    private func downloadRemote(_ urlString: String) {
        guard !busy else { return }
        busy = true
        message = ""
        let hint = filenameHint.isEmpty ? nil : filenameHint
        Task { @MainActor in
            let result = await DocumentStore.shared.download(urlString: urlString, suggestedName: hint)
            switch result {
            case .success(let file):
                remoteFile = file
                message = "Downloaded \(file.lastPathComponent) — saved in Saved Documents."
            case .failure(let error):
                message = "Download failed: \(error.localizedDescription)"
            }
            busy = false
        }
    }
}

// MARK: - One linked document (court filings, opinions, orders, official pages)

struct DocumentLinkRow: View {
    let label: String
    let urlString: String
    var primary: Bool = false

    @State private var downloading = false
    @State private var saved: URL?
    @State private var error = ""
    @State private var previewTarget: URLBox?

    private var url: URL? { URL(string: urlString) }
    private var isPDF: Bool { urlString.lowercased().contains(".pdf") }
    private var prettyURL: String {
        guard let url else { return urlString }
        let host = url.host ?? ""
        let path = url.path
        let full = path.isEmpty || path == "/" ? host : host + path
        return full.count > 72 ? String(full.prefix(70)) + "…" : full
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .top, spacing: 9) {
                Image(systemName: isPDF ? "doc.richtext.fill" : "link")
                    .font(.system(size: 14, weight: .bold))
                    .foregroundStyle(isPDF ? Color(hex: 0xF87171) : Color(hex: 0x60A5FA))
                    .frame(width: 22, height: 22)
                    .background(RoundedRectangle(cornerRadius: 6, style: .continuous).fill((isPDF ? Color(hex: 0xF87171) : Color(hex: 0x60A5FA)).opacity(0.14)))
                VStack(alignment: .leading, spacing: 2) {
                    Text(label)
                        .font(.system(size: 13.5, weight: .bold, design: .rounded))
                        .foregroundStyle(Color.textPrimary)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(prettyURL)
                        .font(.system(size: 10.5, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                        .lineLimit(1)
                }
                Spacer(minLength: 4)
            }
            HStack(spacing: 7) {
                if let url {
                    Link(destination: url) { docPill("Open", "arrow.up.right.square", Color(hex: 0x60A5FA)) }
                        .buttonStyle(.plain)
                }
                if let saved {
                    ShareLink(item: saved) { docPill("Share", "square.and.arrow.up", .mint) }
                        .buttonStyle(.plain)
                    Button { previewTarget = URLBox(url: saved) } label: {
                        docPill("Preview", "eye", .textSoft)
                    }.buttonStyle(.plain)
                } else if downloading {
                    HStack(spacing: 6) {
                        ProgressView().controlSize(.small).tint(Color.gold)
                        Text("Downloading…").font(.system(size: 12, weight: .semibold, design: .rounded)).foregroundStyle(Color.textMuted)
                    }
                    .frame(height: 34)
                } else {
                    Button { download() } label: {
                        docPill(isPDF ? "Download PDF" : "Download", "arrow.down.circle", .gold, filled: primary)
                    }.buttonStyle(.plain).disabled(downloading)
                }
            }
            if let saved {
                Text("Saved as \(saved.lastPathComponent)")
                    .font(.system(size: 11, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color.mint)
                    .lineLimit(2)
            }
            if !error.isEmpty {
                Text(error)
                    .font(.system(size: 11.5, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color(hex: 0xFCA5A5))
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(11)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 12, fill: Color.surface2)
        .sheet(item: $previewTarget) { box in
            QuickLookPreview(url: box.url).ignoresSafeArea()
        }
    }

    private func download() {
        guard !downloading else { return }
        downloading = true
        error = ""
        Task { @MainActor in
            let result = await DocumentStore.shared.download(urlString: urlString)
            switch result {
            case .success(let file): saved = file
            case .failure(let err): error = "Download failed: \(err.localizedDescription)"
            }
            downloading = false
        }
    }
}

// MARK: - Saved Documents screen

struct SavedDocumentsView: View {
    @StateObject private var store = DocumentStore.shared
    @State private var previewTarget: URLBox?

    var body: some View {
        ZStack {
            AppBackground()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    recordTitle("Saved Documents & Audio", "Court filings, official records, saved reports and recorded scanner clips stored on this device. Tap a file to preview it, share it (AirDrop, Messages, Save to Files) or delete it. Files also appear in the Files app under Sherlock › Sherlock Downloads.")
                    if store.files.isEmpty {
                        VStack(spacing: 10) {
                            Image(systemName: "folder.badge.plus")
                                .font(.system(size: 28, weight: .semibold))
                                .foregroundStyle(Color.textFaint)
                            Text("No saved files yet")
                                .font(.system(size: 15.5, weight: .bold, design: .rounded))
                                .foregroundStyle(Color.textPrimary)
                            Text("In Court Cases, Offenders, Deeds, Burn Permits, the Crime & 911 Map or an incident's audio section, tap Download, Save report or Record clip. Your files will be listed here and can be shared or opened in the Files app.")
                                .font(.system(size: 12.5, weight: .medium, design: .rounded))
                                .foregroundStyle(Color.textMuted)
                                .multilineTextAlignment(.center)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 30)
                        .padding(.horizontal, 16)
                        .card(radius: 16)
                    } else {
                        HStack(spacing: 8) {
                            Text("\(store.files.count) FILE\(store.files.count == 1 ? "" : "S") · \(store.totalSizeText)")
                                .font(.system(size: 10.5, weight: .heavy, design: .rounded))
                                .tracking(1.1)
                                .foregroundStyle(Color.textMuted)
                            Spacer()
                            Button {
                                store.refresh()
                            } label: {
                                Label("Refresh", systemImage: "arrow.clockwise")
                                    .font(.system(size: 12, weight: .bold, design: .rounded))
                                    .foregroundStyle(Color.gold)
                            }.buttonStyle(.plain)
                        }
                        .padding(.horizontal, 2)
                        ForEach(store.files) { doc in
                            DocumentRow(doc: doc) { previewTarget = URLBox(url: doc.url) }
                        }
                    }
                    Text("Files are kept only on this device unless you share or save them elsewhere. Downloaded documents remain the property of the publishing court or agency — follow their terms and don't redistribute sealed, confidential or unlawfully obtained material.")
                        .font(.system(size: 10.5, weight: .regular, design: .rounded))
                        .foregroundStyle(Color.textFaint)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
        }
        .navigationTitle("Saved Documents")
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { store.refresh() }
        .sheet(item: $previewTarget) { box in
            QuickLookPreview(url: box.url).ignoresSafeArea()
        }
    }
}

struct DocumentRow: View {
    let doc: SavedDocument
    let onPreview: () -> Void
    @StateObject private var store = DocumentStore.shared
    @State private var confirmDelete = false

    private var icon: String {
        if doc.isPDF { return "doc.richtext.fill" }
        if doc.isAudio { return "waveform" }
        if doc.isImage { return "photo.fill" }
        switch doc.ext {
        case "html", "htm": return "globe"
        case "txt", "md": return "doc.text.fill"
        case "json", "csv": return "tablecells"
        default: return "doc.fill"
        }
    }

    private var tint: Color {
        if doc.isPDF { return Color(hex: 0xF87171) }
        if doc.isAudio { return Color.lilac }
        if doc.isImage { return Color.mint }
        if doc.ext == "html" || doc.ext == "htm" { return Color(hex: 0x60A5FA) }
        return Color.gold
    }

    var body: some View {
        HStack(spacing: 8) {
            Button(action: onPreview) {
                HStack(spacing: 10) {
                    Image(systemName: icon)
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundStyle(tint)
                        .frame(width: 40, height: 40)
                        .background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(tint.opacity(0.14)))
                    VStack(alignment: .leading, spacing: 2) {
                        Text(doc.name)
                            .font(.system(size: 13.5, weight: .bold, design: .rounded))
                            .foregroundStyle(Color.textPrimary)
                            .lineLimit(2)
                            .multilineTextAlignment(.leading)
                        Text("\(doc.kind) · \(doc.sizeText) · \(doc.dateText)")
                            .font(.system(size: 11, weight: .medium, design: .rounded))
                            .foregroundStyle(Color.textMuted)
                            .lineLimit(1)
                    }
                    Spacer(minLength: 4)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Preview \(doc.name)")
            ShareLink(item: doc.url) {
                Image(systemName: "square.and.arrow.up")
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(Color.gold)
                    .frame(width: 34, height: 34)
                    .background(Circle().fill(Color.surface3))
            }
            .accessibilityLabel("Share \(doc.name)")
            Button {
                confirmDelete = true
            } label: {
                Image(systemName: "trash")
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(Color(hex: 0xFCA5A5))
                    .frame(width: 34, height: 34)
                    .background(Circle().fill(Color.surface3))
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Delete \(doc.name)")
        }
        .padding(11)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 13, fill: Color.surface2)
        .confirmationDialog("Delete this file from this device?", isPresented: $confirmDelete, titleVisibility: .visible) {
            Button("Delete \(doc.name)", role: .destructive) { store.delete(doc) }
            Button("Cancel", role: .cancel) {}
        }
    }
}

extension DocumentStore {
    static func dateStamp() -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd HHmm"
        return f.string(from: Date())
    }
}
