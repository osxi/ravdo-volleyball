extends SceneTree
## Writes the license notices that must ship with a build, as reported by the engine itself.
## Usage: godot --headless --path . --script res://tools/notices.gd -- <output file>


func _initialize() -> void:
	var file := FileAccess.open(OS.get_cmdline_user_args()[0], FileAccess.WRITE)
	file.store_line("This game contains code from the project below.\n")
	file.store_line(FileAccess.get_file_as_string("res://licenses/hash-without-sine.txt"))
	file.store_line("This game uses Godot Engine, under this license:\n")
	file.store_line(Engine.get_license_text())
	file.store_line("Godot Engine includes the third-party components below.\n")
	for component in Engine.get_copyright_info():
		file.store_line("- %s" % component["name"])
		for part: Dictionary in component["parts"]:
			for holder: String in part["copyright"]:
				file.store_line("    Copyright (c) %s" % holder)
			file.store_line("    License: %s" % part["license"])
	file.store_line("\nLicense texts\n")
	var texts := Engine.get_license_info()
	for title: String in texts:
		file.store_line("== %s\n\n%s\n" % [title, texts[title]])
	quit()
