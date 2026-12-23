import SwiftUI

/// Searchable checklist used to build the Custom sites scope.
struct SitePickerView: View {
    @EnvironmentObject private var store: SherlockStore
    @Environment(\.dismiss) private var dismiss
    @State private var query = ""

    private var sites: [SiteEntry] {
        let needle = query.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let all = store.pickerSites
        guard !needle.isEmpty else { return all }
        return all.filter { site in
            site.name.lowercased().contains(needle) || site.domain.lowercased().contains(needle)
        }
    }

    var body: some View {
        NavigationStack {
            List {
                ForEach(sites) { site in
                    Button {
                        store.toggleCustomSite(site.name)
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: store.customSites.contains(site.name) ? "checkmark.circle.fill" : "circle")
                                .font(.system(size: 20, weight: .semibold))
                                .foregroundStyle(store.customSites.contains(site.name) ? Color.gold : Color.textFaint)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(site.name)
                                    .font(.system(size: 15, weight: .semibold, design: .rounded))
                                    .foregroundStyle(Color.textPrimary)
                                    .lineLimit(1)
                                Text(site.domain)
                                    .font(.system(size: 12, weight: .medium, design: .rounded))
                                    .foregroundStyle(Color.textMuted)
                                    .lineLimit(1)
                            }
                            Spacer(minLength: 0)
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .listRowBackground(Color.surface)
                }

                if sites.isEmpty {
                    Text("No sites match “\(query)”.")
                        .font(.system(size: 14, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 24)
                        .listRowBackground(Color.clear)
                }
            }
            .scrollContentBackground(.hidden)
            .background(AppBackground())
            .searchable(text: $query, placement: .navigationBarDrawer(displayMode: .always), prompt: "Search sites")
            .navigationTitle("Choose sites")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Menu {
                        Button {
                            store.setCustomSites(Set(store.popularPickerSites.map(\.name)))
                        } label: {
                            Label("Popular sites only", systemImage: "star")
                        }
                        Button {
                            store.setCustomSites(Set(store.pickerSites.map(\.name)))
                        } label: {
                            Label("Select all sites", systemImage: "checkmark.circle")
                        }
                        Button(role: .destructive) {
                            store.setCustomSites([])
                        } label: {
                            Label("Clear selection", systemImage: "xmark.circle")
                        }
                    } label: {
                        Image(systemName: "slider.horizontal.3")
                            .font(.system(size: 15, weight: .semibold))
                            .foregroundStyle(Color.gold)
                    }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                        .font(.system(size: 16, weight: .bold, design: .rounded))
                        .foregroundStyle(Color.gold)
                }
            }
            .safeAreaInset(edge: .top, spacing: 0) {
                HStack(spacing: 8) {
                    Image(systemName: "checkmark.circle.fill")
                        .foregroundStyle(Color.gold)
                    Text("\(store.customSites.count) site\(store.customSites.count == 1 ? "" : "s") selected")
                        .font(.system(size: 13, weight: .bold, design: .rounded))
                        .foregroundStyle(Color.textSoft)
                    Spacer()
                    Text("Tap a site to toggle it")
                        .font(.system(size: 12, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textFaint)
                }
                .padding(.horizontal, 20)
                .padding(.vertical, 10)
                .background(Color.ink.opacity(0.96))
                .overlay(alignment: .bottom) {
                    Rectangle().fill(Color.stroke).frame(height: 1)
                }
            }
        }
        .preferredColorScheme(.dark)
    }
}
