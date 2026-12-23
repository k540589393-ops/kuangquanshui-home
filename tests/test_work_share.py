"""Offline public-source selection and private feedback."""
import unittest
from unittest.mock import Mock

import test_life_bubble
from studio import work_share


SCENE = r'''extends SceneTree
func _initialize():
    call_deferred("run")

func run():
    root.size=Vector2i(1280,800)
    var m=load("res://scenes/Main.tscn").instantiate()
    root.add_child(m)
    current_scene=m
    var a=m.autonomy
    assert(not m.http_bridge._server.is_listening() and not m.data_bridge._scheduled)
    a.set_process(false)
    m.character.set_process(false)
    a.is_paused=false
    m.desktop_mode.set_mode(1)
    await process_frame
    var share=m.invitation
    var ledger=a.kitchen.ledger
    var original=m.character.global_position
    var next=ledger._state.duplicate(true)
    next.recipes=[{"name":"豆腐汤","id":"soup","ingredients":["豆腐"],"method":"煮","share":true,"note":"SECRET"},
        {"name":"PRIVATE","id":"hidden","ingredients":["蘑菇"],"method":"炒","share":false}]
    assert(ledger._save(next).ok)
    var place=m.objects.fixtures().values().filter(func(f):return f.role=="display")[0]
    var items=m.objects._state.duplicate(true)
    assert(m.objects._make(items,"书签","木书签",place.uid,1,"resident"))
    assert(m.objects._make(items,"色卡","PRIVATE","hand",0,"resident"))
    assert(m.objects._save(items))
    var layout=m._house.neighbors.layouts.main_room
    var chair={"type":"custom","id":"mini","name":"矮凳","piece_id":"p1","workshop_design":"stool",
        "source_sha256":"v1","voxels":[[0,0,0,"#EE8866"]],"code":"SECRET"}
    layout.items.append(chair)
    var view=share.context()
    assert(view.choices.size()==3 and not str(view).contains("SECRET") and not str(view).contains("PRIVATE"))
    var keys={}
    for work in view.choices: keys[work.kind]=work.key
    var show={"op":"show","rev":view.rev,"keys":[keys["食谱"],keys["家具"]],"text":"一起看看"}
    assert(not share.change({"op":"show","rev":view.rev,"keys":["hidden"],"text":""},"bad"))
    assert(share.change(show,"test") and not share.change(show,"repeat"))
    assert(not str(share.current()).contains("SECRET"))
    m._focus_zone(1)
    m.life_bubble._process(0.1)
    assert(m.life_bubble._target.get("route")=="share" and m.character._reference_frame.visible)
    assert(m.life_bubble.activate(m.life_bubble.get_global_rect().get_center()))
    var panel=m.art_panel.share
    assert(panel.visible and m.art_panel.visible and not m.character._reference_frame.visible)
    await process_frame
    var old=panel.view
    assert(old.cards[0].ingredients=="豆腐" and old.cards[1].voxels==chair.voxels)
    panel._send("都喜欢")
    assert(share.context().answer.choice=="都喜欢" and not m.art_panel.visible)
    assert(not share.answer(old.id,old.rev,"乙","",0,Vector2.ZERO))
    assert(share.change({"op":"show","keys":[keys["展架"]],"rev":share.context().rev,"text":""},"solo"))
    m._toggle_art(true)
    assert(panel.visible and panel.view.cards[0].sample=="书签")
    await process_frame
    var card=panel.view
    var clear=m.objects._state.duplicate(true)
    clear.objects.clear()
    assert(m.objects._save(clear))
    assert(not panel.visible and panel.pictures.is_empty() and share.context().state=="expired")
    assert(not share.answer(card.id,card.rev,"喜欢","",0,Vector2.ZERO))
    assert(share.change({"op":"show","keys":[keys["食谱"]],"rev":share.context().rev,"text":""},"recipe"))
    m._toggle_art(true)
    assert(panel.visible)
    var hide_recipe=ledger._state.duplicate(true)
    hide_recipe.recipes[0].share=false
    assert(ledger._save(hide_recipe).ok)
    assert(not panel.visible and share.context().state=="expired")
    assert(share.change({"op":"show","keys":[keys["家具"]],"rev":share.context().rev,"text":""},"chair"))
    m._toggle_art(true)
    assert(panel.visible)
    chair.voxels[0][3]="#122334"
    share.recheck()
    assert(not panel.visible and share.context().state=="expired")
    var last=share.context()
    assert(last.choices.size()==1 and last.choices[0].key!=keys["家具"])
    assert(share.change({"op":"show","keys":[last.choices[0].key],"rev":last.rev,"text":""},"revised"))
    m._toggle_art(true)
    panel._send("暂不评价")
    assert(share.context().answer.choice=="暂不评价")
    m._set_public_view(true)
    assert(share.context().is_empty() and share.current().is_empty())
    assert(m.character.global_position==original and not m.character._is_walking)
    print("SHARE_OK")
    quit()
'''


class WorkShare(unittest.TestCase):
    def test_sources_and_panel(self):
        test_life_bubble.LifeBubbleTest().check_scene(SCENE, "SHARE_OK")

    def test_allowlist_and_choice(self):
        payload={}
        view=dict(rev=7, choices=[dict(key="a"),dict(key="b")])
        ticket=work_share.prepare(view,payload)
        http=Mock(return_value={"ok":True})
        receipt=dict(ok=True,decision_id="offline")
        for choice in (None,dict(op="show",keys=["c"]),dict(op="show",keys=["a","a"]),
                       dict(op="show",keys=["b"],text="/Users/example/photo.png"),dict(op="answer")):
            work_share.finish(http,{"kitchen_key":"synthetic"},ticket,choice,receipt)
        show=dict(op="show",keys=["b","a"],text="看看这两张",rev=9)
        work_share.finish(http,{"kitchen_key":"synthetic"},ticket,show,dict(receipt,ok=False))
        self.assertFalse(http.called)
        work_share.finish(http,{"kitchen_key":"synthetic"},ticket,show,receipt)
        self.assertEqual(http.call_args.args[2]["order"],dict(show,rev=7))
