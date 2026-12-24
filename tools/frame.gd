extends SceneTree
## Draws a Mac-style window around a picture of the game and saves it as the README picture.
## The window is drawn here, not captured; the game picture is copied without scaling or retouching.
## Run it with: sh tools/dev.sh frame [source] [output]

const SOURCE := "reports/shot/3-hit.png"
const OUTPUT := "docs/images/match.png"

const TITLE_SIZE := 20
const TITLE_COLOR := Color("c3c5ce")
const BAR_HEIGHT := 46
const BAR_COLOR := Color("26272e")
const BUTTON_COLORS: Array[Color] = [Color("ff5f56"), Color("ffbd2e"), Color("27c93f")]
const BUTTON_RADIUS := 8.0
const BUTTON_SPACING := 26.0
const FIRST_BUTTON_X := 25.0

const CORNER_RADIUS := 16.0
const BORDER := 1
const BORDER_COLOR := Color("4a4c57")

const SHADOW_ALPHA := 0.5
const SHADOW_BLUR := 34.0
const SHADOW_DROP := 14
## Room around the window; the shadow has to fade out inside it.
const MARGIN_SIDE := 36
const MARGIN_TOP := 24
const MARGIN_BOTTOM := 50


func _initialize() -> void:
	_run()


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	var source := args[0] if args.size() > 0 else SOURCE
	var output := args[1] if args.size() > 1 else OUTPUT
	var game := Image.load_from_file(source) if FileAccess.file_exists(source) else null
	if game == null:
		_fail("cannot read %s; run .ravdo/ravdo shot first" % source)
		return
	if game.detect_alpha() != Image.ALPHA_NONE:
		_fail("%s has transparent parts, so it is not a picture from .ravdo/ravdo shot" % source)
		return
	game.convert(Image.FORMAT_RGBA8)

	var content := Image.create_empty(
		game.get_width(), BAR_HEIGHT + game.get_height(), false, Image.FORMAT_RGBA8
	)
	var bar := await _title_bar(game.get_width())
	content.blit_rect(bar, Rect2i(Vector2i.ZERO, bar.get_size()), Vector2i.ZERO)
	content.blit_rect(game, Rect2i(Vector2i.ZERO, game.get_size()), Vector2i(0, BAR_HEIGHT))
	var error := _frame(content).save_png(output)
	if error != OK:
		_fail("cannot write %s: %s" % [output, error_string(error)])
		return
	print("saved ", output)
	quit()


func _fail(message: String) -> void:
	push_error("frame: " + message)
	quit(1)


## The bar is opaque, so reading it back from a viewport cannot leave fringes around the text.
func _title_bar(width: int) -> Image:
	var viewport := SubViewport.new()
	viewport.size = Vector2i(width, BAR_HEIGHT)
	viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	var background := ColorRect.new()
	background.color = BAR_COLOR
	background.size = viewport.size
	viewport.add_child(background)
	var title := Label.new()
	title.text = ProjectSettings.get_setting("application/config/name")
	title.size = viewport.size
	title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	title.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	title.add_theme_font_override("font", ThemeDB.fallback_font)
	title.add_theme_font_size_override("font_size", TITLE_SIZE)
	title.add_theme_color_override("font_color", TITLE_COLOR)
	viewport.add_child(title)
	root.add_child(viewport)
	await process_frame
	await RenderingServer.frame_post_draw
	var bar := viewport.get_texture().get_image()
	bar.convert(Image.FORMAT_RGBA8)

	for i in BUTTON_COLORS.size():
		var center := Vector2(FIRST_BUTTON_X + i * BUTTON_SPACING, BAR_HEIGHT / 2.0)
		var circle := Rect2(center, Vector2.ZERO).grow(BUTTON_RADIUS)
		for y in BAR_HEIGHT:
			for x in range(floori(circle.position.x) - 1, ceili(circle.end.x) + 1):
				var amount := _coverage(_distance(Vector2(x, y), circle, BUTTON_RADIUS))
				bar.set_pixel(x, y, bar.get_pixel(x, y).lerp(BUTTON_COLORS[i], amount))
	return bar


## Puts the shadow, the border and the content on a transparent picture, in that order.
func _frame(content: Image) -> Image:
	var inner := Rect2i(Vector2i(MARGIN_SIDE + BORDER, MARGIN_TOP + BORDER), content.get_size())
	var outer := inner.grow(BORDER)
	var shadow := Rect2(outer)
	shadow.position.y += SHADOW_DROP
	var picture := Image.create_empty(
		outer.end.x + MARGIN_SIDE, outer.end.y + MARGIN_BOTTOM, false, Image.FORMAT_RGBA8
	)
	picture.blit_rect(content, Rect2i(Vector2i.ZERO, content.get_size()), inner.position)
	for y in picture.get_height():
		for x in picture.get_width():
			var pixel := Vector2(x, y)
			var inside := _coverage(_distance(pixel, inner, CORNER_RADIUS - BORDER))
			if inside >= 1.0:
				continue
			var fade := smoothstep(SHADOW_BLUR, -SHADOW_BLUR, _distance(pixel, shadow, SHADOW_BLUR))
			var color := Color(0.0, 0.0, 0.0, SHADOW_ALPHA * fade)
			var edge := _coverage(_distance(pixel, outer, CORNER_RADIUS))
			color = color.blend(Color(BORDER_COLOR, edge))
			if inside > 0.0:
				color = color.blend(Color(picture.get_pixel(x, y), inside))
			picture.set_pixel(x, y, color)
	return picture


## Distance from the middle of a pixel to the edge of a rounded rectangle; negative inside it.
func _distance(pixel: Vector2, rect: Rect2, radius: float) -> float:
	var from_center := (pixel + Vector2(0.5, 0.5) - rect.get_center()).abs()
	var corner := from_center - rect.size / 2.0 + Vector2(radius, radius)
	return corner.max(Vector2.ZERO).length() + minf(maxf(corner.x, corner.y), 0.0) - radius


## How much of a pixel lies inside an edge at this distance, from 0 to 1.
func _coverage(distance: float) -> float:
	return clampf(0.5 - distance, 0.0, 1.0)
