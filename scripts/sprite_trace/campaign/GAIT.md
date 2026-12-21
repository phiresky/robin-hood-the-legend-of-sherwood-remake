# Mounted fitting

Run the fitter with NumPy, SciPy and Pillow. Use the red Knight03 bank
because the solver estimates torso orientation from the red caparison.
The other two ranks share the motion.

```sh
python scripts/sprite_trace/campaign/gaitfit.py \
    datadirs/fullgame_gog_hackable/Data/Characters/Knight03.rhs.d \
    output/cast/mount/fit/knight.json
python -m unittest discover -s scripts/sprite_trace/campaign -p test_gaitfit.py
```

The JSON maps native action names to ordered lists of poses, one per
source frame. The red bank contains 624 poses in 87 actions. Apply the
bank's frame delays separately. View 4 looks across the right side of
the horse with forward pointing to screen right.

- `hooves` gives sole targets in left fore, right fore, left hind, right
  hind order. Coordinates use +X left, +Y up, +Z forward. The ground is
  at Y=0, below the saddle. Each unit represents 48 native pixels at
  the withers before foreshortening. Scale to the target rig and limit
  extension to reachable distances.
- `yaw` and `pitch` are radians. Apply pitch about negative X, then yaw
  about positive Y. Targets already incorporate limb lift in the sagittal
  plane. Rotate them by yaw only when solving in world space.
- `lift` is a vertical displacement relative to idle. The approximate
  `seat` anchor uses that displacement at the height of the withers.
  Its exact position depends on the mesh's saddle.

The solver measures the projected variance and elevation of the red
caparison across 16 views at a 33-degree camera pitch. It scores hoof
locations by dark limb agreement and lower silhouette edges, using
side-view landmarks as priors to disambiguate crossing legs. Least
squares fits the stance portions of the principal gaits. The 22-frame
walk contains one stride, and the 32-frame run contains two strides
with a flight phase. Validate the planted feet against the rig after
retargeting.

The inferred hoof centers use fixed lateral slices. Rearing and
occluded limbs need estimates, and the caparison also moves with the
horse's neck. The fit supplies motion targets, leaving joint bends,
rider articulation, tack and weapon motion to the rig.

## Export the fitted pair

Run the fitter above first. From the cast working directory, put the textured,
unrigged horse in `mount/horse/mesh.glb` and the aligned, rigged rider in
`mount/rider/rig.glb`. The fitted export uses the Tripo H3.5 horse and
rider generated separately from the Knight03 study, with a Meshy humanoid
rig for the rider. Keep the horse in its generated coordinates, Y up, nose
towards −Z. The rider faces +Z after alignment.

```sh
python "$tools/export_cast.py" Knight01 Knight02 Knight03 --output models
```

The exporter switches to the fitted rig when it finds the horse mesh. Missing
rider or fit data then stops the export. Check the three grades in profile
and from behind. Each file should contain 87 actions. The run has two strides
per 32 frames. Inspect the hooves at contact, the seat through both suspension
phases, and the weapon hand during strikes and falls.

The horse scale, anatomical landmarks and skin weight regions in
`warhorse.py` are specific to this mesh. Adjust them if replacing it.
`mounted.py` joins both textures into one atlas, adds reins and a flail,
and stores both skeletons in one skin. Occluded hoof positions are estimates.
Cloth, reins, the flail and the tail follow joint motion and can intersect
other geometry during extreme poses.
