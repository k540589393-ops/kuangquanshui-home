extends RefCounted

## A verified pair of numbers, never executable code. All effects are committed
## together with the plant in the existing object ledger.
const Garden := preload("garden.gd")
const H := 3600
const LABELS := {"trial_drip":"试调滴灌器","verify_drip":"检查滴灌试验","install_drip":"装上滴灌器",
	"fill_drip":"给滴灌瓶加水","enable_drip":"打开滴灌阀","stop_drip":"关上滴灌阀",
	"repair_drip":"检修滴灌器","remove_drip":"卸下滴灌器"}


static func _range(v,lo:int,hi:int) -> bool:
	return typeof(v) in [TYPE_INT,TYPE_FLOAT] and is_finite(v) and v==int(v) and v>=lo and v<=hi


static func _valid_spec(spec) -> bool:
	return spec is Array and spec.size()==2 and _range(spec[0],0,6) and _range(spec[1],12,24)


static func valid(d) -> bool:
	if not d is Dictionary: return false
	if d.is_empty(): return true
	for key in ["version","uid","plant","mount","source","last"]:
		if not d.get(key) is String or d[key].length()>128: return false
	return _valid_spec(d.get("spec")) and d.get("phase") in ["trial","verified","installed","enabled","fault"] \
			and d.get("report") is Dictionary and _range(d.get("water"),0,48*H) and _range(d.get("count"),0,10000000) \
			and not d.version.is_empty() and d.source.length()==16 and d.source.is_valid_hex_number(false)


static func _dose(spec:Array,moisture:int,tank:int) -> int:
	if moisture<0 or moisture>spec[0]*H or tank<=0: return 0
	return mini(tank,int(spec[1])*H)


static func _test(spec:Array) -> Dictionary:
	return {"dry":_dose(spec,0,48*H)/H,"full":_dose(spec,72*H,48*H),
			"empty":_dose(spec,0,0),"low":_dose(spec,0,H)/H,"repeat":_dose(spec,int(spec[1])*H,24*H)}


static func _passed(d:Dictionary) -> bool:
	var checks:=_test(d.spec)
	for key in checks:
		if d.report.get(key)!=checks[key]: return false
	return true


static func _fits(s:Dictionary,f:Dictionary,d:Dictionary) -> bool:
	var carry:Dictionary=s.get("small_tools",{}).get("pot",{})
	return s.garden.pots.get(d.uid,{}).get("id")==d.plant and f.get("uid")==d.uid and f.get("role")=="planter" \
			and f.get("mount")==d.mount and (carry.get("home")!=d.uid or carry.get("at")==d.uid)


static func change(s:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	if f.role!="planter": return false
	var d:Dictionary=s.get("dripper",{})
	if o.op=="trial_drip":
		var src:Dictionary=o.get("verified_source",{}) if o.get("verified_source") is Dictionary else {}
		if src.get("action")!="code_workspace" or not _valid_spec(src.get("drip")): return false
		if not d.is_empty() and (d.phase not in ["trial","verified"] or d.uid!=f.uid or o.get("version")!=d.version): return false
		d={"version":Crypto.new().generate_random_bytes(10).hex_encode(),"source":src.get("source_sha256"),
				"uid":f.uid,"plant":o.get("plant"),"mount":f.mount,"phase":"trial","count":0,
				"spec":src.drip,"report":_test(src.drip),"water":0,"last":""}
		if not valid(d) or not _fits(s,f,d): return false
		s.dripper=d
		return true
	if d.is_empty() or d.uid!=f.uid or o.get("version")!=d.version: return false
	if o.op=="remove_drip":
		if d.phase=="enabled": return false
		s.erase("dripper")
		return true
	if o.op=="stop_drip":
		if d.phase!="enabled": return false
		d.phase="installed"
		return true
	if o.op=="repair_drip":
		if d.phase!="fault": return false
		d.mount=f.mount
		if not _fits(s,f,d): return false
		d.report=_test(d.spec)
		d.phase="verified"
		return true
	if not _fits(s,f,d) or not _passed(d): return false
	match o.op:
		"verify_drip":
			if d.phase!="trial" or d.report.dry!=d.spec[1] or d.report.low!=1 or d.report.full+d.report.empty+d.report.repeat!=0: return false
			d.phase="verified"
		"install_drip":
			if d.phase!="verified": return false
			d.phase="installed"
		"fill_drip":
			if d.phase!="installed" or d.water>=48*H: return false
			d.water=48*H
		"enable_drip":
			if d.phase!="installed" or d.water<=0: return false
			d.phase="enabled"
		_: return false
	return true


static func deliver(s:Dictionary,places:Dictionary,now:int) -> bool:
	var d:Dictionary=s.get("dripper",{})
	if d.is_empty() or d.phase not in ["enabled","installed"]: return false
	if not _fits(s,places.get(d.uid,{}),d) or not _passed(d):
		d.phase="fault"
		return true
	if d.phase!="enabled": return false
	var pot:Dictionary=s.garden.pots[d.uid]
	if now<pot.since: return false
	var live:=Garden.state(pot,now)
	var amount:=_dose(d.spec,live.water,d.water)
	if amount<=0 or d.last==str(now): return false
	pot.merge({"age":live.age,"since":now,"water":live.water+amount},true)
	d.water-=amount
	d.count+=1
	d.last=str(now)
	if d.water==0: d.phase="installed"
	return true
