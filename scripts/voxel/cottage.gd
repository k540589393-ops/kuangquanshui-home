extends RefCounted
## Reliefs on the non-navigable shell. No items, state or collision bodies.
const DARK := Color("#603826")
const OAK := Color("#A65E33")
const HONEY := Color("#D6934B")
const BRASS := Color("#F6BA55")
const IVORY := Color("#FFF1CD")
const SEA := Color("#226269")
const LEAF := Color("#608552")
const JADE := Color("#398479")
const BLUE := Color("#416998")


static func entry(v, s: int, c: float, leaf = null) -> void:
	if leaf==null: leaf=v
	# Paneled door, raised jambs and warm brass hardware. Local +Z faces in.
	v.face(c-.77,0,.105,c+.77,2.39,.17,s,DARK)
	leaf.face(c-.61,.02,.17,c+.61,2.23,.194,s,SEA.darkened(.24))
	for i in 8:
		var x := c-.60+i*.15
		leaf.face(x,.05,.194,x+.145,2.22,.203,s,SEA.lightened(.017*(i%3)))
	for sign_x: int in [-1,1]:
		var x := c+.684*sign_x
		v.face(x-.074,0,.17,x+.074,2.34,.255,s,OAK)
		v.face(x-.048,.03,.255,x-.028,2.31,.265,s,HONEY)
		for h: float in [0.0,2.12]:
			v.face(x-.09,h,.18,x+.09,h+.165,.282,s,DARK)
			v.face(x-.094,h+.156,.18,x+.094,h+.186,.295,s,HONEY)
		x = c+.246*sign_x
		leaf.face(x-.205,.17,.203,x+.205,.780,.224,s,SEA.darkened(.28))
		leaf.face(x-.18,.198,.224,x+.18,.756,.236,s,JADE)
		leaf.face(x-.16,.225,.236,x+.16,.730,.242,s,SEA)
	v.face(c-.80,2.27,.18,c+.80,2.41,.29,s,OAK)
	v.face(c-.84,2.40,.12,c+.84,2.46,.32,s,HONEY)
	v.face(c-.61,.006,.17,c+.61,.052,.31,s,BRASS)
	# Arched six-pane transom with frosted sea glass.
	for i in 21:
		var x := c-.42+i*.04
		var h := 1.88+.21*sqrt(maxf(0,1.0-pow((i-10)/10.,2)))
		leaf.face(x,1.26,.203,x+.04,h,.228,s,DARK)
		if i in [0,20]: continue
		leaf.face(x,1.30,.228,x+.04,h-.045,.235,s,Color("#9AD5CC") if i%7 else IVORY)
		leaf.face(x,1.75,.235,x+.04,h-.045,.241,s,Color("#FFE7A3"))
		leaf.face(x,h-.052,.241,x+.04,h-.022,.26,s,BRASS)
	for x: float in [-.15,.15]:
		leaf.face(c+x-.018,1.28,.24,c+x+.018,2.013,.269,s,HONEY)
	leaf.face(c-.41,1.606,.241,c+.41,1.647,.273,s,HONEY)
	leaf.face(c-.44,1.24,.203,c+.44,1.30,.29,s,HONEY)
	# Letter slot, envelope seal, latch, handle and hinges.
	leaf.face(c-.31,.932,.203,c+.31,1.114,.249,s,DARK)
	leaf.face(c-.30,.958,.249,c+.30,1.105,.263,s,BRASS)
	leaf.face(c-.26,1.004,.263,c+.26,1.063,.275,s,DARK)
	leaf.face(c-.17,.930,.275,c+.17,1.045,.290,s,IVORY)
	for i in 5:
		for side: int in [-1,1]:
			var x := c+side*.032*i
			leaf.face(x-.017,.964+.014*i,.29,x+.017,.98+.014*i,.299,s,HONEY)
	leaf.face(c-.03,.937,.299,c+.03,.994,.317,s,Color("#CC5741"))
	leaf.face(c+.43,.82,.204,c+.55,1.12,.248,s,BRASS)
	leaf.face(c+.465,.88,.248,c+.51,.943,.257,s,DARK)
	leaf.face(c+.45,1.0,.248,c+.53,1.077,.349,s,OAK)
	leaf.face(c+.344,.995,.349,c+.54,1.072,.394,s,BRASS)
	for h: float in [.24,1.03,1.87]:
		v.face(c-.63,h,.204,c-.55,h+.17,.267,s,BRASS)


