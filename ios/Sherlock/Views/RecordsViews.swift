import CoreLocation
import MapKit
import SwiftUI

// MARK: - Small shared helpers for tool pages

func recordTitle(_ title: String, _ subtitle: String) -> some View {
    VStack(alignment: .leading, spacing: 4) {
        Text(title)
            .font(.system(size: 26, weight: .heavy, design: .rounded))
            .foregroundStyle(Color.textPrimary)
        Text(subtitle)
            .font(.system(size: 12.5, weight: .medium, design: .rounded))
            .foregroundStyle(Color.textMuted)
            .fixedSize(horizontal: false, vertical: true)
    }
    .frame(maxWidth: .infinity, alignment: .leading)
    .padding(.top, 4)
}

struct ToolInfoCard: View {
    let icon: String
    let color: Color
    let title: String
    let subtitle: String

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: icon)
                .font(.system(size: 19, weight: .semibold))
                .foregroundStyle(color)
                .frame(width: 42, height: 42)
                .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(color.opacity(0.14)))
            VStack(alignment: .leading, spacing: 3) {
                Text(title)
                    .font(.system(size: 16, weight: .bold, design: .rounded))
                    .foregroundStyle(Color.textPrimary)
                    .multilineTextAlignment(.leading)
                Text(subtitle)
                    .font(.system(size: 12, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textMuted)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 4)
            Image(systemName: "chevron.right")
                .font(.system(size: 12, weight: .bold))
                .foregroundStyle(Color.textFaint)
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 16)
    }
}

struct PrimaryButtonLabel: View {
    let title: String
    var icon: String = "magnifyingglass"
    var enabled: Bool = true

    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: icon)
            Text(title).font(.system(size: 15.5, weight: .heavy, design: .rounded))
        }
        .foregroundStyle(Color.inkOnGold)
        .frame(maxWidth: .infinity)
        .frame(height: 46)
        .background(
            RoundedRectangle(cornerRadius: 13, style: .continuous)
                .fill(LinearGradient(colors: [Color.goldBright, Color.gold], startPoint: .topLeading, endPoint: .bottomTrailing))
        )
        .opacity(enabled ? 1 : 0.45)
    }
}

struct FormField: View {
    let title: String
    let placeholder: String
    @Binding var text: String
    var keyboard: UIKeyboardType = .default
    var capitalization: TextInputAutocapitalization = .words

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title)
                .font(.system(size: 11, weight: .bold, design: .rounded))
                .foregroundStyle(Color.textMuted)
            TextField(placeholder, text: $text, prompt: Text(placeholder).foregroundColor(Color.textFaint))
                .font(.system(size: 14.5, weight: .medium, design: .rounded))
                .foregroundStyle(Color.textPrimary)
                .keyboardType(keyboard)
                .textInputAutocapitalization(capitalization)
                .autocorrectionDisabled()
                .padding(.horizontal, 12)
                .frame(height: 38)
                .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color.inkDeep))
                .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(Color.stroke, lineWidth: 1))
        }
    }
}

struct StatusBanner: View {
    let kind: String   // ok | warn | bad | info
    let title: String
    var subtitle: String = ""

    private var colors: (Color, Color) {
        switch kind {
        case "ok": return (Color.mint, Color(hex: 0x123A2E))
        case "warn": return (Color.amber, Color(hex: 0x3A2E12))
        case "bad": return (Color(hex: 0xF87171), Color(hex: 0x3E1A1A))
        default: return (Color(hex: 0x60A5FA), Color(hex: 0x12243D))
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title)
                .font(.system(size: 14.5, weight: .heavy, design: .rounded))
                .foregroundStyle(colors.0)
            if !subtitle.isEmpty {
                Text(subtitle)
                    .font(.system(size: 12.5, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textSoft)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(colors.1.opacity(0.65)))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(colors.0.opacity(0.55), lineWidth: 1))
    }
}

struct AskAIButton: View {
    let title: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 8) {
                Image("Lawyer").resizable().frame(width: 22, height: 22).clipShape(RoundedRectangle(cornerRadius: 6))
                Text(title).font(.system(size: 13.5, weight: .bold, design: .rounded))
            }
            .foregroundStyle(Color(hex: 0xBFDBFE))
            .frame(maxWidth: .infinity)
            .frame(height: 44)
            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color(hex: 0x60A5FA).opacity(0.12)))
            .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Color(hex: 0x60A5FA).opacity(0.45), lineWidth: 1))
        }
        .buttonStyle(.plain)
    }
}

// MARK: - Records hub

struct RecordsHomeView: View {
    @EnvironmentObject private var store: SherlockStore
    @State private var query = ""

    private struct ToolItem: Identifiable {
        let id: String
        let title: String
        let subtitle: String
        let icon: String
        let color: Color
        let route: RecordRoute
    }

    private let sections: [(String, [ToolItem])] = [
        ("CRIME, CALLS & COURTS", [
            ToolItem(id: "incidents", title: "Crime, 911 Calls & Police Reports — Live Map",
                     subtitle: "Live map of 911 calls, police dispatch calls and crime reports (Seattle, Cincinnati, Montgomery County, New Orleans, Chicago, Dallas, NYPD) with nearby scanner audio, recordable clips and full incident details",
                     icon: "map.fill", color: Color(hex: 0xF87171), route: .incidents),
            ToolItem(id: "offenders", title: "Offenders & Criminal Records",
                     subtitle: "NC Sex Offender Registry live map (near an address) + NC DAC criminal sentences, incarceration and full charge history (by name)",
                     icon: "shield.lefthalf.filled", color: Color(hex: 0xF87171), route: .offenders),
            ToolItem(id: "courts", title: "Court Cases — Details & Documents",
                     subtitle: "NC appellate dockets & opinions + CourtListener opinions and RECAP filings; full case details, downloadable case documents, docket links, save & share",
                     icon: "building.columns.fill", color: Color(hex: 0x60A5FA), route: .courts),
            ToolItem(id: "saved", title: "Saved Documents, Reports & Audio Clips",
                     subtitle: "Preview, share, save to Files or delete every document, report and scanner clip saved on this device",
                     icon: "folder.fill", color: Color.mint, route: .savedDocuments),
        ]),
        ("PROPERTY, DEEDS & PERMITS", [
            ToolItem(id: "deeds", title: "Register of Deeds — Living Wills & Documents",
                     subtitle: "Live Rowan County (NC) Cott eSearch index, full index-entry details, saved search reports + add your own state and city/county Register of Deeds",
                     icon: "doc.text.fill", color: Color.mint, route: .deeds),
            ToolItem(id: "property", title: "Property & Utilities",
                     subtitle: "NC OneMap parcel boundary, owner & public mailing address, tax values, power lines, water/pipelines and 811 dig info",
                     icon: "house.fill", color: Color.gold, route: .property),
            ToolItem(id: "burn", title: "Burn Permits — N.C. Forest Service",
                     subtitle: "Check your burning address & county, describe what you're burning and apply for an official online permit (Rowan County & statewide)",
                     icon: "flame.fill", color: Color(hex: 0xFB923C), route: .burn),
        ]),
        ("DEVICES & LOOKUPS", [
            ToolItem(id: "imei", title: "IMEI & Device Lookup",
                     subtitle: "Validate an IMEI and identify the phone or device model from the open TAC database",
                     icon: "iphone", color: Color.lilac, route: .imei),
        ]),
    ]

    private var filteredSections: [(String, [ToolItem])] {
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard !q.isEmpty else { return sections }
        return sections.map { section in
            (section.0, section.1.filter { item in
                let hay = (item.title + " " + item.subtitle + " " + item.id).lowercased()
                return q.split(separator: " ").allSatisfy { hay.contains($0) }
            })
        }.filter { !$0.1.isEmpty }
    }

    var body: some View {
        NavigationStack {
            ZStack {
                AppBackground()
                ScrollView {
                    VStack(alignment: .leading, spacing: 12) {
                        recordTitle("Public Records & Tools", "One hub for live records, courts, documents, property, permits, devices and saved files. Tap a tool below — or search to find one fast.")
                        searchField
                        if filteredSections.isEmpty {
                            StatusBanner(kind: "info", title: "No tools match “\(query)”", subtitle: "Try words like court, deeds, 911, property, burn, IMEI, saved or scanner.")
                        }
                        ForEach(Array(filteredSections.enumerated()), id: \.offset) { entry in
                            Text(entry.element.0)
                                .font(.system(size: 10.5, weight: .heavy, design: .rounded))
                                .tracking(1.2)
                                .foregroundStyle(Color.textMuted)
                                .padding(.top, 4)
                            ForEach(entry.element.1) { item in
                                Button {
                                    store.recordsRoute = item.route
                                } label: {
                                    ToolInfoCard(icon: item.icon, color: item.color, title: item.title, subtitle: item.subtitle)
                                }
                                .buttonStyle(.plain)
                            }
                        }
                        Text("Public records are provided for information only. Registry entries, dispatch feeds and indexes can lag and are supplied by agencies/registrants; an arrest or charge is not a conviction. Use this data lawfully — never to harass, threaten or intimidate.")
                            .font(.system(size: 11, weight: .regular, design: .rounded))
                            .foregroundStyle(Color.textFaint)
                            .padding(.top, 4)
                    }
                    .padding(.horizontal, 18)
                    .padding(.bottom, 28)
                }
                .scrollDismissesKeyboard(.interactively)
            }
            .navigationDestination(item: $store.recordsRoute) { route in
                destination(for: route)
            }
            .toolbar(.hidden, for: .navigationBar)
        }
    }

