class_name Hud
extends CanvasLayer
## All text: the score during play and the message on every other screen.

const TITLE_TEXT := "RAVDO VOLLEYBALL"
const HELP_TEXT := """First to %d points wins

W / S or arrow keys   move
P or Esc   pause      M   mute

ENTER   start      Q   quit"""
const WINNER_TEXT := {
	SimMatch.Player.LEFT: "PLAYER 1 WINS",
	SimMatch.Player.RIGHT: "CPU WINS",
}

## Shown on the title screen.
var points_to_win := 0

@onready var _score: Control = %Score
@onready var _left_score: Label = %LeftScore
@onready var _right_score: Label = %RightScore
@onready var _message: Control = %Message
@onready var _heading: Label = %Heading
@onready var _details: Label = %Details


func _ready() -> void:
	_left_score.modulate = Palette.PLAYERS[SimMatch.Player.LEFT]
	_right_score.modulate = Palette.PLAYERS[SimMatch.Player.RIGHT]


func show_score(scores: Array[int]) -> void:
	_left_score.text = str(scores[SimMatch.Player.LEFT])
	_right_score.text = str(scores[SimMatch.Player.RIGHT])


## The winner only matters on the result screen.
func show_screen(screen: GameFlow.Screen, winner: SimMatch.Player) -> void:
	_score.visible = screen != GameFlow.Screen.TITLE
	_message.visible = screen != GameFlow.Screen.PLAYING
	match screen:
		GameFlow.Screen.TITLE:
			_say(TITLE_TEXT, HELP_TEXT % points_to_win)
		GameFlow.Screen.PAUSED:
			_say("PAUSED", "ENTER   resume      Q   quit")
		GameFlow.Screen.RESULT:
			_say(WINNER_TEXT[winner], "ENTER   play again      Q   quit")


func _say(heading: String, details: String) -> void:
	_heading.text = heading
	_details.text = details
