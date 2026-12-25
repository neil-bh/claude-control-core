# build.py: the Blender source of the Tower view's art (server/bin/pwa/tower/). Run by tools/tower-art/build, never
# by the board. Everything is modelled here from primitives (no downloaded assets), rendered with Cycles on the CPU
# with an orthographic camera, and described in a JSON file the page reads (the camera's world-to-pixel matrix, the
# rooms, the lift shaft), so the page can place sprites in the same 3D space the building was rendered in.
#
#   blender -b --python tools/tower-art/build.py -- robots  <outdir>
#   blender -b --python tools/tower-art/build.py -- boss <outdir>      (BOSS_ONLY=idle,walk BOSS_SAMPLES=24 for a quick look)
#   blender -b --python tools/tower-art/build.py -- building <wide|tall> <day|night> <outdir>
#   blender -b --python tools/tower-art/build.py -- lift <outdir>
import bpy, bmesh, math, json, sys, os
from mathutils import Vector, Matrix
from bpy_extras.object_utils import world_to_camera_view

AZ, EL = math.radians(14), math.radians(12)   # the one camera angle every image shares
PPU = 84          # building pixels per world unit
RPPU = 100        # robot sheet pixels per world unit
CELL = (180, 210) # one robot frame
RD, RH, SLAB, SW = 3.4, 2.8, 0.22, 2.4
FH = RH + SLAB


def hexc(h, a=1.0):
    h = h.lstrip('#')
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple((v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for v in c) + (a,)


MATS = {}


def mat(name, col, rough=0.5, metal=0.0, emit=None, estr=0.0, coat=0.0, alpha=1.0, trans=0.0):
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get('Principled BSDF')
    b.inputs['Base Color'].default_value = hexc(col)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    if emit:
        b.inputs['Emission Color'].default_value = hexc(emit)
        b.inputs['Emission Strength'].default_value = estr
    if coat:
        b.inputs['Coat Weight'].default_value = coat
        b.inputs['Coat Roughness'].default_value = 0.08
    if alpha < 1:
        b.inputs['Alpha'].default_value = alpha
    if trans:
        b.inputs['Transmission Weight'].default_value = trans
    MATS[name] = m
    return m


def finish(o, m, bevel=0.0, seg=3, smooth=True):
    o.data.materials.append(m)
    if smooth:
        for p in o.data.polygons:
            p.use_smooth = True
    if bevel > 0:
        bv = o.modifiers.new('bevel', 'BEVEL')
        bv.width, bv.segments, bv.limit_method = bevel, seg, 'ANGLE'
        bv.angle_limit = math.radians(40)
    if smooth:
        wn = o.modifiers.new('wn', 'WEIGHTED_NORMAL')
        wn.keep_sharp = True
    return o


def new_obj(name, bm):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def box(x0, y0, z0, x1, y1, z1, m, bevel=0.02, seg=2, name='box'):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    o = new_obj(name, bm)
    o.location = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
    o.dimensions = (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0))
    bpy.context.view_layer.update()
    apply_scale(o)
    return finish(o, m, min(bevel, 0.45 * min(abs(x1 - x0), abs(y1 - y0), abs(z1 - z0))), seg)


def apply_scale(o):
    s = o.scale.copy()
    for v in o.data.vertices:
        v.co = Vector((v.co.x * s.x, v.co.y * s.y, v.co.z * s.z))
    o.scale = (1, 1, 1)


def cyl(loc, r, h, m, axis='Z', verts=40, bevel=0.0, r2=None, name='cyl'):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=verts, radius1=r, radius2=r if r2 is None else r2, depth=h)
    o = new_obj(name, bm)
    o.location = loc
    if axis == 'X':
        o.rotation_euler = (0, math.radians(90), 0)
    elif axis == 'Y':
        o.rotation_euler = (math.radians(90), 0, 0)
    return finish(o, m, bevel, 3)


def sph(loc, r, m, scale=(1, 1, 1), name='sph'):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=24, radius=r)
    o = new_obj(name, bm)
    o.location = loc
    o.scale = scale
    for p in o.data.polygons:
        p.use_smooth = True
    o.data.materials.append(m)
    return o


def empty(name, loc, parent=None):
    e = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(e)
    e.location = loc
    if parent:
        e.parent = parent
    return e


def child(o, parent):
    """Parent o to parent, keeping where it is in the world."""
    bpy.context.view_layer.update()
    w = o.matrix_world.copy()
    o.parent = parent
    o.matrix_parent_inverse = parent.matrix_world.inverted()
    o.matrix_world = w
    return o


def area(loc, size, energy, col='#ffffff', rot=(0, 0, 0), sy=None):
    d = bpy.data.lights.new('area', 'AREA')
    d.energy, d.color = energy, hexc(col)[:3]
    d.shape = 'RECTANGLE'
    d.size, d.size_y = size, sy or size
    o = bpy.data.objects.new('area', d)
    o.location, o.rotation_euler = loc, rot
    bpy.context.scene.collection.objects.link(o)
    return o


def point(loc, energy, col='#ffffff', r=0.15):
    d = bpy.data.lights.new('pt', 'POINT')
    d.energy, d.color, d.shadow_soft_size = energy, hexc(col)[:3], r
    o = bpy.data.objects.new('pt', d)
    o.location = loc
    bpy.context.scene.collection.objects.link(o)
    return o


def sun(energy, col, az, el, angle=8):
    d = bpy.data.lights.new('sun', 'SUN')
    d.energy, d.color, d.angle = energy, hexc(col)[:3], math.radians(angle)
    o = bpy.data.objects.new('sun', d)
    o.rotation_euler = (math.radians(90 - el), 0, math.radians(az))
    bpy.context.scene.collection.objects.link(o)
    return o


def world(col, strength):
    w = bpy.data.worlds.new('w')
    w.use_nodes = True
    bg = w.node_tree.nodes['Background']
    bg.inputs[0].default_value = hexc(col)
    bg.inputs[1].default_value = strength
    bpy.context.scene.world = w


def setup(samples=96, transparent=True, look=None):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    MATS.clear()
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = samples
    sc.cycles.use_adaptive_sampling = True
    try:
        sc.cycles.use_denoising = True
        sc.cycles.denoiser = 'OPENIMAGEDENOISE'
    except Exception as e:  # a build without the denoiser still renders, with more samples
        print('no denoiser:', e)
        sc.cycles.use_denoising = False
        sc.cycles.samples = samples * 3
    sc.cycles.max_bounces = 6
    sc.render.film_transparent = transparent
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGBA'
    sc.view_settings.view_transform = 'Standard'
    if look:
        try:
            sc.view_settings.look = look
        except Exception as e:
            print('no look', look, e)
    sc.render.threads_mode = 'AUTO'
    return sc


def cam_axes():
    """right, up, forward of the shared camera, in world space."""
    f = Vector((-math.sin(AZ) * math.cos(EL), math.cos(AZ) * math.cos(EL), -math.sin(EL)))
    r = Vector((math.cos(AZ), math.sin(AZ), 0))
    u = r.cross(f)
    return r, u, f


