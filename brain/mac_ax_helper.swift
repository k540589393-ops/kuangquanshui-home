#!/usr/bin/env swift
// Real macOS Accessibility (AXUIElement) bridge for Kuangquanshui's Home (QQ 7.0.4 NT + generic apps).
// Zero hardcoded pixel coordinates; verifies real AX identity, strict editor focus, and visible bubbles.
import AppKit
import ApplicationServices
import Foundation

struct AXNodeInfo {
    let elem: AXUIElement
    let depth: Int
    let role: String
    let title: String
    let desc: String
    let value: String
    let focused: Bool
    let frame: CGRect
}

func emitJSON(_ obj: [String: Any]) -> Never {
    if let data = try? JSONSerialization.data(withJSONObject: obj, options: []),
       let str = String(data: data, encoding: .utf8) {
        print(str)
    } else {
        print("{\"ok\":false,\"error\":\"json_encode_failed\"}")
    }
    exit(0)
}

func axString(_ elem: AXUIElement, _ attr: String) -> String {
    var val: AnyObject?
    let err = AXUIElementCopyAttributeValue(elem, attr as CFString, &val)
    if err == .success, let s = val as? String { return s }
    return ""
}

func axBool(_ elem: AXUIElement, _ attr: String) -> Bool {
    var val: AnyObject?
    let err = AXUIElementCopyAttributeValue(elem, attr as CFString, &val)
    if err == .success, let n = val as? NSNumber { return n.boolValue }
    return false
}

func axFrame(_ elem: AXUIElement) -> CGRect {
    var posVal: AnyObject?
    var sizeVal: AnyObject?
    var pt = CGPoint.zero
    var sz = CGSize.zero
    if AXUIElementCopyAttributeValue(elem, kAXPositionAttribute as CFString, &posVal) == .success,
       let pv = posVal, CFGetTypeID(pv) == AXValueGetTypeID() {
        AXValueGetValue(pv as! AXValue, .cgPoint, &pt)
    }
    if AXUIElementCopyAttributeValue(elem, kAXSizeAttribute as CFString, &sizeVal) == .success,
       let sv = sizeVal, CFGetTypeID(sv) == AXValueGetTypeID() {
        AXValueGetValue(sv as! AXValue, .cgSize, &sz)
    }
    return CGRect(origin: pt, size: sz)
}

func axChildren(_ elem: AXUIElement) -> [AXUIElement] {
    var val: AnyObject?
    if AXUIElementCopyAttributeValue(elem, kAXChildrenAttribute as CFString, &val) == .success,
       let arr = val as? [AXUIElement] {
        return arr
    }
    return []
}

func walkTree(_ root: AXUIElement, maxNodes: Int = 1400) -> [AXNodeInfo] {
    var out: [AXNodeInfo] = []
    var queue: [(AXUIElement, Int)] = [(root, 0)]
    var idx = 0
    while idx < queue.count && out.count < maxNodes {
        let (cur, d) = queue[idx]
        idx += 1
        let info = AXNodeInfo(
            elem: cur,
            depth: d,
            role: axString(cur, kAXRoleAttribute),
            title: axString(cur, kAXTitleAttribute),
            desc: axString(cur, kAXDescriptionAttribute),
            value: axString(cur, kAXValueAttribute),
            focused: axBool(cur, kAXFocusedAttribute),
            frame: axFrame(cur)
        )
        out.append(info)
        for child in axChildren(cur) {
            if queue.count < maxNodes * 2 {
                queue.append((child, d + 1))
            }
        }
    }
    return out
}

func nodeLabel(_ n: AXNodeInfo) -> String {
    let raw = n.value.isEmpty ? (n.title.isEmpty ? n.desc : n.title) : n.value
    return raw.trimmingCharacters(in: .whitespacesAndNewlines)
}

