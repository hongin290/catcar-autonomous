import AppKit
import Foundation
import WebKit

final class CockpitAppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private var window: NSWindow!
    private var webView: WKWebView!
    private var serverProcess: Process?
    private let port = 8765

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.appearance = NSAppearance(named: .darkAqua)
        setupWindow()
        startPythonBackend()
        waitAndLoadUI(retries: 60)
    }

    private func setupWindow() {
        let frame = NSRect(x: 0, y: 0, width: 1280, height: 780)
        window = NSWindow(
            contentRect: frame,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "CatCar Digital Cockpit"
        window.titlebarAppearsTransparent = true
        window.backgroundColor = NSColor(red: 0.027, green: 0.039, blue: 0.063, alpha: 1.0)
        window.minSize = NSSize(width: 1020, height: 640)
        window.center()
        window.delegate = self

        let config = WKWebViewConfiguration()
        config.preferences.setValue(true, forKey: "developerExtrasEnabled")

        webView = WKWebView(frame: frame, configuration: config)
        webView.autoresizingMask = [.width, .height]
        webView.setValue(false, forKey: "drawsBackground")

        let splashHTML = """
        <!DOCTYPE html><html><body style="margin:0;height:100vh;display:flex;flex-direction:column;
        align-items:center;justify-content:center;background:#070a10;color:#c8daf5;
        font-family:-apple-system,sans-serif;gap:12px;">
        <div style="font-size:20px;font-weight:800;letter-spacing:0.2em;">CATCAR COCKPIT</div>
        <div style="font-size:13px;color:#7f90ab;">Starting Vision &amp; Instrument Cluster...</div>
        </body></html>
        """
        webView.loadHTMLString(splashHTML, baseURL: nil)

        window.contentView = webView
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    private func resolveAppRoot() -> URL {
        // .../mac_esp_app/CatCar ESP32.app/Contents/MacOS/CatCarESP32 -> .../mac_esp_app
        let exeURL = Bundle.main.executableURL!.resolvingSymlinksInPath()
        return exeURL
            .deletingLastPathComponent() // MacOS
            .deletingLastPathComponent() // Contents
            .deletingLastPathComponent() // CatCar ESP32.app
            .deletingLastPathComponent() // mac_esp_app
    }

    private func startPythonBackend() {
        let appRoot = resolveAppRoot()
        let pyURL = appRoot.appendingPathComponent("../pc_controller/.venv/bin/python").standardized
        let scriptURL = appRoot.appendingPathComponent("cockpit_server.py")

        let proc = Process()
        proc.executableURL = pyURL
        proc.arguments = [scriptURL.path, "--port", "\(port)"]
        proc.currentDirectoryURL = appRoot
        let logPath = "/tmp/catcar_cockpit.log"
        FileManager.default.createFile(atPath: logPath, contents: nil, attributes: nil)
        let logHandle = FileHandle(forWritingAtPath: logPath)
        proc.standardOutput = logHandle ?? FileHandle.nullDevice
        proc.standardError = logHandle ?? FileHandle.nullDevice

        do {
            try proc.run()
            serverProcess = proc
        } catch {
            NSLog("Failed to launch cockpit backend: \(error)")
        }
    }

    private func waitAndLoadUI(retries: Int) {
        guard retries > 0 else { return }
        let url = URL(string: "http://127.0.0.1:\(port)/api/state")!
        let task = URLSession.shared.dataTask(with: url) { [weak self] _, response, _ in
            guard let self = self else { return }
            if let http = response as? HTTPURLResponse, http.statusCode == 200 {
                DispatchQueue.main.async {
                    let pageURL = URL(string: "http://127.0.0.1:\(self.port)/")!
                    self.webView.load(URLRequest(url: pageURL))
                }
            } else {
                DispatchQueue.global().asyncAfter(deadline: .now() + 0.2) {
                    self.waitAndLoadUI(retries: retries - 1)
                }
            }
        }
        task.resume()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        return true
    }

    func applicationWillTerminate(_ notification: Notification) {
        if let proc = serverProcess, proc.isRunning {
            proc.terminate()
            proc.waitUntilExit()
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = CockpitAppDelegate()
app.delegate = delegate
app.run()
