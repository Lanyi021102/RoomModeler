extends SceneTree

const TEMPLATE := "res://addons/godot_level_editor/templates/empty_level.tscn"


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() != 3:
		fail("缺少导入参数。")
		return
	var job := args[0]
	var id := args[1]
	var destination := args[2]
	if not ResourceLoader.exists(TEMPLATE):
		fail("所选项目中找不到 GodotLevelEditor 的空白关卡模板。")
		return
	if not FileAccess.file_exists(job.path_join("scene.glb")):
		fail("缺少生成的 GLB 模型。")
		return

	var asset_folder := "res://content/assets/photo_rooms/" + id
	var asset_path := asset_folder.path_join("room.scn")
	var output_path := destination.path_join(id + ".tscn")
	if FileAccess.file_exists(output_path) or DirAccess.dir_exists_absolute(ProjectSettings.globalize_path(asset_folder)):
		fail("该导入名称已经存在，请重新导入。")
		return

	var document := GLTFDocument.new()
	var state := GLTFState.new()
	if document.append_from_file(job.path_join("scene.glb"), state) != OK:
		fail("Godot 无法读取这份 GLB。")
		return
	var geometry := document.generate_scene(state) as Node3D
	if geometry == null:
		fail("GLB 中缺少可导入的三维场景。")
		return
	geometry.name = "照片场景"
	var floor_count := add_collisions(geometry, false)
	if floor_count == 0:
		geometry.free()
		fail("场景里缺少可行走的地面。")
		return
	set_owners(geometry, geometry)
	var visual := PackedScene.new()
	if visual.pack(geometry) != OK:
		geometry.free()
		fail("三维场景打包失败。")
		return
	geometry.free()
	if DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(asset_folder)) != OK:
		fail("无法在所选项目下创建素材目录。")
		return
	if ResourceSaver.save(visual, asset_path, ResourceSaver.FLAG_COMPRESS | ResourceSaver.FLAG_CHANGE_PATH) != OK:
		fail("无法保存三维素材。")
		return

	var level := (load(TEMPLATE) as PackedScene).instantiate() as Node3D
	if level == null:
		fail("空白关卡模板无法打开。")
		return
	level.scene_file_path = ""
	level.name = "Level"
	var floor := level.get_node_or_null("Whitebox/Floor")
	if floor != null:
		floor.free()
	var saved_visual := ResourceLoader.load(asset_path, "PackedScene", ResourceLoader.CACHE_MODE_IGNORE) as PackedScene
	if saved_visual == null:
		level.free()
		fail("无法重新载入导入的三维素材。")
		return
	var room := saved_visual.instantiate(PackedScene.GEN_EDIT_STATE_INSTANCE) as Node3D
	room.scene_file_path = asset_path
	level.add_child(room)
	room.owner = level
	level.set_editable_instance(room, true)
	var manifest: Variant = JSON.parse_string(FileAccess.get_file_as_string(job.path_join("scene.json")))
	if manifest is Dictionary:
		level.set_meta("editor_display_name", str(manifest.get("title", "照片场景")))
		var spawn: Variant = manifest.get("spawn", [0, -1, 0.1])
		var marker := level.get_node_or_null("PlayerSpawn") as Node3D
		if marker != null and spawn is Array and spawn.size() == 3:
			marker.position = Vector3(float(spawn[0]), float(spawn[2]), -float(spawn[1]))
	var level_scene := PackedScene.new()
	if level_scene.pack(level) != OK:
		level.free()
		fail("关卡打包失败。")
		return
	level.free()
	if DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(destination)) != OK or ResourceSaver.save(level_scene, output_path) != OK:
		fail("无法写入关卡目录。")
		return
	DirAccess.copy_absolute(job.path_join("scene.glb"), ProjectSettings.globalize_path(asset_folder.path_join("source.glb")))
	DirAccess.copy_absolute(job.path_join("scene.json"), ProjectSettings.globalize_path(asset_folder.path_join("scene.json")))
	print("ROOM_EVENT " + JSON.stringify({"event":"imported", "path":ProjectSettings.globalize_path(output_path)}))
	quit()


func add_collisions(node: Node, solid: bool, floor := false) -> int:
	var label := str(node.name)
	if label.begins_with("01"):
		solid = true
		floor = true
	elif label.begins_with("02") or label.begins_with("03") or label.begins_with("04") or label.begins_with("08 家具") or label.begins_with("09 家具"):
		solid = true
	var count := 0
	for child in node.get_children():
		count += add_collisions(child, solid, floor)
	if solid and node is MeshInstance3D and node.mesh != null:
		node.create_trimesh_collision()
		if floor:
			count += 1
	return count


func set_owners(node: Node, root: Node) -> void:
	for child in node.get_children():
		child.owner = root
		set_owners(child, root)


func fail(message: String) -> void:
	print("ROOM_EVENT " + JSON.stringify({"event":"error", "message":message}))
	quit(1)