def camera_fit(lo, hi, ppu, pad=0.25, fixed=None):
    """An orthographic camera at the shared angle framing the world box lo..hi (or a fixed (w,h,centre) frame).
    Returns (cam, W, H, M) where M maps world (x,y,z,1) to pixel (px,py)."""
    sc = bpy.context.scene
    r, u, f = cam_axes()
    if fixed:
        wu, hu, c = fixed
        cr, cu = c.dot(r), c.dot(u)
    else:
        pts = [Vector((x, y, z)) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
        rs, us = [p.dot(r) for p in pts], [p.dot(u) for p in pts]
        wu, hu = max(rs) - min(rs) + 2 * pad, max(us) - min(us) + 2 * pad
        cr, cu = (max(rs) + min(rs)) / 2, (max(us) + min(us)) / 2
    W, H = int(round(wu * ppu / 2)) * 2, int(round(hu * ppu / 2)) * 2
    wu, hu = W / ppu, H / ppu
    d = bpy.data.cameras.new('cam')
    d.type = 'ORTHO'
    d.ortho_scale = max(wu, hu)
    d.clip_start, d.clip_end = 0.1, 400
    o = bpy.data.objects.new('cam', d)
    bpy.context.scene.collection.objects.link(o)
    o.location = r * cr + u * cu - f * 120
    o.rotation_euler = (-f).to_track_quat('Z', 'Y').to_euler()
    sc.camera = o
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = W, H, 100
    bpy.context.view_layer.update()

    def px(p):
        v = world_to_camera_view(sc, o, Vector(p))
        return (v.x * W, (1 - v.y) * H)
    o0, ox, oy, oz = px((0, 0, 0)), px((1, 0, 0)), px((0, 1, 0)), px((0, 0, 1))
    M = {'o': [round(o0[0], 3), round(o0[1], 3)],
         'x': [round(ox[0] - o0[0], 4), round(ox[1] - o0[1], 4)],
         'y': [round(oy[0] - o0[0], 4), round(oy[1] - o0[1], 4)],
         'z': [round(oz[0] - o0[0], 4), round(oz[1] - o0[1], 4)]}
    return o, W, H, M


def render(path):
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


# ------------------------------------------------------------------ the robot (CC)
# CC ("See-See"), the astro buddy: the same character as the 2D mascot in board_overview.js. The colour sheet has one
# baked accent colour (teal, the 2D mock's project colour); the wear pass (robots()) lets the page paint the session's
# own colour over it, and the light pass is tinted per state.
SHELL, VISOR, ACCENT, ACCENT2, CORAL = '#eef1f8', '#0b1020', '#2dd4bf', '#15806f', '#ee7d52'
BZ = 0.57                    # the body's pivot (the middle of the torso) above the floor while it hovers
SHO = (0.43, 0.0, 0.66)      # a shoulder (x is mirrored for the left one)
UA, FA = 0.15, 0.16          # upper arm and forearm lengths
CRATE = (0.0, -0.6, 0.5)     # the carried crate's centre


def bake(o):
    """Apply o's modifiers for good (so a boolean can use the result)."""
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
    o.modifiers.clear()
    o.data = me
    return o


def arm_dirs(d1, d2, thumb=(0, -1, 0), open=False):
    """One arm's pose: the directions of the upper arm and the forearm (x = outwards, -y = forwards, z = up), where the
    thumb points, and whether the hand is open (four fingers) or a fist."""
    return (d1, d2, thumb, open)


REST = arm_dirs((0.62, 0.0, -0.78), (0.1, -0.18, -1.0))


def build_robot():
    """CC, Claude Control's astro buddy, in the round: a big rounded white glossy helmet with a dark visor, ear pods
    and sleeves in the accent colour, a short white torso with a round chest window, glove hands, and no legs: it
    hovers on a small nozzle. The eyes, antenna tip, chest light and thruster flame are the parts that glow (the light
    pass). Returns the handles used to pose it."""
    shell = mat('shell', SHELL, 0.22, 0.0, coat=1.0)
    visor = mat('visor', VISOR, 0.08, 0.0, coat=1.0)
    accent = mat('accent', ACCENT, 0.32, 0.0, coat=0.6)
    accent2 = mat('accent2', ACCENT2, 0.38, 0.0, coat=0.4)
    joint = mat('joint', '#1b2236', 0.4, 0.2, coat=0.3)
    glow = mat('glow', '#3a4563', 0.25, coat=0.6)   # unlit in the colour pass; the light pass below turns it on
    flamem = mat('flame', '#000000', 1.0)           # the flame is only in the light pass
    root = empty('root', (0, 0, 0))
    bodyE = empty('bodyE', (0, 0, BZ), root)
    # torso: a short rounded pod with a round dark window in the chest
    torso = box(-0.37, -0.26, 0.33, 0.37, 0.26, 0.8, shell, bevel=0.21, seg=10, name='torso')
    chestring = cyl((0, -0.252, 0.555), 0.14, 0.04, visor, axis='Y', bevel=0.012, name='chestring')
    chest = cyl((0, -0.262, 0.555), 0.085, 0.03, glow, axis='Y', name='chestlight')
    nozzle = cyl((0, 0, 0.29), 0.11, 0.15, joint, r2=0.19, bevel=0.015, name='nozzle')
    flameE = empty('flameE', (0, 0, 0.25 - BZ), bodyE)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=0.004, radius2=0.115, depth=0.2)
    for v in bm.verts:
        v.co.z -= 0.1                                # the flame hangs from its origin, so scaling it lengthens it downwards
    flame = new_obj('flame', bm)
    flame.location = (0, 0, 0.25)
    finish(flame, flamem)
    child(flame, flameE)
    for o in (torso, chestring, chest, nozzle):
        child(o, bodyE)
    # the helmet: a big rounded box; the visor is the front of a slightly larger copy, cut to a rounded window
    headE = empty('headE', (0, 0, 0.8 - BZ), bodyE)
    head = box(-0.53, -0.39, 0.74, 0.53, 0.39, 1.56, shell, bevel=0.345, seg=14, name='head')
    vis = box(-0.53, -0.39, 0.74, 0.53, 0.39, 1.56, visor, bevel=0.345, seg=14, name='visor')
    bake(vis)
    for v in vis.data.vertices:
        v.co = Vector((v.co.x * 1.012, v.co.y * 1.05, v.co.z * 1.012))
    cut = box(-0.395, -0.7, 0.925, 0.395, -0.06, 1.395, visor, bevel=0.2, seg=10, name='cut')
    bake(cut)
    bo = vis.modifiers.new('cut', 'BOOLEAN')
    bo.operation, bo.object, bo.solver = 'INTERSECT', cut, 'EXACT'
    bake(vis)
    bpy.data.objects.remove(cut)
    vis.data.set_sharp_from_angle(angle=math.radians(35))
    eyes, lids = [], []
    for sx in (-1, 1):
        eyes.append(sph((sx * 0.17, -0.408, 1.15), 0.085, glow, (1, 0.36, 1.22), 'eye'))
        pts = [Vector((sx * 0.17 + 0.095 * t, -0.428, 1.165 - 0.055 * (1 - t * t))) for t in (-1, -0.66, -0.33, 0, 0.33, 0.66, 1)]
        for a, b in zip(pts, pts[1:]):
            lids.append(rod(a, b, 0.03, glow, 'lid'))
        for p in pts:
            lids.append(sph(tuple(p), 0.03, glow, name='lidj'))
    earL = box(-0.625, -0.14, 0.96, -0.5, 0.14, 1.34, accent, bevel=0.06, seg=6, name='earL')
    earR = box(0.5, -0.14, 0.96, 0.625, 0.14, 1.34, accent, bevel=0.06, seg=6, name='earR')
    ant = cyl((0, 0, 1.63), 0.026, 0.16, joint, name='ant')
    antb = cyl((0, 0, 1.565), 0.07, 0.035, joint, name='antbase', bevel=0.01)
    tip = sph((0, 0, 1.755), 0.078, glow, name='anttip')
    for o in [head, vis, earL, earR, ant, antb, tip] + eyes + lids:
        child(o, headE)
    arms = {}
    fingers = {}
    for side, sx in (('L', -1), ('R', 1)):
        s = Vector((sx * SHO[0], SHO[1], SHO[2]))
        up = empty('up' + side, s - Vector((0, 0, BZ)), bodyE)
        up.rotation_mode = 'QUATERNION'
        ball = sph(tuple(s), 0.1, accent2, name='shoulder' + side)
        sleeve = cyl((s.x, s.y, s.z - UA / 2), 0.076, UA, accent, bevel=0.03, name='sleeve' + side)
        elbow = sph((s.x, s.y, s.z - UA), 0.082, accent, name='elbow' + side)
        for o in (ball, sleeve, elbow):
            child(o, up)
        fo = empty('fo' + side, s - Vector((0, 0, BZ)), bodyE)
        fo.rotation_mode = 'QUATERNION'
        fore = cyl((s.x, s.y, s.z - FA * 0.4), 0.076, FA * 0.8, accent, bevel=0.03, name='fore' + side)
        cuff = cyl((s.x, s.y, s.z - FA * 0.84), 0.092, 0.07, accent2, bevel=0.015, name='cuff' + side)
        hz = s.z - FA - 0.075
        hand = sph((s.x, s.y, hz), 0.112, shell, name='hand' + side)
        thumb = sph((s.x, s.y + 0.1, hz + 0.02), 0.052, shell, name='thumb' + side)
        fl = []
        for fy in (0.085, 0.03, -0.03, -0.085):
            f = sph((s.x, s.y + fy * 1.15, hz - 0.125 + abs(fy) * 0.35), 0.04, shell, (1, 1, 1.75), 'finger' + side)
            f.rotation_euler = (math.radians(-fy * 300), 0, 0)
            fl.append(f)
        for o in [fore, cuff, hand, thumb] + fl:
            child(o, fo)
        arms[side] = (up, fo, sx)
        fingers[side] = fl
    # the task crate, carried in both hands (hidden unless a frame asks for it)
    cx, cy, cz = CRATE
    crateE = empty('crateE', (cx, cy, cz - BZ), bodyE)
    cr = box(cx - 0.22, cy - 0.22, cz - 0.2, cx + 0.22, cy + 0.22, cz + 0.2, mat('crate', '#1a2238', 0.3, 0.3, coat=0.5), bevel=0.05, seg=4, name='crate')
    stripes = [box(cx - 0.225, cy - 0.225, cz - 0.035, cx + 0.225, cy + 0.225, cz + 0.035, glow, bevel=0.0, name='cratestripe'),
               box(cx - 0.07, cy - 0.228, cz - 0.12, cx + 0.07, cy - 0.22, cz + 0.12, glow, bevel=0.0, name='cratemark')]
    for o in [cr] + stripes:
        child(o, crateE)
    return {'root': root, 'body': bodyE, 'head': headE, 'arms': arms, 'fingers': fingers, 'eyes': eyes, 'lids': lids,
            'flameE': flameE, 'flame': flame, 'crate': crateE, 'crate_objs': [cr] + stripes, 'light': False}


def _frame(d, t):
    """A rotation whose -Z runs along d and whose +Y leans towards t (the thumb's side of the hand)."""
    Z = -Vector(d).normalized()
    t = Vector(t)
    Y = t - t.dot(Z) * Z
    if Y.length < 1e-3:
        Y = Vector((0, -1, 0)) - Vector((0, -1, 0)).dot(Z) * Z
    Y.normalize()
    X = Y.cross(Z)
    return Matrix((X, Y, Z)).transposed().to_quaternion()


def pose(R, heading=0, bob=0.0, lean=0.0, head=(0, 0), aL=REST, aR=REST, crate=False, drop=0.0, roll=0.0, flame=1.0, shut=False):
    """Angles in degrees. An arm is arm_dirs(...). drop lowers the hover; flame is the thruster flame's length;
    shut closes the eyes (two sleepy arcs)."""
    r = math.radians
    for o in bpy.data.objects:
        if o.type == 'MESH':
            o.hide_render = False
    R['root'].rotation_euler = (0, 0, r(heading))
    R['body'].location = (0, 0, BZ + bob - drop)
    R['body'].rotation_euler = (r(lean), r(roll), 0)
    R['head'].rotation_euler = (r(head[0]), 0, r(head[1]))
    for side, a in (('L', aL), ('R', aR)):
        up, fo, sx = R['arms'][side]
        d1, d2, th, op = a
        d1, d2, th = (Vector((sx * v[0], v[1], v[2])) for v in (d1, d2, th))
        up.rotation_quaternion = _frame(d1, d2)
        fo.location = up.location + d1.normalized() * UA
        fo.rotation_quaternion = _frame(d2, th)
        for f in R['fingers'][side]:
            f.hide_render = not op
    for o in R['eyes']:
        o.hide_render = shut
    for o in R['lids']:
        o.hide_render = not shut
    R['flameE'].scale = (0.75 + 0.25 * flame, 0.75 + 0.25 * flame, flame)
    R['flame'].hide_render = not R['light']
    for o in R['crate_objs']:
        o.hide_render = not crate
    bpy.context.view_layer.update()


def robot_frames():
    """(name, pose kwargs) for every cell of the sheet, in order. CC has no legs: "walk" is a hover-glide (leaning
    forward, a longer flame, the arms trailing and swinging a little), "sleep" is settled low with its eyes shut."""
    A = arm_dirs
    F = [('stand', dict())]
    for i in range(8):
        p = 2 * math.pi * i / 8
        s = math.sin(p)
        F.append(('walk%d' % i, dict(heading=62, bob=0.035 + 0.035 * math.cos(p), lean=11 + 3 * s, roll=3 * math.cos(p), flame=1.2 + 0.25 * math.cos(2 * p),
                                    aL=A((0.5, 0.25 + 0.3 * s, -0.8), (0.2, 0.7 + 0.45 * s, -0.75)),
                                    aR=A((0.5, 0.25 - 0.3 * s, -0.8), (0.2, 0.7 - 0.45 * s, -0.75)), head=(-5, -8))))
    for i in range(8):
        p = 2 * math.pi * i / 8
        F.append(('carry%d' % i, dict(heading=62, bob=0.025 + 0.025 * math.cos(p), lean=5, flame=1.2 + 0.25 * math.cos(2 * p),
                                     aL=A((0.2, -0.6, -0.8), (-0.45, -1.0, 0.0), (0, 0, 1)),
                                     aR=A((0.2, -0.6, -0.8), (-0.45, -1.0, 0.0), (0, 0, 1)), head=(0, -8), crate=True)))
    for i in range(6):
        p = 2 * math.pi * i / 6
        s = math.sin(p)
        F.append(('work%d' % i, dict(heading=38, lean=5, bob=0.012 * math.sin(2 * p), flame=1.1,
                                    aL=A((0.55, -0.35, -0.75), (-0.45, -1.0, 0.05 + 0.45 * s), (-1, 0, 0.3)),
                                    aR=A((0.55, -0.35, -0.75), (-0.45, -1.0, 0.05 - 0.45 * s), (-1, 0, 0.3)),
                                    head=(5 + 3 * s, -4 + 6 * s))))
    for i in range(6):
        p = 2 * math.pi * i / 6
        s = math.sin(p)
        F.append(('wave%d' % i, dict(bob=0.03 * abs(s), roll=3 * s, head=(-5, 0), flame=1.15,
                                    aR=A((0.8, -0.15, 0.6), (0.05 + 0.4 * s, -0.2, 1.0), (-1, 0, 0), True))))
    F.append(('sleep', dict(drop=0.2, lean=4, head=(10, 0), flame=0.4, shut=True,
                            aL=A((0.4, 0, -1.0), (0.0, -0.1, -1.0)), aR=A((0.4, 0, -1.0), (0.0, -0.1, -1.0)))))
    up = A((1.0, -0.05, 0.6), (0.3, -0.15, 1.0), (-1, 0, 0), True)
    F.append(('cheer', dict(heading=28, bob=0.05, lean=-5, head=(-9, -4), flame=1.6, aL=up, aR=up)))
    F.append(('crate', None))
    return F


def crate_alone(R):
    """Only the crate, standing on the floor at the origin."""
    for o in bpy.data.objects:
        if o.type == 'MESH':
            o.hide_render = o not in R['crate_objs']
    R['root'].rotation_euler = (0, 0, math.radians(20))
    R['body'].location, R['body'].rotation_euler = (-CRATE[0], -CRATE[1], BZ - (CRATE[2] - 0.2)), (0, 0, 0)
    bpy.context.view_layer.update()


