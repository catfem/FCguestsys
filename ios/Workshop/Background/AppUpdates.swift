import SwiftUI
import UIKit

/// A newer version of this app on GitHub.
struct AppRelease: Equatable, Codable {
    let version: String
    /// The release's page, where anyone can download the IPA.
    let page: String
    /// The IPA itself, for AltStore or SideStore to install.
    let ipa: String?
}

/// New versions of the app from the team's GitHub releases (the newest ios-v* release of
/// UpdateRepo in Info.plist). iOS installs only apps signed for the device, so the app cannot
/// install them itself as the Android app does: it says when one is out and hands the IPA to
/// AltStore or SideStore, or opens the release page. A TestFlight copy does none of this:
/// TestFlight brings its updates, and App Review does not allow naming other app stores.
@MainActor
final class AppUpdates: ObservableObject {
    static let shared = AppUpdates()
    /// How often the app looks by itself (GitHub allows 60 questions an hour per address).
    private static let every: TimeInterval = 6 * 60 * 60
    private static let asset = "8806-workshop.ipa"

    @Published private(set) var release: AppRelease?
    @Published private(set) var checking = false
    @Published private(set) var failure: String?
    @Published private(set) var checkedAt: Date?

    private let defaults = UserDefaults.standard

    private init() {
        if let data = defaults.data(forKey: "update.release"), let saved = try? JSONDecoder().decode(AppRelease.self, from: data),
           Self.newer(saved.version, than: Self.installed) {
            release = saved
        }
        checkedAt = defaults.object(forKey: "update.checkedAt") as? Date
    }

    /// Where this copy comes from (APP_DISTRIBUTION in project.yml): TestFlight, or GitHub.
    static var testFlight: Bool {
        Bundle.main.object(forInfoDictionaryKey: "Distribution") as? String == "testflight"
    }

