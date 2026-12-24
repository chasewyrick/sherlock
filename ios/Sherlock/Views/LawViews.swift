import SwiftUI
import UIKit

// MARK: - AI Lawyer chat (tab + sheet)

struct AIChatView: View {
    var embedded: Bool = true
    @EnvironmentObject private var store: SherlockStore
    @Environment(\.dismiss) private var dismiss
    @State private var input = ""
    @FocusState private var inputFocused: Bool

    /// Shared app-wide conversation and busy flag (persists across tabs, segments and the sheet).
    private var messages: [ChatMessage] { store.aiMessages }
    private var busy: Bool { store.aiBusy }

    private let quickPrompts: [(String, String)] = [
        ("Rights if arrested", "If I am arrested in North Carolina, what are my rights and what should I do?"),
        ("NC speeding ticket", "How does a speeding ticket work in North Carolina? What are the consequences of paying it versus fighting it?"),
        ("Security deposit", "What are my rights if my landlord in North Carolina will not return my security deposit?"),
        ("Small claims court", "How does small claims court work in North Carolina, and how do I file a case?"),
        ("Federal vs state charges", "What is the difference between federal and state criminal charges, and what happens after a federal arrest?"),
        ("Search & seizure", "What are my rights under the Fourth Amendment if police want to search my home or my car?"),
        ("Living wills & deeds", "How do living wills and advance directives work in North Carolina, and how are they recorded with the Register of Deeds?"),
    ]

