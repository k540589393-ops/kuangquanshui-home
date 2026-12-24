"""Physical affordances only. All scripts and layouts live in disposable roots."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"brain"))
import mac_workspace
from studio import daily_context, workshop
from check_surface_table import CODE


class Tables(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name).resolve()
        self.layout={"room_id":"studio","grid_size":[6,5],"items":[
            dict(id="shelf",type="custom",grid=[2,2],footprint=[1,1],interact_cell=[2,1])]}
        self.live=dict(active_room_id="studio",character_grid=[0,1])
        self.objects={"fixtures":[dict(uid="island",room_id="studio",item_id="shelf",name="PRIVATE")],
                      "keepsakes":{"free":{"island":[2]}}}

    def view(self):
        return daily_context.surface_view(self.layout,self.live,self.objects)

    def test_support(self):
        for i,code in enumerate([CODE.splitlines()[-1],CODE+"\nclear(5,6,5,5,6,5)",CODE+"\nvoxel(0,12,0,'#223344')"]):
            with self.assertRaises(ValueError):
                workshop.make(self.base,dict(design_id="bad"+str(i),purpose="table",code=code),"now")
        workshop.make(self.base,dict(design_id="island",purpose="table",code=CODE),"now")

    def test_walkable_distance(self):
        self.assertEqual(self.view()["nearby_free"],1)
        self.objects["keepsakes"]["free"]["island"]=[]
        self.assertEqual(self.view()["nearby_free"],0)
        self.objects["keepsakes"]["free"]["island"]=[2]
        self.layout["items"].append(dict(id="pillar",type="custom",grid=[1,1],footprint=[1,1],walkable=False))
        self.assertEqual(self.view()["nearby_free"],0)
        self.assertEqual(self.view()["surfaces"][0]["steps"],4)
        self.live["silent_mode"]={"active":True}
        self.assertIsNone(self.view())

    def test_snapshot_only_when_explicit(self):
        mac_workspace.workspace_write("workspace/room.py",
            "import os,json\ns=os.getenv('KQS_SURFACES')\nassert not s or 'PRIVATE' not in s\nprint(json.loads(s)['nearby_free'] if s else 'none')",root=self.base)
        for args,want in [({},"none"),({"surfaces":self.view()},"1"),({},"none")]:
            r=mac_workspace.workspace_run(["python3","room.py"],root=self.base,**args)
            self.assertTrue(r["ok"],r)
            self.assertEqual(r["stdout"].strip(),want)
