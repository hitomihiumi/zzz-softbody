# SPDX-License-Identifier: GPL-2.0-or-later
"""Headless check: spring period, then a plastic mannequin turned into jelly."""
import math
import os
import sys
import traceback

import bpy
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import jelly_zzz
from jelly_zzz import physics
from jelly_zzz.operators import make_jelly

OUT = os.path.join(ROOT, "docs", "preview")
os.makedirs(OUT, exist_ok=True)


def fail(message):
    print("FAIL:", message)
    sys.exit(1)


def clear_scene():
    if bpy.context.object is not None and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for block in (
        bpy.data.meshes,
        bpy.data.armatures,
        bpy.data.metaballs,
        bpy.data.materials,
        bpy.data.actions,
        bpy.data.cameras,
    ):
        for item in list(block):
            if item.users == 0:
                block.remove(item)


def analytical():
    clear_scene()
    scene = bpy.context.scene
    scene.render.fps = 240
    scene.render.fps_base = 1.0
    arm_data = bpy.data.armatures.new("SpringArm")
    arm = bpy.data.objects.new("SpringArm", arm_data)
    bpy.context.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    spine = arm_data.edit_bones.new("Spine")
    spine.head = (0.0, 0.0, 1.0)
    spine.tail = (0.0, 0.0, 1.4)
    breast = arm_data.edit_bones.new("Breast")
    breast.head = (0.0, 0.0, 1.2)
    breast.tail = (0.0, 0.2, 1.2)
    breast.parent = spine
    bpy.ops.object.mode_set(mode="POSE")
    pb = arm.pose.bones["Breast"]
    pb.rotation_mode = "QUATERNION"
    jelly = pb.jelly
    jelly.enabled = True
    jelly.kind = "breast"
    jelly.hz = 2.0
    jelly.zeta = 0.2
    jelly.droop_ratio = 0.0
    jelly.stretch = 0.0
    jelly.max_angle = 80.0
    jelly.collide = False
    jelly.radius_ratio = 0.01
    arm.data.jelly.live = False
    arm.data.jelly.strength = 1.0
    arm.data.jelly.gravity_axis = "OFF"

    bpy.context.view_layer.update()
    head = (arm.matrix_world @ pb.head).copy()
    rest = (arm.matrix_world @ pb.tail).copy()
    displaced = rest + Vector((0.0, 0.0, 0.045))
    displaced = head + (displaced - head).normalized() * (rest - head).length
    physics._state[(arm.name, pb.name)] = {
        "pos": displaced,
        "vel": Vector((0.0, 0.0, 0.0)),
        "scale": (1.0, 1.0, 1.0),
    }
    samples = []
    for frame in range(480):
        physics.step_object(arm, scene, settle_steps=0)
        z = physics._state[(arm.name, pb.name)]["pos"].z - rest.z
        samples.append((frame / 240.0, z))
    bpy.context.view_layer.update()
    tail = arm.matrix_world @ arm.pose.bones["Breast"].tail
    error = (tail - physics._state[(arm.name, pb.name)]["pos"]).length
    print(f"tail error {error:.6f}")
    if error > 1e-3:
        fail(f"bone tail does not follow the spring ({error})")

    crossings = []
    for index in range(1, len(samples)):
        previous = samples[index - 1][1]
        current = samples[index][1]
        if previous > 0.0 and current <= 0.0:
            crossings.append(samples[index][0])
    print("down crossings", [round(t, 3) for t in crossings[:6]])
    if len(crossings) < 3:
        fail(f"spring did not oscillate, crossings={crossings}")
    # A downward crossing happens once per cycle.
    period = crossings[1] - crossings[0]
    print(f"period {period:.3f}s, expected 0.50")
    if not (0.42 <= period <= 0.58):
        fail(f"period {period:.3f} is not 2 Hz")

    positive = [value for _time, value in samples if value > 0.004]
    # First half-cycle starts at the initial offset. The next same-sign peak
    # is one period later and should be about e^(-2πζ/sqrt(1-ζ²)) ≈ 0.28.
    peaks = []
    if samples[0][1] > samples[1][1] and samples[0][1] > 0.004:
        peaks.append(samples[0])
    for index in range(1, len(samples) - 1):
        value = samples[index][1]
        if value > samples[index - 1][1] and value >= samples[index + 1][1] and value > 0.004:
            peaks.append(samples[index])
    print("positive peaks", [(round(t, 3), round(v, 4)) for t, v in peaks[:4]])
    if len(peaks) < 2:
        fail(f"expected a second bounce, peaks={peaks}")
    ratio = peaks[1][1] / peaks[0][1]
    print(f"peak ratio {ratio:.3f}")
    if not (0.16 <= ratio <= 0.42):
        fail(f"damping ratio looks wrong, peak ratio {ratio:.3f}")
    if not positive:
        fail("no positive swing")
    print("analytical ok")