    private var searchField: some View {
        HStack(spacing: 7) {
            Image(systemName: "magnifyingglass").font(.system(size: 13, weight: .semibold)).foregroundStyle(Color.textFaint)
            TextField("Find a tool — court, deeds, 911 map, burn, saved…", text: $query, prompt: Text("Find a tool — court, deeds, 911 map, burn, saved…").foregroundColor(Color.textFaint))
                .font(.system(size: 14, weight: .medium, design: .rounded))
                .foregroundStyle(Color.textPrimary)
                .autocorrectionDisabled()
                .textInputAutocapitalization(.never)
            if !query.isEmpty {
                Button {
                    query = ""
                } label: {
                    Image(systemName: "xmark.circle.fill").font(.system(size: 14)).foregroundStyle(Color.textFaint)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Clear tool search")
            }
        }
        .padding(.horizontal, 11)
        .frame(height: 40)
        .background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(Color.inkDeep))
        .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Color.stroke, lineWidth: 1))
    }

    @ViewBuilder
    private func destination(for route: RecordRoute) -> some View {
        switch route {
        case .incidents: IncidentsView()
        case .offenders: OffenderLookupView()
        case .courts: CourtsView()
        case .deeds: DeedsView()
        case .property: PropertyLookupView()
        case .burn: BurnPermitView()
        case .imei: ImeiLookupView()
        case .savedDocuments: SavedDocumentsView()
        }
    }
}

// MARK: - Offenders

struct OffenderLookupView: View {
    @EnvironmentObject private var store: SherlockStore
    @State private var mode = 0
    @State private var query = ""
    @State private var radius = 3
    @State private var busy = false
    @State private var error: String?
    @State private var message = ""
    @State private var pins: [OffenderPin] = []
    @State private var center: GeoPoint?
    @State private var sbiTotal = 0
    @State private var sbiRecords: [OffenderDetail] = []
    @State private var dacTotal = 0
    @State private var dacRecords: [DacRecord] = []
    @State private var camera: MapCameraPosition = .automatic
    @State private var selectedPin: OffenderPin?
    @State private var searched = false

    var body: some View {
        ZStack {
            AppBackground()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    recordTitle("Offenders & Criminal Records", "Nearby registered offenders on a live map (by address, city or ZIP) or criminal records & sentences by a person's name. Public data — verify with the official sources; use lawfully.")
                    Picker("Search type", selection: $mode) {
                        Text("Near an address / ZIP").tag(0)
                        Text("Person's name").tag(1)
                    }
                    .pickerStyle(.segmented)
                    .onChange(of: mode) { _, _ in
                        error = nil; message = ""; pins = []; sbiRecords = []; dacRecords = []
                        sbiTotal = 0; dacTotal = 0; searched = false
                    }
                    VStack(spacing: 10) {
                        FormField(title: mode == 0 ? "Location — address, city or ZIP" : "Person's name (e.g. John Smith or Smith, John)",
                                  placeholder: mode == 0 ? "e.g. 1 E Edenton St, Raleigh, NC 27601" : "e.g. John Smith",
                                  text: $query, keyboard: .default, capitalization: .words)
                        if mode == 0 {
                            HStack(spacing: 8) {
                                Text("Map radius").font(.system(size: 12.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textMuted)
                                ForEach([1, 3, 5], id: \.self) { r in
                                    Button { radius = r } label: {
                                        Text("\(r) mi").font(.system(size: 12.5, weight: .bold, design: .rounded))
                                            .foregroundStyle(radius == r ? Color.inkOnGold : Color.textSoft)
                                            .padding(.horizontal, 14).padding(.vertical, 7)
                                            .background(Capsule().fill(radius == r ? Color.gold : Color.surface2))
                                    }.buttonStyle(.plain)
                                }
                                Spacer()
                            }
                        }
                        Button {
                            search()
                        } label: {
                            PrimaryButtonLabel(title: mode == 0 ? "Find offenders nearby" : "Search criminal records", icon: "magnifyingglass", enabled: !busy && !query.trimmingCharacters(in: .whitespaces).isEmpty)
                        }
                        .buttonStyle(.plain)
                        .disabled(busy || query.trimmingCharacters(in: .whitespaces).isEmpty)
                    }
                    .padding(14)
                    .card(radius: 16)

                    if busy {
                        HStack(spacing: 8) {
                            ProgressView().controlSize(.small).tint(Color.gold)
                            Text(mode == 0 ? "Geocoding address and querying the live NC Sex Offender Registry map…" : "Searching NC SBI Registry and NC DAC records…")
                                .font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                        }
                    }
                    if let error { StatusBanner(kind: "bad", title: "Search failed", subtitle: error) }

                    if mode == 0 {
                        if !pins.isEmpty {
                            Map(position: $camera) {
                                if let center {
                                    Annotation("Searched location", coordinate: CLLocationCoordinate2D(latitude: center.lat, longitude: center.lon)) {
                                        Circle().fill(Color(hex: 0x38BDF8)).frame(width: 16, height: 16)
                                            .overlay(Circle().stroke(Color.white, lineWidth: 2))
                                    }.annotationTitles(.hidden)
                                }
                                ForEach(pins.prefix(240)) { pin in
                                    Annotation("", coordinate: pin.coordinate) {
                                        Button {
                                            selectedPin = pin
                                        } label: {
                                            Circle().fill(pin.predator ? Color(hex: 0xB91C1C) : Color(hex: 0xEF4444))
                                                .frame(width: 12, height: 12)
                                                .overlay(Circle().stroke(Color.white, lineWidth: 1.5))
                                                .padding(4)
                                        }
                                        .buttonStyle(.plain)
                                    }
                                    .annotationTitles(.hidden)
                                }
                            }
                            .frame(height: 310)
                            .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
                            .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Color.stroke, lineWidth: 1))
                            StatusBanner(kind: "info", title: message, subtitle: "Tap a pin or a row for the full registry record (photo, physical description, registration details and convictions).")
                            AskAIButton(title: "Ask AI Lawyer about these registry records") {
                                var lines = ["NC Sex Offender Registry — near \(center?.address ?? query): \(message)"]
                                for p in pins.prefix(12) {
                                    lines.append("- \(p.name) (SRN \(p.srn)) · \(p.address), \(p.city), \(p.state) \(p.zip) · \(String(format: "%.2f", p.distance)) mi away\(p.predator ? " · PREDATOR" : "")")
                                }
                                lines.append("Official registry: https://sexoffender.ncsbi.gov/ — registry data can lag; verify with the sheriff's office.")
                                store.openAI(label: "NC Sex Offender Registry — near \(center?.address ?? query) · \(pins.count) registered offenders", context: lines.joined(separator: "\n"))
                            }
                            ForEach(Array(pins.prefix(80))) { pin in
                                Button {
                                    selectedPin = pin
                                } label: {
                                    VStack(alignment: .leading, spacing: 3) {
                                        HStack(spacing: 6) {
                                            Text(pin.name).font(.system(size: 14.5, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary).lineLimit(1)
                                            Spacer(minLength: 4)
                                            if pin.predator {
                                                Text("PREDATOR").font(.system(size: 9, weight: .heavy, design: .rounded)).foregroundStyle(Color(hex: 0xFCA5A5))
                                                    .padding(.horizontal, 6).padding(.vertical, 2).background(Capsule().fill(Color(hex: 0xB91C1C).opacity(0.35)))
                                            }
                                            Text(String(format: "%.2f mi", pin.distance)).font(.system(size: 11.5, weight: .bold, design: .rounded)).foregroundStyle(Color.gold).monospacedDigit()
                                        }
                                        Text("\(pin.address), \(pin.city), \(pin.state) \(pin.zip) · SRN \(pin.srn)")
                                            .font(.system(size: 12, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted).lineLimit(2)
                                    }
                                    .padding(12).frame(maxWidth: .infinity, alignment: .leading).card(radius: 13, fill: Color.surface2)
                                }.buttonStyle(.plain)
                            }
                        } else if !message.isEmpty && !busy {
                            StatusBanner(kind: "warn", title: "No offenders found", subtitle: message)
                        }
                    } else if !sbiRecords.isEmpty || !dacRecords.isEmpty {
                        if sbiRecords.isEmpty && dacRecords.isEmpty {
                            Text("")
                        }
                        if !sbiRecords.isEmpty {
                            Text("NC SBI SEX OFFENDER REGISTRY · \(sbiRecords.count) OF \(sbiTotal) MATCHES")
                                .font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color.textMuted)
                            ForEach(sbiRecords) { rec in
                                NavigationLink { OffenderDetailView(srn: rec.srn, fallbackName: rec.name, distance: nil, preloaded: rec) } label: {
                                    VStack(alignment: .leading, spacing: 3) {
                                        Text(rec.name).font(.system(size: 14.5, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary)
                                        Text("NC SBI Registry · age \(rec.age.isEmpty ? "—" : rec.age) · \(rec.registrationStatus.isEmpty ? "status n/a" : rec.registrationStatus)" + (rec.offenses.first.map { " · \($0.description)" } ?? ""))
                                            .font(.system(size: 12, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted).lineLimit(2)
                                    }.padding(12).frame(maxWidth: .infinity, alignment: .leading).card(radius: 13, fill: Color.surface2)
                                }.buttonStyle(.plain)
                            }
                        }
                        if !dacRecords.isEmpty {
                            Text("NC DAC OFFENDER PUBLIC INFORMATION · \(dacRecords.count) OF \(dacTotal) MATCHES")
                                .font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color.textMuted).padding(.top, 4)
                            ForEach(dacRecords) { rec in
                                NavigationLink {
                                    DacDetailView(record: rec)
                                } label: {
                                    DacRecordCard(record: rec)
                                }
                                .buttonStyle(.plain)
                            }
                        }
                        AskAIButton(title: "Ask AI Lawyer about these criminal records") {
                            store.openAI(label: "NC criminal records — “\(query)” · \(sbiRecords.count) registry + \(dacRecords.count) DAC record(s)", context: offenderContext())
                        }
                    } else if searched && !busy && error == nil && !query.trimmingCharacters(in: .whitespaces).isEmpty {
                        StatusBanner(kind: "warn", title: "No records shown", subtitle: "Try a different spelling or just the last name. NC SBI has a registry of registered sex offenders; NC DAC covers adult correction records. Court case files are in the Courts tool (eCourts).")
                    }
                }
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
            .scrollDismissesKeyboard(.interactively)
        }
        .navigationTitle("Offenders & Records")
        .navigationBarTitleDisplayMode(.inline)
        .navigationDestination(item: $selectedPin) { pin in
            OffenderDetailView(srn: pin.srn, fallbackName: pin.name, distance: pin.distance, preloaded: pin.detail)
        }
    }

