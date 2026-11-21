"""GPU-only brush overlay.  No scene objects are created."""

from math import cos, pi, sin
from contextlib import contextmanager

import bpy
import gpu
from gpu_extras.batch import batch_for_shader
from mathutils import Vector
from array import array

_highlight_shader = None
_sphere_shader = None
OCCLUDED_OPACITY = 0.25


def highlight_shader():
    """Small clip-space depth bias: retain occlusion without coplanar z fighting."""
    global _highlight_shader
    if _highlight_shader is None:
        info = gpu.types.GPUShaderCreateInfo()
        info.push_constant('MAT4', 'mvp')
        info.push_constant('VEC4', 'color')
        info.vertex_in(0, 'VEC3', 'pos')
        info.fragment_out(0, 'VEC4', 'fragColor')
        info.vertex_source('''
            void main() {
                gl_Position = mvp * vec4(pos, 1.0);
                gl_Position.z -= 0.00002 * gl_Position.w;
            }
        ''')
        info.fragment_source('void main() { fragColor = color; }')
        _highlight_shader = gpu.shader.create_from_info(info)
    return _highlight_shader


def _circle(center, axis_u, axis_v, radius, segments=48):
    return [center + radius * (axis_u * cos(2.0 * pi * i / segments) + axis_v * sin(2.0 * pi * i / segments))
            for i in range(segments + 1)]


def _basis(normal):
    normal = normal.normalized()
    helper = Vector((0.0, 0.0, 1.0)) if abs(normal.z) < 0.9 else Vector((0.0, 1.0, 0.0))
    u = normal.cross(helper).normalized()
    return u, normal.cross(u).normalized()


def _draw_line(shader, points, color, width=1.0):
    batch = batch_for_shader(shader, 'LINE_STRIP', {"pos": points})
    shader.bind()
    shader.uniform_float("color", color)
    gpu.state.line_width_set(width)
    batch.draw(shader)


def _draw_fresnel_shell(center, radius, view_direction, rings=12, segments=32):
    # Analytic sphere intersection avoids low-poly silhouette gaps, back/front
    # triangle overlaps and near-plane clipping when the camera enters the sphere.
    global _sphere_shader
    if _sphere_shader is None:
        info = gpu.types.GPUShaderCreateInfo()
        info.typedef_source('struct SphereUniforms { mat4 inverseVP; mat4 vp; vec4 centerRadius; };')
        info.uniform_buf(0, 'SphereUniforms', 'sphere')
        interface = gpu.types.GPUStageInterfaceInfo('sphere_uv')
        interface.smooth('VEC2', 'ndc')
        info.vertex_out(interface)
        info.vertex_in(0, 'VEC2', 'pos')
        info.fragment_out(0, 'VEC4', 'fragColor')
        info.depth_write('ANY')
        info.vertex_source('void main(){ndc=pos; gl_Position=vec4(pos,0.0,1.0);}')
        info.fragment_source('''
        void main(){
            vec3 center=sphere.centerRadius.xyz;
            float radius=sphere.centerRadius.w;
            vec4 a=sphere.inverseVP*vec4(ndc,-1.0,1.0);
            vec4 b=sphere.inverseVP*vec4(ndc,1.0,1.0);
            vec3 origin=a.xyz/a.w;
            vec3 direction=normalize(b.xyz/b.w-origin);
            vec3 offset=origin-center;
            float along=dot(offset,direction);
            vec3 perpendicular=offset-along*direction;
            float discriminant=radius*radius-dot(perpendicular,perpendicular);
            if(discriminant<0.0) discard;
            float delta=sqrt(discriminant);
            float t=-along-delta;
            if(t<0.0) t=-along+delta;
            if(t<0.0) discard;
            vec3 hit=origin+t*direction;
            vec4 clip=sphere.vp*vec4(hit,1.0);
            float depth=clip.z/clip.w*0.5+0.5;
            if(depth<0.0 || depth>1.0) discard;
            gl_FragDepth=depth;
            float rim=1.0-abs(dot(normalize(hit-center),direction));
            fragColor=vec4(0.60,0.88,1.0,0.015+0.20*rim*rim*rim);
        }''')
        _sphere_shader = gpu.shader.create_from_info(info)
    shader = _sphere_shader
    vp = gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix()
    shader.bind()
    packed = array('f', [v for matrix in (vp.inverted_safe(), vp)
                         for row in matrix.transposed() for v in row] + list(center) + [radius])
    uniform = gpu.types.GPUUniformBuf(packed)
    shader.uniform_block('sphere', uniform)
    batch_for_shader(shader, 'TRIS', {'pos': [(-1,-1),(3,-1),(-1,3)]}).draw(shader)