def bone(arm, name, head, tail, parent):
    edit = arm.data.edit_bones.new(name)
    edit.head = head
    edit.tail = tail
    if parent:
        edit.parent = arm.data.edit_bones[parent]
    edit.use_deform = True
    return edit


def build_armature():
    arm_data = bpy.data.armatures.new("BodyArm")
    arm = bpy.data.objects.new("BodyArm", arm_data)
    bpy.context.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    bone(arm, "Bip001", (0, 0, 0.92), (0, 0, 0.98), None)
    bone(arm, "Bip001 Pelvis", (0, 0, 0.92), (0, 0, 1.02), "Bip001")
    bone(arm, "Bip001 Spine", (0, 0, 1.02), (0, 0, 1.14), "Bip001 Pelvis")
    bone(arm, "Bip001 Spine1", (0, 0, 1.14), (0, 0, 1.26), "Bip001 Spine")
    bone(arm, "Bip001 Spine2", (0, 0, 1.26), (0, 0, 1.42), "Bip001 Spine1")
    bone(arm, "Bip001 Neck", (0, 0, 1.42), (0, 0, 1.52), "Bip001 Spine2")
    bone(arm, "Bip001 Head", (0, 0, 1.52), (0, 0, 1.74), "Bip001 Neck")
    bone(arm, "Bip001 L Thigh", (0.09, 0.0, 0.90), (0.1, 0.02, 0.48), "Bip001 Pelvis")
    bone(arm, "Bip001 R Thigh", (-0.09, 0.0, 0.90), (-0.1, 0.02, 0.48), "Bip001 Pelvis")
    bone(arm, "Bip001 L UpperArm", (0.16, 0.0, 1.40), (0.46, 0.0, 1.22), "Bip001 Spine2")
    bone(arm, "Bip001 R UpperArm", (-0.16, 0.0, 1.40), (-0.46, 0.0, 1.22), "Bip001 Spine2")
    bpy.ops.object.mode_set(mode="OBJECT")
    return arm


def build_mesh():
    mb = bpy.data.metaballs.new("Body")
    mb.resolution = 0.02
    mb.render_resolution = 0.016
    # Lower threshold welds the blobs into one shell. Otherwise each sphere
    # skins on its own and a landing looks like parts flying apart.
    mb.threshold = 0.12
    obj = bpy.data.objects.new("Body", mb)
    bpy.context.collection.objects.link(obj)

    def blob(co, radius):
        element = mb.elements.new()
        element.type = "BALL"
        element.co = co
        element.radius = radius
        element.stiffness = 1.0

    blob((0.0, 0.0, 1.16), 0.15)
    blob((0.0, 0.0, 1.32), 0.145)
    blob((0.0, 0.0, 0.98), 0.145)
    blob((0.07, 0.13, 1.30), 0.078)
    blob((-0.07, 0.13, 1.30), 0.078)
    blob((0.06, -0.11, 0.96), 0.082)
    blob((-0.06, -0.11, 0.96), 0.082)
    blob((0.0, 0.09, 1.08), 0.09)
    blob((0.09, 0.0, 0.78), 0.085)
    blob((-0.09, 0.0, 0.78), 0.085)
    blob((0.1, 0.02, 0.60), 0.072)
    blob((-0.1, 0.02, 0.60), 0.072)
    blob((0.0, 0.0, 1.60), 0.11)
    blob((0.18, 0.0, 1.38), 0.07)
    blob((-0.18, 0.0, 1.38), 0.07)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.context.view_layer.update()
    bpy.ops.object.convert(target="MESH")
    mesh = bpy.context.view_layer.objects.active
    print(f"body verts {len(mesh.data.vertices)}")
    if len(mesh.data.vertices) < 400:
        fail("metaball convert produced an empty body")
    return mesh


def nearest_bone(co, segments):
    best_name = None
    best_dist = 1e9
    for name, head, tail in segments:
        span = tail - head
        length2 = span.length_squared or 1.0
        t = max(0.0, min(1.0, (co - head).dot(span) / length2))
        dist = (co - (head + span * t)).length
        if dist < best_dist:
            best_dist = dist
            best_name = name
    return best_name


def bind_plastic(arm, mesh):
    segments = [
        (bone.name, bone.head_local.copy(), bone.tail_local.copy())
        for bone in arm.data.bones
        if bone.use_deform
    ]
    groups = {name: mesh.vertex_groups.new(name=name) for name, _h, _t in segments}
    for vertex in mesh.data.vertices:
        groups[nearest_bone(vertex.co, segments)].add([vertex.index], 1.0, "REPLACE")
    mod = mesh.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    mod.use_vertex_groups = True
    mod.use_bone_envelopes = False
    mesh.parent = arm
    mesh.matrix_parent_inverse = arm.matrix_world.inverted() @ mesh.matrix_world


