# Compare all campaign poses

Run from the campaign output folder after [baking sprites](BAKE.md).
The audit needs Pillow, NumPy and the unpacked source sprite banks. The
following command assumes the working directory is `output/cast`.

```sh
tools=../../scripts/sprite_trace/campaign
python "$tools/fidelity.py" --banks sharp --output mount/audit --jobs 4 --require-all
```

Omit `--require-all` to inspect an unfinished bake. The complete GOG cast
contains 83 banks, 9,161 bank-specific actions and 906,608 directional
frame entries. Row order, directions, delays, action IDs, action events,
distances and sound IDs must agree with the source. The tool reads the
original and replacement PNGs in each bank. Pass `--viewer CastViewer`
to read the primary 16 source directions from the corresponding offline
viewer instead. This reduces file access and checks offsets against the
game manifests. The viewer must be built from the same source assets.

Open `index.html` in the output folder. Search by bank or action and sort by
mean or minimum overlap. Each card presents the worst frame of that clip
alongside its silhouette overlay. Keep the adjacent `images` directory and
`fidelity.csv` with the report. Frame and direction indices start at zero.

The audit excludes keyed green, keyed blue shadows and transparent pixels.
It aligns by game anchor and computes intersection over union of foreground
pixels. A second score aligns the two silhouette centroids to the nearest
pixel. A large improvement suggests a positioning issue. A low centered
score suggests a shape, pose, scale or equipment difference. Mean scores
weight each frame by its display duration, delay plus one tick. The minimum
is the lowest score over all poses and directions. Two empty masks score
one, and a single empty mask scores zero. The CSV counts both kinds of
empty inputs and reports drift only when both masks are nonempty.

Use this as a visual review queue. Overlap alone cannot tell whether a hand
holds a weapon correctly, identify joints occluded by a cloak, or judge
contact and motion between frames. Check the full clip in the viewer.

## Incremental use

Repeat the command to reuse results whose source and baked manifest paths
and modification times match. Pass `--force` when changing pixels in place,
switching source art or modifying the scoring code.

When a patch directory contains a replacement for a subset of banks and
keeps all unchanged rows backed by the same images, a separate report can
reuse the base scores. This mode trusts that an unchanged row identifies
identical image content. Use a fresh full audit instead if this is uncertain.

```sh
python "$tools/fidelity.py" --banks sharp --output mount/final-audit \
  --reuse fitted mount/audit --viewer CastViewer --require-all
```

The example first checks `fitted` for each replacement, then falls back to
`sharp`. When a bank is present in both locations, its patched manifest
must describe the entire bank. Refresh the base audit before using this
command if the base manifest has changed.
