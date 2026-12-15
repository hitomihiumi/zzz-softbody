# SPDX-License-Identifier: GPL-2.0-or-later
"""Spring presets.

hz is the natural frequency. zeta is the damping ratio:
about 0.2 rings twice and settles (ZZZ), 1.0 is dead plastic.
Length-like values are fractions of the bone length, so a model in
centimeters and a model in meters get the same motion.
"""

PRESETS = {
    "breast": {
        "label": "Breast",
        "hz": 1.75,
        "zeta": 0.20,
        "droop_ratio": 0.16,
        "stretch": 0.20,
        "max_angle": 44.0,
        "radius_ratio": 0.46,
        "collide": True,
        "levels": {
            0: {"hz": 1.28, "zeta": 1.20, "droop_ratio": 0.40, "stretch": 0.35, "max_angle": 0.58},
            1: {"hz": 1.00, "zeta": 1.00, "droop_ratio": 1.00, "stretch": 1.00, "max_angle": 1.00},
            2: {"hz": 0.78, "zeta": 0.88, "droop_ratio": 1.30, "stretch": 1.40, "max_angle": 1.18},
        },
    },
    "butt": {
        "label": "Butt",
        "hz": 1.25,
        "zeta": 0.30,
        "droop_ratio": 0.10,
        "stretch": 0.14,
        "max_angle": 28.0,
        "radius_ratio": 0.50,
        "collide": True,
        "levels": {
            0: {"hz": 1.30, "zeta": 1.15, "droop_ratio": 0.45, "stretch": 0.40, "max_angle": 0.60},
            1: {"hz": 1.00, "zeta": 1.00, "droop_ratio": 1.00, "stretch": 1.00, "max_angle": 1.00},
            2: {"hz": 0.82, "zeta": 0.90, "droop_ratio": 1.20, "stretch": 1.30, "max_angle": 1.15},
        },
    },
    "belly": {
        "label": "Belly",
        "hz": 1.45,
        "zeta": 0.34,
        "droop_ratio": 0.12,
        "stretch": 0.12,
        "max_angle": 20.0,
        "radius_ratio": 0.55,
        "collide": True,
        "levels": {
            0: {"hz": 1.20, "zeta": 1.10, "droop_ratio": 0.50, "stretch": 0.50, "max_angle": 0.70},
            1: {"hz": 0.90, "zeta": 0.95, "droop_ratio": 1.10, "stretch": 1.10, "max_angle": 1.05},
            2: {"hz": 0.85, "zeta": 0.95, "droop_ratio": 1.10, "stretch": 1.10, "max_angle": 1.05},
        },
    },
    "thigh": {
        "label": "Thighs",
        "hz": 1.55,
        "zeta": 0.38,
        "droop_ratio": 0.05,
        "stretch": 0.08,
        "max_angle": 16.0,
        "radius_ratio": 0.42,
        "collide": True,
        "levels": {
            0: {"hz": 1.10, "zeta": 1.05, "droop_ratio": 0.70, "stretch": 0.70, "max_angle": 0.85},
            1: {"hz": 0.95, "zeta": 1.00, "droop_ratio": 1.00, "stretch": 1.00, "max_angle": 1.00},
            2: {"hz": 0.90, "zeta": 1.00, "droop_ratio": 1.00, "stretch": 1.00, "max_angle": 1.00},
        },
    },
    "hair": {
        "label": "Hair",
        "hz": 1.15,
        "zeta": 0.16,
        "droop_ratio": 0.34,
        "stretch": 0.02,
        "max_angle": 68.0,
        "radius_ratio": 0.18,
        "collide": True,
        "levels": {
            0: {"hz": 1.45, "zeta": 1.25, "droop_ratio": 0.35, "stretch": 1.00, "max_angle": 0.45},
            1: {"hz": 1.05, "zeta": 1.00, "droop_ratio": 0.85, "stretch": 1.00, "max_angle": 0.85},
            2: {"hz": 0.75, "zeta": 0.85, "droop_ratio": 1.25, "stretch": 1.00, "max_angle": 1.15},
        },
    },
    "skirt": {
        "label": "Skirt",
        "hz": 1.40,
        "zeta": 0.22,
        "droop_ratio": 0.22,
        "stretch": 0.03,
        "max_angle": 52.0,
        "radius_ratio": 0.22,
        "collide": True,
        "levels": {
            0: {"hz": 1.35, "zeta": 1.20, "droop_ratio": 0.40, "stretch": 1.00, "max_angle": 0.50},
            1: {"hz": 1.00, "zeta": 1.00, "droop_ratio": 1.00, "stretch": 1.00, "max_angle": 1.00},
            2: {"hz": 0.80, "zeta": 0.88, "droop_ratio": 1.20, "stretch": 1.00, "max_angle": 1.15},
        },
    },
}

KIND_ITEMS = [
    ("breast", "Breast", "Heavy jelly with two bounces, like a breast in ZZZ"),
    ("butt", "Butt", "Slower than the breast, smaller swing"),
    ("belly", "Belly", "A short sag that stays attached to the torso"),
    ("thigh", "Thighs", "Soft tissue only, the leg stays a leg"),
    ("hair", "Hair", "Lighter, and it swings longer"),
    ("skirt", "Skirt", "Cloth: wider angle, almost no squash"),
]

LEVEL_MUL_KEYS = ("hz", "zeta", "droop_ratio", "stretch", "max_angle")


def resolve(kind, level):
    src = PRESETS[kind]
    level = 0 if level < 0 else 2 if level > 2 else level
    mul = src["levels"][level]
    out = {
        "hz": src["hz"] * mul["hz"],
        "zeta": src["zeta"] * mul["zeta"],
        "droop_ratio": src["droop_ratio"] * mul["droop_ratio"],
        "stretch": src["stretch"] * mul["stretch"],
        "max_angle": src["max_angle"] * mul["max_angle"],
        "radius_ratio": src["radius_ratio"],
        "collide": src["collide"],
        "kind": kind,
        "level": level,
    }
    out["hz"] = min(8.0, max(0.25, out["hz"]))
    out["zeta"] = min(1.6, max(0.04, out["zeta"]))
    out["max_angle"] = min(89.0, max(0.0, out["max_angle"]))
    out["droop_ratio"] = min(1.2, max(0.0, out["droop_ratio"]))
    out["stretch"] = min(1.0, max(0.0, out["stretch"]))
    return out
