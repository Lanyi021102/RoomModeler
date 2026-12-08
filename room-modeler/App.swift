import AppKit
import ImageIO
import UniformTypeIdentifiers
import WebKit

final class RoomApp: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKScriptMessageHandlerWithReply {
    let fm = FileManager.default
    let defaults = UserDefaults.standard
    private let renderQueue = DispatchQueue(label: "RoomModeler.overview", qos: .userInitiated)
    private let libraryQueue = DispatchQueue(label: "RoomModeler.library", qos: .userInitiated)
    lazy var library = ModelLibrary(root: support.appendingPathComponent("Projects", isDirectory: true))
    lazy var resources = Bundle.main.resourceURL!
    lazy var support = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("RoomModeler", isDirectory: true)
    var window: NSWindow!
    var web: WKWebView!
    var job: URL?
    var result: URL?
    var photos: [[String: Any]] = []
    var scene: [String: Any] = [:]
    var precision = "standard"
    var pendingReview = false
    var running = false
    var currentProcess: Process?
    var codexLoginProcess: Process?
    var summary: [String: Any] = [:]
    func applicationDidFinishLaunching(_ notification: Notification) {
        let controller = WKUserContentController()
        controller.add(self, name: "room")
        controller.addScriptMessageHandler(self, contentWorld: .page, name: "roomModel")
        controller.addScriptMessageHandler(self, contentWorld: .page, name: "roomLibrary")
        let config = WKWebViewConfiguration()
        config.userContentController = controller
        web = WKWebView(frame: .zero, configuration: config)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1220, height: 780),
            styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.appearance = NSAppearance(named: .aqua)
        window.title = "照片建模"
        window.minSize = NSSize(width: 820, height: 620)
        window.contentView = web
        window.center()
        addMenus()
        let ui = resources.appendingPathComponent("web")
        web.loadFileURL(ui.appendingPathComponent("index.html"), allowingReadAccessTo: resources)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        NSLog("RoomModeler ready")
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        if let process = currentProcess, process.isRunning { process.terminate() }
        if let process = codexLoginProcess, process.isRunning { process.terminate() }
    }

    func addMenus() {
        let root = NSMenu(), app = NSMenu(), edit = NSMenu(title: "编辑")
        let appItem = NSMenuItem(), editItem = NSMenuItem()
        root.addItem(appItem); root.addItem(editItem)
        appItem.submenu = app; editItem.submenu = edit
        app.addItem(withTitle: "退出照片建模", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        edit.addItem(withTitle: "撤销", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "拷贝", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        NSApp.mainMenu = root
    }

    func emit(_ name: String, _ content: [String: Any] = [:]) {
        guard let data = try? JSONSerialization.data(withJSONObject: ["type": name, "value": content]),
              let encoded = String(data: data, encoding: .utf8) else { return }
        web.evaluateJavaScript("window.roomEvent(\(encoded))", completionHandler: nil)
    }

    func error(_ text: String) { emit("error", ["message": text]) }

    func readJSON(_ url: URL) -> [String: Any] {
        guard let data = try? Data(contentsOf: url), let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return [:] }
        return object
    }

    func reset() {
        job = nil; result = nil; photos = []; scene = [:]; summary = [:]
        pendingReview = false
        emit("reset")
    }

    func newJob() throws -> URL {
        if let job { return job }
        let base = support.appendingPathComponent("Projects/\(UUID().uuidString.lowercased())", isDirectory: true)
        try fm.createDirectory(at: base.appendingPathComponent("photos"), withIntermediateDirectories: true)
        job = base
        return base
    }

    func jpeg(_ bytes: Data, maxSize: Int) -> Data? {
        guard let input = CGImageSourceCreateWithData(bytes as CFData, nil),
              let image = CGImageSourceCreateThumbnailAtIndex(input,0,[
                kCGImageSourceCreateThumbnailFromImageAlways: true,
                kCGImageSourceCreateThumbnailWithTransform: true,
                kCGImageSourceThumbnailMaxPixelSize: maxSize
              ] as CFDictionary) else { return nil }
        let encoded = NSMutableData()
        guard let out = CGImageDestinationCreateWithData(encoded,UTType.jpeg.identifier as CFString,1,nil) else { return nil }
        CGImageDestinationAddImage(out,image,[kCGImageDestinationLossyCompressionQuality: 0.87] as CFDictionary)
        return CGImageDestinationFinalize(out) ? encoded as Data : nil
    }

    func addPhoto(_ name: String, contents: Data) throws {
        guard photos.count < 12 else { throw AppError("每个任务最多接收 12 张照片。") }
        guard contents.count <= 40 * 1024 * 1024,
              let normalized = jpeg(contents, maxSize: 1920),
              let thumb = jpeg(normalized, maxSize: 920) else { throw AppError("无法读取照片 \(name)。") }
        let directory = try newJob().appendingPathComponent("photos")
        let index = photos.count
        try normalized.write(to: directory.appendingPathComponent(String(format: "%02d.jpg", index)),options:.atomic)
        photos.append(["name":name,"src":"data:image/jpeg;base64,"+thumb.base64EncodedString()])
    }

    func pickPhotos() {
        let panel = NSOpenPanel()
        panel.title = "选择照片"
        panel.allowedContentTypes = [.image]
        panel.allowsMultipleSelection = true
        panel.canChooseDirectories = false
        panel.beginSheetModal(for: window) { [weak self] selected in
            guard let self, selected == .OK else { return }
            if self.result != nil { self.reset() }
            self.updatePhotos {
                for url in panel.urls { try self.addPhoto(url.lastPathComponent,contents: Data(contentsOf:url)) }
            }
        }
    }

    private func updatePhotos(_ load: () throws -> Void) {
        var failure: Error?
        do { try load() } catch { failure = error }
        emit("photos", ["items": photos])
        if let failure { error(failure.localizedDescription) }
    }

    func pickDirectory(_ purpose: String, onPick: @escaping (URL) -> Void) {
        let panel = NSOpenPanel()
        panel.title = purpose
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.beginSheetModal(for: window) { result in
            if result == .OK, let url = panel.url { onPick(url) }
        }
    }

    func blenderPath() -> URL? {
        var possible: [String] = []
        if let saved=defaults.string(forKey:"blender") { possible.append(saved) }
        possible.append(contentsOf:["/Applications/Blender.app", support.appendingPathComponent("Runtime/Blender.app").path])
        return executable(possible,"Blender")
    }

    func codexPath() -> URL? {
        let bundled = "Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
        let bundledApp = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.openai.chat")
            ?? URL(fileURLWithPath: "/Applications/ChatGPT.app", isDirectory: true)
        let shellPaths = (ProcessInfo.processInfo.environment["PATH"] ?? "").split(separator: ":")
            .map { URL(fileURLWithPath: String($0), isDirectory: true).appendingPathComponent("codex").path }
        let paths = [bundledApp.appendingPathComponent(bundled).path, "/opt/homebrew/bin/codex", "/usr/local/bin/codex"] + shellPaths
        return executable(paths, "codex")
    }

    private func updateCodexStatus() {
        guard let path = codexPath() else {
            emit("codexStatus", ["available": false, "message": "未找到 Codex CLI。请安装 ChatGPT 桌面版或官方 Codex CLI。"])
            return
        }
        if codexLoginProcess != nil {
            emit("codexStatus", ["available": true, "loggingIn": true, "message": "请在浏览器中完成 ChatGPT 登录。"])
            return
        }
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let process = Process(), pipe = Pipe()
            process.executableURL = path
            process.arguments = ["login", "status"]
            process.standardOutput = pipe
            process.standardError = pipe
            process.standardInput = FileHandle.nullDevice
            var message = "无法读取 Codex 登录状态。"
            do {
                try process.run()
                let status = String(decoding: pipe.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self).lowercased()
                process.waitUntilExit()
                message = process.terminationStatus == 0 && status.contains("logged in using chatgpt")
                    ? "Codex 已通过 ChatGPT 登录。" : "请通过 ChatGPT 登录 Codex，以使用订阅额度。"
            } catch {}
            let result = message
            DispatchQueue.main.async { self?.emit("codexStatus", ["available": true, "message": result]) }
        }
    }

    private func startCodexLogin() {
        guard codexLoginProcess == nil, let cli = codexPath() else { return }
        let process = Process()
        process.executableURL = cli
        process.arguments = ["login"]
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        process.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async {
                self?.codexLoginProcess = nil
                self?.updateCodexStatus()
            }
        }
        do {
            try process.run()
            codexLoginProcess = process
            updateCodexStatus()
        } catch { self.error("无法启动 Codex 登录。") }
    }

    func executable(_ paths: [String], _ name: String) -> URL? {
        for path in paths {
            var url = URL(fileURLWithPath:path)
            if url.pathExtension=="app" { url.appendPathComponent("Contents/MacOS/\(name)") }
            if fm.isExecutableFile(atPath:url.path) { return url }
        }
        return nil
    }

    func showSettings() {
        emit("settings",[
            "blender":blenderPath()?.path ?? "", "godot":defaults.string(forKey:"godot") ?? "/Applications/Godot.app",
            "project":defaults.string(forKey:"project") ?? ""])
        updateCodexStatus()
    }

    func launch(_ executable: URL, args: [String], cwd: URL, env: [String:String] = [:],
                onEvent: @escaping ([String:Any])->Void, completion: @escaping (Int32,Bool)->Void) {
        let process = Process(), pipe = Pipe()
        process.executableURL = executable
        process.arguments = args
        process.currentDirectoryURL = cwd
        process.environment = ProcessInfo.processInfo.environment.merging(env){ _, value in value }
        process.standardOutput = pipe
        process.standardError = pipe
        currentProcess = process
        do { try process.run() } catch { completion(-1,false); return }
        DispatchQueue.global(qos: .userInitiated).async { [self] in
            var remaining = Data()
            let reader = pipe.fileHandleForReading
            var status = false
            while true {
                let chunk = reader.availableData
                if chunk.isEmpty { break }
                remaining.append(chunk)
                while let nl = remaining.firstIndex(of: 10) {
                    var line = Data(remaining[..<nl])
                    remaining.removeSubrange(...nl)
                    if line.starts(with: Data("ROOM_EVENT ".utf8)) { line.removeFirst(11) }
                    if let message = try? JSONSerialization.jsonObject(with: line) as? [String:Any], let event = message["event"] as? String {
                        if event == "error" { status = true }
                        DispatchQueue.main.async { onEvent(message) }
                    }
                }
            }
            process.waitUntilExit()
            let reportedError = status
            DispatchQueue.main.async {
                self.currentProcess = nil
                completion(process.terminationStatus,reportedError)
            }
        }
    }

    func analysis(_ choice: String) {
        guard !running, let job, !photos.isEmpty else { error("先添加照片。"); return }
        guard let cli = codexPath() else {
            showSettings()
            error("未找到 Codex CLI。")
            return
        }
        guard blenderPath() != nil else { showSettings(); error("请选择 Blender 应用的位置。"); return }
        precision = ["light","standard","fine"].contains(choice) ? choice : "standard"
        pendingReview=false; running=true
        emit("progress",["stage":"analyzing"])
        launch(URL(fileURLWithPath:"/usr/bin/python3"), args:[resources.appendingPathComponent("engine/analyze.py").path,job.path,precision], cwd:job,
               env:["ROOM_CODEX_EXECUTABLE":cli.path], onEvent:{ [weak self] event in
            guard let self else { return }
            if event["event"] as? String == "analysis", let scene=event["scene"] as? [String:Any] {
                self.scene=scene
                self.emit("analysis",["scene":scene, "usage":event["usage"] ?? NSNull()])
            }
            if event["event"] as? String == "error" { self.error(event["message"] as? String ?? "分析失败") }
        },completion:{[weak self] code,reported in
            guard let self else { return }
            self.running=false
            if code == SIGTERM { self.error("已停止照片分析。"); return }
            guard code==0 else { if !reported { self.error("照片分析失败，检查设置后重试。"); }; return }
            if let requests=self.scene["questions"] as? [[String:Any]], !requests.isEmpty {
                self.pendingReview=true
                self.emit("review",["questions":requests])
            } else { self.build(false) }
        })
    }

    func summaryFor(_ directory: URL, savedManifest: [String: Any]? = nil) {
        guard let job else { return }
        summary = savedManifest ?? readJSON(directory.appendingPathComponent("scene.json"))
        result=directory
        let variants = ["base", "refined"].filter { ModelLibrary.hasModel(job.appendingPathComponent($0)) }
        let camera = summary["camera"] ?? scene["camera"] ?? NSNull()
        let reviewState = (try? String(contentsOf: job.appendingPathComponent("review-status.txt"), encoding: .utf8)) ?? ""
        var renders: [String] = []
        for variant in variants {
            let folder = job.appendingPathComponent(variant)
            if fm.fileExists(atPath: folder.appendingPathComponent("preview.png").path) { renders.append(variant) }
            if variant == "base", fm.fileExists(atPath: folder.appendingPathComponent("whitebox.png").path) {
                renders.append("whitebox")
            }
        }
        emit("result", ["project": job.lastPathComponent, "variant": directory.lastPathComponent,
                        "variants": variants, "manifest": summary, "camera": camera,
                        "items": scene["items"] ?? [], "renders": renders,
                        "reviewStatus": reviewState, "precision": precision, "reopened": savedManifest != nil])
    }

    private func handleLibrary(_ body: [String: Any], reply: @escaping (Any?, String?) -> Void) {
        let store = library
        let action = body["action"] as? String
        let projectID = body["project"] as? String ?? ""
        switch action {
        case "list":
            libraryQueue.async {
                do {
                    let cards = try store.entries().map { $0.card }
                    DispatchQueue.main.async { reply(cards, nil) }
                } catch { DispatchQueue.main.async { reply(nil, "无法读取本机模型库。") } }
            }
        case "cover":
            libraryQueue.async {
                let cover = store.entry(projectID)?.covers.lazy.compactMap { file -> String? in
                    guard let bytes = try? Data(contentsOf: file),
                          let thumb = self.jpeg(bytes, maxSize: 480) else { return nil }
                    return "data:image/jpeg;base64," + thumb.base64EncodedString()
                }.first
                DispatchQueue.main.async { reply(cover ?? "", nil) }
            }
        case "open":
            guard !running else { reply(nil, "请等待当前任务完成。"); return }
            running = true
            libraryQueue.async {
                guard let entry = store.entry(projectID), let variant = entry.variants.last else {
                    DispatchQueue.main.async { self.running = false; reply(nil, "模型文件已移动或缺失。") }
                    return
                }
                let directory = entry.folder.appendingPathComponent(variant)
                let plan = self.readJSON(entry.folder.appendingPathComponent("scene.json"))
                var manifest = self.readJSON(directory.appendingPathComponent("scene.json"))
                guard !plan.isEmpty, !manifest.isEmpty else {
                    DispatchQueue.main.async { self.running = false; reply(nil, "模型清单无法读取。") }
                    return
                }
                manifest["title"] = manifest["title"] ?? entry.title
                manifest["scale_note"] = manifest["scale_note"] ?? plan["scale_note"] ?? ""
                let saved = self.savedPhotos(in: entry.folder)
                DispatchQueue.main.async {
                    self.reset()
                    self.job = entry.folder
                    self.scene = plan
                    self.precision = plan["precision"] as? String ?? "standard"
                    self.photos = saved
                    self.emit("photos", ["items": saved])
                    self.summaryFor(directory, savedManifest: manifest)
                    self.running = false
                    reply(true, nil)
                }
            }
        default: reply(nil, "无法执行模型库操作。")
        }
    }

    private func savedPhotos(in folder: URL) -> [[String: Any]] {
        let files = (try? fm.contentsOfDirectory(at: folder.appendingPathComponent("photos"),
                                                 includingPropertiesForKeys: nil)) ?? []
        return files.filter { $0.pathExtension.lowercased() == "jpg" }
            .sorted { $0.lastPathComponent < $1.lastPathComponent }.enumerated().compactMap { index, photo in
                guard let data = try? Data(contentsOf: photo), let thumb = jpeg(data, maxSize: 920) else { return nil }
                return ["name": "照片 \(index + 1)", "src": "data:image/jpeg;base64," + thumb.base64EncodedString()]
            }
    }

    func build(_ refine: Bool, revision: URL? = nil) {
        guard !running, let job, let blender=blenderPath() else { error("未找到建模任务或 Blender。"); return }
        running=true; pendingReview=false
        let photoReview = !refine && revision == nil && precision != "light"
        let stage = refine ? "refining" : revision == nil ? "building" : "correcting"
        let variant = refine ? "refined" : photoReview ? "draft" : revision == nil ? "base" : "corrected"
        let directory=job.appendingPathComponent(variant)
        emit("progress",["stage":stage])
        var args = ["--background","--factory-startup","--python-exit-code","1","--python",
                            resources.appendingPathComponent("engine/build_scene.py").path,"--",job.path,directory.path,
                            resources.appendingPathComponent("textures").path,refine ? "refine":"base",precision]
        if let revision { args.append(revision.path) }
        launch(blender,args:args,cwd:job,
               onEvent:{[weak self] event in
            guard let self, revision == nil else { return }
            if event["event"] as? String == "geometry" {
                self.emit("geometry", ["project": job.lastPathComponent, "draft": photoReview,
                                       "camera": self.scene["camera"] ?? NSNull()])
            }
            if event["event"] as? String == "rendering" { self.emit("progress",["stage":"rendering"]) }
        },completion:{[weak self] code,_ in
            guard let self else { return }
            self.running=false
            if code == SIGTERM { self.error("已停止建模。"); return }
            guard code==0, ModelLibrary.hasModel(directory) else {
                if revision != nil {
                    self.publishModel(job.appendingPathComponent("draft"), reviewStatus: "修正版本生成失败，已保留通过本地自检的初模。")
                } else { self.error("Blender 未能完成这次建模，请检查照片或重试。") }
                return
            }
            if photoReview { self.reviewDraft(directory) }
            else if let revision { self.publishModel(directory, revision: revision, reviewStatus: "已由 Codex 对照原照检查并重建。") }
            else { self.summaryFor(directory) }
        })
    }

    func reviewDraft(_ directory: URL) {
        guard let job else { return }
        guard let cli = codexPath() else {
            publishModel(directory, reviewStatus: "已完成本地自检。")
            return
        }
        running = true
        emit("progress", ["stage": "checking"])
        var changed = false
        launch(URL(fileURLWithPath: "/usr/bin/python3"),
               args: [resources.appendingPathComponent("engine/review.py").path, job.path, precision], cwd: job,
               env: ["ROOM_CODEX_EXECUTABLE":cli.path], onEvent: { event in
            if event["event"] as? String == "checked" { changed = event["changed"] as? Bool ?? false }
        }, completion: { [weak self] code, _ in
            guard let self else { return }
            self.running = false
            if code == SIGTERM { self.error("已停止自检。"); return }
            if code == 0 && changed {
                self.build(false, revision: job.appendingPathComponent("scene.reviewed.json"))
                return
            }
            self.publishModel(directory, reviewStatus: code == 0 ? "Codex 已对照原照完成自检。" : "Codex 复核暂未完成，已保留通过本地自检的初模。")
        })
    }

    func publishModel(_ folder: URL, revision: URL? = nil, reviewStatus: String) {
        guard let job else { return }
        let destination = job.appendingPathComponent("base")
        do {
            let data = try revision.map { try Data(contentsOf: $0) }
            try fm.moveItem(at: folder, to: destination)
            if let data {
                do { try data.write(to: job.appendingPathComponent("scene.json"), options: .atomic) }
                catch { try? fm.moveItem(at: destination, to: folder); throw error }
            }
            try? reviewStatus.write(to: job.appendingPathComponent("review-status.txt"), atomically: true, encoding: .utf8)
            summaryFor(destination)
        } catch { self.error("无法保存自检结果。\(error.localizedDescription)") }
    }

    func exportModel() {
        guard !running, let result else { return }
        let files = ["scene.blend", "scene.glb", "scene.json", "preview.png", "overview.png", "whitebox.png", "textures"]
        guard files.prefix(2).allSatisfy({ fm.fileExists(atPath: result.appendingPathComponent($0).path) }) else {
            error("结果文件缺失，请重新生成模型。")
            return
        }
        let title = summary["title"] as? String ?? "照片场景"
        let name = title.components(separatedBy: CharacterSet(charactersIn: "/:\\")).joined(separator: "-")
        let panel = NSSavePanel()
        panel.title = "导出模型"
        panel.allowedContentTypes = [.zip]
        panel.nameFieldStringValue = "\(name)-\(result.lastPathComponent == "refined" ? "细化" : "初模").zip"
        panel.canCreateDirectories = true
        panel.beginSheetModal(for: window) { [weak self] answer in
            guard let self, answer == .OK, let destination = panel.url else { return }
            let staging = destination.deletingLastPathComponent()
                .appendingPathComponent(".room-export-\(UUID().uuidString)", isDirectory: true)
            self.running = true
            self.emit("progress", ["stage": "exporting"])
            DispatchQueue.global(qos: .userInitiated).async {
                let failure: String?
                defer { try? self.fm.removeItem(at: staging) }
                do {
                    let contents = staging.appendingPathComponent("model", isDirectory: true)
                    try self.fm.createDirectory(at: contents, withIntermediateDirectories: true)
                    for file in files {
                        let source = result.appendingPathComponent(file)
                        if self.fm.fileExists(atPath: source.path) {
                            try self.fm.copyItem(at: source, to: contents.appendingPathComponent(file))
                        }
                    }
                    let archive = staging.appendingPathComponent("model.zip")
                    let zip = Process()
                    zip.executableURL = URL(fileURLWithPath: "/usr/bin/ditto")
                    zip.arguments = ["-c", "-k", "--norsrc", contents.path, archive.path]
                    try zip.run()
                    zip.waitUntilExit()
                    guard zip.terminationStatus == 0 else { throw AppError("无法压缩模型文件。") }
                    if self.fm.fileExists(atPath: destination.path) {
                        _ = try self.fm.replaceItemAt(destination, withItemAt: archive)
                    } else {
                        try self.fm.moveItem(at: archive, to: destination)
                    }
                    failure = nil
                } catch { failure = error.localizedDescription }
                DispatchQueue.main.async {
                    self.running = false
                    if let failure { self.error("导出失败。\(failure)") }
                    else { self.emit("exported", ["name": destination.lastPathComponent]) }
                }
            }
        }
    }

    func importToGodot(_ chosen: URL? = nil) {
        guard let result, !running else { return }
        let saved=defaults.string(forKey:"project")
        guard let project=chosen ?? saved.map({URL(fileURLWithPath:$0)}) else {
            pickDirectory("选择包含 project.godot 的项目文件夹") { [weak self] url in self?.importToGodot(url) }
            return
        }
        guard fm.fileExists(atPath:project.appendingPathComponent("project.godot").path),
              fm.fileExists(atPath:project.appendingPathComponent("addons/godot_level_editor/templates/empty_level.tscn").path) else {
            error("请选择已安装 GodotLevelEditor 的 Godot 项目目录。"); return
        }
        guard let godot=executable([defaults.string(forKey:"godot") ?? "/Applications/Godot.app"],"Godot") else {
            showSettings(); error("请在设置中选择 Godot 应用。"); return
        }
        defaults.set(project.path,forKey:"project")
        running=true
        emit("progress",["stage":"importing"])
        let identifier = "photo_room_" + UUID().uuidString.lowercased().prefix(8)
        launch(godot,args:["--headless","--path",project.path,"--script",resources.appendingPathComponent("engine/import_room.gd").path,
                          "--",result.path,identifier,"res://content/scenes/levels"],cwd:project,
               onEvent:{[weak self] event in
            if event["event"] as? String == "imported" { self?.emit("imported",event) }
            if event["event"] as? String == "error" { self?.error(event["message"] as? String ?? "导入失败") }
        }, completion:{[weak self] code,reported in
            self?.running=false
            if code != 0 && !reported { self?.error("Godot 无法完成导入，请确认项目可以在 Godot 中打开。") }
        })
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard message.frameInfo.isMainFrame, let body = message.body as? [String: Any] else {
            replyHandler(nil, "无法读取请求。"); return
        }
        if message.name == "roomLibrary" { handleLibrary(body, reply: replyHandler); return }
        guard let job, body["project"] as? String == job.lastPathComponent,
              let variant = body["variant"] as? String, ["base", "draft", "refined"].contains(variant),
              let offset = body["offset"] as? Int, offset >= 0 else {
            replyHandler(nil, "模型任务已切换。")
            return
        }
        let kind = body["asset"] as? String ?? "geometry"
        let assets = ["geometry": "scene.glb", "preview": "preview.png", "whitebox": "whitebox.png", "overview": "overview.png"]
        guard let filename = assets[kind] else {
            replyHandler(nil, "无法读取预览文件。")
            return
        }
        let folder = job.appendingPathComponent(variant)
        let file = folder.appendingPathComponent(filename)
        let needsOverview = kind == "overview" && variant != "draft" && offset == 0 && !fm.fileExists(atPath: file.path)
        let queue = needsOverview ? renderQueue : DispatchQueue.global(qos: .userInitiated)
        let blender = needsOverview ? blenderPath() : nil
        let script = resources.appendingPathComponent("engine/render_overview.py")
        queue.async {
            do {
                if needsOverview && !FileManager.default.fileExists(atPath: file.path) {
                    guard let blender else { throw AppError("找不到 Blender。") }
                    let process = Process()
                    process.executableURL = blender
                    process.arguments = ["--background", "--disable-autoexec", folder.appendingPathComponent("scene.blend").path,
                                         "--python-exit-code", "1", "--python", script.path, "--",
                                         job.appendingPathComponent("scene.json").path, file.path]
                    process.standardOutput = FileHandle.nullDevice
                    process.standardError = FileHandle.nullDevice
                    try process.run()
                    process.waitUntilExit()
                    guard process.terminationStatus == 0 else { throw AppError("Blender 未能完成轴测渲染。") }
                }
                let handle = try FileHandle(forReadingFrom: file)
                defer { try? handle.close() }
                let length = try handle.seekToEnd()
                guard UInt64(offset) < length else { throw AppError("无法读取模型文件。") }
                try handle.seek(toOffset: UInt64(offset))
                let chunk = try handle.read(upToCount: 512 * 1024) ?? Data()
                DispatchQueue.main.async { replyHandler(["length": length, "chunk": chunk.base64EncodedString()], nil) }
            } catch { DispatchQueue.main.async { replyHandler(nil, "无法读取模型文件。") } }
        }
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let body=message.body as? [String:Any], let action=body["action"] as? String else { return }
        if running && !["cancel","openResult"].contains(action) { return }
        switch action {
        case "pickPhotos": pickPhotos()
        case "reset": reset()
        case "drop":
            guard let files=body["files"] as? [[String:String]] else { return }
            if result != nil { reset() }
            updatePhotos {
                for file in files {
                    guard let name=file["name"], let str=file["data"], str.count<57_000_000, let data=Data(base64Encoded:str) else { continue }
                    try addPhoto(name,contents:data)
                }
            }
        case "generate": analysis(body["precision"] as? String ?? "standard")
        case "continueEstimated": if pendingReview { build(false) }
        case "refine": if result != nil { build(true) }
        case "useVariant":
            if let job, let name=body["variant"] as? String, ["base","refined"].contains(name) {
                let directory=job.appendingPathComponent(name)
                if fm.fileExists(atPath:directory.appendingPathComponent("scene.glb").path) { result=directory }
            }
        case "openResult": if let result { NSWorkspace.shared.open(result) }
        case "export": exportModel()
        case "import": importToGodot()
        case "cancel":
            if let currentProcess,currentProcess.isRunning { currentProcess.terminate() }
        case "settings": showSettings()
        case "codexLogin": startCodexLogin()
        case "pickProject": pickDirectory("选择 Godot 项目文件夹") { [weak self] url in
            guard let self else { return }
            guard self.fm.fileExists(atPath:url.appendingPathComponent("project.godot").path) else { self.error("文件夹里找不到 project.godot。"); return }
            self.defaults.set(url.path,forKey:"project")
            self.showSettings()
        }
        case "pickBlender", "pickGodot":
            let panel=NSOpenPanel()
            panel.allowedContentTypes=[.applicationBundle]
            panel.directoryURL=URL(fileURLWithPath:"/Applications")
            panel.beginSheetModal(for:window) { [weak self] answer in
                if let self, answer == .OK, let url=panel.url {
                    self.defaults.set(url.path,forKey:action=="pickBlender" ? "blender":"godot")
                    self.showSettings()
                }
            }
        default: break
        }
    }
}

struct AppError: LocalizedError {
    var errorDescription: String?
    init(_ message: String) { errorDescription = message }
}

@main
struct RoomLauncher {
    static func main() {
        let delegate = RoomApp()
        let application = NSApplication.shared
        application.setActivationPolicy(.regular)
        application.delegate = delegate
        withExtendedLifetime(delegate) { application.run() }
    }
}
