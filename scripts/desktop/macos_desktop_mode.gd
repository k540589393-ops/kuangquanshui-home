class_name MacOSDesktopMode
extends Node

## Manages true macOS Desktop Wallpaper pinning via native MacWallpaperBridge GDExtension:
##   0: WALLPAPER_PINNED    — Full-screen at kCGDesktopWindowLevel (behind all windows & icons, click-through)
##   1: DESKTOP_INTERACTIVE — Full-screen borderless brought forward so you can click furniture / timeline
##   2: WINDOWED            — Normal resizable macOS window

signal mode_changed(mode_index: int, mode_label: String)

enum Mode {
	WALLPAPER_PINNED = 0,
	DESKTOP_INTERACTIVE = 1,
	WINDOWED = 2,
}

var current_mode: int = Mode.WALLPAPER_PINNED


func _get_ns_window_handle() -> int:
	return DisplayServer.window_get_native_handle(DisplayServer.WINDOW_HANDLE, 0)


func _has_native_bridge() -> bool:
	return ClassDB.class_exists(&"MacWallpaperBridge")


func cycle_mode() -> void:
	set_mode((current_mode + 1) % 3)


func set_mode(mode: int) -> void:
	current_mode = mode
	var handle := _get_ns_window_handle()
	var win := get_window()

	# Keep opaque sky canvas for crisp visuals & minimal WindowServer GPU cost
	get_viewport().transparent_bg = false
	win.transparent = false
	win.transparent_bg = false

	match mode:
		Mode.WALLPAPER_PINNED:
			Engine.max_fps = 30
			OS.low_processor_usage_mode = true
			if _has_native_bridge() and handle != 0:
				ClassDB.class_call_static(&"MacWallpaperBridge", &"pin_to_desktop", handle, false)
			else:
				DisplayServer.window_set_flag(DisplayServer.WINDOW_FLAG_BORDERLESS, true)
			mode_changed.emit(mode, "沉回桌面壁纸")

		Mode.DESKTOP_INTERACTIVE:
			Engine.max_fps = 60
			OS.low_processor_usage_mode = false
			if _has_native_bridge() and handle != 0:
				ClassDB.class_call_static(&"MacWallpaperBridge", &"pin_to_desktop", handle, true)
			else:
				DisplayServer.window_set_flag(DisplayServer.WINDOW_FLAG_BORDERLESS, true)
			mode_changed.emit(mode, "沉回桌面壁纸")

		Mode.WINDOWED:
			Engine.max_fps = 60
			OS.low_processor_usage_mode = false
			if _has_native_bridge() and handle != 0:
				ClassDB.class_call_static(&"MacWallpaperBridge", &"unpin_to_window", handle)
			else:
				DisplayServer.window_set_flag(DisplayServer.WINDOW_FLAG_BORDERLESS, false)
			mode_changed.emit(mode, "覆盖桌面壁纸")
