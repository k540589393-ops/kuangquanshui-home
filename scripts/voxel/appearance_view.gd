extends RefCounted
## Applies visual differences to the existing actors. Never reload a layout,
## rebuild navigation, restart an action or write an item's interaction state.
const Looks := preload("res://scripts/integrations/appearance.gd")
# key, bounce, hemisphere, elevation, azimuth, key/fill/ambient power, lamp, background
const LIGHTS := {
	"sea":["#ffedce","#fff2ed","#d8e6fc", -42,110,1.10,0.19,0.64,0.11,"#a1d5ed"],
	"dawn":["#ffd3bd","#f7c0d6","#e4d9fd", -25,62,1.18,0.29,0.65,0.21,"#fedddc"],
	"sunset":["#ffb164","#ffe4a9","#dec1c2", -21,126,1.35,0.31,0.56,0.46,"#f1b47f"],
	"moon":["#99baff","#8ba1ff","#8b9bdf", -53,39,0.74,0.37,0.52,1.75,"#354262"]
}
var light := {}
var old_clock := false


static func palette(slot: String, design: Dictionary) -> Array:
	if design.has("colors"):
		return design.colors.duplicate()
	var base: String = design.base
	match slot:
		"architecture":
			var finish := preload("res://scripts/voxel/shell_finish.gd").new(design, Color.WHITE)
			return ["#"+finish.wall.to_html(false),"#"+finish.trim.to_html(false),"#"+finish.floor_color.to_html(false)]
		"furniture":
			return preload("res://scripts/voxel/furniture_finish.gd").PALETTES[base].duplicate()
		"light":
			return LIGHTS[base].slice(0,3)
	# Match the base chosen by VoxelCharacter when a custom tint is applied.
	var family:String={"moonhair":"sea","sketch":"sea","moonlace":"apron"}.get(base,base)
	var colors: Array = preload("res://scripts/character/whale_look.gd").PALETTES[family]
	return ["#"+colors[0].to_html(false),"#"+colors[1].to_html(false),"#"+colors[2].to_html(false)]


func show_in(home, state: Dictionary) -> void:
	var walls := {}
	var furniture := {}
	var selected := {}
	if not state.is_empty():
		for rid in state.rooms:
			var row: Dictionary = state.rooms[rid]
			if row.architecture != "sea":
				walls[rid] = Looks.resolve(state,row.architecture)
			if row.furniture != "sea":
				furniture[rid] = Looks.resolve(state,row.furniture)
			if row.get("rug","match")!="match":
				furniture[rid]=furniture.get(rid,{}).duplicate()
				furniture[rid].rug=row.rug
		var face := Looks.resolve(state,state.person)
		var clothes := Looks.resolve(state,state.outfit)
		home.character.set_appearance(face.base,clothes.base,face if face.has("colors") else {},clothes if clothes.has("colors") else {},state.get("pieces",{}))
		selected = Looks.resolve(state,state.light)
		selected.label = Looks.title("light",state.light)
	home._house.set_architecture(walls)
	home.room_builder.set_furnishings(furniture)
	home._house.neighbors.set_furnishings(furniture)
	home._cut_walls()
	if light != selected:
		light = selected
		old_clock = false
		if light.is_empty():
			if home._visual_style == "upgraded":
				home._world_env.environment.ambient_light_color = Color("#d8e6fc")
				home._world_env.environment.ambient_light_energy = 0.64
				home._sun_light.rotation_degrees = Vector3(-42,110,0)
		home._apply_lighting()
		home._cut_walls()


func apply_light(home) -> void:
	if light.is_empty() or old_clock:
		return
	var settings: Array = LIGHTS[light.base]
	var tints: Array = light.get("colors",settings)
	var sun: DirectionalLight3D = home._sun_light
	var fill: DirectionalLight3D = home._fill_light
	var env: Environment = home._world_env.environment
	sun.light_color = Color(tints[0])
	fill.light_color = Color(tints[1])
	env.ambient_light_color = Color(tints[2]).lightened(0.30) if light.has("colors") else Color(tints[2])
	sun.rotation_degrees = Vector3(settings[3],settings[4],0)
	sun.light_energy = settings[5]
	sun.shadow_opacity = 0.80 if light.base == "sea" else 0.65
	fill.light_energy = settings[6]
	env.ambient_light_energy = settings[7]
	home._room_lamp.light_energy = settings[8]
	env.background_color = Color(settings[9])


func use_clock(home) -> void:
	old_clock = true
	if not light.is_empty():
		home._world_env.environment.ambient_light_energy = 0.64
		home._world_env.environment.ambient_light_color = Color("#d8e6fc")
		home._sun_light.rotation_degrees = Vector3(-42,110,0)
