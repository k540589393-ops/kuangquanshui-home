"""End-to-end picture reuse and one-use shopping in a synthetic household."""
import json
import tempfile
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup


def check(root):
    ui = """
    root.size=Vector2i(1440,900)
    main.desktop_mode.set_mode(0)
    var start=main.character.global_position
    var k=main.autonomy.kitchen.ledger
    if k._state.recipes.is_empty():
        var spec={"op":"cook","ingredients":["番茄","鸡蛋"],"method":"炒","servings":2}
        assert(k.begin("stove",spec,"cook").ok)
        k._state.pot.roll=1
        assert(k.finish("cook").ok)
        var plate=k.snapshot().plates[0].id
        assert(k.begin("dining_table",{"op":"eat","id":plate,"halves":1},"taste").ok)
        assert(k.finish("taste").ok)
        assert(k.feedback({"id":plate,"note":"PRIVATE_TASTE","save_as":"番茄炒蛋","share":true}).ok)
    elif k.context().has("shopping"):
        var objects=main.objects
        var shopping=k.context().shopping
        var uid="fixture_storage_box"
        var f=objects.fixtures()[uid]
        assert(f.room_id=="bedroom")
        objects.sync_wall(0)
        var view=main._house.neighbors._views.bedroom
        var mesh=view.get_node("Item_storage_box").get_child(0)
        var pattern=mesh.get_node("ArtworkPrint")
        var original=mesh.get_node("MatteMesh").mesh
        assert(pattern.mesh.get_aabb().size.z<0.001)
        assert(is_equal_approx(pattern.mesh.get_aabb().position.z,0.602))
        assert(not pattern.material_override.texture_repeat)
        var wrapper=Node3D.new()
        var custom=preload("res://scripts/voxel/voxel_furniture_library.gd").build_item({"type":"custom","voxels":[[0,0,0,"#AB2345"],[0,1,0,"#AB2345"],[1,0,0,"#AB2345"]]})
        wrapper.add_child(custom)
        var surfaces=custom.get_node("MatteMesh").mesh
        var ref=objects._state.prints.pieces[uid].duplicate()
        for face in objects.Prints.FACES:
            ref.face=face
            objects.Prints._mount(wrapper,ref,objects._state.atelier.frames)
            assert(custom.has_node("ArtworkPrint") and custom.get_node("ArtworkPrint").mesh.get_faces().size()>0)
        objects.Prints._mount(wrapper,{},{})
        assert(not custom.has_node("ArtworkPrint") and custom.get_node("MatteMesh").mesh==surfaces)
        wrapper.free()
        assert(mesh.get_node("MatteMesh").mesh==original)
        assert(pattern.mesh.get_faces().size()>0)
        assert(pattern.material_override.albedo_texture.get_image().get_pixel(24,24).to_html(false)=="264677")
        main._open_desk("shelf")
        var reader=main.workshop_panel.bookshelf
        assert(reader.visible and reader.view.has("cover") and reader.cover.texture!=null)
        var uid_shelf=reader.uid
        var sheet=Image.create(96,96,false,Image.FORMAT_RGBA8)
        sheet.fill(Color("#AA8855"))
        var page=objects.Books.illustrate(sheet)
        page.text="PICTURE"
        assert(objects.edit_book(uid_shelf,reader.view.rev,"add","",1,{"title":"Twin","pages":[page]}))
        var data=objects._state.duplicate(true)
        var edition=data.library.catalog.keys().back()
        var shelf=objects.fixtures()[uid_shelf]
        assert(objects._change(data,shelf,{"op":"book_cover","frame":ref.frame,"share":true,"edition":edition}))
        assert(objects._save(data))
        reader.edition=edition
        reader._refresh()
        assert(reader.switch_art.visible and reader.cover.texture.get_image().get_pixel(0,0).to_html(false)=="264677")
        reader._switch_art()
        assert(reader.cover.texture.get_image().get_pixel(0,0).to_html(false)=="aa8855")
        assert(objects.edit_book(uid_shelf,reader.view.rev,"remove",edition,1,{}))
        assert(not objects._state.prints.books.has(edition))
        reader._turn(-100)
        reader._turn(1)
        assert(reader.view.catalog[1].source=="recipe" and reader.view.has("cover") and not reader.remove.visible)
        assert(reader.copy.text.contains("鸡蛋") and not JSON.stringify(reader.view).contains("PRIVATE_TASTE"))
        main.workshop_panel.dismiss()
        main._toggle_kitchen()
        var menu=main.kitchen_panel
        assert(menu.visible)
        menu._select_tab(2)
        var index=menu._published.keys()[0]
        menu._page=floori(index/4.0)
        menu._sync()
        var slot=int(index)%4
        assert(menu._thumbnails[slot].visible and menu._thumbnails[slot].texture!=null)
        assert(menu._buttons["refill%d"%slot].text=="查看缺料单")
        menu._select_tab(4)
        menu._prep._click("食谱对照")
        assert(menu._prep._covers[0].visible and menu._prep._covers[0].texture!=null)
        menu._select_tab(2)
        menu._page=floori(index/4.0)
        menu._sync()
        menu._preview_refill(slot)
        assert(menu._selected.size()==2)
        var replay={"op":"supply","shopping_token":shopping.token,"items":{"番茄":1,"鸡蛋":1}}
        assert(not k.supply({"op":"supply","shopping_token":"stale","items":replay.items}).ok)
        assert(not k.supply({"op":"supply","shopping_token":shopping.token,"items":{"鸡蛋":2}}).ok)
        menu._send()
        assert(not k.context().has("shopping") and not k.supply(replay).ok)
        assert(k.snapshot().stock["鸡蛋"]==1 and k.snapshot().stock["番茄"]==1)
        assert(k.snapshot().xp==14)
        assert(k.feedback({"recipe_id":shopping.recipe_id,"share":false}).ok)
        main._refresh_kitchen()
        assert(menu._published.is_empty() and menu._pictures.is_empty() and menu._prep._book.is_empty())
        main.kitchen_panel.dismiss()
        main._open_desk("shelf")
        assert(reader.view.catalog.size()==1 and not JSON.stringify(reader.view).contains("番茄"))
        main.workshop_panel.dismiss()
    else:
        assert(main.objects._state.prints.books.is_empty())
        assert(main.objects._state.prints.pieces.is_empty())
        assert(main.objects._state.prints.recipes.is_empty())
        assert(main.objects._state.prints.cards.is_empty())
        assert(k.snapshot().stock["鸡蛋"]==1 and k.snapshot().recipes.is_empty())
    assert(main.character.global_position==start and not main.character._is_walking)
"""
    data, env, room, visible, choose, completed, http = setup(root, ui, "print_piece")
    import canvas_studio as art
    from studio import workshop

    assert art.create_canvas("sky", "Wind", data_dir=data, sync_room=False, operations=[
        dict(op="rect", x=0, y=0, w=128, h=128, color="#264677")
    ])["ok"]
    src = data / "works/canvases/sky.json"
    original = src.read_bytes()

    def refresh():
        assert choose(action="keep_current")["ok"]

    def use(role, op, pose="read", fail=False, **fields):
        f = next(row for row in visible["fixtures"] if row["role"] == role)
        result = choose(action="daily_activity", room_id=f["room_id"], item_id=f["item_id"],
                        facility=dict(uid=f["uid"], op=op, **fields))
        if fail:
            assert not result["ok"], op
            return
        completed(result, pose)
        print("Verified", op, flush=True)
        refresh()

    def install(rid, edit):
        plan = choose(action="workshop", op="preview", room_id=rid, edits=[edit])
        assert plan["ok"], str(plan)[:800]
        assert choose(action="workshop", op="apply", plan_id=plan["outcome"]["plan_id"])["outcome"]["verified"]

    with server(root, env, room):
        refresh()
        work = visible["atelier"]["works"][0]
        use("palette", "frame_art", "paint_inspect", choice="original", rim="mint",
            art="sky", version=work["version"])
        frame = visible["atelier"]["frames"][0]["frame"]
        use("shelf", "book_cover", fail=True, edition="shore_01", frame=frame)
        use("shelf", "book_cover", edition="shore_01", frame=frame, share=True)
        k = json.loads((data / ".kitchen/state.json").read_text())
        recipe = k["recipes"][0]
        rid = recipe["recipe_id"]
        assert visible["_kitchen"]["shortages"][rid] == recipe["ingredients"]
        use("shelf", "file_recipe", recipe_id=rid, share=True)
        card = visible["prints"]["cards"][rid]["edition"]
        use("shelf", "open_book", edition=card)
        assert "番茄" in visible["library"]["current"]["text"]
        use("shelf", "shelve", edition=card)
        use("cookbook", "recipe_cover", frame=frame, recipe_id=rid, share=True)
        use("cookbook", "list_missing", fail=True, recipe_id=rid, missing=["鸡蛋"], share=True)
        use("cookbook", "list_missing", recipe_id=rid, missing=recipe["ingredients"], share=True)
        assert visible["_kitchen"]["shopping"]["recipe_id"] == rid
        use("cabinet", "print_piece", "paint_inspect", frame=frame, face="front", share=True)
        assert visible["prints"]["pieces"]["fixture_storage_box"]["frame"] == frame
        completed(choose(action="daily_activity", room_id="workshop", item_id="tool_wall",
                         interaction_mode="inspect_low"), "inspect_low")
        install("workshop", dict(item_id="storage_box", pack=True, relocate=True))
        dest = workshop.target(data, "bedroom")[0]
        move = dict(item_id="storage_box", piece_id="fixture_storage_box")
        for cell in workshop.survey(dest)["free"]:
            try:
                workshop.check_cells(workshop.build(data, dest, dict(edits=[dict(move, grid=cell)])))
            except ValueError:
                continue
            install("bedroom", dict(move, grid=cell))
            break
        else:
            raise AssertionError("No room to unpack")
        assert "PRIVATE_TASTE" not in json.dumps(http("GET", "/state"))

    with server(root, env, room):
        refresh()
        assert not any(t["edition"] == card for t in visible["library"]["titles"])
        use("shelf", "open_book", fail=True, edition=card)
        use("shelf", "collect_recipe", recipe_id=rid)
        use("shelf", "uncover_book", edition="shore_01", frame=frame)
        use("cookbook", "uncover_recipe", recipe_id=rid, frame=frame)
        use("cabinet", "clear_piece", "paint_inspect", frame=frame)
        assert not any(visible["prints"].values())
        assert not visible["atelier"]["walls"] and len(visible["atelier"]["frames"]) == 1
    with server(root, env, room):
        refresh()
        assert not any(visible["prints"].values()) and src.read_bytes() == original
    print("PRINTS_OK recipe edition, printed cabinet relocation, withdrawal, one refill, original and reboot")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
