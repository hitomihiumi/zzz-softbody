# SPDX-License-Identifier: GPL-2.0-or-later
import bpy

from .assign import apply_preset, assign_by_names, chain_level
from .flesh import auto_colliders, connect_existing, extract_region, split_bone
from . import physics


def context_armature(context):
    obj = context.object
    if obj is None:
        return None
    if obj.type == "ARMATURE":
        return obj
    if obj.type == "MESH":
        for mod in obj.modifiers:
            if mod.type == "ARMATURE" and mod.object is not None:
                return mod.object
    return None


def make_jelly(arm):
    named = assign_by_names(arm)
    have = {}
    for pb in arm.pose.bones:
        if pb.jelly.enabled:
            have[pb.jelly.kind] = have.get(pb.jelly.kind, 0) + 1
    messages = [f"By name: {len(named)}"]
    frame = None
    claimed = {}
    for region in ("breast", "butt", "belly", "thigh"):
        if have.get(region, 0) > 0:
            messages.append(f"{region}: bones already exist, skipped the build")
            continue
        result = extract_region(arm, region, frame=frame, claimed=claimed)
        frame = result.get("frame", frame)
        messages.append(result["message"])
    # A single breast bone pivots like a rigid cone. Cut it so the tip can lag.
    for pb in list(arm.pose.bones):
        if not pb.jelly.enabled or pb.jelly.kind != "breast" or pb.jelly.level != 0:
            continue
        if pb.name.endswith(".j1") or ".j2" in pb.name or ".j3" in pb.name:
            continue
        if any(child.bone.use_deform for child in pb.children):
            continue
        result = split_bone(arm, pb.name, pb.jelly.kind)
        messages.append(result["message"])
    count = auto_colliders(arm)
    messages.append(f"Colliders: {count}")
    arm.data.jelly.live = True
    if arm.data.jelly.strength <= 0.0:
        arm.data.jelly.strength = 1.0
    physics.reset_object(arm)
    physics.last_frame.pop(arm.name, None)
    return messages


def generate_fresh(arm):
    """Build jelly chains even when the rig already has breast and butt bones."""
    messages = []
    frame = None
    claimed = {}
    for region in ("breast", "butt", "belly", "thigh"):
        result = extract_region(arm, region, frame=frame, claimed=claimed)
        frame = result.get("frame", frame)
        messages.append(result["message"])
    count = auto_colliders(arm)
    messages.append(f"Colliders: {count}")
    arm.data.jelly.live = True
    if arm.data.jelly.strength <= 0.0:
        arm.data.jelly.strength = 1.0
    physics.reset_object(arm)
    physics.last_frame.pop(arm.name, None)
    return messages


def _action_fcurves(action):
    curves = []
    if action is None:
        return curves
    layers = getattr(action, "layers", None)
    if layers:
        for layer in layers:
            for strip in getattr(layer, "strips", []):
                bags = list(getattr(strip, "channelbags", []) or [])
                bag = getattr(strip, "channelbag", None)
                if bag is not None:
                    bags.append(bag)
                for bag in bags:
                    curves.extend(getattr(bag, "fcurves", []) or [])
    direct = getattr(action, "fcurves", None)
    if direct:
        curves.extend(direct)
    return curves


def _set_linear(arm, bones):
    action = arm.animation_data.action if arm.animation_data else None
    names = {bone.name for bone in bones}
    for curve in _action_fcurves(action):
        path = curve.data_path
        if not path.endswith(("rotation_quaternion", "scale")):
            continue
        if not any(path.startswith(f'pose.bones["{name}"]') for name in names):
            continue
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"