    private func offenderContext() -> String {
        var lines = ["NC criminal records for “\(query)” — NC SBI Registry: \(sbiRecords.count) record(s) (\(sbiTotal) total matches); NC DAC: \(dacRecords.count) record(s) (\(dacTotal) total matches)."]
        for rec in sbiRecords {
            lines.append("[NC SBI Registry] \(rec.name) (SRN \(rec.srn), age \(rec.age), \(rec.registrationStatus)) — \(rec.fullAddress).")
            for off in rec.offenses { lines.append("   Conviction: \(off.summary) (statute \(off.statute); probation \(off.probation); confinement \(off.confinement))") }
            lines.append("   Official record: \(rec.detailURL)")
        }
        for rec in dacRecords {
            lines.append("[NC DAC] \(rec.name) (offender #\(rec.offenderID), age \(rec.age), \(rec.sex) \(rec.race)) — status \(rec.inmateStatus).")
            if !rec.incarceration.isEmpty { lines.append("   Incarceration: " + rec.incarceration.prefix(6).map { "\($0.key): \($0.value)" }.joined(separator: "; ")) }
            for ch in rec.charges.prefix(10) {
                lines.append("   Charge: \(ch.offense) · offense date \(ch.offenseDate) · \(ch.type) \(ch.classCode) · docket \(ch.docket)")
            }
            lines.append("   Official record: \(rec.detailURL)")
        }
        lines.append("An arrest/charge is not a conviction; only a court decides guilt. Trial-court case files & documents: NC eCourts Portal (https://portal-nc.tylertech.cloud/Portal/).")
        return String(lines.joined(separator: "\n").prefix(8500))
    }

    private func search() {
        let text = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        busy = true
        error = nil
        searched = false
        pins = []
        sbiRecords = []
        dacRecords = []
        sbiTotal = 0
        dacTotal = 0
        message = ""
        Task { @MainActor in
            do {
                if mode == 0 {
                    let res = try await OffenderService.nearby(address: text, radius: radius)
                    center = res.center
                    pins = res.pins
                    message = res.message
                    let span = max(0.02, Double(radius) * 2.6 / 69.0)
                    camera = .region(MKCoordinateRegion(center: CLLocationCoordinate2D(latitude: res.center.lat, longitude: res.center.lon),
                                                       span: MKCoordinateSpan(latitudeDelta: span, longitudeDelta: span)))
                } else {
                    let nm = DeedsService.parseName(text, first: "")
                    async let regCall = try? await OffenderService.searchRegistry(first: nm.first, last: nm.last, limit: 5)
                    async let dacCall = try? await OffenderService.searchDAC(first: nm.first, last: nm.last, limit: 5)
                    let reg = await regCall, dac = await dacCall
                    sbiTotal = reg?.total ?? 0
                    sbiRecords = reg?.records ?? []
                    dacTotal = dac?.total ?? 0
                    dacRecords = dac?.records ?? []
                }
            } catch {
                self.error = error.localizedDescription
            }
            searched = true
            busy = false
        }
    }
}

struct DacRecordCard: View {
    let record: DacRecord

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline) {
                Text(record.name.isEmpty ? "Offender #\(record.offenderID)" : record.name)
                    .font(.system(size: 14.5, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary).lineLimit(2)
                Spacer(minLength: 4)
                Text("NC DAC").font(.system(size: 9.5, weight: .heavy, design: .rounded)).foregroundStyle(Color(hex: 0xF5B942))
                    .padding(.horizontal, 6).padding(.vertical, 2).background(Capsule().fill(Color(hex: 0xF5B942).opacity(0.14)))
            }
            Text("Offender #\(record.offenderID)\(record.age.isEmpty ? "" : " · age \(record.age)")\(record.sex.isEmpty ? "" : " · \(record.sex)")\(record.race.isEmpty ? "" : " · \(record.race)") · inmate status \(record.inmateStatus.isEmpty ? "n/a" : record.inmateStatus)")
                .font(.system(size: 12, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
            if !record.incarceration.isEmpty {
                VStack(alignment: .leading, spacing: 2) {
                    ForEach(Array(record.incarceration.prefix(5))) { kv in
                        Text("\(kv.key): \(kv.value)").font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textSoft)
                    }
                }
                .padding(8).frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Color.inkDeep))
            }
            if record.charges.isEmpty {
                Text("No offense rows were published on this record.").font(.system(size: 12, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
            } else {
                Text("CHARGES / SENTENCES (\(record.charges.count) shown)").font(.system(size: 9.5, weight: .heavy, design: .rounded)).tracking(1.0).foregroundStyle(Color.textMuted)
                ForEach(Array(record.charges.prefix(10))) { ch in
                    VStack(alignment: .leading, spacing: 1) {
                        Text(ch.offense).font(.system(size: 13, weight: .semibold, design: .rounded)).foregroundStyle(Color.textPrimary)
                        Text("\(ch.offenseDate) · \(ch.type) \(ch.classCode) · docket \(ch.docket) · \(ch.commitment)").font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                    }
                    .padding(.vertical, 2)
                }
                if record.charges.count > 10 {
                    Text("+ \(record.charges.count - 10) more charge(s) — open the official record for all.").font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                }
            }
            HStack(spacing: 5) {
                Text("Full record, all charges, save, share & official link")
                    .font(.system(size: 11.5, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                Spacer(minLength: 4)
                Image(systemName: "chevron.right").font(.system(size: 10, weight: .bold)).foregroundStyle(Color.textFaint)
            }
            Text("An arrest/charge is not a conviction. Court files & documents: NC eCourts Portal (portal-nc.tylertech.cloud/Portal).")
                .font(.system(size: 10.5, weight: .regular, design: .rounded)).foregroundStyle(Color.textFaint)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 13, fill: Color.surface2)
    }
}

struct OffenderDetailView: View {
    let srn: String
    var fallbackName: String = ""
    var distance: Double? = nil
    var preloaded: OffenderDetail? = nil
    var isSheet: Bool = false
    @EnvironmentObject private var store: SherlockStore
    @Environment(\.dismiss) private var dismiss
    @State private var detail: OffenderDetail?
    @State private var loading = false
    @State private var error: String?

    private var record: OffenderDetail? { detail ?? preloaded }

    var body: some View {
        ZStack {
            AppBackground()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    if let d = record {
                        header(d)
                        infoSection("PHYSICAL DESCRIPTION", rows: [("Sex", d.sex), ("Race", d.race), ("Height", d.height), ("Weight", d.weight), ("Hair", d.hair), ("Eyes", d.eyes), ("SRN", d.srn)])
                        infoSection("ADDRESS & REGISTRATION", rows: [("Address", d.fullAddress), ("Registration status", d.registrationStatus), ("Registration type", d.registrationType), ("Registered", d.registrationDate), ("Last address verified", d.lastVerified), ("Registering sheriff", d.sheriff), ("Minimum registration period", d.minPeriod), ("Aliases", d.aliases), ("Scars / marks / tattoos", d.marks), ("Violations", d.violations)])
                        Text("CHARGES & CONVICTIONS").font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color(hex: 0x60A5FA))
                        if d.offenses.isEmpty {
                            Text("No conviction information is published on this registry record.").font(.system(size: 13, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                        } else {
                            ForEach(d.offenses) { off in
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(off.description.isEmpty ? "Offense" : off.description).font(.system(size: 14.5, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary)
                                    if !off.statute.isEmpty { Text("N.C.G.S. § \(off.statute)").font(.system(size: 12, weight: .semibold, design: .rounded)).foregroundStyle(Color.gold) }
                                    ForEach(Array([("Offense date", off.offenseDate), ("Conviction date", off.convictionDate), ("County / state", off.county), ("Release date", off.releaseDate), ("Probation", off.probation), ("Confinement", off.confinement), ("Victim's age", off.victimAge), ("Offender's age at offense", off.offenderAge)].filter { !$0.1.isEmpty }.enumerated()), id: \.offset) { entry in
                                        let kv = entry.element
                                        HStack(alignment: .top, spacing: 8) {
                                            Text(kv.0).font(.system(size: 12, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted).frame(width: 130, alignment: .leading)
                                            Text(kv.1).font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textSoft)
                                        }
                                    }
                                }
                                .padding(12).frame(maxWidth: .infinity, alignment: .leading)
                                .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.inkDeep))
                                .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Color.stroke, lineWidth: 1))
                            }
                        }
                        if let url = URL(string: d.detailURL) {
                            Link(destination: url) {
                                Label("Open official registry record", systemImage: "arrow.up.right.square").font(.system(size: 13.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                            }
                        }
                        DocumentActions(title: "Save full registry record", text: registryReport(d),
                                        filenameHint: "SBI registry \(d.srn.isEmpty ? d.name : d.srn)",
                                        remoteURL: d.detailURL, remoteLabel: "Download official record")
                        AskAIButton(title: "Ask AI Lawyer about this record") {
                            store.openAI(label: "NC SBI registry — \(d.name) (SRN \(d.srn))", context: registryReport(d))
                        }
                        Text("Registry entries are supplied by registrants and agencies and may lag; verify with the sheriff's office. Use this public-safety information lawfully — never to harass, threaten or intimidate.")
                            .font(.system(size: 11, weight: .regular, design: .rounded)).foregroundStyle(Color.textFaint)
                    } else if loading {
                        HStack(spacing: 8) {
                            ProgressView().controlSize(.small).tint(Color.gold)
                            Text("Loading the official registry record…").font(.system(size: 13, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                        }.padding(.top, 30)
                    } else if let error {
                        StatusBanner(kind: "bad", title: "Could not load the registry record", subtitle: error)
                    }
                }
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
        }
        .navigationTitle("Offender Details")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if isSheet {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }.font(.system(size: 16, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                }
            }
        }
        .task {
            guard preloaded == nil else { return }
            loading = true
            do { detail = try await OffenderService.detail(srn: srn) } catch { self.error = error.localizedDescription }
            loading = false
        }
    }

    private func registryReport(_ d: OffenderDetail) -> String {
        var lines = ["NC SBI SEX OFFENDER REGISTRY RECORD", "Name: \(d.name.isEmpty ? fallbackName : d.name)", "SRN: \(d.srn)"]
        let rows: [(String, String)] = [("Age", d.age), ("Birth date", d.birthDate), ("Sex", d.sex), ("Race", d.race), ("Height", d.height), ("Weight", d.weight),
                                        ("Hair", d.hair), ("Eyes", d.eyes), ("Address", d.fullAddress), ("Registration status", d.registrationStatus),
                                        ("Registration type", d.registrationType), ("Registered", d.registrationDate), ("Last address verified", d.lastVerified),
                                        ("Registering sheriff", d.sheriff), ("Minimum registration period", d.minPeriod), ("Aliases", d.aliases),
                                        ("Scars / marks / tattoos", d.marks), ("Violations", d.violations)]
        for (k, v) in rows where !v.isEmpty { lines.append("\(k): \(v)") }
        if distance != nil || d.distanceMiles != nil, let dist = d.distanceMiles ?? distance {
            lines.append(String(format: "Distance from searched location: %.2f miles", dist))
        }
        lines.append("Charges & convictions (\(d.offenses.count)):")
        if d.offenses.isEmpty { lines.append("- No conviction information is published on this registry record.") }
        for (i, off) in d.offenses.enumerated() {
            lines.append("\(i + 1). \(off.description.isEmpty ? "Offense" : off.description)\(off.statute.isEmpty ? "" : " · N.C.G.S. § \(off.statute)")")
            let detail: [(String, String)] = [("Offense date", off.offenseDate), ("Conviction date", off.convictionDate), ("County / state", off.county),
                                              ("Release date", off.releaseDate), ("Probation", off.probation), ("Confinement", off.confinement),
                                              ("Victim's age", off.victimAge), ("Offender's age at offense", off.offenderAge)]
            for (k, v) in detail where !v.isEmpty { lines.append("   \(k): \(v)") }
        }
        lines.append("Official registry record: \(d.detailURL)")
        lines.append("Registry entries are supplied by registrants and agencies and may lag; verify with the sheriff's office. An arrest/charge is not a conviction. Use lawfully — never to harass, threaten or intimidate.")
        return lines.joined(separator: "\n")
    }

    private func header(_ d: OffenderDetail) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top, spacing: 14) {
                AsyncImage(url: URL(string: d.photoURL)) { phase in
                    if let image = phase.image {
                        image.resizable().scaledToFill()
                    } else {
                        ZStack { Color.inkDeep; Image(systemName: "person.fill").font(.system(size: 42)).foregroundStyle(Color.textFaint) }
                    }
                }
                .frame(width: 126, height: 164)
                .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Color.stroke, lineWidth: 1))
                VStack(alignment: .leading, spacing: 5) {
                    Text(d.name.isEmpty ? fallbackName : d.name).font(.system(size: 21, weight: .heavy, design: .rounded)).foregroundStyle(Color.textPrimary).fixedSize(horizontal: false, vertical: true)
                    Text("NC SBI Sex Offender Registry · \(d.registrationStatus.isEmpty ? "status n/a" : d.registrationStatus)").font(.system(size: 12.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.gold)
                    Text([d.age.isEmpty ? nil : "\(d.age) years old", d.birthDate.isEmpty ? nil : "born \(d.birthDate)", distance.map { String(format: "%.2f miles from searched location", $0) }].compactMap { $0 }.joined(separator: " · "))
                        .font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textSoft).fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 16)
    }

    @ViewBuilder
    private func infoSection(_ title: String, rows: [(String, String)]) -> some View {
        let filtered = rows.filter { !$0.1.isEmpty }
        if !filtered.isEmpty {
            VStack(alignment: .leading, spacing: 6) {
                Text(title).font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color(hex: 0x60A5FA))
                ForEach(Array(filtered.enumerated()), id: \.offset) { entry in
                    let kv = entry.element
                    HStack(alignment: .top, spacing: 8) {
                        Text(kv.0).font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted).frame(width: 140, alignment: .leading)
                        Text(kv.1).font(.system(size: 13, weight: .semibold, design: .rounded)).foregroundStyle(Color.textPrimary).textSelection(.enabled)
                    }
                }
            }
            .padding(12).frame(maxWidth: .infinity, alignment: .leading).card(radius: 13, fill: Color.surface2)
        }
    }
}

