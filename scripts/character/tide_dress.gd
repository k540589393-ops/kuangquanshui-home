extends RefCounted

# Bell skirt in units of 1.373 m / 133. Front faces +Z.
const NAVY := Color("#273968")
const INK := Color("#202c55")
const MIDDLE := Color("#354e87")
const FOLD := Color("#415d9b")
const GLASS := Color("#7299D2")
const WHITE := Color("#FFF7EE")
const SILK := Color("#fff0dd")
const SHADOW := Color("#ebcebd")
const STITCH := Color("#debda2")
const PEACH := Color("#ffcab3")
const GOLD := Color("#F3C886")
const WHALE := preload("res://scripts/character/whale_outfit.gd").WHALE

# A flat centre and softly bevelled corners on a horizontal band.
static func _band(vb: VoxelMeshBuilder, cx: int, y: int, z: int, w: int, d: int, tint: Color) -> void:
	for x in range(-w, w):
		var a := absf((x + 0.5) / w)
		var depth := maxi(1, roundi(d * pow(1.0 - pow(a, 2.5), 0.40)))
		vb.fill_box(cx + x, y, z - depth, cx + x, y, z + depth - 1, tint)


static func torso(vb: VoxelMeshBuilder) -> void:
	# Fold lines fan out from the gathered waist. The lace and satin trim
	# rise with the hem at the sides of the skirt.
	for y in range(9, 47):
		var y0:=y+10
		var t := (46.0 - y) / 37.0
		var ease := t * (1.38 - 0.38*t)
		var width := 15 + roundi(17.0*ease)
		var depth := 11 + roundi(10.0*ease)
		for x in range(-width, width):
			var a := maxi(x, -1-x)
			var f := (a+0.5) / width
			var fold := roundi(49 * asin(f) / (PI*0.5)) % 8
			var rise := roundi(2.0*f*f)
			var trim := y-9-rise
			if trim < 0 or (trim == 0 and fold in [0,1,7]):
				continue
			var z := roundi(depth*pow(1.0-f*f,0.47)) + int(fold in [3,4,5]) - int(fold == 0)
			var cloth := NAVY
			if fold < 2:
				cloth = INK
			elif fold == 4:
				cloth = FOLD
			elif fold in [3,5]:
				cloth = MIDDLE
			if trim < 5:
				cloth = SHADOW if fold in [0,1,7] else (WHITE if fold in [3,4] else SILK)
				if trim == 2 and fold == 4:
					cloth = STITCH
			elif trim == 5:
				cloth = INK
			vb.fill_box(x,y0,-z,x,y0,z-1,cloth)

			# The half apron lies over the folds, with a continuous
			# raised scalloped trim and a whale embroidered on flat linen.
			var edge := 18 + int(a%5==4) + roundi(0.016*a*a)
			var apron := mini(20, 14+roundi((46-y)*0.45))
			if y < edge or a >= apron:
				continue
			var front := depth+2-roundi(0.016*a*a)
			var frill := mini(y-edge,apron-a-1)
			var linen := WHITE
			if frill < 3:
				front += 1
				linen = SHADOW if (a+y/2)%4 == 0 else SILK
			elif frill == 3:
				linen = STITCH
			elif frill == 4:
				linen = SILK
			vb.fill_box(x,y0,z-1,x,y0,front,linen)
			if x >= -10 and x < 10 and y >= 24 and y <= 37:
				var stitch: String = WHALE[int((37-y)*10/14)][int((x+10)*16/20)]
				if stitch != ".":
					var thread := Color("#70b7e4") if stitch=="c" else Color("#2653a3")
					vb.fill_box(x,y0,front-1,x,y0,front+1,thread)
			if x in [-6,-5] and y in [28,29]:
				vb.fill_box(x,y0,front-1,x,y0,front+1,Color("#132246"))
	for y in range(56,75):
		var w:=15+roundi(2.0*sin((y-56)*0.17))
		_band(vb,0,y,0,w,12,NAVY)
		vb.fill_box(-10,y,9,9,y,12,WHITE)
		for side in [-1,1]:
			var x:int=side*(10+(y-56)/4)
			vb.fill_box(x,y,5,x+side*3,y,13,SHADOW if y%5==0 else SILK)
			if y%5!=0: vb.fill_box(x,y,12,x+side*2,y,14,WHITE)
	for y in range(72,77):
		_band(vb,0,y,0,8,6,PEACH if y>73 else WHITE)
	for y in range(54,59):
		_band(vb,0,y,0,16,14,SHADOW if y==54 else SILK)
	for side in [-1,1]:
		for i in range(2,16):
			var x:int=side*i
			var r:=2+i/3
			vb.fill_box(x,55-r,-19,x,55+r,-12,SILK)
			vb.fill_box(x,55,-20,x,55+r,-18,WHITE)
			vb.fill_box(x,55-i,-21-i/3,x+side*4,55-i,-13,WHITE if i<14 else SILK)
			if i<=8:
				vb.fill_box(x,69-i/3,12,x,70+i/3,16,MIDDLE)
	vb.fill_box(-3,52,-22,3,58,-15,WHITE)
	vb.fill_box(-2,67,14,2,71,17,NAVY)
	vb.fill_box(-1,68,18,0,69,18,GOLD)


