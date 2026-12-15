# SPDX-License-Identifier: GPL-2.0-or-later
"""World-space spring on bone tails.

The pose the animator keyed is the target. The tail lags behind it in
world space, so a jump, a turn and a moving armature all read as weight.
A chain (root stiffer than the tip) ripples instead of pivoting like a
rigid cone. That cone is the plastic look.
"""
import math

import bpy
from mathutils import Matrix, Quaternion, Vector

from .properties import gravity_vector

# (armature object name, bone name) -> {"pos": Vector, "vel": Vector, "scale": tuple}
_state = {}
last_frame = {}
baking = False
advances = 0


def reset_all():
    _state.clear()


def reset_object(arm):
    prefix = arm.name
    dead = [key for key in _state if key[0] == prefix]
    for key in dead:
        del _state[key]
    last_frame.pop(arm.name, None)


def drop_bone(arm, bone_name):
    """Forget one bone's spring so the next step starts from the keyed pose."""
    _state.pop((arm.name, bone_name), None)


def _dt(scene):
    fps = scene.render.fps / scene.render.fps_base
    if fps < 1e-3:
        fps = 24.0
    return 1.0 / fps, fps


def _simulated_bones(arm):
    """Jelly bones the spring is allowed to move. A muted link stays in the chain."""
    return [pb for pb in arm.pose.bones if pb.jelly.enabled and pb.jelly.simulate]


def _topo(bones):
    by_name = {b.name: b for b in bones}
    seen = set()
    ordered = []

    def visit(bone):
        if bone.name in seen:
            return
        seen.add(bone.name)
        parent = bone.parent
        if parent is not None and parent.name in by_name:
            visit(parent)
        ordered.append(bone)

    for bone in bones:
        visit(bone)
    return ordered


def _unscaled(mat):
    loc, rot, _scl = mat.decompose()
    return Matrix.LocRotScale(loc, rot, Vector((1.0, 1.0, 1.0)))


def rigid_target(pb, parent_matrix=None):
    """Armature-space matrix of this bone with no local spring, following parent."""
    rest = pb.bone.matrix_local
    parent = pb.parent
    if parent is None:
        return rest.copy()
    if parent_matrix is None:
        parent_matrix = parent.matrix
    parent_matrix = _unscaled(parent_matrix)
    return parent_matrix @ parent.bone.matrix_local.inverted() @ rest


def _clamp_dir(rest_dir, sim_dir, max_angle):
    dot = max(-1.0, min(1.0, rest_dir.dot(sim_dir)))
    ang = math.acos(dot)
    if ang <= max_angle or ang < 1e-5:
        return sim_dir
    swing = rest_dir.rotation_difference(sim_dir)
    clamped = Quaternion((1.0, 0.0, 0.0, 0.0)).slerp(swing, max_angle / ang)
    out = clamped @ rest_dir
    if out.length < 1e-8:
        return rest_dir
    return out.normalized()


def _colliders(arm, skip_name):
    mw = arm.matrix_world
    cols = []
    for pb in arm.pose.bones:
        if pb.name == skip_name or not pb.jelly.is_collider:
            continue
        center = mw @ ((pb.head + pb.tail) * 0.5)
        world_len = (mw.to_3x3() @ Vector((0.0, pb.length, 0.0))).length
        cols.append((center, pb.jelly.collider_radius * world_len))
    return cols


def _push_out(pos, vel, cols, personal_radius):
    for center, radius in cols:
        reach = radius + personal_radius
        delta = pos - center
        dist = delta.length
        if dist >= reach or dist < 1e-8:
            continue
        normal = delta / dist
        pos = center + normal * reach
        into = vel.dot(normal)
        if into < 0.0:
            vel = vel - normal * into * 1.2
    return pos, vel


