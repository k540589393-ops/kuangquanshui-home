extends RefCounted

# Local origin at chin, forward +Z. The bow loops run along the temple.
const HAIR := Color("#5886da")
const TOP := Color("#729ae6")
const DEEP := Color("#405f9e")
const BLUE := Color("#5078bf")
const INK := Color("#254684")
const SKY := Color("#aecffa")
const SKIN := Color("#ffe2cb")
const PEACH := Color("#ffb596")
const PEARL := Color("#fff9f1")
const CREAM := Color("#ffe3ce")
const BOW := Color("#244990")
const DARK := Color("#162e63")
const RIB := Color("#345caa")


static func head(v: VoxelMeshBuilder) -> void:
	# A softly squared bob, trimmed above the collar.
	for y in range(1,55):
		var f := (y-20.0)/(35.0 if y>=20 else 23.0)
		var width := 34.5*pow(1.0-pow(absf(f),2.28),0.44)
		for x in range(-roundi(width),roundi(width)):
			var a := absf(x+0.5)/width
			var d := roundi(width*0.905*pow(1.0-pow(a,2.24),0.45))
			var shade := BLUE if y<32 else HAIR
			if y<9: shade=DEEP
			if y>48: shade=TOP
			if a>0.95: shade=shade.darkened(0.06)
			v.fill_box(x,y,-d-3,x,y,mini(12 if y<27 else 32,d-3),shade)
	for y in 31:
		var width := mini(25,roundi(9+16*sqrt(1.0-pow(1.0-minf(y/14.0,1.0),2))))
		for x in range(-width,width):
			var a := maxi(x,-x-1)
			var z := 23-maxi(a-18,0)/2-maxi(0,3-y)
			v.fill_box(x,y,3,x,y,z-1,SKIN if y>0 and a<=21 else Color("#ffccb1"))
	for s in [-1,1]:
		# Ear rims and the little inward curl below the cheek.
		for j in 9:
			var r := 3 if j in [0,8] else 5
			v.fill_box(27*s,j+8,11-r,32*s,j+8,11+r,SKIN)
			if j>=2 and j<=6:
				v.fill_box(32*s,j+8,9,33*s,j+8,12,PEACH)
		_lock(v,[Vector4(20,46,10,4),Vector4(26,35,15,6),Vector4(28,21,16,6),Vector4(26,10,17,4),Vector4(24,3,17,4),Vector4(20,-3,16,1)],BLUE,s)
		_lock(v,[Vector4(15,48,17,4),Vector4(23,37,19,7),Vector4(26,24,20,7),Vector4(24,13,22,5),Vector4(22,7,23,3),Vector4(20,4,23,1)],HAIR,s)
		_lock(v,[Vector4(11,47,15,6),Vector4(19,36,22,7),Vector4(21,24,24,6),Vector4(23,18,24,4),Vector4(22,11,24,1)],HAIR,s)
	_lock(v,[Vector4(-5,48,13,6),Vector4(-10,38,22,8),Vector4(-12,30,25,8),Vector4(-15,23,26,6),Vector4(-20,19,25,1)],HAIR,1)
	_lock(v,[Vector4(5,48,14,6),Vector4(11,37,22,7),Vector4(13,30,25,7),Vector4(14,25,25,5),Vector4(18,20,24,1)],HAIR,1)
	_lock(v,[Vector4(0,47,16,6),Vector4(1,39,23,9),Vector4(2,31,26,10),Vector4(3,24,27,9),Vector4(1,22,27,6),Vector4(-3,19,26,3)],Color("#638bda"),1)
	_band(v)