def _point_shader():
    try:
        return gpu.shader.from_builtin('POINT_UNIFORM_COLOR')
    except ValueError:
        return gpu.shader.from_builtin('UNIFORM_COLOR')


@contextmanager
def _candidate_draw_pass(perspective_matrix, scene_depth):
    mask, depth, blend = gpu.state.depth_mask_get(), gpu.state.depth_test_get(), gpu.state.blend_get()
    try:
        gpu.state.depth_mask_set(False)
        gpu.state.depth_test_set('LESS_EQUAL' if scene_depth else 'NONE')
        gpu.state.blend_set('ALPHA')
        with gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
            gpu.matrix.load_identity()
            if scene_depth:
                perspective_matrix = perspective_matrix.copy()
                perspective_matrix[2] = perspective_matrix[2] - 0.00002 * perspective_matrix[3]
            gpu.matrix.load_projection_matrix(perspective_matrix)
            yield
    finally:
        gpu.state.point_size_set(1.0)
        gpu.state.depth_mask_set(mask)
        gpu.state.depth_test_set(depth)
        gpu.state.blend_set(blend)


def draw_xray_highlight(geometry, perspective_matrix, color=None, *, scene_depth=False):
    """Draw point candidates and object-origin markers."""
    if not isinstance(geometry, dict):
        return
    markers = () if scene_depth else geometry.get('markers', ())
    points = geometry.get('point_preview', ())
    if not len(markers) and not len(points):
        return
    rgb = geometry.get('color', color or (1.0, 0.04, 0.03))
    shader = _point_shader()
    point_opacity = 0.8 if scene_depth else OCCLUDED_OPACITY
    with _candidate_draw_pass(perspective_matrix, scene_depth):
        shader.bind()
        for key, positions, size, opacity in (
            ('markers', markers, 9.0, 0.95), ('point_preview', points, 5.0, point_opacity),
        ):
            if not len(positions):
                continue
            cached = geometry.get(key + '_batch')
            if cached is None or cached[0] != len(positions):
                cached = len(positions), batch_for_shader(shader, 'POINTS', {'pos': positions})
                geometry[key + '_batch'] = cached
            gpu.state.point_size_set(size)
            shader.uniform_float('color', (*rgb, opacity))
            cached[1].draw(shader)


def _mesh_highlight_sizes():
    preferences = bpy.context.preferences
    theme = preferences.themes[0].view_3d
    pixels = max(1.0, getattr(preferences.system, 'pixel_size', 1.0))
    return (theme.vertex_size + 3.0) * pixels, (theme.edge_width + 2.0) * pixels


def _draw_mesh_edges(lines, rgb, opacity, cache):
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    batch = cache.get('mesh_edge_batch') if cache is not None else None
    if batch is None:
        batch = batch_for_shader(shader, 'LINES', {'pos': lines})
        if cache is not None:
            cache['mesh_edge_batch'] = batch
    shader.bind()
    shader.uniform_float('viewportSize', gpu.state.viewport_get()[2:])
    shader.uniform_float('lineWidth', _mesh_highlight_sizes()[1])
    shader.uniform_float('color', (*rgb, opacity))
    batch.draw(shader)