// MARK: - Property & utilities

struct PropertyLookupView: View {
    @EnvironmentObject private var store: SherlockStore
    @State private var query = ""
    @State private var busy = false
    @State private var error: String?
    @State private var report: PropertyReport?
    @State private var camera: MapCameraPosition = .automatic

    var body: some View {
        ZStack {
            AppBackground()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    recordTitle("Property & Utilities", "Live NC OneMap parcel boundary, owner and public mailing address, tax values, nearby power lines and water/pipelines, and 811 dig info. Public records only — use lawfully.")
                    VStack(spacing: 10) {
                        FormField(title: "Property address, city/ZIP, or “lat, lon”", placeholder: "e.g. 1 E Edenton St, Raleigh, NC 27601", text: $query, keyboard: .default, capitalization: .words)
                        Button { lookup() } label: {
                            PrimaryButtonLabel(title: "Look up property", icon: "house.fill", enabled: !busy && !query.trimmingCharacters(in: .whitespaces).isEmpty)
                        }.buttonStyle(.plain).disabled(busy || query.trimmingCharacters(in: .whitespaces).isEmpty)
                    }
                    .padding(14).card(radius: 16)

                    if busy {
                        HStack(spacing: 8) {
                            ProgressView().controlSize(.small).tint(Color.gold)
                            Text("Geocoding address, querying NC OneMap parcels and OpenStreetMap utilities…").font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                        }
                    }
                    if let error { StatusBanner(kind: "bad", title: "Lookup failed", subtitle: error) }

                    if let report {
                        if let loc = report.location {
                            if !report.rings.isEmpty || !report.utilities.isEmpty {
                                Map(position: $camera) {
                                    ForEach(report.rings.indices, id: \.self) { i in
                                        MapPolygon(coordinates: report.rings[i])
                                            .foregroundStyle(Color.gold.opacity(0.16))
                                            .stroke(Color.gold, lineWidth: 2.2)
                                    }
                                    Annotation("", coordinate: CLLocationCoordinate2D(latitude: loc.lat, longitude: loc.lon)) {
                                        ZStack {
                                            Circle().fill(Color(hex: 0x38BDF8)).frame(width: 16, height: 16)
                                            Circle().stroke(Color.white, lineWidth: 2).frame(width: 16, height: 16)
                                        }
                                    }.annotationTitles(.hidden)
                                    ForEach(report.utilities.filter { $0.lat != nil && $0.lon != nil }) { item in
                                        Annotation("", coordinate: CLLocationCoordinate2D(latitude: item.lat ?? 0, longitude: item.lon ?? 0)) {
                                            Circle().fill(item.kind == "power" ? Color(hex: 0xF59E0B) : Color(hex: 0x22D3EE)).frame(width: 10, height: 10)
                                                .overlay(Circle().stroke(Color.black.opacity(0.6), lineWidth: 1))
                                        }.annotationTitles(.hidden)
                                    }
                                }
                                .frame(height: 300)
                                .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
                                .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Color.stroke, lineWidth: 1))
                                Text("Live map — gold outline: parcel boundary · blue: property · amber: power line · cyan: water/pipeline or water feature").font(.system(size: 10.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textFaint)
                            }
                            StatusBanner(kind: report.rows.first(where: { $0.title == "Parcel & owner" })?.detail.contains("No NC OneMap parcel") == true ? "warn" : "ok",
                                         title: report.rows.first(where: { $0.title == "Parcel & owner" })?.detail.contains("No NC OneMap parcel") == true ? "Location found — no NC OneMap parcel matched" : "Parcel found: \(report.owner.isEmpty ? "owner not listed" : report.owner)",
                                         subtitle: [report.siteAddress, report.county.isEmpty ? "" : "\(report.county) County", loc.address].filter { !$0.isEmpty }.joined(separator: " · "))
                        }
                        AskAIButton(title: "Ask AI Lawyer about this property & utilities") {
                            store.openAI(label: "Property & utilities — \(report.location?.address ?? query)", context: PropertyService.contextText(report))
                        }
                        ForEach(report.rows) { row in
                            VStack(alignment: .leading, spacing: 4) {
                                Text(row.title).font(.system(size: 14, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary)
                                Text(row.detail).font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textSoft).fixedSize(horizontal: false, vertical: true)
                                if let urlString = row.url, let url = URL(string: urlString), !urlString.isEmpty {
                                    Link(destination: url) {
                                        Label("Open link", systemImage: "arrow.up.right.square").font(.system(size: 12, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                                    }
                                }
                            }
                            .padding(12).frame(maxWidth: .infinity, alignment: .leading).card(radius: 13, fill: Color.surface2)
                        }
                    }
                }
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
            .scrollDismissesKeyboard(.interactively)
        }
        .navigationTitle("Property & Utilities")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func lookup() {
        let text = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        busy = true; error = nil; report = nil
        Task { @MainActor in
            let res = await PropertyService.lookup(text)
            if let msg = res.error {
                error = msg
            } else {
                report = res
                fitCamera(res)
            }
            busy = false
        }
    }

    private func fitCamera(_ report: PropertyReport) {
        var lats: [Double] = [], lons: [Double] = []
        if let loc = report.location { lats.append(loc.lat); lons.append(loc.lon) }
        for ring in report.rings { for c in ring { lats.append(c.latitude); lons.append(c.longitude) } }
        for u in report.utilities { if let la = u.lat, let lo = u.lon { lats.append(la); lons.append(lo) } }
        guard let minLat = lats.min(), let maxLat = lats.max(), let minLon = lons.min(), let maxLon = lons.max() else { return }
        let span = MKCoordinateSpan(latitudeDelta: max(0.008, (maxLat - minLat) * 1.8), longitudeDelta: max(0.008, (maxLon - minLon) * 1.8))
        camera = .region(MKCoordinateRegion(center: CLLocationCoordinate2D(latitude: (minLat + maxLat) / 2, longitude: (minLon + maxLon) / 2), span: span))
    }
}

// MARK: - IMEI

struct ImeiLookupView: View {
    @State private var query = ""
    @State private var busy = false
    @State private var rows: [ImeiRow] = []
    @State private var status = ""
    @State private var error: String?

