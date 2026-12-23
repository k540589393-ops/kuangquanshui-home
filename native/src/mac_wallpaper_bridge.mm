#import <Cocoa/Cocoa.h>
#import <CoreGraphics/CoreGraphics.h>
#include <atomic>
#include <mutex>
#include <math.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include "gdextension_interface.h"

static GDExtensionInterfaceGetProcAddress g_get_proc = nullptr;
static GDExtensionClassLibraryPtr g_library = nullptr;

static GDExtensionInterfaceStringNameNewWithLatin1Chars fn_sn_new = nullptr;
static GDExtensionPtrDestructor fn_sn_destroy = nullptr;
static GDExtensionInterfaceClassdbRegisterExtensionClass2 fn_register_class2 = nullptr;
static GDExtensionInterfaceClassdbRegisterExtensionClassMethod fn_register_method = nullptr;
static GDExtensionInterfaceGetVariantToTypeConstructor fn_get_var_to_type = nullptr;
static GDExtensionInterfaceGetVariantFromTypeConstructor fn_get_var_from_type = nullptr;
static GDExtensionTypeFromVariantConstructorFunc fn_var_to_int = nullptr;
static GDExtensionTypeFromVariantConstructorFunc fn_var_to_bool = nullptr;
static GDExtensionVariantFromTypeConstructorFunc fn_int_to_var = nullptr;

static __weak NSWindow *g_pinned_window = nil;
static id g_desktop_click_monitor = nil;
static std::atomic<bool> g_is_wallpaper_pinned(false);
static std::atomic<int64_t> g_pending_desktop_click(-1);
static std::atomic<int64_t> g_pending_desktop_scroll(0); // 1024 units per wheel notch

typedef struct {
    uint64_t opaque;
} RawStringName;

static void make_sn(RawStringName *out, const char *cstr) {
    out->opaque = 0;
    fn_sn_new(out, cstr, 0);
}

static void free_sn(RawStringName *sn) {
    if (fn_sn_destroy) {
        fn_sn_destroy(sn);
    }
}

static bool is_point_covered_by_app_window(CGFloat cgX, CGFloat cgY) {
    CFArrayRef winList = CGWindowListCopyWindowInfo(
        kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements,
        kCGNullWindowID
    );
    if (!winList) return false;
    pid_t selfPid = getpid();
    bool covered = false;
    CFIndex count = CFArrayGetCount(winList);
    for (CFIndex i = 0; i < count; i++) {
        CFDictionaryRef dict = (CFDictionaryRef)CFArrayGetValueAtIndex(winList, i);
        if (!dict) continue;
        int ownerPid = 0;
        CFNumberRef pidRef = (CFNumberRef)CFDictionaryGetValue(dict, kCGWindowOwnerPID);
        if (pidRef) CFNumberGetValue(pidRef, kCFNumberIntType, &ownerPid);
        if (ownerPid == selfPid) continue;

        int layer = 0;
        CFNumberRef layerRef = (CFNumberRef)CFDictionaryGetValue(dict, kCGWindowLayer);
        if (layerRef) CFNumberGetValue(layerRef, kCFNumberIntType, &layer);
        // Normal app windows sit at layer 0 (floating/modal panels < 10).
        // macOS Dock owns a full-screen invisible backing window at layer 20 — must ignore >= 10!
        if (layer < 0 || layer >= 10) continue;

        CFStringRef ownerRef = (CFStringRef)CFDictionaryGetValue(dict, kCGWindowOwnerName);
        if (ownerRef) {
            NSString *ownerName = (__bridge NSString *)ownerRef;
            if ([ownerName isEqualToString:@"Dock"] ||
                [ownerName isEqualToString:@"Window Server"] ||
                [ownerName isEqualToString:@"Control Center"] ||
                [ownerName isEqualToString:@"Wallpaper"]) {
                continue;
            }
        }

        double alpha = 1.0;
        CFNumberRef alphaRef = (CFNumberRef)CFDictionaryGetValue(dict, kCGWindowAlpha);
        if (alphaRef) CFNumberGetValue(alphaRef, kCFNumberDoubleType, &alpha);
        if (alpha <= 0.05) continue;

        CFDictionaryRef boundsDict = (CFDictionaryRef)CFDictionaryGetValue(dict, kCGWindowBounds);
        if (!boundsDict) continue;
        CGRect rect = CGRectZero;
        if (!CGRectMakeWithDictionaryRepresentation(boundsDict, &rect)) continue;
        if (rect.size.width < 2.0 || rect.size.height < 2.0) continue;

        if (CGRectContainsPoint(rect, CGPointMake(cgX, cgY))) {
            covered = true;
            break;
        }
    }
    CFRelease(winList);
    return covered;
}