func findQQApp(launchIfNeeded: Bool) -> NSRunningApplication? {
    let apps = NSWorkspace.shared.runningApplications.filter {
        $0.bundleIdentifier == "com.tencent.qq" || $0.localizedName == "QQ"
    }
    if let first = apps.first { return first }
    if launchIfNeeded {
        let url = URL(fileURLWithPath: "/Applications/QQ.app")
        if FileManager.default.fileExists(atPath: url.path) {
            let cfg = NSWorkspace.OpenConfiguration()
            cfg.activates = false
            let sem = DispatchSemaphore(value: 0)
            NSWorkspace.shared.openApplication(at: url, configuration: cfg) { _, _ in sem.signal() }
            _ = sem.wait(timeout: .now() + 3.0)
            Thread.sleep(forTimeInterval: 1.0)
            return NSWorkspace.shared.runningApplications.first {
                $0.bundleIdentifier == "com.tencent.qq" || $0.localizedName == "QQ"
            }
        }
    }
    return nil
}

func readQQDockUnreadBadge() -> Int {
    guard let dock = NSWorkspace.shared.runningApplications.first(where: { $0.bundleIdentifier == "com.apple.dock" }) else {
        return 0
    }
    let axDock = AXUIElementCreateApplication(dock.processIdentifier)
    let nodes = walkTree(axDock, maxNodes: 300)
    for n in nodes where n.role == "AXDockItem" {
        let lbl = nodeLabel(n)
        if lbl == "QQ" {
            let badge = axString(n.elem, "AXStatusLabel").trimmingCharacters(in: .whitespacesAndNewlines)
            if let num = Int(badge), num > 0 { return num }
            if badge == "99+" { return 99 }
            if !badge.isEmpty { return 1 }
        }
    }
    return 0
}


