import SwiftUI

// MARK: - Full NC DAC offender record

struct DacDetailView: View {
    let record: DacRecord
    @EnvironmentObject private var store: SherlockStore

    private var infoRows: [(String, String)] {
        var rows: [(String, String)] = [
            ("Name", record.name), ("Offender number", record.offenderID), ("Age", record.age), ("Birth date", record.birthDate),
            ("Sex", record.sex), ("Race", record.race), ("Ethnicity", record.ethnicity),
            ("Inmate status", record.inmateStatus), ("Supervision status", record.supervisionStatus),
        ]
        for item in record.incarceration {
            rows.append((item.key, item.value))
        }
        return rows.filter { !$0.1.isEmpty }
    }

    private var reportText: String {
        var lines = ["NC DAC OFFENDER PUBLIC RECORD", "Name: \(record.name.isEmpty ? "not listed" : record.name)", "Offender number: \(record.offenderID)"]
        for (k, v) in infoRows { lines.append("\(k): \(v)") }
        lines.append("Charges / sentences: \(record.charges.count) row(s)")
        for (i, ch) in record.charges.enumerated() {
            lines.append("\(i + 1). \(ch.offense) — offense date \(ch.offenseDate); type \(ch.type); class \(ch.classCode); docket \(ch.docket); commitment \(ch.commitment)")
        }
        if !record.detailURL.isEmpty { lines.append("Official record: \(record.detailURL)") }
        lines.append("An arrest or charge is not a conviction — only a court decides guilt. Sentencing and custody data can lag; verify with the NC DAC and the Clerk of Superior Court. Criminal charges are not employment/housing screening data under the FCRA.")
        return lines.joined(separator: "\n")
    }

    var body: some View {
        ZStack {
            AppBackground()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    recordTitle(record.name.isEmpty ? "Offender #\(record.offenderID)" : record.name,
                                "NC Department of Adult Correction public record · offender #\(record.offenderID)\(record.inmateStatus.isEmpty ? "" : " · status \(record.inmateStatus)")")
                    VStack(alignment: .leading, spacing: 7) {
                        Text("OFFENDER INFORMATION")
                            .font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color(hex: 0x60A5FA))
                        ForEach(Array(infoRows.enumerated()), id: \.offset) { entry in
                            HStack(alignment: .top, spacing: 8) {
                                Text(entry.element.0)
                                    .font(.system(size: 11.5, weight: .medium, design: .rounded))
                                    .foregroundStyle(Color.textMuted)
                                    .frame(width: 128, alignment: .leading)
                                Text(entry.element.1)
                                    .font(.system(size: 12.5, weight: .semibold, design: .rounded))
                                    .foregroundStyle(Color.textPrimary)
                                    .fixedSize(horizontal: false, vertical: true)
                                    .textSelection(.enabled)
                            }
                        }
                    }
                    .padding(13).frame(maxWidth: .infinity, alignment: .leading).card(radius: 14, fill: Color.surface2)

                    Text("CHARGES & SENTENCES · \(record.charges.count)")
                        .font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color(hex: 0x60A5FA))
                    if record.charges.isEmpty {
                        StatusBanner(kind: "info", title: "No charge rows were published on this record.", subtitle: "Open the official NC DAC record for full details.")
                    } else {
                        ForEach(Array(record.charges.enumerated()), id: \.offset) { entry in
                            let ch = entry.element
                            VStack(alignment: .leading, spacing: 5) {
                                HStack(alignment: .top, spacing: 6) {
                                    Text("#\(entry.offset + 1)").font(.system(size: 10.5, weight: .heavy, design: .rounded)).foregroundStyle(Color.gold)
                                    Text(ch.offense.isEmpty ? "Offense" : ch.offense)
                                        .font(.system(size: 14, weight: .bold, design: .rounded))
                                        .foregroundStyle(Color.textPrimary)
                                        .fixedSize(horizontal: false, vertical: true)
                                }
                                chargeRow("Commitment / sentence", ch.commitment)
                                chargeRow("Offense date", ch.offenseDate)
                                chargeRow("Docket number", ch.docket)
                                chargeRow("Offense type", ch.type)
                                chargeRow("Class / code", ch.classCode)
                            }
                            .padding(11).frame(maxWidth: .infinity, alignment: .leading).card(radius: 12, fill: Color.surface2)
                        }
                    }