// Cocoa uses button 2 for the wheel button. Accumulate between Godot
// frames in ten-thousandths of the screen, independent of Retina scaling.
struct DesktopDrag {
    std::mutex mutex;
    bool held = false, moved = false;
    int startX = 0, startY = 0, x = 0, y = 0;

    bool active() {
        std::lock_guard<std::mutex> lock(mutex);
        return held;
    }

    void reset() {
        std::lock_guard<std::mutex> lock(mutex);
        held = false;
        x = startX;
        y = startY;
    }

    void update(NSEventType type, int nx, int ny) {
        std::lock_guard<std::mutex> lock(mutex);
        if (type == NSEventTypeOtherMouseDown || type == NSEventTypeRightMouseDown) {
            held = true;
            moved = false;
            startX = x = nx;
            startY = y = ny;
        } else if (held) {
            const bool right = type == NSEventTypeRightMouseDragged || type == NSEventTypeRightMouseUp;
            if (type == NSEventTypeOtherMouseUp || type == NSEventTypeRightMouseUp) held = false;
            // Leave ordinary secondary clicks and small hand tremors alone.
            if (right && !moved && (type == NSEventTypeRightMouseUp || hypot(nx-startX,ny-startY) < 24)) return;
            moved = true;
            x = nx;
            y = ny;
        }
    }

    int64_t poll() {
        std::lock_guard<std::mutex> lock(mutex);
        const int64_t packed = (int64_t(uint16_t(x - startX)) << 16) | uint16_t(y - startY);
        startX = x;
        startY = y;
        return packed;
    }
};
static DesktopDrag gesture, orbit;
static void cancel_desktop_drags() {
    gesture.reset();
    orbit.reset();
}

