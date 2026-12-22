"""QQ 首次试聊。模型只提出动作，由可见的 QQ 私聊界面执行并单独核对。"""
from __future__ import annotations

import argparse
import json
import re

import visitor_agency
from dialogue_projects import get_owner_presence
from studio.state import DATA_DIR


def propose(ui, works, decide):
    if not all(ui.get(k) is True for k in ("own_account", "owner_dm", "empty_editor")):
        return {"action": "wait"}
    plan = decide(
        "你是矿泉水，住在主人 Mac 的体素小屋。主人邀请你尝试用自己的 QQ 私聊主人。这次由桌面助手照你的选择操作，"
        "只能选择在已核验的主人私聊发一条日常短消息或暂不发。用自己的口吻聊一个你感兴趣的具体话题，"
        "my_artworks 里的画都是你自己画的，主人是听众。可以依据真实作品，别编造经历、透露隐私或要求授权，不发链接。没有必要表演或汇报。"
        '返回 JSON {"action":"send_text","text":"你的消息"} 或 {"action":"wait"}。',
        {"qq_ui":ui, "my_artworks":works})
    text = str(plan.get("text", "")).strip()
    if (plan.get("action") != "send_text" or not 1 <= len(text) <= 120
            or re.search(r'[\x00-\x1f]|://|www\.|\d{6}', text)):
        return {"action":"wait"}
    return {"action":"send_text", "text":text}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--verified-owner-dm-empty", action="store_true", required=True)
    parser.parse_args()
    state = visitor_agency._http_json("GET", "/state")
    if (not state.get("home_live") or state.get("silent_mode", {}).get("active")
            or get_owner_presence()["mode"] != "available"):
        return {"action":"wait"}
    works = []
    for p in sorted((DATA_DIR / "works/canvases").glob("*.json"), key=lambda p:p.stat().st_mtime, reverse=True):
        if p.name != "active_canvas.json":
            canvas = json.loads(p.read_text())
            if canvas.get("strokes"):
                works.append({"title":canvas["title"], "status":canvas["status"], "strokes":len(canvas["strokes"])})
    return propose(dict(own_account=True, owner_dm=True, empty_editor=True), works[:3], visitor_agency.call_real_llm)


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False))
