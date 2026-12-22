import SwiftUI

/// The student's member card on the team website, on the home tab: open it, or make or edit it in
/// the website's card maker (they sign in there with their own login), and how far the physical
/// card they asked for has got.
struct StudentCardPanel: View {
    /// The server's StudentCard ("url" is nil until they make one).
    let card: JSON

    var body: some View {
        let make = card["make_url"].text
        let hidden = card["hidden"].bool
        VStack(alignment: .leading, spacing: 0) {
            StudentHeading(L("student_card_title"))
            if let url = card["url"].string {
                Text(card["nickname"].text).font(.body.weight(.medium)).foregroundStyle(Color.fg)
                Text(hidden ? L("student_card_hidden") : L("student_card_live"))
                    .foregroundStyle(hidden ? Color.dangerFg : Color.muted)
                    .fixedSize(horizontal: false, vertical: true).padding(.top, 6)
                if card["physical"].isObject {
                    Text(physicalText(card["physical"])).foregroundStyle(Color.muted)
                        .fixedSize(horizontal: false, vertical: true).padding(.top, 6)
                }
                VStack(alignment: .leading, spacing: 10) {
                    if !hidden { Button(L("student_card_open")) { open(url) }.secondaryButton() }
                    Button(L("student_card_edit")) { open(make) }.secondaryButton()
                }
                .padding(.top, 14)
            } else {
                Text(L("student_card_none")).foregroundStyle(Color.muted)
                    .fixedSize(horizontal: false, vertical: true)
                Button(L("student_card_make")) { open(make) }.primaryButton().padding(.top, 14)
            }
        }
    }

    private var chinese: Bool { Format.locale.language.languageCode?.identifier == "zh" }

    /// "NFC pin (NT$ 150): the team is making it."
    private func physicalText(_ physical: JSON) -> String {
        let kind = physical[chinese ? "name_zh" : "name_en"].text
        let fee = physical["fee"].intValue.formatted(.number.locale(Format.locale))
        switch physical["state"].text {
        case "made": return L("student_card_made", kind, fee)
        case "handed_over": return L("student_card_handed_over", kind, fee)
        default: return L("student_card_wanted", kind, fee)
        }
    }

    /// Opens a page of the team website in the browser, in the app's language.
    private func open(_ address: String) {
        guard var page = URLComponents(string: address) else { return }
        page.queryItems = (page.queryItems ?? []) + [URLQueryItem(name: "lang", value: chinese ? "zh" : "en")]
        if let url = page.url { UIApplication.shared.open(url) }
    }
}
