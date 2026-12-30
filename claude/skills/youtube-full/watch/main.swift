// yt-watch: asks Gemini about a public YouTube video, by its link.
//
// It exists so the Gemini key has one use. The key lives in the login Keychain, in an item only this
// program may open without asking (macOS ties that to this exact build). It's never printed, never on
// a command line, and only ever sent to Google's Gemini address, for a YouTube link.
//
//   yt-watch store                 take the key from the clipboard, keep it, empty the clipboard
//   yt-watch status                whether a key is kept (never the key)
//   yt-watch forget                remove it
//   yt-watch <link> ["question"]   the answer; without a question, a summary
//
// Rebuilding it makes a new program to the Keychain: macOS will ask, or run `store` again.

import AppKit
import Foundation
import Security

let service = "yt-watch"
let account = "gemini-api-key"
let endpoint = URL(string: "https://generativelanguage.googleapis.com/v1beta/interactions")!
let model = "gemini-helium" // free of charge on the free tier, and reads YouTube links (checked 2026-12-30)

func stop(_ message: String, _ code: Int32 = 1) -> Never {
  FileHandle.standardError.write(Data((message + "\n").utf8))
  exit(code)
}

let item: [String: Any] = [
  kSecClass as String: kSecClassGenericPassword,
  kSecAttrService as String: service,
  kSecAttrAccount as String: account,
]

func store() {
  let board = NSPasteboard.general
  let key = (board.string(forType: .string) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
  let plain = key.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber || "-_.".contains($0)) }
  let known = key.hasPrefix("AIza") || key.hasPrefix("AQ.")
  guard plain, known, (35...200).contains(key.count) else {
    stop("The clipboard doesn't hold a Gemini key. Nothing was kept or changed.")
  }
  SecItemDelete(item as CFDictionary)
  var new = item
  new[kSecValueData as String] = Data(key.utf8)
  new[kSecAttrLabel as String] = "yt-watch: Gemini key"
  let status = SecItemAdd(new as CFDictionary, nil)
  guard status == errSecSuccess else { stop("The Keychain refused it (\(status)).") }
  board.clearContents()
  print("Kept in the Keychain (\(key.count) characters). Clipboard emptied.")
}

func kept() -> Bool {
  var q = item
  q[kSecReturnAttributes as String] = true
  return SecItemCopyMatching(q as CFDictionary, nil) == errSecSuccess
}

func readKey() -> String {
  var q = item
  q[kSecReturnData as String] = true
  var out: CFTypeRef?
  let status = SecItemCopyMatching(q as CFDictionary, &out)
  guard status == errSecSuccess, let data = out as? Data, let key = String(data: data, encoding: .utf8)
  else { stop("No key to use (\(status)). Copy one in AI Studio, then: yt-watch store") }
  return key
}

/// The plain watch link for a YouTube address, or nil for anything else.
func watchLink(_ text: String) -> String? {
  guard let u = URLComponents(string: text), u.scheme == "https", let host = u.host?.lowercased()
  else { return nil }
  var id: String?
  let parts = u.path.split(separator: "/").map(String.init)
  if host == "youtu.be" {
    id = parts.first
  } else if ["youtube.com", "www.youtube.com", "m.youtube.com"].contains(host) {
    if parts.first == "watch" {
      id = u.queryItems?.first { $0.name == "v" }?.value
    } else if let kind = parts.first, ["shorts", "live", "embed"].contains(kind), parts.count > 1 {
      id = parts[1]
    }
  }
  guard let id, id.count == 11, id.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || "-_".contains($0)) })
  else { return nil }
  return "https://www.youtube.com/watch?v=\(id)"
}

func ask(_ link: String, _ question: String) {
  let key = readKey()
  var request = URLRequest(url: endpoint, timeoutInterval: 300)
  request.httpMethod = "POST"
  request.setValue("application/json", forHTTPHeaderField: "Content-Type")
  request.setValue(key, forHTTPHeaderField: "x-goog-api-key")
  let body: [String: Any] = [
    "model": model,
    "store": false,
    "input": [["type": "text", "text": question], ["type": "video", "uri": link]],
  ]
  request.httpBody = try! JSONSerialization.data(withJSONObject: body)
  let config = URLSessionConfiguration.ephemeral
  config.timeoutIntervalForResource = 300
  let done = DispatchSemaphore(value: 0)
  // Google's address only: a redirect elsewhere is refused, so the key can't follow it.
  final class NoRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(
      _: URLSession, task _: URLSessionTask, willPerformHTTPRedirection _: HTTPURLResponse,
      newRequest _: URLRequest, completionHandler: @escaping (URLRequest?) -> Void
    ) { completionHandler(nil) }
  }
  let session = URLSession(configuration: config, delegate: NoRedirects(), delegateQueue: nil)
  session.dataTask(with: request) { data, response, error in
    defer { done.signal() }
    let clean = { (s: String) in s.replacingOccurrences(of: key, with: "[key]") }
    if let error { stop(clean(error.localizedDescription)) }
    let code = (response as? HTTPURLResponse)?.statusCode ?? 0
    let json = data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any] ?? [:]
    guard code == 200 else {
      let why = (json["error"] as? [String: Any])?["message"] as? String
        ?? data.flatMap { String(data: $0.prefix(400), encoding: .utf8) } ?? "no reason given"
      stop("Gemini answered \(code): \(clean(why))")
    }
    let steps = json["steps"] as? [[String: Any]] ?? []
    let text = steps.filter { $0["type"] as? String == "model_output" }
      .flatMap { $0["content"] as? [[String: Any]] ?? [] }
      .compactMap { $0["text"] as? String }.joined(separator: "\n")
    if text.isEmpty { stop("Gemini sent no text (\(json.keys.sorted().joined(separator: ", "))).") }
    print(clean(text))
  }.resume()
  done.wait()
}

let args = Array(CommandLine.arguments.dropFirst())
switch args.first {
case "store": store()
case "status": print(kept() ? "A key is kept." : "No key is kept.")
case "forget":
  print(SecItemDelete(item as CFDictionary) == errSecSuccess ? "Removed." : "There was none to remove.")
case let link?:
  guard let link = watchLink(link) else { stop("That isn't a YouTube link.") }
  ask(link, args.count > 1 ? args[1]
    : "Summarize this video: one sentence on what it is, then the key points with timestamps, including what is only shown on screen.")
case nil: stop("yt-watch store | status | forget | <YouTube link> [\"question\"]", 64)
}
