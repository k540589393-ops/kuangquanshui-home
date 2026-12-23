"""Render the real suite on synthetic data, without a listener or scheduled decisions."""
import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

from facility_home import setup

PROBE = """extends SceneTree

func _initialize():
    call_deferred("run")

func shot(name):
    for i in 10: await process_frame
    await RenderingServer.frame_post_draw
    root.get_texture().get_image().save_png("res://" + name + ".png")
    print("VIEW ",name)

func run():
    var m = load("res://scenes/Main.tscn").instantiate()
    root.add_child(m)
    current_scene = m
    m.autonomy.is_paused = false
    m.data_bridge.studio_drives_actions = true
    m.autonomy.set_process(false)
    assert(not m.http_bridge._server.is_listening() and not m.data_bridge._scheduled)
    for i in 15: await process_frame
    var house = m._house
    var before = m.character.global_position
    assert(house.active and house.neighbors.layouts.size()==9 and house.shell.entry != null)
    var source = JSON.stringify(house.neighbors.layouts)
    m._focus_zone(1)
    if "--explore" in OS.get_cmdline_user_args():
        m.desktop_mode.mode_changed.connect(func(_mode,_label):
            DisplayServer.window_set_flag(DisplayServer.WINDOW_FLAG_BORDERLESS,false))
        DisplayServer.window_set_flag(DisplayServer.WINDOW_FLAG_BORDERLESS,false)
        root.title="矿泉水的家 · 独立美术预览   G 玄关   F 跟随   V 全屋   M 信箱"
        if "--smoke" in OS.get_cmdline_user_args():
            m._view_entry()
            assert(m._zone_anchor=="@entry")
            print("EXPLORE_OK")
            quit()
        return
    var clock = m.home_clock
    var actual = Time.get_datetime_dict_from_system(false)
    assert(clock.time_text=="%02d:%02d" % [actual.hour,actual.minute] or clock.minute==(actual.hour*60+actual.minute+1439)%1440)
    m._next_clock_poll = Time.get_ticks_msec() + 60000
    var old_look = m.appearance.snapshot()
    var sample = {"month":12,"day":31,"weekday":4,"hour":23,"minute":59}
    m._refresh_clock(sample)
    assert(clock.period=="night" and clock.date=="12月31日  周四" and house.shell._night)
    sample = {"month":1,"day":1,"weekday":5,"hour":0,"minute":0}
    m._refresh_clock(sample)
    assert(clock.time_text=="00:00" and clock.date=="01月01日  周五" and house.shell._night)
    assert(not clock.read_local(sample))
    for t in [[359,"night"],[360,"morning"],[599,"morning"],[600,"sunny"],[959,"sunny"],[960,"golden"],[1199,"golden"],[1200,"night"]]:
        sample.hour = int(t[0]/60)
        sample.minute = t[0]%60
        m._refresh_clock(sample)
        assert(clock.period==t[1] and house.shell._night==(t[1]=="night"))
        if t[0] in [360,1200]:
            assert(is_equal_approx(m._night_weight,0.5) and m._night_backdrop==m._night_weight)
            assert(house.shell._night_weight==m._night_weight)
    sample.hour=12
    m._refresh_clock(sample)
    assert(m._night_weight==0.0 and m._uses_local_light() and clock.synced)
    assert(not house.shell._night and m.appearance.snapshot()==old_look)
    var moon = old_look.duplicate(true)
    moon.light="moon"
    m.appearance_view.show_in(m,moon)
    var moon_energy = m._room_lamp.light_energy
    sample.hour=16
    m._refresh_clock(sample)
    m._sync_desktop_toolbar()
    assert(not clock.synced and house.shell._night and m._room_lamp.light_energy==moon_energy)
    m.appearance_view.show_in(m,old_look)
    sample.hour=12
    m._refresh_clock(sample)
    m._sync_desktop_toolbar()
    assert(clock.synced and not house.shell._night and m.appearance.snapshot()==old_look)
    print("TIME_OK")
    await shot("day")
    m._sync_desktop_toolbar()
    m.play_dock.choose(6)
    var strip = m.cottage_views
    assert(strip.visible)
    assert(strip.activate(strip.get_global_transform()*Vector2(280,22)))
    await shot("night")
    assert(house.shell._night and not clock.synced)
    sample.hour=14
    m._refresh_clock(sample)
    assert(house.shell._night and clock.time_text=="14:00")
    assert(strip.activate(strip.get_global_transform()*Vector2(116,22)))
    assert(m._zone_anchor=="@entry")
    await shot("hallnight")
    assert(strip.activate(strip.get_global_transform()*Vector2(280,22)))
    await shot("hall")
    assert(house.shell.entry.is_visible_in_tree())
    var point = m._camera.unproject_position(house.shell.entry.global_position)
    assert(not m._open_entry_at(Vector2.ZERO))
    assert(m._open_entry_at(point) and m.foyer_panel.visible)
    m._sync_desktop_toolbar()
    assert(not strip.visible and not m.desktop_toolbar.visible and not clock.visible)
    m.foyer_panel.dismiss()
    m._sync_desktop_toolbar()
    assert(strip.visible)
    # Both entry paths must reach the same panel without entering the room.
    assert(m._wallpaper_active)
    var packed = point * 10000.0/root.get_visible_rect().size
    m._wallpaper_click((roundi(packed.x)<<16) | roundi(packed.y))
    assert(m.foyer_panel.visible and m.foyer_panel.capture_blocked)
    m.foyer_panel.dismiss()
    m._set_public_view(true)
    m._sync_desktop_toolbar()
    assert(not strip.visible and not clock.visible and not m._open_entry_at(point))
    m._set_public_view(false)
    m._focus_zone(0)
    await shot("overview")
    m._refresh_neighbors(true)
    m._view_entry()
    assert(house.shell.entry.is_visible_in_tree() and not house.shell._night)
    m._sync_desktop_toolbar()
    assert(clock.visible and not clock.synced and not strip.get_global_rect().intersects(clock.get_global_rect()))
    var chip = clock.get_global_transform()*Vector2(270,26)*10000.0/root.get_visible_rect().size
    m._wallpaper_click((roundi(chip.x)<<16)|roundi(chip.y))
    assert(clock.synced and m._uses_local_light() and m.appearance.snapshot()==old_look)
    assert(not m._house.shell._night or clock.period=="night")
    print("SYNC_OK")
    assert(m.character.global_position==before and JSON.stringify(house.neighbors.layouts)==source)
    assert(not m.http_bridge._server.is_listening() and not m.data_bridge._scheduled)
    m._focus_zone(1)
    var home = m._camera_pivot.position
    var yaw = m._orbit_yaw
    var zoom = m._cam_distance
    assert(m._wallpaper_active and m.camera_follow_character)
    m._sync_desktop_toolbar()
    assert(strip.visible and strip.get_global_rect().end.x < m.life_sidebar.position.x)
    var pitch = m._orbit_pitch
    for col in [4,5]:
        var click = strip.get_global_transform()*Vector2(col*strip.CELL+40,22)
        var normalized = click * 10000.0/root.get_visible_rect().size
        m._wallpaper_click((roundi(normalized.x)<<16) | roundi(normalized.y))
        assert(is_equal_approx(m._orbit_yaw, yaw+30.0 if col==4 else yaw))
    m._wallpaper_drag((100 << 16) | 80, true)
    assert(m._orbit_yaw < yaw and m._orbit_pitch < pitch and m.camera_follow_character)
    assert(m._camera_pivot.position == home and m._cam_distance == zoom)
    m._wallpaper_drag(((-100 & 65535) << 16) | (-80 & 65535), true)
    assert(is_equal_approx(m._orbit_yaw,yaw) and is_equal_approx(m._orbit_pitch,pitch))
    m._wallpaper_drag((120 << 16) | (-80 & 65535))
    assert(m._zone_anchor == "@pan" and not m.camera_follow_character)
    var offset = (m._camera_pivot.position-home).rotated(Vector3.UP, -deg_to_rad(yaw))
    assert(offset.x < 0 and offset.z > 0 and is_zero_approx(offset.y))
    m._wallpaper_drag(((-120 & 65535) << 16) | 80)
    assert(m._camera_pivot.position.is_equal_approx(home))
    assert(m._cam_distance == zoom and m._orbit_yaw == yaw)
    m._set_public_view(true)
    m._wallpaper_drag(110 << 16)
    m._wallpaper_drag(110 << 16,true)
    assert(is_equal_approx(m._orbit_yaw,yaw))
    assert(m._camera_pivot.position.is_equal_approx(home))
    m._set_public_view(false)
    for mode in [1,2]:
        # Exercise Godot's input path without switching a real desktop window.
        m._on_desktop_mode_changed(mode, "")
        var button = InputEventMouseButton.new()
        button.button_index = MOUSE_BUTTON_MIDDLE
        button.pressed = true
        button.position = Vector2(600,400)
        var drag = InputEventMouseMotion.new()
        drag.button_mask = MOUSE_BUTTON_MASK_MIDDLE
        drag.relative = Vector2(9,3)
        drag.position = button.position + drag.relative
        var pos = m._camera_pivot.position
        root.push_input(button, true)
        root.push_input(drag, true)
        assert(m._camera_pivot.position != pos and is_equal_approx(m._orbit_yaw,yaw))
        button.pressed = false
        root.push_input(button, true)
        pos = m._camera_pivot.position
        root.push_input(drag, true)
        assert(m._camera_pivot.position == pos and not m._is_panning)
        for code in [MOUSE_BUTTON_RIGHT,MOUSE_BUTTON_MIDDLE]:
            button.button_index = code
            button.shift_pressed = code == MOUSE_BUTTON_MIDDLE
            button.pressed = true
            drag.button_mask = MOUSE_BUTTON_MASK_RIGHT if code == MOUSE_BUTTON_RIGHT else MOUSE_BUTTON_MASK_MIDDLE
            var angle = m._orbit_yaw
            root.push_input(button,true)
            root.push_input(drag,true)
            assert(m._orbit_yaw < angle and m._camera_pivot.position == pos)
            angle = m._orbit_yaw
            button.pressed = false
            root.push_input(button,true)
            root.push_input(drag,true)
            assert(m._orbit_yaw == angle and m._orbit_button == MOUSE_BUTTON_NONE)
        yaw = m._orbit_yaw
        m._wallpaper_drag(80,true)
        assert(m._orbit_yaw == yaw)
        m._wallpaper_drag(80)
        assert(m._camera_pivot.position == pos)
    assert(m.character.global_position == before and JSON.stringify(house.neighbors.layouts)==source)
    assert(not m.http_bridge._server.is_listening() and not m.data_bridge._scheduled)
    print("ORBIT_OK")
    print("DRAG_OK")
    print("COTTAGE_OK")
    quit()
"""


