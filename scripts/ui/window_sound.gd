extends AudioStreamPlayer

# No microphone, network, recording or global bus changes. A private noise
# generator keeps presentation independent of household and cat randomness.
const PATH := "res://data/.ambience/window.json"
const RATE := 16000
const SAMPLES := RATE*6
var store := preload("res://scripts/integrations/lounge_store.gd").new()
var enabled := false
var writable := false
var weather := ""
var _rng := RandomNumberGenerator.new()
var _pcm := PackedByteArray()
var _wind := 0.0
var _drop := 0.0
var _cursor := 0


func _ready() -> void:
	volume_db=-23
	set_process(false)
	var doc=store.load_state(PATH)
	writable=doc is Dictionary and (doc.is_empty() or (doc.size()==1 and doc.get("enabled") is bool))
	enabled=writable and doc.get("enabled",false)


func toggle() -> bool:
	if not writable or not store.save({"enabled":not enabled}): return false
	enabled=not enabled
	if not enabled: hush()
	return true


func hush() -> void:
	stop()
	set_process(false)


func listen(sky:Dictionary,quiet:bool) -> void:
	if not enabled or quiet or sky.is_empty():
		if playing or is_processing(): hush()
		return
	if sky.weather!=weather:
		hush()
		weather=sky.weather
		stream=null
		_cursor=0
		_wind=0
		_drop=0
		_rng.seed=weather.hash()
		_pcm.resize(SAMPLES*2)
	if stream==null: set_process(true)
	elif not playing: play()


# Build over several frames, with quiet loop endpoints.
func _process(_delta:float) -> void:
	var rain:=weather=="雨"
	var breeze:=.021 if weather=="雪" else (.085 if weather=="云" else .052)
	for i in range(_cursor,mini(SAMPLES,_cursor+2048)):
		var noise:=_rng.randf_range(-1,1)
		_wind+=breeze*(noise-_wind)
		var t:=float(i)/RATE
		var sample:=_wind*(.58+.16*sin(t*TAU/3)+.14*sin(t*TAU/2))
		if rain:
			if _rng.randf()<.0014: _drop=.24
			_drop*=.993
			sample+=noise*(.086+_drop)
		var fade:=minf(1.0,mini(i,SAMPLES-1-i)/550.0)
		_pcm.encode_s16(i*2,clampi(roundi(sample*fade*32000),-32767,32767))
		_cursor=i+1
	if _cursor<SAMPLES: return
	set_process(false)
	var wav:=AudioStreamWAV.new()
	wav.format=AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate=RATE
	wav.loop_mode=AudioStreamWAV.LOOP_FORWARD
	wav.loop_end=SAMPLES
	wav.data=_pcm
	_pcm=PackedByteArray()
	stream=wav
	play()