static void ensure_desktop_click_monitor(void) {
    if (g_desktop_click_monitor != nil) return;
    const NSEventMask mask = NSEventMaskLeftMouseDown | NSEventMaskScrollWheel |
        NSEventMaskOtherMouseDown | NSEventMaskOtherMouseDragged | NSEventMaskOtherMouseUp |
        NSEventMaskRightMouseDown | NSEventMaskRightMouseDragged | NSEventMaskRightMouseUp;
    g_desktop_click_monitor = [NSEvent addGlobalMonitorForEventsMatchingMask:mask
        handler:^(NSEvent * _Nonnull event) {
            if (!g_is_wallpaper_pinned.load()) return;
            const bool wheel = event.type == NSEventTypeScrollWheel;
            const bool right = event.type == NSEventTypeRightMouseDown ||
                event.type == NSEventTypeRightMouseDragged || event.type == NSEventTypeRightMouseUp;
            const bool middle = !right && !wheel && event.type != NSEventTypeLeftMouseDown;
            if (middle && event.buttonNumber != 2) return;
            const bool shift = (event.modifierFlags & NSEventModifierFlagShift) != 0;
            const bool down = event.type == NSEventTypeOtherMouseDown || event.type == NSEventTypeRightMouseDown;
            // Lock the gesture to its initiating button until release. Shift + wheel
            // button works even when Finder handles right drags as context menus.
            static NSInteger button = -1;
            static DesktopDrag *drag = nullptr;
            if (middle || right) {
                if (down) {
                    cancel_desktop_drags();
                    button = event.buttonNumber;
                    drag = (right || shift) ? &orbit : &gesture;
                } else if (button != event.buttonNumber || !drag || !drag->active()) return;
            }
            if ((!middle && shift) || (event.modifierFlags & (NSEventModifierFlagCommand |
                        NSEventModifierFlagControl | NSEventModifierFlagOption))) {
                if (middle || right) cancel_desktop_drags();
                return;
            }
            NSWindow *win = g_pinned_window;
            NSScreen *screen = (win && win.screen) ? win.screen : [NSScreen mainScreen];
            if (!win || !screen) { cancel_desktop_drags(); return; }
            NSRect frame = screen.frame;
            if (frame.size.width <= 1.0 || frame.size.height <= 1.0) return;

            NSPoint loc = [NSEvent mouseLocation];
            if (!NSPointInRect(loc, screen.visibleFrame)) { cancel_desktop_drags(); return; }
            if (wheel && (event.momentumPhase != NSEventPhaseNone ||
                          fabs(event.scrollingDeltaY) <= fabs(event.scrollingDeltaX))) return;

            NSScreen *primary = [[NSScreen screens] firstObject];
            CGFloat primaryH = primary ? primary.frame.size.height : frame.size.height;
            CGFloat cgX = loc.x;
            CGFloat cgY = primaryH - loc.y;
            if (is_point_covered_by_app_window(cgX, cgY)) { cancel_desktop_drags(); return; }

            if (wheel) {
                double steps = event.scrollingDeltaY / (event.hasPreciseScrollingDeltas ? 48.0 : 1.0);
                g_pending_desktop_scroll.fetch_add(llround(steps * 1024.0));
                return;
            }

            double relX = (loc.x - frame.origin.x) / frame.size.width;
            double relY = ((frame.origin.y + frame.size.height) - loc.y) / frame.size.height;
            if (relX < 0.0) relX = 0.0;
            if (relX > 1.0) relX = 1.0;
            if (relY < 0.0) relY = 0.0;
            if (relY > 1.0) relY = 1.0;
            int64_t nx = (int64_t)llround(relX * 10000.0);
            int64_t ny = (int64_t)llround(relY * 10000.0);
            if (middle || right) drag->update(event.type, int(nx), int(ny));
            else g_pending_desktop_click.store((nx << 16) | ny);
        }];
}

// Return just a top edge in ten-thousandths of the pinned screen's
// visible area. No identifiers, titles, pixels or mouse events cross the bridge.
static char edge_source;
static int64_t packed_edge(CGRect r, CGRect visible) {
    if (CGRectIsEmpty(visible) || CGRectIsEmpty(r) || r.size.height < 90 ||
        CGRectGetMinY(r) <= CGRectGetMinY(visible) || CGRectGetMinY(r) >= CGRectGetMaxY(visible)) return 0;
    CGRect clipped = CGRectIntersection(r,visible);
    if (CGRectIsEmpty(clipped) || clipped.size.width < 180) return 0;
    auto unit = [](double x) { return int64_t(llround(x * 10000)); };
    int64_t left = unit((CGRectGetMinX(clipped)-visible.origin.x)/visible.size.width);
    int64_t right = unit((CGRectGetMaxX(clipped)-visible.origin.x)/visible.size.width);
    int64_t top = unit((CGRectGetMinY(clipped)-visible.origin.y)/visible.size.height);
    return (left << 32) | (right << 16) | top;
}

static int64_t visible_edge() {
    if (![NSThread isMainThread] || !g_is_wallpaper_pinned.load()) return 0;
    if (@available(macOS 10.15, *)) {
        if (!CGPreflightScreenCaptureAccess()) return 0;
    } else return 0;
    NSScreen *screen = g_pinned_window.screen;
    if (!screen || !NSScreen.screens.count) return 0;
    CGRect visible = screen.visibleFrame;
    visible.origin.y = NSMaxY(NSScreen.screens.firstObject.frame)-CGRectGetMaxY(visible);
    pid_t front = NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier;
    if (front<=0 || front==getpid()) return 0;
    NSArray *list = CFBridgingRelease(CGWindowListCopyWindowInfo(
        kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements, kCGNullWindowID));
    for (NSDictionary *item in list) {
        if ([item[(__bridge NSString *)kCGWindowOwnerPID] intValue]!=front ||
            [item[(__bridge NSString *)kCGWindowLayer] intValue]!=0 ||
            [item[(__bridge NSString *)kCGWindowAlpha] doubleValue]<0.1) continue;
        NSDictionary *box = item[(__bridge NSString *)kCGWindowBounds];
        CGRect frame;
        if (box && CGRectMakeWithDictionaryRepresentation((__bridge CFDictionaryRef)box,&frame))
            return packed_edge(frame,visible);
    }
    return 0;
}

