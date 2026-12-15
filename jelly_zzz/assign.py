# SPDX-License-Identifier: GPL-2.0-or-later
"""Name matching and writing a preset onto a pose bone."""
import re

from .presets import resolve

# Tokens that are controllers, not deform flesh. "ik" as a whole token.
_SKIP_TOKENS = {"ik", "fk", "ctrl", "mch", "helper", "target", "pole", "twist"}

_RULES = (
    ("breast", re.compile(r"breast|bust|boob|oppai|mune|грудь|сись|乳|胸", re.IGNORECASE)),
    ("butt", re.compile(r"butt|glute|asscheek|ягоди|попа|尻|臀", re.IGNORECASE)),
    ("belly", re.compile(r"belly|abdomen|stomach|живот", re.IGNORECASE)),
    ("hair", re.compile(r"hair|bang|ahoge|twintail|ponytail|pigtail|sidelock|волос|ч[её]лк|髪|髮|发", re.IGNORECASE)),
    ("skirt", re.compile(r"skirt|юбк|裙", re.IGNORECASE)),
    # The thigh bone itself stays a leg. Only an extra soft-tissue bone is jelly.
    ("thigh", re.compile(r"thighsoft|thigh_phys|legsoft|мякот|jellythigh", re.IGNORECASE)),
)


def tokens(name):
    spaced = re.sub(r"([a-zа-яё])([A-ZА-Я])", r"\1 \2", name)
    parts = re.split(r"[^0-9A-Za-zа-яёА-ЯЁ]+", spaced.lower())
    return [part for part in parts if part]


def classify(name):
    if not name:
        return None
    parts = set(tokens(name))
    if parts & _SKIP_TOKENS:
        return None
    # Chest_L / L_Chest is a breast. Bare "Chest" or "UpperChest" is the ribcage.
    if re.search(
        r"(?:^|[_\s.\-+])(?:chest|bust)[_\s.\-]*(?:l|r|left|right)\d*$",
        name,
        re.IGNORECASE,
    ) or re.search(
        r"(?:^|[_\s.\-+])(?:l|r|left|right)[_\s.\-]*(?:chest|bust)\d*$",
        name,
        re.IGNORECASE,
    ):
        return "breast"
    flat = "".join(tokens(name))
    if "breast" not in flat and "bust" not in flat and flat.endswith("chest"):
        return None
    for kind, pattern in _RULES:
        if pattern.search(name):
            return kind
    return None


def chain_level(pb):
    level = 0
    parent = pb.parent
    kind = pb.jelly.kind
    while parent is not None and level < 2:
        if parent.jelly.enabled and parent.jelly.kind == kind:
            level += 1
            parent = parent.parent
        else:
            break
    return level


def apply_preset(pb, kind, level):
    values = resolve(kind, level)
    jelly = pb.jelly
    jelly.enabled = True
    jelly.kind = kind
    jelly.level = int(level)
    jelly.hz = values["hz"]
    jelly.zeta = values["zeta"]
    jelly.droop_ratio = values["droop_ratio"]
    jelly.stretch = values["stretch"]
    jelly.max_angle = values["max_angle"]
    jelly.radius_ratio = values["radius_ratio"]
    jelly.collide = values["collide"]
    pb.rotation_mode = "QUATERNION"


def assign_by_names(arm):
    """Turn named secondary bones (breast, hair, skirt, …) into springs."""
    matched = []
    for pb in arm.pose.bones:
        if not pb.bone.use_deform:
            continue
        kind = classify(pb.name)
        if kind is None:
            continue
        pb.jelly.enabled = True
        pb.jelly.kind = kind
        matched.append(pb)
    for pb in matched:
        apply_preset(pb, pb.jelly.kind, chain_level(pb))
    return matched
