extends Node
class_name SpectralShaderDriver

@export var bridge: CathedralRuntimeBridge
@export var target_mesh: MeshInstance3D
@export var surface_index: int = 0
@export var color_lerp_speed: float = 12.0
@export var scalar_lerp_speed: float = 16.0

const SPECTRAL_PALETTE: Dictionary = {
	"GOLD_JOY": Color(1.00, 0.84, 0.25),
	"TEAL_CURIOSITY": Color(0.12, 0.82, 0.78),
	"BLUE_SORROW": Color(0.18, 0.45, 0.95),
	"RED_ANGER": Color(0.98, 0.16, 0.12),
	"VIOLET_FEAR": Color(0.62, 0.20, 0.92),
	"EMERALD_LOVE": Color(0.14, 0.86, 0.44),
	"BRONZE_OBSIDIAN_NULL": Color(0.32, 0.26, 0.20),
}

var _material: ShaderMaterial
var _target_color: Color = SPECTRAL_PALETTE["GOLD_JOY"]
var _current_color: Color = SPECTRAL_PALETTE["GOLD_JOY"]
var _target_emission_mult: float = 1.5
var _current_emission_mult: float = 1.5
var _target_strain_gain: float = 1.0
var _current_strain_gain: float = 1.0
var _current_rupture_mask: int = 0

func _ready() -> void:
	_material = _resolve_shader_material()
	if _material == null:
		push_error("SpectralShaderDriver: No ShaderMaterial found on target_mesh.")
		set_process(false)
		return

	if bridge == null:
		push_error("SpectralShaderDriver: CathedralRuntimeBridge reference not assigned.")
		set_process(false)
		return

	bridge.spectral_state_changed.connect(_on_spectral_state_changed)
	_apply_uniforms()

func _resolve_shader_material() -> ShaderMaterial:
	if target_mesh == null:
		return null
	var override_mat := target_mesh.get_surface_override_material(surface_index)
	if override_mat is ShaderMaterial:
		return override_mat
	var active_mat := target_mesh.get_active_material(surface_index)
	if active_mat is ShaderMaterial:
		return active_mat
	return null

func _on_spectral_state_changed(spectral_dominant: String, dphi_dt: float, rupture_mask: int) -> void:
	var key := spectral_dominant.strip_edges().to_upper()
	_target_color = SPECTRAL_PALETTE.get(key, SPECTRAL_PALETTE["GOLD_JOY"])
	_current_rupture_mask = rupture_mask

	_target_emission_mult = clampf(1.0 + dphi_dt * 2.2, 0.8, 12.0)
	_target_strain_gain = clampf(0.5 + dphi_dt * 1.8 + (2.5 if rupture_mask == 8 else 0.0), 0.5, 8.5)
	_material.set_shader_parameter("u_rupture_mask", _current_rupture_mask)

func _process(delta: float) -> void:
	if _material == null:
		return
	var c_weight := clampf(color_lerp_speed * delta, 0.0, 1.0)
	var s_weight := clampf(scalar_lerp_speed * delta, 0.0, 1.0)

	_current_color = _current_color.lerp(_target_color, c_weight)
	_current_emission_mult = lerpf(_current_emission_mult, _target_emission_mult, s_weight)
	_current_strain_gain = lerpf(_current_strain_gain, _target_strain_gain, s_weight)
	_apply_uniforms()

func _apply_uniforms() -> void:
	_material.set_shader_parameter("u_emission_color", _current_color)
	_material.set_shader_parameter("u_emission_multiplier", _current_emission_mult)
	_material.set_shader_parameter("u_strain_glow_gain", _current_strain_gain)
