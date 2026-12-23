"""Repeatable, offline nine-room render benchmark. No live layout, listener or brain."""
import argparse
import subprocess
import tempfile
from pathlib import Path

from facility_home import setup


PROBE = """extends SceneTree

func _initialize():
    call_deferred("run")

func snapshot() -> Dictionary:
    return {
        "nodes": get_node_count(),
        "orphans": int(Performance.get_monitor(Performance.OBJECT_ORPHAN_NODE_COUNT)),
        "resources": int(Performance.get_monitor(Performance.OBJECT_RESOURCE_COUNT)),
        "video_kib": int(RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED)/1024),
        "heap_kib": int(OS.get_static_memory_usage()/1024),
        "calls": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME),
        "primitives": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME)
    }

func run():
    var soak := "--headless-soak" in OS.get_cmdline_user_args()
    if soak:
        assert(DisplayServer.get_name() == "headless")
        Engine.max_fps = 10
    var main = load("res://scenes/Main.tscn").instantiate()
    var started := Time.get_ticks_usec()
    root.add_child(main)
    current_scene = main
    var build := Time.get_ticks_usec()-started
    assert(not main.data_bridge._scheduled and not main.http_bridge._server.is_listening())
    main.autonomy.is_paused = false
    main.data_bridge.studio_drives_actions = true
    assert(main._house.active and main._house.neighbors.layouts.size()==9)
    main.camera_follow_character = false
    main._camera_pivot.position = main._house.center()
    main._cam_distance = 34.0
    main._update_camera_transform()
    for i in 50:
        await process_frame
    var wall := Time.get_ticks_usec()
    for i in 50:
        main.objects.sync_wall(0.0)
    var wall_us := (Time.get_ticks_usec()-wall)/50.0
    var health: Dictionary = main.http_bridge._route("GET", "/health", {})
    assert(health.room_pid == OS.get_process_id() and health.nodes == get_node_count())
    assert(health.size() == 10 and not health.has("room_layout"))
    var report := {"build_us":build, "wall_us":wall_us, "start":snapshot()}
    if "--shot" in OS.get_cmdline_user_args():
        await RenderingServer.frame_post_draw
        root.get_texture().get_image().save_png("res://probe.png")
    var args := OS.get_cmdline_user_args()
    var start := Time.get_ticks_msec()
    var last := Time.get_ticks_usec()
    var ticks: Array[int] = []
    var orbit: float = main._orbit_yaw
    var peak := snapshot()
    var refresh := []
    var steady := {}
    var last_checkpoint := 0
    var next := 3000
    while Time.get_ticks_msec()-start < int(args[0])*1000:
        var elapsed := Time.get_ticks_msec()-start
        if elapsed >= next:
            var sample := snapshot()
            if soak:
                if main.data_bridge._scheduled or main.http_bridge._server.is_listening() or sample.orphans > report.start.orphans:
                    print("Unexpected listener, brain, or orphan in soak: ", sample)
                    quit(1)
                    return
                if elapsed - last_checkpoint >= 300000:
                    last_checkpoint = elapsed
                    print("CHECKPOINT ", elapsed, " ", main._visual_style, " ", JSON.stringify(sample))
            if refresh.size() >= 2:
                var mode: String = main._visual_style
                if steady.has(mode):
                    if sample.nodes > steady[mode].nodes + 2 or sample.resources > steady[mode].resources + 2:
                        print("Unstable counts in ", mode, " after ", refresh.size(), " switches: ", steady[mode], sample)
                        quit(1)
                        return
                else:
                    steady[mode] = sample
            for key in peak:
                peak[key] = maxi(peak[key], sample[key])
            var before := Time.get_ticks_usec()
            if "--styles" in args:
                main.set_visual_style("classic" if refresh.size()%2==0 else "upgraded")
            else:
                main._refresh_neighbors(true)
            refresh.append(Time.get_ticks_usec()-before)
            assert(main._house.active and main._house.neighbors.layouts.size()==9)
            next += 10000
        main._orbit_yaw = orbit + sin(elapsed*0.0008)*0.68
        main._cam_distance = 26.0 + cos(elapsed*0.001)*8.0
        main._update_camera_transform()
        await process_frame
        var now := Time.get_ticks_usec()
        ticks.append(now-last)
        last = now
    for i in 20:
        await process_frame
    assert(not refresh.is_empty())
    report.end = snapshot()
    report.sample_peak = peak
    ticks.sort()
    refresh.sort()
    report.frames = ticks.size()
    report.median_us = ticks[ticks.size()/2]
    report.p95_us = ticks[int(ticks.size()*0.95)]
    report.max_us = ticks.back()
    report.refreshes = refresh.size()
    report.refresh_median_us = (refresh[refresh.size()/2]+refresh[(refresh.size()-1)/2])*0.5
    report.elapsed_ms = Time.get_ticks_msec()-start
    print("REPORT ", JSON.stringify(report))
    if not soak:
        assert(report.start.calls > 0 and report.start.primitives > 0)
    assert(report.end.orphans <= report.start.orphans and not main.data_bridge._scheduled)
    assert(report.end.nodes <= report.start.nodes + 20)
    print("SOAK_OK" if soak else "PERF_OK")
    quit()
"""


def check(root, seconds, shot, styles, soak=False):
    _, env, *_ = setup(root, "", "")
    for path, old, new in (
        ("scripts/main.gd", "http_bridge.start_server()", "pass # offline"),
        ("scripts/ui/work_showcase.gd", "if _attempts < 2 and", "if false and"),
    ):
        p = root / path
        assert old in p.read_text()
        p.write_text(p.read_text().replace(old, new))
    (root / "probe.gd").write_text(PROBE)
    cmd = ["godot", "--resolution", "1280x800", "--position", "-3000,-3000",
           "--script", "res://probe.gd", "--", str(seconds)]
    if soak:
        cmd = ["godot", "--headless", "--script", "res://probe.gd", "--", str(seconds), "--headless-soak"]
    if styles:
        cmd.append("--styles")
    if shot:
        cmd.append("--shot")
    try:
        proc = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, timeout=seconds + 35)
    except subprocess.TimeoutExpired as exc:
        print(exc.stdout, exc.stderr)
        raise
    output = proc.stdout + proc.stderr
    print(output, flush=True)
    expected = "SOAK_OK" if soak else "PERF_OK"
    assert not proc.returncode and expected in output and "ERROR:" not in output
    if shot:
        Path(shot).write_bytes((root / "probe.png").read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=15)
    parser.add_argument("--shot")
    parser.add_argument("--styles", action="store_true")
    parser.add_argument("--headless-soak", action="store_true",
                        help="Low-rate offline lifecycle check, excludes renderer performance")
    args = parser.parse_args()
    if args.headless_soak and args.shot:
        parser.error("--shot requires rendering")
    if args.seconds < 5:
        parser.error("--seconds must be at least 5")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), args.seconds, args.shot, args.styles, args.headless_soak)