    var body: some View {
        Group {
            if embedded {
                chatBody
            } else {
                NavigationStack {
                    chatBody
                        .navigationTitle("AI Lawyer")
                        .navigationBarTitleDisplayMode(.inline)
                        .toolbar {
                            ToolbarItem(placement: .confirmationAction) {
                                Button("Done") { dismiss() }.font(.system(size: 16, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                            }
                        }
                }
            }
        }
        .preferredColorScheme(.dark)
        .tint(Color.gold)
    }

    private var chatBody: some View {
        ZStack {
            AppBackground()
            VStack(spacing: 8) {
                header
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 10) {
                            if messages.isEmpty && store.aiResearch.isEmpty { welcomeCard }
                            if !store.aiResearch.isEmpty { researchCard }
                            ForEach(messages) { msg in messageBubble(msg) }
                            if busy { typingBubble.id("typing") }
                            Text("AI Lawyer gives general legal information, not legal advice, and is not a lawyer. No attorney-client relationship is created. Laws vary by state and change — verify with official sources and talk to a licensed attorney about your situation. Emergencies: call 911.")
                                .font(.system(size: 10.5, weight: .regular, design: .rounded))
                                .foregroundStyle(Color.textFaint)
                                .multilineTextAlignment(.center)
                                .frame(maxWidth: .infinity)
                                .padding(.horizontal, 10)
                                .padding(.top, 6)
                            Color.clear.frame(height: 1).id("bottom")
                        }
                        .padding(.horizontal, 16)
                        .padding(.vertical, 8)
                    }
                    .scrollDismissesKeyboard(.interactively)
                    .onAppear {
                        DispatchQueue.main.async { proxy.scrollTo("bottom", anchor: .bottom) }
                    }
                    .onChange(of: store.aiMessages.count) { _, _ in
                        withAnimation(.easeOut(duration: 0.2)) { proxy.scrollTo("bottom", anchor: .bottom) }
                    }
                    .onChange(of: store.aiBusy) { _, _ in
                        withAnimation(.easeOut(duration: 0.2)) { proxy.scrollTo("bottom", anchor: .bottom) }
                    }
                    .onChange(of: store.aiResearch.count) { _, _ in
                        withAnimation(.easeOut(duration: 0.2)) { proxy.scrollTo("bottom", anchor: .bottom) }
                    }
                }
                quickPromptsBar
                inputBar
                Spacer(minLength: 0).frame(height: 4)
            }
        }
    }

    private var header: some View {
        HStack(spacing: 10) {
            Image("Lawyer")
                .resizable()
                .interpolation(.high)
                .frame(width: 46, height: 46)
                .shadow(color: Color(hex: 0x60A5FA).opacity(0.35), radius: 10, x: 0, y: 4)
            VStack(alignment: .leading, spacing: 2) {
                Text("AI Lawyer")
                    .font(.system(size: 18, weight: .heavy, design: .rounded))
                    .foregroundStyle(Color.textPrimary)
                Text("General legal info for U.S. federal & state law (esp. North Carolina) — grounded in any live research you attach.")
                    .font(.system(size: 11, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 0)
            if !store.aiResearch.isEmpty || !messages.isEmpty {
                Button {
                    store.clearAIChat()
                } label: {
                    Image(systemName: "trash")
                        .font(.system(size: 13, weight: .bold))
                        .foregroundStyle(Color.textMuted)
                        .frame(width: 34, height: 34)
                        .background(Circle().fill(Color.surface))
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Clear chat and research")
            }
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
    }

    private var welcomeCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 10) {
                Image("Lawyer").resizable().frame(width: 46, height: 46).clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                Text("Ask me about the law")
                    .font(.system(size: 18, weight: .heavy, design: .rounded))
                    .foregroundStyle(Color.textPrimary)
            }
            Text("Criminal charges, arrests and rights, traffic tickets, landlord/tenant, family, employment, contracts, property, deeds and living wills — I know North Carolina law well and can explain how other states generally differ.")
                .font(.system(size: 13, weight: .medium, design: .rounded))
                .foregroundStyle(Color.textSoft)
                .fixedSize(horizontal: false, vertical: true)
            Text("Tip: the Records pages (Deeds, Courts, Offenders, Property, Burn Permits) and the Laws/Updates tabs have an “Ask AI” button that attaches their live results to the chat for grounded answers. You can also attach research right here:")
                .font(.system(size: 12, weight: .regular, design: .rounded))
                .foregroundStyle(Color.textMuted)
                .fixedSize(horizontal: false, vertical: true)
            researchToolsRow
            HStack(spacing: 7) {
                Button { store.openRecord(.courts) } label: { shortcutChip("Court cases", "building.columns.fill") }.buttonStyle(.plain)
                Button { store.openRecord(.incidents) } label: { shortcutChip("Crime & 911 map", "map.fill") }.buttonStyle(.plain)
                Button { store.openRecord(.savedDocuments) } label: { shortcutChip("Saved files", "folder.fill") }.buttonStyle(.plain)
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 16)
    }

    private func shortcutChip(_ title: String, _ symbol: String) -> some View {
        HStack(spacing: 5) {
            Image(systemName: symbol).font(.system(size: 10.5, weight: .bold))
            Text(title).font(.system(size: 11.5, weight: .bold, design: .rounded)).lineLimit(1)
        }
        .foregroundStyle(Color.gold)
        .padding(.horizontal, 9)
        .frame(height: 30)
        .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Color.gold.opacity(0.10)))
        .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(Color.gold.opacity(0.3), lineWidth: 1))
    }

    @State private var pickerSource = "deeds"
    @State private var pickerQuery = ""
    @State private var researchHint = ""

    private var researchToolsRow: some View {
        VStack(spacing: 6) {
            HStack(spacing: 6) {
                Picker("Source", selection: $pickerSource) {
                    Text("Register of Deeds").tag("deeds")
                    Text("Court cases").tag("courts")
                    Text("Offenders & records").tag("offenders")
                    Text("Property & utilities").tag("property")
                    Text("Law updates").tag("updates")
                }
                .pickerStyle(.menu)
                .tint(Color.gold)
                .font(.system(size: 12.5, weight: .bold, design: .rounded))
                Spacer(minLength: 0)
            }
            HStack(spacing: 6) {
                TextField("Name, case number, address or keyword", text: $pickerQuery)
                    .font(.system(size: 13, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textPrimary)
                    .autocorrectionDisabled()
                    .padding(.horizontal, 10)
                    .frame(height: 36)
                    .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Color.inkDeep))
                    .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(Color.stroke, lineWidth: 1))
                Button {
                    attachResearch(source: pickerSource, query: pickerQuery)
                } label: {
                    Text("Attach live results")
                        .font(.system(size: 12.5, weight: .heavy, design: .rounded))
                        .foregroundStyle(Color.gold)
                        .padding(.horizontal, 10)
                        .frame(height: 36)
                        .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Color.gold.opacity(0.12)))
                        .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(Color.gold.opacity(0.45), lineWidth: 1))
                }
                .buttonStyle(.plain)
            }
            if !researchHint.isEmpty {
                Text(researchHint)
                    .font(.system(size: 11.5, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color.amber)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var researchCard: some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack {
                Text("LIVE RESEARCH ATTACHED (\(store.aiResearch.count))")
                    .font(.system(size: 9.5, weight: .heavy, design: .rounded)).tracking(1.1).foregroundStyle(Color(hex: 0xBFDBFE))
                Spacer()
                Button("Clear research") { store.clearResearch() }
                    .font(.system(size: 11.5, weight: .bold, design: .rounded)).foregroundStyle(Color.gold).buttonStyle(.plain)
            }
            ForEach(store.aiResearch) { item in
                Text("📎 \(item.label)")
                    .font(.system(size: 12, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color(hex: 0xBFDBFE))
                    .fixedSize(horizontal: false, vertical: true)
            }
            Text("Answers below are grounded in this live data. Never invent records — ask the AI to explain or summarize what was found.")
                .font(.system(size: 10.5, weight: .medium, design: .rounded))
                .foregroundStyle(Color.textMuted)
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color(hex: 0x12243D).opacity(0.85)))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Color(hex: 0x2B4C7E), lineWidth: 1))
    }

    private func messageBubble(_ msg: ChatMessage) -> some View {
        Group {
            if msg.role == "user" {
                HStack {
                    Spacer(minLength: 44)
                    Text(msg.content)
                        .font(.system(size: 14, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textPrimary)
                        .padding(11)
                        .background(RoundedRectangle(cornerRadius: 14, style: .continuous).fill(Color(hex: 0x14233B)))
                        .textSelection(.enabled)
                }
            } else {
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(spacing: 6) {
                            Image("Lawyer").resizable().frame(width: 20, height: 20).clipShape(RoundedRectangle(cornerRadius: 5))
                            Text("AI Lawyer").font(.system(size: 12, weight: .heavy, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                        }
                        Text(msg.content)
                            .font(.system(size: 14, weight: .regular, design: .rounded))
                            .foregroundStyle(Color.textSoft)
                            .fixedSize(horizontal: false, vertical: true)
                            .textSelection(.enabled)
                    }
                    .padding(12)
                    .background(RoundedRectangle(cornerRadius: 14, style: .continuous).fill(Color(hex: 0x0E1525)))
                    .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).stroke(Color.stroke, lineWidth: 1))
                    Spacer(minLength: 20)
                }
            }
        }
    }

    private var typingBubble: some View {
        HStack(spacing: 8) {
            ProgressView().controlSize(.small).tint(Color.gold)
            Text("AI Lawyer is researching and writing an answer…")
                .font(.system(size: 12.5, weight: .medium, design: .rounded))
                .foregroundStyle(Color.textMuted)
        }
        .padding(10)
        .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color(hex: 0x0E1525)))
    }

    private var quickPromptsBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 7) {
                ForEach(Array(quickPrompts.enumerated()), id: \.offset) { entry in
                    let item = entry.element
                    Button {
                        send(item.1)
                    } label: {
                        Text(item.0)
                            .font(.system(size: 12, weight: .bold, design: .rounded))
                            .foregroundStyle(Color.textSoft)
                            .padding(.horizontal, 11)
                            .padding(.vertical, 7)
                            .background(Capsule().fill(Color.surface2))
                            .overlay(Capsule().stroke(Color.stroke, lineWidth: 1))
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 2)
        }
        .opacity(busy ? 0.45 : 1)
        .disabled(busy)
    }

    private var inputBar: some View {
        HStack(spacing: 8) {
            TextField("Ask a legal question…", text: $input, prompt: Text("Ask a legal question… e.g. What are my rights if I'm arrested in NC?").foregroundColor(Color.textFaint), axis: .vertical)
                .lineLimit(1...4)
                .font(.system(size: 14.5, weight: .medium, design: .rounded))
                .foregroundStyle(Color.textPrimary)
                .focused($inputFocused)
                .padding(.horizontal, 12)
                .padding(.vertical, 9)
                .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.inkDeep))
                .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(inputFocused ? Color.gold : Color.strokeStrong, lineWidth: 1))
            Button {
                send(nil)
            } label: {
                Image(systemName: "arrow.up")
                    .font(.system(size: 17, weight: .heavy))
                    .foregroundStyle(Color.inkOnGold)
                    .frame(width: 46, height: 46)
                    .background(Circle().fill(busy || input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? Color.gold.opacity(0.35) : Color.gold))
            }
            .buttonStyle(.plain)
            .disabled(busy || input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            .accessibilityLabel("Send question")
        }
        .padding(.horizontal, 16)
    }

    private func send(_ raw: String?) {
        let text = (raw ?? input).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !busy else { return }
        let history = store.aiMessages.map { (role: $0.role, content: $0.content) }
        store.aiMessages.append(ChatMessage(role: "user", content: text))
        if raw == nil { input = "" }
        store.aiBusy = true
        let context = store.aiResearch.map { "[\($0.label)]\n\($0.text)" }.joined(separator: "\n\n")
        Task { @MainActor in
            do {
                let answer = try await AIService.ask(question: text, history: history, context: context)
                store.aiMessages.append(ChatMessage(role: "assistant", content: answer))
            } catch {
                store.aiMessages.append(ChatMessage(role: "assistant", content: "⚠ I couldn't get an answer right now: \(error.localizedDescription)\n\nCheck your internet connection and try again, or ask a shorter question."))
            }
            store.aiBusy = false
        }
    }

    /// Pull live research from local sources and attach it to the AI context (runs on the main actor; network happens in services).
    private func attachResearch(source: String, query rawQuery: String) {
        let q = rawQuery.trimmingCharacters(in: .whitespacesAndNewlines)
        if q.isEmpty && source != "updates" {
            researchHint = "Enter a name / case number / address / keyword first, then press Attach live results."
            return
        }
        researchHint = "Searching live local sources…"
        Task { @MainActor in
            var label = "Live research"
            var context = ""
            do {
                switch source {
                case "deeds":
                    let portal = DeedsService.selectedPortal()
                    let res = await DeedsService.search(portal: portal, query: q, first: "", filterAdvance: false, dateFrom: "", dateTo: "", indexType: "CRP")
                    guard res.ok else { throw NSError(domain: "AI", code: 1, userInfo: [NSLocalizedDescriptionKey: res.message]) }
                    label = "Register of Deeds — \(portal.name) · “\(q)” · \(res.rows.count) of \(res.total) index rows"
                    context = res.contextText()
                case "courts":
                    let res = await CourtService.lookup(q)
                    guard !res.allHits.isEmpty else { throw NSError(domain: "AI", code: 2, userInfo: [NSLocalizedDescriptionKey: "No court cases found."]) }
                    label = "Court cases — “\(q)” · \(res.ncAppellate.count) NC appellate + \(res.opinions.count) opinions + \(res.dockets.count) dockets"
                    context = res.contextText()
                case "offenders":
                    let text = q
                    if Int(text.filter { $0.isNumber }) != nil || text.contains(",") || text.contains(" ") && text.range(of: "^\\d", options: .regularExpression) != nil {
                        let res = try await OffenderService.nearby(address: text, radius: 3)
                        var lines = ["NC Sex Offender Registry — near \(res.center.address) (within 3 miles): \(res.message)"]
                        for (i, p) in res.pins.prefix(12).enumerated() {
                            lines.append("\(i + 1). \(p.name) (SRN \(p.srn)) · \(p.address), \(p.city), \(p.state) \(p.zip) · \(String(format: "%.2f", p.distance)) miles away\(p.predator ? " · PREDATOR" : "")")
                        }
                        lines.append("Official registry: https://sexoffender.ncsbi.gov/ — registry data can lag; verify with the sheriff's office.")
                        label = "NC Sex Offender Registry — near \(res.center.address) · \(res.pins.count) registered offenders"
                        context = lines.joined(separator: "\n")
                    } else {
                        let nm = DeedsService.parseName(text, first: "")
                        async let regCall = try? await OffenderService.searchRegistry(first: nm.first, last: nm.last, limit: 4)
                        async let dacCall = try? await OffenderService.searchDAC(first: nm.first, last: nm.last, limit: 4)
                        let reg = await regCall, dac = await dacCall
                        let regs = reg?.records ?? [], dacs = dac?.records ?? []
                        guard !regs.isEmpty || !dacs.isEmpty else { throw NSError(domain: "AI", code: 3, userInfo: [NSLocalizedDescriptionKey: "No criminal records matched."]) }
                        var lines = ["NC criminal records for “\(q)” — NC SBI Registry: \(regs.count) record(s); NC DAC: \(dacs.count) record(s)."]
                        for rec in regs {
                            lines.append("[NC SBI Registry] \(rec.name) (SRN \(rec.srn), age \(rec.age), \(rec.registrationStatus)) — \(rec.fullAddress).")
                            for off in rec.offenses { lines.append("   Conviction: \(off.summary) (statute \(off.statute); probation \(off.probation); confinement \(off.confinement))") }
                            lines.append("   Official record: \(rec.detailURL)")
                        }
                        for rec in dacs {
                            lines.append("[NC DAC] \(rec.name) (offender #\(rec.offenderID), age \(rec.age), \(rec.sex) \(rec.race)) — status \(rec.inmateStatus).")
                            if !rec.incarceration.isEmpty { lines.append("   Incarceration: " + rec.incarceration.prefix(6).map { "\($0.key): \($0.value)" }.joined(separator: "; ")) }
                            for ch in rec.charges.prefix(8) { lines.append("   Charge: \(ch.offense) · offense date \(ch.offenseDate) · \(ch.type) \(ch.classCode) · docket \(ch.docket)") }
                            lines.append("   Official record: \(rec.detailURL)")
                        }
                        lines.append("An arrest/charge is not a conviction; only a court decides guilt. Trial-court case files: NC eCourts Portal (https://portal-nc.tylertech.cloud/Portal/).")
                        label = "NC criminal records — “\(q)” · \(regs.count) registry + \(dacs.count) DAC record(s)"
                        context = lines.joined(separator: "\n")
                    }
                case "property":
                    let res = await PropertyService.lookup(q)
                    if let err = res.error { throw NSError(domain: "AI", code: 4, userInfo: [NSLocalizedDescriptionKey: err]) }
                    label = "Property & utilities — \(res.location?.address ?? q) · \(res.rows.count) records"
                    context = PropertyService.contextText(res)
                case "updates":
                    let lc = LawUpdatesService.loadLocation()
                    let feed = await LawUpdatesService.fetch(state: lc.state, city: lc.city, county: lc.county)
                    guard feed.total > 0 else { throw NSError(domain: "AI", code: 5, userInfo: [NSLocalizedDescriptionKey: "No recent law-update items were returned."]) }
                    label = "Law updates — \(feed.locationText) · \(feed.total) live items"
                    context = feed.contextText()
                default:
                    break
                }
                store.attachResearch(label: label, context: context)
                researchHint = ""
            } catch {
                researchHint = "Live research failed: \(error.localizedDescription). You can still ask the AI a general question."
            }
        }
    }
}