static func _lock(v:VoxelMeshBuilder,points:Array,tint:Color,s:int) -> void:
	for n in range(1,points.size()):
		var p:Vector4=points[n-1]
		var q:Vector4=points[n]
		for y in range(int(p.y),int(q.y)-1,-1):
			var at:=p.lerp(q,inverse_lerp(p.y,q.y,y))
			var radius:=roundi(at.w)
			for j in range(-radius,radius+1):
				var x: int=(roundi(at.x)+j)*s-int(s<0)
				var z:=roundi(at.z)
				var d:=roundi(1+0.46*sqrt(pow(at.w+0.5,2)-j*j)) if absf(j)<=at.w+0.5 else 1
				var c:=tint
				if j==radius or j==-radius: c=c.darkened(0.105)
				if y<11: c=c.lerp(DEEP,0.23)
				if y>=36 and j>0: c=c.lightened(0.05)
				v.fill_box(x,y,z-d-2,x,y,z+d,c)
				var a:=maxi(x,-x-1)
				var glint:=32-a/10
				if a in [11,12,13,14,16,17,18,19,25,26] and y>=glint and y<glint+(2 if a%4==0 else 3):
					v.fill_box(x,y,z+d-2,x,y,z+d,PEARL if a in [12,13,14,18] else SKY)


static func _band(v:VoxelMeshBuilder) -> void:
	# Nine individually gathered folds around an arched cotton band.
	for i in range(-45,46):
		var theta:=i*0.0285
		var phase:=posmod(i+5,10)
		var radius:=32.0+(0.0 if phase in [0,9] else (3.0 if phase in [1,8] else 5.0))
		for j in range(25,int(radius)):
			var x:=roundi(sin(theta)*j)
			var y:=roundi(26+cos(theta)*j)
			var z:=roundi(13+3*cos(theta))+int(phase in [3,4,5])
			var shade:=PEARL if phase>1 and phase<9 else CREAM
			v.fill_box(x-1,y-1,z-11,x,y,z,shade if j>26 else Color("#ebc6af"))
			if j==int(radius)-1:
				v.fill_box(x-1,y,z-8,x,y,z,PEARL)


static func ear(v:VoxelMeshBuilder,s:int)->void:
	for k in [-1,1]:
		for i in range(2,17):
			var z:int=i*k
			var r:=3+i/3-int(i==16)
			var x:=roundi(2.0*sin(i*0.23))+3+i/3
			v.fill_box(s*(x-5),-r,z,s*(x+3),r,z,DARK)
			v.fill_box(s*(x-4),-r+1,z,s*(x+3),r-1,z,BOW)
			v.fill_box(s*(x+3),0,z,s*(x+4),r-1,z,RIB if i>5 else BOW)
			if i>=7 and i<13: v.fill_box(s*x,r-1,z,s*(x+1),r,z,DARK)
		for j in 22:
			var z:int=roundi(k*(2+j*0.4)-j*0.32)
			var x:=roundi(5*sin(j*0.115))+j/4
			v.fill_box((x-2)*s,-j-3,z-4,(x+3)*s,-j-3,z+4,INK if k<0 else BOW)
			if j<20: v.set_voxel((x+2)*s,-j-3,z+3,RIB)
	v.fill_box(-s,-4,-3,7*s,4,3,DARK)
	v.fill_box(3*s,-3,-3,8*s,3,3,BOW)
	v.fill_box(5*s,2,-2,8*s,3,2,RIB)


static func tuft(v:VoxelMeshBuilder)->void:
	for i in 26:
		var t:=i/25.0
		var x:=roundi(-6+6*cos(PI*t))
		var y:=roundi(-1+8*sin(PI*t)+3*t)
		var w:=2 if i<15 else 1
		v.fill_box(x-w,y-w,-4,x+w,y+w,-1,BLUE if i<6 else HAIR)
		v.fill_box(x-w,y+w,-4,x+w,y+w,-1,TOP)


static func back(v:VoxelMeshBuilder)->void:
	for s in [-1,1]:
		for j in 4:
			var x:=4+j*7
			var z:=-29+j*j*1.7
			_lock(v,[Vector4(x,24,z,6),Vector4(x+1,14,z,6),Vector4(x+1,4,z+3,5),Vector4(x,-3+j%2,z+5,3),Vector4(x-2,-5+j%2,z+6,1)],BLUE if j%2==1 else DEEP,s)
