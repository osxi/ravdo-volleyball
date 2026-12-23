class_name MatchTuning
extends Resource
## Numbers that shape a match. Edit game/tuning.tres to change them without touching code.
## Lengths are in field units (one pixel at the base window size), times in seconds.

@export var field_size := Vector2(1280.0, 720.0)
@export_range(1, 21) var points_to_win := 3
## Pause before every serve.
@export var serve_delay := 1.0
## Steepest serve, in degrees from horizontal.
@export_range(0.0, 60.0) var serve_angle := 25.0

@export_group("Paddle")
@export var paddle_length := 120.0
@export var paddle_thickness := 12.0
## Distance from the field edge to the center of the paddle.
@export var paddle_inset := 56.0
@export var paddle_speed := 600.0

@export_group("Ball")
@export var ball_radius := 9.0
@export var ball_start_speed := 520.0
@export var ball_max_speed := 1150.0
## The ball gets this much faster with every paddle hit.
@export var ball_speedup := 1.06
## Bounce angle at the very end of a paddle, in degrees from horizontal.
@export_range(0.0, 80.0) var max_bounce_angle := 55.0

@export_group("CPU")
## Top speed of the CPU's paddle. It cannot go beyond paddle_speed.
@export var cpu_speed := 320.0
## Time before the CPU reacts to a ball coming its way.
@export var cpu_reaction_time := 0.22
## Typical aiming mistake at the ball's starting speed. Faster balls cause bigger mistakes.
@export var cpu_aim_error := 30.0
