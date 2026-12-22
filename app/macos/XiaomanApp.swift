import Cocoa
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    var window: NSWindow!
    var webView: WKWebView!
    let home = URL(string: "http://127.0.0.1:8797/")!

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        buildMenu()
        let cfg = WKWebViewConfiguration()
        webView = WKWebView(frame: .zero, configuration: cfg)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1360, height: 900),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "小满"
        window.contentView = webView
        window.minSize = NSSize(width: 980, height: 680)
        window.center()
        window.setFrameAutosaveName("XiaomanAppWindow")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        launchBackend()
        loadWhenReady(attempt: 0)
    }

    func buildMenu() {
        let main = NSMenu()
        let appItem = NSMenuItem()
        main.addItem(appItem)
        let appMenu = NSMenu()
        appItem.submenu = appMenu
        let refresh = NSMenuItem(title: "刷新", action: #selector(reloadPage), keyEquivalent: "r")
        refresh.target = self
        appMenu.addItem(refresh)
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "退出 小满", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        NSApp.mainMenu = main
    }

    @objc func reloadPage() { webView.load(URLRequest(url: home)) }

    func launchBackend() {
        let fm = FileManager.default
        let candidates = [
            Bundle.main.bundleURL.deletingLastPathComponent().appendingPathComponent("项目/scripts/app_up.sh"),
            fm.homeDirectoryForCurrentUser.appendingPathComponent("Desktop/小满/项目/scripts/app_up.sh"),
        ]
        guard let script = candidates.first(where: { fm.fileExists(atPath: $0.path) }) else { return }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/zsh")
        p.arguments = [script.path]
        do { try p.run() } catch { NSLog("app_up failed: \(error)") }
    }

    func loadWhenReady(attempt: Int) {
        if attempt > 80 { showOffline(); return }
        DispatchQueue.global().asyncAfter(deadline: .now() + 0.35) {
            var ok = false
            if let u = URL(string: "http://127.0.0.1:8797/healthz"),
               let d = try? Data(contentsOf: u), let s = String(data: d, encoding: .utf8), s.contains("ok") { ok = true }
            DispatchQueue.main.async {
                if ok { self.webView.load(URLRequest(url: self.home)) }
                else { self.loadWhenReady(attempt: attempt + 1) }
            }
        }
    }

    func showOffline() {
        let html = """
        <html><head><meta charset="utf-8"><style>
        body{background:#f5efe3;color:#25221e;font:15px -apple-system,"PingFang SC";display:flex;align-items:center;justify-content:center;height:100vh;margin:0}
        .b{text-align:center;max-width:440px}.b h1{font:600 30px "Songti SC",serif;margin:0 0 8px}.b p{color:#837a6c;line-height:1.7}
        a{display:inline-block;margin-top:16px;background:#25221e;color:#fff;text-decoration:none;border-radius:99px;padding:8px 18px}
        </style></head><body><div class="b"><h1>小满还没起来</h1>
        <p>本机服务没有按时响应。点下面重试；如果还不行，看看 <code>~/dafeiyu/run/app-up.log</code>。</p>
        <a href="http://127.0.0.1:8797/">重试</a></div></body></html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url { webView.load(URLRequest(url: url)) }
        return nil
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.run()