def step_object(arm, scene, settle_steps=0):
    """Advance or re-apply springs. settle_steps > 0 integrates without a new frame of animation."""
    if arm.mode == "EDIT":
        return
    bones = _topo(_simulated_bones(arm))
    if not bones:
        return

    dt, fps = _dt(scene)
    strength = arm.data.jelly.strength
    gravity_dir = gravity_vector(arm.data.jelly.gravity_axis)
    mw = arm.matrix_world.copy()
    mw3_inv = mw.to_3x3().inverted()

    steps = max(1, settle_steps)
    # Settle replays the same target several times so droop is there on frame 1.
    for _pass in range(steps):
        solved = {}
        hz_max = max(pb.jelly.hz for pb in bones)
        sub = 8 if hz_max < 4.0 else 12
        h = dt / sub
        # Collision set does not include the bone currently being solved; built per bone.
        for pb in bones:
            parent_m = None
            if pb.parent is not None and pb.parent.name in solved:
                parent_m = solved[pb.parent.name]
            target_m = rigid_target(pb, parent_m)
            head_arm = target_m.translation.copy()
            head_w = mw @ head_arm
            target_tail_w = mw @ (target_m @ Vector((0.0, pb.length, 0.0)))
            world_len = (target_tail_w - head_w).length
            if world_len < 1e-6:
                solved[pb.name] = target_m
                continue

            settings = pb.jelly
            omega = 2.0 * math.pi * settings.hz
            strength_now = 0.0 if strength < 1e-4 else strength
            max_angle = math.radians(settings.max_angle) * strength_now
            droop = settings.droop_ratio * strength_now * world_len
            gravity = gravity_dir * (droop * omega * omega)

            key = (arm.name, pb.name)
            state = _state.get(key)
            if state is None:
                sag = gravity_dir * droop if gravity_dir.length > 0.0 else Vector()
                pos = target_tail_w + sag
                offset = pos - head_w
                if offset.length < 1e-8:
                    pos = target_tail_w
                else:
                    pos = head_w + offset.normalized() * world_len
                state = {"pos": pos, "vel": Vector((0.0, 0.0, 0.0))}
                _state[key] = state

            pos = state["pos"]
            vel = state["vel"]
            personal = settings.radius_ratio * world_len if settings.collide else 0.0
            cols = _colliders(arm, pb.name) if settings.collide else []

            rest_dir = target_tail_w - head_w
            rest_dir = rest_dir.normalized() if rest_dir.length > 1e-8 else Vector((0.0, 0.0, 1.0))

            for _sub in range(sub):
                acc = (target_tail_w - pos) * (omega * omega) - vel * (2.0 * settings.zeta * omega) + gravity
                vel = vel + acc * h
                pos = pos + vel * h
                offset = pos - head_w
                if offset.length < 1e-8:
                    pos = head_w + rest_dir * world_len
                    vel = Vector((0.0, 0.0, 0.0))
                    continue
                sim_dir = _clamp_dir(rest_dir, offset.normalized(), max_angle)
                if settings.collide and cols:
                    pos = head_w + sim_dir * world_len
                    pos, vel = _push_out(pos, vel, cols, personal)
                    offset = pos - head_w
                    if offset.length > 1e-8:
                        # Keep the bone from stretching more than a little to escape a collider.
                        length = offset.length
                        length = min(world_len * 1.12, max(world_len * 0.88, length))
                        sim_dir = offset.normalized()
                        sim_dir = _clamp_dir(rest_dir, sim_dir, max_angle)
                        pos = head_w + sim_dir * length
                        # Pull back toward rest length so collisions don't inflate the body.
                        pos = head_w + sim_dir * world_len
                else:
                    pos = head_w + sim_dir * world_len
                vel = vel - sim_dir * vel.dot(sim_dir)
                speed = vel.length
                cap = world_len * omega * 4.0
                if speed > cap and speed > 1e-8:
                    vel = vel * (cap / speed)

            if strength_now < 1e-4:
                pos = target_tail_w
                vel = Vector((0.0, 0.0, 0.0))

            state["pos"] = pos
            state["vel"] = vel

            y_w = pos - head_w
            if y_w.length < 1e-8:
                solved[pb.name] = target_m
                continue
            y_w.normalize()
            y_arm = (mw3_inv @ y_w).normalized()
            twist = (target_m.to_3x3() @ Vector((1.0, 0.0, 0.0)))
            if twist.length < 1e-8:
                twist = Vector((1.0, 0.0, 0.0))
            else:
                twist.normalize()
            x_arm = twist - y_arm * twist.dot(y_arm)
            if x_arm.length < 1e-6:
                x_arm = y_arm.cross(Vector((0.0, 0.0, 1.0)))
                if x_arm.length < 1e-6:
                    x_arm = y_arm.cross(Vector((0.0, 1.0, 0.0)))
            x_arm.normalize()
            z_arm = x_arm.cross(y_arm).normalized()
            rot = Matrix.Identity(3)
            rot.col[0] = x_arm
            rot.col[1] = y_arm
            rot.col[2] = z_arm
            mat = rot.to_4x4()
            mat.translation = head_arm
            pb.rotation_mode = "QUATERNION"
            pb.matrix = mat
            solved[pb.name] = mat

        # Squash only on tips. Scaling a parent moves connected children and
        # the chain starts fighting itself.
        for pb in bones:
            # A muted child is still parented here. Scaling the parent would drag it.
            children = [child for child in pb.children if child.jelly.enabled]
            key = (arm.name, pb.name)
            state = _state.get(key)
            if state is None or children:
                pb.scale = (1.0, 1.0, 1.0)
                if state is not None:
                    state["scale"] = (1.0, 1.0, 1.0)
                continue
            vel = state["vel"]
            head_arm = pb.matrix.translation
            head_w = mw @ head_arm
            y_w = state["pos"] - head_w
            if y_w.length < 1e-8:
                pb.scale = (1.0, 1.0, 1.0)
                state["scale"] = (1.0, 1.0, 1.0)
                continue
            y_w.normalize()
            world_len = (mw.to_3x3() @ Vector((0.0, pb.length, 0.0))).length
            omega = 2.0 * math.pi * max(pb.jelly.hz, 0.25)
            char = max(world_len * omega, 1e-4)
            amount = pb.jelly.stretch * max(strength, 0.0)
            stretch_s = 1.0 + amount * (vel.dot(y_w) / char)
            stretch_s = min(1.16, max(0.84, stretch_s))
            cross = 1.0 / math.sqrt(stretch_s)
            state["scale"] = (cross, stretch_s, cross)
            pb.scale = state["scale"]

        if settle_steps <= 0:
            break


