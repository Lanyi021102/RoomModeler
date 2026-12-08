import Foundation

/// The project folders are the source of truth, including projects saved by earlier versions.
struct ModelLibrary {
    let root: URL

    struct Entry {
        let folder: URL
        let title: String
        let variants: [String]
        let updated: Date

        var card: [String: Any] {
            ["id": folder.lastPathComponent, "title": title, "variants": variants,
             "updated": Int64(updated.timeIntervalSince1970 * 1000)]
        }

        var covers: [URL] {
            variants.reversed().flatMap { variant in
                ["overview.png", "preview.png", "whitebox.png"].map {
                    folder.appendingPathComponent(variant).appendingPathComponent($0)
                }
            }
        }
    }

    static func hasModel(_ folder: URL) -> Bool {
        ["scene.glb", "scene.blend", "scene.json"].allSatisfy {
            let file = folder.appendingPathComponent($0)
            guard let info = try? file.resourceValues(forKeys: [.isRegularFileKey, .fileSizeKey]) else { return false }
            return info.isRegularFile == true && (info.fileSize ?? 0) > 0
        }
    }

    private struct SceneTitle: Decodable { let title: String? }

    func entry(_ id: String) -> Entry? {
        guard let uuid = UUID(uuidString: id), uuid.uuidString.lowercased() == id.lowercased() else { return nil }
        let folder = root.appendingPathComponent(id, isDirectory: true)
        guard let data = try? Data(contentsOf: folder.appendingPathComponent("scene.json")),
              let scene = try? JSONDecoder().decode(SceneTitle.self, from: data) else { return nil }
        let variants = ["base", "refined"].filter { Self.hasModel(folder.appendingPathComponent($0)) }
        guard !variants.isEmpty else { return nil }
        let updated = variants.compactMap {
            try? folder.appendingPathComponent("\($0)/scene.glb").resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate
        }.max() ?? .distantPast
        let title = scene.title?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        return Entry(folder: folder, title: title.isEmpty ? "未命名模型" : title, variants: variants, updated: updated)
    }

    func entries() throws -> [Entry] {
        let folders: [URL]
        do {
            folders = try FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: nil, options: [.skipsHiddenFiles])
        } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
            return []
        }
        return folders.compactMap { entry($0.lastPathComponent) }.sorted {
            if $0.updated != $1.updated { return $0.updated > $1.updated }
            return $0.folder.lastPathComponent < $1.folder.lastPathComponent
        }
    }
}
