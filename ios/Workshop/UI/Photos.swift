import SwiftUI
import UIKit

/// Face photos from the server (a person's samples, saved kiosk captures), kept in memory.
enum PhotoKey: Hashable {
    case sample(Int)
    case capture(Int)
}

@MainActor
final class Photos {
    static let shared = Photos()
    private let cache = NSCache<NSString, UIImage>()
    private var waiting: [PhotoKey: Task<UIImage?, Never>] = [:]

    init() {
        cache.totalCostLimit = 24 * 1024 * 1024
    }

    private func name(_ key: PhotoKey) -> NSString {
        switch key {
        case let .sample(id): return "s\(id)" as NSString
        case let .capture(id): return "c\(id)" as NSString
        }
    }

    func cached(_ key: PhotoKey) -> UIImage? { cache.object(forKey: name(key)) }

    func forget(_ key: PhotoKey) { cache.removeObject(forKey: name(key)) }

    func load(_ key: PhotoKey) async -> UIImage? {
        if let image = cached(key) { return image }
        if let task = waiting[key] { return await task.value }
        let task = Task<UIImage?, Never> {
            let data: Data?
            switch key {
            case let .sample(id): data = try? await API.shared.sampleImage(id)
            case let .capture(id): data = try? await API.shared.capturePhoto(id)
            }
            return data.flatMap(UIImage.init(data:))
        }
        waiting[key] = task
        let image = await task.value
        waiting[key] = nil
        if let image { cache.setObject(image, forKey: name(key), cost: Int(image.size.width * image.size.height * 4)) }
        return image
    }
}

/// A face photo from the server, centre-cropped into a square.
struct RemotePhoto: View {
    let key: PhotoKey?
    var placeholder: String = "?"
    @State private var image: UIImage?

    var body: some View {
        ZStack {
            if let image {
                Image(uiImage: image).resizable().scaledToFill()
            } else {
                Color.surface2
                Text(placeholder).font(.system(size: 15, weight: .bold, design: .rounded)).foregroundStyle(Color.muted)
                    .minimumScaleFactor(0.5)
                    .padding(4)
            }
        }
        .clipped()
        .task(id: key) {
            guard let key else {
                image = nil
                return
            }
            image = Photos.shared.cached(key)
            if image == nil { image = await Photos.shared.load(key) }
        }
    }
}

/// A person's photo, or their initials.
struct Avatar: View {
    let name: String?
    let photo: Int?
    var size: CGFloat = 44

    init(_ person: JSON, size: CGFloat = 44) {
        name = person["full_name"].string ?? person["person_name"].string
        photo = person["photo_sample_id"].int
        self.size = size
    }

    init(name: String?, photo: Int?, size: CGFloat = 44) {
        self.name = name
        self.photo = photo
        self.size = size
    }

    var body: some View {
        RemotePhoto(key: photo.map(PhotoKey.sample), placeholder: Format.initials(name))
            .frame(width: size, height: size)
            .clipShape(RoundedRectangle(cornerRadius: size * 0.28, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: size * 0.28, style: .continuous).stroke(Color.rule2, lineWidth: 1))
            .accessibilityHidden(true)
    }
}
