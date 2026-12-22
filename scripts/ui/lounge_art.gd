extends RefCounted
## Pixel drawings for the guest panel. The sleeping face follows the public cat state.
const PALETTE := {
	"k":"#613b31","b":"#bd5d32","o":"#f49848","y":"#ffc276","w":"#fff5d9",
	"p":"#f88f7f","r":"#d85250","d":"#235455","g":"#419a8c","t":"#87d6ba",
	"c":"#caefce","s":"#ffd04d","h":"#ffffff",
}
const CAT := [
	"....kk...........kk........",
	"...kyyk.........kyyk.......",
	"...koyyk.kkkkk.kyyok.......",
	"...kopyykoyoyokyypok.......",
	"...koppyyoboboyyppok.......",
	"...koyyyyyoyoyyyyyok.......",
	"..koyyyyyyyyyyyyyyyok......",
	"..kbooyyywwwwwyyyoobk......",
	"..koyykkwwwwwwwkkyyok......",
	"..koyyhkwwwwwwwkhyyok......",
	"..kowwkkwwpppwwkkwwok......",
	".wwwwppwwwwkwwwwppwwww..kk.",
	"..kowwwwwwkwkwwwwwwok..koyk",
	".wwkwwwwwwwwwwwwwwwkww.kbyk",
	"....kkwwwwwwwwwwwkkook.kyyk",
	"...koykkkkkkkkkkkyybokkobok",
	"...koyyogtttsgoyyyyboyyyok.",
	".dddkkwwkkkykkwwkkkookkkd..",
	"dcttgkwwwkdskwwwkttgggtttd.",
	"dgttttkkkttttkkkttttttttgd.",
	".dggggggggggggggggggggggd..",
	"..dddddddddddddddddddddd...",
]
const ICONS := {
	"seat":[
		"....kkkkkkkk....",
		"...kwyyyyyyyk...",
		"..kwyyyyyyyyyk..",
		"..kyyyoooooyyk..",
		"..kyyoyyyyoyyk..",
		".kkkoyyyyyyokkk.",
		"kyyykkkkkkkkwyyk",
		"kyykywwwwwwykyyk",
		"kookyyyyyyyykook",
		".kokkkkkkkkkkok.",
		".koyyyyyyyyyyok.",
		".kkkkkkkkkkkkkk.",
		"..kbk......kbk..",
		"..kkk......kkk..",
	],
	"tea":[
		"....g....g......",
		"...t....t.......",
		"....t....t......",
		"................",
		"..dddddddddd....",
		".dhwwwwwwwwhd...",
		".dwbyyyyyybwddd.",
		".dhwwwwwwwwwdwd.",
		"..dhtttttttd.wd.",
		"..dhtttgtttddd..",
		"...dgtggggd.....",
		".dddggggggddd...",
		"dtwwddddddwwtd..",
		".ddttttttttdd...",
		"...dddddddd.....",
	],
	"bowl":[
		"...........kk...",
		".....kk...kyk...",
		"....kyokkkok....",
		"...kyyyoyyok....",
		"..kokykyyyook...",
		"..kyyyoykkyyk...",
		".dddkkkdddddddg.",
		"dhwwwwwwwwwwwwhd",
		".dttttttttttttd.",
		".dtttwwttwwttgd.",
		"..dgttwwwwttgd..",
		"..dggttwwttggd..",
		"...dggggggggd...",
		"....dddddddd....",
	],
	"letter":[
		"......rr.rr.....",
		".....rhprppr....",
		".....rpppppr....",
		"......rpppr.....",
		".......rpr......",
		".kkkkkkkrkkkkkk.",
		"kwwwwwwwwwwwwwwk",
		"kykwwwwwwwwwwkyk",
		"kyykkwwwwwwkkyyk",
		"kyoyykkwwkkyyoyk",
		"koyyyyykkyyyyyok",
		"kyyyooooooooooyk",
		".kkkkkkkkkkkkkk.",
	],
	"photo":[
		"...kkkkkkkkkkkk.",
		"...kwwwwwwwwwwk.",
		".ddddddddddddyk.",
		".dhhhhhhhhhhdok.",
		".dhttkttttkhdok.",
		".dhtkykkkkokdok.",
		".dhtkoooooohdok.",
		".dhgykywwkyhdok.",
		".dhgywwwwwwhdok.",
		".dhggyyyyyghdok.",
		".dhhhhhhhhhhdkk.",
		".dhhhhhhpphhd...",
		".dddddddddddd...",
	],
}


static func texture(key: String) -> Texture2D:
	var rows: Array = CAT if key in ["cat","nap"] else ICONS[key]
	var canvas := Image.create(rows[0].length(), rows.size(), false, Image.FORMAT_RGBA8)
	for y in rows.size():
		for x in rows[y].length():
			var pixel: String = rows[y][x]
			if key == "nap" and ((x in [6,7]) or (x in [15,16])) and y in [8,9,10]:
				pixel = "k" if y == 10 else "w"
			if pixel != ".":
				canvas.set_pixel(x, y, Color(PALETTE[pixel]))
	return ImageTexture.create_from_image(canvas)