// MARK: - Laws & AI tab (Laws / Updates / AI Lawyer)

struct LegalHomeView: View {
    @State private var segment = 0

    var body: some View {
        ZStack {
            AppBackground()
            VStack(spacing: 0) {
                recordTitle("Laws, Updates & Official Sources", "Search live federal regulations and rules, open official state law sources, and follow live gun/driving law updates for your area. Ask the AI Lawyer tab for plain-English explanations.")
                    .padding(.horizontal, 16)
                    .padding(.top, 4)
                Picker("Laws", selection: $segment) {
                    Text("Laws & Sources").tag(0)
                    Text("Law Updates").tag(1)
                }
                .pickerStyle(.segmented)
                .padding(.horizontal, 16)
                .padding(.top, 8)
                .padding(.bottom, 4)
                ZStack {
                    LawLookupView()
                        .opacity(segment == 0 ? 1 : 0)
                        .allowsHitTesting(segment == 0)
                        .accessibilityHidden(segment != 0)
                    LawUpdatesView()
                        .opacity(segment == 1 ? 1 : 0)
                        .allowsHitTesting(segment == 1)
                        .accessibilityHidden(segment != 1)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .onChange(of: segment) { _, _ in
            UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
        }
    }
}

// MARK: - Law lookup (eCFR + Federal Register + official state sources)

struct LawLookupView: View {
    @EnvironmentObject private var store: SherlockStore
    @State private var query = ""
    @State private var scopeIndex = 0
    @State private var busy = false
    @State private var hits: [LegalHit] = []
    @State private var errors: [String] = []
    @State private var searched = false
    @State private var message = ""
    @State private var showSources = true

    private var scopeKey: String { ["all", "federal", "state"][scopeIndex] }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                Text("Search live federal regulations (eCFR) and Federal Register rules & notices, or open official state law sources. For plain-English answers, ask the AI Lawyer who can use these results.")
                    .font(.system(size: 12.5, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textMuted)
                    .fixedSize(horizontal: false, vertical: true)
                VStack(spacing: 9) {
                    TextField("Search legal topics — e.g. speeding, security deposit, search warrant", text: $query, prompt: Text("Search legal topics — e.g. speeding, security deposit…").foregroundColor(Color.textFaint))
                        .font(.system(size: 14.5, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textPrimary)
                        .autocorrectionDisabled()
                        .padding(.horizontal, 12)
                        .frame(height: 42)
                        .background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(Color.inkDeep))
                        .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Color.strokeStrong, lineWidth: 1))
                        .onSubmit { search() }
                    Picker("Scope", selection: $scopeIndex) {
                        Text("All sources").tag(0)
                        Text("Federal").tag(1)
                        Text("State").tag(2)
                    }
                    .pickerStyle(.segmented)
                    Button { search() } label: {
                        PrimaryButtonLabel(title: "Search laws", icon: "book.closed.fill", enabled: !busy && !query.trimmingCharacters(in: .whitespaces).isEmpty)
                    }.buttonStyle(.plain).disabled(busy || query.trimmingCharacters(in: .whitespaces).isEmpty)
                }
                .padding(14).card(radius: 16)

                if busy {
                    HStack(spacing: 8) {
                        ProgressView().controlSize(.small).tint(Color.gold)
                        Text("Searching eCFR and the Federal Register live…").font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                    }
                }
                if !message.isEmpty {
                    Text(message).font(.system(size: 12.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textSoft).fixedSize(horizontal: false, vertical: true)
                }
                if !errors.isEmpty {
                    StatusBanner(kind: "warn", title: "Some sources did not answer", subtitle: errors.joined(separator: " · "))
                }
                if !hits.isEmpty {
                    AskAIButton(title: "Ask AI Lawyer about these results") { askAI() }
                    ForEach(hits) { hit in hitCard(hit) }
                } else if searched && message.isEmpty && !busy {
                    StatusBanner(kind: "warn", title: "No results", subtitle: "Try simpler keywords or use the official sources below.")
                }

                Button {
                    withAnimation(.easeInOut(duration: 0.15)) { showSources.toggle() }
                } label: {
                    HStack {
                        Text("OFFICIAL FEDERAL & STATE LAW SOURCES").font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color.textMuted)
                        Spacer()
                        Image(systemName: showSources ? "chevron.up" : "chevron.down").font(.system(size: 11, weight: .bold)).foregroundStyle(Color.textMuted)
                    }
                }.buttonStyle(.plain).padding(.top, 4)
                if showSources {
                    VStack(spacing: 8) {
                        ForEach(Array(LegalService.lawSources.enumerated()), id: \.offset) { entry in
                            let src = entry.element
                            if let url = URL(string: src.url) {
                                Link(destination: url) {
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(src.name).font(.system(size: 13.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                                        Text(src.note).font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted).fixedSize(horizontal: false, vertical: true)
                                    }.frame(maxWidth: .infinity, alignment: .leading).padding(10).card(radius: 11, fill: Color.surface2)
                                }
                            }
                        }
                        Text("NORTH CAROLINA GENERAL STATUTES BY TOPIC").font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color.textMuted).frame(maxWidth: .infinity, alignment: .leading).padding(.top, 4)
                        ForEach(Array(LegalService.ncTopics.enumerated()), id: \.offset) { entry in
                            let topic = entry.element
                            if let url = URL(string: topic.url) {
                                Link(destination: url) {
                                    HStack {
                                        Text(topic.name).font(.system(size: 13, weight: .semibold, design: .rounded)).foregroundStyle(Color.textSoft)
                                        Spacer()
                                        Image(systemName: "arrow.up.right").font(.system(size: 10, weight: .bold)).foregroundStyle(Color.textFaint)
                                    }.padding(.horizontal, 11).padding(.vertical, 9).card(radius: 10, fill: Color.surface2)
                                }
                            }
                        }
                    }
                }
                Text("General legal information only — not legal advice. Public legal sources can lag or contain errors; verify with the official statute, regulation or court.")
                    .font(.system(size: 10.5, weight: .regular, design: .rounded)).foregroundStyle(Color.textFaint)
            }
            .padding(.horizontal, 16)
            .padding(.top, 8)
            .padding(.bottom, 26)
        }
        .scrollDismissesKeyboard(.interactively)
    }

    private func hitCard(_ hit: LegalHit) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(hit.title).font(.system(size: 14.5, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary).fixedSize(horizontal: false, vertical: true)
            Text([hit.citation, hit.kind, hit.source, hit.date].filter { !$0.isEmpty }.joined(separator: " · "))
                .font(.system(size: 11.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.gold)
            if !hit.snippet.isEmpty {
                Text(hit.snippet).font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textSoft).fixedSize(horizontal: false, vertical: true)
            }
            if let url = URL(string: hit.url) {
                Link(destination: url) {
                    Label("Open official source", systemImage: "arrow.up.right.square").font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                }
            }
        }
        .padding(12).frame(maxWidth: .infinity, alignment: .leading).card(radius: 13, fill: Color.surface2)
    }

    private func search() {
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty, !busy else { return }
        busy = true; errors = []; hits = []; message = ""; searched = false
        if scopeKey == "state" {
            message = "State law lookup uses the official state sources below (NC General Assembly, eCourts, LawHelpNC). Open a source, or ask the AI Lawyer to explain a North Carolina rule in plain English."
            busy = false; searched = true
            return
        }
        Task { @MainActor in
            do {
                let res = try await LegalService.searchLaws(q, scope: scopeKey)
                hits = res.hits
                errors = res.errors
                message = hits.isEmpty ? "No federal results matched. Try different keywords or use the official sources below." : "\(hits.count) live result(s) from eCFR & Federal Register — open a result for the official source."
            } catch {
                errors = [error.localizedDescription]
                message = "Law search failed. Check your internet connection and try again."
            }
            searched = true
            busy = false
        }
    }

    private func askAI() {
        var lines: [String] = []
        for h in hits.prefix(6) {
            lines.append("- [\(h.source)] \(h.citation.isEmpty ? h.title : h.citation): \(h.snippet) — \(h.url)")
        }
        let context = "Live law-search results for “\(query)” (eCFR / Federal Register):\n" + lines.joined(separator: "\n")
        store.openAI(label: "Law search — “\(query)” · \(hits.count) results", context: context)
    }
}

