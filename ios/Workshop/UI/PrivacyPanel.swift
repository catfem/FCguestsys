import SwiftUI
import UIKit

/// "Privacy policy" in Settings and on a student's Home: what the app and the server keep, and a
/// button that opens PRIVACY.md (App Review asks for the policy to be easy to find in the app).
/// The Android app opens the same page.
struct PrivacyPanel: View {
    static let url = URL(string: "https://github.com/catfem/FCguestsys/blob/main/PRIVACY.md")!

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(L("privacy_title")).font(.body.weight(.medium)).foregroundStyle(Color.fg)
            Text(L("privacy_text")).font(.footnote).foregroundStyle(Color.muted)
                .fixedSize(horizontal: false, vertical: true).padding(.top, 4)
            Button(L("privacy_read")) { UIApplication.shared.open(Self.url) }
                .secondaryButton().padding(.top, 12)
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .glassCard()
    }
}