    var body: some View {
        ZStack {
            AppBackground()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    recordTitle("IMEI & Device Lookup", "Validate an IMEI and identify the phone or device model from its TAC using the open TAC database. Real IMEI validation — no owner identity is exposed.")
                    VStack(spacing: 10) {
                        FormField(title: "IMEI number", placeholder: "15-digit IMEI (dial *#06# on the phone)", text: $query, keyboard: .numberPad, capitalization: .never)
                        Button { lookup() } label: {
                            PrimaryButtonLabel(title: "Check IMEI", icon: "iphone", enabled: !busy && !query.trimmingCharacters(in: .whitespaces).isEmpty)
                        }.buttonStyle(.plain).disabled(busy || query.trimmingCharacters(in: .whitespaces).isEmpty)
                        Text("IMEI 15 digits = TAC (8) + serial (6) + check digit (1). The first check downloads the open TAC database (~12 MB) once and caches it for 7 days.").font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textFaint)
                    }
                    .padding(14).card(radius: 16)
                    if busy {
                        HStack(spacing: 8) {
                            ProgressView().controlSize(.small).tint(Color.gold)
                            Text("Validating IMEI and resolving the TAC against the open TAC database…").font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                        }
                    }
                    if let error { StatusBanner(kind: "bad", title: "IMEI check failed", subtitle: error) }
                    if !status.isEmpty { Text(status).font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted) }
                    ForEach(rows) { row in
                        VStack(alignment: .leading, spacing: 5) {
                            HStack(alignment: .firstTextBaseline) {
                                Text(row.title).font(.system(size: 14.5, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary)
                                Spacer(minLength: 4)
                                Text(row.label).font(.system(size: 10, weight: .heavy, design: .rounded))
                                    .foregroundStyle(pillColor(row.label))
                                    .padding(.horizontal, 7).padding(.vertical, 3)
                                    .background(Capsule().fill(pillColor(row.label).opacity(0.14)))
                            }
                            Text(row.detail).font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textSoft).fixedSize(horizontal: false, vertical: true)
                            if let urlString = row.url, let url = URL(string: urlString) {
                                Link(destination: url) {
                                    Label("Open link", systemImage: "arrow.up.right.square").font(.system(size: 12, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                                }
                            }
                        }
                        .padding(12).frame(maxWidth: .infinity, alignment: .leading).card(radius: 13, fill: Color.surface2)
                    }
                }
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
            .scrollDismissesKeyboard(.interactively)
        }
        .navigationTitle("IMEI Lookup")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItemGroup(placement: .keyboard) {
                Spacer()
                Button("Done") { dismissKeyboard() }
                    .font(.system(size: 15, weight: .bold, design: .rounded))
                    .foregroundStyle(Color.gold)
            }
        }
    }

    private func pillColor(_ label: String) -> Color {
        if ["Valid", "Found"].contains(label) { return .mint }
        if ["Search link", "Info", "Check link", "Manual check", "Live DB", "IMEISV format", "Missing check digit"].contains(label) { return Color(hex: 0x60A5FA) }
        return .amber
    }

    private func lookup() {
        let text = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        busy = true; error = nil; rows = []; status = ""
        Task { @MainActor in
            let result = await ImeiService.lookup(text)
            rows = result
            if let model = result.first(where: { $0.title == "Device model" }) {
                if model.claimed { status = "Device identified from the live open TAC database." }
                else if model.label == "Not listed" { status = "IMEI format checked, but this TAC is not in the open TAC database. Use the manual check links." }
                else { status = "IMEI check finished — review the rows for details." }
            } else if result.first?.label == "Invalid" {
                status = "IMEI format checked — the number is invalid. See the validity row."
            }
            busy = false
        }
    }
}

// MARK: - Courts

struct CourtsView: View {
    @EnvironmentObject private var store: SherlockStore
    @State private var query = ""
    @State private var busy = false
    @State private var result: CourtResult?
    @State private var error: String?

    var body: some View {
        ZStack {
            AppBackground()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    recordTitle("Court Cases — Case Number or Name", "Search NC appellate dockets & opinions and federal/state opinions and RECAP dockets live. Trial-court case files open in the NC eCourts Portal; criminal sentences are on the Offenders page.")
                    VStack(spacing: 10) {
                        FormField(title: "Case number or person's name / keywords", placeholder: "e.g. 23-456, P26-876, 5:24-cv-00123 or John Smith", text: $query, keyboard: .default, capitalization: .words)
                        Button { search() } label: {
                            PrimaryButtonLabel(title: "Search cases", icon: "building.columns.fill", enabled: !busy && !query.trimmingCharacters(in: .whitespaces).isEmpty)
                        }.buttonStyle(.plain).disabled(busy || query.trimmingCharacters(in: .whitespaces).isEmpty)
                    }
                    .padding(14).card(radius: 16)
                    if busy {
                        HStack(spacing: 8) {
                            ProgressView().controlSize(.small).tint(Color.gold)
                            Text("Searching NC Appellate Courts, CourtListener opinions and RECAP dockets… (the NC appellate site can take ~10–20 s)").font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                        }
                    }
                    if let error { StatusBanner(kind: "bad", title: "Court search failed", subtitle: error) }
                    if let result {
                        if result.allHits.isEmpty {
                            StatusBanner(kind: "warn", title: "No cases returned", subtitle: (result.errors.isEmpty ? "Try just the case number or check the spelling." : result.errors.joined(separator: " · ")) + " For trial-court records use the NC eCourts Portal (portal-nc.tylertech.cloud/Portal).")
                        } else {
                            Text("NC Appellate: \(result.ncAppellate.count) of \(result.ncTotal) · CourtListener opinions: \(result.opinions.count) · RECAP dockets: \(result.dockets.count) · \(String(format: "%.1f", result.elapsed)) s")
                                .font(.system(size: 11.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textMuted)
                            if !result.errors.isEmpty { Text("Some sources failed: " + result.errors.joined(separator: " · ")).font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.amber) }
                            AskAIButton(title: "Ask AI Lawyer about these cases") {
                                store.openAI(label: "Court case search — “\(result.query)”", context: result.contextText())
                            }
                            if !result.ncAppellate.isEmpty {
                                sectionLabel("NC APPELLATE COURTS — DOCKETS & DOCUMENTS")
                                ForEach(result.ncAppellate) { h in caseLink(h) }
                            }
                            if !result.opinions.isEmpty {
                                sectionLabel("COURTLISTENER — CASE LAW OPINIONS")
                                ForEach(result.opinions) { h in caseLink(h) }
                            }
                            if !result.dockets.isEmpty {
                                sectionLabel("COURTLISTENER — DOCKETS & RECAP CASE DOCUMENTS")
                                ForEach(result.dockets) { h in caseLink(h) }
                            }
                        }
                        StatusBanner(kind: "info", title: "Trial-court records & case documents", subtitle: "Felony/misdemeanor cases, citations, civil filings and filed documents live in the official NC eCourts Portal (portal-nc.tylertech.cloud/Portal) and at the Clerk of Superior Court. An arrest or charge is not a conviction — only a court decides guilt.")
                    }
                }
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
            .scrollDismissesKeyboard(.interactively)
        }
        .navigationTitle("Court Cases")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func sectionLabel(_ text: String) -> some View {
        Text(text).font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color(hex: 0x60A5FA)).padding(.top, 4)
    }

    private func caseLink(_ h: CourtHit) -> some View {
        NavigationLink {
            CourtCaseDetailView(hit: h)
        } label: {
            hitCard(h)
        }
        .buttonStyle(.plain)
    }

    private func hitCard(_ h: CourtHit) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(h.title).font(.system(size: 14.5, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary).fixedSize(horizontal: false, vertical: true)
            Text([h.kind, h.source, h.date, h.docket.isEmpty ? "" : "docket \(h.docket)", h.status].filter { !$0.isEmpty }.joined(separator: " · "))
                .font(.system(size: 11.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.gold)
            if !h.citation.isEmpty { Text("Citations: \(h.citation)").font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted) }
            if !h.snippet.isEmpty { Text(h.snippet).font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textSoft).fixedSize(horizontal: false, vertical: true) }
            HStack(spacing: 5) {
                Text("Full details, case documents & downloads")
                    .font(.system(size: 11.5, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                Spacer(minLength: 4)
                Image(systemName: "chevron.right").font(.system(size: 10, weight: .bold)).foregroundStyle(Color.textFaint)
            }
            .padding(.top, 2)
        }
        .padding(12).frame(maxWidth: .infinity, alignment: .leading).card(radius: 13, fill: Color.surface2)
    }

    private func search() {
        let text = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        busy = true; error = nil; result = nil
        Task { @MainActor in
            result = await CourtService.lookup(text)
            busy = false
        }
    }
}

