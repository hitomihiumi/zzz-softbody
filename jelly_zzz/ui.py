# SPDX-License-Identifier: GPL-2.0-or-later
import bpy

from .operators import context_armature

# Body chains are short. Past this, hair and skirt would fill the sidebar,
# so only the chain of the active bone is listed.
_CHAIN_LIST_LIMIT = 24


def _view_bone(context, arm):
    bone = context.active_pose_bone
    if bone is not None and bone.id_data == arm:
        return bone
    active = arm.data.bones.active
    if active is None:
        return None
    return arm.pose.bones.get(active.name)


def _chain_root(pb):
    root = pb
    seen = set()
    kind = pb.jelly.kind
    while root.parent is not None and root.name not in seen:
        seen.add(root.name)
        parent = root.parent
        if not parent.jelly.enabled or parent.jelly.kind != kind:
            break
        root = parent
    return root


def _chain_rows(root):
    kind = root.jelly.kind
    rows = []

    def walk(bone, depth):
        if not bone.jelly.enabled or bone.jelly.kind != kind:
            return
        rows.append((bone, depth))
        for child in bone.children:
            walk(child, depth + 1)

    walk(root, 0)
    return rows


def _chains(arm):
    seen = set()
    roots = []
    for pb in arm.pose.bones:
        if not pb.jelly.enabled:
            continue
        root = _chain_root(pb)
        if root.name in seen:
            continue
        seen.add(root.name)
        roots.append(root)
    return roots


def _seed_chain(active):
    if active is None:
        return None
    if active.jelly.enabled:
        return _chain_root(active)
    parent = active.parent
    while parent is not None:
        if parent.jelly.enabled:
            return _chain_root(parent)
        parent = parent.parent
    return None


def _draw_chain_bone(layout, member, depth):
    row = layout.row(align=True)
    if depth:
        split = row.split(factor=min(0.06 * depth, 0.4), align=True)
        split.label(text="")
        row = split.row(align=True)
    row.prop(member.jelly, "simulate", text=member.name)


def _draw_chains(layout, arm, active):
    roots = _chains(arm)
    if not roots:
        return
    grouped = [_chain_rows(root) for root in roots]
    total = sum(len(rows) for rows in grouped)
    box = layout.box()
    box.label(text="Chain")
    if total <= _CHAIN_LIST_LIMIT:
        for index, rows in enumerate(grouped):
            if index:
                box.separator()
            for member, depth in rows:
                _draw_chain_bone(box, member, depth)
        return
    seed = _seed_chain(active)
    if seed is not None:
        for member, depth in _chain_rows(seed):
            _draw_chain_bone(box, member, depth)
        return
    box.label(text="Select a jelly bone")


class JELLY_PT_panel(bpy.types.Panel):
    bl_label = "Jelly ZZZ"
    bl_idname = "JELLY_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Jelly"

    def draw(self, context):
        layout = self.layout
        arm = context_armature(context)
        if arm is None:
            layout.label(text="Select an armature or the body")
            return
        settings = arm.data.jelly
        layout.operator("jelly.make", icon="MOD_SOFT")
        col = layout.column(align=True)
        col.operator("jelly.connect", text="Connect existing rig")
        col.operator("jelly.generate", text="Build chains from scratch")
        row = layout.row(align=True)
        row.prop(settings, "live", toggle=True)
        row.prop(settings, "strength")
        layout.prop(settings, "gravity_axis")
        _draw_chains(layout, arm, _view_bone(context, arm))

        layout.separator()
        layout.label(text="If the bones are already there")
        layout.prop(settings, "assign_kind")
        row = layout.row(align=True)
        row.operator("jelly.assign", text="Assign")
        row.operator("jelly.auto_names", text="By name")
        layout.operator("jelly.split", text="Split selection into a chain")
        layout.operator("jelly.clear", text="Clear from selection")

        bone = context.active_pose_bone
        if bone is not None and bone.id_data == arm and bone.jelly.enabled:
            box = layout.box()
            box.label(text=bone.name)
            jelly = bone.jelly
            box.prop(jelly, "hz")
            box.prop(jelly, "zeta")
            box.prop(jelly, "droop_ratio")
            box.prop(jelly, "stretch")
            box.prop(jelly, "max_angle")
            box.prop(jelly, "collide")

        layout.separator()
        layout.label(text="From scratch, if the part is still on the spine")
        layout.prop_search(settings, "breast_anchor", arm.data, "bones", text="Breast anchor")
        layout.prop_search(settings, "butt_anchor", arm.data, "bones", text="Butt anchor")
        layout.prop_search(settings, "belly_anchor", arm.data, "bones", text="Belly anchor")
        col = layout.column(align=True)
        for region, label in (
            ("breast", "Breast from scratch"),
            ("butt", "Butt from scratch"),
            ("belly", "Belly from scratch"),
            ("thigh", "Thighs from scratch"),
        ):
            col.operator("jelly.extract", text=label).region = region
        layout.operator("jelly.colliders")

        layout.separator()
        layout.label(text="Render")
        row = layout.row(align=True)
        row.operator("jelly.bake", text="Bake")
        row.operator("jelly.clear_bake", text="Clear keys")
        layout.operator("jelly.reset", text="Reset simulation")
        layout.label(text="Live physics is for preview.")
        layout.label(text="Bake keys before rendering.")


CLASSES = (JELLY_PT_panel,)