func inspectQQ(remark: String, accountHint: String, selectIfUnselected: Bool, focusEditor: Bool = false) -> [String: Any] {
    if !AXIsProcessTrusted() {
        return [
            "ok": false,
            "execution_status": "permission_missing",
            "accessibility_trusted": false,
            "error": "AXIsProcessTrusted() is false for this process; grant Accessibility in System Settings.",
        ]
    }
    guard let qqApp = findQQApp(launchIfNeeded: selectIfUnselected) else {
        return ["ok": false, "execution_status": "qq_not_running", "qq_window_state": "not_running", "error": "QQ.app is not running"]
    }
    if focusEditor {
        qqApp.activate(options: [])
        Thread.sleep(forTimeInterval: 0.25)
    }
    let axApp = AXUIElementCreateApplication(qqApp.processIdentifier)
    var winVal: AnyObject?
    let hasWin = AXUIElementCopyAttributeValue(axApp, kAXMainWindowAttribute as CFString, &winVal) == .success
            || AXUIElementCopyAttributeValue(axApp, kAXFocusedWindowAttribute as CFString, &winVal) == .success
    if !hasWin || winVal == nil {
        let dockBadge = readQQDockUnreadBadge()
        if dockBadge > 0 {
            return [
                "ok": false,
                "execution_status": "minimized_with_dock_badge",
                "qq_window_state": "minimized_with_dock_badge",
                "dock_unread_count": dockBadge,
                "error": "QQ window is minimized; Dock shows unread badge (\(dockBadge)).",
            ]
        }
        return [
            "ok": false,
            "execution_status": "qq_window_unavailable",
            "qq_window_state": "minimized_or_closed",
            "dock_unread_count": 0,
            "error": "QQ main window not accessible via AX",
        ]
    }
    let win = winVal as! AXUIElement
    let wf = axFrame(win)
    var nodes = walkTree(win, maxNodes: 1400)

    let splitX = wf.minX + wf.width * 0.31
    let headerTopY = wf.minY + 35.0
    let headerBotY = wf.minY + 95.0

    // Deduplicate sidebar matches by vertical row (within 28px = same row)
    func findSidebarRows(_ allNodes: [AXNodeInfo]) -> [AXNodeInfo] {
        let raw = allNodes.filter {
            let rx = $0.frame.minX - wf.minX
            let ry = $0.frame.minY - wf.minY
            return rx >= 45 && $0.frame.midX <= splitX && ry >= 85 && $0.frame.height > 6 && nodeLabel($0) == remark
        }
        var unique: [AXNodeInfo] = []
        for item in raw {
            if !unique.contains(where: { abs($0.frame.midY - item.frame.midY) < 28.0 }) {
                unique.append(item)
            }
        }
        return unique
    }

    func activeHeaderRemark(_ allNodes: [AXNodeInfo]) -> String {
        let headerBtns = allNodes.filter {
            $0.role == kAXButtonRole as String
            && $0.frame.minX > splitX
            && $0.frame.minY >= headerTopY
            && $0.frame.maxY <= headerBotY
            && $0.frame.minX < wf.minX + wf.width * 0.65
            && !nodeLabel($0).isEmpty
            && !nodeLabel($0).hasPrefix("在线状态")
        }
        if let exact = headerBtns.first(where: { nodeLabel($0) == remark }) {
            return nodeLabel(exact)
        }
        if let first = headerBtns.first {
            return nodeLabel(first)
        }
        return ""
    }

    var sidebarRows = findSidebarRows(nodes)
    var curRemark = activeHeaderRemark(nodes)
    if selectIfUnselected && curRemark != remark && sidebarRows.count == 1 {
        AXUIElementPerformAction(sidebarRows[0].elem, kAXPressAction as CFString)
        Thread.sleep(forTimeInterval: 0.45)
        nodes = walkTree(win, maxNodes: 1400)
        sidebarRows = findSidebarRows(nodes)
        curRemark = activeHeaderRemark(nodes)
    }
    let duplicateMatch = sidebarRows.count > 1

    // STRICT account verification: must match top-left profile badge/name (never fallback to window title!)
    let topProfileNodes = nodes.filter { ($0.frame.minY - wf.minY) < 48 && ($0.frame.minX - wf.minX) < 240 }
    let profileLabels = topProfileNodes.map { nodeLabel($0) }.filter { !$0.isEmpty }
    let allLabels = nodes.map { nodeLabel($0) }.filter { !$0.isEmpty }
    let isLoginScreen = allLabels.contains { $0.contains("扫码登录") || $0.contains("登录 QQ") }
    let matchedProfile = !accountHint.isEmpty && profileLabels.contains {
        $0 == accountHint || $0 == "\(accountHint)的头像"
    }
    let ownAccount = !isLoginScreen && matchedProfile

    // STRICT 1-on-1 DM vs Group Chat check
    let headerRightBtns = nodes.filter {
        $0.role == kAXButtonRole as String
        && $0.frame.minX > splitX
        && $0.frame.minY >= headerTopY
        && $0.frame.maxY <= headerBotY
    }.map { nodeLabel($0) }
    let groupRegex = try? NSRegularExpression(pattern: "\\(\\d+\\)|群成员|群公告|群聊设置", options: [])
    let hasGroupMarker = headerRightBtns.contains { t in
        let r = NSRange(location: 0, length: t.utf16.count)
        return groupRegex?.firstMatch(in: t, options: [], range: r) != nil
    } || (curRemark.range(of: "\\(\\d+\\)", options: .regularExpression) != nil)
    let hasPrivateMarker = headerRightBtns.contains { $0 == "发起群聊" }
    let isGroupChat = hasGroupMarker || (!curRemark.isEmpty && !hasPrivateMarker)

    // STRICT editor focus & empty draft check (Electron empty contenteditable has "\n")
    var editors = nodes.filter { $0.role == kAXTextAreaRole as String && $0.frame.minX >= splitX }
    if focusEditor, let ed = editors.last {
        AXUIElementSetAttributeValue(ed.elem, kAXFocusedAttribute as CFString, kCFBooleanTrue)
        Thread.sleep(forTimeInterval: 0.12)
        nodes = walkTree(win, maxNodes: 1400)
        editors = nodes.filter { $0.role == kAXTextAreaRole as String && $0.frame.minX >= splitX }
    }
    let editor = editors.last
    let editorText = (editor?.value ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
    let editorFocused = (editor?.focused ?? false)
    let windowFocused = qqApp.isActive && editorFocused
    let sendErrorVisible = allLabels.contains { $0.contains("发送失败") || $0.contains("消息发送失败") }

    // Extract ONLY visible chat bubbles (height > 6, depth >= 19, between header and editor toolbar)
    let msgTopY = wf.minY + 96.0
    let msgBotY = (editor?.frame.minY ?? (wf.maxY - 120.0)) - 36.0
    let tsRegex = try? NSRegularExpression(pattern: "^(昨天 |前天 |星期.\\s*)?\\d{1,2}:\\d{2}$", options: [])

    struct VisibleItem {
        let y: CGFloat
        let rightGap: CGFloat
        let text: String
        let desc: String
        let isTimestamp: Bool
    }

    var visItems: [VisibleItem] = []
    for n in nodes where n.role == kAXStaticTextRole as String && n.depth >= 19 {
        if n.frame.height <= 6 || n.frame.minX <= splitX || n.frame.minY < msgTopY || n.frame.maxY > msgBotY {
            continue
        }
        let t = nodeLabel(n)
        if t.isEmpty { continue }
        let r = NSRange(location: 0, length: t.utf16.count)
        let isTs = (tsRegex?.firstMatch(in: t, options: [], range: r) != nil)
        visItems.append(VisibleItem(
            y: n.frame.minY,
            rightGap: wf.maxX - n.frame.maxX,
            text: t,
            desc: n.desc,
            isTimestamp: isTs
        ))
    }
    visItems.sort { $0.y < $1.y }

    var curTs = ""
    var recentMessages: [[String: Any]] = []
    for item in visItems {
        if item.isTimestamp {
            curTs = item.text
            continue
        }
        // In QQ 7.0.4 NT, self bubbles align near the right avatar edge (rightGap <= 95pt), owner bubbles left-align
        let sender = (item.rightGap <= 95.0) ? "self" : "owner"
        recentMessages.append([
            "sender": sender,
            "text": item.text,
            "ts": curTs,
            "is_quoted": item.text.hasPrefix("回复 ") || item.desc.contains("引用"),
            "is_forwarded": item.text.contains("聊天记录") || item.desc.contains("转发"),
        ])
    }

    let winState: String = (curRemark == remark && !isGroupChat) ? "active_dm_open" : (curRemark.isEmpty ? "no_chat_selected" : "other_chat_selected")

    // Sidebar unread badge / preview detection on the unique bound contact row (works even when another chat is open!)
    var sidebarUnreadCount = 0
    var sidebarPreview = ""
    if sidebarRows.count == 1 {
        let rowY = sidebarRows[0].frame.midY
        let rowPeers = nodes.filter {
            $0.role == kAXStaticTextRole as String
            && $0.frame.minX >= wf.minX + 45
            && $0.frame.maxX <= splitX + 10
            && abs($0.frame.midY - rowY) < 26.0
            && $0.frame.height > 4
        }
        for peer in rowPeers {
            let txt = nodeLabel(peer)
            if txt.isEmpty || txt == remark { continue }
            if let num = Int(txt), num > 0 && num <= 999 {
                sidebarUnreadCount = num
            } else if txt == "99+" {
                sidebarUnreadCount = 99
            } else if sidebarPreview.isEmpty && !txt.contains(":") {
                sidebarPreview = txt
            }
        }
    }

    return [
        "ok": true,
        "own_account": ownAccount,
        "matched_profile_hint": accountHint,
        "qq_window_state": winState,
        "sidebar_unread_count": sidebarUnreadCount,
        "sidebar_preview": sidebarPreview,
        "is_group_chat": isGroupChat,
        "duplicate_contact_match": duplicateMatch,
        "chat_target_ambiguous": curRemark.isEmpty,
        "contact_remark": curRemark,
        "editor_focused": editorFocused,
        "window_focused": windowFocused,
        "editor_text": editorText,
        "send_error_visible": sendErrorVisible,
        "recent_messages": Array(recentMessages.suffix(20)),
    ]
}

func sendQQText(remark: String, accountHint: String, text: String) -> [String: Any] {
    guard let qqApp = findQQApp(launchIfNeeded: false) else {
        return ["ok": false, "execution_status": "qq_not_running", "error": "QQ not running"]
    }
    // Activate QQ so editor can legally receive focus and CGEvent Return
    qqApp.activate(options: [])
    Thread.sleep(forTimeInterval: 0.25)

    let axApp = AXUIElementCreateApplication(qqApp.processIdentifier)
    var winVal: AnyObject?
    guard AXUIElementCopyAttributeValue(axApp, kAXMainWindowAttribute as CFString, &winVal) == .success,
          let winObj = winVal else {
        return ["ok": false, "execution_status": "focus_lost", "error": "QQ main window lost"]
    }
    let win = winObj as! AXUIElement
    let wf = axFrame(win)
    let splitX = wf.minX + wf.width * 0.31

    // Focus AXTextArea first, then run full pre-send verification
    let editors = walkTree(win, maxNodes: 1200).filter { $0.role == kAXTextAreaRole as String && $0.frame.minX >= splitX }
    guard let editor = editors.last else {
        return ["ok": false, "execution_status": "editor_not_found", "error": "QQ AXTextArea editor not found"]
    }
    AXUIElementSetAttributeValue(editor.elem, kAXFocusedAttribute as CFString, kCFBooleanTrue)
    Thread.sleep(forTimeInterval: 0.12)

    let pre = inspectQQ(remark: remark, accountHint: accountHint, selectIfUnselected: false)
    guard (pre["ok"] as? Bool) == true else { return pre }
    guard (pre["own_account"] as? Bool) == true else {
        return ["ok": false, "execution_status": "account_mismatch", "error": "Account not verified"]
    }
    guard (pre["is_group_chat"] as? Bool) == false else {
        return ["ok": false, "execution_status": "group_chat_blocked", "error": "Group chat blocked"]
    }
    guard (pre["contact_remark"] as? String) == remark else {
        return ["ok": false, "execution_status": "contact_unverified", "error": "Contact remark mismatch"]
    }
    guard (pre["window_focused"] as? Bool) == true else {
        return ["ok": false, "execution_status": "focus_lost", "error": "Editor failed to acquire focus"]
    }
    guard ((pre["editor_text"] as? String) ?? "").isEmpty else {
        return ["ok": false, "execution_status": "draft_preserved", "error": "Editor already has draft text"]
    }

    let setErr = AXUIElementSetAttributeValue(editor.elem, kAXValueAttribute as CFString, text as CFTypeRef)
    if setErr != .success {
        return ["ok": false, "execution_status": "ax_set_value_failed", "error": "AX set value failed (\(setErr.rawValue))"]
    }
    Thread.sleep(forTimeInterval: 0.15)
    // Verify typed text matches intended message AND editor still focused before pressing Return
    let typed = axString(editor.elem, kAXValueAttribute).trimmingCharacters(in: .whitespacesAndNewlines)
    if typed != text.trimmingCharacters(in: .whitespacesAndNewlines) || !axBool(editor.elem, kAXFocusedAttribute) {
        return ["ok": false, "execution_status": "input_mismatch_or_focus_lost", "error": "Typed text or focus mismatch before Return"]
    }

    if let down = CGEvent(keyboardEventSource: nil, virtualKey: 36, keyDown: true),
       let up = CGEvent(keyboardEventSource: nil, virtualKey: 36, keyDown: false) {
        down.postToPid(qqApp.processIdentifier)
        up.postToPid(qqApp.processIdentifier)
    }
    Thread.sleep(forTimeInterval: 0.5)
    return ["ok": true, "execution_status": "attempted"]
}

let args = CommandLine.arguments
let cmd = args.count > 1 ? args[1] : "permissions"
func argVal(_ flag: String) -> String {
    if let i = args.firstIndex(of: flag), i + 1 < args.count { return args[i + 1] }
    return ""
}

switch cmd {
case "permissions":
    emitJSON([
        "ok": true,
        "accessibility_trusted": AXIsProcessTrusted(),
        "screen_capture_granted": CGPreflightScreenCaptureAccess(),
        "pid": ProcessInfo.processInfo.processIdentifier,
    ])
case "qq-peek":
    // Pure non-activating read-only perception: NEVER launches/activates QQ, NEVER clicks any row!
    let remark = argVal("--remark")
    let hint = argVal("--account-hint")
    emitJSON(inspectQQ(remark: remark, accountHint: hint, selectIfUnselected: false, focusEditor: false))
case "qq-observe":
    let remark = argVal("--remark")
    let hint = argVal("--account-hint")
    let sel = args.contains("--select")
    let foc = args.contains("--focus-editor")
    emitJSON(inspectQQ(remark: remark, accountHint: hint, selectIfUnselected: sel, focusEditor: foc))
case "qq-send":
    let remark = argVal("--remark")
    let hint = argVal("--account-hint")
    let text = argVal("--text")
    emitJSON(sendQQText(remark: remark, accountHint: hint, text: text))
default:
    emitJSON(["ok": false, "error": "Unknown command: \(cmd)"])
}
