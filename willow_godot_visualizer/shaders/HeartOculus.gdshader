shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_back, diffuse_burley, specular_schlick_ggx;

uniform vec4 u_albedo : source_color = vec4(0.08, 0.08, 0.09, 1.0);
uniform vec4 u_emission_color : source_color = vec4(1.0, 0.84, 0.25, 1.0);
uniform float u_emission_multiplier : hint_range(0.0, 16.0) = 1.5;
uniform float u_strain_glow_gain : hint_range(0.0, 10.0) = 1.0;
uniform int u_active_epoch = 0;
uniform float u_dphi_dt = 0.0;
uniform int u_rupture_mask = 0;

void fragment() {
	ALBEDO = u_albedo.rgb;
	float fresnel = pow(1.0 - clamp(dot(NORMAL, VIEW), 0.0, 1.0), 3.0);
	float harmonic_wave = 0.88 + 0.12 * sin(TIME * (2.0 + float(u_active_epoch) * 1.5) + UV.y * 6.28318);
	float rupture_pulse = ((u_rupture_mask & 8) != 0) ? (0.65 + 0.35 * sin(TIME * 24.0)) : harmonic_wave;
	vec3 base_glow = u_emission_color.rgb * u_emission_multiplier * rupture_pulse;
	vec3 rim_strain = u_emission_color.rgb * fresnel * (u_strain_glow_gain + abs(u_dphi_dt) * 0.4);
	EMISSION = base_glow + rim_strain;
}
