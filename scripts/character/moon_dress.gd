extends RefCounted

# Bell skirt in units of 1.373 m / 133. Front faces +Z.
const NAVY := Color("#232947")
const INK := Color("#171B34")
const MIDDLE := Color("#2C365B")
const FOLD := Color("#384776")
const GLASS := Color("#7299D2")
const WHITE := Color("#FFF7EE")
const SILK := Color("#F1E8E9")
const SHADOW := Color("#D5D3E5")
const STITCH := Color("#B3B3D2")
const PEACH := Color("#FFDDC9")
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
		var t := (46.0 - y) / 37.0
		var ease := t * (1.66 - 0.66*t)
		var width := 15 + roundi(19.0*ease)
		var depth := 11 + roundi(12.0*ease)
		for x in range(-width, width):
			var a := maxi(x, -1-x)
			var f := (a+0.5) / width
			var fold := roundi(49 * asin(f) / (PI*0.5)) % 8
			var rise := roundi(6.0*f*f)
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
			elif trim == 7:
				cloth = SHADOW if fold < 2 else SILK
			vb.fill_box(x,y,-z,x,y,z-1,cloth)

			# The half apron lies over the folds, with a continuous
			# raised scalloped trim and a whale embroidered on flat linen.
			var edge := 23 + int(a%5==4) + roundi(0.025*a*a)
			var apron := mini(19, 14+roundi((46-y)*0.45))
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
			vb.fill_box(x,y,z-1,x,y,front,linen)
			if x >= -8 and x < 8 and y >= 29 and y <= 38:
				var stitch: String = WHALE[38-y][x+8]
				if stitch != ".":
					var thread := GLASS if stitch == "c" else (INK if stitch == "i" else FOLD)
					vb.set_voxel(x,y,front+1,thread)
			if a == 10 and (y == 35 or y == 39):
				vb.set_voxel(x,y,front+1,GLASS)

	# Fitted bodice and pearl bib.
	for y in range(47, 64):
		var w := 14 + roundi(3.0*sin((y-47)*0.2))
		_band(vb,0,y,0,w,11,NAVY)
		var lace := 7 + (y-47)/3
		vb.fill_box(-lace,y,9,lace-1,y,11,WHITE)
		for s in [-1,1]:
			var x: int = s*lace - int(s < 0)
			vb.fill_box(x,y,6,x+2*s,y,12,SHADOW if y%4==0 else SILK)
			if y%4 != 0:
				vb.set_voxel(x+s,y,13,WHITE)
	for y in range(61,66):
		_band(vb,0,y,0,8-(y-61)/2,6,PEACH if y>=63 else WHITE)
	for y in range(45,48):
		_band(vb,0,y,0,16,13,INK if y==45 else MIDDLE)
		vb.fill_box(-12,y,12,11,y,14,NAVY if y!=47 else FOLD)
	vb.fill_box(-2,45,15,1,47,15,GOLD)
	vb.fill_box(-1,46,16,0,46,16,GLASS)

	# Satin neck bow with split tails. The wider rear sash sits below the
	# tied waist so the knot remains visible under long hair.
	for s in [-1,1]:
		for i in range(2,9):
			var x: int = s*i-int(s<0)
			var span := 1+i/3
			vb.fill_box(x,57-span,11,x,57+span,15,NAVY)
			vb.fill_box(x,57,16,x,57+span-1,16,MIDDLE)
			vb.set_voxel(x,57+span,16,FOLD)
			var end: int = s*(1+i/2)-int(s<0)
			vb.fill_box(end,57-i,11,end+2*s,57-i,13,MIDDLE if i<7 else NAVY)
		for i in range(2,14):
			var x: int = s*i-int(s<0)
			var span := 2+i/4
			vb.fill_box(x,46-span,-16,x,46+span,-9,SILK)
			vb.fill_box(x,45,-17,x,45+i/5,-16,SHADOW)
			var tip: int = s*(2+i/2)-int(s<0)
			vb.fill_box(tip,45-i,-16-i/3,tip+s*4,45-i,-12,SILK)
	vb.fill_box(-3,43,-18,2,48,-11,WHITE)
	vb.fill_box(-2,55,12,1,59,17,FOLD)
	vb.fill_box(-1,56,18,0,58,18,GOLD)
	vb.set_voxel(-1,58,19,WHITE)
	vb.set_voxel(0,57,19,GLASS)
	vb.fill_box(-1,50,12,0,51,12,GOLD)


static func arm(vb: VoxelMeshBuilder, side: int) -> void:
	# Gather at the shoulder, taper into an angled lace cuff, then a small
	# hand with the thumb facing the apron. Shoulder-local coordinates.
	for y in range(-24, 5):
		var drop := 4-y
		var x := side*mini(9,roundi(0.52*drop))
		var z := roundi(maxf(0,drop-6)*0.62)
		var w := mini(7,3+drop)
		var d := w
		var tone := MIDDLE if drop<=2 else NAVY
		if drop >= 9:
			w = 6 if drop<13 else 5
			d = w+1
			tone = INK if drop==10 else NAVY
		if drop >= 17:
			w = 6
			d = 6
			tone = MIDDLE if drop==17 else (SILK if drop==18 else INK)
		if drop >= 20:
			tone = SHADOW if drop==20 else WHITE
			d = 5
		if drop >= 23:
			w = 4 if drop<28 else 3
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
		if drop in [20,21,22]:
			for i in [-4,0,4]:
				vb.set_voxel(x+i,y+roundi((i+0.5)*0.42*side),z+d-1-int(i!=0)*2,SHADOW)
		if drop==19:
			vb.fill_box(x-1,y,z+d-1,x,y+1,z+d,GOLD)
		if drop in [24,25,26]:
			vb.fill_box(x-3*side,y-2,z,x-5*side,y-2,z+2,PEACH)


static func shoe(vb: VoxelMeshBuilder, side: int) -> void:
	for y in range(0,41):
		if y<7:
			var d := 9 if y < 5 else 7
			var tone := INK if y==0 else (MIDDLE if y==4 else NAVY)
			_band(vb,0,y,2,6 if y<6 else 5,d,tone)
		else:
			_band(vb,0,y,0,5 if y==8 else 4,5,WHITE if y==8 else SHADOW)
	vb.fill_box(-3,3,10,2,3,10,FOLD)
	vb.fill_box(-2,5,7,1,6,9,SILK)
	vb.fill_box(2*side,5,7,3*side,6,9,GOLD)