static int64_t poll_desktop_input(void *method) {
    if (method == &edge_source) return visible_edge();
    if (method == &orbit) return orbit.poll();
    if (method == &gesture) return gesture.poll();
    if (method == &g_pending_desktop_scroll) return g_pending_desktop_scroll.exchange(0);
    return g_pending_desktop_click.exchange(-1);
}

static void apply_pin_to_desktop(int64_t handle, bool interactive) {
    if (handle == 0) return;
    dispatch_async(dispatch_get_main_queue(), ^{
        cancel_desktop_drags();
        NSWindow *window = (__bridge NSWindow *)(void *)(uintptr_t)handle;
        if (!window) return;

        NSScreen *screen = window.screen ?: [NSScreen mainScreen];
        NSRect fullFrame = screen ? screen.frame : NSMakeRect(0, 0, 1440, 900);

        [window setStyleMask:NSWindowStyleMaskBorderless];
        [window setHasShadow:NO];
        [window setMovable:NO];
        [window setFrame:fullFrame display:YES];

        if (interactive) {
            g_is_wallpaper_pinned.store(false);
            g_pending_desktop_click.store(-1);
            g_pending_desktop_scroll.store(0);
            [window setLevel:NSNormalWindowLevel];
            [window setCollectionBehavior:NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorFullScreenAuxiliary];
            [window setIgnoresMouseEvents:NO];
            [NSApp setActivationPolicy:NSApplicationActivationPolicyAccessory];
            [window makeKeyAndOrderFront:nil];
            [NSApp activateIgnoringOtherApps:YES];
        } else {
            // True macOS desktop wallpaper layer: below all normal windows & desktop icons
            g_pinned_window = window;
            g_is_wallpaper_pinned.store(true);
            ensure_desktop_click_monitor();
            [window setLevel:CGWindowLevelForKey(kCGDesktopWindowLevelKey)];
            [window setCollectionBehavior:
                NSWindowCollectionBehaviorCanJoinAllSpaces |
                NSWindowCollectionBehaviorStationary |
                NSWindowCollectionBehaviorIgnoresCycle];
            [window setIgnoresMouseEvents:YES];
            [NSApp setActivationPolicy:NSApplicationActivationPolicyAccessory];
            [window orderBack:nil];
        }
    });
}

