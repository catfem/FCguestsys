import AVFoundation
import SwiftUI
import UIKit

/// Links this phone with a QR code from the admin panel. A mentor's or admin's own code signs the
/// app in as them; a student's code puts the app in student mode.
struct LinkView: View {
    @EnvironmentObject private var state: AppState
    @Environment(\.dismiss) private var dismiss
    let link: LinkCode

    @State private var working = false
    @State private var problem: String?

    private var current: String? { Store.url }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Crest(size: 64)
                    Eyebrow(text: L("link_kicker")).padding(.top, 10)
                    if let problem {
                        Text(L("link_failed")).font(.system(size: 30, weight: .heavy)).foregroundStyle(Color.fg)
                        Text(problem).foregroundStyle(Color.muted).fixedSize(horizontal: false, vertical: true)
                        HStack(spacing: 12) {
                            Button(L("link_scan_again")) { state.scan() }.primaryButton()
                            Button(L("cancel")) { dismiss() }.secondaryButton()
                        }
                        .padding(.top, 14)
                    } else if working {
                        Text(L("link_working")).font(.system(size: 30, weight: .heavy)).foregroundStyle(Color.fg)
                        Mono(link.base, color: .muted)
                        ProgressView().tint(.muted).padding(.top, 12)
                    } else {
                        Text(L("link_title")).font(.system(size: 30, weight: .heavy)).foregroundStyle(Color.fg)
                        Text(link.base).font(.system(size: 17, design: .monospaced)).foregroundStyle(Color.accentFg)
                            .textSelection(.enabled)
                        Text(L("link_lede")).foregroundStyle(Color.muted).fixedSize(horizontal: false, vertical: true)
                        if let current, current != link.base {
                            Text(L("link_switch", current)).foregroundStyle(Color.dangerFg)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        HStack(spacing: 12) {
                            Button(L("link_go"), action: start).primaryButton()
                            Button(L("cancel")) { dismiss() }.secondaryButton()
                        }
                        .padding(.top, 14)
                    }
                }
                .padding(24)
                .frame(maxWidth: 560, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .background(Backdrop())
        }
        .interactiveDismissDisabled(working)
        .onAppear {
            // Straight on when the person scanned it here, for this server or a phone not set up
            // yet. From another app, or to switch servers, ask first.
            if link.fromScanner, current == nil || current == link.base { start() }
        }
    }

    private func start() {
        guard !working else { return }
        working = true
        problem = nil
        let pin = link.pin ?? (link.base == Store.url ? Store.pin : nil)
        Task {
            do {
                let result = try await API.shared.link(base: link.base, pin: pin, code: link.code,
                                                       deviceName: AppState.deviceName)
                linked(result)
            } catch {
                working = false
                problem = error is HTTP.UntrustedServer ? L("link_cert") : Errors.message(error)
            }
        }
    }

    private func linked(_ result: JSON) {
        dismiss()
        if result["mode"].text == "student" {
            Store.setStudent(result["student"])
            state.session = nil
            state.phase = .student
            Alerts.schedule()
            Alerts.askOnce()
        } else if let session = API.shared.session {
            state.toast(L("link_signed_in", session.name))
            state.signedIn(session)
        } else {
            state.phase = .starting
            Task { await state.start() }
        }
    }
}

