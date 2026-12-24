extends MultiMeshInstance3D

# A single instanced layer in the window's own voxel coordinates.
var kind := ""
var age := 0.0
var cadence := 0.0


func configure(sky:Dictionary,night:bool) -> void:
	name="Drift"
	kind=sky.weather if sky.weather in ["雨","雪"] else {"春":"花","夏":"萤" if night else "","秋":"叶","冬":""}[sky.season]
	age=0.
	cadence=0.
	set_process(not kind.is_empty())
	if kind.is_empty():
		multimesh=null
		return
	var tint:=StandardMaterial3D.new()
	tint.albedo_color=Color({"雨":"#aad8ff","雪":"#f5fbff","花":"#ffb4ca","叶":"#f0a454","萤":"#fff5a3"}[kind])
	tint.shading_mode=BaseMaterial3D.SHADING_MODE_UNSHADED
	var shape:=BoxMesh.new()
	shape.size=Vector3(.019,.088,.035) if kind=="雨" else Vector3(.033,.033,.035)
	shape.material=tint
	cast_shadow=GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	multimesh=MultiMesh.new()
	multimesh.transform_format=MultiMesh.TRANSFORM_3D
	multimesh.mesh=shape
	multimesh.instance_count=16 if kind=="雨" else (11 if kind=="雪" else 5)
	_place()


func _process(delta:float) -> void:
	if not is_visible_in_tree(): return
	cadence+=delta
	if cadence<.05: return
	age+=minf(cadence,.1)
	cadence=0
	_place()


func _place() -> void:
	var speed:=.73 if kind=="雨" else (.15 if kind=="雪" else .095)
	for i in multimesh.instance_count:
		var t:=fposmod(i*.618+age*speed*(1.0+.04*(i%4)),1.0)
		var shift:=-.08*t if kind=="雨" else .067*sin(i*2.1+t*TAU)
		var x:=.38+fposmod(i*.517,1.22)+shift
		var y:=1.98-.62*t
		var scale_by:=minf(1.0,minf(t,1-t)*12)
		if kind=="萤":
			y=1.45+.14*sin(i+t*TAU)
			scale_by*=.68+.3*sin(t*TAU*2)
		var basis:=Basis(Vector3.BACK,-.14 if kind=="雨" else t*TAU)
		multimesh.set_instance_transform(i,Transform3D(basis.scaled(Vector3.ONE*scale_by),Vector3(x,y,1.0)))