    /// owner/name, or nil in a build made without updates (and always in a TestFlight copy).
    static var repo: String? {
        if testFlight { return nil }
        let repo = (Bundle.main.object(forInfoDictionaryKey: "UpdateRepo") as? String ?? "").trimmingCharacters(in: .whitespaces)
        return repo.range(of: #"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"#, options: .regularExpression) != nil ? repo : nil
    }

    static var installed: String {
        Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "1.0"
    }

    /// When the app comes to the front: look again if the last look is old.
    static func check() async {
        await shared.check(force: false)
    }

    func check(force: Bool) async {
        guard let repo = Self.repo, !checking else { return }
        if !force, let checkedAt, Date().timeIntervalSince(checkedAt) < Self.every { return }
        checking = true
        failure = nil
        defer { checking = false }
        do {
            let found = try await Self.newest(repo: repo)
            let newer = found.flatMap { Self.newer($0.version, than: Self.installed) ? $0 : nil }
            release = newer
            checkedAt = Date()
            defaults.set(checkedAt, forKey: "update.checkedAt")
            if let newer, let data = try? JSONEncoder().encode(newer) {
                defaults.set(data, forKey: "update.release")
                if Store.updateSeen != newer.version { // say so once per version
                    Store.updateSeen = newer.version
                    AppState.shared.toast(L("update_available", newer.version, Self.installed))
                }
            } else {
                defaults.removeObject(forKey: "update.release")
            }
        } catch {
            if force { failure = Self.describe(error) } // a look by itself fails quietly
        }
    }

    /// The newest ios-v* release with the IPA, from GitHub.
    private static func newest(repo: String) async throws -> AppRelease? {
        guard let url = URL(string: "https://api.github.com/repos/\(repo)/releases?per_page=30") else { return nil }
        var request = URLRequest(url: url, timeoutInterval: 20)
        request.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
        let (data, response) = try await URLSession.shared.data(for: request)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        if status == 403 || status == 429 { throw GitHubBusy() }
        if status == 404 { return nil }
        guard status == 200 else { throw URLError(.badServerResponse) }
        var best: AppRelease?
        for item in try JSON(data: data).array where !item["draft"].bool && !item["prerelease"].bool {
            guard let version = Self.version(item["tag_name"].text) else { continue }
            let file = item["assets"].array.first(where: { $0["name"].text == Self.asset })
            let ipa = file?["browser_download_url"].string
            guard ipa != nil, best.map({ Self.newer(version, than: $0.version) }) ?? true else { continue }
            best = AppRelease(version: version, page: item["html_url"].text, ipa: ipa)
        }
        return best
    }

    private struct GitHubBusy: Error {}

    private static func describe(_ error: Error) -> String {
        if error is GitHubBusy { return L("update_failed_check", L("update_err_busy")) }
        if error is URLError { return L("update_failed_check", L("update_err_offline")) }
        return L("update_failed_check", error.localizedDescription)
    }

    /// "ios-v1.0.42" is version 1.0.42; nil for other tags (the Android app's are v2.3.48).
    static func version(_ tag: String) -> String? {
        let text = tag.trimmingCharacters(in: .whitespaces)
        guard text.hasPrefix("ios-v") else { return nil }
        let version = String(text.dropFirst("ios-v".count))
        return version.range(of: #"^\d{1,9}(\.\d{1,9}){0,3}$"#, options: .regularExpression) != nil ? version : nil
    }

    /// Whether version a is newer than b, part by part (1.0.30 is newer than 1.0.4).
    static func newer(_ a: String, than b: String) -> Bool {
        let x = a.split(separator: ".").map { Int($0) ?? 0 }
        let y = b.split(separator: ".").map { Int($0) ?? 0 }
        for index in 0..<max(x.count, y.count) {
            let p = index < x.count ? x[index] : 0
            let q = index < y.count ? y[index] : 0
            if p != q { return p > q }
        }
        return false
    }
}

/// App updates in Settings and on a student's Home: the version, whether a newer one is out,
/// and how to install it.
struct AppUpdatePanel: View {
    @ObservedObject private var updates = AppUpdates.shared

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(L("update_title")).font(.body.weight(.medium)).foregroundStyle(Color.fg)
            Text(AppUpdates.testFlight ? L("ios_update_testflight")
                : AppUpdates.repo == nil ? L("update_off_text") : L("ios_update_text"))
                .font(.footnote).foregroundStyle(Color.muted).fixedSize(horizontal: false, vertical: true).padding(.top, 4)
            Text(state).font(.footnote).foregroundStyle(updates.failure != nil ? Color.dangerFg : Color.muted)
                .fixedSize(horizontal: false, vertical: true).padding(.top, 12)
            if AppUpdates.repo != nil {
                Flow(spacing: 10) {
                    if let release = updates.release {
                        if let ipa = release.ipa {
                            installButton("altstore", "AltStore", L("ios_update_altstore"), ipa)
                            installButton("sidestore", "SideStore", L("ios_update_sidestore"), ipa)
                        }
                        Button(L("update_page")) { open(release.page) }.secondaryButton()
                    } else {
                        Button(L("update_check")) { Task { await updates.check(force: true) } }
                            .secondaryButton().disabled(updates.checking)
                    }
                }
                .padding(.top, 12)
            }
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .glassCard()
    }

    private var state: String {
        let installed = AppUpdates.installed
        if updates.checking { return L("update_checking") }
        if let failure = updates.failure { return failure }
        if let release = updates.release { return L("update_available", release.version, installed) }
        if let checkedAt = updates.checkedAt { return L("update_latest", installed, Format.when(checkedAt)) }
        return L("update_version", installed)
    }

    /// Install with AltStore or SideStore: it signs the IPA with the person's own Apple ID, as it
    /// did this one. Opening the link says whether that app is on this phone, so the app does not
    /// have to ask iOS about other apps beforehand (LSApplicationQueriesSchemes).
    @ViewBuilder
    private func installButton(_ scheme: String, _ store: String, _ label: String, _ ipa: String) -> some View {
        let encoded = ipa.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ipa
        if let url = URL(string: "\(scheme)://install?url=\(encoded)") {
            Button(label) {
                UIApplication.shared.open(url) { opened in
                    if !opened { AppState.shared.toast(L("ios_update_no_store", store)) }
                }
            }
            .primaryButton()
        }
    }

    private func open(_ page: String) {
        if let url = URL(string: page) { UIApplication.shared.open(url) }
    }
}
