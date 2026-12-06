import CryptoKit
import Foundation
import Security

/// One HTTP exchange with the workshop server. A self-signed certificate is accepted only when
/// its SHA-256 fingerprint matches the one the person trusted (the "pin"); any other certificate
/// must pass the system's own check. Redirects are not followed, and cookies are handled by
/// Cookies, never by URLSession.
enum HTTP {
    struct Response: Sendable {
        let status: Int
        let body: Data
        let response: HTTPURLResponse

        var text: String { String(decoding: body, as: UTF8.self) }

        func header(_ name: String) -> String? { response.value(forHTTPHeaderField: name) }

        var contentType: String { header("Content-Type") ?? "" }
    }

    /// The server's certificate is not one this phone trusts: the setup screen offers to trust it.
    struct UntrustedServer: Error {
        let fingerprint: String
    }

    static func send(
        _ method: String,
        _ url: String,
        body: Data? = nil,
        type: String? = nil,
        cookie: String? = nil,
        pin: String? = nil,
        timeout: TimeInterval = 15
    ) async throws -> Response {
        guard let target = URL(string: url) else { throw URLError(.badURL) }
        var request = URLRequest(url: target, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: timeout)
        request.httpMethod = method
        request.httpBody = body
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if let type { request.setValue(type, forHTTPHeaderField: "Content-Type") }
        if let cookie { request.setValue(cookie, forHTTPHeaderField: "Cookie") }
        request.setValue(userAgent, forHTTPHeaderField: "User-Agent")

        let config = URLSessionConfiguration.ephemeral
        config.httpCookieStorage = nil
        config.httpShouldSetCookies = false
        config.urlCache = nil
        config.timeoutIntervalForRequest = timeout
        config.timeoutIntervalForResource = max(timeout, 30)
        config.waitsForConnectivity = false
        let guardian = Guardian(pin: pin)
        let session = URLSession(configuration: config, delegate: guardian, delegateQueue: nil)
        defer { session.finishTasksAndInvalidate() }
        do {
            let (data, response) = try await session.data(for: request)
            guard let http = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
            return Response(status: http.statusCode, body: data, response: http)
        } catch {
            if let rejected = guardian.rejected { throw UntrustedServer(fingerprint: rejected) }
            throw error
        }
    }

    static let userAgent: String = {
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "?"
        return "8806-workshop-ios/\(version)"
    }()

    static func fingerprint(_ certificate: SecCertificate) -> String {
        let der = SecCertificateCopyData(certificate) as Data
        return Store.fingerprint(digest: Data(SHA256.hash(data: der)))
    }

    /// Checks the server's certificate, and refuses redirects.
    private final class Guardian: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
        let pin: String?
        private(set) var rejected: String?

        init(pin: String?) {
            self.pin = pin
        }

        func urlSession(
            _ session: URLSession,
            didReceive challenge: URLAuthenticationChallenge,
            completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void
        ) {
            guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
                  let trust = challenge.protectionSpace.serverTrust
            else {
                completionHandler(.performDefaultHandling, nil)
                return
            }
            let chain = (SecTrustCopyCertificateChain(trust) as? [SecCertificate]) ?? []
            let leaf = chain.first.map(HTTP.fingerprint)
            // A pinned self-signed certificate is accepted for whatever address the server has.
            if let pin, let leaf, pin == leaf {
                completionHandler(.useCredential, URLCredential(trust: trust))
                return
            }
            if SecTrustEvaluateWithError(trust, nil) {
                completionHandler(.useCredential, URLCredential(trust: trust))
                return
            }
            rejected = leaf ?? ""
            completionHandler(.cancelAuthenticationChallenge, nil)
        }

        func urlSession(
            _ session: URLSession,
            task: URLSessionTask,
            willPerformHTTPRedirection response: HTTPURLResponse,
            newRequest request: URLRequest,
            completionHandler: @escaping (URLRequest?) -> Void
        ) {
            completionHandler(nil)
        }
    }
}

/// Builds a multipart/form-data body (photos and profile fields).
struct Multipart {
    let boundary = "----8806" + UUID().uuidString.replacingOccurrences(of: "-", with: "")
    private(set) var data = Data()

    var contentType: String { "multipart/form-data; boundary=\(boundary)" }

    mutating func field(_ name: String, _ value: String?) {
        guard let value, !value.isEmpty else { return }
        data.append("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(name)\"\r\n\r\n\(value)\r\n")
    }

    mutating func jpeg(_ name: String, _ bytes: Data, index: Int) {
        data.append("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(name)\"; filename=\"photo\(index).jpg\"\r\n")
        data.append("Content-Type: image/jpeg\r\n\r\n")
        data.append(bytes)
        data.append("\r\n")
    }

    func bytes() -> Data {
        var out = data
        out.append("--\(boundary)--\r\n")
        return out
    }
}

private extension Data {
    mutating func append(_ text: String) {
        append(Data(text.utf8))
    }
}
