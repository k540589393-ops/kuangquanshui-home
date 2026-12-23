extends RefCounted
# One cell is three units. Shape the silhouette with clumps, not strands.
const FOX:=Color("#7297e0")
const LIGHT:=Color("#87acef")
const BLUE:=Color("#597ec7")
const SHADE:=Color("#405f9d")
const DEEP:=Color("#30457f")
const NAVY:=Color("#223d86")
const BOW:=Color("#294e9d")
const SKIN:=Color("#ffdec9")
const EAR:=Color("#ffb8a0")
const LACE:=Color("#fff9f5")
const LINING:=Color("#efd9d7")


static func block(v:VoxelMeshBuilder,x:int,y:int,z:int,w:int,h:int,d:int,c:Color)->void:
	v.fill_box(3*x,y*3,z*3-1,3*(x+w)-1,(y+h)*3-1,(z+d)*3-2,c)


static func head(v:VoxelMeshBuilder)->void:
	# Round crown with a flatter cheek and a short, scooped nape.
	for y in 19:
		var r:= [7,9,10,11,11,11,11,11,11,11,11,11,11,10,10,9,8,7,5][y] as int
		for x in range(-r,r):
			var depth:=roundi((r-0.5)*pow(1.0-pow(absf(x+0.5)/r,2.5),0.4))
			var front:=depth-1 if y>10 else mini(3,depth-1)
			block(v,x,y,-depth-1,1,1,depth+1+front,FOX if y>13 else (BLUE if y>4 else SHADE))
	block(v,-5,0,1,10,1,7,SKIN)
	block(v,-7,1,1,14,10,7,SKIN)
	block(v,-8,2,1,16,9,5,SKIN)
	for s in [-1,1]:
		block(v,9 if s>0 else -11,3,3,2,4,3,SKIN)
		block(v,10 if s>0 else -11,4,5,1,2,1,EAR)
		# Side locks, with inward tips and a piece behind the ear.
		for b in [[7,1,5,2,9,3],[8,2,4,2,7,3],[6,0,6,2,2,2],[9,4,1,2,6,2],[10,3,-3,2,6,4],[11,4,-6,2,3,5]]:
			block(v,b[0] if s>0 else -b[0]-b[3],b[1],b[2],b[3],b[4],b[5],BLUE if b[0]<10 else SHADE)
		for b in [[5,11,6,4,3,3],[7,9,6,3,3,3],[8,8,5,3,4,3],[9,7,4,3,3,3]]:
			block(v,b[0] if s>0 else -b[0]-b[3],b[1],b[2],b[3],b[4],b[5],FOX)
	# Three deliberate steps in each of the fringe locks.
	for b in [[-7,9,7,4,5,3],[-7,7,8,2,3,2],[-6,10,8,3,4,3],[-5,12,7,4,4,3],
			[3,10,7,4,4,3],[4,9,8,3,3,3],[5,7,8,3,4,2],[7,7,8,2,3,2],
			[-3,12,7,6,4,3],[-2,10,9,5,5,2],[-2,8,10,5,5,2],[-1,7,10,3,1,2],[0,6,10,1,1,1]]:
		block(v,b[0],b[1],b[2],b[3],b[4],b[5],LIGHT if b[1]>=12 else FOX)
	band(v)


static func band(v:VoxelMeshBuilder)->void:
	# Large white cotton gathers arcing from temple to temple.
	for i in range(-4,5):
		var theta:=i*0.314
		var x:=roundi(11*sin(theta))
		var y:=roundi(8+11*cos(theta))
		var z:=5-int(abs(i)>2)
		block(v,x-2,y-2,z-2,4,3,4,LINING)
		block(v,x-2,y-1,z-1,4,3,3,LACE)
		block(v,x-1,y+1,z-1,2,2,2,LACE)
		block(v,x-1,y-1,z+2,2,2,1,LACE)


static func back(v:VoxelMeshBuilder)->void:
	# Rounded undercut, short enough to clear the collar in a seated pose.
	for x in range(-10,10):
		var a:=maxi(x,-x-1)
		var z:=-11+roundi(a*a*0.066)
		var y:=a/4-1+int(a%4==0)
		block(v,x,y,z,1,6,4,SHADE if a%4==0 else BLUE)


static func tuft(v:VoxelMeshBuilder)->void:
	# Back knot follows the head. Each loop moves independently on an ear joint.
	v.fill_box(-7,-12,-29,7,1,-17,DEEP)
	v.fill_box(-5,-10,-30,5,1,-16,NAVY)


static func ear(v:VoxelMeshBuilder,s:int)->void:
	for i in 10:
		var x:=3*i*s
		var h:=6+mini(i,7)-maxi(i-7,0)*2
		var y:=roundi(0.9*i)
		var z:=-roundi(0.38*i)
		v.fill_box(x,y-h,z-5,x+s*3,y+h,z+4,NAVY)
		v.fill_box(x,y,z-4,x+s*3,y+h,z+5,BOW)
		if i>3 and i<8: v.fill_box(x,y+2,z+5,x+s*3,y+5,z+6,DEEP)
	for i in 15:
		var x: int=s*(4+4*(i/2))
		v.fill_box(x,-i*2,-7,x+12*s,-i*2+4,1,DEEP if i>11 else NAVY)