def _draw_vertex_markers(points, rgb, opacity, cache):
    shader = _point_shader()
    batch = cache.get('mesh_vertex_batch') if cache is not None else None
    if batch is None:
        batch = batch_for_shader(shader, 'POINTS', {'pos': points})
        if cache is not None:
            cache['mesh_vertex_batch'] = batch
    shader.bind()
    color = (0.18, 1.0, 0.33) if rgb[1] > rgb[0] else (1.0, 0.30, 0.20)
    gpu.state.point_size_set(_mesh_highlight_sizes()[0])
    shader.uniform_float('color', (*color, opacity))
    batch.draw(shader)


def draw_mesh_components(geometry, perspective_matrix, color=None, *, vertex_markers=False, scene_depth=False):
    """Draw bright visible components in POST_VIEW and a faint guide in POST_PIXEL."""
    if not geometry:
        return
    cache = geometry if isinstance(geometry, dict) else None
    if cache is not None:
        lines = cache.get('mesh_edges', ())
        points = cache.get('mesh_points', ()) if cache.get('vertex_markers') else ()
        color = cache.get('color', color)
    else:
        points, lines, _ = geometry
        if not vertex_markers:
            points = ()
    if not len(lines) and not len(points):
        return
    rgb = color or (1.0, 0.06, 0.02)
    with _candidate_draw_pass(perspective_matrix, scene_depth):
        if len(lines):
            _draw_mesh_edges(lines, rgb, 0.92 if scene_depth else OCCLUDED_OPACITY, cache)
        if len(points):
            _draw_vertex_markers(points, rgb, 1.0 if scene_depth else OCCLUDED_OPACITY, cache)


def _draw_visible_candidates(geometry, color=None, vertex_markers=False):
    if not geometry:
        return
    matrix = gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix()
    if isinstance(geometry, dict) and len(geometry.get('point_preview', ())):
        draw_xray_highlight(geometry, matrix, color, scene_depth=True)
    else:
        draw_mesh_components(geometry, matrix, color, vertex_markers=vertex_markers, scene_depth=True)


def _draw_highlight(shader, geometry, color=None, vertex_markers=False):
    if not geometry:
        return
    if isinstance(geometry, dict):
        rgb = geometry.get('color', color or (1.0, 0.04, 0.03))
        shader = highlight_shader()
        shader.bind()
        shader.uniform_float('mvp', gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix())
        shader.uniform_float('color', (*rgb, 0.22))
        for surface in geometry['objects']:
            if len(surface['triangles']) == 0:
                continue
            if surface['batch'] is None:
                surface['batch'] = batch_for_shader(shader, 'TRIS', {'pos': surface['positions']}, indices=surface['triangles'])
            surface['batch'].draw(shader)
        points = geometry.get('mesh_points', ())
        if len(points) and not geometry.get('vertex_markers'):
            gpu.state.depth_test_set('LESS_EQUAL')
            shader.uniform_float('color', (*rgb, 0.7))
            gpu.state.point_size_set(3.0)
            batch_for_shader(shader, 'POINTS', {'pos': points}).draw(shader)
        return
    points, _, triangles = geometry
    rgb = color or (1.0, 0.06, 0.02)
    shader = highlight_shader()
    shader.bind()
    shader.uniform_float('mvp', gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix())
    if triangles:
        batch = batch_for_shader(shader, 'TRIS', {"pos": triangles})
        shader.bind()
        shader.uniform_float("color", (*rgb, 0.20))
        batch.draw(shader)
    if not points or vertex_markers:
        return
    batch = batch_for_shader(shader, 'POINTS', {"pos": points})
    shader.bind()
    shader.uniform_float("color", (*rgb, 0.90))
    gpu.state.point_size_set(4.0)
    batch.draw(shader)


