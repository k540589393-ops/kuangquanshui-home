extends Control

signal picked(cell: int)
const PIXELS := {
	"moon":["...wwww...","..wyyw....",".wyyw.....","wyyyw.....","wyyyw...w.","wyoyyw....",".wyoyyww.w","..wyyyyyw.","...wwwww.."],
	"cloud":["..........","...www....","..wbbbw...","..wbbbbww.",".wbbbbbbbw","wbbbbbbbbw","wbaabaabbw",".wwwwwwww.",".........."],
	"cat":[".ww....ww.",".wow..wow.",".woywwyow.","woyyoyyyow","woyyyyyyow","wykyyykyyw","wyppwwppyw",".wwwwwwww.",".........."],
	"fish":["..........","...www....","..wooyw..w",".woyyyywwy","woykyyywoo",".woyyyywwy","..wooyw..w","...www....",".........."],
	"bloom":["...www....","..wpppw...",".wwpppwww.","wpppyypppw","wpppyypppw",".wwpppwww.","..wpppw...","...www....",".........."],
	"heart":["..........",".www..www.","wpppwwpppw","wpwppppppw","wppppppppw",".wppppppw.","..wppppw..","...wppw...","....ww...."]}
const INK := {"w":"#fffdf1","y":"#ffd260","p":"#ff7986","o":"#f78845","b":"#b1e6fc","a":"#709ad6","k":"#3d3452"}
const PALETTES := [["ffad95","ffe9b6","ae89ad","628eae","395e8a"],["8bd6d6","fff1c8","90c391","62ac88","357c71"],["333879","ae96df","6c64a8","494a91","293668"]]
var page := {}
var editable := false
var stamp := "cat"
var hover := 0
var pop := 0
var age := 1.0


func _ready() -> void:
	custom_minimum_size.y=220
	mouse_exited.connect(func(): hover=0; queue_redraw())
	mouse_default_cursor_shape=CURSOR_POINTING_HAND


func show_page(next: Dictionary, can_play: bool, animate: int) -> void:
	page=next
	editable=can_play
	pop=animate
	age=0.0
	set_process(pop>0)
	queue_redraw()


func _process(delta: float) -> void:
	age+=delta
	if age>0.5: set_process(false)
	queue_redraw()


func _gui_input(event: InputEvent) -> void:
	if not editable: return
	if event is InputEventMouseMotion or event is InputEventMouseButton:
		var at: Vector2=event.position/size
		if not Rect2(0,0,1,1).has_point(at): return
		hover=1+floori(at.x*6)+6*floori(at.y*3)
		queue_redraw()
		if event is InputEventMouseButton and event.pressed and event.button_index==MOUSE_BUTTON_LEFT:
			picked.emit(hover)
			accept_event()


func _icon(kind: String, center: Vector2, unit: float, opacity: float) -> void:
	var lines: Array=PIXELS[kind]
	for shadow in [true,false]:
		for y in lines.size():
			for x in lines[y].length():
				var code: String=lines[y][x]
				if code==".": continue
				var color := Color("#23304d",0.24) if shadow else Color(INK[code])
				color.a*=opacity
				var pos := center+Vector2(x-5,y-4.5)*unit
				if shadow: pos.y+=unit*0.72
				draw_rect(Rect2(pos.round(),Vector2.ONE*ceilf(unit)),color)


func _draw() -> void:
	if page.is_empty(): return
	var p: Array=PALETTES[page.scene]
	var w:=size.x
	var h:=size.y
	for i in 23:
		draw_rect(Rect2(0,i*h/32,w,h/32+1),Color(p[0]).lerp(Color(p[1]),i/22.0))
	draw_circle(Vector2(w*0.76,h*0.43),h*0.165,Color("#fff6cc",0.86),true,-1.0,true)
	for i in 23:
		var a := Vector2(fmod(i*79.0+26,w),fmod(i*35.0+16,h*0.5))
		draw_circle(a,1+i%2,Color("#fffbea",0.74))
	for i in 80:
		var y := h*(0.62+0.06*sin(i*0.17)+0.04*cos(i*0.41))
		draw_rect(Rect2(w*i/80,y,w/80+1,h-y),Color(p[2]))
	draw_rect(Rect2(0,h*0.7,w,h*0.3),Color(p[3]))
	for i in 44:
		draw_rect(Rect2(fmod(17+i*89,w-24),h*(0.72+0.012*(i*7%21)),6+i%19,2),Color("#fffedd",0.33))
	for i in 60:
		var y := h*(0.84+sin(i*0.16)*0.035+0.18*sin(i*PI/60))
		if y<h: draw_rect(Rect2(w*i/60,y,w/60+1,h-y),Color(p[4]))
	var cell:=size/Vector2(6,3)
	var unit:=minf(cell.x,cell.y)*0.068
	var used:={}
	for m in page.marks: used[m.cell]=m
	for n in range(1,19):
		var mid:=Vector2((n-1)%6+0.5,floori((n-1)/6.0)+0.5)*cell
		if used.has(n):
			var pulse:=sin(minf(age/0.35,1.0)*PI) if n==pop else 0.0
			if used[n].by=="her":
				draw_circle(mid,unit*6,Color("#fff3a7",0.38))
				draw_arc(mid,unit*6,0,TAU,36,Color("#ffe489"),2,true)
			_icon(used[n].stamp,mid,unit*(1+0.24*pulse),1)
		elif editable and n==hover:
			_icon(stamp,mid,unit,0.6)
		elif editable:
			draw_circle(mid,3,Color("#fffdf2",0.8))
			draw_arc(mid,4,0,TAU,12,Color("#495981",0.28),1,true)
