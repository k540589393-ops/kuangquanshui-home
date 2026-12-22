extends RefCounted

# Local y=0 sits on the chin. +Z looks at the viewer.
const INK := Color("#192344")
const SHADE := Color("#273462")
const DEEP := Color("#304075")
const SEA := Color("#3d508b")
const BLUE := Color("#485e9e")
const SHINE := Color("#6882bd")
const END := Color("#698bc1")
const SNOW := Color("#fff7ee")
const LACE := Color("#d4d4eb")
const SKIN := Color("#ffe4d4")

static func pair(v: VoxelMeshBuilder,s:int,a:int,y:int,z:int,b:int,h:int,d:int,color:Color)->void:
	var u := -1 if s<0 else 0
	v.fill_box(a*s+u,y,z,b*s+u,h,d,color)

# Horizontal section of a curled strand. Knots give x, y, depth centre, radius.
static func lock(v:VoxelMeshBuilder, k:Array, color:Color, thickness:float, side:=1, shine:=false, fade:=false) -> void:
	var u := -1 if side<0 else 0
	for n in range(1,k.size()):
		var p:Vector4=k[n-1]
		var q:Vector4=k[n]
		for y in range(roundi(p.y),roundi(q.y)-int(n==k.size()-1),-1):
			var t:=inverse_lerp(p.y,q.y,y)
			var f:=p.lerp(q,t)
			var x:=roundi(f.x)*side+u
			var z:=roundi(f.z)
			var r:=roundi(f.w)
			var depth:=maxi(1,roundi((r+0.8)*thickness))
			var mix:=smoothstep(7.0,43.0,-y)*0.90 if fade else 0.0
			var lit:=color.lerp(END,mix)
			for a in range(-r,r+1):
				var sample:=float(a)/float(r+0.58)
				var h:=maxi(1,roundi(sqrt(1.0-sample*sample)*depth))
				var dye:=lit
				if absi(a)==r or (absi(a)==r-1 and r>8 and a>0):
					dye=INK.lerp(DEEP,mix)
				elif a>r*0.52:
					dye=lit.darkened(0.11)
				elif a<0 and a> -r*0.7:
					dye=lit.lightened(0.048)
				var level:= 43 - roundi(sin((x+6.0)*0.13)*2.0)-absi(x)/10
				if shine and r>=4 and a>=-r+2 and a<=0 and abs(y-level)<2 and abs(a+2)<3:
					dye=SHINE if y>=level else BLUE
				if fade and r>=3 and y< -23 and a==-r+2 and (y+48)%17<12:
					dye=dye.lightened(0.13)
				v.fill_box(x+a,y,z-h,x+a,y,z+h,dye)