/// Points the camera at the admin panel's QR code.
struct ScannerView: View {
    @EnvironmentObject private var state: AppState
    @State private var permission = AVCaptureDevice.authorizationStatus(for: .video)
    @State private var torch = false
    @State private var notOurs = false
    @State private var done = false

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()
            if permission == .authorized, AVCaptureDevice.default(for: .video) != nil {
                CameraPreview(torch: torch, found: found).ignoresSafeArea()
                RoundedRectangle(cornerRadius: 28, style: .continuous)
                    .stroke(Color.white.opacity(0.85), lineWidth: 3)
                    .frame(width: 250, height: 250)
            } else if permission == .denied || permission == .restricted {
                VStack(spacing: 16) {
                    Text(L("scan_camera_denied")).foregroundStyle(Color.fg).multilineTextAlignment(.center)
                    Button(L("scan_open_settings")) {
                        if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
                    }
                    .primaryButton()
                }
                .padding(32)
            } else if permission == .notDetermined {
                ProgressView().tint(.white)
            } else {
                Text(L("scan_no_camera")).foregroundStyle(Color.fg).multilineTextAlignment(.center).padding(32)
            }
            VStack {
                HStack {
                    Button(L("cancel")) { state.showScanner = false }.secondaryButton(.white)
                    Spacer()
                    Text(L("scan_title")).font(.headline).foregroundStyle(.white)
                    Spacer()
                    Button {
                        torch.toggle()
                    } label: {
                        Image(systemName: torch ? "flashlight.on.fill" : "flashlight.off.fill")
                    }
                    .secondaryButton(.white)
                    .accessibilityLabel(L("scan_torch"))
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)
                Spacer()
                Text(notOurs ? L("scan_not_ours") : L("scan_hint"))
                    .font(.subheadline)
                    .foregroundStyle(notOurs ? Color.dangerFg : .white)
                    .multilineTextAlignment(.center)
                    .padding(14)
                    .glassCard(radius: 18)
                    .padding(24)
            }
        }
        .task {
            if permission == .notDetermined {
                _ = await AVCaptureDevice.requestAccess(for: .video)
                permission = AVCaptureDevice.authorizationStatus(for: .video)
            }
        }
    }

    private func found(_ text: String) {
        guard !done else { return }
        guard let url = URL(string: text.trimmingCharacters(in: .whitespacesAndNewlines)) else {
            notOurs = true
            return
        }
        if let signIn = SignInCode.parse(url) {
            // The admin panel's sign-in page: sign that computer in as this app's account.
            done = true
            UINotificationFeedbackGenerator().notificationOccurred(.success)
            state.showScanner = false
            Task {
                try? await Task.sleep(nanoseconds: 650_000_000)
                state.signInCode = signIn
            }
            return
        }
        guard var code = LinkCode.parse(url) else {
            notOurs = true
            return
        }
        done = true
        code.fromScanner = true
        UINotificationFeedbackGenerator().notificationOccurred(.success)
        state.showScanner = false
        Task {
            try? await Task.sleep(nanoseconds: 650_000_000)
            state.link = code
        }
    }
}

/// The camera, reading QR codes.
struct CameraPreview: UIViewRepresentable {
    let torch: Bool
    let found: (String) -> Void

    func makeCoordinator() -> Coordinator { Coordinator(found: found) }

    func makeUIView(context: Context) -> PreviewView {
        let view = PreviewView()
        context.coordinator.start(in: view)
        return view
    }

    func updateUIView(_ view: PreviewView, context: Context) {
        context.coordinator.found = found
        context.coordinator.setTorch(torch)
    }

    static func dismantleUIView(_ view: PreviewView, coordinator: Coordinator) {
        coordinator.stop()
    }

    final class PreviewView: UIView {
        override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
        var preview: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }
    }

    final class Coordinator: NSObject, AVCaptureMetadataOutputObjectsDelegate, @unchecked Sendable {
        var found: (String) -> Void
        private let session = AVCaptureSession()
        private let queue = DispatchQueue(label: "org.frc8806.workshop.camera")

        init(found: @escaping (String) -> Void) {
            self.found = found
        }

        func start(in view: PreviewView) {
            guard let device = AVCaptureDevice.default(for: .video),
                  let input = try? AVCaptureDeviceInput(device: device),
                  session.canAddInput(input)
            else { return }
            session.addInput(input)
            let output = AVCaptureMetadataOutput()
            guard session.canAddOutput(output) else { return }
            session.addOutput(output)
            output.setMetadataObjectsDelegate(self, queue: .main)
            output.metadataObjectTypes = [.qr]
            view.preview.session = session
            view.preview.videoGravity = .resizeAspectFill
            let session = self.session
            queue.async { session.startRunning() }
        }

        func stop() {
            let session = self.session
            queue.async { session.stopRunning() }
        }

        func setTorch(_ on: Bool) {
            guard let device = AVCaptureDevice.default(for: .video), device.hasTorch else { return }
            try? device.lockForConfiguration()
            device.torchMode = on ? .on : .off
            device.unlockForConfiguration()
        }

        func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput objects: [AVMetadataObject],
                            from connection: AVCaptureConnection) {
            for object in objects {
                if let code = object as? AVMetadataMachineReadableCodeObject, let text = code.stringValue {
                    found(text)
                    return
                }
            }
        }
    }
}