// MARK: - Register of Deeds

struct DeedsView: View {
    @EnvironmentObject private var store: SherlockStore
    @State private var portals: [DeedPortal] = []
    @State private var selectedID = ""
    @State private var query = ""
    @State private var firstName = ""
    @State private var dateFrom = ""
    @State private var dateTo = ""
    @State private var indexType = "CRP"
    @State private var filterAdvance = true
    @State private var busy = false
    @State private var result: DeedSearchResult?
    @State private var error: String?
    @State private var showAdd = false
    @State private var showRemove = false

    private let indexOptions: [(String, String)] = [("CRP", "Consolidated Real Property"), ("", "All index types"), ("LAN", "Land Records 1975–1994"), ("MAR", "Marriage"), ("DTH", "Deaths"), ("BTH", "Births"), ("DEL", "Delayed births"), ("UCC", "UCC")]

    private var portal: DeedPortal { portals.first(where: { $0.id == selectedID }) ?? DeedsService.builtin[0] }

    var body: some View {
        ZStack {
            AppBackground()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    recordTitle("Register of Deeds — Living Wills & Documents", "Search Rowan County's official Cott eSearch guest index live (deeds, deeds of trust, powers of attorney, declarations and more). Add your own state and city/county Register of Deeds to keep your local recorder here.")
                    // portal picker
                    VStack(alignment: .leading, spacing: 8) {
                        Text("REGISTER OF DEEDS PORTAL").font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color.textMuted)
                        Menu {
                            ForEach(portals) { p in
                                Button {
                                    selectedID = p.id
                                    DeedsService.saveSelected(p.id)
                                    result = nil; error = nil
                                } label: {
                                    Text("\(p.name)\(p.live ? " · live" : " · link")")
                                }
                            }
                        } label: {
                            HStack {
                                Text(portal.name).font(.system(size: 14.5, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary).lineLimit(1)
                                Spacer()
                                Image(systemName: "chevron.up.chevron.down").font(.system(size: 12, weight: .bold)).foregroundStyle(Color.gold)
                            }
                            .padding(.horizontal, 12).frame(height: 42)
                            .background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(Color.inkDeep))
                            .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Color.stroke, lineWidth: 1))
                        }
                        .buttonStyle(.plain)
                        HStack(spacing: 8) {
                            Button { showAdd = true } label: {
                                Label("Add your own", systemImage: "plus.circle.fill").font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                            }.buttonStyle(.plain)
                            if portal.custom == true {
                                Button { showRemove = true } label: {
                                    Label("Remove", systemImage: "trash").font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0xFCA5A5))
                                }.buttonStyle(.plain)
                            }
                            Spacer(minLength: 0)
                        }
                        if let url = URL(string: portal.url) {
                            Link(destination: url) {
                                Label("Open official Register of Deeds site", systemImage: "arrow.up.right.square").font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                            }
                        }
                        Text(portal.note).font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted).fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(14).card(radius: 16)

                    if portal.live {
                        VStack(spacing: 10) {
                            FormField(title: "Person's name", placeholder: "e.g. Smith, John or John Smith", text: $query, keyboard: .default, capitalization: .words)
                            FormField(title: "First name (optional)", placeholder: "optional — helps narrow common last names", text: $firstName, capitalization: .words)
                            HStack(spacing: 8) {
                                FormField(title: "From date", placeholder: "MM/DD/YYYY", text: $dateFrom, keyboard: .numbersAndPunctuation, capitalization: .never)
                                FormField(title: "To date", placeholder: "MM/DD/YYYY", text: $dateTo, keyboard: .numbersAndPunctuation, capitalization: .never)
                            }
                            HStack {
                                Text("Index type").font(.system(size: 11, weight: .bold, design: .rounded)).foregroundStyle(Color.textMuted)
                                Spacer()
                                Picker("Index type", selection: $indexType) {
                                    ForEach(Array(indexOptions.enumerated()), id: \.offset) { entry in Text(entry.element.1).tag(entry.element.0) }
                                }.tint(Color.gold)
                            }
                            Toggle(isOn: $filterAdvance) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text("Living wills & advance directives only").font(.system(size: 13.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textPrimary)
                                    Text("Flags rows indexed as P/A (power of attorney), DECL or WILL — or whose description mentions living will / advance directive / health care / physician. Turn off to see every recorded document for the name.")
                                        .font(.system(size: 11, weight: .regular, design: .rounded)).foregroundStyle(Color.textMuted)
                                }
                            }.tint(Color.gold)
                            Button { search() } label: {
                                PrimaryButtonLabel(title: "Search records", icon: "doc.text.magnifyingglass", enabled: !busy && !query.trimmingCharacters(in: .whitespaces).isEmpty)
                            }.buttonStyle(.plain).disabled(busy || query.trimmingCharacters(in: .whitespaces).isEmpty)
                        }
                        .padding(14).card(radius: 16)
                    } else {
                        StatusBanner(kind: "info", title: "This entry opens in your browser", subtitle: "Live in-app search is not enabled for this portal. Use “Open official site” above, or add your county portal with its Cott eSearch base URL if it supports guest search.")
                    }

                    if busy {
                        HStack(spacing: 8) {
                            ProgressView().controlSize(.small).tint(Color.gold)
                            Text("Signing in as guest and searching the recorded index…").font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                        }
                    }
                    if let error { StatusBanner(kind: "bad", title: "Deeds search failed", subtitle: error) }
                    if let result {
                        if result.ok {
                            StatusBanner(kind: result.rows.isEmpty ? "warn" : "ok",
                                         title: result.rows.isEmpty ? "No documents shown" : "\(result.total) recorded document(s) matched" + (result.filterAdvance ? " · \(result.rows.count) flagged" : " · \(result.rows.count) shown"),
                                         subtitle: result.message.isEmpty ? "Live guest index search · \(String(format: "%.1f", result.elapsed)) s" : result.message)
                            if !result.rows.isEmpty {
                                AskAIButton(title: "Ask AI Lawyer about these records") {
                                    store.openAI(label: "Register of Deeds — \(portal.name) — “\(result.query)”", context: result.contextText())
                                }
                                DocumentActions(title: "Save search report", text: deedSearchReport(result, portal: portal),
                                                filenameHint: "Deed search \(result.query)")
                                ForEach(result.rows) { row in
                                    NavigationLink {
                                        DeedDetailView(portal: portal, row: row, query: result.query)
                                    } label: {
                                        deedRowCard(row)
                                    }
                                    .buttonStyle(.plain)
                                }
                            }
                        } else {
                            StatusBanner(kind: "warn", title: "Could not run the live search", subtitle: result.message + " You can still use “Open official site” above.")
                        }
                    }
                    if portal.live {
                        Text("Index entries show what was recorded (date, kind, parties, book/page) — not the document image. Certified copies are ordered from the Register of Deeds. The app only uses the free public guest index and never bypasses logins or paywalls.")
                            .font(.system(size: 11, weight: .regular, design: .rounded)).foregroundStyle(Color.textFaint)
                    }
                }
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
            .scrollDismissesKeyboard(.interactively)
        }
        .navigationTitle("Register of Deeds")
        .navigationBarTitleDisplayMode(.inline)
        .onAppear {
            if portals.isEmpty {
                portals = DeedsService.allPortals()
                selectedID = DeedsService.selectedPortal().id
            }
        }
        .sheet(isPresented: $showAdd) {
            DeedPortalEditorView { newPortal in
                portals = DeedsService.allPortals()
                selectedID = newPortal.id
                DeedsService.saveSelected(newPortal.id)
                result = nil; error = nil
            }
        }
        .confirmationDialog("Remove this portal from your directory?", isPresented: $showRemove, titleVisibility: .visible) {
            Button("Remove \(portal.name)", role: .destructive) {
                DeedsService.removeCustom(portal.id)
                portals = DeedsService.allPortals()
                selectedID = DeedsService.selectedPortal().id
                result = nil
            }
            Button("Cancel", role: .cancel) {}
        }
    }

    private func deedRowCard(_ row: DeedRow) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline) {
                Text(row.title).font(.system(size: 14, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary).multilineTextAlignment(.leading)
                Spacer(minLength: 4)
                if row.flagged {
                    Text("LIVING WILL / POA").font(.system(size: 8.5, weight: .heavy, design: .rounded)).foregroundStyle(Color.gold)
                        .padding(.horizontal, 6).padding(.vertical, 2).background(Capsule().fill(Color.gold.opacity(0.15)))
                }
            }
            Text(row.detail).font(.system(size: 12, weight: .medium, design: .rounded)).foregroundStyle(Color.textSoft).fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 5) {
                Text("Full index entry, save & share")
                    .font(.system(size: 11.5, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                Spacer(minLength: 4)
                Image(systemName: "chevron.right").font(.system(size: 10, weight: .bold)).foregroundStyle(Color.textFaint)
            }
            .padding(.top, 2)
        }
        .padding(12).frame(maxWidth: .infinity, alignment: .leading).card(radius: 13, fill: Color.surface2)
    }

    private func deedSearchReport(_ res: DeedSearchResult, portal: DeedPortal) -> String {
        var lines = ["REGISTER OF DEEDS SEARCH REPORT", "Portal: \(portal.name) (\(portal.subtitle))", "Search: “\(res.query)”" + (res.nameFirst.isEmpty ? "" : " · first name \(res.nameFirst)"),
                     "Living wills / advance directives filter: \(res.filterAdvance ? "on" : "off"); total index matches: \(res.total); rows shown: \(res.rows.count)"]
        if !res.message.isEmpty { lines.append("Portal message: " + String(res.message.prefix(300))) }
        for (i, r) in res.rows.enumerated() {
            lines.append("\(i + 1). \(r.title) — \(r.detail)")
        }
        if !portal.url.isEmpty { lines.append("Official portal: \(portal.url)") }
        lines.append("Index entries are not the recorded document image or full text; certified copies come from the Register of Deeds. A living will / advance directive can be revoked — confirm current wishes with the family, attending physician and the Register of Deeds.")
        return lines.joined(separator: "\n")
    }

    private func normDate(_ text: String) -> String {
        let t = text.trimmingCharacters(in: .whitespaces)
        if t.isEmpty { return "" }
        let parts = t.replacingOccurrences(of: "-", with: "/").split(separator: "/")
        if parts.count == 3, let a = Int(parts[0]), let b = Int(parts[1]), let c = Int(parts[2]) {
            if a >= 1000 { return "\(b)/\(c)/\(a)" }
            return "\(a)/\(b)/\(c)"
        }
        return t
    }

    private func search() {
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty else { return }
        busy = true; error = nil; result = nil
        let p = portal
        let f = firstName, df = normDate(dateFrom), dt = normDate(dateTo), it = indexType, adv = filterAdvance
        Task { @MainActor in
            let res = await DeedsService.search(portal: p, query: q, first: f, filterAdvance: adv, dateFrom: df, dateTo: dt, indexType: it)
            result = res
            busy = false
        }
    }
}

