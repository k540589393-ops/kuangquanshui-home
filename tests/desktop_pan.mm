// Standalone AppKit input test. No desktop monitor or simulated OS events.
#include "../native/src/mac_wallpaper_bridge.mm"
#include <cassert>
#include <cstdio>

int main() {
    gesture.update(NSEventTypeOtherMouseDragged, 30, 40);
    assert(gesture.poll() == 0);
    gesture.update(NSEventTypeOtherMouseDown, 2000, 2500);
    gesture.update(NSEventTypeOtherMouseDragged, 2300, 2400);
    gesture.update(NSEventTypeOtherMouseDragged, 2800, 2000);
    assert(poll_desktop_input(&gesture) == ((800LL << 16) | uint16_t(-500)));
    assert(gesture.poll() == 0);
    gesture.update(NSEventTypeOtherMouseUp, 2200, 2600);
    assert(gesture.poll() == ((int64_t(uint16_t(-600)) << 16) | 600));
    gesture.update(NSEventTypeOtherMouseDragged, 0, 0);
    assert(gesture.poll() == 0);
    gesture.update(NSEventTypeOtherMouseDown, 100, 100);
    gesture.update(NSEventTypeOtherMouseDragged, 10, 10);
    gesture.reset();
    assert(gesture.poll() == 0);
    assert(poll_desktop_input(&g_pending_desktop_click) == -1);
    assert(poll_desktop_input(&g_pending_desktop_scroll) == 0);
    orbit.update(NSEventTypeRightMouseDown, 100, 100);
    orbit.update(NSEventTypeRightMouseDragged, 104, 99);
    orbit.update(NSEventTypeRightMouseUp, 104, 99);
    assert(orbit.poll() == 0 && !orbit.active());
    orbit.update(NSEventTypeRightMouseDown, 1000, 2000);
    orbit.update(NSEventTypeRightMouseDragged, 920, 2100);
    assert(poll_desktop_input(&orbit) == ((int64_t(uint16_t(-80)) << 16) | 100));
    assert(gesture.poll() == 0);
    orbit.update(NSEventTypeRightMouseUp, 940, 2120);
    assert(orbit.poll() == ((20LL << 16) | 20) && !orbit.active());
    orbit.update(NSEventTypeOtherMouseDown, 500, 600);
    orbit.update(NSEventTypeOtherMouseDragged, 600, 700);
    assert(orbit.poll() == ((100LL << 16) | 100));
    cancel_desktop_drags();
    assert(!orbit.active() && !gesture.active() && orbit.poll() == 0);
    assert(g_pending_desktop_click.load() == -1);
    CGRect visible = CGRectMake(-1600,-880,1600,800);
    assert(packed_edge(CGRectMake(-1200,-480,800,300),visible)==((2500LL<<32)|(7500LL<<16)|5000));
    assert(packed_edge(CGRectMake(-1800,-480,600,400),visible)==((2500LL<<16)|5000));
    assert(packed_edge(visible,visible)==0);
    assert(packed_edge(CGRectMake(200,300,800,500),visible)==0);
    assert(poll_desktop_input(&edge_source)==0);
    puts("NATIVE_OK");
}
