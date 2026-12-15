# SPDX-License-Identifier: GPL-2.0-or-later
"""Build jelly chains for a body whose soft parts are welded to the spine.

Game rips often have no breast bones: every vertex of the chest sits on
Spine2, so the volume rotates as a rigid toy. This creates a short bone
chain through the mass and moves part of that weight onto it. The root
keeps some of the original weight, otherwise the flesh shears off the body.
"""
import math
import re

import bpy
from mathutils import Vector

from .assign import apply_preset, chain_level, classify, tokens

_SKIP_MESH = re.compile(
    r"eye|lash|brow|teeth|tooth|tongue|hair|brow|tear|nail|eyebrow|瞳|发|髪",
    re.IGNORECASE,
)
_LIMB_PREFIXES = (
    "arm",
    "hand",
    "finger",
    "thumb",
    "thigh",
    "calf",
    "shin",
    "foot",
    "toe",
    "leg",
    "neck",
    "head",
    "clav",
    "shoulder",
    "twist",
    "jelly",
    "breast",
    "bust",
    "hair",
    "skirt",
    "eye",
    "jaw",
    "face",
    "forearm",
    "upperarm",
)
_TORSO_PREFIXES = ("spine", "pelvis", "chest", "hip", "waist", "abdomen", "belly", "torso")
_FORBIDDEN = ("head", "neck", "eye", "jaw", "face", "brow", "lash", "teeth", "tongue", "ear", "mouth", "hair")

_ANCHORS = {
    "breast": ("spine2", "spine02", "spine002", "upperchest", "chestupper", "spine3", "spine03", "chest"),
    "butt": ("pelvis", "hip", "hips"),
    "belly": ("spine1", "spine01", "spine001", "abdomen", "waist", "spine"),
}


def _is_limb_part(part):
    for limb in _LIMB_PREFIXES:
        if part == limb or part.startswith(limb) or part.endswith(limb):
            return True
    return False


def _is_thigh_name(name):
    parts = tokens(name)
    flat = "".join(parts)
    if "jelly" in flat:
        return False
    return any(part == "thigh" or part.startswith("thigh") or part.endswith("thigh") for part in parts)


def _is_torso_name(name):
    parts = tokens(name)
    if not parts:
        return False
    if any(_is_limb_part(part) for part in parts):
        return False
    for part in parts:
        for torso in _TORSO_PREFIXES:
            if part == torso or part.startswith(torso):
                return True
    return False


def _is_forbidden_name(name):
    parts = tokens(name)
    return any(part.startswith(word) or part == word for part in parts for word in _FORBIDDEN)


def body_meshes(arm):
    found = []
    for obj in bpy.data.objects:
        if obj.type != "MESH" or obj.data is None:
            continue
        if len(obj.data.vertices) < 40:
            continue
        if _SKIP_MESH.search(obj.name):
            continue
        for mod in obj.modifiers:
            if mod.type == "ARMATURE" and mod.object == arm:
                found.append(obj)
                break
    return found


def _score_anchor(name, keys):
    parts = tokens(name)
    flat = "".join(parts)
    if any(part in {"twist", "ik", "ctrl", "jelly"} or part.startswith("jelly") for part in parts):
        return -1
    best = -1
    for index, key in enumerate(keys):
        key_flat = "".join(tokens(key))
        if flat == key_flat or flat.endswith(key_flat):
            best = max(best, 200 - index)
        elif key_flat in flat:
            best = max(best, 100 - index)
    return best


def _bone_height(arm):
    samples = []
    for bone in arm.data.bones:
        samples.append(bone.head_local.z)
        samples.append(bone.tail_local.z)
    if not samples:
        return 0.0, 1.0
    low = min(samples)
    return low, max(max(samples) - low, 1e-4)


def find_anchor(arm, region):
    override = {
        "breast": arm.data.jelly.breast_anchor,
        "butt": arm.data.jelly.butt_anchor,
        "belly": arm.data.jelly.belly_anchor,
    }.get(region, "")
    if override and override in arm.pose.bones:
        return arm.pose.bones[override]
    best = None
    best_score = -1
    for pb in arm.pose.bones:
        score = _score_anchor(pb.name, _ANCHORS[region])
        if score > best_score:
            best_score = score
            best = pb
    if best is not None and best_score >= 100:
        return best
    zmin, height = _bone_height(arm)
    target = {"breast": 0.78, "belly": 0.62, "butt": 0.52}[region]
    fallback = None
    fallback_dist = 1e9
    for pb in arm.pose.bones:
        head = pb.bone.head_local
        if abs(head.x) > height * 0.12:
            continue
        dist = abs((head.z - zmin) / height - target)
        if dist < fallback_dist:
            fallback_dist = dist
            fallback = pb
    return fallback


def _single_user(mesh):
    if mesh.data.users > 1:
        mesh.data = mesh.data.copy()


def activate(obj, mode=None):
    view_layer = bpy.context.view_layer
    view_layer.objects.active = obj
    for other in list(bpy.context.selected_objects):
        other.select_set(False)
    obj.select_set(True)
    if mode is not None and obj.mode != mode:
        bpy.ops.object.mode_set(mode=mode)


def _snapshot_pose(arm):
    return {pb.name: pb.matrix_basis.copy() for pb in arm.pose.bones}


def _restore_pose(arm, snap):
    if arm.mode != "POSE":
        activate(arm, "POSE")
    for name, basis in snap.items():
        pb = arm.pose.bones.get(name)
        if pb is not None:
            pb.matrix_basis = basis


def generated_bones(arm, region=None):
    names = []
    for bone in arm.data.bones:
        marker = bone.get("jelly_region")
        if not marker:
            continue
        if region is None or marker == region:
            names.append(bone.name)
    return names