class JELLY_OT_make(bpy.types.Operator):
    bl_idname = "jelly.make"
    bl_label = "Make jelly like ZZZ"
    bl_description = (
        "Turn on springs for breast, hair, and skirt bones. "
        "If they are missing and the body is welded to the spine, build jelly chains and move weight onto them"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        arm = context_armature(context)
        if arm is None:
            self.report({"ERROR"}, "Select an armature or a mesh with an Armature modifier")
            return {"CANCELLED"}
        messages = make_jelly(arm)
        self.report({"INFO"}, "; ".join(messages))
        return {"FINISHED"}


class JELLY_OT_assign(bpy.types.Operator):
    bl_idname = "jelly.assign"
    bl_label = "Assign preset"
    bl_description = "Put the selected preset on the selected bones"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        arm = context_armature(context)
        if arm is None or arm.mode != "POSE":
            self.report({"ERROR"}, "Pose mode is required")
            return {"CANCELLED"}
        kind = arm.data.jelly.assign_kind
        selected = [pb for pb in context.selected_pose_bones or [] if pb.id_data == arm]
        if not selected:
            self.report({"ERROR"}, "Select bones")
            return {"CANCELLED"}
        for pb in selected:
            pb.jelly.enabled = True
            pb.jelly.kind = kind
        for pb in selected:
            apply_preset(pb, kind, chain_level(pb))
        arm.data.jelly.live = True
        physics.reset_object(arm)
        self.report({"INFO"}, f"{len(selected)} bones → {kind}")
        return {"FINISHED"}


class JELLY_OT_auto_names(bpy.types.Operator):
    bl_idname = "jelly.auto_names"
    bl_label = "Find by name"
    bl_description = "Breast, hair, skirt, and similar names, including Japanese and Russian"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        arm = context_armature(context)
        if arm is None:
            self.report({"ERROR"}, "No armature")
            return {"CANCELLED"}
        matched = assign_by_names(arm)
        arm.data.jelly.live = True
        physics.reset_object(arm)
        self.report({"INFO"}, f"Found {len(matched)}")
        return {"FINISHED"}


class JELLY_OT_clear(bpy.types.Operator):
    bl_idname = "jelly.clear"
    bl_label = "Clear jelly"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        arm = context_armature(context)
        if arm is None:
            return {"CANCELLED"}
        selected = list(context.selected_pose_bones or [])
        bones = selected or list(arm.pose.bones)
        count = 0
        for pb in bones:
            if pb.id_data != arm or not pb.jelly.enabled:
                continue
            pb.jelly.enabled = False
            pb.scale = (1.0, 1.0, 1.0)
            count += 1
        physics.reset_object(arm)
        self.report({"INFO"}, f"Cleared {count}")
        return {"FINISHED"}


class JELLY_OT_split(bpy.types.Operator):
    bl_idname = "jelly.split"
    bl_label = "Split bone into a chain"
    bl_description = "One bone spins the volume as a rigid piece. Three short ones make a wave, so it reads as jelly instead of plastic"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        arm = context_armature(context)
        if arm is None or context.active_pose_bone is None:
            self.report({"ERROR"}, "Select a bone in pose mode")
            return {"CANCELLED"}
        result = split_bone(arm, context.active_pose_bone.name, arm.data.jelly.assign_kind)
        physics.reset_object(arm)
        level = "INFO" if result["ok"] else "WARNING"
        self.report({level}, result["message"])
        return {"FINISHED"} if result["ok"] else {"CANCELLED"}


class JELLY_OT_connect(bpy.types.Operator):
    bl_idname = "jelly.connect"
    bl_label = "Connect existing rig"
    bl_description = (
        "Springs on bones that are already there: Breast, Butt, and similar. "
        "Does not create new bones. Removes generated chains for that part and gives the weight back to the rig"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        arm = context_armature(context)
        if arm is None:
            self.report({"ERROR"}, "Select an armature or a mesh with an Armature modifier")
            return {"CANCELLED"}
        result = connect_existing(arm)
        if result["ok"]:
            arm.data.jelly.live = True
            if arm.data.jelly.strength <= 0.0:
                arm.data.jelly.strength = 1.0
            physics.reset_object(arm)
            physics.last_frame.pop(arm.name, None)
        level = "INFO" if result["ok"] else "WARNING"
        self.report({level}, result["message"])
        return {"FINISHED"} if result["ok"] else {"CANCELLED"}


class JELLY_OT_generate(bpy.types.Operator):
    bl_idname = "jelly.generate"
    bl_label = "Build chains from scratch"
    bl_description = (
        "Build short chains through the breasts, butt, belly, and thighs and move weight onto them. "
        "Use this when the soft tissue sits on the spine and there are no dedicated bones"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        arm = context_armature(context)
        if arm is None:
            self.report({"ERROR"}, "Select an armature or a mesh with an Armature modifier")
            return {"CANCELLED"}
        messages = generate_fresh(arm)
        self.report({"INFO"}, "; ".join(messages))
        return {"FINISHED"}


class JELLY_OT_extract(bpy.types.Operator):
    bl_idname = "jelly.extract"
    bl_label = "Build from the body"
    bl_options = {"REGISTER", "UNDO"}

    region: bpy.props.EnumProperty(
        name="Part",
        items=(
            ("breast", "Breast", ""),
            ("butt", "Butt", ""),
            ("belly", "Belly", ""),
            ("thigh", "Thighs", ""),
        ),
        default="breast",
    )

    def execute(self, context):
        arm = context_armature(context)
        if arm is None:
            self.report({"ERROR"}, "No armature")
            return {"CANCELLED"}
        result = extract_region(arm, self.region)
        physics.reset_object(arm)
        level = "INFO" if result["ok"] else "WARNING"
        self.report({level}, result["message"])
        return {"FINISHED"} if result["ok"] else {"CANCELLED"}


class JELLY_OT_colliders(bpy.types.Operator):
    bl_idname = "jelly.colliders"
    bl_label = "Colliders from the body"
    bl_description = "Spheres on the spine, arms, and thighs so the jelly does not fall into the body"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        arm = context_armature(context)
        if arm is None:
            return {"CANCELLED"}
        count = auto_colliders(arm)
        self.report({"INFO"}, f"Colliders: {count}")
        return {"FINISHED"}


class JELLY_OT_reset(bpy.types.Operator):
    bl_idname = "jelly.reset"
    bl_label = "Reset simulation"
    bl_options = {"REGISTER"}

    def execute(self, context):
        arm = context_armature(context)
        if arm is not None:
            physics.reset_object(arm)
            physics.last_frame.pop(arm.name, None)
        else:
            physics.reset_all()
            physics.last_frame.clear()
        return {"FINISHED"}


class JELLY_OT_bake(bpy.types.Operator):
    bl_idname = "jelly.bake"
    bl_label = "Bake to keys"
    bl_description = "Record the springs across the frame range and turn live physics off, so the render does not stutter"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        arm = context_armature(context)
        if arm is None:
            self.report({"ERROR"}, "No armature")
            return {"CANCELLED"}
        scene = context.scene
        names = [pb.name for pb in arm.pose.bones if pb.jelly.enabled and pb.jelly.simulate]
        if not names:
            self.report({"ERROR"}, "No jelly bones. Run Make Jelly first")
            return {"CANCELLED"}
        if arm.animation_data is None:
            arm.animation_data_create()
        if arm.animation_data.action is None:
            arm.animation_data.action = bpy.data.actions.new(arm.name + "Jelly")
        for name in names:
            arm.pose.bones[name].rotation_mode = "QUATERNION"
        physics.baking = True
        try:
            physics.reset_object(arm)
            start = scene.frame_start
            end = scene.frame_end

            def pose_at(frame, settle):
                scene.frame_set(frame)
                physics.step_object(arm, scene, settle_steps=32 if settle else 0)
                physics.separate_breasts(arm)
                physics._reapply_positions(arm)
                for name in names:
                    pb = arm.pose.bones[name]
                    pb.keyframe_insert(data_path="rotation_quaternion", frame=frame)
                    pb.keyframe_insert(data_path="scale", frame=frame)

            pose_at(start, True)
            for frame in range(start + 1, end + 1):
                pose_at(frame, False)
            _set_linear(arm, [arm.pose.bones[name] for name in names])
        finally:
            physics.baking = False
        arm.data.jelly.live = False
        self.report({"INFO"}, f"Baked {len(names)} bones, frames {scene.frame_start}–{scene.frame_end}")
        return {"FINISHED"}


class JELLY_OT_clear_bake(bpy.types.Operator):
    bl_idname = "jelly.clear_bake"
    bl_label = "Clear bake"
    bl_description = "Remove rotation and scale keys from jelly bones and turn live physics back on"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        arm = context_armature(context)
        if arm is None:
            return {"CANCELLED"}
        count = 0
        for pb in arm.pose.bones:
            if not pb.jelly.enabled:
                continue
            for path in ("rotation_quaternion", "scale"):
                try:
                    pb.keyframe_delete(data_path=path)
                except RuntimeError:
                    pass
            pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
            pb.scale = (1.0, 1.0, 1.0)
            count += 1
        physics.reset_object(arm)
        arm.data.jelly.live = True
        self.report({"INFO"}, f"Keys cleared from {count}")
        return {"FINISHED"}


CLASSES = (
    JELLY_OT_make,
    JELLY_OT_connect,
    JELLY_OT_generate,
    JELLY_OT_assign,
    JELLY_OT_auto_names,
    JELLY_OT_clear,
    JELLY_OT_split,
    JELLY_OT_extract,
    JELLY_OT_colliders,
    JELLY_OT_reset,
    JELLY_OT_bake,
    JELLY_OT_clear_bake,
)