                    if let url = URL(string: record.detailURL), !record.detailURL.isEmpty {
                        Link(destination: url) {
                            Label("Open official NC DAC record", systemImage: "arrow.up.right.square")
                                .font(.system(size: 13, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                        }
                    }
                    DocumentActions(title: "Save full DAC record", text: reportText, filenameHint: "NC DAC \(record.offenderID) \(record.name)",
                                    remoteURL: record.detailURL.isEmpty ? nil : record.detailURL, remoteLabel: "Download official record")
                    AskAIButton(title: "Ask AI Lawyer about this record") {
                        store.openAI(label: "NC DAC record — \(record.name) (#\(record.offenderID))", context: reportText)
                    }
                    Text("An arrest or charge is not a conviction — only a court decides guilt. NC DAC records cover adult correction history and can lag or omit out-of-state and dismissed matters; verify with the official record and the Clerk of Superior Court. Use this public information lawfully — never to harass, intimidate or make unlawful employment/housing decisions.")
                        .font(.system(size: 10.5, weight: .regular, design: .rounded)).foregroundStyle(Color.textFaint)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
        }
        .navigationTitle("DAC Record")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func chargeRow(_ label: String, _ value: String) -> some View {
        Group {
            if !value.isEmpty {
                HStack(alignment: .top, spacing: 8) {
                    Text(label).font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                        .frame(width: 128, alignment: .leading)
                    Text(value).font(.system(size: 12, weight: .semibold, design: .rounded)).foregroundStyle(Color.textSoft)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }
}

// MARK: - Full recorded-document index entry (Register of Deeds)

struct DeedDetailView: View {
    let portal: DeedPortal
    let row: DeedRow
    let query: String
    @EnvironmentObject private var store: SherlockStore

    private var rows: [(String, String)] {
        [
            ("Document type", row.kind), ("Recorded date", row.date), ("Index type", row.index),
            ("Grantor(s)", row.grantors.isEmpty ? "" : row.grantors.joined(separator: "; ")),
            ("Grantee(s)", row.grantees.isEmpty ? "" : row.grantees.joined(separator: "; ")),
            ("Book / page", row.bookPage), ("Reference / file no.", row.ref), ("Consideration / amount", row.amount),
            ("Advance directive flag", row.flagged ? "Flagged as living will / advance directive / power of attorney / health-care document" : "Not flagged as an advance directive (index kind/description did not match)"),
            ("Description", row.description),
        ].filter { !$0.1.isEmpty }
    }

    private var reportText: String {
        var lines = ["REGISTER OF DEEDS — RECORDED DOCUMENT INDEX ENTRY", "Portal: \(portal.name) (\(portal.subtitle))", "Search query: \(query)"]
        for (k, v) in rows { lines.append("\(k): \(v)") }
        if !portal.url.isEmpty { lines.append("Official portal: \(portal.url)") }
        lines.append("This is an index entry, not the recorded document image or its full text. Certified copies are ordered from the Register of Deeds. A living will / advance directive is a health-care document — confirm current wishes and any revocation with the family, attending physician and the Register of Deeds.")
        return lines.joined(separator: "\n")
    }

    var body: some View {
        ZStack {
            AppBackground()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    recordTitle(row.kind.isEmpty ? "Recorded Document" : row.kind,
                                "\(portal.name) · recorded \(row.date.isEmpty ? "date n.d." : row.date)" + (row.bookPage.isEmpty ? "" : " · Book/Page \(row.bookPage)"))
                    if row.flagged {
                        StatusBanner(kind: "ok", title: "Flagged as a living will / advance directive / POA match",
                                     subtitle: "The index kind or description matched the advance-directive keywords (P/A, DECL, WILL, living will, advance directive, health care, physician, life support, etc.).")
                    }
                    VStack(alignment: .leading, spacing: 7) {
                        Text("FULL INDEX ENTRY")
                            .font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color(hex: 0x60A5FA))
                        ForEach(Array(rows.enumerated()), id: \.offset) { entry in
                            HStack(alignment: .top, spacing: 8) {
                                Text(entry.element.0)
                                    .font(.system(size: 11.5, weight: .medium, design: .rounded))
                                    .foregroundStyle(Color.textMuted)
                                    .frame(width: 122, alignment: .leading)
                                Text(entry.element.1)
                                    .font(.system(size: 12.5, weight: .semibold, design: .rounded))
                                    .foregroundStyle(Color.textPrimary)
                                    .fixedSize(horizontal: false, vertical: true)
                                    .textSelection(.enabled)
                            }
                        }
                    }
                    .padding(13).frame(maxWidth: .infinity, alignment: .leading).card(radius: 14, fill: Color.surface2)

                    if let url = URL(string: portal.url), !portal.url.isEmpty {
                        Link(destination: url) {
                            Label("Open official Register of Deeds portal", systemImage: "arrow.up.right.square")
                                .font(.system(size: 13, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                        }
                    }
                    DocumentActions(title: "Save document summary", text: reportText,
                                    filenameHint: "Deed entry \(row.date.isEmpty ? String(row.id.uuidString.prefix(8)) : row.date)")
                    AskAIButton(title: "Ask AI Lawyer about this document") {
                        store.openAI(label: "Register of Deeds — \(portal.name) · \(row.kind) \(row.date)", context: reportText)
                    }
                    Text("Index entries show what was recorded (date, kind, parties, book/page) — not the document image or full text. Certified copies are ordered from the Register of Deeds. The app only uses free public guest search and never bypasses logins or paywalls.")
                        .font(.system(size: 10.5, weight: .regular, design: .rounded)).foregroundStyle(Color.textFaint)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
        }
        .navigationTitle("Recorded Document")
        .navigationBarTitleDisplayMode(.inline)
    }
}
