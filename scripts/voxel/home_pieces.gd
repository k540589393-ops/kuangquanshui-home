extends RefCounted

const OAK:="#aa5f33"
const MAPLE:="#e3a059"
const HONEY:="#ffca78"
const CREAM:="#fff1ce"
const JADE:="#3d8f89"
const MINT:="#7fd1bc"
const SKY:="#6ba4d6"
const INK:="#265660"
const COLORS:={"海沫":"#9ae0df","琥珀":"#ffc159","奶白":CREAM,"浅紫":"#c5b6fc"}

static func group(parent:Node3D,id:String,at:Vector3) -> Node3D:
	var root:=Node3D.new()
	root.name=id
	root.position=at
	parent.add_child(root)
	return root


static func box(root:Node3D,at:Vector3,dims:Vector3,tint:String,id:="",energy:=0.) -> MeshInstance3D:
	var node:=MeshInstance3D.new()
	var shape:=BoxMesh.new()
	shape.size=dims
	node.mesh=shape
	var mat:=StandardMaterial3D.new()
	mat.albedo_color=Color(tint)
	if energy>0:
		mat.emission_enabled=true
		mat.emission=Color(tint)
		mat.emission_energy_multiplier=energy
	mat.roughness=.82
	node.material_override=mat
	if id!="": node.name=id
	node.position=at
	root.add_child(node)
	return node


static func beam(root:Node3D,start:Vector3,end:Vector3,width:float,tint:String,id:="") -> MeshInstance3D:
	var node:=box(root,(start+end)/2,Vector3(width,start.distance_to(end),width),tint,id)
	node.quaternion=Quaternion(Vector3.UP,start.direction_to(end))
	return node


static func pendant(root:Node3D,state:Dictionary) -> void:
	var shade:=group(root,"Shade",Vector3(.54,2.05,.45))
	var mixed:=Color.BLACK
	for i in 6:
		var face:=group(shade,"Panel"+str(i+1),Vector3.ZERO)
		face.rotation.y=i*TAU/6
		var tint:String=COLORS[state.panels[i]] if i<4 else CREAM
		mixed+=Color(tint)
		box(face,Vector3(0,0,.274),Vector3(.315,.23,.024),tint,"Glass",.36 if state.lit else 0.)
		for y:float in [-.135,.135]:
			box(face,Vector3(0,y,.274),Vector3(.35,.048,.05),MAPLE)
			box(face,Vector3(.161,y,.274),Vector3(.053,.064,.063),HONEY)
		box(face,Vector3(.158,0,.274),Vector3(.035,.25,.035),INK)
		beam(face,Vector3.ZERO,Vector3(.158,0,.274),.026,JADE)
	beam(shade,Vector3.ZERO,Vector3.UP*.48,.042,MAPLE)
	box(shade,Vector3.UP*.48,Vector3(.19,.06,.19),HONEY)
	box(shade,Vector3(0,-.115,0),Vector3(.123,.19,.123),CREAM,"Core",1.25 if state.lit else 0.)
	var light:=OmniLight3D.new()
	light.name="Glow"
	light.light_color=Color(mixed.r/6,mixed.g/6,mixed.b/6)
	light.light_energy=1.55 if state.lit else 0.
	light.omni_range=3.
	light.position=Vector3.DOWN*.23
	shade.add_child(light)
	# A pull switch on the rail stays accessible from the sofa aisle.
	beam(root,Vector3(.24,2.04,.48),Vector3(.12,.754,.88),.012,OAK,"Cord")
	box(root,Vector3(.12,.718,.88),Vector3(.085,.11,.075),HONEY,"Grip")


const STORED:=Vector3(.815,0,.65)
const SEAT:=Vector3(.315,0,1.107)


static func soaking_foot(leg:Node3D) -> Node3D:
	var limb:=group(leg,"Soaking",Vector3.ZERO)
	var skin:="#ffdec9"
	box(limb,Vector3(0,-.088,0),Vector3(.082,.195,.091),skin)
	var knee:=group(limb,"Knee",Vector3(0,-.182,0))
	box(knee,Vector3(0,-.075,0),Vector3(.079,.17,.084),skin)
	var foot:=group(knee,"Foot",Vector3(0,-.167,0))
	box(foot,Vector3(0,0,.027),Vector3(.086,.062,.136),skin)
	return limb


static func bench(root:Node3D,w:float,h:float,d:float) -> void:
	box(root,Vector3.UP*(h-.024),Vector3(w,.048,d),MAPLE)
	for i in [-1,1]:
		for j in [-1,1]:
			box(root,Vector3(i*(w*.5-.04),h*.5,j*(d*.5-.04)),Vector3(.052,h,.052),OAK)


static func tub(root:Node3D,width:float,h:float,wood:bool) -> void:
	var side:=MAPLE if wood else JADE
	var rim:=HONEY if wood else MINT
	box(root,Vector3.ZERO,Vector3(width,.02,width),side)
	for i in 4:
		var edge:=group(root,"Edge"+str(i+1),Vector3.ZERO)
		edge.rotation.y=i*PI/2
		box(edge,Vector3(0,h*.5,width*.5),Vector3(width,h,.02),side)
		box(edge,Vector3(0,h,width*.5),Vector3(width+.028,.027,.035),rim)
		if wood:
			box(edge,Vector3(width*.5,h/2,width*.5),Vector3(.066,h+.028,.066),MAPLE)
			box(edge,Vector3(width*.5,h,width*.5),Vector3(.08,.048,.08),HONEY)
			for x:float in [-.12,0.,.12]:
				box(edge,Vector3(x,h/2,width*.5+.011),Vector3(.009,h-.03,.005),OAK)