def _chain_root(pb):
    seen = set()
    while pb is not None and pb.name not in seen:
        seen.add(pb.name)
        parent = pb.parent
        if parent is None or not parent.jelly.enabled or parent.jelly.kind != pb.jelly.kind:
            return pb
        pb = parent
    return pb


def separate_breasts(arm):
    """One pass so opposite breast tips squish instead of occupying one point.

    Bones of one chain sit on top of each other on purpose. Pushing a parent
    off its own tip slings the short nipple bone into the angle stop.
    """
    mw = arm.matrix_world
    breasts = [
        pb
        for pb in arm.pose.bones
        if (
            pb.jelly.enabled
            and pb.jelly.simulate
            and pb.jelly.kind == "breast"
            and pb.jelly.collide
        )
    ]
    if len(breasts) < 2:
        return
    roots = {pb.name: _chain_root(pb).name for pb in breasts}
    for i, a in enumerate(breasts):
        sa = _state.get((arm.name, a.name))
        if sa is None:
            continue
        for b in breasts[i + 1 :]:
            if roots[a.name] == roots[b.name]:
                continue
            sb = _state.get((arm.name, b.name))
            if sb is None:
                continue
            ra = a.jelly.radius_ratio * (mw.to_3x3() @ Vector((0.0, a.length, 0.0))).length
            rb = b.jelly.radius_ratio * (mw.to_3x3() @ Vector((0.0, b.length, 0.0))).length
            delta = sa["pos"] - sb["pos"]
            dist = delta.length
            reach = (ra + rb) * 0.65
            if dist >= reach or dist < 1e-8:
                continue
            normal = delta / dist
            push = (reach - dist) * 0.5
            sa["pos"] = sa["pos"] + normal * push
            sb["pos"] = sb["pos"] - normal * push