// MARK: - Law updates feed

struct LawUpdatesView: View {
    @EnvironmentObject private var store: SherlockStore
    @State private var stateCode = "NC"
    @State private var county = "Rowan"
    @State private var city = ""
    @State private var topicKey = "all"
    @State private var feed: LawUpdateFeed?
    @State private var busy = false
    @State private var error: String?
    @State private var loaded = false
    @State private var status = ""

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                Text("Live updates on new gun laws, driving laws and more for your city, county, state and the whole U.S. News from Google News RSS; federal rules from the official Federal Register.")
                    .font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted).fixedSize(horizontal: false, vertical: true)
                VStack(alignment: .leading, spacing: 9) {
                    HStack(spacing: 8) {
                        Text("LOCATION").font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color.textMuted)
                        Spacer()
                    }
                    HStack(spacing: 8) {
                        Picker("State", selection: $stateCode) {
                            ForEach(USStates.all) { s in Text("\(s.name) (\(s.code))").tag(s.code) }
                        }.tint(Color.gold).font(.system(size: 13.5, weight: .bold, design: .rounded))
                        Spacer(minLength: 0)
                        Picker("Topics", selection: $topicKey) {
                            Text("All topics").tag("all")
                            ForEach(LawUpdatesService.topics) { t in Text(t.title).tag(t.key) }
                        }.tint(Color.gold).font(.system(size: 13.5, weight: .bold, design: .rounded))
                    }
                    HStack(spacing: 8) {
                        TextField("County — e.g. Rowan", text: $county, prompt: Text("County — e.g. Rowan").foregroundColor(Color.textFaint))
                            .font(.system(size: 13.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textPrimary)
                            .padding(.horizontal, 10).frame(height: 38)
                            .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color.inkDeep))
                            .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(Color.stroke, lineWidth: 1))
                        TextField("City — e.g. Salisbury", text: $city, prompt: Text("City — e.g. Salisbury").foregroundColor(Color.textFaint))
                            .font(.system(size: 13.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textPrimary)
                            .padding(.horizontal, 10).frame(height: 38)
                            .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color.inkDeep))
                            .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(Color.stroke, lineWidth: 1))
                    }
                    Button { load() } label: {
                        PrimaryButtonLabel(title: "Get updates", icon: "newspaper.fill", enabled: !busy)
                    }.buttonStyle(.plain).disabled(busy)
                    if !status.isEmpty {
                        Text(status).font(.system(size: 12, weight: .semibold, design: .rounded)).foregroundStyle(Color.textSoft).fixedSize(horizontal: false, vertical: true)
                    }
                }
                .padding(14).card(radius: 16)

                if busy {
                    HStack(spacing: 8) {
                        ProgressView().controlSize(.small).tint(Color.gold)
                        Text("Fetching live updates from Google News RSS and the Federal Register…").font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                    }
                }
                if let error { StatusBanner(kind: "bad", title: "Could not fetch updates", subtitle: error) }
                if let feed {
                    if feed.total > 0 {
                        AskAIButton(title: "Ask AI to summarize these updates") {
                            store.openAI(label: "Law updates — \(feed.locationText)", context: feed.contextText())
                        }
                    }
                    if !feed.errors.isEmpty {
                        StatusBanner(kind: "warn", title: "Feed note", subtitle: feed.errors.joined(separator: " · "))
                    }
                    if feed.total == 0 {
                        StatusBanner(kind: "warn", title: "No recent updates matched", subtitle: "Try clearing the county/city (for statewide/national updates) or choose All topics.")
                    }
                    ForEach(feed.topics) { topic in
                        if !topic.items.isEmpty {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(topic.title).font(.system(size: 16, weight: .heavy, design: .rounded)).foregroundStyle(Color.textPrimary)
                                Text(topic.desc).font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                            }.padding(.top, 6)
                            ForEach(topic.items) { item in updateCard(item) }
                        }
                    }
                    VStack(alignment: .leading, spacing: 6) {
                        Text("OFFICIAL SOURCES TO VERIFY").font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color.textMuted)
                        ForEach(Array(LawUpdatesService.officialLinks(state: stateCode).enumerated()), id: \.offset) { entry in
                            let link = entry.element
                            if let url = URL(string: link.url) {
                                Link(destination: url) {
                                    Label(link.title, systemImage: "arrow.up.right.square").font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                                }
                            }
                        }
                    }
                    .padding(12).frame(maxWidth: .infinity, alignment: .leading).card(radius: 13, fill: Color.surface2)
                }
                Text("News headlines are leads, not legal advice. Confirm every change with the official statute, rule or agency before acting on it.")
                    .font(.system(size: 10.5, weight: .regular, design: .rounded)).foregroundStyle(Color.textFaint)
            }
            .padding(.horizontal, 16)
            .padding(.top, 8)
            .padding(.bottom, 26)
        }
        .scrollDismissesKeyboard(.interactively)
        .onAppear {
            guard !loaded else { return }
            loaded = true
            let loc = LawUpdatesService.loadLocation()
            stateCode = loc.state; county = loc.county; city = loc.city
            load()
        }
    }

    private func tagColor(_ scope: String) -> Color {
        switch scope {
        case "local": return Color.gold
        case "state": return Color(hex: 0x60A5FA)
        default: return Color.mint
        }
    }

    private func updateCard(_ item: LawUpdateItem) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            if let url = URL(string: item.link) {
                Link(destination: url) {
                    Text(item.title).font(.system(size: 14, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                }
            } else {
                Text(item.title).font(.system(size: 14, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary)
            }
            Text("[\(item.scope.uppercased())] \(item.kind)\(item.date.isEmpty ? "" : " · \(item.date)")\(item.source.isEmpty ? "" : " · \(item.source)")")
                .font(.system(size: 11, weight: .bold, design: .rounded)).foregroundStyle(tagColor(item.scope))
            if !item.summary.isEmpty && !item.summary.lowercased().hasPrefix(String(item.title.lowercased().prefix(30))) {
                Text(item.summary).font(.system(size: 12, weight: .medium, design: .rounded)).foregroundStyle(Color.textSoft).fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(11).frame(maxWidth: .infinity, alignment: .leading).card(radius: 12, fill: Color(hex: 0x0E1525))
    }

    private func load() {
        guard !busy else { return }
        busy = true; error = nil
        LawUpdatesService.saveLocation(state: stateCode, city: city, county: county)
        let st = stateCode, ct = city, co = county, topics = topicKey == "all" ? nil : [topicKey]
        Task { @MainActor in
            let result = await LawUpdatesService.fetch(state: st, city: ct, county: co, topicKeys: topics)
            feed = result
            status = "Updated \(result.fetchedAt) · \(result.total) live update(s) for \(result.locationText)"
            busy = false
        }
    }
}
