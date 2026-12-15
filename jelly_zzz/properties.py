# SPDX-License-Identifier: GPL-2.0-or-later
import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    StringProperty,
)

from .presets import KIND_ITEMS


def _update_live(self, context):
    from . import physics

    physics.last_frame.clear()
    physics.reset_all()


class JellyArmatureSettings(bpy.types.PropertyGroup):
    live: BoolProperty(
        name="Live physics",
        description="Evaluate springs during playback. Bake to keys before a final render: motion blur samples frames out of order",
        default=False,
        update=_update_live,
    )
    strength: FloatProperty(
        name="Strength",
        description="0 is rigid, 1 matches ZZZ, 2 is stronger. Scales swing, droop, and squash. Frequency stays put",
        default=1.0,
        min=0.0,
        max=2.0,
        subtype="FACTOR",
    )
    gravity_axis: EnumProperty(
        name="Down",
        description="Which way weight pulls. A normal Blender scene uses −Z",
        items=(
            ("-Z", "−Z", "Blender default"),
            ("-Y", "−Y", "Model imported as Y-up"),
            ("-X", "−X", ""),
            ("OFF", "Off", "No droop, inertia only"),
        ),
        default="-Z",
    )
    assign_kind: EnumProperty(
        name="Preset",
        items=KIND_ITEMS,
        default="breast",
    )
    breast_anchor: StringProperty(name="Breast anchor", default="")
    butt_anchor: StringProperty(name="Butt anchor", default="")
    belly_anchor: StringProperty(name="Belly anchor", default="")


class JellyBoneSettings(bpy.types.PropertyGroup):
    enabled: BoolProperty(name="Jelly", default=False)
    kind: EnumProperty(name="Type", items=KIND_ITEMS, default="breast")
    level: bpy.props.IntProperty(name="Link", default=0, min=0, max=2)
    hz: FloatProperty(
        name="Stiffness",
        description="Hertz. Higher catches the body faster and reads stiffer. A ZZZ breast is about 1.5–2",
        default=1.75,
        min=0.25,
        max=8.0,
    )
    zeta: FloatProperty(
        name="Damping",
        description="Lower rings more. 0.2 gives two bounces. Near 1 there is no bounce, just putty",
        default=0.2,
        min=0.04,
        max=1.6,
    )
    droop_ratio: FloatProperty(
        name="Droop",
        description="How far the tip sags down, as a fraction of bone length",
        default=0.16,
        min=0.0,
        max=1.2,
    )
    stretch: FloatProperty(
        name="Squash",
        description="How much the volume flattens as it moves. This is the jelly, beyond a plain rotation",
        default=0.2,
        min=0.0,
        max=1.0,
    )
    max_angle: FloatProperty(
        name="Swing",
        description="Maximum angle away from the pose, in degrees",
        default=44.0,
        min=0.0,
        max=89.0,
    )
    radius_ratio: FloatProperty(
        name="Thickness",
        description="Collision radius as a fraction of bone length",
        default=0.46,
        min=0.02,
        max=2.0,
    )
    collide: BoolProperty(name="Collides", default=True)
    is_collider: BoolProperty(
        name="Collider",
        description="Sphere the jelly bounces off (torso, arms, thighs)",
        default=False,
    )
    collider_radius: FloatProperty(
        name="Collider radius",
        description="Fraction of this bone's length",
        default=0.28,
        min=0.02,
        max=1.5,
    )


def gravity_vector(axis):
    from mathutils import Vector

    return {
        "-Z": Vector((0.0, 0.0, -1.0)),
        "-Y": Vector((0.0, -1.0, 0.0)),
        "-X": Vector((-1.0, 0.0, 0.0)),
        "OFF": Vector((0.0, 0.0, 0.0)),
    }.get(axis, Vector((0.0, 0.0, -1.0)))