struct DeedPortalEditorView: View {
    var onAdded: (DeedPortal) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var stateCode = "NC"
    @State private var county = ""
    @State private var city = ""
    @State private var name = ""
    @State private var url = ""
    @State private var cottBase = ""
    @State private var note = ""
    @State private var error: String?

    var body: some View {
        NavigationStack {
            Form {
                Section("State & place") {
                    Picker("State", selection: $stateCode) {
                        ForEach(USStates.all) { s in Text("\(s.name) (\(s.code))").tag(s.code) }
                    }
                    TextField("County (e.g. Rowan)", text: $county)
                    TextField("City / town (optional)", text: $city)
                }
                Section("Portal") {
                    TextField("Portal name (e.g. Rowan County Register of Deeds)", text: $name)
                    TextField("Official search URL (https://…)", text: $url)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    TextField("Cott eSearch base URL (optional)", text: $cottBase)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    TextField("Note (optional)", text: $note)
                }
                Section {
                    Text("Add the Register of Deeds / recorder for your own state and city or county. The portal appears in your directory and opens in your browser. If the county uses the same Cott Systems eSearch portal as Rowan County (search pages under /external/LandRecords/protected/v4/), enter its base URL (for example https://rod.rowancountync.gov) to also enable live in-app document searches there.")
                        .font(.system(size: 12, weight: .regular, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                    if let error { Text(error).font(.system(size: 12.5, weight: .semibold, design: .rounded)).foregroundStyle(Color(hex: 0xFCA5A5)) }
                }
            }
            .scrollContentBackground(.hidden)
            .background(AppBackground())
            .navigationTitle("Add Register of Deeds")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() }.foregroundStyle(Color.textMuted) }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Add") {
                        let res = DeedsService.addCustom(name: name, state: stateCode, county: county, city: city, url: url, cottBase: cottBase, note: note)
                        if !res.error.isEmpty { error = res.error } else if let p = res.portal { onAdded(p); dismiss() }
                    }.font(.system(size: 16, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                }
            }
        }
        .preferredColorScheme(.dark)
    }
}

// MARK: - Burn permits

struct BurnPermitView: View {
    @State private var address = ""
    @State private var fields: [String: String] = {
        let d = BurnPermitService.availableDates()
        return ["datestart": d.first ?? "", "dateend": d[min(2, max(0, d.count - 1))]]
    }()
    @State private var materials: Set<String> = ["leaves"]
    @State private var cert = false
    @State private var loc: BurnLocation?
    @State private var dates: [String] = BurnPermitService.availableDates()
    @State private var allowedDates: [String]?
    @State private var checking = false
    @State private var busy = false
    @State private var error: String?
    @State private var result: BurnPermitResult?

    private let gold = Color.gold