def robots(out):
    only = [s for s in os.environ.get('ROBOT_ONLY', '').split(',') if s]    # a quick look at a few frames
    sc = setup(samples=int(os.environ.get('ROBOT_SAMPLES', '128')))
    R = build_robot()
    world('#dfe6f5', 0.6)
    r, u, f = cam_axes()
    sun(2.1, '#fff4e6', -38, 52, 14)
    area(tuple(-f * 6 + u * 3 - r * 4), 5, 240, '#e8f0ff', rot=(math.radians(62), 0, math.radians(-50)))
    area((2.5, 2.5, 2.2), 3, 160, '#9fc2ff', rot=(math.radians(-70), 0, math.radians(140)))   # cool rim from behind
    cw, ch = CELL[0] / RPPU, CELL[1] / RPPU
    # frame the cell so the floor under the robot (world origin) sits 0.2 units above the bottom edge, centred across
    c = r * 0 + u * (ch / 2 - 0.2)
    cam, W, H, M = camera_fit(None, None, RPPU, fixed=(cw, ch, c))
    F = robot_frames()
    names = [n for n, _ in F]
    blackm = mat('black', '#000000', 1.0)
    blackm.node_tree.nodes['Principled BSDF'].inputs['Specular IOR Level'].default_value = 0.0

    def frames(prefix):
        for idx, (name, kw) in enumerate(F):
            if only and name not in only:
                continue
            if kw is None:
                crate_alone(R)
            else:
                pose(R, **kw)
            render(os.path.join(out, '%s_%02d.png' % (prefix, idx)))
    frames('rb')
    # the wear pass: the parts that wear a colour (ear pods and sleeves; shoulder balls and cuffs a shade darker) painted
    # a neutral white and grey and lit exactly like the colour pass ('ra'), so the page can multiply the session's colour
    # into their shading; then where those parts show ('rk': they alone are lit, everything else hides them in black)
    wear = (MATS['accent'], MATS['accent2'])
    for m, grey in zip(wear, ('#f2f2f2', '#969696')):
        m.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = hexc(grey)
    frames('ra')
    sc.render.film_transparent = False
    world('#000000', 0)
    for o in bpy.data.objects:
        if o.type == 'LIGHT':
            o.hide_render = True
    whitem = mat('maskwhite', '#000000', 1.0, emit='#ffffff', estr=1.0)
    whitem.node_tree.nodes['Principled BSDF'].inputs['Specular IOR Level'].default_value = 0.0
    slots = []
    for o in bpy.data.objects:
        if o.type == 'MESH':
            for i, s in enumerate(o.material_slots):
                slots.append((o, i, s.material))
                o.data.materials[i] = whitem if s.material in wear else blackm
    sc.cycles.samples, sc.cycles.use_denoising = 12, False
    sc.cycles.max_bounces = 0
    frames('rk')
    for o, i, m in slots:
        o.data.materials[i] = m
    # the light pass: everything black except the parts that glow, on black, so the page can tint them per state
    sc.render.film_transparent = False
    world('#000000', 0)
    for o in bpy.data.objects:
        if o.type == 'LIGHT':
            o.hide_render = True
    glowm = MATS['glow']
    glowm.node_tree.nodes['Principled BSDF'].inputs['Emission Color'].default_value = (1, 1, 1, 1)
    glowm.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = 1.0
    glowm.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0, 0, 0, 1)
    # the flame: brightest at the nozzle, fading to its tip and towards its edge
    fm = MATS['flame']
    nt = fm.node_tree
    nt.nodes.clear()
    tc, sep, mr = nt.nodes.new('ShaderNodeTexCoord'), nt.nodes.new('ShaderNodeSeparateXYZ'), nt.nodes.new('ShaderNodeMapRange')
    lw, inv, mul = nt.nodes.new('ShaderNodeLayerWeight'), nt.nodes.new('ShaderNodeMath'), nt.nodes.new('ShaderNodeMath')
    em, outn = nt.nodes.new('ShaderNodeEmission'), nt.nodes.new('ShaderNodeOutputMaterial')
    inv.operation = 'SUBTRACT'
    inv.inputs[0].default_value = 1.15
    mr.inputs['From Min'].default_value, mr.inputs['From Max'].default_value = -0.2, -0.02
    mr.inputs['To Min'].default_value, mr.inputs['To Max'].default_value = 0.0, 1.7
    lw.inputs['Blend'].default_value = 0.35
    mul.operation = 'MULTIPLY'
    mul.use_clamp = True
    em.inputs['Color'].default_value = (1, 1, 1, 1)
    nt.links.new(tc.outputs['Object'], sep.inputs[0])
    nt.links.new(sep.outputs['Z'], mr.inputs['Value'])
    nt.links.new(mr.outputs['Result'], mul.inputs[0])
    nt.links.new(lw.outputs['Facing'], inv.inputs[1])
    nt.links.new(inv.outputs[0], mul.inputs[1])
    nt.links.new(mul.outputs[0], em.inputs['Strength'])
    nt.links.new(em.outputs[0], outn.inputs['Surface'])
    R['light'] = True
    for o in bpy.data.objects:
        if o.type == 'MESH':
            for i, s in enumerate(o.material_slots):
                if s.material is not glowm and s.material is not fm:
                    o.data.materials[i] = blackm
    sc.cycles.samples, sc.cycles.use_denoising = 12, False
    sc.cycles.max_bounces = 0
    frames('rm')
    json.dump({'cell': list(CELL), 'ppu': RPPU, 'anchor': M['o'], 'frames': names}, open(os.path.join(out, 'robots.json'), 'w'))


# ------------------------------------------------------------------ Gemini's robot
# Gemini (11 Dec): the second model's own figure, nothing like CC. The same character as gemParts() in
# board_overview.js: a faceted crystal head with twin antenna fins, one four-point spark for an eye, a body tapering to
# a point over a hover ring, loose floating mitts, a shell running blue to violet to rose. The chest plate is blank: the
# page writes the model on it (H, C, Ne, Ar), at the spot gemini.json records for every frame.
CHEST = (0.0, -0.285, 0.62)


def gem_mat():
    """Glossy, blue at the top through violet to rose at the bottom (by height)."""
    m = bpy.data.materials.new('gemshell')
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes.get('Principled BSDF')
    geo, sep = nt.nodes.new('ShaderNodeNewGeometry'), nt.nodes.new('ShaderNodeSeparateXYZ')
    mr, ramp = nt.nodes.new('ShaderNodeMapRange'), nt.nodes.new('ShaderNodeValToRGB')
    mr.inputs['From Min'].default_value, mr.inputs['From Max'].default_value = 0.35, 1.65
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.0, hexc('#d9609f')
    el[1].position, el[1].color = 1.0, hexc('#55a4ff')
    mid = ramp.color_ramp.elements.new(0.5)
    mid.color = hexc('#7a63ee')
    nt.links.new(geo.outputs['Position'], sep.inputs[0])
    nt.links.new(sep.outputs['Z'], mr.inputs['Value'])
    nt.links.new(mr.outputs['Result'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], b.inputs['Base Color'])
    b.inputs['Roughness'].default_value = 0.24
    b.inputs['Coat Weight'].default_value = 1.0
    b.inputs['Coat Roughness'].default_value = 0.08
    return m