static func head(v:VoxelMeshBuilder) -> void:
	# Long curved crown around a flatter pixel expression area.
	for y in range(1,69):
		var f:=float(y-23)/(46.0 if y>=23 else 27.0)
		var w:=roundi(46*sqrt(1.0-f*f))
		var d:=roundi(37*sqrt(1.0-f*f))
		for x in range(-w,w):
			var a:=absf(x+0.5)/float(w)
			var h:=roundi(d*sqrt(1.0-a*a))
			var front:=h-3 if y>=36 else mini(20,h-3)
			var color:=DEEP if y>=10 else SHADE
			if y>37: color=SEA
			if y>=52: color=BLUE
			if a>0.9: color=color.darkened(0.17)
			v.fill_box(x,y,-h-3,x,y,front,color)
	for y in 38:
		var w:=mini(28,roundi(6.0+23.0*sqrt(1.0-pow(1.0-clampf(float(y)/21,0.0,1.0),2))))
		for x in range(-w,w):
			var a:=maxi(x,-1-x)
			var z:=28-maxi(0,a-22)/2-maxi(0,4-y)
			var color:=SKIN if a<23 and y<32 and y>0 else Color("#f4c5b6")
			v.fill_box(x,y,-5,x,y,z-1,color)
	for s in [-1,1]:
		lock(v,[Vector4(11,65,8,7),Vector4(24,57,13,10),Vector4(35,43,14,9),Vector4(38,30,12,7),Vector4(41,18,10,6),Vector4(38,7,9,5),Vector4(35,0,9,1)],DEEP,1.5,s)
		lock(v,[Vector4(6,66,8,6),Vector4(15,59,20,11),Vector4(24,48,24,12),Vector4(30,37,25,10),Vector4(35,22,23,8),Vector4(33,9,23,7),Vector4(28,2,22,5),Vector4(25,-3,21,3),Vector4(27,-6,20,1),Vector4(31,-7,20,0)],SEA,0.72,s,true)
		lock(v,[Vector4(10,62,16,5),Vector4(18,54,25,9),Vector4(24,42,29,9),Vector4(29,28,30,7),Vector4(28,20,31,5),Vector4(26,10,30,3),Vector4(24,6,29,1),Vector4(21,4,29,0)],DEEP,0.68,s,true)
		lock(v,[Vector4(5,64,18,5),Vector4(14,56,25,9),Vector4(18,44,30,9),Vector4(22,35,32,7),Vector4(25,27,33,5),Vector4(27,18,32,2),Vector4(26,14,32,0)],SEA,0.63,s,true)
	# One lock across the brow, with a second shorter offset tip.
	lock(v,[Vector4(-5,65,15,5),Vector4(-9,58,25,9),Vector4(-12,46,31,8),Vector4(-13,37,33,5),Vector4(-10,29,33,2),Vector4(-9,23,33,0)],DEEP,0.58,1,true)
	lock(v,[Vector4(3,66,14,4),Vector4(0,61,22,9),Vector4(-2,53,29,11),Vector4(-4,43,34,11),Vector4(-4,35,35,10),Vector4(-2,27,35,8),Vector4(-2,22,34,6),Vector4(0,18,33,4),Vector4(1,17,33,2),Vector4(0,15,33,0)],SEA,0.50,1,true)
	lock(v,[Vector4(8,59,26,2),Vector4(9,51,31,4),Vector4(9,43,34,4),Vector4(8,35,35,3),Vector4(5,26,35,2),Vector4(1,21,35,0)],BLUE,0.74,1,true)
	v.fill_box(-10,43,40,-9,45,40,Color("#93ace3"))
	v.fill_box(7,40,38,8,42,38,Color("#829dd3"))
	band(v)

static func band(v:VoxelMeshBuilder)->void:
	# Pearly gathered edge, set behind the fringe.
	for s in [-1,1]:
		for i in 44:
			var t:=(float(i)+0.5)/45.0
			var y:=roundi(23+43*sqrt(1.0-t*t))
			var z:=roundi(17+9*t*t)
			var m:=i%11
			var r:=roundi(sqrt(31.0-pow(m-5.0,2))*0.8)
			pair(v,s,i,y-5,z-10,i,y+r+4,z-2,LACE)
			pair(v,s,i,y,z-2,i,y+r+3,z,SNOW if m>0 and m<10 else LACE)
			pair(v,s,i,y-2,z,i,y,z+1,SHADE)
			if m in [1,8]:
				pair(v,s,i,y+1,z+1,i,y+3,z+1,LACE)
		pair(v,s,38,36,14,43,42,25,DEEP)
		pair(v,s,40,33,19,44,37,26,Color("#6685ad"))
		pair(v,s,41,36,24,42,37,27,SNOW)
		pair(v,s,40,35,26,43,35,27,Color("#91cfea"))
		pair(v,s,41,34,27,42,36,28,Color("#91cfea"))
		pair(v,s,41,35,29,41,36,29,SNOW)

static func ear(v:VoxelMeshBuilder,s:int)->void:
	for i in 21:
		var t:=float(i)/20.0
		var y:=roundi(-6.0*t-3*sin(PI*t))
		var z:=roundi(9.0*t*t)
		var r:=roundi(6*(1-t)+1.6*sin(PI*t))
		var d:=roundi(r*0.65)
		pair(v,s,i,y-r,z-d,i,y+r,z+d,INK)
		if r>=1:
			pair(v,s,i,y-r+1,z+d,i,y,z+d,LACE if i<5 else SNOW)
		if r>=3:
			pair(v,s,i,y+1,z+d,i,y+r-2,z+d,DEEP)
	pair(v,s,2,-3,5,5,2,6,Color("#416994"))
	pair(v,s,3,-1,6,4,1,7,Color("#7baac5"))
	pair(v,s,3,1,8,3,1,8,SNOW)
	pair(v,s,1,-3,7,4,-1,9,SHADE)
	pair(v,s,2,-2,10,3,-1,10,Color("#6997be"))

