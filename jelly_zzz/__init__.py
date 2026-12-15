# SPDX-License-Identifier: GPL-2.0-or-later
"""Jelly springs in the style of Zenless Zone Zero.

The plastic look is a volume welded to Spine. ZZZ hangs that volume on a
short bone chain with a soft, under-damped spring: it lags, overshoots
twice, and squashes a little. This add-on does that on an open armature.
"""
bl_info = {
    "name": "Jelly ZZZ",
    "author": "Hitomi",
    "version": (1, 0, 0),
    "blender": (3, 6, 0),
    "location": "View3D > Sidebar > Jelly",
    "description": "Spring bones: jelly like Zenless Zone Zero, instead of a rigid body",
    "category": "Animation",
}

import bpy
from bpy.props import PointerProperty

from . import operators, physics, properties, ui

_CLASSES = (
    properties.JellyArmatureSettings,
    properties.JellyBoneSettings,
    *operators.CLASSES,
    *ui.CLASSES,
)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Armature.jelly = PointerProperty(type=properties.JellyArmatureSettings)
    bpy.types.PoseBone.jelly = PointerProperty(type=properties.JellyBoneSettings)
    if physics.on_frame_change not in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.append(physics.on_frame_change)


def unregister():
    if physics.on_frame_change in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.remove(physics.on_frame_change)
    del bpy.types.PoseBone.jelly
    del bpy.types.Armature.jelly
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