static void apply_unpin_to_window(int64_t handle) {
    if (handle == 0) return;
    dispatch_async(dispatch_get_main_queue(), ^{
        g_is_wallpaper_pinned.store(false);
        g_pending_desktop_click.store(-1);
        g_pending_desktop_scroll.store(0);
        cancel_desktop_drags();
        NSWindow *window = (__bridge NSWindow *)(void *)(uintptr_t)handle;
        if (!window) return;

        NSScreen *screen = window.screen ?: [NSScreen mainScreen];
        NSRect vis = screen ? screen.visibleFrame : NSMakeRect(0, 0, 1440, 900);
        CGFloat w = MIN(1280.0, vis.size.width * 0.85);
        CGFloat h = MIN(800.0, vis.size.height * 0.85);
        NSRect winFrame = NSMakeRect(
            vis.origin.x + (vis.size.width - w) * 0.5,
            vis.origin.y + (vis.size.height - h) * 0.5,
            w, h
        );

        [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
        [window setStyleMask:
            NSWindowStyleMaskTitled |
            NSWindowStyleMaskClosable |
            NSWindowStyleMaskMiniaturizable |
            NSWindowStyleMaskResizable];
        [window setLevel:NSNormalWindowLevel];
        [window setCollectionBehavior:NSWindowCollectionBehaviorDefault];
        [window setHasShadow:YES];
        [window setMovable:YES];
        [window setIgnoresMouseEvents:NO];
        [window setFrame:winFrame display:YES];
        [window makeKeyAndOrderFront:nil];
        [NSApp activateIgnoringOtherApps:YES];
    });
}

static void bind_pin_to_desktop_call(
    void *method_userdata,
    GDExtensionClassInstancePtr p_instance,
    const GDExtensionConstVariantPtr *p_args,
    GDExtensionInt p_argument_count,
    GDExtensionVariantPtr r_return,
    GDExtensionCallError *r_error
) {
    (void)method_userdata;
    (void)p_instance;
    (void)r_return;
    if (p_argument_count < 2) {
        if (r_error) r_error->error = GDEXTENSION_CALL_ERROR_TOO_FEW_ARGUMENTS;
        return;
    }
    int64_t handle = 0;
    uint8_t interactive = 0;
    fn_var_to_int(&handle, (GDExtensionVariantPtr)p_args[0]);
    fn_var_to_bool(&interactive, (GDExtensionVariantPtr)p_args[1]);
    apply_pin_to_desktop(handle, interactive != 0);
    if (r_error) r_error->error = GDEXTENSION_CALL_OK;
}

static void bind_pin_to_desktop_ptrcall(
    void *method_userdata,
    GDExtensionClassInstancePtr p_instance,
    const GDExtensionConstTypePtr *p_args,
    GDExtensionTypePtr r_ret
) {
    (void)method_userdata;
    (void)p_instance;
    (void)r_ret;
    int64_t handle = *(const int64_t *)p_args[0];
    uint8_t interactive = *(const uint8_t *)p_args[1];
    apply_pin_to_desktop(handle, interactive != 0);
}

static void bind_unpin_to_window_call(
    void *method_userdata,
    GDExtensionClassInstancePtr p_instance,
    const GDExtensionConstVariantPtr *p_args,
    GDExtensionInt p_argument_count,
    GDExtensionVariantPtr r_return,
    GDExtensionCallError *r_error
) {
    (void)method_userdata;
    (void)p_instance;
    (void)r_return;
    if (p_argument_count < 1) {
        if (r_error) r_error->error = GDEXTENSION_CALL_ERROR_TOO_FEW_ARGUMENTS;
        return;
    }
    int64_t handle = 0;
    fn_var_to_int(&handle, (GDExtensionVariantPtr)p_args[0]);
    apply_unpin_to_window(handle);
    if (r_error) r_error->error = GDEXTENSION_CALL_OK;
}

static void bind_unpin_to_window_ptrcall(
    void *method_userdata,
    GDExtensionClassInstancePtr p_instance,
    const GDExtensionConstTypePtr *p_args,
    GDExtensionTypePtr r_ret
) {
    (void)method_userdata;
    (void)p_instance;
    (void)r_ret;
    int64_t handle = *(const int64_t *)p_args[0];
    apply_unpin_to_window(handle);
}

static void bind_poll_desktop_input_call(
    void *method_userdata,
    GDExtensionClassInstancePtr p_instance,
    const GDExtensionConstVariantPtr *p_args,
    GDExtensionInt p_argument_count,
    GDExtensionVariantPtr r_return,
    GDExtensionCallError *r_error
) {
    (void)method_userdata;
    (void)p_instance;
    (void)p_args;
    (void)p_argument_count;
    int64_t val = poll_desktop_input(method_userdata);
    if (r_return && fn_int_to_var) {
        fn_int_to_var(r_return, &val);
    }
    if (r_error) r_error->error = GDEXTENSION_CALL_OK;
}

static void bind_poll_desktop_input_ptrcall(
    void *method_userdata,
    GDExtensionClassInstancePtr p_instance,
    const GDExtensionConstTypePtr *p_args,
    GDExtensionTypePtr r_ret
) {
    (void)method_userdata;
    (void)p_instance;
    (void)p_args;
    if (r_ret) {
        *(int64_t *)r_ret = poll_desktop_input(method_userdata);
    }
}

static void initialize_level(void *userdata, GDExtensionInitializationLevel p_level) {
    (void)userdata;
    if (p_level != GDEXTENSION_INITIALIZATION_SCENE) {
        return;
    }

    RawStringName class_name, parent_name, empty_sn;
    make_sn(&class_name, "MacWallpaperBridge");
    make_sn(&parent_name, "Object");
    make_sn(&empty_sn, "");

    GDExtensionClassCreationInfo2 info;
    memset(&info, 0, sizeof(info));
    info.is_virtual = 0;
    info.is_abstract = 1; // Static-only helper class
    info.is_exposed = 1;

    fn_register_class2(g_library, &class_name, &parent_name, &info);

    // Register static method: pin_to_desktop(window_handle: int, interactive: bool)
    {
        RawStringName mname, arg0_name, arg1_name;
        make_sn(&mname, "pin_to_desktop");
        make_sn(&arg0_name, "window_handle");
        make_sn(&arg1_name, "interactive");

        GDExtensionPropertyInfo args_info[2];
        memset(args_info, 0, sizeof(args_info));
        args_info[0].type = GDEXTENSION_VARIANT_TYPE_INT;
        args_info[0].name = &arg0_name;
        args_info[0].class_name = &empty_sn;
        args_info[0].hint_string = &empty_sn;

        args_info[1].type = GDEXTENSION_VARIANT_TYPE_BOOL;
        args_info[1].name = &arg1_name;
        args_info[1].class_name = &empty_sn;
        args_info[1].hint_string = &empty_sn;

        GDExtensionClassMethodArgumentMetadata args_meta[2] = {
            GDEXTENSION_METHOD_ARGUMENT_METADATA_INT_IS_INT64,
            GDEXTENSION_METHOD_ARGUMENT_METADATA_NONE
        };

        GDExtensionClassMethodInfo minfo;
        memset(&minfo, 0, sizeof(minfo));
        minfo.name = &mname;
        minfo.call_func = bind_pin_to_desktop_call;
        minfo.ptrcall_func = bind_pin_to_desktop_ptrcall;
        minfo.method_flags = GDEXTENSION_METHOD_FLAG_STATIC;
        minfo.has_return_value = 0;
        minfo.argument_count = 2;
        minfo.arguments_info = args_info;
        minfo.arguments_metadata = args_meta;

        fn_register_method(g_library, &class_name, &minfo);

        free_sn(&mname);
        free_sn(&arg0_name);
        free_sn(&arg1_name);
    }

    // Register static method: unpin_to_window(window_handle: int)
    {
        RawStringName mname, arg0_name;
        make_sn(&mname, "unpin_to_window");
        make_sn(&arg0_name, "window_handle");

        GDExtensionPropertyInfo args_info[1];
        memset(args_info, 0, sizeof(args_info));
        args_info[0].type = GDEXTENSION_VARIANT_TYPE_INT;
        args_info[0].name = &arg0_name;
        args_info[0].class_name = &empty_sn;
        args_info[0].hint_string = &empty_sn;

        GDExtensionClassMethodArgumentMetadata args_meta[1] = {
            GDEXTENSION_METHOD_ARGUMENT_METADATA_INT_IS_INT64
        };

        GDExtensionClassMethodInfo minfo;
        memset(&minfo, 0, sizeof(minfo));
        minfo.name = &mname;
        minfo.call_func = bind_unpin_to_window_call;
        minfo.ptrcall_func = bind_unpin_to_window_ptrcall;
        minfo.method_flags = GDEXTENSION_METHOD_FLAG_STATIC;
        minfo.has_return_value = 0;
        minfo.argument_count = 1;
        minfo.arguments_info = args_info;
        minfo.arguments_metadata = args_meta;

        fn_register_method(g_library, &class_name, &minfo);

        free_sn(&mname);
        free_sn(&arg0_name);
    }

    struct PollMethod { const char *name; void *source; };
    const PollMethod polls[] = {
        {"poll_desktop_click", &g_pending_desktop_click},
        {"poll_desktop_scroll", &g_pending_desktop_scroll},
        {"poll_desktop_drag", &gesture},
        {"poll_desktop_orbit", &orbit},
        {"desktop_window_edge", &edge_source},
    };
    for (const auto &input : polls) {
        RawStringName mname, ret_name;
        make_sn(&mname, input.name);
        make_sn(&ret_name, "");

        GDExtensionPropertyInfo ret_info;
        memset(&ret_info, 0, sizeof(ret_info));
        ret_info.type = GDEXTENSION_VARIANT_TYPE_INT;
        ret_info.name = &ret_name;
        ret_info.class_name = &empty_sn;
        ret_info.hint_string = &empty_sn;

        GDExtensionClassMethodInfo minfo;
        memset(&minfo, 0, sizeof(minfo));
        minfo.name = &mname;
        minfo.method_userdata = input.source;
        minfo.call_func = bind_poll_desktop_input_call;
        minfo.ptrcall_func = bind_poll_desktop_input_ptrcall;
        minfo.method_flags = GDEXTENSION_METHOD_FLAG_STATIC;
        minfo.has_return_value = 1;
        minfo.return_value_info = &ret_info;
        minfo.return_value_metadata = GDEXTENSION_METHOD_ARGUMENT_METADATA_INT_IS_INT64;
        minfo.argument_count = 0;

        fn_register_method(g_library, &class_name, &minfo);

        free_sn(&mname);
        free_sn(&ret_name);
    }

    free_sn(&class_name);
    free_sn(&parent_name);
    free_sn(&empty_sn);
}

static void deinitialize_level(void *userdata, GDExtensionInitializationLevel p_level) {
    (void)userdata;
    if (p_level != GDEXTENSION_INITIALIZATION_SCENE) return;
    g_is_wallpaper_pinned.store(false);
    if (g_desktop_click_monitor != nil) {
        [NSEvent removeMonitor:g_desktop_click_monitor];
        g_desktop_click_monitor = nil;
    }
    auto unregister_class = (GDExtensionInterfaceClassdbUnregisterExtensionClass)
        g_get_proc("classdb_unregister_extension_class");
    if (unregister_class) {
        RawStringName name;
        make_sn(&name, "MacWallpaperBridge");
        unregister_class(g_library, &name);
        free_sn(&name);
    }
}

extern "C" GDExtensionBool mac_wallpaper_bridge_init(
    GDExtensionInterfaceGetProcAddress p_get_proc_address,
    const GDExtensionClassLibraryPtr p_library,
    GDExtensionInitialization *r_initialization
) {
    g_get_proc = p_get_proc_address;
    g_library = p_library;

    fn_sn_new = (GDExtensionInterfaceStringNameNewWithLatin1Chars)g_get_proc("string_name_new_with_latin1_chars");
    GDExtensionInterfaceVariantGetPtrDestructor get_destructor =
        (GDExtensionInterfaceVariantGetPtrDestructor)g_get_proc("variant_get_ptr_destructor");
    if (get_destructor) {
        fn_sn_destroy = get_destructor(GDEXTENSION_VARIANT_TYPE_STRING_NAME);
    }
    fn_register_class2 = (GDExtensionInterfaceClassdbRegisterExtensionClass2)g_get_proc("classdb_register_extension_class2");
    fn_register_method = (GDExtensionInterfaceClassdbRegisterExtensionClassMethod)g_get_proc("classdb_register_extension_class_method");
    fn_get_var_to_type = (GDExtensionInterfaceGetVariantToTypeConstructor)g_get_proc("get_variant_to_type_constructor");
    fn_get_var_from_type = (GDExtensionInterfaceGetVariantFromTypeConstructor)g_get_proc("get_variant_from_type_constructor");

    if (fn_get_var_to_type) {
        fn_var_to_int = fn_get_var_to_type(GDEXTENSION_VARIANT_TYPE_INT);
        fn_var_to_bool = fn_get_var_to_type(GDEXTENSION_VARIANT_TYPE_BOOL);
    }
    if (fn_get_var_from_type) {
        fn_int_to_var = fn_get_var_from_type(GDEXTENSION_VARIANT_TYPE_INT);
    }

    r_initialization->initialize = initialize_level;
    r_initialization->deinitialize = deinitialize_level;
    r_initialization->minimum_initialization_level = GDEXTENSION_INITIALIZATION_SCENE;
    r_initialization->userdata = nullptr;

    return 1;
}
