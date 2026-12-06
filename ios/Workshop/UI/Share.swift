import CoreImage.CIFilterBuiltins
import SwiftUI
import UIKit

/// iOS's share sheet for a file: save it to Files, AirDrop it, send it in Mail.
struct ShareSheet: UIViewControllerRepresentable {
    let url: URL

    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: [url], applicationActivities: nil)
    }

    func updateUIViewController(_ controller: UIActivityViewController, context: Context) {}
}

/// A downloaded file waiting in the share sheet. It is written to the app's temporary folder
/// (a backup holds every face photo, so it is deleted again when the sheet closes).
struct SharedFile: Identifiable {
    let id = UUID()
    let url: URL

    static func write(_ download: Download) throws -> SharedFile {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let safe = download.name.replacingOccurrences(of: "/", with: "_")
        let url = folder.appendingPathComponent(safe.isEmpty ? "download" : safe)
        try download.data.write(to: url, options: [.atomic, .completeFileProtection])
        return SharedFile(url: url)
    }

    func remove() {
        try? FileManager.default.removeItem(at: url.deletingLastPathComponent())
    }
}

extension View {
    /// Shows the share sheet while `file` is set, and deletes the file afterwards.
    func shareSheet(_ file: Binding<SharedFile?>) -> some View {
        sheet(item: file, onDismiss: nil) { shared in
            ShareSheet(url: shared.url)
                .presentationDetents([.medium, .large])
                .onDisappear { shared.remove() }
        }
    }
}

/// Downloads a file from the server, then offers it in the share sheet.
@MainActor
final class Downloader: ObservableObject {
    @Published var file: SharedFile?
    @Published private(set) var busy = false

    func get(_ fetch: @escaping () async throws -> Download) {
        guard !busy else { return }
        busy = true
        AppState.shared.toast(L("downloading"))
        Task {
            defer { busy = false }
            do {
                file = try SharedFile.write(try await fetch())
            } catch {
                AppState.shared.toast(Errors.message(error))
            }
        }
    }
}

/// A QR code, drawn sharp at any size.
struct QRImage: View {
    let text: String

    var body: some View {
        if let image = Self.render(text) {
            Image(uiImage: image).interpolation(.none).resizable().scaledToFit()
        } else {
            Color.white
        }
    }

    static func render(_ text: String) -> UIImage? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(text.utf8)
        filter.correctionLevel = "M"
        guard let output = filter.outputImage?.transformed(by: CGAffineTransform(scaleX: 8, y: 8)),
              let cg = CIContext().createCGImage(output, from: output.extent) else { return nil }
        return UIImage(cgImage: cg)
    }
}

/// A one-time QR code that links a phone (a student's, or another of your own), counting down
/// until it expires and saying when it was used, like the admin panel.
struct LinkQR: View {
    let make: () async throws -> JSON
    /// What to say once a device used the code: its name.
    let linked: (String) -> String

    @State private var code: JSON?
    @State private var error: String?
    @State private var ended: String?
    @State private var expiresAt = Date()
    @State private var now = Date()

    var body: some View {
        VStack(spacing: 14) {
            ZStack {
                RoundedRectangle(cornerRadius: 22, style: .continuous).fill(Color.white)
                if let code, ended == nil {
                    QRImage(text: code["payload"].text).padding(18).accessibilityLabel(L("qr_label"))
                } else if let ended {
                    Text(ended).font(.headline).foregroundStyle(Color.black).multilineTextAlignment(.center).padding(24)
                } else if let error {
                    Text(error).font(.subheadline).foregroundStyle(Color.black).multilineTextAlignment(.center).padding(24)
                } else {
                    ProgressView().tint(.black)
                }
            }
            .frame(width: 260, height: 260)
            if let code, ended == nil {
                Text(L("qr_server", code["server"].text)).font(.footnote).foregroundStyle(Color.muted)
                    .multilineTextAlignment(.center)
                Mono(L("qr_expires", Format.clockLeft(Int(expiresAt.timeIntervalSince(now).rounded(.up)))))
            }
            if ended != nil || error != nil {
                Button(L("qr_new")) { Task { await start() } }.primaryButton()
            }
        }
        .frame(maxWidth: .infinity)
        .task { await start() }
        .task(id: code?["id"].int) { await poll() }
    }

    private func start() async {
        error = nil
        ended = nil
        do {
            let fresh = try await make()
            expiresAt = Date().addingTimeInterval(Double(fresh["expires_in"].int ?? 600))
            now = Date()
            code = fresh
        } catch {
            code = nil
            self.error = Errors.message(error)
        }
    }

    /// Every 2 s: has the code been used, or has it expired?
    private func poll() async {
        guard let id = code?["id"].int else { return }
        while !Task.isCancelled && ended == nil {
            try? await Task.sleep(for: .seconds(1))
            now = Date()
            if now >= expiresAt {
                ended = L("qr_expired")
                return
            }
            guard Int(now.timeIntervalSince1970) % 2 == 0 else { continue }
            do {
                let status = try await API.shared.linkCodeStatus(id)
                if status["used"].bool {
                    ended = linked(status["device_name"].text("?"))
                } else if status["expired"].bool {
                    ended = L("qr_expired")
                }
            } catch let api as APIError where api.status == 404 {
                ended = L("qr_expired")
            } catch {
                // a moment offline: keep asking
            }
        }
    }
}