def _index_groups(mesh):
    return {vg.index: vg for vg in mesh.vertex_groups}


def _deform_names(arm):
    return {bone.name for bone in arm.data.bones if bone.use_deform}


def _prefer_segments(arm, prefer_names):
    segments = []
    for name in prefer_names or []:
        bone = arm.data.bones.get(name)
        if bone is None or not bone.use_deform:
            continue
        segments.append((name, bone.head_local.copy(), bone.tail_local.copy()))
    return segments


def restore_generated_weights(mesh, arm, bone_names, prefer_names=None):
    """Give generated weight back to the body.

    prefer_names are an existing chain (Breast.*, Butt.*). A vertex near that
    chain returns to it. A vertex out on the belly returns to the spine.
    Outfit masks are never touched.
    """
    if not bone_names:
        return
    _single_user(mesh)
    deform_names = _deform_names(arm)
    index_of = _index_groups(mesh)
    jelly = {}
    anchors = {}
    for name in bone_names:
        vg = mesh.vertex_groups.get(name)
        if vg is None:
            continue
        jelly[vg.index] = vg
        bone = arm.data.bones.get(name)
        anchors[vg.index] = bone.get("jelly_anchor") if bone else None
    if not jelly:
        return
    _low, height = _bone_height(arm)
    reach = 0.06 * height
    prefer = _prefer_segments(arm, prefer_names)
    matrix = arm.matrix_world.inverted() @ mesh.matrix_world
    for vertex in mesh.data.vertices:
        extra_by_anchor = {}
        for group in vertex.groups:
            if group.group not in jelly or group.weight <= 1e-6:
                continue
            anchor = anchors.get(group.group)
            extra_by_anchor[anchor] = extra_by_anchor.get(anchor, 0.0) + group.weight
        if not extra_by_anchor:
            continue
        extra_total = sum(extra_by_anchor.values())
        if prefer and extra_total > 1e-6:
            co = matrix @ vertex.co
            best_name = None
            best_dist = 1e9
            for name, head, tail in prefer:
                dist, _along = _segment_hit(co, head, tail)
                if co.x * head.x < -1e-6:
                    dist += reach
                if dist < best_dist:
                    best_dist = dist
                    best_name = name
            if best_name is not None and best_dist <= reach:
                vg = mesh.vertex_groups.get(best_name)
                if vg is None:
                    vg = mesh.vertex_groups.new(name=best_name)
                previous = _read_weight(vertex, index_of, best_name)
                vg.add([vertex.index], min(1.0, previous + extra_total), "REPLACE")
                continue
        existing = []
        for group in vertex.groups:
            vg = index_of.get(group.group)
            if vg is None or vg.index in jelly or group.weight <= 1e-6:
                continue
            # Chest Mask / Body are outfit masks, not skinning. Putting the
            # jelly weight back onto them punches holes in the body.
            if vg.name in deform_names and (_is_torso_name(vg.name) or _is_thigh_name(vg.name)):
                existing.append((vg, group.weight))
        for anchor, extra in extra_by_anchor.items():
            sources = existing
            if not sources and anchor:
                vg = mesh.vertex_groups.get(anchor)
                if vg is None:
                    vg = mesh.vertex_groups.new(name=anchor)
                sources = [(vg, 1.0)]
            total = sum(weight for _vg, weight in sources) or 1.0
            for vg, weight in sources:
                vg.add([vertex.index], min(1.0, weight + extra * (weight / total)), "REPLACE")
    for vg in jelly.values():
        mesh.vertex_groups.remove(vg)


def remove_generated(arm, region, prefer_names=None):
    names = generated_bones(arm, region)
    if not names:
        return []
    pose = _snapshot_pose(arm)
    if arm.mode != "OBJECT":
        activate(arm, "OBJECT")
    for mesh in body_meshes(arm):
        restore_generated_weights(mesh, arm, names, prefer_names)
    activate(arm, "EDIT")
    for name in names:
        edit_bone = arm.data.edit_bones.get(name)
        if edit_bone is not None:
            arm.data.edit_bones.remove(edit_bone)
    activate(arm, "POSE")
    _restore_pose(arm, pose)
    return names


def _calm_existing(pb):
    """Authored deform bones already own the volume, so the loose generated preset whips them.

    Keep the lag and one bounce. Cut the swing that turns a breast into a flail.
    """
    jelly = pb.jelly
    jelly.max_angle *= 0.45
    jelly.droop_ratio *= 0.55
    jelly.zeta = min(1.2, max(jelly.zeta, 0.34) * 1.35)
    jelly.stretch *= 0.45