static func tuft(v:VoxelMeshBuilder)->void:
	for i in 46:
		var t:=float(i)/45.0
		var x:=roundi(-1-23*t)
		var y:=roundi(1+11*sin(PI*t)-1.2*t)
		var z:=roundi(18+6*t)
		var w:=1 if i<38 else 0
		v.fill_box(x-w,y-w,z-1,x+w,y+w,z+1,INK)
		if i<41: v.fill_box(x,y,z+1,x,y+w,z+2,SHINE if i in range(13,24) else SEA)

static func back(v:VoxelMeshBuilder)->void:
	# Centre section lies well behind the sash. Stagger the wave crests.
	for s in [-1,1]:
		lock(v,[Vector4(8,49,-22,8),Vector4(12,35,-31,13),Vector4(11,13,-32,14),Vector4(10,-9,-28,14),Vector4(13,-27,-31,14),Vector4(13,-37,-33,11),Vector4(9,-42,-31,5),Vector4(8,-43,-30,1)],SHADE,0.71,s,false,true)
		lock(v,[Vector4(2,42,-31,3),Vector4(5,21,-39,9),Vector4(4,5,-39,9),Vector4(7,-11,-37,8),Vector4(5,-29,-39,8),Vector4(9,-39,-38,6),Vector4(14,-42,-36,2),Vector4(18,-43,-35,0)],DEEP,0.65,s,false,true)
		lock(v,[Vector4(16,50,-20,9),Vector4(23,30,-26,15),Vector4(26,12,-27,15),Vector4(26,-8,-27,17),Vector4(30,-25,-30,15),Vector4(28,-37,-31,11),Vector4(24,-44,-28,5),Vector4(26,-46,-26,1)],DEEP,0.68,s,false,true)
		lock(v,[Vector4(33,39,-8,6),Vector4(34,18,-12,11),Vector4(35,6,-14,12),Vector4(37,-6,-15,11),Vector4(38,-17,-14,10),Vector4(38,-30,-13,10),Vector4(38,-39,-16,11),Vector4(42,-44,-17,6),Vector4(47,-46,-18,1)],SHADE,1.03,s,false,true)
		lock(v,[Vector4(31,31,2,4),Vector4(36,10,-1,9),Vector4(33,0,-2,9),Vector4(34,-8,-3,10),Vector4(39,-21,-1,10),Vector4(38,-31,-1,9),Vector4(40,-41,1,7),Vector4(44,-45,2,4),Vector4(49,-46,3,0)],DEEP,0.86,s,false,true)
		lock(v,[Vector4(40,23,-6,5),Vector4(43,8,-6,5),Vector4(40,2,-6,4),Vector4(43,-6,-5,4),Vector4(46,-15,-4,5),Vector4(45,-23,-3,5),Vector4(42,-30,-1,6),Vector4(48,-35,-2,6),Vector4(54,-37,-2,4),Vector4(55,-39,-3,1)],SEA,0.96,s,false,true)
		lock(v,[Vector4(28,27,-19,4),Vector4(33,13,-22,10),Vector4(32,2,-26,11),Vector4(37,-13,-26,9),Vector4(36,-25,-26,8),Vector4(30,-32,-28,5),Vector4(32,-37,-28,1)],SEA,0.88,s,false,true)
		lock(v,[Vector4(26,12,4,4),Vector4(31,2,6,7),Vector4(28,-5,8,6),Vector4(24,-9,8,4),Vector4(24,-15,7,2),Vector4(28,-17,7,0)],DEEP,0.77,s,false,true)
		# Narrow floating curl, linked at its upper end.
		lock(v,[Vector4(43,12,2,2),Vector4(48,5,2,2),Vector4(54,-3,3,2),Vector4(55,-7,3,2),Vector4(54,-10,3,1),Vector4(51,-13,3,1),Vector4(47,-14,3,0)],SHADE,0.9,s)
		lock(v,[Vector4(46,-10,0,2),Vector4(52,-16,1,2),Vector4(56,-19,1,2),Vector4(57,-23,1,1),Vector4(56,-26,2,2),Vector4(53,-29,2,2),Vector4(48,-31,2,1),Vector4(46,-32,2,0)],DEEP,1.0,s,false,true)
		for i in 13:
			var x:=42+i
			var y:=-42+roundi(0.165*(i-4)*(i-4))
			var w:=maxi(1,4-i/4)
			pair(v,s,x,y-w,1,x,y+w,4,BLUE if i>8 else END)
			pair(v,s,x,y-w,4,x,y-w,5,DEEP if i>8 else SEA)
