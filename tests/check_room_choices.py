"""Real nine-room routing and inventory with an offline simulated resident."""
from pathlib import Path
import tempfile
from facility_home import setup
from check_room_roundtrip import server


def check(root):
    data,env,room,visible,choose,completed,http=setup(root,"","linen_actions")
    with server(root,env,room):
        def refresh():
            assert choose(action="keep_current")["ok"]
            return visible["linen_actions"]
        def act(plan):
            result=choose(**plan)
            assert result["ok"],result["outcome"]
            completed(result,"inspect_low")
            return refresh()
        choices=refresh()
        assert choices and all(a["facility"]["op"]=="take_linen" for a in choices)
        take=choices[0]
        uid=take["facility"]["uid"]
        rejected=choose(**dict(take,facility=dict(uid=uid,op="hang_linen",token="none")))
        assert rejected["execution_status"]=="linen_action_not_available"
        assert http("GET","/state")["active_room_id"]=="main_room"
        wrong=dict(take,item_id="shower")
        assert choose(**wrong)["execution_status"]=="facility_target_mismatch"
        assert not choose(action="daily_activity",facility=take["facility"])["ok"]
        partial={k:v for k,v in take.items() if k!="item_id"}
        back=act(dict(partial,interaction_mode="inspect_low"))
        assert len(back)==1 and back[0]["facility"]["op"]=="return_linen"
        order=back[0]["facility"]
        assert choose(**dict(back[0],facility=dict(order,token="old")))["execution_status"]=="linen_reservation_changed"
        assert act(dict(back[0],item_id=""))==choices
        assert choose(action="rest",in_place=True)["ok"]
        assert http("GET","/state")["active_room_id"]=="bathroom"
        import autonomous_studio
        def answer(prompt,payload):
            assert payload["rest_options"]["here"]["in_place"] is True
            bed=payload["rest_options"]["beds"][0]
            return dict(bed,sleep_minutes=90)
        result=autonomous_studio.step(data_dir=data,workspace_root=root/"workspace",
                apply_to_room=True,trigger="scheduled_heartbeat",llm_callable=answer,http_callable=http)
        assert result["ok"],result["outcome"]
        assert result["outcome"]["voluntary_sleep"]["duration_minutes"]==90
        completed(result,"sleep")
        state=http("GET","/state")
        assert state["active_room_id"]=="bedroom"
        assert state["last_execution_fact"]["actual"]=="sleep"
    print("ROOM_CHOICES_OK")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