def connect_existing(arm):
    """Hang springs on bones the rig already has. Do not build a second chain.

    Generated Jelly* bones for those parts are removed. Their weight goes back
    onto the nearby existing bone, or onto the spine if it was never on the body.
    Hair and skirt stay on Find by Name: a whole hair rig is not body jelly.
    """
    regions = ("breast", "butt", "belly", "thigh")
    found = []
    for pb in arm.pose.bones:
        if not pb.bone.use_deform or pb.bone.get("jelly_region"):
            continue
        kind = classify(pb.name)
        if kind not in regions:
            continue
        found.append((pb.name, kind))
    if not found:
        return {
            "ok": False,
            "message": "No breast, butt, belly, or thigh bones in this rig. Build chains from scratch",
            "bones": [],
        }
    removed = []
    for region in regions:
        targets = [name for name, kind in found if kind == region]
        if not targets:
            continue
        removed.extend(remove_generated(arm, region, prefer_names=targets))
    matched = []
    for pb in arm.pose.bones:
        if not pb.bone.use_deform or pb.bone.get("jelly_region"):
            continue
        kind = classify(pb.name)
        if kind not in regions:
            continue
        # Breast_0 is a nipple widget a few millimetres long. A pendulum on it
        # spins the tip into the angle stop.
        parent = pb.parent
        if parent is not None and pb.bone.length < parent.length * 0.35:
            pb.jelly.enabled = False
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
            pb.scale = (1.0, 1.0, 1.0)
            continue
        pb.jelly.enabled = True
        pb.jelly.kind = kind
        matched.append(pb)
    for pb in matched:
        apply_preset(pb, pb.jelly.kind, chain_level(pb))
        _calm_existing(pb)
    counts = {}
    for pb in matched:
        counts[pb.jelly.kind] = counts.get(pb.jelly.kind, 0) + 1
    summary = ", ".join(f"{kind} {count}" for kind, count in sorted(counts.items()))
    return {
        "ok": True,
        "message": f"Connected {len(matched)} ({summary}). Removed generated: {len(removed)}",
        "bones": [pb.name for pb in matched],
    }


def _mesh_cache(mesh, arm, deform_names):
    """Rest-pose points in armature space, plus deform weights per vertex.

    Outfit masks (Body, Chest Mask, B_Line) share the vertex but do not move
    it. They stay out of the map so a rebuild cannot treat them as spine.
    """
    _single_user(mesh)
    matrix = arm.matrix_world.inverted() @ mesh.matrix_world
    count = len(mesh.data.vertices)
    flat = [0.0] * (count * 3)
    mesh.data.vertices.foreach_get("co", flat)
    index_of = _index_groups(mesh)
    points = []
    for index in range(count):
        co = matrix @ Vector((flat[index * 3], flat[index * 3 + 1], flat[index * 3 + 2]))
        weights = {}
        forbidden = 0.0
        torso = 0.0
        thigh = 0.0
        for group in mesh.data.vertices[index].groups:
            vg = index_of.get(group.group)
            if vg is None or group.weight <= 1e-4 or vg.name not in deform_names:
                continue
            weights[vg.name] = group.weight
            if _is_forbidden_name(vg.name):
                forbidden += group.weight
            if _is_torso_name(vg.name):
                torso += group.weight
            if _is_thigh_name(vg.name):
                thigh += group.weight
        points.append(
            {
                "i": index,
                "co": co,
                "w": weights,
                "torso": torso,
                "thigh": thigh,
                "forbidden": forbidden,
            }
        )
    return points


def _forward_from_breasts(arm):
    """Average of the breast chains already in the rig. None if they disagree."""
    total = Vector((0.0, 0.0, 0.0))
    count = 0
    for pb in arm.pose.bones:
        if pb.bone.get("jelly_region"):
            continue
        if classify(pb.name) != "breast":
            continue
        span = pb.bone.tail_local - pb.bone.head_local
        span.z = 0.0
        if span.length < 1e-4:
            continue
        total += span.normalized()
        count += 1
    if count == 0 or total.length < 0.4:
        return None
    total.z = 0.0
    return total.normalized()


def estimate_forward(arm, caches, anchor):
    """Unit vector in armature XY pointing out of the chest.

    An existing breast chain already knows the direction. Without one, forward
    is where both sides bulge at breast width. Wings are wider than that, and
    a bare back sits on the center line, so neither of those wins.
    """
    existing = _forward_from_breasts(arm)
    if existing is not None:
        return existing
    _zmin, height = _bone_height(arm)
    origin = anchor.bone.head_local
    offsets = []
    z0 = min(origin.z, anchor.bone.tail_local.z) - 0.02 * height
    z1 = max(origin.z, anchor.bone.tail_local.z) + 0.04 * height
    limit = 0.28 * height
    for points in caches.values():
        for point in points:
            if point["forbidden"] > 0.35:
                continue
            if point["torso"] < 0.2 and _region_weight(point, "breast") < 0.12:
                continue
            co = point["co"]
            if co.z < z0 or co.z > z1:
                continue
            offset = Vector((co.x - origin.x, co.y - origin.y, 0.0))
            if offset.length < 1e-5 or offset.length > limit:
                continue
            offsets.append(offset)
    if len(offsets) < 30:
        return None
    best = None
    best_score = 0.0
    for step in range(36):
        angle = step * math.pi / 36.0
        forward = Vector((math.cos(angle), math.sin(angle), 0.0))
        side = Vector((-forward.y, forward.x, 0.0))
        left = []
        right = []
        for offset in offsets:
            if offset.dot(side) >= 0.0:
                left.append(offset)
            else:
                right.append(offset)
        if len(left) < 8 or len(right) < 8:
            continue
        left_cap = sorted(left, key=lambda offset: offset.dot(forward))
        right_cap = sorted(right, key=lambda offset: offset.dot(forward))
        left_cap = left_cap[int(len(left_cap) * 0.85) :]
        right_cap = right_cap[int(len(right_cap) * 0.85) :]
        left_apex = sum(offset.dot(forward) for offset in left_cap) / len(left_cap)
        right_apex = sum(offset.dot(forward) for offset in right_cap) / len(right_cap)
        left_lat = sum(abs(offset.dot(side)) for offset in left_cap) / len(left_cap)
        right_lat = sum(abs(offset.dot(side)) for offset in right_cap) / len(right_cap)
        pair = min(left_apex, right_apex)
        if pair <= 0.0:
            continue
        balance = 1.0 - abs(left_apex - right_apex) / (abs(left_apex) + abs(right_apex))
        lat_lo = 0.02 * height
        lat_hi = 0.12 * height
        if lat_lo <= left_lat <= lat_hi and lat_lo <= right_lat <= lat_hi:
            lateral_factor = 1.0
        elif left_lat < lat_lo and right_lat < lat_lo:
            lateral_factor = 0.45
        else:
            lateral_factor = 0.15
        score = pair * max(0.0, balance) * lateral_factor
        if score > best_score:
            best_score = score
            best = forward
    if best is None or best.length < 1e-8:
        return None
    best.z = 0.0
    return best.normalized()