def key_motion(arm):
    scene = bpy.context.scene
    if arm.animation_data is None:
        arm.animation_data_create()
    action = bpy.data.actions.new(arm.name + "Move")
    arm.animation_data.action = action
    root = arm.pose.bones["Bip001"]
    root.rotation_mode = "XYZ"
    spine = arm.pose.bones["Bip001 Spine2"]
    spine.rotation_mode = "XYZ"
    # Which local axis swings the chest forward (+Y)?
    base = spine.tail.y
    chosen = 0
    sign = 1.0
    best = 0.0
    for axis in range(3):
        spine.rotation_euler = (0.0, 0.0, 0.0)
        spine.rotation_euler[axis] = 0.5
        bpy.context.view_layer.update()
        delta = spine.tail.y - base
        if abs(delta) > abs(best):
            best = delta
            chosen = axis
            sign = 1.0 if delta > 0.0 else -1.0
    spine.rotation_euler = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    print(f"spine swing axis {chosen} sign {sign}")

    def root_z(frame, value):
        root.location = (0.0, 0.0, value)
        root.keyframe_insert("location", frame=frame)

    def bend(frame, amount):
        euler = [0.0, 0.0, 0.0]
        euler[chosen] = amount * sign
        spine.rotation_euler = euler
        spine.keyframe_insert("rotation_euler", frame=frame)

    root_z(1, 0.0)
    root_z(10, 0.0)
    root_z(16, -0.2)
    root_z(21, -0.08)
    root_z(30, -0.14)
    root_z(110, -0.14)
    bend(1, 0.0)
    bend(32, 0.0)
    bend(42, 0.45)
    bend(52, -0.35)
    bend(64, 0.0)
    bend(110, 0.0)
    root.location = (0.0, 0.0, 0.0)
    spine.rotation_euler = (0.0, 0.0, 0.0)
    scene.frame_set(1)


def duplicate_pair(arm, mesh):
    jelly_arm = arm.copy()
    jelly_arm.data = arm.data.copy()
    jelly_mesh = mesh.copy()
    jelly_mesh.data = mesh.data.copy()
    bpy.context.collection.objects.link(jelly_arm)
    bpy.context.collection.objects.link(jelly_mesh)
    jelly_mesh.parent = jelly_arm
    for mod in jelly_mesh.modifiers:
        if mod.type == "ARMATURE":
            mod.object = jelly_arm
    jelly_arm.animation_data_create()
    jelly_arm.animation_data.action = arm.animation_data.action.copy()
    jelly_arm.location.x = 0.42
    jelly_arm.name = "JellyArm"
    jelly_mesh.name = "JellyBody"
    arm.location.x = -0.42
    arm.name = "PlasticArm"
    mesh.name = "PlasticBody"
    return jelly_arm, jelly_mesh


def deformed(obj, index):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    return evaluated.matrix_world @ evaluated.data.vertices[index].co


def tip_index(mesh):
    group = mesh.vertex_groups.get("JellyBreast.L.j2")
    if group is None:
        group = mesh.vertex_groups.get("JellyBreast.R.j2")
    if group is None:
        return None, 0.0
    best = None
    best_weight = 0.0
    for vertex in mesh.data.vertices:
        for assignment in vertex.groups:
            if assignment.group == group.index and assignment.weight > best_weight:
                best_weight = assignment.weight
                best = vertex.index
    return best, best_weight