def prepare(root):
    _, env, *_ = setup(root, "", "")
    for name, old, new in (
        ("scripts/main.gd", "http_bridge.start_server()", "pass # preview"),
        ("scripts/integrations/child_process.gd", "OS.create_process(program, args, false)", "-1"),
        ("scripts/ui/work_showcase.gd", "if _attempts < 2 and", "if false and"),
    ):
        path = root / name
        assert old in path.read_text()
        path.write_text(path.read_text().replace(old, new))
    (root / "view.gd").write_text(PROBE)
    return env


def run(root, output, explore):
    env = prepare(root)
    args = ["godot", "--resolution", "1280x800", "--script", "res://view.gd"]
    if explore:
        subprocess.run(args + ["--", "--explore"], cwd=root, env=env, check=True)
        return
    proc = subprocess.run(args + ["--position", "-3000,-3000"], cwd=root, env=env,
                          capture_output=True, text=True, timeout=50)
    logs = proc.stdout + proc.stderr
    print(logs)
    assert not proc.returncode and "COTTAGE_OK" in logs and "ERROR:" not in logs
    if output:
        output.mkdir(parents=True, exist_ok=True)
        for name in ("day", "night", "hall", "hallnight", "overview"):
            shutil.copyfile(root / (name + ".png"), output / (name + ".png"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--explore", action="store_true")
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder).resolve(), opts.output, opts.explore)