static func arm(vb: VoxelMeshBuilder, side: int) -> void:
	# Gather at the shoulder, taper into an angled lace cuff, then a small
	# hand with the thumb facing the apron. Shoulder-local coordinates.
	for y in range(-25, 6):
		var drop := 4-y
		var x := side*mini(9,roundi(0.52*drop))
		var z := roundi(maxf(0,drop-6)*0.62)
		var w := mini(8,5+drop)
		var d := w
		var tone := MIDDLE if drop<=2 else NAVY
		if drop >= 9:
			w = 6 if drop<13 else 5
			d = w+1
			tone = INK if drop==10 else NAVY
		if drop >= 17:
			w = 6
			d = 6
			tone = SHADOW if drop==17 else Color("#90bfea")
		if drop >= 20:
			tone = Color("#458ac3") if drop==22 else Color("#99c9f0")
			d = 5
		if drop >= 23:
			w = 5 if drop<28 else 4
			d = w
			tone = PEACH
		if drop>=12:
			for dx in range(-w,w):
				var dy:=roundi((dx+0.5)*0.42*side)
				if drop<15: dy=roundi(dy*float(drop-12)/3.0)
				var depth:=maxi(1,roundi(d*sqrt(1.0-pow((dx+0.5)/w,2))))
				vb.fill_box(x+dx,y+dy,z-depth,x+dx,y+dy+int(drop<17),z+depth-1,tone)
		else:
			_band(vb,x,y,z,w,d,tone)
		if drop>=4 and drop<=10:
			vb.fill_box(x+side*2,y,z+d-2,x+side*3,y,z+d-1,FOLD if drop<8 else MIDDLE)
		if drop==20:
			for i in [-4,0,4]:
				vb.set_voxel(x+i,y+roundi((i+0.5)*0.42*side),z+d-1-int(i!=0)*2,SHADOW)
		if drop==19:
			vb.fill_box(x-1,y-1,z+d-1,x+1,y+1,z+d,Color("#b47235"))
			vb.set_voxel(x,y,z+d+1,GOLD)
		if drop in [24,25,26]:
			vb.fill_box(x-3*side,y-2,z,x-6*side,y-2,z+2,PEACH)
		if drop==29:
			for finger in [-3,-1,1,3]:
				vb.fill_box(x+finger,y-1,z-1,x+finger+1,y,z+2,PEACH if finger!=3 else Color("#f9c8ad"))


static func shoe(vb:VoxelMeshBuilder,side:int)->void:
	for y in range(0,39):
		if y<8:
			var brown:=Color("#70432e") if y>=2 else Color("#422a26")
			_band(vb,0,y,2,7 if y<6 else 6,10 if y<6 else 7,brown)
		else:
			_band(vb,0,y,0,5,5,WHITE if y<18 else PEACH)
	_band(vb,0,17,0,6,6,SILK)
	vb.fill_box(-4,6,5,3,7,9,Color("#915938"))
	vb.fill_box(5*side,6,3,6*side,7,5,Color("#ae753e"))
