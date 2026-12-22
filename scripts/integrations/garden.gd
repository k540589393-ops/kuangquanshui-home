extends RefCounted

const Flowers := preload("res://scripts/voxel/flowers.gd")
const LABELS := {"plant_seed":"播下种子","water_plant":"浇花","plant_photo":"给花盆留影",
	"share_plant":"分享花照","hide_plant":"收回花照","study_plant":"看花照取色","clear_study":"收好花照"}
const SEEDS := ["金盏菊","波斯菊","矢车菊"]
const GIFTS := ["矢车菊","蓄水瓶"]
const PHASE := ["播种","发芽","长叶","花苞","开花"]
const TIMES := [0,3600*3,3600*10,3600*24,3600*48]
const HOUR := 3600


static func empty() -> Dictionary:
	return {"pots":{},"supply":{},"photos":{},"study":{}}


static func _number(v) -> bool:
	return typeof(v) in [TYPE_FLOAT,TYPE_INT] and is_finite(v) and v>=0 and int(v)==v and v<100000000000


static func valid(data) -> bool:
	if not data is Dictionary: return false
	for key in empty():
		if not data.get(key) is Dictionary: return false
	for uid in data.pots:
		var p=data.pots[uid]
		if not p is Dictionary or p.get("seed") not in SEEDS or not p.get("id") is String: return false
		for field in ["since","age","water"]:
			if not _number(p.get(field)): return false
		if p.age>TIMES.back() or p.water>72*HOUR: return false
	for uid in data.supply:
		if not data.supply[uid] is Dictionary: return false
		for k in data.supply[uid]:
			if k not in GIFTS or data.supply[uid][k]!=true: return false
	if data.photos.size()>96: return false
	for id in data.photos:
		var photo=data.photos[id]
		if not photo is Dictionary or not photo.get("shared") is bool or not _number(photo.get("at")): return false
		if photo.get("seed") not in SEEDS or photo.get("stage") not in PHASE or not photo.get("dry") is bool: return false
		for key in ["uid","plant","png"]:
			if not photo.get(key) is String or photo[key].is_empty(): return false
	for uid in data.study:
		if not data.photos.has(data.study[uid]): return false
	return true


static func state(p:Dictionary,now:int) -> Dictionary:
	if p.is_empty(): return {}
	# Only time with available water counts. A backward clock never adds water.
	var used:=clampi(now-int(p.since),0,int(p.water))
	var age:=mini(TIMES.back(),int(p.age)+used)
	var remaining:=int(p.water)-used
	var stage:=0
	while stage<4 and age>=TIMES[stage+1]: stage+=1
	return {"id":p.id,"seed":p.seed,"stage":PHASE[stage],"age":age,"water":remaining,
		"dry":remaining==0,"can_water":remaining<=12*HOUR,"next_in":0 if stage==4 else TIMES[stage+1]-age}


static func supply(data:Dictionary,uid:String,kind:String) -> bool:
	if kind not in GIFTS or data.supply.get(uid,{}).has(kind): return false
	if not data.supply.has(uid): data.supply[uid]={}
	data.supply[uid][kind]=true
	return true


static func pot(data:Dictionary,uid:String,now:int) -> Dictionary:
	var extras:Dictionary=data.supply.get(uid,{})
	return {"plant":state(data.pots.get(uid,{}),now),"seeds":SEEDS.duplicate() if extras.has(SEEDS[2]) else SEEDS.slice(0,2),
		"bottle":extras.has("蓄水瓶")}


static func _card(p:Dictionary) -> Dictionary:
	return {"uid":p.uid,"seed":p.seed,"stage":p.stage,"dry":p.dry,"plant":p.plant,
		"at":int(p.at),"shared":p.shared,"palette":Flowers.colors(p.seed,p.stage)}


static func context(data:Dictionary,places:Dictionary,now:int) -> Dictionary:
	var result:={"pots":{},"photos":{},"study":{}}
	for f in places.values():
		if f.role=="planter": result.pots[f.uid]=pot(data,f.uid,now)
		if f.role=="easel" and data.study.has(f.uid):
			var id:String=data.study[f.uid]
			var card:=_card(data.photos[id])
			card.id=id
			card.reference=Flowers.sketch_map(data.photos[id])
			result.study[f.uid]=card
	for id in data.photos: result.photos[id]=_card(data.photos[id])
	return result


static func guest(data:Dictionary,uid:String,now:int) -> Dictionary:
	var visible:=pot(data,uid,now)
	visible.photos=[]
	for p in data.photos.values():
		if p.uid==uid and p.shared:
			visible.photos.append({"seed":p.seed,"stage":p.stage,"at":int(p.at),"png":p.png})
	visible.photos.sort_custom(func(a,b): return a.at>b.at)
	return visible


static func change(data:Dictionary,f:Dictionary,o:Dictionary,now:int) -> bool:
	var uid:String=f.uid
	var photo:Dictionary=data.photos.get(o.get("photo"),{})
	if o.op=="share_plant":
		if f.role!="planter" or photo.get("uid")!=uid or photo.shared or o.get("share")!=true: return false
		photo.shared=true
		return true
	if o.get("share",false)!=false: return false
	if o.op=="study_plant":
		if f.role!="easel" or photo.is_empty() or data.study.get(uid)==o.photo: return false
		data.study[uid]=o.photo
		return true
	if o.op=="clear_study":
		if f.role!="easel" or photo.is_empty() or data.study.get(uid)!=o.photo: return false
		data.study.erase(uid)
		return true
	if f.role!="planter": return false
	if o.op=="hide_plant":
		if photo.get("uid")!=uid or not photo.shared: return false
		photo.shared=false
		return true
	var p:Dictionary=data.pots.get(uid,{})
	if not p.is_empty() and (now<int(p.since) or o.get("plant")!=p.id): return false
	var v:=state(p,now)
	match o.op:
		"plant_seed":
			if not v.is_empty() and (v.stage!="开花" or o.get("replace")!=true): return false
			if o.get("seed") not in pot(data,uid,now).seeds: return false
			if o.seed==SEEDS[2]: data.supply[uid].erase(SEEDS[2])
			data.pots[uid]={"seed":o.seed,"since":now,"age":0,"water":24*HOUR,"id":Crypto.new().generate_random_bytes(10).hex_encode()}
		"water_plant":
			if v.is_empty() or not v.can_water or o.get("source") not in ["清水","蓄水瓶"]: return false
			if o.source=="蓄水瓶":
				if not data.supply.get(uid,{}).has("蓄水瓶"): return false
				data.supply[uid].erase("蓄水瓶")
			p.age=v.age
			p.since=now
			p.water=(72 if o.source=="蓄水瓶" else 24)*HOUR
		"plant_photo":
			if v.is_empty() or o.get("stage")!=v.stage or data.photos.size()>=96: return false
			for old in data.photos.values():
				if old.plant==p.id and old.stage==v.stage and old.dry==v.dry: return false
			var id:=Crypto.new().generate_random_bytes(10).hex_encode()
			data.photos[id]={"uid":uid,"seed":p.seed,"plant":p.id,"at":now,"stage":v.stage,
				"dry":v.dry,"png":Flowers.photo(v),"shared":false}
		_: return false
	return true
