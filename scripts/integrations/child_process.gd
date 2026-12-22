extends RefCounted

## Launch once on the main thread. Only the Godot parent can reap its children.
static func launch(tree: SceneTree, program: String, args: PackedStringArray) -> int:
	var pid := OS.create_process(program, args, false)
	if pid > 0:
		_reap(tree, pid)
	return pid


static func _reap(tree: SceneTree, pid: int) -> void:
	# On macOS this nonblocking check also collects the child's exit status.
	# Watch only our PID, even during a pause, independently of life scheduling.
	while OS.is_process_running(pid):
		await tree.create_timer(1.0, true, false, true).timeout
