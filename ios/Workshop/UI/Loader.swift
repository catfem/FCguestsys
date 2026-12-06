import SwiftUI

/// What a screen shows: its data from the server, loaded when it appears, again when it comes
/// back into view, every so many seconds while it is shown, and on pull to refresh. What is on
/// screen stays until the new answer arrives, so returning from an edit shows the change without
/// a spinner. Only a first load that fails takes over the page, with Try again.
@MainActor
final class Loader<T>: ObservableObject {
    @Published private(set) var value: T?
    @Published private(set) var error: Error?
    @Published private(set) var loading = false
    private let fetch: () async throws -> T
    private var loadedAt = Date.distantPast
    private var running: Task<Void, Never>?

    init(_ fetch: @escaping () async throws -> T) {
        self.fetch = fetch
    }

    /// Load now, unless a load is already on its way (then wait for that one).
    func load() async {
        if let running {
            await running.value
            return
        }
        let task = Task { await run() }
        running = task
        await task.value
        running = nil
    }

    private func run() async {
        loading = true
        defer { loading = false }
        do {
            let fresh = try await fetch()
            value = fresh
            error = nil
            loadedAt = Date()
        } catch is CancellationError {
            // the screen went away
        } catch {
            if let api = error as? APIError, api.signedOut { return } // the app shows the sign-in
            self.error = error
            if value != nil { AppState.shared.toast(Errors.message(error)) }
        }
    }

    /// Coming back into view: load again unless the answer is fresh (a dialog closing, say).
    func refreshIfStale() async {
        if value == nil || Date().timeIntervalSince(loadedAt) > 1 { await load() }
    }

    /// Change what is shown without asking the server (after an action answered with it).
    func set(_ value: T) {
        self.value = value
    }
}

/// Shows a Loader's data: a spinner first, the failure page when the first load fails.
struct Loaded<T, Content: View>: View {
    @ObservedObject var loader: Loader<T>
    var every: Double = 0
    @ViewBuilder var content: (T) -> Content

    init(_ loader: Loader<T>, every: Double = 0, @ViewBuilder content: @escaping (T) -> Content) {
        self.loader = loader
        self.every = every
        self.content = content
    }

    var body: some View {
        Group {
            if let value = loader.value {
                content(value)
            } else if let error = loader.error {
                Failure(message: Errors.message(error)) { Task { await loader.load() } }
            } else {
                ProgressView().controlSize(.large).tint(.muted).frame(maxWidth: .infinity, maxHeight: .infinity)
                    .background(Backdrop())
            }
        }
        .task {
            await loader.refreshIfStale()
            guard every > 0 else { return }
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: UInt64(every * 1_000_000_000))
                if Task.isCancelled { break }
                await loader.load()
            }
        }
    }
}

/// "Can't load this page" with the reason and Try again.
struct Failure: View {
    let message: String
    let retry: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(L("load_failed")).font(.system(size: 26, weight: .heavy)).foregroundStyle(Color.fg)
            Text(message).foregroundStyle(Color.muted).fixedSize(horizontal: false, vertical: true)
            Button(L("try_again"), action: retry).primaryButton().padding(.top, 8)
            Spacer()
        }
        .padding(24)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(Backdrop())
    }
}

/// Runs something on the server, then `done`; a failure shows as a toast.
@MainActor
func act<T>(_ work: @escaping () async throws -> T, done: @escaping (T) -> Void = { _ in }, failed: (() -> Void)? = nil) {
    Task {
        do {
            let result = try await work()
            done(result)
        } catch {
            failed?()
            if let api = error as? APIError, api.signedOut { return }
            AppState.shared.toast(Errors.message(error))
        }
    }
}