def draw_selection_trail(geometry):
    """Draw the staged selection even when the brush currently misses."""
    mask, depth, blend = gpu.state.depth_mask_get(), gpu.state.depth_test_get(), gpu.state.blend_get()
    try:
        gpu.state.depth_mask_set(False)
        gpu.state.depth_test_set('LESS_EQUAL')
        gpu.state.blend_set('ALPHA')
        _draw_highlight(None, geometry)
        _draw_visible_candidates(geometry)
    finally:
        gpu.state.line_width_set(1.0)
        gpu.state.point_size_set(1.0)
        gpu.state.depth_mask_set(mask)
        gpu.state.depth_test_set(depth)
        gpu.state.blend_set(blend)


def draw_brush(center, normal, radius, view_direction, highlight_geometry, highlight_color=None,
               *, vertex_markers=False):
    """Draw the contact ring plus an unambiguous world-space wire sphere."""
    if center is None or normal is None or radius <= 0.0:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    previous_depth_mask = gpu.state.depth_mask_get()
    previous_depth_test = gpu.state.depth_test_get()
    previous_blend = gpu.state.blend_get()
    # Overlays must never occlude the mesh or their own subsequent highlight.
    gpu.state.depth_mask_set(False)
    gpu.state.blend_set('ALPHA')
    gpu.state.depth_test_set('LESS_EQUAL')
    try:
        if view_direction is not None:
            _draw_fresnel_shell(center, radius, view_direction)
        ring_u, ring_v = _basis(normal)
        _draw_line(shader, _circle(center, ring_u, ring_v, radius), (0.15, 0.8, 1.0, 0.95), 2.0)
        # Three perpendicular great circles communicate the finite spherical volume.
        for u, v in ((Vector((1, 0, 0)), Vector((0, 1, 0))),
                     (Vector((1, 0, 0)), Vector((0, 0, 1))),
                     (Vector((0, 1, 0)), Vector((0, 0, 1)))):
            _draw_line(shader, _circle(center, u, v, radius, 32), (0.15, 0.8, 1.0, 0.38), 1.0)
        _draw_highlight(shader, highlight_geometry, highlight_color, vertex_markers)
        _draw_visible_candidates(highlight_geometry, highlight_color, vertex_markers)
    finally:
        gpu.state.line_width_set(1.0)
        gpu.state.point_size_set(1.0)
        gpu.state.depth_mask_set(previous_depth_mask)
        gpu.state.depth_test_set(previous_depth_test)
        gpu.state.blend_set(previous_blend)


def draw_status_cursor(x, y, radius, miss, pixel_radius=12.0):
    """Screen-space activity indicator; never invent a selectable depth on a miss."""
    import blf
    blend, depth = gpu.state.blend_get(), gpu.state.depth_test_get()
    try:
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('NONE')
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        color = (0.55, 0.85, 1.0, 0.9)
        for start in range(0, 48, 8):
            points = [(x+pixel_radius*cos(2*pi*i/48), y+pixel_radius*sin(2*pi*i/48)) for i in range(start,start+5)]
            _draw_line(shader, points, color, 1.5)
        if miss:
            blf.position(0, x+19, y+12, 0)
            blf.size(0, 12)
            blf.color(0, *color)
            blf.draw(0, f'Sphere Select  |  R {radius:.4g}  |  No surface')
    finally:
        gpu.state.line_width_set(1.0)
        gpu.state.blend_set(blend)
        gpu.state.depth_test_set(depth)


def draw_menu_radius_status(radius, surface_lock, *, no_surface=False):
    """Persistent brush settings for a temporary Select-menu session."""
    import blf
    blend, depth = gpu.state.blend_get(), gpu.state.depth_test_get()
    try:
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('NONE')
        blf.position(0, 20, 20, 0)
        blf.size(0, 12)
        blf.color(0, 0.55, 0.85, 1.0, 0.9)
        lock = 'On' if surface_lock else 'Off'
        suffix = '  |  No surface' if no_surface else ''
        blf.draw(0, f'Sphere Select  |  Radius {radius:.4g}  |  Surface Lock {lock}  |  Wheel: Resize{suffix}')
    finally:
        gpu.state.blend_set(blend)
        gpu.state.depth_test_set(depth)
