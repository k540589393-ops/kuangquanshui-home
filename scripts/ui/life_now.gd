extends Control

# This panel only sees approved captions and public quotes. It never reads a
# model trace, private thought label, dialogue, plan or arbitrary log message.
const Content := preload("res://scripts/ui/bubble_content.gd")
const TOOLS := {"code_workspace":"正在编程","read_workspace":"查看工作区","save_reusable_tool":"整理工具",
	"write_scene_code":"编写场景","preview_world":"预览场景","deploy_preview":"安装场景",
	"workspace_to_room":"布置房间","move_furniture":"移动家具","remove_furniture":"收起家具",
	"paint_canvas":"正在绘画","blender_model":"制作模型","inspect_visual":"查看预览",
	"scene_draft_tool":"编辑草稿","lab_git":"整理版本","world_expand":"处理房间布局",
	"propose_project":"建立项目","install_project":"安装项目","evaluate_project":"检查项目","abandon_project":"结束项目"}
var side
var activity := ""
var room := ""
var last := ""
var lines := []
var page := 0
var capacity := 1
var note_time := ""
var tool := ""
var _state := []


func _ready() -> void:
	side=get_parent()
	mouse_force_pass_scroll_events=false
	hide()


func reset() -> void:
	hide()
	tool=""
	note_time=""
	lines=[]
	page=0
	_state=[]


func receive(feed, now: String, cutoff: String, shared: Array) -> void:
	tool=""
	if lines!=shared:
		lines=shared
		page=0
		queue_redraw()
	note_time="" if shared.is_empty() else feed.updated_at.substr(11,5)
	if not feed is Dictionary or feed.get("schema_version")!=5 or feed.get("privacy_veil")!=false: return
	var stamp=feed.get("updated_at")
	var end=feed.get("tool_expires_at")
	var ident=feed.get("tool_decision_id")
	var run=feed.get("tool_run_id")
	if (feed.get("phase")!="tool_running" or feed.get("execution_status")!="running"
			or not ident is String or ident.is_empty() or ident!=feed.get("decision_id")
			or not run is String or run.is_empty() or run!=feed.get("active_run_id")
			or not stamp is String or not end is String or stamp.length()!=19 or end.length()!=19
			or stamp<=cutoff or stamp>now or now>=end): return
	var seconds:=Time.get_unix_time_from_datetime_string(end)-Time.get_unix_time_from_datetime_string(stamp)
	if seconds>0 and seconds<=90: tool=TOOLS.get(feed.get("action"),"")


func current(home) -> String:
	var actor=home.character
	var life=home.autonomy
	if home.doorstep.active(): return "在桌面上"
	if actor._is_walking:
		if home.spot.moving():return "走向你点的位置"
		if home.spot.doc.state=="walking": return "正在赴约"
		if not home.http_bridge._crossing_id.is_empty(): return "正在穿门"
		return "走动中"
	var local:Array=home.spot.furniture.caption(actor)
	if not local.is_empty():return local[1]
	if not life._active_event_id.is_empty() and life._active_reached_target:
		var kind: String=home.room_builder.get_item_config(life.current_item_id).get("type","")
		var action:=Content.activity(actor,life,kind)
		if not action.is_empty(): return action[1]
		if life._rest_is_visible(): return "休息中"
		return "正在使用家具"
	if life._rest_is_visible(): return "休息中"
	if not tool.is_empty(): return tool
	if actor.greeting_active(): return "打招呼"
	if actor._current_pose=="lounge_sit": return "在沙发上小坐"
	return "安静待着"


func arrange(home, available: float) -> float:
	if available<48:
		hide()
		return 0
	show()
	activity=current(home)
	room="桌面" if home.doorstep.active() else side.history.ROOMS.get(home.room_builder.active_room_id,"小屋")
	last=""
	if not side.history.rows.is_empty():
		var row: Dictionary=side.history.rows[0]
		var date: String=Time.get_date_string_from_system()
		last=(row.stamp.substr(11,5) if row.stamp.begins_with(date) else row.stamp.substr(5,5))+"   "+row.text
	var footer:=not last.is_empty() and available>=145
	var body:=available-(34 if footer else 0)
	capacity=clampi(floori((body-89)/24.0),0,6)
	var count:=mini(capacity,maxi(1,lines.size()))
	size=Vector2(300,(81+count*24 if capacity else 40)+(34 if footer else 0))
	position=Vector2(0,-size.y-8)
	page=clampi(page,0,pages()-1)
	var key:=[activity,room,last,capacity,note_time,size]
	if key!=_state:
		_state=key
		queue_redraw()
	return size.y+8


func pages() -> int:
	return maxi(1,ceili(float(lines.size())/maxi(1,capacity)))


func activate(point: Vector2, direction:=0) -> bool:
	if not is_visible_in_tree() or not get_global_rect().has_point(point): return false
	var p:=get_global_transform().affine_inverse()*point
	if pages()>1:
		if direction==0: direction=-1 if p.x<150 else 1
		page=posmod(page+direction,pages())
		queue_redraw()
	return true


func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.pressed and event.button_index in [MOUSE_BUTTON_LEFT,MOUSE_BUTTON_WHEEL_DOWN,MOUSE_BUTTON_WHEEL_UP]:
		activate(event.global_position,-1 if event.button_index==MOUSE_BUTTON_WHEEL_UP else 0 if event.button_index==MOUSE_BUTTON_LEFT else 1)
		accept_event()


func _draw() -> void:
	if not side: return
	draw_style_box(side._card,Rect2(Vector2.ZERO,size))
	draw_circle(Vector2(20,21),6,Color("#a6e3c9"))
	draw_circle(Vector2(20,21),3,side.TEAL)
	side_text(33,27,room,16,side.TEAL,true)
	draw_string(side._bold,Vector2(94,27),activity,HORIZONTAL_ALIGNMENT_RIGHT,188,17,side.INK)
	if capacity==0: return
	draw_line(Vector2(16,42),Vector2(284,42),Color("#dce9e4"))
	side_text(17,65,"她的想法",15,side.TEAL,true)
	side_text(93,65,note_time,14,side.MUTE)
	if pages()>1:
		draw_string(side._bold,Vector2(166,65),"‹   %d / %d   ›"%[page+1,pages()],HORIZONTAL_ALIGNMENT_RIGHT,116,16,side.TEAL)
	if lines.is_empty(): side_text(17,91,"她暂时没有分享想法",16,side.MUTE)
	for i in capacity:
		var index:=page*capacity+i
		if index>=lines.size(): break
		var item: Dictionary=lines[index]
		side_text(17,91+i*24,item.label,14,side.TEAL,true)
		side_text(59,91+i*24,item.text,17,side.INK)
	if size.y>81+mini(capacity,maxi(1,lines.size()))*24:
		draw_line(Vector2(16,size.y-35),Vector2(284,size.y-35),Color("#dce9e4"))
		side_text(17,size.y-12,"最近",14,side.MUTE)
		draw_string(side._font,Vector2(59,size.y-12),last,HORIZONTAL_ALIGNMENT_LEFT,225,15,side.MUTE)


func side_text(x: float,y: float,value: String,pt: int,color: Color,strong:=false) -> void:
	draw_string(side._bold if strong else side._font,Vector2(x,y),value,HORIZONTAL_ALIGNMENT_LEFT,-1,pt,color)
