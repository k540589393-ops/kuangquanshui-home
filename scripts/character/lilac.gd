extends RefCounted

# +Z is the front. The waist bow is on the wearer's right, the pocket on her left.
const Linen := preload("tide_dress.gd")
const Bob := preload("studio_bob.gd")
const VIOLET := Color("#aca6e3")
const INK := Color("#716bae")
const PEARL := Color("#fff4df")
const NAVY := Color("#292b54")
const SEA := Color("#78cbbb")
const SKIN := Color("#ffdec9")


static func head(v:VoxelMeshBuilder) -> void:
	# The back rises at the nape. The front panels curl in towards the jaw.
	for y in range(2,56):
		var t:=maxf(0,(y-29.0)/27)
		var width:=roundi(34*sqrt(1-t*t))-maxi(0,9-y)/3
		for x in range(-width,width):
			var a:=absf(x+0.5)/width
			var d:=roundi((31.0-14*t*t)*pow(1-a*a,0.36))
			var shade:=NAVY.lerp(Color("#595780"),clampf((y-6.0)/55,0,1))
			if y>=6 or a>.69:
				v.fill_box(x,y,-d-3,x,y,d if y>=30 else 9,shade)
	for y in 32:
		var w:=mini(25,14+2*y)
		v.fill_box(-w,y,1,w-1,y,22,SKIN)
	for s:int in [-1,1]:
		for i in range(0,36,3):
			var x:=25-maxi(0,12-i)/3
			var z:=22-maxi(0,12-i)/4
			v.fill_box(s*x,i,5,s*(x+7),i+2,z,Color("#373560") if i>6 else NAVY)
			v.fill_box(s*(x+5),i,0,s*(x+9),i+2,z-7,Color("#323258"))
	for n in 6:
		var x:=-27+n*9
		var z:=[26,29,30,30,29,26][n] as int
		v.fill_box(x,27,14,x+8,39,z,Color("#42416e") if n%2 else Color("#494574"))
		v.fill_box(x,39,12,x+8,44,z-3,Color("#524f7d"))
		v.fill_box(x,27,z-2,x+1,32,z,NAVY)
	Bob.band(v)


static func back(v:VoxelMeshBuilder) -> void:
	for x in range(-24,24):
		var z:=-33+roundi(x*x*.018)
		v.fill_box(x,6,z,x,20,z+5,NAVY)


static func torso(v:VoxelMeshBuilder) -> void:
	for y in range(14,71):
		var fall:=clampf((51.0-y)/37,0,1)
		var w:=roundi(16+13*fall+2*sin(clampf((y-51.0)/18,0,1)*PI))
		var d:=roundi(12+9*fall)
		for x in range(-w,w):
			var f:=absf(x+.5)/w
			var z:=maxi(3,roundi(d*pow(1-f*f,.39)))
			var tone:=VIOLET.darkened(.09 if (x+36)%9<2 else .0)
			if y<17: tone=PEARL
			elif y in [49,50,51]: tone=INK
			v.fill_box(x,y,-z,x,y,z,tone)
			if y>53:
				var seam:=roundi((y-53)*1.58-14)
				if y>=62 and abs(x)<=y-61: v.fill_box(x,y,z,x,y,z+1,PEARL)
				if abs(x-seam)<=2: v.fill_box(x,y,z,x,y,z+2,PEARL)
	Linen._band(v,0,71,0,10,8,PEARL)
	Linen._band(v,0,72,0,8,7,SKIN)
	Linen._band(v,0,73,0,8,7,SKIN)
	v.fill_box(3,25,13,21,39,19,INK)
	v.fill_box(4,26,18,20,38,20,Color("#bbb6eb"))
	for y in 10:
		for x in 16:
			var c:String=Linen.WHALE[y][x]
			if c!=".": v.set_voxel(x+4,36-y,21,{"b":Color("#588cd1"),"i":NAVY,"c":PEARL}[c])
	for s:int in [-1,1]:
		for i in range(2,10):
			v.fill_box(-14+s*i,49-i/3,9,-14+s*i,51+i/3,16,INK if i==9 else VIOLET)
			v.fill_box(-14+s*(i/2),48-i,11,-12+s*(i/2),48-i,16,Color("#9188cf"))
	v.fill_box(-16,48,13,-12,52,18,Color("#cfcbf6"))


static func arm(v:VoxelMeshBuilder,side:int) -> void:
	for y in range(-25,7):
		var drop:=5-y
		var x:=side*mini(9,roundi(.53*drop))
		var z:=roundi(maxf(0,drop-6)*.59)
		var w:=5
		var tone:=SKIN
		if drop<16:
			w=roundi(6+3*sin(PI*clampf(drop/15.0,0,1)))
			tone=Color("#ecd7bf") if drop in [13,15] else PEARL
		if y<=-24: w=4
		Linen._band(v,x,y,z,w,w,tone)
		if drop in [25,26]: v.fill_box(x-side*4,y,z,x-side*6,y+1,z+3,SKIN)


static func shoe(v:VoxelMeshBuilder) -> void:
	for y in 41:
		if y<8:
			Linen._band(v,0,y,2,7 if y<6 else 6,10 if y<6 else 7,NAVY if y>1 else Color("#191934"))
		else:
			Linen._band(v,0,y,0,5,5,SKIN)


static func strap(v:VoxelMeshBuilder,side:int) -> void:
	for y in range(9,13):
		Linen._band(v,0,y,0,6,6,SEA)
	v.fill_box(side*5,8,-3,side*7,13,2,PEARL)
	v.fill_box(side*7,10,-1,side*7,11,0,SEA)