def mannequin():
    clear_scene()
    scene = bpy.context.scene
    scene.render.fps = 24
    scene.render.fps_base = 1.0
    scene.frame_start = 1
    scene.frame_end = 110
    arm = build_armature()
    mesh = build_mesh()
    bind_plastic(arm, mesh)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="POSE")
    key_motion(arm)
    jelly_arm, jelly_mesh = duplicate_pair(arm, mesh)
    bpy.context.view_layer.objects.active = jelly_arm
    messages = make_jelly(jelly_arm)
    print("MAKE:")
    for line in messages:
        print(" ", line)
    names = [pb.name for pb in jelly_arm.pose.bones if pb.jelly.enabled]
    print("jelly bones", names)
    if not any(name.startswith("JellyBreast") for name in names):
        fail("breast chain was not created")
    if not any(name.startswith("JellyButt") for name in names):
        fail("butt chain was not created")
    index, weight = tip_index(jelly_mesh)
    print(f"tip vertex {index} weight {weight:.3f}")
    if index is None or weight < 0.35:
        fail(f"breast tip is not weighted to the chain ({index}, {weight})")
    breast = jelly_arm.pose.bones.get("JellyBreast.L") or jelly_arm.pose.bones.get("JellyBreast.R")
    direction = (breast.tail - breast.head).normalized()
    print(f"breast dir {tuple(round(v, 3) for v in direction)}")
    if direction.y < 0.75 or abs(direction.x) > 0.35:
        fail(f"breast chain does not point forward, dir={direction}")
    butt = jelly_arm.pose.bones.get("JellyButt.L") or jelly_arm.pose.bones.get("JellyButt.R")
    butt_dir = (butt.tail - butt.head).normalized()
    print(f"butt dir {tuple(round(v, 3) for v in butt_dir)}")
    if butt_dir.y > -0.6:
        fail(f"butt chain does not point backward, dir={butt_dir}")

    jelly_arm.data.jelly.live = True
    physics.reset_object(jelly_arm)
    physics.last_frame.pop(jelly_arm.name, None)
    physics.advances = 0
    series = []
    for frame in range(1, 111):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        jelly_local = jelly_arm.matrix_world.inverted() @ deformed(jelly_mesh, index)
        plastic_local = arm.matrix_world.inverted() @ deformed(mesh, index)
        series.append((frame, jelly_local - plastic_local))
    print(f"handler advances {physics.advances}")
    if physics.advances > 140:
        fail("simulation stepped more than once per frame")

    droop = sum((delta for _frame, delta in series[3:8]), Vector()) / 5.0
    motion = [(frame, delta - droop) for frame, delta in series]
    peak = max(motion, key=lambda item: item[1].length)
    print(
        f"droop {tuple(round(v, 4) for v in droop)} "
        f"peak frame {peak[0]} delta {tuple(round(v, 4) for v in peak[1])} len {peak[1].length:.4f}"
    )
    print(
        "motion",
        [(frame, tuple(round(v, 3) for v in delta)) for frame, delta in motion if frame in (12, 16, 18, 22, 28, 34, 42)],
    )
    if peak[1].length < 0.012:
        fail(f"jiggle is too small to read ({peak[1].length:.4f} m)")

    # Sign flips on the landing, before the later sway starts at frame 32.
    flips = 0
    previous = 0.0
    for frame, delta in motion:
        if frame < 14 or frame > 32:
            continue
        current = delta.z
        if abs(current) < 0.003 or abs(previous) < 0.003:
            previous = current
            continue
        if current * previous < 0.0:
            flips += 1
            previous = 0.0
        else:
            previous = current
    print(f"vertical sign flips on the landing {flips}")
    if flips < 2:
        fail(f"expected at least two bounces, got {flips}")
    tail = max(delta.length for frame, delta in motion if frame >= 100)
    print(f"settled leftover {tail:.4f}")
    if tail > 0.012:
        fail(f"spring did not settle ({tail:.4f})")

    # Bake and confirm the peak frame still differs from plastic.
    bpy.context.view_layer.objects.active = jelly_arm
    jelly_arm.select_set(True)
    bpy.ops.jelly.bake()
    scene.frame_set(peak[0])
    bpy.context.view_layer.update()
    baked = jelly_arm.matrix_world.inverted() @ deformed(jelly_mesh, index)
    plastic = arm.matrix_world.inverted() @ deformed(mesh, index)
    baked_delta = (baked - plastic - droop).length
    print(f"baked delta at peak {baked_delta:.4f}")
    if baked_delta < 0.008:
        fail("bake lost the jiggle")

    paint(arm, mesh, (0.55, 0.58, 0.62, 1.0))
    paint(jelly_arm, jelly_mesh, (0.86, 0.48, 0.42, 1.0))
    render(scene)
    print("mannequin ok")


def paint(arm, mesh, color):
    material = bpy.data.materials.new(mesh.name + "Clay")
    material.diffuse_color = color
    mesh.data.materials.append(material)
    arm.hide_render = True
    arm.data.display_type = "STICK"


def render(scene):
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = 960
    scene.render.resolution_y = 540
    scene.render.image_settings.file_format = "PNG"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.display.shading.show_object_outline = False
    camera_data = bpy.data.cameras.new("Cam")
    camera_data.lens = 42
    camera = bpy.data.objects.new("Cam", camera_data)
    bpy.context.collection.objects.link(camera)
    camera.location = (0.0, 2.7, 1.15)
    target = Vector((0.0, 0.0, 1.05))
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera
    for frame in (8, 18, 28, 48, 104):
        scene.frame_set(frame)
        scene.render.filepath = os.path.join(OUT, f"frame_{frame:02d}.png")
        bpy.ops.render.render(write_still=True)
        print("rendered", scene.render.filepath)


def main():
    jelly_zzz.register()
    analytical()
    mannequin()
    print("ALL OK")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        sys.exit(1)