@bpy.app.handlers.persistent
def on_frame_change(scene, *_args):
    """Playback hook. Integrates only when the frame actually advances."""
    global advances
    if baking:
        return
    frame = scene.frame_current
    for obj in list(scene.objects):
        if obj.type != "ARMATURE":
            continue
        settings = getattr(obj.data, "jelly", None)
        if settings is None or not settings.live:
            continue
        if obj.mode == "EDIT":
            continue
        try:
            last = last_frame.get(obj.name)
            if last is None or (frame != last and frame != last + 1):
                ensure_settled(obj, scene)
                separate_breasts(obj)
                _reapply_positions(obj)
                last_frame[obj.name] = frame
                advances += 1
            elif frame == last + 1:
                step_object(obj, scene, settle_steps=0)
                separate_breasts(obj)
                _reapply_positions(obj)
                last_frame[obj.name] = frame
                advances += 1
            else:
                _reapply_positions(obj)
        except Exception as exc:
            print(f"jelly_zzz: {obj.name}: {exc}")


def _reapply_positions(arm):
    """Write stored tails back onto bones. Used when Blender evaluates the same frame twice."""
    if arm.mode == "EDIT":
        return
    bones = _topo(_simulated_bones(arm))
    if not bones:
        return
    mw = arm.matrix_world
    mw3_inv = mw.to_3x3().inverted()
    solved = {}
    for pb in bones:
        key = (arm.name, pb.name)
        state = _state.get(key)
        parent_m = solved.get(pb.parent.name) if pb.parent is not None else None
        target_m = rigid_target(pb, parent_m)
        if state is None:
            solved[pb.name] = target_m
            continue
        head_arm = target_m.translation.copy()
        head_w = mw @ head_arm
        y_w = state["pos"] - head_w
        if y_w.length < 1e-8:
            solved[pb.name] = target_m
            continue
        y_w.normalize()
        y_arm = (mw3_inv @ y_w).normalized()
        twist = target_m.to_3x3() @ Vector((1.0, 0.0, 0.0))
        if twist.length < 1e-8:
            twist = Vector((1.0, 0.0, 0.0))
        else:
            twist.normalize()
        x_arm = twist - y_arm * twist.dot(y_arm)
        if x_arm.length < 1e-6:
            x_arm = y_arm.cross(Vector((0.0, 0.0, 1.0)))
            if x_arm.length < 1e-6:
                x_arm = y_arm.cross(Vector((0.0, 1.0, 0.0)))
        x_arm.normalize()
        z_arm = x_arm.cross(y_arm).normalized()
        rot = Matrix.Identity(3)
        rot.col[0] = x_arm
        rot.col[1] = y_arm
        rot.col[2] = z_arm
        mat = rot.to_4x4()
        mat.translation = head_arm
        pb.rotation_mode = "QUATERNION"
        pb.matrix = mat
        world_len = (mw.to_3x3() @ Vector((0.0, pb.length, 0.0))).length
        state["pos"] = head_w + y_w * world_len
        pb.scale = state.get("scale", (1.0, 1.0, 1.0))
        solved[pb.name] = mat


def ensure_settled(arm, scene):
    """Drop the tails onto their hanging rest before the first visible frame."""
    reset_object(arm)
    step_object(arm, scene, settle_steps=32)
