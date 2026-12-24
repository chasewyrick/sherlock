import SwiftUI

/// Full details for one selected result, with a live page preview (title, description, image).
struct ResultDetailView: View {
    let result: SiteResult
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL
    @State private var preview: PagePreview?
    @State private var loadingPreview = false
    @State private var previewAsked = false
    @State private var copied = false

    var body: some View {
        NavigationStack {
            ZStack {
                AppBackground()
                ScrollView {
                    VStack(alignment: .leading, spacing: 14) {
                        headerCard
                        if let context = result.context, !context.isEmpty {
                            VStack(alignment: .leading, spacing: 6) {
                                Text(result.label != nil || result.status == .info ? "DETAILS" : "WHY THIS RESULT")
                                    .font(.system(size: 10, weight: .heavy, design: .rounded))
                                    .tracking(1.2)
                                    .foregroundStyle(Color.textMuted)
                                Text(context)
                                    .font(.system(size: 14, weight: .regular, design: .rounded))
                                    .foregroundStyle(Color.textSoft)
                                    .textSelection(.enabled)
                                    .frame(maxWidth: .infinity, alignment: .leading)
                            }
                            .padding(14)
                            .card(radius: 14)
                        }
                        if result.profileURL != nil {
                            previewCard
                        }
                        actionButtons
                    }
                    .padding(.horizontal, 18)
                    .padding(.vertical, 14)
                }
            }
            .navigationTitle(result.label != nil ? "Lookup result" : "Result details")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                        .font(.system(size: 16, weight: .bold, design: .rounded))
                        .foregroundStyle(Color.gold)
                }
            }
        }
        .preferredColorScheme(.dark)
        .tint(Color.gold)
        .onAppear { if !previewAsked { previewAsked = true; loadPreview() } }
    }

    private var headerCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .top, spacing: 10) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(result.site)
                        .font(.system(size: 22, weight: .heavy, design: .rounded))
                        .foregroundStyle(Color.textPrimary)
                    Text(result.domain.isEmpty ? "—" : result.domain)
                        .font(.system(size: 13, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                }
                Spacer(minLength: 6)
                StatusPill(status: result.status, labelText: result.displayLabel)
            }
            HStack(spacing: 10) {
                Label(result.timeText, systemImage: "timer")
                if let code = result.httpStatus {
                    Label("HTTP \(code)", systemImage: "network")
                }
            }
            .font(.system(size: 11.5, weight: .semibold, design: .rounded))
            .foregroundStyle(Color.textMuted)
            if let url = result.url.isEmpty ? nil : result.url {
                Text(url)
                    .font(.system(size: 11, weight: .medium, design: .monospaced))
                    .foregroundStyle(Color(hex: 0x60A5FA))
                    .textSelection(.enabled)
            }
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 16)
    }

    private var previewCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("LIVE PAGE PREVIEW")
                    .font(.system(size: 10, weight: .heavy, design: .rounded))
                    .tracking(1.2)
                    .foregroundStyle(Color.textMuted)
                Spacer()
                if loadingPreview {
                    ProgressView().controlSize(.small).tint(Color.gold)
                } else {
                    Button {
                        loadPreview()
                    } label: {
                        Label("Refresh", systemImage: "arrow.clockwise")
                            .font(.system(size: 12, weight: .bold, design: .rounded))
                            .foregroundStyle(Color.gold)
                    }
                    .buttonStyle(.plain)
                }
            }
            if loadingPreview && preview == nil {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small).tint(Color.gold)
                    Text("Fetching the live page title, description and image…")
                        .font(.system(size: 12.5, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                }
            } else if let preview {
                if let error = preview.error, !error.isEmpty {
                    Text("Preview unavailable: \(error)")
                        .font(.system(size: 12.5, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                } else {
                    if let imageURL = preview.imageURL, let url = URL(string: imageURL) {
                        AsyncImage(url: url) { phase in
                            switch phase {
                            case .success(let image):
                                image.resizable().scaledToFill()
                            case .failure:
                                placeholderImage
                            @unknown default:
                                placeholderImage
                            }
                        }
                        .frame(maxWidth: .infinity)
                        .frame(height: 170)
                        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Color.stroke, lineWidth: 1))
                    }
                    if let siteName = preview.siteName, !siteName.isEmpty {
                        Text(siteName.uppercased())
                            .font(.system(size: 9.5, weight: .heavy, design: .rounded))
                            .tracking(1.0)
                            .foregroundStyle(Color.gold)
                    }
                    if let title = preview.title, !title.isEmpty {
                        Text(title)
                            .font(.system(size: 15, weight: .bold, design: .rounded))
                            .foregroundStyle(Color.textPrimary)
                    }
                    if let desc = preview.description, !desc.isEmpty {
                        Text(desc)
                            .font(.system(size: 13, weight: .regular, design: .rounded))
                            .foregroundStyle(Color.textSoft)
                            .lineLimit(5)
                    }
                    if let status = preview.status {
                        Text("Fetched live · HTTP \(status)")
                            .font(.system(size: 10.5, weight: .medium, design: .rounded))
                            .foregroundStyle(Color.textFaint)
                    }
                }
            } else {
                Text("No preview loaded yet.")
                    .font(.system(size: 12.5, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textMuted)
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 16)
    }

    private var placeholderImage: some View {
        ZStack {
            Color.inkDeep
            Image(systemName: "photo")
                .font(.system(size: 26, weight: .semibold))
                .foregroundStyle(Color.textFaint)
        }
    }

    private var actionButtons: some View {
        VStack(spacing: 10) {
            if let url = result.profileURL {
                Button {
                    openURL(url)
                } label: {
                    HStack(spacing: 8) {
                        Image(systemName: "safari")
                        Text(result.status == .claimed ? "Open found profile / source" : "Open link in browser")
                    }
                    .font(.system(size: 15, weight: .heavy, design: .rounded))
                    .foregroundStyle(Color.inkOnGold)
                    .frame(maxWidth: .infinity)
                    .frame(height: 48)
                    .background(RoundedRectangle(cornerRadius: 13, style: .continuous).fill(LinearGradient(colors: [Color.goldBright, Color.gold], startPoint: .topLeading, endPoint: .bottomTrailing)))
                }
                .buttonStyle(.plain)
            }
            Button {
                UIPasteboard.general.string = result.url
                withAnimation(.easeInOut(duration: 0.15)) { copied = true }
                DispatchQueue.main.asyncAfter(deadline: .now() + 1.6) {
                    withAnimation(.easeInOut(duration: 0.15)) { copied = false }
                }
            } label: {
                Label(copied ? "Link copied" : "Copy link", systemImage: copied ? "checkmark" : "doc.on.doc")
                    .font(.system(size: 14, weight: .bold, design: .rounded))
                    .foregroundStyle(copied ? Color.mint : Color.textSoft)
                    .frame(maxWidth: .infinity)
                    .frame(height: 44)
                    .background(RoundedRectangle(cornerRadius: 13, style: .continuous).fill(Color.surface2))
                    .overlay(RoundedRectangle(cornerRadius: 13, style: .continuous).stroke(copied ? Color.mint.opacity(0.5) : Color.stroke, lineWidth: 1))
            }
            .buttonStyle(.plain)
            .disabled(result.url.isEmpty)
            .opacity(result.url.isEmpty ? 0.45 : 1)
        }
    }

    private func loadPreview() {
        guard let raw = result.url.isEmpty ? nil : result.url else { return }
        loadingPreview = true
        Task {
            let page = await ContactLookup.fetchPreview(for: raw, timeout: 12)
            await MainActor.run {
                preview = page
                loadingPreview = false
            }
        }
    }
}