static func bath(root:Node3D,s:Dictionary) -> void:
	var bath_base:=group(root,"Bath",Vector3(.315,0,.71))
	bench(bath_base,.5,.075,.5)
	tub(group(bath_base,"Frame",Vector3.UP*.08),.46,.147,true)
	var insert:=group(root,"Insert",Vector3(.315,.098,.71) if s.insert else Vector3(.795,.019,.63))
	tub(insert,.395,.132,false)
	if s.water:
		box(insert,Vector3.UP*.103,Vector3(.372,.009,.372),"#67ccda","Water")
		for i in 3:
			box(insert,Vector3(.069*(i-1),.109,.127-.086*i),Vector3(.073,.004,.013),"#bdfffa")
	var stool:=group(root,"Stool",STORED)
	bench(stool,.297,.223,.288)
	if not s.insert:
		stool.position.y=.163
		# The empty stool nests across the removed liner.
		for side in [-1,1]:
			box(stool,Vector3(.105*side,.01,0),Vector3(.048,.025,.37),OAK)
	for i in [-1,1]:
		box(stool,Vector3(.111*i,.084,0),Vector3(.028,.041,.205),MAPLE)
		for j in [-1,1]:
			box(stool,Vector3(i*.067,.248,j*.065),Vector3(.132,.053,.128),CREAM)
	var tray:=group(root,"Tray",Vector3(.812,0,.907))
	bench(tray,.298,.069,.138)
	box(tray,Vector3.UP*.121,Vector3(.22,.094,.102),CREAM)
	for i in [-1,1]:
		box(tray,Vector3(.09*i,.121,0),Vector3(.018,.098,.105),HONEY)
	group(root,"Grip",Vector3(.34,.23,.946))


const LINEN:=["奶油巾","小鲸布"]


static func bar_position(index:int) -> Vector3:
	return Vector3(.5,.924-index*.216,.667+index*.063)


static func textile(root:Node3D,index:int) -> void:
	var height:=.34 if index==0 else .241
	box(root,Vector3(0,-height/2,0),Vector3(.307,height,.029),CREAM)
	box(root,Vector3(0,-.012,-.037),Vector3(.307,.072,.092),CREAM)
	if index==0:
		for y:float in [-.255,-.294]:
			box(root,Vector3(0,y,.016),Vector3(.308,.019,.007),MAPLE)
		for x:float in [-.075,0.,.075]:
			box(root,Vector3(x,-.122,.016),Vector3(.006,.24,.006),"#f7dbb2")
	else:
		box(root,Vector3(0,-.12,.016),Vector3(.286,.21,.012),SKY)
		var glyph:=["      * *  ","       *   ","   ****    ","* ******   ","******* ** "," ****** *  ","  ******   ","           ","**  **  ** ","  **  **  *"]
		for y in glyph.size():
			for x in glyph[y].length():
				if glyph[y][x]=="*":
					box(root,Vector3((x-5)*.022,-.035-y*.018,.025),Vector3(.022,.018,.006),CREAM)
		box(root,Vector3(-.043,-.111,.03),Vector3(.015,.016,.005),INK)


static func rack(root:Node3D,s:Dictionary) -> void:
	var spread:=.047 if s.folded else .326
	for side in [-1,1]:
		var x:float=.5+.416*side
		for sign_z in [-1,1]:
			var foot:=Vector3(x,.04,.59+spread*sign_z)
			beam(root,foot,Vector3(x,1.126,.59),.076,MAPLE)
			box(root,foot,Vector3(.096,.08,.088),OAK)
		box(root,Vector3(x,1.127,.59),Vector3(.102,.104,.11),HONEY)
		box(root,Vector3(x+side*.055,1.127,.59),Vector3(.037,.068,.069),OAK)
	var top:=Vector3(.5,1.13,.59)
	box(root,top,Vector3(.8,.05,.05),JADE,"Top")
	if false in s.bars:
		for side in [-1,1]:
			box(root,Vector3(.5+.31*side,.101,.286),Vector3(.063,.204,.055),OAK)
	for i in 3:
		var at:=bar_position(i) if s.bars[i] else Vector3(.5,.056+i*.063,.286)
		box(root,at,Vector3(.81,.043,.043),JADE,"Bar"+str(i+1))
		for side in [-1,1]:
			box(root,at+Vector3(.348*side,0,0),Vector3(.029,.05,.05),MINT)
	var basket:=group(root,"Basket",Vector3(.514,0,.798))
	bench(basket,.632,.068,.277)
	for i in 3:
		for side in [-1,1]:
			box(basket,Vector3(0,.082+.048*i,side*.127),Vector3(.633,.042,.03),HONEY)
			box(basket,Vector3(.304*side,.082+.048*i,0),Vector3(.026,.042,.244),MAPLE)
	for i in 2:
		var slot:=int(s.linen[i])
		var x:=.324+i*.354
		if slot:
			var at:=bar_position(slot-1)
			textile(group(root,"Cloth"+str(i),Vector3(x,at.y,at.z+.062)),i)
		else:
			box(basket,Vector3(-.145+i*.285,.18,0),Vector3(.254,.112,.197),CREAM if i==0 else SKY,"Folded"+str(i))
		for k in (2 if i==0 else 1):
			var cx:=x+((k-.5)*.174 if i==0 else 0.)
			var clip:=Vector3(cx,.194,.947)
			if slot:
				var at:=bar_position(slot-1)
				clip=Vector3(cx,at.y,at.z+.086)
			box(root,clip,Vector3(.038,.103,.031),MAPLE,"Clip"+str(i*2+k))
			box(root,clip+Vector3(0,.013,.02),Vector3(.026,.023,.012),CREAM)
	group(root,"Grip",top)