static func lantern(v, s: int, x: float) -> void:
	v.face(x-.055,1.82,.09,x+.055,2.15,.25,s,DARK)
	v.face(x-.13,1.89,.22,x+.13,2.08,.45,s,Color("#FFE6A0"))
	for i in 4:
		var w := .17-i*.037
		v.face(x-w,2.08+i*.04,.32-w,x+w,2.12+i*.04,.32+w,s,OAK if i<3 else BRASS)
	for a: float in [-.12,.12]:
		v.face(x+a-.012,1.88,.43,x+a+.012,2.09,.461,s,DARK)
	v.face(x-.146,1.85,.20,x+.146,1.90,.47,s,HONEY)


static func shelf(v, s: int, x: float) -> void:
	v.face(x-1.37,1.38,.087,x+1.37,1.48,.388,s,OAK)
	v.face(x-1.38,1.46,.09,x+1.38,1.50,.401,s,HONEY)
	for sign_x: int in [-1,1]:
		var u := x+sign_x*1.06
		v.face(u-.055,1.20,.09,u+.055,1.38,.27,s,DARK)
		v.face(u-.136,1.5,.14,u+.136,1.74,.36,s,IVORY)
		v.face(u-.156,1.68,.125,u+.156,1.73,.378,s,BLUE)
		for j in 10:
			var dx := sin(j*3.5)*.195
			var h := 1.72+sin(j*.314)*.235
			v.face(u+dx-.078,h,.24,u+dx+.08,h+.112,.34+.04*(j%3),s,LEAF if j%2 else JADE)
		for j in 7:
			var dx := sign_x*(.16+.032*(j%2))
			v.face(u+dx-.05,1.66-j*.095,.408,u+dx+.048,1.77-j*.095,.485,s,JADE if j%2 else LEAF)
	for j in 5:
		var u := x-.77+j*.098
		v.face(u,1.50,.14,u+.096,1.76+.06*(j%3),.345,s,[HONEY,BLUE,SEA,IVORY,OAK][j])
		v.face(u,1.58,.345,u+.095,1.604,.35,s,BRASS)
	v.face(x-.135,1.5,.12,x+.71,2.245,.22,s,DARK)
	v.face(x-.085,1.55,.22,x+.66,2.195,.235,s,IVORY)
	v.face(x-.04,1.59,.235,x+.614,2.156,.24,s,Color("#478187"))
	var pixels := ["...........",".##.....##.",".###...###.",".#########.","####...####","##.##.##.##","##.##.##.##","###.###.###",".###...###."]
	for j in pixels.size():
		for k in 11:
			if pixels[j][k]=="#":
				var u := x-.015+k*.055
				var h := 2.083-j*.055
				v.face(u,h,.24,u+.055,h+.055,.25,s,IVORY if j>=7 else Color("#FFB452"))


static func curtains(v, s: int, x: float) -> void:
	v.face(x-.96,2.31,.165,x+.96,2.36,.325,s,DARK)
	for sign_x: int in [-1,1]:
		for j in 12:
			var h := .946+j*.114
			var w := .11 + absf(j-4)*.034
			var u := x+sign_x*(.87-w*.40)
			v.face(u-w*.50,h,.224,u+w*.50,h+.115,.301,s,IVORY)
			v.face(u-w*.26,h,.301,u+w*.04,h+.115,.319,s,Color("#EBD4BB"))
			if j==4:
				v.face(u-.088,h,.22,u+.088,h+.09,.35,s,BLUE)


static func vine(v, s: int, x: float) -> void:
	v.face(x-.035,2.15,.12,x+.035,2.58,.21,s,DARK)
	v.face(x-.15,2.01,.10,x+.15,2.22,.36,s,HONEY)
	v.face(x-.17,2.17,.10,x+.17,2.24,.38,s,IVORY)
	for row in 3:
		for j in 6+row%2*4:
			var u := x-.16+.14*row+.056*sin(j*1.8)
			var h := 2.31-j*.094
			v.face(u-.066,h,.355,u+.062,h+.105,.436+(j%2)*.03,s,[JADE,LEAF,Color("#97B649")][(j+row)%3])
