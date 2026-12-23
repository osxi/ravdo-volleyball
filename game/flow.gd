class_name GameFlow
extends RefCounted
## Which screen the player is on, and what each key may do there. Knows nothing about the rules.

## A new match should begin. Sent just before the change to PLAYING.
signal match_requested
signal changed(screen: Screen)

enum Screen { TITLE, PLAYING, PAUSED, RESULT }

var screen := Screen.TITLE


## Starts a match, plays again, or resumes, depending on the screen.
func confirm() -> void:
	match screen:
		Screen.TITLE, Screen.RESULT:
			match_requested.emit()
			_go(Screen.PLAYING)
		Screen.PAUSED:
			_go(Screen.PLAYING)


func toggle_pause() -> void:
	match screen:
		Screen.PLAYING:
			_go(Screen.PAUSED)
		Screen.PAUSED:
			_go(Screen.PLAYING)


## The match is over.
func finish() -> void:
	_go(Screen.RESULT)


## The quit key sits next to W, so it does nothing in the middle of a rally.
func can_quit() -> bool:
	return screen != Screen.PLAYING


func _go(next: Screen) -> void:
	screen = next
	changed.emit(screen)
