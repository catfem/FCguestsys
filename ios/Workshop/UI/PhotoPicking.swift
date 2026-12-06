import PhotosUI
import SwiftUI
import UIKit

/// Face photos for a person: taken with the camera or chosen from the library, turned upright,
/// made at most 1280 px on the long side and sent as JPEG (like the Android app).
enum FacePhotos {
    static let maxSide: CGFloat = 1280
    static let maxPhotos = 10

    static func prepare(_ image: UIImage) -> Data? {
        let size = image.size
        guard size.width > 0, size.height > 0 else { return nil }
        let scale = min(1, maxSide / max(size.width, size.height))
        let target = CGSize(width: (size.width * scale).rounded(), height: (size.height * scale).rounded())
        let format = UIGraphicsImageRendererFormat.default()
        format.scale = 1
        let upright = UIGraphicsImageRenderer(size: target, format: format).image { _ in
            image.draw(in: CGRect(origin: .zero, size: target)) // draw() applies the orientation
        }
        return upright.jpegData(compressionQuality: 0.9)
    }

    static func prepare(_ data: Data) -> Data? {
        UIImage(data: data).flatMap(prepare)
    }
}

/// "Take photos" and "Choose photos" buttons; `picked` gets the JPEGs.
struct PhotoButtons: View {
    var takeLabel = L("take_photos")
    let picked: ([Data]) -> Void
    @State private var items: [PhotosPickerItem] = []
    @State private var camera = false

    var body: some View {
        HStack(spacing: 10) {
            Button(takeLabel) {
                if UIImagePickerController.isSourceTypeAvailable(.camera) {
                    camera = true
                } else {
                    AppState.shared.toast(L("no_camera_app"))
                }
            }
            .secondaryButton()
            PhotosPicker(selection: $items, maxSelectionCount: FacePhotos.maxPhotos, matching: .images) {
                Text(L("choose_photos"))
            }
            .secondaryButton()
        }
        .controlSize(.small)
        .fullScreenCover(isPresented: $camera) {
            CameraPicker { image in
                if let jpeg = FacePhotos.prepare(image) { picked([jpeg]) }
            }
            .ignoresSafeArea()
        }
        .onChange(of: items) { _, chosen in
            guard !chosen.isEmpty else { return }
            items = []
            Task {
                var photos: [Data] = []
                for item in chosen {
                    if let data = try? await item.loadTransferable(type: Data.self), let jpeg = FacePhotos.prepare(data) {
                        photos.append(jpeg)
                    }
                }
                if photos.isEmpty {
                    AppState.shared.toast(L("photos_unreadable"))
                } else {
                    picked(photos)
                }
            }
        }
    }
}

/// The system camera for one photo (iOS asks for the camera itself the first time).
struct CameraPicker: UIViewControllerRepresentable {
    @Environment(\.dismiss) private var dismiss
    let taken: (UIImage) -> Void

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = .camera
        picker.cameraDevice = .front
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ controller: UIImagePickerController, context: Context) {}

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    @MainActor final class Coordinator: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
        let parent: CameraPicker
        init(_ parent: CameraPicker) { self.parent = parent }

        func imagePickerController(_ picker: UIImagePickerController,
                                   didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            if let image = info[.originalImage] as? UIImage { parent.taken(image) }
            parent.dismiss()
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
            parent.dismiss()
        }
    }
}