def _character_axes(forward):
    up = Vector((0.0, 0.0, 1.0))
    side = up.cross(forward)
    if side.length < 1e-8:
        side = Vector((1.0, 0.0, 0.0))
    side.normalize()
    if side.x < 0.0:
        side = -side
    return up, side


def _smoothstep(edge0, edge1, value):
    if edge1 <= edge0:
        return 1.0
    t = max(0.0, min(1.0, (value - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _segment_hit(point, start, end):
    span = end - start
    length2 = span.length_squared
    if length2 < 1e-12:
        return (point - start).length, 0.0
    t = max(0.0, min(1.0, (point - start).dot(span) / length2))
    closest = start + span * t
    return (point - closest).length, t


def _adjacency(mesh):
    count = len(mesh.data.vertices)
    neighbors = [[] for _ in range(count)]
    for edge in mesh.data.edges:
        a, b = edge.vertices
        neighbors[a].append(b)
        neighbors[b].append(a)
    return neighbors


def _read_weight(vertex, index_of, name):
    for group in vertex.groups:
        vg = index_of.get(group.group)
        if vg is not None and vg.name == name:
            return group.weight
    return 0.0


def _paint_lobe(mesh, points_by_index, lobe_indices, bones, base, tip, sigma, max_influence, source_names):
    if sigma < 1e-6:
        return 0
    index_of = _index_groups(mesh)
    changes = {name: {} for name in list(source_names) + [bone[0] for bone in bones]}
    painted = 0
    centers = (0.18, 0.52, 0.86) if len(bones) >= 3 else (0.32, 0.78) if len(bones) == 2 else (0.6,)
    width = 0.30 if len(bones) >= 3 else 0.42
    for index in lobe_indices:
        point = points_by_index[index]
        sources = [(name, point["w"].get(name, 0.0)) for name in source_names]
        sources = [(name, weight) for name, weight in sources if weight > 1e-4]
        total = sum(weight for _name, weight in sources)
        if total < 0.2:
            continue
        dist, t = _segment_hit(point["co"], base, tip)
        if t < -0.05 or t > 1.15:
            continue
        influence = 2.718281828 ** (-((dist / sigma) ** 2))
        glue = _smoothstep(0.0, 0.42, t)
        influence *= 0.18 + 0.82 * glue
        influence = min(max_influence, influence)
        if influence < 0.04:
            continue
        move = influence * total
        for name, weight in sources:
            changes[name][index] = max(0.0, weight - move * (weight / total))
        shares = [2.718281828 ** (-(((t - center) / width) ** 2)) for center in centers]
        share_sum = sum(shares) or 1.0
        for (bone_name, _level), share in zip(bones, shares):
            changes[bone_name][index] = move * (share / share_sum)
        painted += 1
    for name, values in changes.items():
        if not values:
            continue
        vg = mesh.vertex_groups.get(name)
        if vg is None:
            vg = mesh.vertex_groups.new(name=name)
        for index, weight in values.items():
            point = points_by_index.get(index)
            if weight <= 1e-4:
                if point is not None:
                    point["w"].pop(name, None)
                try:
                    vg.remove([index])
                except RuntimeError:
                    pass
            else:
                if point is not None:
                    point["w"][name] = weight
                vg.add([index], weight, "REPLACE")
    return painted


def _smooth_and_cap(mesh, bone_names, anchor_name, max_influence, deform_names):
    if not bone_names:
        return
    neighbors = _adjacency(mesh)
    index_of = _index_groups(mesh)
    jelly_index = {}
    for name in bone_names:
        vg = mesh.vertex_groups.get(name)
        if vg is not None:
            jelly_index[name] = vg.index
    if not jelly_index:
        return
    allowed = set()
    current = {name: {} for name in jelly_index}
    for vertex in mesh.data.vertices:
        torso = 0.0
        jelly_sum = 0.0
        for group in vertex.groups:
            vg = index_of.get(group.group)
            if vg is None:
                continue
            if vg.name in deform_names and (_is_torso_name(vg.name) or vg.name == anchor_name):
                torso += group.weight
            if vg.name in jelly_index and group.weight > 1e-5:
                current[vg.name][vertex.index] = group.weight
                jelly_sum += group.weight
        if torso > 0.12 or jelly_sum > 0.02:
            if not any(
                index_of.get(group.group) is not None
                and _is_forbidden_name(index_of[group.group].name)
                and group.weight > 0.35
                for group in vertex.groups
            ):
                allowed.add(vertex.index)
    for _ in range(2):
        nxt = {name: {} for name in jelly_index}
        seeds = set()
        for values in current.values():
            seeds.update(values.keys())
        touch = set()
        for index in seeds:
            if index in allowed:
                touch.add(index)
            for other in neighbors[index]:
                if other in allowed:
                    touch.add(other)
        for index in touch:
            for name in jelly_index:
                acc = current[name].get(index, 0.0) * 3.0
                count = 3.0
                for other in neighbors[index]:
                    if other not in allowed:
                        continue
                    acc += current[name].get(other, 0.0)
                    count += 1.0
                value = acc / count
                if value > 1e-4:
                    nxt[name][index] = value
        current = nxt
    anchor = mesh.vertex_groups.get(anchor_name)
    for index in allowed:
        total = sum(current[name].get(index, 0.0) for name in jelly_index)
        scale = 1.0
        if total > max_influence and total > 1e-6:
            scale = max_influence / total
        written = 0.0
        for name, vg_index in jelly_index.items():
            vg = index_of[vg_index]
            value = current[name].get(index, 0.0) * scale
            if value <= 1e-4:
                if any(group.group == vg.index for group in mesh.data.vertices[index].groups):
                    try:
                        vg.remove([index])
                    except RuntimeError:
                        pass
            else:
                vg.add([index], value, "REPLACE")
                written += value
        if anchor is not None and total > max_influence:
            # Give the clamped remainder back to the body so the vertex stays fully weighted.
            give = total - max_influence
            previous = _read_weight(mesh.data.vertices[index], index_of, anchor_name)
            anchor.add([index], min(1.0, previous + give), "REPLACE")
        _ = written
    _normalize_touched(mesh, allowed, deform_names)


def _normalize_touched(mesh, indices, deform_names):
    """Rescale deform weights only. Mask groups stay at the value the outfit uses."""
    index_of = _index_groups(mesh)
    for index in indices:
        vertex = mesh.data.vertices[index]
        deform = []
        has_other = False
        for group in vertex.groups:
            vg = index_of.get(group.group)
            if vg is None or group.weight <= 0.0:
                continue
            if vg.name in deform_names:
                deform.append((vg, group.weight))
            else:
                has_other = True
        total = sum(weight for _vg, weight in deform)
        if total <= 1e-6:
            continue
        if has_other:
            # Masks already share this vertex. Do not pull them into the
            # skinning sum, and do not scale them down to make room.
            if total <= 1.02:
                continue
            scale = 1.0 / total
        else:
            if abs(total - 1.0) < 0.02:
                continue
            scale = 1.0 / total
        for vg, weight in deform:
            vg.add([index], weight * scale, "REPLACE")


def _tint(pb):
    try:
        pb.color.palette = "CUSTOM"
        pb.color.custom.normal = (0.93, 0.31, 0.52)
        pb.color.custom.select = (1.0, 0.62, 0.74)
        pb.color.custom.active = (1.0, 0.78, 0.42)
    except (AttributeError, TypeError):
        return


def _create_chain(arm, specs, parent_name, region, anchor_name):
    """specs: list of (name, head, tail, level). Returns names in order."""
    activate(arm, "EDIT")
    parent = arm.data.edit_bones.get(parent_name)
    if parent is None:
        raise RuntimeError(f"Missing bone {parent_name}")
    created = []
    previous = parent
    for name, head, tail, _level in specs:
        if name in arm.data.edit_bones:
            arm.data.edit_bones.remove(arm.data.edit_bones[name])
        edit_bone = arm.data.edit_bones.new(name)
        edit_bone.head = head
        edit_bone.tail = tail
        edit_bone.parent = previous
        edit_bone.use_connect = False
        edit_bone.use_deform = True
        edit_bone.inherit_scale = "NONE"
        try:
            edit_bone.align_roll(Vector((0.0, 0.0, 1.0)))
        except ValueError:
            edit_bone.roll = 0.0
        edit_bone["jelly_region"] = region
        edit_bone["jelly_anchor"] = anchor_name
        previous = edit_bone
        created.append(name)
    activate(arm, "POSE")
    for name, _head, _tail, level in specs:
        pb = arm.pose.bones.get(name)
        if pb is None:
            continue
        _tint(pb)
    return created


def _chain_specs(base, tip, base_name, count):
    span = tip - base
    length = span.length
    if length < 1e-6:
        return []
    direction = span / length
    specs = []
    for index in range(count):
        head = base + direction * (length * index / count)
        tail = base + direction * (length * (index + 1) / count)
        suffix = "" if index == 0 else f".j{index}"
        specs.append((base_name + suffix, head, tail, min(index, 2)))
    return specs


def _collect_caches(arm):
    meshes = body_meshes(arm)
    deform_names = _deform_names(arm)
    caches = {mesh.name: _mesh_cache(mesh, arm, deform_names) for mesh in meshes}
    return meshes, caches, deform_names


def _region_weight(point, region):
    total = 0.0
    for name, weight in point["w"].items():
        if classify(name) == region:
            total += weight
    return total


def _select_lobe(
    cache_points,
    origin,
    direction,
    up,
    side,
    height,
    z0,
    z1,
    side_sign,
    side_cut,
    radius,
    use_thigh=False,
    region=None,
):
    chosen = []
    for point in cache_points:
        region_w = _region_weight(point, region) if region else 0.0
        mass = point["torso"] + (point.get("thigh", 0.0) if use_thigh else 0.0) + region_w
        if point["forbidden"] > 0.35:
            continue
        # A breast already skinned to Breast.* has little spine weight. Keep
        # it, and keep the skinned surface in front of the chest even when the
        # heaviest group is a mask the cache no longer counts.
        if region == "breast":
            if mass < 0.18 and sum(point["w"].values()) < 0.2:
                continue
        elif mass < 0.22:
            continue
        co = point["co"]
        if co.z < z0 or co.z > z1:
            continue
        offset = co - origin
        if offset.length > radius:
            continue
        depth = offset.dot(direction)
        if depth < height * 0.008:
            continue
        lateral = offset.dot(side)
        if side_sign != 0 and lateral * side_sign < side_cut:
            continue
        # Keep the lobe on its own half. side_cut lets the center belong to both a little.
        chosen.append(point)
    return chosen


def _median(values):
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return 0.5 * (ordered[mid - 1] + ordered[mid])


def extract_region(arm, region, frame=None, claimed=None):
    """Create chains for one region. frame is (forward, up, side) reused across regions."""
    if region not in ("breast", "butt", "belly", "thigh"):
        return {"ok": False, "message": f"Unknown region {region}", "frame": frame, "bones": []}
    meshes, caches, _deform_names = _collect_caches(arm)
    if not meshes:
        return {
            "ok": False,
            "message": "No mesh with an Armature modifier on this armature",
            "frame": frame,
            "bones": [],
        }
    if region == "thigh":
        return _extract_thighs(arm, meshes, caches, frame)

    anchor = find_anchor(arm, region)
    if anchor is None:
        return {"ok": False, "message": f"No anchor bone for '{region}'", "frame": frame, "bones": []}
    if frame is None or frame[0] is None:
        forward = estimate_forward(arm, caches, anchor if region == "breast" else find_anchor(arm, "breast") or anchor)
        if forward is None:
            return {
                "ok": False,
                "message": "Could not tell which way the model faces. Stand the rest pose upright and set the breast anchor",
                "frame": frame,
                "bones": [],
            }
        up, side = _character_axes(forward)
        frame = (forward, up, side)
    forward, up, side = frame
    direction = forward if region != "butt" else -forward
    zmin, height = _bone_height(arm)
    origin = anchor.bone.head_local.copy()
    if region == "breast":
        # The anchor head is often the bottom of the chest bone. Extending
        # 5% of the whole skeleton below that reaches the belly, and the
        # chain then aims at the fold.
        bone_lo = min(origin.z, anchor.bone.tail_local.z)
        bone_hi = max(origin.z, anchor.bone.tail_local.z)
        z0 = bone_lo - 0.012 * height
        z1 = bone_hi + 0.02 * height
        count = 3
        max_influence = 0.92
        radius = 0.20 * height
        lobes = (-1, 1)
        side_cut = 0.012 * height
    elif region == "butt":
        z0 = origin.z - 0.14 * height
        z1 = origin.z + 0.07 * height
        count = 3
        max_influence = 0.88
        radius = 0.18 * height
        lobes = (-1, 1)
        side_cut = 0.012 * height
    else:
        z0 = origin.z - 0.06 * height
        z1 = origin.z + 0.08 * height
        count = 2
        max_influence = 0.62
        radius = 0.16 * height
        lobes = (0,)
        side_cut = 0.0

    anchor_name = anchor.name
    pose = _snapshot_pose(arm)
    remove_generated(arm, region)
    # Caches went stale if we restored weights; rebuild.
    meshes, caches, deform_names = _collect_caches(arm)
    kind = region
    label = {"breast": "JellyBreast", "butt": "JellyButt", "belly": "JellyBelly"}[region]
    made = []
    painted_total = 0
    source_names = [anchor_name]
    for mesh in meshes:
        for point in caches[mesh.name]:
            for name in point["w"]:
                if name in source_names:
                    continue
                # An existing Breast.* chain is the mass we are taking over.
                if _is_torso_name(name) or classify(name) == region or (region == "butt" and _is_thigh_name(name)):
                    source_names.append(name)

    for sign in lobes:
        lobe_points = []
        for mesh in meshes:
            chosen = _select_lobe(
                caches[mesh.name],
                origin,
                direction,
                up,
                side,
                height,
                z0,
                z1,
                sign,
                side_cut,
                radius,
                use_thigh=(region == "butt"),
                region=region,
            )
            if claimed:
                block = claimed.get(mesh.name, set())
                chosen = [point for point in chosen if point["i"] not in block]
            for point in chosen:
                point["mesh"] = mesh.name
            lobe_points.extend(chosen)
        if len(lobe_points) < 8:
            continue
        if region == "breast":
            lobe_points = _focus_bulge(lobe_points, origin, direction)
            if len(lobe_points) < 8:
                continue
        coords = [point["co"] for point in lobe_points]
        placed = _place_lobe(coords, direction, up, side, origin, height)
        if placed is None:
            continue
        base, tip = placed
        span = (tip - base).length
        min_span = 0.035 * height
        if span < min_span:
            tip = base + (tip - base).normalized() * min_span
        if sign < 0:
            base_name = f"{label}.R"
        elif sign > 0:
            base_name = f"{label}.L"
        else:
            base_name = label
        # Positive side points to +X, which Blender calls .L. sign is the side filter:
        # _select_lobe keeps lateral * sign >= cut. sign > 0 is the +side half = .L.
        specs = _chain_specs(base, tip, base_name, count)
        if not specs:
            continue
        names = _create_chain(arm, specs, anchor_name, region, anchor_name)
        distances = []
        for point in lobe_points:
            dist, _t = _segment_hit(point["co"], base, tip)
            distances.append(dist)
        sigma = max(_median(distances) * 1.15, 0.02 * height)
        bone_levels = [(name, level) for name, _h, _t, level in specs]
        for mesh in meshes:
            indexes = [point["i"] for point in lobe_points if point["mesh"] == mesh.name]
            by_index = {point["i"]: point for point in caches[mesh.name]}
            painted_total += _paint_lobe(
                mesh, by_index, indexes, bone_levels, base, tip, sigma, max_influence, source_names
            )
        deform_names.update(names)
        for mesh in meshes:
            _smooth_and_cap(mesh, names, anchor_name, max_influence, deform_names)
            if claimed is not None:
                vg_indexes = [mesh.vertex_groups[name].index for name in names if name in mesh.vertex_groups]
                owned = claimed.setdefault(mesh.name, set())
                for vertex in mesh.data.vertices:
                    total = sum(group.weight for group in vertex.groups if group.group in vg_indexes)
                    if total > 0.25:
                        owned.add(vertex.index)
        for name, _head, _tail, level in specs:
            pb = arm.pose.bones.get(name)
            if pb is not None:
                apply_preset(pb, kind, level)
                _tint(pb)
        made.extend(names)

    _restore_pose(arm, pose)
    if not made:
        return {
            "ok": False,
            "message": f"Could not find mass for '{region}' (anchor {anchor_name}). Set the bone in the panel",
            "frame": frame,
            "bones": [],
        }
    return {
        "ok": True,
        "message": (
            f"{region}: {len(made)} bones from {anchor_name}, {painted_total} vertices, "
            f"forward ({forward.x:.2f}, {forward.y:.2f})"
        ),
        "frame": frame,
        "bones": made,
    }


def _focus_bulge(points, origin, direction):
    """Keep the protrusion around its apex.

    The loose chest query also contains the underbust and the side of the
    ribcage. Those are less far forward, so the nipple cluster is the apex
    and everything well behind or beside it is not this breast.
    """
    if len(points) < 12:
        return points
    ranked = sorted(points, key=lambda point: (point["co"] - origin).dot(direction))
    cap = ranked[int(len(ranked) * 0.80) :]
    apex_offset = Vector((0.0, 0.0, 0.0))
    for point in cap:
        apex_offset += point["co"] - origin
    apex_offset /= len(cap)
    apex = origin + apex_offset
    apex_depth = apex_offset.dot(direction)
    radial = []
    for point in ranked[len(ranked) // 2 :]:
        offset = point["co"] - apex
        along = offset.dot(direction)
        radial.append((offset - direction * along).length)
    radial.sort()
    radius = radial[min(len(radial) - 1, int(len(radial) * 0.70))]
    radius = max(radius, abs(apex_depth) * 0.45, 1e-4)
    kept = []
    for point in points:
        offset = point["co"] - apex
        along = offset.dot(direction)
        cross = (offset - direction * along).length
        if along < -radius * 0.85:
            continue
        if cross > radius * 1.15:
            continue
        kept.append(point)
    if len(kept) < 8:
        return points
    return kept


def _place_lobe(coords, direction, up, side, origin, height):
    """Aim the chain out through the apex, from the chest wall toward the nipple.

    The front half of a breast is the underside. Averaging it, then dropping
    the tip by a fraction of the whole skeleton (hair and props included),
    plants the chain on the fold.
    """
    scored = []
    for co in coords:
        offset = co - origin
        scored.append((offset.dot(direction), offset.dot(side), offset.dot(up)))
    if len(scored) < 8:
        return None
    scored.sort(key=lambda item: item[0])
    cap = scored[int(len(scored) * 0.85) :]
    if len(cap) < 4:
        return None
    depth = sum(item[0] for item in cap) / len(cap)
    lateral = sum(item[1] for item in cap) / len(cap)
    vertical = sum(item[2] for item in cap) / len(cap)
    if depth < height * 0.01:
        return None
    # Same lateral and height at both ends, so the bone cannot yaw into the armpit
    # or pitch down into the fold. The root stays on the wall, the tip inside the apex.
    base = origin + side * lateral + up * vertical + direction * (depth * 0.08)
    tip = origin + side * lateral + up * vertical + direction * (depth * 0.90)
    if (tip - base).length < 1e-5:
        return None
    return base, tip


def _extract_thighs(arm, meshes, caches, frame):
    if frame is None or frame[0] is None:
        anchor = find_anchor(arm, "breast") or find_anchor(arm, "belly")
        forward = estimate_forward(arm, caches, anchor) if anchor else None
        if forward is None:
            return {"ok": False, "message": "Thighs need the breast orientation first", "frame": frame, "bones": []}
        up, side = _character_axes(forward)
        frame = (forward, up, side)
    forward, up, side = frame
    zmin, height = _bone_height(arm)
    thigh_names = []
    for pb in arm.pose.bones:
        parts = tokens(pb.name)
        flat = "".join(parts)
        if "jelly" in flat:
            continue
        if any(part == "thigh" or part.endswith("thigh") or part.startswith("thigh") for part in parts):
            thigh_names.append(pb.name)
    if not thigh_names:
        return {"ok": False, "message": "No thigh bones", "frame": frame, "bones": []}
    pose = _snapshot_pose(arm)
    remove_generated(arm, "thigh")
    meshes, caches, deform_names = _collect_caches(arm)
    made = []
    painted = 0
    for thigh_name in thigh_names:
        indexes_by_mesh = {}
        coords = []
        for mesh in meshes:
            chosen = []
            for point in caches[mesh.name]:
                weight = point["w"].get(thigh_name, 0.0)
                if weight < 0.45 or point["forbidden"] > 0.35:
                    continue
                chosen.append(point)
                coords.append(point["co"])
            indexes_by_mesh[mesh.name] = chosen
        if len(coords) < 20:
            continue
        center = sum(coords, Vector()) / len(coords)
        sign = 1.0 if center.x >= 0.0 else -1.0
        outward = side * sign
        direction = (-forward * 0.8 + outward * 0.55).normalized()
        base = center - direction * (0.02 * height)
        tip = center + direction * (0.045 * height)
        base_name = "JellyThigh.L" if sign > 0.0 else "JellyThigh.R"
        specs = _chain_specs(base, tip, base_name, 1)
        names = _create_chain(arm, specs, thigh_name, "thigh", thigh_name)
        for mesh in meshes:
            by_index = {point["i"]: point for point in caches[mesh.name]}
            indexes = [point["i"] for point in indexes_by_mesh[mesh.name]]
            painted += _paint_lobe(
                mesh,
                by_index,
                indexes,
                [(names[0], 0)],
                base,
                tip,
                0.05 * height,
                0.38,
                [thigh_name],
            )
            deform_names.update(names)
            _smooth_and_cap(mesh, names, thigh_name, 0.38, deform_names)
        pb = arm.pose.bones.get(names[0])
        if pb is not None:
            apply_preset(pb, "thigh", 0)
            _tint(pb)
        made.extend(names)
    _restore_pose(arm, pose)
    if not made:
        return {"ok": False, "message": "Thighs were not found", "frame": frame, "bones": []}
    return {
        "ok": True,
        "message": f"thigh: {len(made)} bones, {painted} vertices",
        "frame": frame,
        "bones": made,
    }


def split_bone(arm, bone_name, kind=None):
    """Turn one rigid deform bone into a 3-bone chain and split its weights."""
    pb = arm.pose.bones.get(bone_name)
    if pb is None:
        return {"ok": False, "message": f"No bone {bone_name}", "bones": []}
    if any(child.bone.use_deform for child in pb.children):
        return {"ok": False, "message": f"{bone_name} is already a chain", "bones": [bone_name]}
    kind = kind or (pb.jelly.kind if pb.jelly.enabled else "breast")
    pose = _snapshot_pose(arm)
    head = pb.bone.head_local.copy()
    tail = pb.bone.tail_local.copy()
    span = tail - head
    if span.length < 1e-6:
        return {"ok": False, "message": f"{bone_name} has zero length", "bones": []}
    parent_name = pb.parent.name if pb.parent else None
    activate(arm, "EDIT")
    edit_bone = arm.data.edit_bones[bone_name]
    direction = (edit_bone.tail - edit_bone.head).normalized()
    full = (tail - head).length
    edit_bone.tail = edit_bone.head + direction * (full * 0.4)
    roll = edit_bone.roll
    names = [bone_name, bone_name + ".j1", bone_name + ".j2"]
    lengths = (0.4, 0.33, 0.27)
    cursor = edit_bone.tail.copy()
    previous = edit_bone
    for name, fraction in zip(names[1:], lengths[1:]):
        if name in arm.data.edit_bones:
            arm.data.edit_bones.remove(arm.data.edit_bones[name])
        child = arm.data.edit_bones.new(name)
        child.head = cursor.copy()
        child.tail = cursor + direction * (full * fraction)
        child.parent = previous
        child.use_connect = False
        child.use_deform = True
        child.inherit_scale = "NONE"
        child.roll = roll
        child["jelly_region"] = "split"
        child["jelly_anchor"] = bone_name
        cursor = child.tail.copy()
        previous = child
    activate(arm, "POSE")
    _restore_pose(arm, pose)
    for mesh in body_meshes(arm):
        _split_weights(mesh, arm, names, head, tail)
    for level, name in enumerate(names):
        bone_pb = arm.pose.bones.get(name)
        if bone_pb is not None:
            apply_preset(bone_pb, kind, min(level, 2))
            _tint(bone_pb)
    if parent_name:
        pass
    return {"ok": True, "message": f"{bone_name} split into 3", "bones": names}


def _split_weights(mesh, arm, names, head, tail):
    vg = mesh.vertex_groups.get(names[0])
    if vg is None:
        return
    _single_user(mesh)
    index_of = _index_groups(mesh)
    to_arm = arm.matrix_world.inverted() @ mesh.matrix_world
    span = tail - head
    length2 = span.length_squared or 1.0
    centers = (0.15, 0.5, 0.85)
    assignments = {name: {} for name in names}
    for vertex in mesh.data.vertices:
        weight = 0.0
        for group in vertex.groups:
            if group.group == vg.index:
                weight = group.weight
                break
        if weight <= 1e-4:
            continue
        co = to_arm @ vertex.co
        t = max(0.0, min(1.0, (co - head).dot(span) / length2))
        shares = [2.718281828 ** (-(((t - center) / 0.22) ** 2)) for center in centers]
        total = sum(shares) or 1.0
        for name, share in zip(names, shares):
            assignments[name][vertex.index] = weight * (share / total)
    for name, values in assignments.items():
        group = mesh.vertex_groups.get(name)
        if group is None:
            group = mesh.vertex_groups.new(name=name)
        for index, value in values.items():
            group.add([index], value, "REPLACE")
    _ = index_of


def auto_colliders(arm):
    rules = (
        (re.compile(r"spine|chest|pelvis|hip", re.IGNORECASE), 0.22),
        (re.compile(r"upper.?arm|fore.?arm|lower.?arm", re.IGNORECASE), 0.2),
        (re.compile(r"thigh|calf|shin", re.IGNORECASE), 0.2),
    )
    count = 0
    for pb in arm.pose.bones:
        if "jelly" in pb.name.lower():
            pb.jelly.is_collider = False
            continue
        if not pb.bone.use_deform:
            continue
        matched = None
        for pattern, radius in rules:
            if pattern.search(pb.name):
                matched = radius
                break
        # "hip" inside unrelated names is already rare; skip twist/ik duplicates.
        parts = set(tokens(pb.name))
        if parts & {"ik", "ctrl", "twist", "helper"}:
            continue
        if matched is None:
            continue
        # A breast bone named with "chest" should not become a wall.
        if classify(pb.name) in {"breast", "butt", "belly", "hair", "skirt"}:
            continue
        pb.jelly.is_collider = True
        pb.jelly.collider_radius = matched
        count += 1
    return count