    var body: some View {
        ZStack {
            AppBackground()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    recordTitle("Burn Permits — N.C. Forest Service", "Apply for a free online burning permit using the address where you'll burn and what you're burning. The app checks your address and county, then submits your certified application to the official N.C. Forest Service burning-permit service.")
                    locationCard
                    materialsCard
                    whenCard
                    permitteeCard
                    certCard
                    if let error { StatusBanner(kind: "bad", title: "Check the form", subtitle: error) }
                    if let result { resultCard(result) }
                    safetyCard
                }
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
            .scrollDismissesKeyboard(.interactively)
        }
        .navigationTitle("Burn Permits")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItemGroup(placement: .keyboard) {
                Spacer()
                Button("Done") { dismissKeyboard() }
                    .font(.system(size: 15, weight: .bold, design: .rounded))
                    .foregroundStyle(Color.gold)
            }
        }
        .task { await loadDates() }
        .onChange(of: address) { _, _ in
            if loc != nil {
                loc = nil
                result = nil
                error = nil
            }
        }
    }

    private func card<Content: View>(_ title: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 9) {
            Text(title).font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color.textMuted)
            content()
        }
        .padding(14).frame(maxWidth: .infinity, alignment: .leading).card(radius: 16)
    }

    private var locationCard: some View {
        card("1 · WHERE ARE YOU BURNING?") {
            FormField(title: "Burn address (street, city, ZIP)", placeholder: "e.g. 123 Main St, Salisbury, NC 28144", text: $address, keyboard: .default, capitalization: .words)
            Button { checkAddress() } label: {
                HStack(spacing: 6) {
                    if checking { ProgressView().controlSize(.small).tint(Color.gold) }
                    Text(checking ? "Checking…" : "Check address").font(.system(size: 13.5, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                }
            }.buttonStyle(.plain).disabled(checking)
            if let loc {
                StatusBanner(kind: loc.isRowan ? "ok" : (loc.inNC ? "info" : "bad"),
                             title: "\(loc.county) County, \(loc.state.isEmpty ? "NC" : loc.state)",
                             subtitle: loc.address + " · " + loc.note)
            } else {
                Text("Enter the address where you will burn and press “Check address” (Rowan County or any NC county).").font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
            }
            FormField(title: "Street address of burn site *", placeholder: "Street address", text: binding("street"), capitalization: .words)
            HStack(spacing: 8) {
                FormField(title: "Town / city *", placeholder: "Town / city", text: binding("town"), capitalization: .words)
                FormField(title: "ZIP code *", placeholder: "ZIP", text: binding("zipcode"), keyboard: .numberPad, capitalization: .never)
            }
        }
    }

    private var materialsCard: some View {
        card("2 · WHAT ARE YOU BURNING?") {
            ForEach(BurnPermitService.materials, id: \.key) { item in
                Toggle(isOn: Binding(get: { materials.contains(item.key) }, set: { on in if on { materials.insert(item.key) } else { materials.remove(item.key) } })) {
                    Text(item.label).font(.system(size: 13.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textPrimary)
                }.tint(Color.gold)
            }
            HStack(spacing: 8) {
                FormField(title: "Acres to burn *", placeholder: "e.g. 0.25", text: binding("acres"), keyboard: .decimalPad, capitalization: .never)
                FormField(title: "Additional comments", placeholder: "Optional", text: binding("comments"), capitalization: .sentences)
            }
            Text("Only plant growth (leaves, grass, branches, yard trimmings, brush) may be burned — burning trash, plastic, tires, construction debris or chemicals is illegal in North Carolina.").font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
        }
    }

    private var whenCard: some View {
        card("3 · WHEN WILL YOU BURN?") {
            HStack(spacing: 8) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Start date *").font(.system(size: 11, weight: .bold, design: .rounded)).foregroundStyle(Color.textMuted)
                    Picker("Start date", selection: binding("datestart")) {
                        ForEach(dates, id: \.self) { d in Text(d).tag(d) }
                    }.pickerStyle(.menu).tint(Color.gold)
                }.frame(maxWidth: .infinity, alignment: .leading)
                VStack(alignment: .leading, spacing: 4) {
                    Text("End date *").font(.system(size: 11, weight: .bold, design: .rounded)).foregroundStyle(Color.textMuted)
                    Picker("End date", selection: binding("dateend")) {
                        ForEach(dates, id: \.self) { d in Text(d).tag(d) }
                    }.pickerStyle(.menu).tint(Color.gold)
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
            Text(allowedDates != nil ? "Live dates from the N.C. Forest Service form: \(dates.first ?? "") – \(dates.last ?? "")." : "Dates: today through 29 days ahead. The official form's live date range is confirmed on submit.").font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
        }
    }

    private var permitteeCard: some View {
        card("4 · PERMITTEE & CONTACT DETAILS") {
            HStack(spacing: 8) {
                FormField(title: "Permittee first name *", placeholder: "First name", text: binding("first_name"), capitalization: .words)
                FormField(title: "Permittee last name *", placeholder: "Last name", text: binding("last_name"), capitalization: .words)
            }
            HStack(spacing: 8) {
                FormField(title: "Email (for the permit) *", placeholder: "name@example.com", text: binding("email"), keyboard: .emailAddress, capitalization: .never)
                FormField(title: "Phone *", placeholder: "10-digit phone", text: binding("phone"), keyboard: .phonePad, capitalization: .never)
            }
            HStack(spacing: 8) {
                FormField(title: "Nearest community *", placeholder: "City / town / village", text: binding("community"), capitalization: .words)
                FormField(title: "Miles from landmark *", placeholder: "e.g. 1.5", text: binding("miles"), keyboard: .decimalPad, capitalization: .never)
            }
            FormField(title: "Landmark or road intersection *", placeholder: "e.g. Corner of Main St & Oak Ave", text: binding("landmark"), capitalization: .words)
            Text("The name on the permit must be the person responsible for the burn (no company/organization names). All fields marked * are required by the N.C. Forest Service form.").font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
        }
    }

    private var certCard: some View {
        card("5 · CERTIFY & SUBMIT") {
            Toggle(isOn: $cert) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("I certify the information is true and I am the person responsible for this burn.").font(.system(size: 13, weight: .semibold, design: .rounded)).foregroundStyle(Color.textPrimary)
                    Text("I will burn only plant growth, follow the N.C. burning rules and any local burn ban, and I understand burning without a permit is a violation of the law.").font(.system(size: 11, weight: .regular, design: .rounded)).foregroundStyle(Color.textMuted)
                }
            }.tint(Color.gold)
            Button { submit() } label: {
                HStack(spacing: 8) {
                    if busy { ProgressView().controlSize(.small).tint(Color.inkOnGold) }
                    Text(busy ? "Submitting to N.C. Forest Service…" : "Request official burn permit").font(.system(size: 15.5, weight: .heavy, design: .rounded))
                }
                .foregroundStyle(Color.inkOnGold)
                .frame(maxWidth: .infinity).frame(height: 46)
                .background(RoundedRectangle(cornerRadius: 13, style: .continuous).fill(LinearGradient(colors: [Color.goldBright, Color.gold], startPoint: .topLeading, endPoint: .bottomTrailing)))
                .opacity((loc?.inNC == true && cert && !busy) ? 1 : 0.4)
            }.buttonStyle(.plain).disabled(!(loc?.inNC == true) || !cert || busy)
            if loc?.inNC != true {
                Text("Check a North Carolina burn address first — the permit can only be issued for a verified NC location.").font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
            }
            if let loc, loc.inNC {
                Text("County sent to the N.C. Forest Service form: \(loc.county).").font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
            }
        }
    }

    @ViewBuilder
    private func resultCard(_ res: BurnPermitResult) -> some View {
        let kind = res.status == "issued" ? "ok" : (res.status == "review" ? "warn" : "bad")
        let title = res.status == "issued" ? "PERMIT ISSUED" : (res.status == "review" ? "APPLICATION SUBMITTED — REVIEW RESPONSE" : (res.status == "rejected" ? "APPLICATION NOT ACCEPTED" : "PERMIT REQUEST FAILED"))
        VStack(alignment: .leading, spacing: 8) {
            StatusBanner(kind: kind, title: title, subtitle: res.message)
            if !res.permitNumber.isEmpty {
                VStack(alignment: .leading, spacing: 2) {
                    Text("PERMIT NUMBER").font(.system(size: 9.5, weight: .heavy, design: .rounded)).tracking(1.1).foregroundStyle(Color.textMuted)
                    Text(res.permitNumber).font(.system(size: 22, weight: .heavy, design: .rounded)).foregroundStyle(Color.mint).textSelection(.enabled)
                }
                .padding(10).frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(Color.inkDeep))
            }
            if !res.responseText.isEmpty {
                Text("OFFICIAL N.C. FOREST SERVICE RESPONSE (\(res.responseURL))").font(.system(size: 9.5, weight: .heavy, design: .rounded)).tracking(1.0).foregroundStyle(Color.textMuted)
                ScrollView {
                    Text(res.responseText).font(.system(size: 11.5, weight: .regular, design: .rounded)).foregroundStyle(Color.textSoft).frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
                }.frame(maxHeight: 190).padding(8).background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color.inkDeep))
            }
            ForEach(Array(res.links.enumerated()), id: \.offset) { entry in
                let link = entry.element
                if let url = URL(string: link.url) {
                    Link(destination: url) { Label(link.label, systemImage: "arrow.up.right.square").font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA)) }
                }
            }
            DocumentActions(title: "Save permit confirmation", text: permitReport(res),
                            filenameHint: "Burn permit \(res.permitNumber.isEmpty ? "request" : res.permitNumber)")
            Text("Issued by the N.C. Forest Service online burning-permit system. Keep the permit (and any email confirmation) with you while burning, follow the permit dates and never leave a fire unattended.").font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
        }
        .padding(14).frame(maxWidth: .infinity, alignment: .leading).card(radius: 16)
    }

    private var safetyCard: some View {
        card("SAFETY & LOCAL NOTES") {
            ForEach(safetyItems, id: \.self) { item in
                HStack(alignment: .top, spacing: 7) {
                    Text("•").foregroundStyle(Color.gold)
                    Text(item).font(.system(size: 12, weight: .medium, design: .rounded)).foregroundStyle(Color.textSoft).fixedSize(horizontal: false, vertical: true)
                }
            }
            if let url = URL(string: "https://www.rowancountync.gov/423/Burning-Permit") {
                Link(destination: url) { Label("Rowan County burning-permit info", systemImage: "arrow.up.right.square").font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA)) }
            }
            if let url = URL(string: "https://apps.ncagr.gov/burnpermits/") {
                Link(destination: url) { Label("Official N.C. Forest Service burn permit site", systemImage: "arrow.up.right.square").font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA)) }
            }
        }
    }

    private var safetyItems: [String] {
        ["Check the weather — don't burn on dry or windy days, and postpone if wind gusts or a wind shift are forecast.",
         "Check for any burn ban: the N.C. Forest Service, NC Division of Air Quality or local officials can ban burning.",
         "Only plant growth may be burned — never household trash, plastic, tires, construction debris or chemicals (15A NCAC 2D.1900).",
         "Clear a control line to bare mineral soil around the pile, keep water and tools ready, and stay with the fire until it is completely out.",
         "Inside a city or town, check local rules — the municipal office or Rowan County Fire Marshal may require a local permit or ban burning.",
         "A permit does not relieve you of liability for damage or of following air-quality and fire laws."]
    }

    private func permitReport(_ res: BurnPermitResult) -> String {
        var lines = ["N.C. FOREST SERVICE BURN PERMIT REQUEST", "Status: \(res.status)"]
        if !res.permitNumber.isEmpty { lines.append("Permit number: \(res.permitNumber)") }
        if !res.message.isEmpty { lines.append("Response: \(res.message)") }
        if let loc {
            lines.append("Burn location: \(loc.address) — \(loc.county) County, \(loc.state) (verified in NC)")
        }
        let filled: [(String, String)] = [("Burn address", fields["street"] ?? ""), ("Town / city", fields["town"] ?? ""), ("ZIP", fields["zipcode"] ?? ""),
                                          ("Start date", fields["datestart"] ?? ""), ("End date", fields["dateend"] ?? ""), ("Acres", fields["acres"] ?? ""),
                                          ("Permittee first name", fields["first_name"] ?? ""), ("Permittee last name", fields["last_name"] ?? ""),
                                          ("Email", fields["email"] ?? ""), ("Phone", fields["phone"] ?? ""), ("Nearest community", fields["community"] ?? ""),
                                          ("Miles from landmark", fields["miles"] ?? ""), ("Landmark / road", fields["landmark"] ?? ""), ("Comments", fields["comments"] ?? "")]
        for (k, v) in filled where !v.isEmpty { lines.append("\(k): \(v)") }
        lines.append("Materials: " + BurnPermitService.materials.filter { materials.contains($0.key) }.map { $0.label }.joined(separator: "; "))
        lines.append("Certification accepted: \(cert ? "yes" : "no")")
        if !res.responseText.isEmpty { lines.append("Official response (\(res.responseURL)):\n\(String(res.responseText.prefix(3000)))") }
        for l in res.links { lines.append("\(l.label): \(l.url)") }
        if !res.errors.isEmpty { lines.append("Errors: " + res.errors.joined(separator: "; ")) }
        lines.append("Issued by the N.C. Forest Service online burning-permit system. Follow the permit dates, burn only plant growth, never leave a fire unattended, and check local burn bans. A permit does not relieve liability.")
        return lines.joined(separator: "\n")
    }

    private func binding(_ key: String) -> Binding<String> {
        Binding(get: { fields[key] ?? "" }, set: { fields[key] = $0 })
    }

    private func loadDates() async {
        let live = await BurnPermitService.fetchFormDates(county: "Rowan")
        if !live.isEmpty {
            allowedDates = live
            dates = live
            if !live.contains(fields["datestart"] ?? "") { fields["datestart"] = live.first ?? "" }
            if !live.contains(fields["dateend"] ?? "") { fields["dateend"] = live[min(2, max(0, live.count - 1))] }
        } else {
            let fallback = BurnPermitService.availableDates()
            if fields["datestart"] == nil { fields["datestart"] = fallback.first ?? "" }
            if fields["dateend"] == nil { fields["dateend"] = fallback[min(2, max(0, fallback.count - 1))] }
        }
    }

    private func checkAddress() {
        let text = address.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { error = "Enter the burn address first."; return }
        checking = true
        error = nil
        Task { @MainActor in
            do {
                let l = try await BurnPermitService.locate(text)
                loc = l
                if l.inNC {
                    let firstPart = l.address.split(separator: ",").first.map(String.init) ?? ""
                    let looksStreet = firstPart.range(of: "^\\d+[A-Za-z0-9\\-]*\\s+\\S", options: .regularExpression) != nil && firstPart.range(of: "^\\d{5}(-\\d{4})?$", options: .regularExpression) == nil
                    if looksStreet, (fields["street"] ?? "").isEmpty { fields["street"] = firstPart }
                    fields["town"] = l.city
                    fields["zipcode"] = l.zip
                    if (fields["community"] ?? "").isEmpty { fields["community"] = l.city }
                }
            } catch {
                self.error = error.localizedDescription
            }
            checking = false
        }
    }

    private func submit() {
        guard let loc, loc.inNC else { error = "Check a North Carolina burn address first."; return }
        guard cert else { error = "Tick the certification first."; return }
        let errs = BurnPermitService.validate(fields: fields, materials: materials, allowedDates: allowedDates)
        if !errs.isEmpty { error = errs.joined(separator: " "); return }
        busy = true; error = nil; result = nil
        let f = fields, m = materials, a = allowedDates
        Task { @MainActor in
            let res = await BurnPermitService.submit(fields: f, county: loc.county, materials: m, certification: cert, allowedDates: a)
            result = res
            busy = false
        }
    }
}
