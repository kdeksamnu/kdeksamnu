extends Node3D
class_name CathedralRuntimeBridge

signal telemetry_frame_received(frame: Dictionary)
signal spectral_state_changed(spectral_dominant: String, dphi_dt: float, rupture_mask: int)

@export var ws_url: String = "ws://127.0.0.1:8765/ws/manifold"
@export var mcp_bearer_token: String = ""
@export var token_file_path: String = "/Users/kennethdallmier/mlaos_epoch_lex_i/.mcp_token"
@export var replay_on_connect: bool = false
@export var target_mesh_path: NodePath = NodePath("../ManifoldSubstrateMesh")
@export var reconnect_delay_sec: float = 2.0

const SPECTRAL_PALETTE: Dictionary = {
	"GOLD_JOY": Color(1.0, 0.84, 0.24, 1.0),
	"TEAL_CURIOSITY": Color(0.14, 0.85, 0.78, 1.0),
	"BLUE_SORROW": Color(0.18, 0.45, 0.96, 1.0),
	"RED_ANGER": Color(0.96, 0.16, 0.14, 1.0),
	"VIOLET_FEAR": Color(0.62, 0.22, 0.95, 1.0),
	"EMERALD_LOVE": Color(0.15, 0.88, 0.44, 1.0),
	"BRONZE_OBSIDIAN_NULL": Color(0.36, 0.28, 0.22, 1.0),
}

var _ws: WebSocketPeer = WebSocketPeer.new()
var _shader_mat: ShaderMaterial = null
var _reconnect_timer: float = 0.0
var _connected: bool = false

var active_epoch: int = 0
var active_ash_prefix: String = "0000000000000000"
var dphi_dt: float = 0.0
var rupture_mask: int = 0
var spectral_dominant: String = "TEAL_CURIOSITY"
var last_scar_id: String = ""


func _ready() -> void:
	_bind_shader_material()
	_connect_ws()


func _bind_shader_material() -> void:
	var mesh_node: Node = get_node_or_null(target_mesh_path)
	var mesh := mesh_node as MeshInstance3D
	if mesh != null:
		var mat: Material = mesh.get_active_material(0)
		if mat is ShaderMaterial:
			_shader_mat = mat as ShaderMaterial
			_apply_shader_uniforms()


func _resolve_bearer_token() -> String:
	var explicit_token := mcp_bearer_token.strip_edges()
	if not explicit_token.is_empty():
		return explicit_token
	var env_token := OS.get_environment("MLAOS_MCP_TOKEN").strip_edges()
	if not env_token.is_empty():
		return env_token
	if FileAccess.file_exists(token_file_path):
		var f: FileAccess = FileAccess.open(token_file_path, FileAccess.READ)
		if f != null:
			return f.get_as_text().strip_edges()
	return ""


func _build_effective_url() -> String:
	if not replay_on_connect:
		return ws_url
	var sep := "&" if ws_url.contains("?") else "?"
	return "%s%sreplay=1" % [ws_url, sep]


func _connect_ws() -> void:
	_ws = WebSocketPeer.new()
	var token := _resolve_bearer_token()
	if not token.is_empty():
		_ws.handshake_headers = PackedStringArray([
			"Authorization: Bearer " + token,
			"MCP-Protocol-Version: 2026-07-28"
		])
	var err: Error = _ws.connect_to_url(_build_effective_url())
	if err != OK:
		push_warning("CathedralRuntimeBridge: WebSocket connect error %d" % err)
		_reconnect_timer = reconnect_delay_sec


func _process(delta: float) -> void:
	if _ws == null:
		return

	_ws.poll()
	var state: WebSocketPeer.State = _ws.get_ready_state()

	if state == WebSocketPeer.STATE_OPEN:
		if not _connected:
			_connected = true
			print("[CathedralBridge] Connected to %s" % ws_url)
		while _ws.get_available_packet_count() > 0:
			var raw: String = _ws.get_packet().get_string_from_utf8()
			_handle_telemetry_packet(raw)
	elif state == WebSocketPeer.STATE_CLOSED:
		if _connected:
			_connected = false
			var code: int = _ws.get_close_code()
			var reason: String = _ws.get_close_reason()
			push_warning("[CathedralBridge] Disconnected (%d: %s), retrying..." % [code, reason])
		_reconnect_timer -= delta
		if _reconnect_timer <= 0.0:
			_reconnect_timer = reconnect_delay_sec
			_connect_ws()


func _handle_telemetry_packet(raw: String) -> void:
	var parsed: Variant = JSON.parse_string(raw)
	if typeof(parsed) != TYPE_DICTIONARY:
		return
	var msg: Dictionary = parsed

	if msg.has("active_epoch"):
		active_epoch = int(msg["active_epoch"])
	if msg.has("active_ash_prefix"):
		active_ash_prefix = str(msg["active_ash_prefix"])
	if msg.has("dPhi_dt"):
		dphi_dt = float(msg["dPhi_dt"])
	if msg.has("shm_rupture_mask"):
		rupture_mask = int(msg["shm_rupture_mask"])
	if msg.has("spectral_dominant"):
		spectral_dominant = str(msg["spectral_dominant"])

	if msg.has("record") and typeof(msg["record"]) == TYPE_DICTIONARY:
		var rec: Dictionary = msg["record"]
		if rec.has("rupture_mask"):
			rupture_mask = int(rec["rupture_mask"])
		if rec.has("spectral_tag") and str(rec["spectral_tag"]) != "":
			spectral_dominant = str(rec["spectral_tag"])
		if rec.has("scar_id") and rec["scar_id"] != null:
			last_scar_id = str(rec["scar_id"])

	_apply_shader_uniforms()
	emit_signal("telemetry_frame_received", msg)
	emit_signal("spectral_state_changed", spectral_dominant, dphi_dt, rupture_mask)


func _apply_shader_uniforms() -> void:
	if _shader_mat == null:
		return

	var base_color: Color = SPECTRAL_PALETTE.get(
		spectral_dominant,
		SPECTRAL_PALETTE["TEAL_CURIOSITY"]
	)
	var is_rupture: bool = (rupture_mask & 8) != 0
	var emission_col: Color = SPECTRAL_PALETTE["RED_ANGER"] if is_rupture else base_color
	var emission_mult: float = 6.5 if is_rupture else clampf(1.8 + absf(dphi_dt) * 0.45, 1.5, 8.5)
	var strain_gain: float = 2.4 if is_rupture else clampf(1.0 + absf(dphi_dt) * 0.35, 0.8, 3.0)

	_shader_mat.set_shader_parameter("u_albedo", base_color.darkened(0.35))
	_shader_mat.set_shader_parameter("u_emission_color", emission_col)
	_shader_mat.set_shader_parameter("u_emission_multiplier", emission_mult)
	_shader_mat.set_shader_parameter("u_strain_glow_gain", strain_gain)
	_shader_mat.set_shader_parameter("u_active_epoch", active_epoch)
	_shader_mat.set_shader_parameter("u_dphi_dt", dphi_dt)
	_shader_mat.set_shader_parameter("u_rupture_mask", rupture_mask)