def slab(pts, y0, y1, m, bevel=0.0, seg=4, name='slab'):
    """The outline pts [(x, z)] seen from the front, extruded from y0 to y1."""
    bm = bmesh.new()
    a = [bm.verts.new((x, y0, z)) for x, z in pts]
    b = [bm.verts.new((x, y1, z)) for x, z in pts]
    bm.faces.new(a)
    bm.faces.new(list(reversed(b)))
    for i in range(len(pts)):
        j = (i + 1) % len(pts)
        bm.faces.new((a[j], a[i], b[i], b[j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = new_obj(name, bm)
    finish(o, m, bevel=bevel, seg=seg)
    if hasattr(o.data, 'set_sharp_from_angle'):
        o.data.set_sharp_from_angle(angle=math.radians(40))
    return o


def spark_pts(cx, cz, rx, rz, n=8):
    """A four-point star with hollow sides."""
    tips = [(cx, cz + rz), (cx + rx, cz), (cx, cz - rz), (cx - rx, cz)]
    out = []
    for i in range(4):
        a, b = tips[i], tips[(i + 1) % 4]
        k = (cx + (a[0] - cx + b[0] - cx) * 0.2, cz + (a[1] - cz + b[1] - cz) * 0.2)
        for s in range(n):
            t = s / n
            out.append(tuple((1 - t) ** 2 * a[j] + 2 * (1 - t) * t * k[j] + t * t * b[j] for j in (0, 1)))
    return out


def stadium(cx, cz, w, h, n=12):
    r = h / 2
    pts = []
    for sx, a0 in ((1, -90), (-1, 90)):
        for i in range(n + 1):
            a = math.radians(a0 + 180 * i / n)
            pts.append((cx + sx * (w / 2 - r) + r * math.cos(a), cz + r * math.sin(a)))
    return pts


def gem(loc, r, m, name='gem'):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=1, radius=r)
    o = new_obj(name, bm)
    o.location = loc
    finish(o, m, bevel=r * 0.18, seg=3, smooth=False)
    return o


def build_gemini():
    shell = gem_mat()
    visor = mat('visor', VISOR, 0.08, 0.0, coat=1.0)
    ink = mat('joint', '#1b2236', 0.4, 0.2, coat=0.3)
    glow = mat('glow', '#3a4563', 0.25, coat=0.6)
    flamem = mat('flame', '#000000', 1.0)
    root = empty('root', (0, 0, 0))
    bodyE = empty('bodyE', (0, 0, BZ), root)
    torso = slab([(-0.36, 0.8), (0.36, 0.8), (0.39, 0.72), (0.09, 0.34), (0.0, 0.3), (-0.09, 0.34), (-0.39, 0.72)],
                 -0.22, 0.22, shell, bevel=0.09, seg=6, name='torso')
    hexp = [(0.2 * math.cos(math.radians(60 * i)), CHEST[2] + 0.155 * math.sin(math.radians(60 * i))) for i in range(6)]
    plate = slab(hexp, -0.262, -0.2, visor, bevel=0.012, name='chestplate')
    chestE = empty('chestE', (CHEST[0], CHEST[1], CHEST[2] - BZ), bodyE)
    ring = None
    bpy.ops.mesh.primitive_torus_add(major_radius=0.2, minor_radius=0.032, location=(0, 0, 0.17))
    ring = bpy.context.object
    finish(ring, flamem)
    flameE = empty('flameE', (0, 0, 0.17 - BZ), bodyE)
    for o in (torso, plate):
        child(o, bodyE)
    child(ring, flameE)
    headE = empty('headE', (0, 0, 0.82 - BZ), bodyE)
    half = [(0.09, 0.82), (0.47, 0.94), (0.55, 1.02), (0.55, 1.4), (0.47, 1.5), (0.1, 1.64)]
    head = slab(half + [(-x, z) for x, z in reversed(half)], -0.33, 0.33, shell, bevel=0.13, seg=8, name='head')
    face = slab(stadium(0, 1.21, 0.86, 0.46), -0.358, -0.28, visor, bevel=0.02, name='visor')
    eyes = [slab(spark_pts(0, 1.21, 0.19, 0.19), -0.385, -0.35, glow, name='eye'),
            sph((-0.3, -0.358, 1.21), 0.034, glow, (1, 0.5, 1), 'dotL'), sph((0.3, -0.358, 1.21), 0.034, glow, (1, 0.5, 1), 'dotR')]
    lids = []
    pts = [Vector((0.2 * t, -0.378, 1.215 - 0.06 * (1 - t * t))) for t in (-1, -0.66, -0.33, 0, 0.33, 0.66, 1)]
    for a, b in zip(pts, pts[1:]):
        lids.append(rod(a, b, 0.032, glow, 'lid'))
    fins, tips = [], []
    for sx in (-1, 1):
        fins.append(slab([(sx * 0.16, 1.53), (sx * 0.68, 1.76), (sx * 0.5, 1.4)], -0.06, 0.06, shell, bevel=0.025, name='fin'))
        tips.append(slab(spark_pts(sx * 0.68, 1.76, 0.11, 0.11), -0.075, -0.035, glow, name='fintip'))
    for o in [head, face] + eyes + lids + fins + tips:
        child(o, headE)
    arms, fingers = {}, {}
    for side, sx in (('L', -1), ('R', 1)):
        s = Vector((sx * SHO[0], SHO[1], SHO[2]))
        up = empty('up' + side, s - Vector((0, 0, BZ)), bodyE)
        up.rotation_mode = 'QUATERNION'
        fo = empty('fo' + side, s - Vector((0, 0, BZ)), bodyE)
        fo.rotation_mode = 'QUATERNION'
        hand = gem((s.x + sx * 0.04, s.y, s.z - FA - 0.08), 0.12, shell, 'hand' + side)
        child(hand, fo)
        arms[side] = (up, fo, sx)
        fingers[side] = []
    cx, cy, cz = CRATE
    crateE = empty('crateE', (cx, cy, cz - BZ), bodyE)
    cr = box(cx - 0.22, cy - 0.22, cz - 0.2, cx + 0.22, cy + 0.22, cz + 0.2, mat('crate', '#1a2238', 0.3, 0.3, coat=0.5), bevel=0.05, seg=4, name='crate')
    stripes = [box(cx - 0.225, cy - 0.225, cz - 0.035, cx + 0.225, cy + 0.225, cz + 0.035, glow, bevel=0.0, name='cratestripe')]
    for o in [cr] + stripes:
        child(o, crateE)
    del ink
    return {'root': root, 'body': bodyE, 'head': headE, 'arms': arms, 'fingers': fingers, 'eyes': eyes, 'lids': lids,
            'flameE': flameE, 'flame': ring, 'crate': crateE, 'crate_objs': [cr] + stripes, 'chest': chestE, 'light': False}


def gemini(out):
    """The Gemini sheet and its light pass, in CC's frames, cell and camera, plus where the chest is in each frame."""
    only = [s for s in os.environ.get('ROBOT_ONLY', '').split(',') if s]
    sc = setup(samples=int(os.environ.get('ROBOT_SAMPLES', '128')))
    R = build_gemini()
    world('#dfe6f5', 0.6)
    r, u, f = cam_axes()
    sun(2.1, '#fff4e6', -38, 52, 14)
    area(tuple(-f * 6 + u * 3 - r * 4), 5, 240, '#e8f0ff', rot=(math.radians(62), 0, math.radians(-50)))
    area((2.5, 2.5, 2.2), 3, 160, '#9fc2ff', rot=(math.radians(-70), 0, math.radians(140)))
    cw, ch = CELL[0] / RPPU, CELL[1] / RPPU
    cam, W, H, M = camera_fit(None, None, RPPU, fixed=(cw, ch, r * 0 + u * (ch / 2 - 0.2)))
    F = robot_frames()
    chest = []

    def frames(prefix, mark=False):
        for idx, (name, kw) in enumerate(F):
            if kw is None:
                crate_alone(R)
            else:
                pose(R, **kw)
            if mark:
                spot = None
                if kw is not None and not kw.get('crate'):
                    w = R['chest'].matrix_world
                    if (w.to_3x3() @ Vector((0, -1, 0))).normalized().dot(-f) > 0.25:  # the chest faces us
                        p = w.translation
                        spot = [round(M['o'][i] + p.x * M['x'][i] + p.y * M['y'][i] + p.z * M['z'][i], 1) for i in (0, 1)]
                chest.append(spot)
            if only and name not in only:
                continue
            render(os.path.join(out, '%s_%02d.png' % (prefix, idx)))
    frames('gb', mark=True)
    blackm = mat('black', '#000000', 1.0)
    blackm.node_tree.nodes['Principled BSDF'].inputs['Specular IOR Level'].default_value = 0.0
    sc.render.film_transparent = False
    world('#000000', 0)
    for o in bpy.data.objects:
        if o.type == 'LIGHT':
            o.hide_render = True
    glowm = MATS['glow']
    b = glowm.node_tree.nodes['Principled BSDF']
    b.inputs['Emission Color'].default_value = (1, 1, 1, 1)
    b.inputs['Emission Strength'].default_value = 1.0
    b.inputs['Base Color'].default_value = (0, 0, 0, 1)
    fm = MATS['flame']
    b = fm.node_tree.nodes['Principled BSDF']   # the hover ring: lit evenly
    b.inputs['Emission Color'].default_value = (1, 1, 1, 1)
    b.inputs['Emission Strength'].default_value = 1.0
    R['light'] = True
    for o in bpy.data.objects:
        if o.type == 'MESH':
            for i, s in enumerate(o.material_slots):
                if s.material is not glowm and s.material is not fm:
                    o.data.materials[i] = blackm
    sc.cycles.samples, sc.cycles.use_denoising = 12, False
    sc.cycles.max_bounces = 0
    frames('gm')
    json.dump({'cell': list(CELL), 'ppu': RPPU, 'anchor': M['o'], 'frames': [n for n, _ in F], 'chest': chest},
              open(os.path.join(out, 'gemini.json'), 'w'))


# ------------------------------------------------------------------ the boss
BPPU = 80          # boss sheet pixels per world unit
BCELL = (180, 216)  # one boss frame (a taller, wider cell than a robot's: arms go up and out)
JACKET, JACKET2, SKIN, HAIR, SLACKS, SHIRT = '#1f7a78', '#17605f', '#a46f4a', '#17120e', '#252c42', '#f3f5fa'


def rod(p0, p1, r, m, name='rod', r2=None):
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    o = cyl(tuple((p0 + p1) / 2), r, d.length, m, verts=20, r2=r2, name=name)
    o.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
    return o


def pivot(name, loc, parent, mode='XYZ'):
    e = empty(name, loc)
    e.rotation_mode = mode
    return child(e, parent) if parent else e


def build_boss():
    """The owner as the Tower's boss: a suit in teal with a coral tie, a headset with a glowing mic, a watch, and the props
    (tablet, phone, mug, baton, thumb) that the poses switch on. Returns the handles used to pose it."""
    jk = mat('jacket', JACKET, 0.5, 0.0, coat=0.25)
    jk2 = mat('jacket2', JACKET2, 0.55)
    skin = mat('skin', SKIN, 0.55, coat=0.1)
    hair = mat('hair', HAIR, 0.6)
    slx = mat('slacks', SLACKS, 0.6)
    shirt = mat('shirt', SHIRT, 0.6)
    coral = mat('bcoral', CORAL, 0.4, coat=0.3)
    dark = mat('bdark', '#141a2b', 0.35, 0.2)
    gold = mat('gold', '#e6b34a', 0.25, 0.9)
    ink = mat('ink', '#1a1410', 0.5)
    lit = mat('blit', '#7fffc4', 0.3, emit='#7fffc4', estr=4.0)
    scr = mat('bscreen', '#9cc8ff', 0.2, emit='#6fa6ee', estr=1.1)
    white = mat('mug', '#f4f1ea', 0.35, coat=0.4)
    root = empty('broot', (0, 0, 0))
    body = pivot('bbody', (0, 0, 0.95), root)
    torso = box(-0.29, -0.16, 0.68, 0.29, 0.16, 1.56, jk, bevel=0.12, seg=6, name='jacket')
    hem = box(-0.285, -0.165, 0.66, 0.285, 0.165, 0.78, jk2, bevel=0.05, seg=4, name='hem')
    pel = box(-0.26, -0.15, 0.56, 0.26, 0.15, 0.74, slx, bevel=0.07, seg=4, name='pelvis')
    shirtp = box(-0.1, -0.166, 0.75, 0.1, -0.15, 1.56, shirt, bevel=0.01, seg=1, name='shirt')
    lapL = rod((-0.1, -0.175, 1.56), (-0.13, -0.175, 0.8), 0.03, jk2, 'lapL')
    lapR = rod((0.1, -0.175, 1.56), (0.13, -0.175, 0.8), 0.03, jk2, 'lapR')
    flapL = box(-0.285, -0.178, 0.68, -0.125, -0.15, 1.5, jk, bevel=0.03, seg=3, name='flapL')
    flapR = box(0.125, -0.178, 0.68, 0.285, -0.15, 1.5, jk, bevel=0.03, seg=3, name='flapR')
    knot = box(-0.04, -0.19, 1.45, 0.04, -0.165, 1.52, coral, bevel=0.012, seg=2, name='knot')
    tie = box(-0.045, -0.188, 0.8, 0.045, -0.168, 1.46, coral, bevel=0.012, seg=2, name='tie')
    tip = box(-0.045, -0.188, 0.76, 0.045, -0.168, 0.84, coral, bevel=0.012, seg=2, name='tietip')
    badge = box(0.13, -0.186, 1.3, 0.22, -0.172, 1.4, white, bevel=0.012, seg=2, name='badge')
    bstrap = rod((0.17, -0.18, 1.4), (0.03, -0.175, 1.56), 0.012, coral, 'lanyard')
    neck = cyl((0, 0, 1.6), 0.075, 0.12, skin, name='neck')
    for o in (torso, hem, pel, shirtp, lapL, lapR, flapL, flapR, knot, tie, tip, badge, bstrap, neck):
        child(o, body)
    # head, pivoting at the neck
    head = pivot('bhead', (0, 0, 1.62), body)
    hz = 1.84
    skull = sph((0, 0, hz), 0.215, skin, (1, 0.96, 1.07), 'skull')
    cap = sph((0, 0.05, hz + 0.05), 0.228, hair, (1, 1, 1.0), 'hair')
    fringe = sph((0, -0.05, hz + 0.16), 0.15, hair, (1.15, 0.7, 0.5), 'fringe')
    eyeL = sph((-0.085, -0.195, hz - 0.01), 0.038, ink, (1, 0.5, 1.15), 'beyeL')
    eyeR = sph((0.085, -0.195, hz - 0.01), 0.038, ink, (1, 0.5, 1.15), 'beyeR')
    browL = box(-0.125, -0.205, hz + 0.045, -0.045, -0.19, hz + 0.065, hair, bevel=0.008, seg=1, name='browL')
    browR = box(0.045, -0.205, hz + 0.045, 0.125, -0.19, hz + 0.065, hair, bevel=0.008, seg=1, name='browR')
    nose = sph((0, -0.215, hz - 0.06), 0.028, skin, (1, 0.8, 1), 'nose')
    mouth = sph((0, -0.2, hz - 0.115), 0.042, mat('lips', '#5e2622', 0.45), (1, 0.35, 0.35), 'mouth')
    earL = sph((-0.215, 0.0, hz - 0.02), 0.045, skin, (0.5, 1, 1), 'earL')
    earR = sph((0.215, 0.0, hz - 0.02), 0.045, skin, (0.5, 1, 1), 'earR')
    cupL = cyl((-0.235, 0.0, hz - 0.02), 0.085, 0.07, dark, axis='X', bevel=0.012, name='cupL')
    cupR = cyl((0.235, 0.0, hz - 0.02), 0.085, 0.07, dark, axis='X', bevel=0.012, name='cupR')
    ringL = cyl((-0.275, 0.0, hz - 0.02), 0.05, 0.02, coral, axis='X', name='ringL')
    ringR = cyl((0.275, 0.0, hz - 0.02), 0.05, 0.02, coral, axis='X', name='ringR')
    band = []
    for k in range(13):
        a = math.radians(180 * k / 12)
        band.append(sph((-0.255 * math.cos(a), 0.0, hz - 0.02 + 0.265 * math.sin(a)), 0.022, dark, name='band'))
    boom = [rod((-0.27, -0.02, hz - 0.05), (-0.22, -0.15, hz - 0.15), 0.011, dark, 'boom1'),
            rod((-0.22, -0.15, hz - 0.15), (-0.09, -0.22, hz - 0.175), 0.011, dark, 'boom2'),
            sph((-0.075, -0.225, hz - 0.178), 0.03, lit, name='mic')]
    for o in [skull, cap, fringe, eyeL, eyeR, browL, browR, nose, mouth, earL, earR, cupL, cupR, ringL, ringR] + band + boom:
        child(o, head)
    arms = {}
    for side, sx in (('L', -1), ('R', 1)):
        sh = pivot('bsh' + side, (sx * 0.34, 0, 1.47), body, 'YXZ')
        pad = sph((sx * 0.335, 0, 1.47), 0.105, jk, name='pad' + side)
        up = rod((sx * 0.355, 0, 1.45), (sx * 0.355, 0, 1.19), 0.078, jk, 'upper' + side)
        child(pad, sh), child(up, sh)
        el = pivot('bel' + side, (sx * 0.355, 0, 1.18), sh)
        elb = sph((sx * 0.355, 0, 1.18), 0.075, jk, name='elbow' + side)
        fo = rod((sx * 0.355, 0, 1.18), (sx * 0.355, 0, 0.94), 0.068, jk, 'fore' + side)
        cuff = cyl((sx * 0.355, 0, 0.945), 0.071, 0.045, shirt, name='cuff' + side)
        hand = sph((sx * 0.355, 0, 0.885), 0.07, skin, (1, 0.9, 1.1), 'hand' + side)
        for o in (elb, fo, cuff, hand):
            child(o, el)
        hE = pivot('bhand' + side, (sx * 0.355, 0, 0.9), el)
        arms[side] = (sh, el, hE)
    watch = [cyl((-0.355, 0, 0.955), 0.078, 0.05, gold, name='watchband'),
             cyl((-0.355, -0.072, 0.955), 0.045, 0.014, white, axis='Y', name='watchface'),
             sph((-0.355, -0.082, 0.955), 0.012, gold, name='watchpin')]
    for o in watch:
        child(o, arms['L'][1])
    legs = {}
    for side, sx in (('L', -1), ('R', 1)):
        hip = pivot('bhip' + side, (sx * 0.12, 0, 0.72), root)
        leg = cyl((sx * 0.12, 0, 0.37), 0.115, 0.68, slx, bevel=0.0, r2=0.1, name='leg' + side)
        shoe = box(sx * 0.12 - 0.105, -0.26, 0.0, sx * 0.12 + 0.105, 0.12, 0.12, dark, bevel=0.05, seg=5, name='shoe' + side)
        for o in (leg, shoe):
            child(o, hip)
        legs[side] = hip
    # props, built around the hand and hidden unless a frame asks for them
    props = {}
    tab = [box(-0.15, -0.02, -0.11, 0.15, 0.0, 0.11, dark, bevel=0.012, seg=2, name='tablet'),
           box(-0.135, -0.025, -0.095, 0.135, -0.019, 0.095, scr, bevel=0.0, seg=1, name='tabscreen')]
    props['tablet'] = (tab, 'L', (-0.34, -0.05, 0.95))
    ph = [box(-0.04, -0.014, -0.09, 0.04, 0.014, 0.09, dark, bevel=0.01, seg=2, name='phone'),
          box(-0.033, -0.016, -0.08, 0.033, -0.012, 0.08, scr, bevel=0.0, seg=1, name='phonescr')]
    props['phone'] = (ph, 'R', (0.35, -0.04, 0.93))
    mug = [cyl((0, 0, 0), 0.07, 0.13, white, name='mug'), cyl((0, 0, 0.064), 0.06, 0.006, mat('coffee', '#3b2414', 0.3), name='coffee'),
           box(0.065, -0.012, -0.035, 0.11, 0.012, 0.035, white, bevel=0.008, seg=2, name='mughandle'),
           cyl((0, 0, -0.01), 0.072, 0.035, coral, name='mugband')]
    props['mug'] = (mug, 'R', (0.35, -0.04, 0.95))
    bat = [rod((0, 0, -0.03), (0, 0, 0.36), 0.017, white, 'baton'), sph((0, 0, -0.035), 0.022, white, name='batonknob')]
    props['baton'] = (bat, 'R', (0.35, 0, 0.93))
    thumb = [rod((0, 0, 0.02), (0, 0, 0.14), 0.026, skin, 'thumb')]
    props['thumb'] = (thumb, 'R', (0.35, 0, 0.93))
    for k, (objs, side, loc) in props.items():
        for o in objs:
            o.location = Vector(o.location) + Vector(loc)
            child(o, arms[side][2])
    return {'root': root, 'body': body, 'head': head, 'arms': arms, 'legs': legs, 'props': props, 'mouth': mouth,
            'browL': browL, 'browR': browR, 'watch': watch}


def bpose(B, heading=0, bob=0.0, lean=0.0, roll=0.0, head=(0, 0, 0), aL=(0, 8, 0), aR=(0, 8, 0), wL=(0, 0, 0), wR=(0, 0, 0),
          lL=0, lR=0, prop=None, mouth=0.0, brow=0.0, twist=0.0):
    """Degrees. head = (pitch down, turn right, tilt). arm = (swing about the sideways axis after raising `out`, out, elbow bend)."""
    r = math.radians
    B['root'].rotation_euler = (0, 0, r(heading))
    B['body'].location = (0, 0, 0.95 + bob)
    B['body'].rotation_euler = (r(lean), r(roll), r(twist))
    B['head'].rotation_euler = (r(head[0]), r(head[2]), r(head[1]))
    for side, a, w in (('L', aL, wL), ('R', aR, wR)):
        sh, el, hE = B['arms'][side]
        sx = -1 if side == 'L' else 1
        sh.rotation_euler = (r(-a[0]), r(-sx * a[1]), 0)
        el.rotation_euler = (r(-a[2]), 0, 0)
        hE.rotation_euler = (r(w[0]), r(w[1]), r(w[2]))
    for side, a in (('L', lL), ('R', lR)):
        B['legs'][side].rotation_euler = (r(-a), 0, 0)
        B['legs'][side].location.z = 0.72 + bob * 0.3
    for k, (objs, side, loc) in B['props'].items():
        for o in objs:
            o.hide_render = k != prop
    m = B['mouth']
    m.scale = (0.9 + 0.2 * mouth, 0.35, 0.3 + 1.1 * mouth)
    for nm, sx in (('browL', -1), ('browR', 1)):
        B[nm].rotation_euler = (0, r(sx * brow), 0)
    bpy.context.view_layer.update()


def boss_frames():
    """(name, pose kwargs) for every cell of the boss sheet."""
    F = []
    S = math.sin
    # idle: breathing, a little weight shift
    for i in range(3):
        p = 2 * math.pi * i / 3
        F.append(('idle%d' % i, dict(bob=0.012 * S(p), roll=1.6 * S(p), lean=-1 + S(p + 1), head=(0, 2 * S(p), 0), aL=(2, 9, 6), aR=(2, 9, 6))))
    for i in range(8):
        p = 2 * math.pi * i / 8
        s = S(p)
        F.append(('walk%d' % i, dict(heading=62, bob=0.04 * abs(math.cos(p)), lean=4, lL=30 * s, lR=-30 * s,
                                     aL=(-24 * s, 9, 8), aR=(24 * s, 9, 8), head=(0, -8, 0))))
    # checking the tablet: held in the left hand at chest height, the right hand swipes
    for i in range(4):
        p = 2 * math.pi * i / 4
        F.append(('tablet%d' % i, dict(heading=-24, lean=5, head=(24 + 3 * S(p), 18, 0), aL=(70, 10, 78), wL=(88, 0, -8),
                                       aR=(60 + 5 * S(p), 16, 95 + 6 * S(p)), prop='tablet', roll=1.2 * S(p))))
    # the watch: wrist up (0), look (1), hold with a worried tilt (2)
    for i, (up, hp) in enumerate(((50, 2), (88, 18), (96, 22))):
        F.append(('watch%d' % i, dict(heading=-18, lean=3, head=(hp, 12, 0 if i < 2 else -4), aL=(up * 0.8, 6, up * 1.05), aR=(2, 9, 6),
                                      brow=0 if i == 0 else 12, mouth=0.0 if i < 2 else 0.35)))
    # pointing, out to the side, with the head following
    for i, (reach, bob) in enumerate(((78, 0.0), (88, 0.03), (84, 0.015))):
        F.append(('point%d' % i, dict(heading=-18, lean=-2, bob=bob, head=(-4, 18, 0), aR=(8 + 6 * i, reach, 6 - 3 * i), aL=(2, 10, 8), mouth=0.15)))
    # conducting: both arms in front, sweeping, the baton in the right hand
    for i in range(8):
        p = 2 * math.pi * i / 8
        F.append(('conduct%d' % i, dict(heading=-6, lean=6 + 2 * S(2 * p), roll=3 * S(p), twist=5 * S(p), bob=0.02 * abs(S(p)),
                                        head=(8 + 4 * S(2 * p), 5 * S(p), 3 * S(p)), prop='baton', mouth=0.2,
                                        aR=(64 + 22 * math.cos(p), 30 + 34 * S(p), 70 - 24 * math.cos(p)), wR=(-40 + 20 * S(p), 0, 0),
                                        aL=(64 - 22 * math.cos(p), 30 - 34 * S(p), 70 + 24 * math.cos(p)), wL=(-20, 0, 0))))
    # on the phone: the headset call, the free hand gesturing
    for i in range(4):
        p = 2 * math.pi * i / 4
        F.append(('phone%d' % i, dict(heading=-14, lean=2, roll=2 * S(p), head=(2 + 3 * S(p), 10, 8), prop='phone',
                                      aR=(84, 18, 138), wR=(-10, 0, 0), aL=(40 + 12 * S(p), 24 + 6 * S(p), 80 + 14 * S(2 * p)),
                                      mouth=0.5 + 0.5 * abs(S(p * 2)))))
    # alarm: both hands up and waving, brows up, mouth open
    for i in range(6):
        p = 2 * math.pi * i / 6
        F.append(('alarm%d' % i, dict(bob=0.04 * abs(S(p)), roll=3 * S(p), head=(-6, 0, 5 * S(p)), mouth=1.0, brow=16,
                                      aL=(0, 128 + 14 * S(p), 40 + 20 * S(p)), aR=(0, 128 - 14 * S(p), 40 - 20 * S(p)),
                                      lL=4 * S(p), lR=-4 * S(p))))
    # facepalm
    for i in range(2):
        F.append(('facepalm%d' % i, dict(lean=7 + 2 * i, head=(18 + 4 * i, 0, 0), aR=(118 + 6 * i, 22, 128), wR=(10, 0, 0), aL=(0, 14, 14),
                                         brow=-14, mouth=0.1)))
    # cheer: a thumbs-up (a crouch, then up on the toes) and a fist in the air
    for i, (bob, a) in enumerate(((-0.05, 50), (0.02, 110), (0.1, 150), (0.04, 128))):
        F.append(('cheer%d' % i, dict(bob=bob, lean=-3, head=(-10, 0, 0), aR=(0, a, 30 if i < 3 else 26), aL=(0, 20 + 4 * i, 8),
                                      prop=None, mouth=0.8, brow=-6, lL=4 if i == 2 else 0)))
    # coffee: lift the mug, a sip, set it down
    for i, (fw, el, hd) in enumerate(((35, 60, 0), (48, 84, 8), (58, 98, 14), (48, 84, 8))):
        F.append(('coffee%d' % i, dict(lean=-1, head=(hd, 6, 0), prop='mug', aR=(fw, 16, el), wR=(fw + el - (0 if i < 2 else 12), 0, 0),
                                       aL=(0, 10, 10), mouth=0.1)))
    return F


def boss(out):
    setup(samples=int(os.environ.get('BOSS_SAMPLES', '112')))
    B = build_boss()
    world('#dfe6f5', 0.75)
    r, u, f = cam_axes()
    sun(2.6, '#fff4e6', -38, 52, 14)
    area(tuple(-f * 6 + u * 3 - r * 4), 5, 320, '#e8f0ff', rot=(math.radians(62), 0, math.radians(-50)))
    area((2.5, 2.5, 2.2), 3, 160, '#9fc2ff', rot=(math.radians(-70), 0, math.radians(140)))
    cw, ch = BCELL[0] / BPPU, BCELL[1] / BPPU
    c = u * (ch / 2 - 0.2)
    cam, W, H, M = camera_fit(None, None, BPPU, fixed=(cw, ch, c))
    F = boss_frames()
    only = os.environ.get('BOSS_ONLY')
    for idx, (name, kw) in enumerate(F):
        if only and not any(name.startswith(o) for o in only.split(',')):
            continue
        bpose(B, **kw)
        render(os.path.join(out, 'bb_%02d.png' % idx))
    json.dump({'cell': list(BCELL), 'ppu': BPPU, 'anchor': M['o'], 'frames': [n for n, _ in F]}, open(os.path.join(out, 'boss.json'), 'w'))


# ------------------------------------------------------------------ the building
THEMES = {
    'night': dict(wall='#232c48', wall2='#2a3454', floor='#34406a', floor2='#1f2740', slab='#39435f', trim='#4a5676',
                  ext='#141a2b', base='#10192a', grass='#17352f', path='#232b40', glassc='#7fb0ff', metal='#59647f',
                  wood='#4a3a36', sofa='#2f5fb8', leaf='#2f8f6a', pot='#c96a45', screen=3.2, lamp=1.0),
    'day': dict(wall='#c3d0ea', wall2='#afc0e2', floor='#8493bd', floor2='#7887b2', slab='#e9edf7', trim='#7f8db0',
                ext='#aebcdb', base='#a9b7d4', grass='#6fc27f', path='#ccd5e6', glassc='#9cc4ff', metal='#7c88a6',
                wood='#b98a66', sofa='#3f7fe6', leaf='#3fae74', pot='#e0794f', screen=2.2, lamp=0.45),
}


def layout_of(kind):
    """Rooms as (id, x0, floor). The lift shaft sits between/after them; the page reads the same numbers."""
    if kind == 'wide':
        rw = 9.0
        rooms = [('lounge', 0.0, 0), ('dock', rw + SW, 0), ('workshop', 0.0, 1), ('control', rw + SW, 1)]
        return dict(rw=rw, rooms=rooms, shaft=rw, floors=2, width=2 * rw + SW)
    rw = 6.4
    rooms = [('dock', 0.0, 0), ('lounge', 0.0, 1), ('workshop', 0.0, 2), ('control', 0.0, 3)]
    return dict(rw=rw, rooms=rooms, shaft=rw, floors=4, width=rw + SW)


def screen(x0, z0, x1, z1, y, col, strength, T, bars=0, barcol='#ffffff'):
    """A wall display: dark bezel, an emissive face and, optionally, a few brighter bars so it reads as data."""
    bez = mat('bezel', '#0a0e19', 0.3, 0.3)
    box(x0 - 0.05, y - 0.07, z0 - 0.05, x1 + 0.05, y, z1 + 0.05, bez, bevel=0.02)
    box(x0, y - 0.085, z0, x1, y - 0.06, z1, mat('scr' + col, '#05070c', 0.2, emit=col, estr=strength * T['screen'] * 0.55), bevel=0)
    bm_ = mat('bar' + barcol, '#05070c', 0.2, emit=barcol, estr=strength * T['screen'] * 1.6)
    import random
    rnd = random.Random(int(x0 * 100 + z0 * 10))
    for i in range(bars):
        w = (x1 - x0 - 0.2) / bars
        h = (z1 - z0 - 0.2) * (0.25 + 0.7 * rnd.random())
        bx = x0 + 0.1 + i * w
        box(bx + 0.03, y - 0.095, z0 + 0.1, bx + w - 0.03, y - 0.08, z0 + 0.1 + h, bm_, bevel=0)


def plant(x, y, z, T, s=1.0):
    box(x - 0.2 * s, y - 0.2 * s, z, x + 0.2 * s, y + 0.2 * s, z + 0.36 * s, mat('pot', T['pot'], 0.5), bevel=0.06, seg=4)
    lm = mat('leaf', T['leaf'], 0.55)
    lm2 = mat('leaf2', '#57c48a' if T is THEMES['day'] else '#3aa87a', 0.55)
    sph((x, y, z + 0.75 * s), 0.34 * s, lm, (1, 1, 1.15))
    sph((x + 0.17 * s, y - 0.1 * s, z + 1.05 * s), 0.24 * s, lm2)
    sph((x - 0.2 * s, y + 0.05 * s, z + 0.98 * s), 0.2 * s, lm)


def tree(x, y, z, T, s=1.0):
    cyl((x, y, z + 0.35 * s), 0.07 * s, 0.7 * s, mat('trunk', T['wood'], 0.7))
    lm = mat('leaf', T['leaf'], 0.55)
    lm2 = mat('leaf2', '#57c48a' if T is THEMES['day'] else '#3aa87a', 0.55)
    sph((x, y, z + 1.0 * s), 0.5 * s, lm, (1, 1, 1.1))
    sph((x + 0.25 * s, y - 0.15 * s, z + 1.35 * s), 0.33 * s, lm2)
    sph((x - 0.28 * s, y + 0.1 * s, z + 1.3 * s), 0.3 * s, lm)


def room_shell(x0, z0, rw, T, night, accent):
    """Floor, back wall, a glowing skirting line in the room's own colour, ceiling lamps."""
    wall = mat('wall', T['wall'], 0.75)
    box(x0, 0, z0 - SLAB, x0 + rw, RD, z0, mat('slab', T['slab'], 0.5), bevel=0.03)          # floor slab
    box(x0 + 0.02, 0.02, z0 - 0.005, x0 + rw - 0.02, RD - 0.1, z0 + 0.012, mat('floor', T['floor'], 0.22, coat=0.5), bevel=0)
    box(x0, RD - 0.12, z0, x0 + rw, RD, z0 + RH, wall, bevel=0.01)                              # back wall
    box(x0, RD - 0.16, z0, x0 + rw, RD - 0.12, z0 + 0.1, mat('acc' + accent, '#05070c', 0.3, emit=accent, estr=(3.0 if night else 1.2)), bevel=0)
    box(x0, RD - 0.2, z0 + RH - 0.16, x0 + rw, RD - 0.12, z0 + RH, mat('trim', T['trim'], 0.5), bevel=0.01)
    # front edge of the slab carries a thin light line in the room's colour
    box(x0 + 0.1, -0.012, z0 - SLAB + 0.07, x0 + rw - 0.1, 0.0, z0 - SLAB + 0.11, mat('acc' + accent, accent), bevel=0)
    lampm = mat('lamp', '#ffffff', 0.3, emit='#fff1dc' if not night else '#ffe9c8', estr=6 * T['lamp'] + 2)
    n = max(2, int(rw // 3))
    for i in range(n):
        lx = x0 + rw * (i + 0.5) / n
        box(lx - 0.55, 1.4, z0 + RH - 0.07, lx + 0.55, 1.65, z0 + RH - 0.02, lampm, bevel=0.01)
        area((lx, 1.5, z0 + RH - 0.12), 1.4, (170 if night else 42), '#ffe6c4' if night else '#fff6ea', sy=0.5)


def furnish(kind, x0, z0, rw, T, night):
    y = RD - 0.12
    metal = mat('metal', T['metal'], 0.35, 0.8)
    dark = mat('darkm', '#141a2b', 0.4, 0.3)
    k = 4.0 if night else 1.5
    if kind == 'workshop':
        # a long bench at the back with a robot arm, tool wall, crates on shelves, a big build status display
        box(x0 + 0.4, y - 0.95, z0 + 0.78, x0 + rw * 0.52, y - 0.05, z0 + 0.88, mat('bench', T['wood'], 0.5), bevel=0.02)
        for bx in (x0 + 0.5, x0 + rw * 0.52 - 0.18):
            box(bx, y - 0.9, z0, bx + 0.08, y - 0.1, z0 + 0.78, metal, bevel=0.01)
        screen(x0 + 0.6, z0 + 1.1, x0 + rw * 0.44, z0 + 1.98, y, '#12a05c', 1.0, T, bars=9, barcol='#56f0a4')
        # robot arm on the bench
        ax = x0 + rw * 0.47
        cyl((ax, y - 0.5, z0 + 0.95), 0.16, 0.14, dark, bevel=0.02)
        a1 = cyl((ax, y - 0.5, z0 + 1.3), 0.06, 0.62, mat('armc', '#f2a53a', 0.35, coat=0.5))
        j = sph((ax, y - 0.5, z0 + 1.62), 0.09, dark)
        a2 = cyl((ax - 0.25, y - 0.5, z0 + 1.76), 0.05, 0.6, mat('armc', '#f2a53a'), axis='X')
        a2.rotation_euler = (0, math.radians(62), 0)
        sph((ax - 0.5, y - 0.5, z0 + 1.9), 0.07, dark)
        cyl((ax - 0.5, y - 0.5, z0 + 1.78), 0.03, 0.2, metal)
        sph((ax - 0.5, y - 0.5, z0 + 1.66), 0.035, mat('spark', '#ffffff', 0.3, emit='#ffd27a', estr=14 if night else 6))
        if night:
            point((ax - 0.5, y - 0.6, z0 + 1.6), 14, '#ffc266')
        # shelving with glowing task crates
        sx = x0 + rw * 0.6
        for i in range(3):
            box(sx, y - 0.55, z0 + 0.5 + i * 0.72, x0 + rw - 0.5, y - 0.02, z0 + 0.56 + i * 0.72, metal, bevel=0.01)
        for px_ in (sx, x0 + rw - 0.56):
            box(px_, y - 0.55, z0, px_ + 0.06, y - 0.49, z0 + 2.1, metal, bevel=0.005)
        import random
        rnd = random.Random(7)
        cols = ['#56f0a4', '#6ba4ff', '#f2b441', '#ff8a63']
        for i in range(3):
            cx = sx + 0.15
            while cx < x0 + rw - 1.0:
                w = 0.32 + 0.2 * rnd.random()
                if rnd.random() < 0.8:
                    h = 0.3 + 0.2 * rnd.random()
                    zc = z0 + 0.56 + i * 0.72
                    box(cx, y - 0.48, zc, cx + w, y - 0.1, zc + h, mat('cr', '#1c2540' if night else '#39486e', 0.35, 0.2, coat=0.4), bevel=0.03)
                    c = rnd.choice(cols)
                    box(cx - 0.004, y - 0.485, zc + h * 0.42, cx + w + 0.004, y - 0.47, zc + h * 0.58, mat('crs' + c, '#05070c', 0.3, emit=c, estr=k * 1.3), bevel=0)
                cx += w + 0.1
        # ceiling pipes
        for i, pz in enumerate((2.06,)):
            cyl((x0 + rw / 2, y - 0.08 - i * 0.16, z0 + pz), 0.035, rw - 0.3, mat('pipe%d' % i, ['#ee7d52', T['metal']][i], 0.4, 0.5), axis='X')
        box(x0 + 0.5, y - 0.6, z0 + 0.88, x0 + 0.95, y - 0.25, z0 + 1.1, mat('cr2', '#263156', 0.4, coat=0.4), bevel=0.04)
    elif kind == 'control':
        # the mission wall: three displays, a console desk under them, a beacon lamp
        w3 = (rw - 1.6) / 3
        cols = [('#b8323f', '#ff8f98'), ('#2a5fc0', '#9cc2ff'), ('#b8323f', '#ffb199')]
        for i in range(3):
            xa = x0 + 0.7 + i * (w3 + 0.1)
            screen(xa, z0 + 1.05, xa + w3 - 0.1, z0 + 1.98, y, cols[i][0], 1.0, T, bars=6 if i != 1 else 0, barcol=cols[i][1])
        # radar rings on the middle display
        xa = x0 + 0.7 + (w3 + 0.1) + (w3 - 0.1) / 2
        for rr_ in (0.38, 0.25, 0.11):
            ring = cyl((xa, y - 0.09, z0 + 1.51), rr_, 0.01, mat('ringm', '#05070c', 0.3, emit='#9cc2ff', estr=k), axis='Y', verts=48)
            cyl((xa, y - 0.094, z0 + 1.51), rr_ - 0.025, 0.012, mat('scr#2a5fc0', '#05070c', 0.2, emit='#2a5fc0', estr=T['screen'] * 0.55), axis='Y', verts=48)
        box(x0 + 0.6, y - 0.85, z0, x0 + rw - 0.6, y - 0.1, z0 + 0.72, mat('console', '#222b45' if night else '#b9c3d9', 0.4, 0.2, coat=0.3), bevel=0.05, seg=4)
        top = box(x0 + 0.55, y - 0.95, z0 + 0.72, x0 + rw - 0.55, y - 0.1, z0 + 0.8, dark, bevel=0.03)
        import random
        rnd = random.Random(3)
        bcols = ['#ff6471', '#f2b441', '#6ba4ff', '#56f0a4', '#ffffff']
        bx = x0 + 0.8
        while bx < x0 + rw - 0.9:
            c = rnd.choice(bcols)
            box(bx, y - 0.9, z0 + 0.8, bx + 0.12, y - 0.78, z0 + 0.83, mat('btn' + c, '#05070c', 0.3, emit=c, estr=k * 1.5), bevel=0)
            if rnd.random() < 0.5:
                box(bx, y - 0.7, z0 + 0.8, bx + 0.3, y - 0.45, z0 + 0.815, mat('btn#6ba4ff', '#05070c', 0.3, emit='#6ba4ff', estr=k), bevel=0)
            bx += 0.22 + 0.25 * rnd.random()
        # beacon
        bxp = x0 + rw - 0.38
        cyl((bxp, y - 0.2, z0 + 1.55), 0.05, 0.5, metal)
        sph((bxp, y - 0.2, z0 + 1.85), 0.13, mat('beacon', '#ff6471', 0.2, emit='#ff4a5c', estr=k * 2.5))
        if night:
            point((bxp, y - 0.5, z0 + 1.85), 22, '#ff5d6c')
        # two stools
        for sx_ in (x0 + rw * 0.3, x0 + rw * 0.66):
            cyl((sx_, y - 1.35, z0 + 0.25), 0.04, 0.5, metal)
            cyl((sx_, y - 1.35, z0 + 0.52), 0.2, 0.09, mat('stool', '#ee7d52', 0.5), bevel=0.03)
            cyl((sx_, y - 1.35, z0 + 0.02), 0.18, 0.04, metal)
    elif kind == 'lounge':
        # a window onto the sky, a sofa, a rug, plants, a floor lamp, a bookshelf, a coffee machine
        wx0, wx1 = x0 + rw * 0.36, x0 + rw * 0.72
        sky = mat('sky', '#05070c', 0.3, emit='#16254d' if night else '#9fd0ff', estr=1.4 if night else 2.6)
        box(wx0, y - 0.03, z0 + 0.95, wx1, y + 0.0, z0 + 2.0, sky, bevel=0)
        fr = mat('frame', '#f2f4f9' if not night else '#3b4666', 0.4)
        for fx in (wx0 - 0.06, (wx0 + wx1) / 2 - 0.03, wx1):
            box(fx, y - 0.07, z0 + 0.89, fx + 0.06, y, z0 + 2.06, fr, bevel=0.01)
        for fz in (z0 + 0.89, z0 + 2.0):
            box(wx0 - 0.06, y - 0.07, fz, wx1 + 0.06, y, fz + 0.06, fr, bevel=0.01)
        if night:  # a moon and three stars
            cyl((wx1 - 0.45, y - 0.04, z0 + 1.7), 0.16, 0.01, mat('moon', '#05070c', 0.3, emit='#fff3d6', estr=6), axis='Y')
            for sx_, sz_ in ((wx0 + 0.35, 1.8), (wx0 + 0.9, 1.3), (wx1 - 1.0, 1.55)):
                cyl((sx_, y - 0.04, z0 + sz_), 0.025, 0.01, mat('star', '#05070c', 0.3, emit='#ffffff', estr=8), axis='Y', verts=12)
        else:  # two clouds
            for cx_, cz_, s_ in ((wx0 + 0.6, 1.7, 1.0), (wx1 - 0.7, 1.35, 0.8)):
                for dx_, r_ in ((0, 0.16), (0.2, 0.2), (0.42, 0.15)):
                    cyl((cx_ + dx_ * s_, y - 0.04, z0 + cz_), r_ * s_, 0.01, mat('cloud', '#ffffff', 0.5, emit='#ffffff', estr=1.6), axis='Y')
        sofa = mat('sofa', T['sofa'], 0.65)
        sx0 = x0 + 0.55
        box(sx0, y - 1.0, z0 + 0.14, sx0 + 2.3, y - 0.1, z0 + 0.5, sofa, bevel=0.1, seg=6)
        box(sx0, y - 0.4, z0 + 0.4, sx0 + 2.3, y - 0.08, z0 + 1.05, sofa, bevel=0.12, seg=6)
        for ax_ in (sx0 - 0.08, sx0 + 2.08):
            box(ax_, y - 1.02, z0 + 0.14, ax_ + 0.3, y - 0.1, z0 + 0.72, sofa, bevel=0.1, seg=6)
        box(sx0 + 0.45, y - 0.55, z0 + 0.5, sx0 + 0.95, y - 0.38, z0 + 0.9, mat('cush', '#ee7d52', 0.7), bevel=0.08, seg=5)
        box(sx0 + 1.35, y - 0.55, z0 + 0.5, sx0 + 1.85, y - 0.38, z0 + 0.9, mat('cush2', '#f3b877', 0.7), bevel=0.08, seg=5)
        cyl((x0 + rw * 0.5, 1.6, z0 + 0.012), min(1.7, rw * 0.24), 0.02, mat('rug', '#31406e' if night else '#f3c9a8', 0.9), verts=64)
        cyl((x0 + rw * 0.5, 1.6, z0 + 0.016), min(1.35, rw * 0.19), 0.02, mat('rug2', '#3c4f86' if night else '#f8dfc8', 0.9), verts=64)
        plant(x0 + rw * 0.78, y - 0.45, z0, T, 1.15)
        plant(x0 + 0.28, y - 1.5, z0, T, 0.8)
        # bookshelf / coffee corner on the right
        bx0 = x0 + rw - 1.5
        box(bx0, y - 0.5, z0, x0 + rw - 0.35, y - 0.02, z0 + 1.0, mat('cab', T['wood'], 0.5), bevel=0.03)
        box(bx0 + 0.15, y - 0.45, z0 + 1.0, bx0 + 0.55, y - 0.12, z0 + 1.45, dark, bevel=0.05, seg=4)
        box(bx0 + 0.22, y - 0.46, z0 + 1.28, bx0 + 0.3, y - 0.45, z0 + 1.34, mat('btn#56f0a4', '#05070c', 0.3, emit='#56f0a4', estr=k * 1.5), bevel=0)
        cyl((bx0 + 0.82, y - 0.3, z0 + 1.07), 0.07, 0.14, mat('mug', '#ee7d52', 0.4))
        cyl((bx0 + 1.0, y - 0.22, z0 + 1.07), 0.07, 0.14, mat('mug2', '#f2f4f9', 0.4))
        # floor lamp
        lx = x0 + 3.2
        cyl((lx, y - 0.4, z0 + 0.8), 0.025, 1.6, metal)
        cyl((lx, y - 0.4, z0 + 0.02), 0.16, 0.04, metal)
        cyl((lx, y - 0.4, z0 + 1.68), 0.2, 0.3, mat('shade', '#fff1dc', 0.6, emit='#ffd9a0', estr=k * 1.2), r2=0.12)
        if night:
            point((lx, y - 0.5, z0 + 1.5), 30, '#ffcf8f')
        # a framed picture
        box(x0 + 0.75, y - 0.04, z0 + 1.25, x0 + 1.65, y, z0 + 1.95, fr, bevel=0.01)
        box(x0 + 0.82, y - 0.05, z0 + 1.32, x0 + 1.58, y - 0.03, z0 + 1.88, mat('art', '#ee7d52', 0.6), bevel=0)
        cyl((x0 + 1.2, y - 0.055, z0 + 1.6), 0.17, 0.01, mat('art2', '#f3b877', 0.6), axis='Y')
    elif kind == 'dock':
        # charging alcoves along the back wall, a battery gauge, cable reels
        n = max(3, int((rw - 0.8) // 1.5))
        gap = (rw - 0.8) / n
        for i in range(n):
            cx = x0 + 0.4 + gap * (i + 0.5)
            box(cx - 0.52, y - 0.5, z0, cx + 0.52, y - 0.02, z0 + 2.05, mat('pod', '#222b45' if night else '#c3cbdd', 0.4, 0.3, coat=0.4), bevel=0.12, seg=6)
            box(cx - 0.4, y - 0.53, z0 + 0.12, cx + 0.4, y - 0.4, z0 + 1.9, mat('podin', '#0d1222', 0.3, 0.2), bevel=0.1, seg=6)
            c = '#56f0a4' if i % 3 != 1 else '#f2b441'
            lm_ = mat('podl' + c, '#05070c', 0.3, emit=c, estr=k * 1.2)
            box(cx - 0.32, y - 0.545, z0 + 1.72, cx + 0.32, y - 0.52, z0 + 1.78, lm_, bevel=0)
            for b in range(4 if c == '#56f0a4' else 2):
                box(cx - 0.3 + b * 0.16, y - 0.545, z0 + 1.55, cx - 0.18 + b * 0.16, y - 0.52, z0 + 1.63, lm_, bevel=0)
            cyl((cx, y - 0.75, z0 + 0.03), 0.42, 0.06, dark, verts=48, bevel=0.01)
            cyl((cx, y - 0.75, z0 + 0.055), 0.34, 0.025, lm_, verts=48)
            cyl((cx, y - 0.75, z0 + 0.06), 0.29, 0.025, dark, verts=48)
        cyl((x0 + rw / 2, y - 0.08, z0 + 2.04), 0.035, rw - 0.3, mat('cable', '#f2b441', 0.5), axis='X')


def building(kind, theme, out):
    sc = setup(samples=160)
    night = theme == 'night'
    T = THEMES[theme]
    L = layout_of(kind)
    rw, shaft, width, nf = L['rw'], L['shaft'], L['width'], L['floors']
    top = nf * FH
    ACC = {'lounge': '#6ba4ff', 'dock': '#56f0a4', 'workshop': '#56f0a4', 'control': '#ff6471'}
    ACC['workshop'] = '#f2b441'
    ext = mat('ext', T['ext'], 0.7)
    metal = mat('metal', T['metal'], 0.35, 0.8)
    # base plate: a rounded island with a lawn and a path
    bx0, bx1, by0, by1 = -1.3, width + 1.3, -1.9, RD + 0.7
    box(bx0, by0, -0.75, bx1, by1, -0.3, mat('base', T['base'], 0.6), bevel=0.22, seg=8)
    box(bx0 + 0.12, by0 + 0.12, -0.32, bx1 - 0.12, by1 - 0.12, -SLAB - 0.02, mat('grass', T['grass'], 0.9), bevel=0.1, seg=4)
    box(-0.25, -1.25, -SLAB - 0.03, width + 0.25, -0.08, -SLAB + 0.0, mat('path', T['path'], 0.6), bevel=0.02)
    box(-0.12, -0.1, -0.5, width + 0.12, RD + 0.12, -SLAB, ext, bevel=0.02)            # plinth
    # rooms
    for rid, x0, fl in L['rooms']:
        z0 = fl * FH
        room_shell(x0, z0, rw, T, night, ACC[rid])
        furnish(rid, x0, z0, rw, T, night)
    # outer left wall (its inside faces the camera), right side glass
    box(-0.12, 0, -SLAB, 0, RD, top - SLAB + 0.02, mat('wall2', T['wall2'], 0.75), bevel=0.01)
    xr = width
    if kind == 'wide':
        for py in (0.0, RD - 0.1):
            box(xr - 0.02, py, -SLAB, xr + 0.1, py + 0.1, top - SLAB, metal, bevel=0.01)
    # lift shaft: open to the front, a lit back wall with guide rails, a machine housing on the roof
    sx0, sx1 = shaft, shaft + SW
    box(sx0, RD - 0.12, -SLAB, sx1, RD, top - SLAB, mat('shaftback', '#0e1322' if night else '#aeb9cf', 0.5, 0.3), bevel=0.01)
    box(sx0 + 0.02, 0.0, -SLAB, sx1 - 0.02, RD, -SLAB + 0.03, mat('pit', '#0b0f1b' if night else '#8f9bb3', 0.6), bevel=0)
    for rx in (sx0 + 0.5, sx1 - 0.5):
        box(rx - 0.04, RD - 0.2, -SLAB, rx + 0.04, RD - 0.12, top - SLAB, metal, bevel=0.01)
    box((sx0 + sx1) / 2 - 0.035, RD - 0.15, 0, (sx0 + sx1) / 2 + 0.035, RD - 0.12, top - SLAB - 0.1,
        mat('shaftline', '#05070c', 0.3, emit='#6ba4ff', estr=5 if night else 1.5), bevel=0)
    for i in range(int(top / 0.7)):
        box(sx0 + 0.12, RD - 0.14, i * 0.7 + 0.1, sx1 - 0.12, RD - 0.12, i * 0.7 + 0.14, metal, bevel=0)
    for px_ in (sx0, sx1 - 0.1):   # rear posts and slim front columns at each landing edge
        box(px_, RD - 0.1, -SLAB, px_ + 0.1, RD, top - SLAB, metal, bevel=0.01)
    for fl in range(nf):
        for px_ in ((sx0 - 0.09,) if kind == 'tall' else (sx0 - 0.09, sx1)):
            box(px_, 0.0, fl * FH, px_ + 0.09, 0.09, fl * FH + RH, metal, bevel=0.01)
            # floor number lamp by each landing
            box(px_ + 0.01, -0.012, fl * FH + 1.9, px_ + 0.08, 0.0, fl * FH + 2.0, mat('acc#6ba4ff', '#05070c', 0.3, emit='#6ba4ff', estr=5), bevel=0)
    # roof
    rz = top - SLAB
    box(-0.12, -0.04, rz, width + (0.04 if kind == 'wide' else 0.0), RD + 0.0, rz + SLAB + 0.03, mat('roof', T['slab'], 0.5), bevel=0.03)
    rz += SLAB + 0.03
    par = mat('parapet', T['ext'], 0.6)
    for (a0, b0, a1, b1) in ((-0.12, RD - 0.1, width, RD), (-0.12, 0, -0.02, RD)):
        box(a0, b0, rz, a1, b1, rz + 0.28, par, bevel=0.02)
    box(sx0 - 0.05, 1.0, rz, sx1 + 0.05, RD - 0.1, rz + 0.95, mat('housing', '#222b45' if night else '#b9c3d9', 0.45, 0.2), bevel=0.06, seg=4)
    box(sx0 + 0.25, 0.985, rz + 0.3, sx1 - 0.25, 1.0, rz + 0.62, mat('acc#6ba4ff', '#05070c', 0.3, emit='#6ba4ff', estr=5), bevel=0)
    # sign
    sign_x = 0.6 if kind == 'wide' else 0.35
    txt = bpy.data.curves.new('sign', 'FONT')
    txt.body = 'CLAUDE CONTROL' if kind == 'wide' else 'CONTROL'
    txt.size, txt.extrude, txt.bevel_depth = (0.56 if kind == 'wide' else 0.62), 0.05, 0.008
    to = bpy.data.objects.new('sign', txt)
    bpy.context.scene.collection.objects.link(to)
    to.location, to.rotation_euler = (sign_x, 2.2, rz + 0.3), (math.radians(90), 0, 0)
    to.data.materials.append(mat('signm', '#05070c', 0.3, emit='#ff8a5c', estr=7) if night else mat('signm', '#e2572c', 0.35, coat=0.5))
    bpy.context.view_layer.update()
    sw_ = to.dimensions.x
    box(sign_x - 0.1, 2.22, rz + 0.18, sign_x + sw_ + 0.12, 2.28, rz + 0.26, metal, bevel=0.01)
    for px_ in (sign_x + 0.2, sign_x + sw_ - 0.2):
        box(px_, 2.22, rz, px_ + 0.06, 2.28, rz + 0.2, metal, bevel=0.005)
    if night:
        area((sign_x + sw_ / 2, 1.8, rz + 0.5), sw_, 40, '#ff8a5c', rot=(math.radians(-90), 0, 0), sy=0.4)
    # antenna mast with a beacon, a dish, solar panels, a planter
    ax = width - 0.9 if kind == 'wide' else sx0 - 0.7
    cyl((ax, 2.6, rz + 0.9), 0.04, 1.8, metal)
    for i in range(3):
        box(ax - 0.3 + i * 0.07, 2.59, rz + 1.0 + i * 0.28, ax + 0.3 - i * 0.07, 2.61, rz + 1.03 + i * 0.28, metal, bevel=0)
    sph((ax, 2.6, rz + 1.85), 0.075, mat('beacon2', '#ff6471', 0.2, emit='#ff4a5c', estr=9))
    dx = ax - 1.2
    cyl((dx, 2.4, rz + 0.25), 0.04, 0.5, metal)
    d = cyl((dx, 2.3, rz + 0.62), 0.42, 0.1, mat('dish', '#eef1f7' if not night else '#55607f', 0.4), r2=0.12, verts=48)
    d.rotation_euler = (math.radians(-55), 0, math.radians(-20))
    pan = mat('solar', '#16224a', 0.15, 0.5, coat=1.0)
    px0 = (sx1 + 0.7) if kind == 'wide' else 0.5
    npan = 4 if kind == 'wide' else 0
    for i in range(npan):
        p = box(px0 + i * 1.25, 0.8, rz + 0.3, px0 + i * 1.25 + 1.1, 2.4, rz + 0.35, pan, bevel=0.01)
        p.rotation_euler = (math.radians(24), 0, 0)
        box(px0 + i * 1.25 + 0.5, 2.05, rz, px0 + i * 1.25 + 0.6, 2.15, rz + 0.62, metal, bevel=0.005)
    # planter with small trees along the roof front
    if kind == 'wide':
        box(sx0 - 2.1, 0.5, rz, sx0 - 0.3, 1.3, rz + 0.3, mat('planter', T['wood'], 0.6), bevel=0.04)
        for i, tx in enumerate((sx0 - 1.7, sx0 - 0.75)):
            tree(tx, 0.9, rz + 0.25, T, 0.55 + 0.1 * (i % 2))
    else:
        box(3.9, 0.5, rz, 5.6, 1.3, rz + 0.3, mat('planter', T['wood'], 0.6), bevel=0.04)
        for i, tx in enumerate((4.3, 5.2)):
            tree(tx, 0.9, rz + 0.25, T, 0.6 + 0.1 * i)
    # garden: trees and lamp posts on the base
    for tx, ty, s in ((-0.7, 0.4, 1.0), (-0.75, 2.2, 1.25), (width + 0.75, 2.4, 1.2), (width + 0.7, 0.2, 0.9)):
        tree(tx, ty, -SLAB - 0.03, T, s)
    for lx in (-0.85, width + 0.9):
        cyl((lx, -1.3, 0.3), 0.03, 1.1, metal)
        sph((lx, -1.3, 0.92), 0.1, mat('glob', '#ffffff', 0.3, emit='#ffe2b0', estr=10 if night else 1.5))
        if night:
            point((lx, -1.3, 0.92), 12, '#ffd9a0')
    # light
    if night:
        world('#0d1830', 0.35)
        sun(0.5, '#8fb0ff', -40, 48, 20)
    else:
        world('#cfe0ff', 0.5)
        sun(2.3, '#fff3e0', -36, 50, 6)
    r, u, f = cam_axes()
    area(tuple(Vector((width / 2, 0, top / 2)) - f * 30 + u * 6), 26, 9000 if night else 5200, '#cfd9ff' if night else '#ffffff',
         rot=tuple((f).to_track_quat('-Z', 'Y').to_euler()))
    cam, W, H, M = camera_fit((bx0, by0, -0.75), (bx1, by1, rz + 2.0), PPU, pad=0.15)
    render(os.path.join(out, 'tower_%s_%s.png' % (kind, theme)))
    meta = {'w': W, 'h': H, 'ppu': PPU, 'm': M, 'rw': rw, 'rd': RD, 'rh': RH, 'fh': FH, 'floors': nf,
            'shaft': [shaft, shaft + SW], 'rooms': {rid: {'x': x0, 'floor': fl} for rid, x0, fl in L['rooms']},
            'pads': {'n': max(3, int((rw - 0.8) // 1.5)), 'y': RD - 0.12 - 0.75}, 'car': [0.8, RD - 0.6]}
    json.dump(meta, open(os.path.join(out, 'tower_%s.json' % kind), 'w'))


def lift(out):
    """The lift car on its own, at the building's scale, standing at the origin (floor at z=0, x 0.2..SW-0.2)."""
    sc = setup(samples=128)
    dark = mat('lc', '#dfe5f3', 0.3, 0.2, coat=0.6)
    metal = mat('metal', '#aab4cc', 0.3, 0.9)
    x0, x1, y0, y1 = 0.22, SW - 0.22, 0.8, RD - 0.6
    box(x0, y0, -0.1, x1, y1, 0.0, dark, bevel=0.04, seg=3)
    box(x0 + 0.06, y0 + 0.06, 0.0, x1 - 0.06, y1 - 0.06, 0.012, mat('lfloor', '#5a6aa0', 0.25, coat=0.6), bevel=0)
    box(x0, y0, RH - 0.5, x1, y1, RH - 0.36, dark, bevel=0.04, seg=3)
    box(x0 + 0.25, y0 + 0.3, RH - 0.52, x1 - 0.25, y1 - 0.3, RH - 0.5, mat('llamp', '#ffffff', 0.3, emit='#ffe9c8', estr=9), bevel=0)
    box(x0, y1 - 0.06, 0.0, x1, y1, RH - 0.5, mat('lback', '#3d63c4', 0.35, 0.1, coat=0.5), bevel=0.01)
    box(x0 + 0.25, y1 - 0.075, 1.0, x1 - 0.25, y1 - 0.06, 1.08, mat('lacc', '#05070c', 0.3, emit='#ff8a5c', estr=6), bevel=0)
    box(x0 + 0.25, y1 - 0.075, 0.0, x1 - 0.25, y1 - 0.06, 0.12, mat('lacc2', '#ee7d52', 0.4), bevel=0)
    for px_, py_ in ((x0, y0), (x1 - 0.07, y0), (x0, y1 - 0.07), (x1 - 0.07, y1 - 0.07)):
        box(px_, py_, 0.0, px_ + 0.07, py_ + 0.07, RH - 0.5, metal, bevel=0.01)
    box(x0 + 0.1, y0 - 0.012, -0.07, x1 - 0.1, y0, -0.03, mat('lacc', '#05070c'), bevel=0)
    box(x0 + 0.1, y0 - 0.012, RH - 0.45, x1 - 0.1, y0, RH - 0.41, mat('lacc', '#05070c'), bevel=0)
    cyl(((x0 + x1) / 2, (y0 + y1) / 2, RH - 0.25), 0.05, 0.3, metal)
    area(((x0 + x1) / 2, (y0 + y1) / 2, RH - 0.56), 1.2, 70, '#ffe6c4')
    world('#aab6d6', 0.6)
    sun(1.6, '#ffffff', -36, 50, 10)
    cam, W, H, M = camera_fit((x0, y0, -0.12), (x1, y1, RH - 0.05), PPU, pad=0.1)
    render(os.path.join(out, 'lift.png'))
    json.dump({'w': W, 'h': H, 'anchor': M['o']}, open(os.path.join(out, 'lift.json'), 'w'))


if __name__ == '__main__':
    a = sys.argv[sys.argv.index('--') + 1:]
    os.makedirs(a[-1], exist_ok=True)
    if a[0] == 'robots':
        robots(a[1])
    elif a[0] == 'gemini':
        gemini(a[1])
    elif a[0] == 'boss':
        boss(a[1])
    elif a[0] == 'building':
        building(a[1], a[2], a[3])
    elif a[0] == 'lift':
        lift(a[1])
