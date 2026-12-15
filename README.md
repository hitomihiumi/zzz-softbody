# Jelly ZZZ

Springs on bones, so the body stops traveling as one rigid piece with the spine. In Zenless Zone Zero the soft parts are not a jelly simulation of the whole mesh: they are a short bone chain, the tip softer than the root, lagging behind the torso, bouncing about twice, and squashing a little with speed. This add-on does the same thing in an open file.

The gray mannequin below is bound to the nearest torso bone. The pink one was run through **Make jelly like ZZZ**. On the landing frame the torso is already down: the gray breast came with it, the pink one is still up and will swing back.

![Rest, the pink one already droops](docs/preview/frame_08.png)

![Landing: the pink breast lagged behind the torso](docs/preview/frame_18.png)

## Install into your Blender

The model file is not part of this project. Install the add-on into the Blender where the model is already open.

1. Take `jelly_zzz.zip` from the project root. If the zip is missing, build it from the folder:

   ```bash
   zip -r jelly_zzz.zip jelly_zzz -x '*__pycache__*'
   ```

2. Edit → Preferences → Add-ons → Install from Disk → `jelly_zzz.zip`.
3. Enable **Jelly ZZZ**. On Blender 4.2+ it can install as an extension; the checkbox is the same.
4. Select the armature or the body. Press `N`, tab **Jelly**.
5. **Make jelly like ZZZ**.
6. Press Space. Breasts, butt, belly, and thighs should lag behind the torso. Hair and skirt bones with those names move too, if the model already has them.

The button does three things:

- finds existing bones by name (`Breast`, `Chest_L`, `胸`, `Skirt`, `Hair`, `грудь`, `юбка`, and similar) and applies a preset;
- if there are no breast bones and the weight sits on the spine, builds short chains through the breasts, butt, belly, and the soft part of the thighs, and moves part of the weight onto them;
- if a breast is a single bone, cuts it into three, otherwise the volume rotates as one piece.

Two separate buttons make the choice explicit:

- **Connect existing rig** puts springs on bones that are already there (`Breast`, `Butt`). It does not create new bones. If generated chains were built earlier, it removes them and gives the weight back to this rig.
- **Build chains from scratch** always builds its own chains, even when `Breast` already exists, and takes weight from the spine and from the old bones. One part at a time is **Breast from scratch**, **Butt from scratch**, **Belly from scratch**, **Thighs from scratch**.

The rest pose for a build from the torso should stand upright, facing forward, Z up. If the model lies down in rest, the build will miss: type the breast anchor (usually `Spine2` or `Chest`) and press **Breast from scratch**. Existing bones can be assigned without that: select them, pick a preset, **Assign**.

## If it is still plastic

Plastic means the weight is on `Spine` / `Chest`, not the wrong stiffness. Open Weight Paint on the last bone of the chain (`JellyBreast.L.j2`, or the tip of your own `Breast`). The tip should be red there, and the spine should not.

- The sidebar has bones, but the mesh does not move. The weight is not on them. **Breast from scratch**.
- One bone, and the breast rotates as a cone. **Split selection into a chain**.
- It moves, but weakly. **Strength** 1.3–1.6. Zero on that slider is plastic again. One is the preset.
- It wobbles for too long. On the tip, raise **Damping** toward 0.35. Near 1 the bounce is gone.
- It catches the torso too fast. Lower **Stiffness**. A breast preset is about 1.4–1.7 Hz, and the tip is below the root.
- It flies off to the side. Raise damping or lower **Swing**.

**Colliders from the body** puts spheres on the spine, arms, and thighs so the chain does not fall into the body.

Thighs are not replaced outright: an extra bone takes only the soft part, and the leg stays a leg.

## Render

Live physics integrates while frames advance in order. For a final, set the range on the timeline and press **Bake**. Keys are written on the rotation and scale of the jelly bones, live physics turns off, and a frame renders like a normal animation, motion blur included. **Clear keys** brings the live evaluation back.

While previewing, do not leave both the bake and live physics on: live overwrites the keys every frame.

## Presets

| | What it does |
|---|---|
| Breast | Heavy, two bounces, a visible droop |
| Butt | Slower, and a smaller angle |
| Belly | A short travel, so the belly does not tear off the torso |
| Thighs | A small angle, weight only from the soft side of the leg |
| Hair | Lighter, and it swings longer |
| Skirt | A wider angle, almost no squash |

The root of a chain is stiffer than the tip. The wave travels through the volume instead of spinning it on one axis.

Check a preset without a model:

```bash
blender --background --python tests/tune_jelly.py
```

It checks that a spring at 2 Hz and damping 0.2 really has a period of 0.5 s and a second bounce near 28% of the first, and that the button on a rigid mannequin builds chains that lag, bounce, and settle.
