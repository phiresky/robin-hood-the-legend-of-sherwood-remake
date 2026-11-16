# 3D map refinement procedure

This is the reusable workflow for refining another game map. The goal is to
produce geometry that matches the source artwork from the playable camera,
preserve the game’s reveal and occlusion behavior, and export named editor
assets that can be selected independently.

## 1. Freeze the source and inventory the map

1. Copy the original scene into a frozen worker baseline. Never edit the
   baseline in place.
2. Record the source artwork, source dimensions, camera/projection settings,
   patch/state files, object IDs, materials, UVs, and transforms.
3. Build a scene inventory containing every mesh, parent, source node, mask or
   patch association, animation/state association, and current editor name.
4. Preserve hashes for the source scene, source artwork, masks, and every
   exported asset.

The source artwork is authoritative for visible pixels. The 3D model is an
editable hypothesis for hidden depth and surfaces. Do not infer a surface from
texture alone when the source mask or a revealed state contradicts it.

When resuming parallel work, assign one writer to each asset family and one
writer to the canonical catalog. Check surviving host processes and queued jobs
as well as the visible agent list before restarting work. An absent agent does
not prove its render job has stopped. Reconcile existing artifacts and their
model/review hashes first; keep mismatched reviews private. Use new recipe names
and output directories for replacement work until ownership is settled, and
never overwrite an earlier worker merely because its owning agent is absent.

## 2. Create logical asset groups before refining geometry

An asset group is the smallest logical object a level designer should select:
usually one building, tower, wall section, stair, bridge, cottage, prop, or
interior component. A roof, wall, and foundation that belong to one building
remain one group unless separate selection is useful in the editor.

For each group:

- assign a stable machine ID and a descriptive human name;
- list all source nodes and meshes;
- preserve parent/child relationships and world transforms;
- record state-specific parts such as raised/lowered bridges or revealed
  interiors;
- ensure no mesh is silently assigned to two groups;
- split long walls at structural breaks, bends, towers, landings, or other
  natural boundaries;
- retain a canonical source ownership record even when one source mesh is
  split into multiple projection components.

Run a catalog reconciliation after every split. It must report missing parts,
duplicates, changed transforms, and source-node/component ownership.

### Part kinds

A catalog part is one of three kinds (`catalog_schema.source_for_part`):

- **Obstacle part** `{"obstacle": N, "name": …}`: native sight obstacle
  `building-NNN`, optionally split with `components`.
- **Mission part** `{"node": "mission-<slug>", "mission_profile": …}`: a
  mission-only model. It exports editor-only bounds, never a sight obstacle.
- **Authored scenery** `{"node": "foliage-<slug>" | "scenery-<slug>", "name": …}`:
  always-present visual scenery that the game has no obstacle for, such as
  painted trees, bushes or a landing stage. It has no `obstacle`,
  `source_obstacle`, `mission_profile`, `components` or `obstacle_local_game`.
  Extra review fields such as `foliage_domain_mask` are allowed. Version 2
  catalogs list it in `canonical_owners` like any other source.

Scenery meshes carry `source_node`, `asset_group`, `asset_name` and
`part_name`, and never `source_obstacle` or `mission_patch_profile`. Their pixels
are owned through authored source masks assigned to the scenery node, like any
other receiver. Workspaces, the gallery, export, staging and verification accept
scenery parts. Staging imports a new one with `"new_scenery_part": true`
(`supplemental_parts.import_scenery_part`). Export marks the part `scenery: true`
and never fabricates a footprint or obstacle for it. Its standalone asset is
anchored at the horizontal mesh bounds centre, because it has no footprint.
Placed scenery pivots about its local origin. Game baking rejects scenery parts
until the map compiler can place their geometry. When painted foliage sits over
terrain, give each scenery part an authored domain mask and scope its occlusion
(see [foliage over terrain](#foliage-over-terrain)).

## 3. Create one workspace per asset group

Each worker receives an isolated directory:

```text
round-2/assets/<asset-id>/
  model.blend                 # worker copy
  baseline.blend              # untouched group baseline
  input/
    context.png               # original source crop with background
    views.json
    views/view-0..7-solid.png
    views/view-0..7-known.png # source-visible pixels only
    views/view-0..7-textured.png
  modified/
    context.png
    views.json
    views/view-0..7-solid.png
    views/view-0..7-known.png
    views/view-0..7-textured.png
  inspection/
  validation.json
  review.md
```

The eight views are four columns by two rows with identical cameras in input
and modified output. View 0, at the top left, must always use the original
game-art camera direction and projection, including state and contact sheets.
Check this against the native source overlay; an arbitrary first orbit angle
is not sufficient. Keep this ordering in solid and textured comparisons.
Use the same framing and resolution. The context image is
the original map crop, not a synthesized texture. Back or unseen surfaces are
shown as neutral gray so the worker can distinguish source evidence from
inferred geometry.

Use a background that clearly contrasts with neutral gray model surfaces in
review renders. Gray unknown surfaces must not disappear into a matching gray
background. Keep the original source context unchanged; distinguish empty
background using the renderer's object coverage, not a color threshold.

Workers may create extra close-ups, reverse views, or alternative camera
angles when needed. These supplements must not replace the frozen eight-view
packet.

When importing neighboring objects for contact or occlusion reviews, link them
and update the dependency graph before reading their world transforms. Compare
the evaluated transforms with the separately reopened source scene; an unlinked
library object can report an identity matrix and invalidate the context review.

## 4. Use masks and patches as ownership authority

Inspect the grayscale occlusion-threshold images for every mask layer before
refining geometry or assigning mask ownership. They make foreground boundaries,
overlaps, and changes in occlusion threshold much easier to see alongside the
source artwork. Generate them with the shared tool (requires NumPy and Pillow):

```sh
python3 level-editor/refinement/masks_to_depth.py \
  --level <data>/Data/Levels/<map>.rhp.json \
  --map-image <data>/Data/Levels/Day/<map>.map.png \
  --layer 0 --output <work>/<map>.layer-0.occlusion-depth.png --mask-ids
```

Repeat for each distinct `layer` in the level's `masks` array. `--layer` selects
the actor gameplay layer whose masks are included, and defaults to zero. The
exported `<map>.rhp.d/masks/manifest.json` and mask PNGs must accompany the level
JSON. Local exports for all nine maps and 54 mask layers are available under
`level-editor/work/needs-review/map-compile/occlusion-depth-all-layers/`; regenerate if absent
or if the source changes.

The output is a 16-bit threshold PNG with a JSON report. Optional `--mask-ids`
adds a separate RGB `.mask-ids.png` preview with yellow labels, preserving the
depth data. IDs are zero-based **global indices** in the level's `masks` array
and mask manifest, not the layer-local indices used by patch references. Label
anchors are on each included mask's coverage; overlapping masks can have
overlapping labels, so use individual mask PNGs and the report for close review.

These images describe initial character occlusion before mission scripts run.
They approximate actor-anchor tests using pixel X, combine overlapping thresholds
by maximum, and leave uncovered pixels black. They are not physical 3D depth,
do not include projectile tests or later patch states, and do not establish
asset ownership by themselves. Review revealed states and individual masks too.

For every rendered pixel, determine which source layer, patch, state, and mesh
component owns it. Keep separate records for:

- covered/exterior state;
- revealed/interior state;
- character or foreground occlusion;
- removable covers and bridge leaves;
- source-visible pixels and genuinely unknown pixels.

Never treat a large union mask as proof that every pixel belongs to one object.
Use native masks, layer metadata, receiver components, and state-specific
occluders. A source pixel from a neighboring tower, roof, or foreground object
must not be projected onto the reviewed asset.

Validation must report accepted pixels, rejected pixels, foreign ownership,
duplicate ownership, outside-object preservation, source RGB preservation, and
geometry/UV/transform changes.

### Foliage over terrain

Painted trees and bushes that become separate scenery assets must leave the
terrain receivers, and their inferred geometry must not hide painted ground.
Both are mask-manifest changes (`blender/occlusion_constraints.py` schema):

- each scenery asset gets one authored domain mask, assigned to its node;
- every terrain row whose accepted mask overlaps a domain adds it to
  `exclude_mask_indices`, with `exclusions_reviewed: true` and an
  `exclusion_reason`; add only domains that actually overlap, so no exclusion
  is a no-op;
- `projection.occluder_constraints` gets one entry per scenery node:
  `reviewed`, `source_node`, `receiver_nodes` (all other receiver nodes),
  `mask_indices` (its domain), `reason` and optional `review_evidence`. Foreign
  receivers are then blocked by that foliage only inside its painted domain;
  own geometry and unlisted occluders always block. This follows the Nottingham
  hall-foreground precedent.

The workspace mask guard freezes the mask inventory, so a manifest revision
needs fresh workspaces for the affected receivers, reviewed again. Keep geometry
identical to the approved workspace and compare the known-pixel domain view by
view against the previous packet. Lincoln examples: `trees_catalog.py` (domains,
exclusions, occluder constraints), `refold_terrain_masks.py` (ground workspace)
and `terrain_foldin_geometry.py`/`terrain_foldin_finalize.py` (other terrain
assets). Source rays pass through transparent cutouts of foliage cards
(`blender/physical_opacity.py`); the tree coverage audit is alpha-aware, and
where crowns share pixels, the front plant owns them by first hit, listed for
review.

## 5. Refine geometry from source evidence

For each asset, compare the source crop against all eight solid and source-only
textured views. Correct:

- silhouette, footprint, wall thickness, roof profile, overhangs, and contacts;
- stairs, landings, arches, windows, doors, battlements, merlon count and
  zigzag phase;
- interiors revealed by patches, including floors, walls, tables, fireplaces,
  bridges, and occlusion shells;
- disconnected, nonmanifold, degenerate, duplicated, or intersecting faces.

Count repeated architectural elements directly from the source. A projected
texture that appears offset or has fewer wall up/down repeats is evidence of a
geometry/projection mismatch and requires a count/phase correction.

Keep source-supported geometry separate from artistic inference. Document every
inferred hidden surface and every unresolved limitation.

During iteration, use focused source-camera, contact, or reverse-view diagnostics
to resolve the specific defect before regenerating the full eight-view packet.
After repeated failed variants, revisit the source interpretation or geometric
assumption instead of producing more variants of the same approach. Preserve
ambiguous source detail and disclose reasonable hidden-surface inference; do not
invent unsupported geometry merely to eliminate isolated texture pixels. The
complete saved-model review remains required before approval.

Complete assets that extend beyond the source map. The image boundary is not
an object boundary: infer the missing crown, trunk, rock, wall return or other
continuation from the visible shape and permitted references instead of cutting
the model off at the map edge. Preserve observed in-map pixels and label the
added geometry and its appearance as inferred. Do not claim mirrored or reused
artwork as observed evidence. Inspect the complete object from oblique and rear
views, including the transition across the map boundary. Add wider supplemental
views when necessary without changing the frozen comparison cameras. Keep any
intentional map export crop separate from the reusable asset geometry.

### Numbered source artwork corners: why and how

Use this whenever repeated architecture, especially battlements, disagrees with
the projected texture. Counting merlons alone failed on Derby: uniform spacing
and guessed wall bends could give the correct count while leaving each notch
offset. A texture can also conceal missing faces. Explicit corner observations
make the worker's evidence inspectable and constrain phase, width and height.

1. Inspect the original, unsynthesized artwork and its native ownership masks.
   Save an unmarked bounding-box crop with enough surrounding context. Enlarge
   with nearest-neighbor for pixel inspection; do not paint or resize the source
   used for projection.
2. Pick every visible cap endpoint, vertical notch shoulder, and notch-floor
   corner in order along each wall run. Store original full-image `(x,y)` pixels
   in JSON, plus source hash, crop origin, source node, run, corner role,
   confidence and visibility. Crop/display coordinates must be converted back.
   Mark roof/chimney-obscured corners as inferred; do not score them as measured.
3. Draw numbered dots and connecting lines on a separate annotated crop. Put
   the untouched crop beside it. Identify which near/far cap edge was traced;
   mixing the two edges creates false height/thickness corrections. Typical
   manual uncertainty is 1–3 native pixels, not subpixel certainty.
4. Use the frozen original projection to solve the corresponding world-space
   corners. One pixel leaves depth ambiguous: constrain height/depth using
   wall footprints, vertical faces, continuity, adjoining geometry and revealed
   artwork. Keep the 35-degree source camera separate from Derby's selected
   48-degree sun. Correct actual visible Working meshes in world coordinates,
   not hidden baseline copies or object-local coordinates mistaken for world.
5. Rebuild or cut the complete wall, retaining its body, cap thickness, returns
   and ground contacts. Do not replace it with detached merlon boxes. Check
   zero-area faces, open edges, overlapping seams, signed volume and preservation
   of unrelated geometry. Source-fit accuracy does not imply sound topology.
6. Reopen the saved result and project its actual edges/vertices onto the source.
   Show before/after edges, numbered targets and displacement vectors. Prefer
   explicit corner-to-corner correspondence. Nearest-vertex RMS can match the
   wrong overlapping face and must be labelled diagnostic. Tiny residuals from
   fitting those same targets are construction checks, not independent proof
   that the chosen artwork pixels were correct.
7. Reapply source projection and render all eight views at the frozen cameras.
   Independently inspect silhouette, geometry and source texture; include the
   unmarked source, numbered trace and actual-mesh overlay in the review gallery.

Working examples (map-specific recipes, not generic CLIs):
`level-editor/blender/derby_keep_north_pixel_trace.py`,
`derby_keep_north_trace_report.py`, `derby_round4_keep_central_trace.py`, and
`derby_upper_gate_corner_fit.py`. Preserve their evidence format when adapting
coordinates and node IDs to another map; do not reuse Derby's coordinates.

## 6. Reapply projection after every geometry change

Projection is never considered current after a mesh edit. Re-run the reusable
projection/export script to generate the complete `modified/` packet:

1. evaluate the modified mesh;
2. render the fixed eight cameras and the context crop;
3. apply native source masks and state-specific ownership;
4. preserve known source pixels exactly;
5. leave unsupported or unknown regions neutral gray;
6. write hashes, ownership evidence, and validation reports.

Inspect every modified view. A clean solid silhouette does not prove that the
projected texture is aligned.

Near-grazing faces smear one source pixel into long streaks that then count as
protected source. Set the object property `projection_min_cosine` (default and
floor 0.05) on the affected meshes to make faces below that source-facing
cosine unknown so texture generation fills them. The source bake, review
renders, export and global reprojection honour it. It is a property-only
change: back up the old packet, prove geometry is byte-identical, regenerate the
modified packet and inspect all eight views (`blender/lincoln/turret_facing_cutoff.py`).

### Check source coverage, not just sampled colors

Exact RGB checks prove that accepted texture pixels retain their colors; they
do not prove that all visible artwork was accepted. Before marking an asset
ready, compare its complete source-visible domain against the native masks,
receiver geometry, and foreground occlusion. Inspect rejected pixels as well as
accepted pixels. Explain each substantial neutral area using the original
artwork: hidden surface, outside the image, foreign ownership, or a defect to
correct. A nonzero texture count is not a completeness check.

Reopen the saved model and inspect its actual materials in all eight views and
every applicable state. Diagnostic source sheets alone cannot establish that
the material was saved correctly. Check adjacent assets together where a mask
delegates artwork to another asset; that neighbor must actually cover it,
without a gap or overlapping coplanar surfaces. Broad proxy geometry must not
hide source-visible pixels merely because it intersects a projection ray.

Also render the actual saved materials from the original source camera beside
the matching artwork for each state. Derive the audit domain independently of
the acceptance masks: otherwise an erroneous exclusion disappears from both
the texture and its audit. When a patch removes a foreground structure, include
the newly exposed area in the revealed-state audit instead of subtracting the
covered-state silhouette. Exact preservation of a previously approved donor
proves preservation, not source completeness; regrouped assets still need this
comparison.

Browser diagnostic renderers must apply the production `TextureDisplay` policy,
including inactive appearance materials, before judging colors or opacity.
Foliage `COLOR_0` can encode source ownership rather than visible color; a plain
GLTFLoader render can incorrectly multiply that mask into the leaf texture.
Do not remove ownership attributes to repair such a diagnostic. Compare the
same pinned model with the production display policy, and retain misleading
captures with their limitation recorded. Pin the display implementation alongside
the diagnostic so its evidence identifies the material behavior actually tested.

For dense foliage, rule out the renderer's transparent-surface limit before
changing geometry to improve coverage. Render the identical saved model and
camera at increasing transparency budgets, and compare both native-view RGBA
and a representative oblique material view until they converge. Record the
budget and comparison with the evidence; do not silently change earlier
approved renders. A low budget can turn overlapping transparent leaf surfaces
into false opaque or dark pixels. Likewise, distinguish gameplay occupancy
masks from displayed alpha: animated foliage may overlay static artwork, so
one animation frame alone is not necessarily the complete visible silhouette.

Bind the coverage review to the model and modified packet hashes. Missing,
failed, or stale coverage evidence must block readiness. For terrain, review
the proposed ground domain against the artwork explicitly; the complement of
scenery masks can still contain omitted structures and props.

For an exterior-only workspace, an inaccurate generic ground plane may be
excluded from source-ray occlusion with an explicit
`source_projection_ground_exclusion` in `workspace.json`. It must contain
`version: 1`, the exact `asset_id` and `object_name`, a nonempty `rationale`,
`source_sha256`, and an absolute `evidence` path with `evidence_sha256`.
The helper accepts only one existing, visible, nonreceiver mesh whose unique
source node is `ground`. It rejects absent/shared names, changed evidence,
receiver exclusions, and layered workspaces. This changes neither the ground
model nor display geometry. Native masks, self-occlusion and all other source
occluders remain active. The full declaration is saved in ownership and camera
review records. Use this only when source artwork demonstrates a terrain-depth
mismatch, and record the terrain requirement for later integration.

## 7. Review and approval gate

Build a review gallery from the candidate manifest. It must show:

- solid and source-textured eight-view sheets;
- original context crop;
- covered and revealed sheets when applicable;
- validation and ownership evidence;
- known limitations and state assumptions;
- explicit status: refinement in progress, ready for approval, approved, or
  rejected.

Before approving terrain or any large integrated area, check oblique views of
the whole staged scene for voids that the source camera cannot see: holes to
the ground and recesses behind neighbouring assets. Render several azimuths
(for example eight views at 20–45° elevation), cluster the empty or recessed
pixels, and attribute each cluster to its surface and occluding asset. Lincoln
did this with a scratch scan (`work/needs-review/lincoln-refinement/scratch/reproject/scan_gaps.py`,
evidence in `gap-scan/`); it is not a reusable tool yet.

Hide approved items from the pending gallery, but retain their archived review
evidence while refinement is active. At completion, retain the final approval
record and apply the storage policy in section 15 to superseded evidence.
Do not infer approval from a positive comment such as “pretty good”;
record explicit approval before starting an AI texture fill.

### Review-gallery approval process

The review gallery is the primary handoff between workers and the map owner.
Each card contains the stable asset ID and name, solid and source-textured
views, original context, covered/revealed views when applicable, validation,
ownership evidence, and limitations.

Collect review-ready candidates into larger, frozen batches with one gallery
and one approval request per batch. When several maps or workers are active,
combine their ready cards instead of sending separate per-asset requests.
Geometry and texture cards may share a gallery, but each card must clearly name
its decision scope and bind its exact revision and model hashes. Preserve the
original evidence and verify copied gallery resources and links. A batch
approval applies only to the cards in that frozen batch. Continue independent
refinement and texture work while collecting candidates and awaiting review.

1. Finish geometry and the complete `modified/` packet.
2. Validate masks, hashes, transforms, outside objects, and all fixed cameras.
3. Rebuild the gallery with `--pending-only`, archiving the previous index.
4. The map owner reviews the actual images and explicitly approves, rejects, or
   requests a revision for each named asset.
5. Record the exact approval text and revision/hash, then hide approved cards
   from the pending gallery while retaining their evidence archive.
6. Only explicitly approved geometry may proceed to texture synthesis or
   publication.

Geometry approval and texture approval are separate decisions. Keep the final
raw synthesis output even when its protected/source-preserved composite is
selected. Keep failed and superseded outputs during active refinement; section
15 governs their removal after completion.

For paired texture endpoints, keep one primary `texture-review.json` marked
`ready-for-user`. Its `texture_states` list names each additional endpoint with
`id`, `name`, and `experiment`; that experiment has a complete independent
review marked `supplemental`. Both experiments must bind the same approved
geometry revision. The shared texture gallery displays both sets of images on
one card, and a texture decision archives and binds both baked models.

For unchanged revealed materials, the primary review may additionally include
`material_states`: entries with `id`, `name`, `textured`, `validation`,
`actual_sheet_sha256`, and `validation_sha256`. The state validation binds
`baked_model_sha256` and records `materials_preserved: true` only after comparing
the original materials/UVs and inspecting the actual state render. These images
and reports are displayed and included in the same texture decision.

## 8. Texture generation

Texture synthesis and its review cover the complete asset. For trees, include
the trunk, branches, roots and foliage together in the fixed-camera inputs,
solid views and final saved-model review. Do not silently exclude a component
because it already has a texture or came from an earlier approved model.
Inspect inherited textures from every review angle as well.

Whole-asset synthesis does not mean replacing known artwork: preserve verified
source pixels locally, and expose all unknown or defective hidden materials
to the fill. Identify those regions from source ownership and actual surface
visibility; stale ownership metadata or an all-opaque texture alpha channel
is not evidence that every surface is source-supported. Keep distinct physical
surfaces independently mapped so correcting a hidden face cannot change a
source-visible face through shared UVs. Any intentionally excluded material
must be explicitly justified and shown in the same whole-asset review.

After geometry approval, prepare two fixed-camera inputs for texture synthesis:

1. source-preserved textured views, with unknown areas neutral gray;
2. pure gray solid views with the desired fixed-world lighting.

Before submitting either image, inspect the actual API input sheets for clear
separation between the background and gray unknown surfaces, including thin
parts and translucent edges. Use a contrasting background and explicit object
coverage to keep every background pixel protected in the local editable mask.
Do not classify gray pixels by color alone or rely on a remotely supplied mask
to explain an ambiguous gray-on-gray image; an API intermediary may discard
that mask. Record the background/coverage check with the input hashes. Preserve
known source pixels and keep cameras, object appearance and crop metadata fixed.

Use the approved image model and high quality with no API mask when that is the
map workflow. Preserve the raw response, protected/source-preserved composite,
prompt, settings, input hashes, and API response. Never replace known source
pixels with a generated result without explicit approval.

If a generated material is wrong, retain the failed raw output and run a
separate retry directory with a more specific material prompt. This is working
history, not permanent final-asset storage; apply section 15 at completion.

### Concrete two-image Sunburst workflow

Commands below run from the repository root. The implemented driver is
`level-editor/pipeline/src/refinement/generate-textures.ts`; it reads the key
from `level-editor/.env` through `env.ts`. Never print or copy the key into reports.

Prepare a new immutable experiment directory with the approved camera manifest
`views.json`, per-view input PNGs and editable masks. The manifest must include
the camera matrices, tile/crop layout, asset objects, source blend, reviewed
packet hash and projection/ownership evidence required by the bake helper.
Use the existing reviewed packet preparation code as the schema authority;
merely placing an eight-view PNG beside an invented manifest is insufficient.
The optional `generate-textures.ts --audit-input` source-framing audit requires
an explicit per-view `object_coverage` record with `file`, `sha256`, and `channel`
(`alpha` for a transparent renderer coverage image, or `red` for a grayscale
coverage mask). Its PNG dimensions must equal the view crop. Coverage comes
from the same geometry/render sampling as the input; it must not be inferred
from black, gray, or any other displayed color. The multiview producer emits
this record for newly prepared packets. Legacy packets without coverage fail
this audit explicitly; prepare a separately reviewed coverage-bound manifest
instead of modifying approved packet bytes. Ordinary preparation/generation
remains unchanged. Known black object pixels are audited just like other
object colors, while any background color is excluded by coverage.

The driver requests the exact canvas dimensions from the approved manifest;
verify both input sheets and the local mask match it. Sunburst custom dimensions
must be multiples of 16, have neither edge above 3840, an aspect ratio between
1:3 and 3:1, and 655,360–8,294,400 total pixels. Do not resize an approved packet without
updating camera/crop metadata and reviewing its actual new input.

```bash
node level-editor/pipeline/src/refinement/generate-textures.ts <experiment-dir> --prepare
```

This assembles `input.png` and `mask.png`. The first API image is source-textured
+ shaded gray unknown surfaces. The second is the pure-gray `solid.png` rendered
with exactly the same cameras, tile order, framing and fixed-world lighting.
The local mask is still required: alpha zero means editable; nonzero protects
known artwork/background. `--no-mask` omits it from the API request, not from
local source-preservation or baking.

Record actual user approval in `approval.json`: `status: "approved"`,
`approved_by: "user"`, SHA256 `input_sha256`, and a nonempty `geometry_revision`.
Also bind the asset ID, reviewed geometry, solid-sheet hash and ownership
evidence required by `project_reviewed_texture.py`. Hashes bind evidence; they
do not create approval. A material geometry/input change needs renewed review.

```bash
node level-editor/pipeline/src/refinement/generate-textures.ts <experiment-dir> \
  --generate --prompt-variant short --no-mask \
  --lighting-reference <approved-pure-gray-solid.png>
```

The current request is multipart POST `/v1/images/edits`, model
`gpt-image-2.5-sunburst`, quality `high`, exact approved canvas size, one lossless PNG.
It sends two `image[]` fields and no API `mask`. The short prompt requests
consistent missing textures while preserving existing pixels, and explicitly
says to follow gray-surface shading and use image two for lighting, shadows
and shape, returning only the completed first sheet. Optional
`--prompt-suffix` adds asset-specific material instructions. Do not use the old
gatehouse-specific detailed prompt for unrelated assets.

Inspect `generation-short-no-mask-with-lighting/generated-raw.png` and
`generated-preserved.png`. The latter restores protected pixels locally even
if the API modified them. Keep both, `generation.json`, and `api-cache/` request,
response, input, mask and lighting files. Check dimensions, silhouette, texture
scale, all eight viewpoints and tile-to-tile consistency. Never silently rescale
generated output. The raw alternative is retained for an explicit later choice.

When explicitly authorized to route the same model through OpenRouter, append
`--provider openrouter` to the generation command. The default remains OpenAI.
This transport reads `OPENROUTER_API_KEY` from the same private environment file,
discovers and archives current image-endpoint capabilities, then sends JSON to
`https://openrouter.ai/api/v1/images` using `openai/gpt-image-2.5-sunburst`.
The input and pure-gray sheet become ordered `input_references`; quality remains
high, `size` remains the exact approved canvas, and output is requested as PNG.
It requires `--no-mask`, while local protection still uses the approved mask.
OpenRouter drops the edit-mask field; never rely on it to preserve known pixels.
If the model needs a region guide, send it as an ordinary reference image and
describe its role in the prompt. Enforce the authoritative mask locally when
compositing, and verify that known pixels and reserved state regions are unchanged.
Provider and endpoint are part of cache identity and provenance; OpenRouter
outputs use the suffix `-openrouter` so previous raw results stay intact.
Returned dimensions and PNG format are checked before composing or baking;
unsupported sizing must fail rather than resize an approved projection packet.

When an asset has very little observed texture, attach supplementary textured
examples to the generation request, in addition to the target sheet and aligned
solid lighting sheet. Do not rely on naming an example in the prompt: the image
must actually be included. Record each example's asset ID, image hash and role.
Describe these extra images as material/texture references only; they must not
replace the target geometry, camera layout, lighting or protected source pixels.
Use only references permitted by the user. For Croisement02 trees, the permitted
examples are `leicester-southeast-cottage-tree` and `leicester-moat-bank-tree`;
do not use other tree assets. Their gray unknown patches are not material cues.
Pass `--auxiliary-references <manifest.json>` with the target `input_sha256`,
`lighting_sha256`, and `references` entries containing `source: "material"`,
`file`, `sha256`, `asset_id`, and `role`. These images are appended after the
target and lighting images, included in cache identity, and archived with the
request. Existing `input`/`lighting` explanatory crops retain their exact-pixel
validation; material examples are explicitly distinguished from target evidence.

After splitting a shared canopy into individual trees, bind native texture
donors to the current individual crown partition and reviewed model hash. A
shared animation or occlusion mask alone cannot establish donor ownership:
it may admit pixels belonging to a neighboring tree. Record accepted donor
pixels against the individual partition and retain that evidence with the fill.

If a supplementary example causes the generator to copy its object layout,
reject the raw result even when local source protection passes. A protected
composite can still contain black holes where the generated object moved away
from the target. Retry in a fresh experiment with exact, observed material crops
instead of whole-object examples; record the parent image hash, crop coordinates,
crop hash and known-pixel evidence. Inspect every generated view and the actual
baked mesh before making it reviewable.

Texture fill cannot repair repeated foliage planes, opaque rectangular leaf
patches or stepped branch joins. Compare the baked model with its approved
baseline using identical cameras and lighting. If the problem is geometric,
retain the approval and fill evidence, develop a separate geometry candidate,
and obtain approval for that revision before generating its texture.

### Single planar atlas exception

A reviewed planar background can use one exact existing atlas instead of eight
redundant projected views. First check its approved ownership report: a fully
known atlas needs no generation. `prepare_planar_texture_packet.py` validates the
current recorded approval, source/texture/mask hashes, and audited opaque GLB.
It derives physical coverage from the existing UV triangles and protects holes
and outside pixels. The current implementation requires a single planar mesh,
one atlas, and the same uniform pure-gray lighting in every approved solid view.
It copies original atlas dimensions and pixels without resizing or reframing.

```bash
python3 level-editor/refinement/prepare_planar_texture_packet.py \
  <review-manifest.json> <asset-id> <new-experiment> \
  <approved-source.png> <approved-known-mask.png> <approved-protected-atlas.png>
```

The normal generation driver recognizes `projection_kind: planar-atlas` and uses
a single-image prompt with the exact aligned `solid.png` as image two. Inspect
the prepared input before calling the API. For a ground atlas, missing object
cutouts represent unseen ground; request continuation of surrounding terrain
materials rather than replacement scenery. Preserve the local protected-pixel
composite and both raw and preserved outputs.

```bash
/usr/bin/blender --background <experiment>/approved-model.blend --threads 2 \
  --python level-editor/refinement/blender/bake_planar_texture.py -- \
  <experiment> <generated-preserved.png> <new-bake-dir>
```

This replaces only the separate worker's atlas image, checks packed source pixels,
geometry, UVs and outside materials, then renders the original eight review
cameras. All eight actual material views still require inspection. It never
publishes the result or changes the approved worker.

### Bake, validate and publish (generation alone is not completion)

After reviewing the fill, bake the selected image back onto the exact approved
geometry using all eight camera transforms and visibility/ownership checks:

```bash
/usr/bin/blender --background <approved-asset.blend> --threads 2 \
  --python level-editor/refinement/blender/bake_reviewed_asset.py -- \
  <experiment-dir>/views.json <selected-generated-preserved.png> <new-bake-dir> 2
```

For optional tone reconciliation, append `<generated-raw.png>` after the final
`2` argument. Keep `generated-preserved.png` as the selected image. The raw
reference estimates local color differences on observed pixels; the correction
changes only inferred pixels and never overwrites protected source atlas texels.
Its path and SHA-256 are recorded and checked as bake evidence. Use a fresh bake
directory and inspect all eight actual views again. This correction cannot align
inconsistent generated hoop, plank, or masonry positions across viewpoints.

`project_reviewed_texture.py` reconciles the generated views with the reviewed
packet and projects onto visible eligible surfaces; it is not a single front
decal or a UV unwrap of the contact sheet. `bake_reviewed_asset.py` guards geometry,
outside materials/UVs and input evidence; it saves `worker.blend`, validation and
`actual/textured.png`. Inspect this actual eight-view mesh render, not just the
AI output. Audit seams and alternate views. Keep covered/revealed layers and
receiver ownership separate. The optional batch wrapper `bake_approved_packets.py`
takes a positional jobs JSON with `manifest`, `generated_image`, `output` and
optional `source_blend`; it does not publish anything.

When near-tie camera blending visibly averages incompatible generated details,
a fresh experiment may explicitly set `texture_view_selection` to
`best-facing-single` in its guarded `views.json`. Each unknown texel uses its
highest-facing visible editable view; ties choose projected pixel density,
then stable view index. The default remains `near-tie-blend`. Masks, source
protection and first-hit checks are unchanged. Reuse cached generation only
when approved inputs and model hashes match exactly, and inspect all eight
actual views for newly introduced seams before accepting the result.

For an exterior-only fill, declare `texture_receiver_object_names` in the bake
manifest as the exact eligible mesh names. Keep the complete reviewed object
set in the visibility scene and keep the original projection layers unchanged.
The bake restricts receiver writes to that scope and guards every other mesh's
materials and UVs, including interior meshes in the same logical asset. Never
apply a covered exterior generated sheet to revealed interior receivers merely
because they share an asset group or source node.

If an approved thin shell has inverted visible-face normals, diagnose actual
camera visibility before changing geometry. `texture_two_sided_object_names`
can explicitly permit absolute-facing view scores for those receiver meshes;
it still requires first-hit visibility and the editable mask, and changes only
unknown texture sampling. Record the affected meshes and normal/visibility
evidence. Do not enable this globally to conceal topology problems.

For mixed room/exterior meshes, `texture_receiver_face_indices` can restrict the
write to explicit polygon indices within each named receiver. Pair it with a
new `texture_material_suffix` so the bake appends a separate atlas/material/UV
layer rather than replacing the room atlas. Guard original atlas bytes, existing
UV layers and unselected face assignments, and compare actual revealed renders.
If the same polygon represents both room and exterior sides, a single UV/material
cannot independently texture those sides; a separate surface representation is
required before treating that region as filled.

If both states see the same side of a polygon, use explicit covered/revealed
material variants; opposite-facing faces alone cannot separate those pixels.
`blender/material_states.py` applies a complete reviewed polygon-to-material
mapping and validates all slots before mutation. Keep both atlases and UV layers,
export both state variants, and compare actual revealed renders byte-for-byte.
The editor/patch integration must switch these materials with visibility; a
covered-state export alone is not a completed revealed-state integration.
When cached covered and revealed generations disagree on shared surface colors
or patterns, bake each endpoint independently and retain its own reviewed worker.
Do not stack the second fill onto the first worker and then present that merged
material set against both generated sheets. Compare each state's actual eight
views against its matching preserved generation; gray coverage alone cannot
detect this cross-state contamination. The publication compiler can preserve
these separate reviewed workers as explicit texture states.

Create a publication plan using the existing `stage_reviewed_publication.py`
schema, binding baseline, catalog, scene/collection, map/source paths, imports,
review manifests and a new output directory. Do not copy Derby's node IDs into
another map's plan.

```bash
/usr/bin/blender --background --threads 2 \
  --python level-editor/refinement/blender/stage_reviewed_publication.py -- <publication-plan.json>
```

Staging also derives the lossy browser models and previews (on by default; see
[browser derivatives](#browser-derivatives-lossy-models-and-previews)).

This stages geometry/material imports and exports a map plus standalone assets.
Staging is not live integration: validate canonical membership, grouping,
transforms, materials, states and the generated library, then promote the staged
files to the editor paths with rollback evidence. Check the map and asset picker
in the running editor. Track separately: geometry approved, texture generated,
texture baked, publication staged, and live editor integration verified.

### Publication-level texture completion

Per-asset bakes project against the neighbours of their time. On the final
staged scene, Lincoln completes textures in three chained passes. Each writes a
new stage or worker, never promotes, and changes only texels that still hold the
bake's neutral "unknown" shade. Geometry, UVs, material graphs, slots and every
other texel are verified unchanged. Scripts are in `blender/lincoln/`; they are
map recipes, not shared tools.

1. **Global first-hit reprojection** (`global_reproject.py apply --stage-in
   <stage> --source <covered.png> --output <new stage>`). Every neutral texel of
   a first-hit source-visible surface receives its source RGB. Masks are
   deliberately not applied: the source view must show no gray. Faces below the
   grazing cutoff (`--grazing-cosine`, default 0.18, or a mesh's
   `projection_min_cosine`) are reset to neutral. Per-object fill masks go to
   `<stage>/global-reprojection/`. `global_reproject.py audit` counts gray
   pixels of any worker from the source camera; `verify_global_reprojection.py`
   proves only unknown texels changed.
2. **Combine reviewed generated sheets** (`texture_combine.py --worker-in
   <stage>/worker.blend --output <dir>`). Remaining neutral texels take colour
   from each asset's ready texture candidate, through its best-facing first-hit
   review camera. The asset silhouette must first match the approved solid
   sheet. `verify_texture_combine.py` checks the output;
   `stage_combined_worker.py --stage-in … --worker … --report … --output <new
   stage>` stages it with a `texture_combine` record (earlier ones move to
   `texture_combine_chain`).
3. **Unseen-texel AI fill** (`texture_unseen_fill.py`) for texels no source
   camera sees and no reviewed packet covers: revealed-state caps, back walls,
   faces changed by later geometry rounds. See below.

#### Unseen-texel AI fill

Targets live in `work/<map>-refinement/textures/unseen/targets.json`: `id`,
`assets` (displayed groups), `patches` (applied patch set; `[]` = covered),
`receivers` (objects that motivated the target) and optional `prompt_suffix`,
`context_assets` (displayed for visibility and framing, never written) and
`region` (`x`/`y` bounds limiting terrain triangles and texels). Every displayed
object of the target's own assets receives. Unknown means the neutral shade on
ownership atlases, or alpha 0 on the terrain source atlas. An object is displayed when every patch in its `reveal_show_when_applied` is
applied and none in its `reveal_hide_when_applied` is.

```bash
blender --background --threads 2 --python-exit-code 1 \
  --python level-editor/blender/lincoln/texture_unseen_fill.py -- survey --worker W --output OUT.json
#   survey-visible: only neutral texels a covered-state map viewer can see
blender ... -- prepare --worker W --target ID [--target ID ...]
python3 level-editor/blender/lincoln/texture_unseen_fill.py generate ID... [--prompt-suffix TEXT]
blender ... -- fill --worker-in W --output DIR [--target ID ...] [--include-unapproved] [--no-render]
python3 level-editor/blender/lincoln/texture_unseen_fill.py review DIR
```

`prepare` renders eight orthographic views from the worker, chosen from 48
candidates to maximize each unknown texel's best facing, in the two-image
Sunburst format. Unknown surfaces take the pure-gray shading and are editable.
`views.json` binds each displayed object's geometry/UV/slot digest. `fill`
refuses a worker whose displayed objects differ, so a target must be prepared
again after any geometry change. `fill` writes only still-unknown
texels of the receivers, from their best-facing first-hit view, inside the
silhouette and editable mask. Its `combine.json` follows the combine schema, so
`verify_texture_combine.py` checks it. `review` writes each target's
`texture-review.json` (`ready-for-user`) and a pending-only texture gallery at
`textures/unseen/gallery/`. Without `--include-unapproved`, `fill` writes only
targets approved in `textures/unseen/decisions.json`: entries with `asset_id`,
`scope: "texture"`, `decision: "approved"` and `evidence_sha256` binding
`generated_preserved_sha256` and `views_sha256`. Record decisions only from
the user's explicit texture approval in the gallery. Stage the approved fill
with `stage_combined_worker.py`.

### Frozen approvals snapshot

A staged export normally reads the live `approvals.json`. When newer approvals
must not ship yet, for example terrain re-approvals that only fit a pending
tree publication, point the plan's `approvals` at a frozen snapshot stored in
the stage (`<stage>/approvals-snapshot.json`). It uses the same `version`,
`approvals` and `history` records, plus a `snapshot` object: `purpose`, `source`
and `source_sha256` of the live file, the restored or unchanged records, and
who decided (`decided_by`). Keep the plan otherwise identical to the stage it
follows and state the reason in its `note`. Record `approvals_snapshot`
(`path`, `sha256`, `reason`) in `integration.json`. The snapshot is only for
holding back approvals the user already gave. It must not add new ones. Lincoln
example: `publication-2/stage-v7`.

### Browser derivatives (lossy models and previews)

`refinement/blender/lossy_assets.py` derives browser display copies from the
exact published GLB bytes; it never edits the originals.
`stage_reviewed_publication.py` runs it by default once the staged catalog's
model bytes are final (`--lossy`). Its `--no-lossy` flag or plan `"lossy": false`
skips both derivatives. For the standalone `refresh` command, pair `--no-lossy`
with `--no-previews`. Previews cannot be generated without lossy derivation.
For each asset, it writes `<dir>/lossy.glb` with
`lossy.glb.receipt.json`, then `<dir>/preview.glb` with its receipt, and
regenerates the asset index. Models refused by the static check keep no lossy
model or preview and are reported.

- **Atlas.** Smart UV islands are packed with `--pack-shape AABB` by default.
  `CONCAVE` is about 2% tighter but takes 30–100 s per pack. The atlas is sized
  so `--density-coverage` (95%) of surface area meets the weakest-axis `--density` (1
  texel per map pixel), never above what the published texture holds.
  Nearest-filtered ("source pixel sampling") materials are baked at
  `--nearest-density` (2) so their pixel blocks stay sharp. Per-material
  samplers are kept.
- **Keep-layout mode.** Preserve published UVs when physical opacity makes
  repacking fragile, an image is already at least `--reencode-utilization` (0.9)
  full, or faces reuse texels more than `--reuse-ratio` (1.25) times.
  `--keep-layout` explicitly selects this path for a crop/resize-only delivery
  update without a new bake. Each retained
  image still gets a density-based size from all its material users; normalized
  UVs do not change. Physical-alpha textures use nearest alpha resizing and
  retain their original size if reconstructed opacity or any material cutoff
  changes by more than 0.5% relative to occupied texels. The report records the
  proposed size, actual size and alpha checks. Alpha is encoded losslessly.
  Physical-opacity models also retain float position and UV precision; rounding
  can change nearest cutouts even when triangle area stays stable.
  These numerical checks supplement saved-model silhouette review; they do not
  establish visual approval. Opaque ownership alpha is discarded before resizing.
- **Independent material channels.** Base, emission and data textures retain their
  material factors and original UV accessors. Unused borders can be cropped per
  image using composed `KHR_texture_transform` offsets/scales, with all image
  uses included in the bounds. Unsupported transforms or repeating coordinates
  keep the full image and are reported. This path does not density-resize data
  maps. Runtime memory estimates count images referenced by scene materials,
  separately from unused declared resources.
- **Validation renders** are opt-in with `--validate`. They render the published
  and lossy GLBs from eight oblique views and report colour differences, as
  evidence only. The structural check (same meshes, primitives and triangles)
  always runs.
- **Previews** are built only from a successfully derived lossy model
  internally by `pipeline/src/preview-model.ts` (no standalone CLI): simplified, meshopt-compressed geometry
  and AVIF textures. The baseline texture edge follows the source texel count:
  `ceil(sqrt(texels)/8)` rounded up to a multiple of 16 and clamped to 32–512,
  about one texel per 8 map pixels. Opaque ownership atlases retain a 256-pixel
  minimum edge. Color textures also retain an estimated 128×128 sampled texels
  based on summed triangle UV area and texture transforms, bounded by a 512-pixel
  edge and the original resolution. Overlapping UV triangles make this an estimate,
  not an exact occupied-area union. Shared base/emissive sampling counts once;
  data textures do not receive the color-detail budget. Sparse opaque color
  atlases may first relocate disconnected UV charts using exact RGBA rectangle
  copies and matching UV translations. This preserves RGB under ownership alpha;
  physical-alpha materials, animated/skinned models, data textures and unsupported
  texture transforms keep their layouts. Unused atlas borders may also be
  cropped without changing UVs. Color resizing uses linear-light filtering
  and AVIF 4:4:4; ownership alpha is kept separate from physical transparency.
  For masked textures, resizing is checked at each material's alpha cutoff.
  If visible image coverage changes by more than 5% relative (with a 0.2
  percentage-point tolerance), only that image retains its source resolution.
  This prevents thin leaves from averaging below the cutoff; it does not exempt
  other textures on the model from resizing. Browser review still checks the
  filtered silhouette because image coverage alone cannot prove visual parity.
  Previews show the covered state: nodes with
  `reveal_show_when_applied` extras are dropped.
- **Receipts.** The lossy receipt binds `source` (model SHA-256), `output`,
  settings, normals policy and tool versions. The preview receipt binds
  `source`, `source_model`, the settings/tool `fingerprint`, `output` and
  `texture_edge`. A stale receipt triggers a rebuild on the next refresh. All
  asset-index writers use `refinement/asset_index.py::write_asset_index`, which
  rejects stale lossy receipts and replaces the index atomically. Author
  metadata in `asset.json`; never edit `index.json`. `pnpm library:index`
  regenerates the live catalog, and `--check` validates it.
  `verify_publication_assets.py` checks the derivatives, and
  `promote_staged_publication.py` installs them with the models. The editor
  loads indexed lossy models directly and never fetches receipts.

Other commands (`blender --background --threads 2 --python-exit-code 1 --python
level-editor/refinement/blender/lossy_assets.py -- <command>`):

- `library --root level-editor/library/3d-assets --run <work dir> [--maps …]
  [--assets …] [--apply] [--force]` backfills a live library. Without `--apply`
  it is a dry-run plan. With `--apply` it writes under the library's
  `.publication.lock` and records backups in the run directory. It is resumable.
- `rollback --run <work dir>` restores that run's backups.
- `refresh --root <staged 3d-assets> --work <dir> [--no-lossy] [--no-previews]`
  is the step publication runs.
- `derive` and `export-worker` write scratch comparison outputs only.

## 9. Lighting review

Keep the shared azimuth/elevation configurable and record it in every packet.
Calibrate each map independently. The historical helper default is Derby's
setting and must not silently establish another map's sun direction. Pass an
explicit `lighting` configuration to `prepare()` for new map workspaces.
Review solid lighting before texture synthesis. If artwork shadows are used to
calibrate lighting, select exact caster-edge and receiver-shadow pixel pairs;
broad regions and arbitrary points are invalid. Annotate each pair directly on
the source image and record confidence and exclusions for foliage, ambient
occlusion, rock, smoke, and painted shading.

Compare directional-sun and finite-point-light hypotheses only after the
landmarks are visually verified. Do not change production lighting from an
unverified fit.

## 10. Animated and revealed assets

Represent stateful objects explicitly. A drawbridge may be one animated mesh
with validated hinge states or separate raised/lowered state components; choose
the representation supported by the runtime and export format. Validate both
states, their masks, occluders, collision geometry, and texture projection.

For buildings with interiors, validate covered and revealed states separately.
The revealed render must match the interior source artwork on the actual
interior receivers, not merely pass a pixel-ownership check.

### Revealed states inside per-asset models

Approved state geometry can ship inside the asset's own model instead of as
separate endpoint GLBs. Lincoln's run:

1. `blender/lincoln/revealed_state_bake.py --stage-in <stage> --output <dir>`
   rebuilds each approved state spec as state-only objects in the staged
   worker, which must match the approved state-model digests. Each gets its own
   material and image. For each single-patch state, texels that are first-hit
   visible from the source camera, inside the state's change region and inside
   the reviewed state mask receive the revealed source RGB. Faces no state source
   sees stay neutral for the unseen-texel fill. An approved object that would
   receive revealed texels is never edited. An appearance copy takes them and is
   shown for the state, and the original gets that patch in
   `reveal_hide_when_applied`. Every stage-in object and image must stay
   byte-identical.
2. State objects carry `state_recipe` and `reveal_show_when_applied` extras.
   The exporter writes them as ordinary visible geometry. The editor
   (`app/src/patch-display.ts`) shows an object only while one of its
   `reveal_show_when_applied` patches is revealed and none of its
   `reveal_hide_when_applied` patches is. `stage_reviewed_publication.py`
   hides them in its full-map reference render, and previews drop them.
3. When two states write the same object, the copy of the later patch in native
   patch order is shown when both apply, because the game composites that patch
   on top. Each overlap is reported. `revealed_state_bake_order_fix.py` re-applies
   this rule to an older bake by changing properties only.
4. Chain the bake onto the stage with `stage_combined_worker.py`, like a texture
   combine. Record a `revealed_states` entry (report, hash, semantics) in
   `integration.json`. Then export with `publish_export.py` and promote with the
   normal `promote_staged_publication.py`.

`promote_state_bundles.py` is only for the other representation: separate
lossless endpoint GLBs bundled by `bundle_publication_states.py`. Do not use it
for state objects baked into the model. Evidence: `publication-2/states-bake-v2`
→ `stage-v7`.

## 11. Export and editor integration

Export both:

- the complete refined map scene with logical group names;
- standalone named assets for every selectable group.

The export is a reusable script and must write deterministic metadata:
asset ID, display name, source nodes, projection components, masks, states,
materials, geometry hash, UV hash, and validation results.

Integrate only validated candidates into the editor library. Keep a backup of
the last verified publication. Verify:

- map loading;
- group selection selects the complete logical object;
- optional second-click part selection works;
- standalone assets appear in the creation palette;
- covered/revealed and animated states load correctly;
- geometry and textures match the reviewed packet.

Run browser/editor smoke tests and retain the publication manifest, hashes,
screenshots, and rollback path.

Before reporting completion, reconcile every review item and every catalog
source node against the applied publication chain. Record geometry approval,
texture generation (or an evidenced reason it is unnecessary), validated bake,
and live integration separately. A pending-only gallery with zero cards proves
only that no geometry decisions remain. It does not prove texture completion.
Check supporting meshes shown only as context in split review packets: each
still needs an explicit owner for any required texture fill. Replace obsolete
lighting holds and generation-pending labels with verified current status; do
not mark an item integrated merely because its output exists on disk.

Compare approved geometry with the exported scene as well as with the texture
worker. An old export can contain the correct object names but obsolete meshes.
Conversely, a split worker can contain only part of a source node that the live
scene has since combined. Before replacing that node, compare its full topology
and world-space surface coverage. Preserve any additional accepted faces by
using the complete current receiver or a validated scoped material transfer;
never replace a complete live mesh with a matching-name subset.

## 12. Required worker handoff

Every worker must return:

- final `model.blend` and recipe/script;
- input and modified packets;
- source/mask/state ownership evidence;
- geometry, UV, transform, and outside-object validation;
- before/after renders and any close-ups;
- explicit limitations and unresolved assumptions;
- approval state and texture-generation state.

At map completion, also hand off the final retention manifest described in
section 15. A directory named `final`, `approved`, or `experiments` alone does
not establish which files are final or disposable.

The coordinator merges only after the packet is reproducible, the review state
is clear, and the editor export validates against the named asset catalog.

## 13. Reusable scripts

### Blender MCP

Use Blender MCP as the normal interactive inspection and review path whenever a
Blender session is available. Through MCP, inspect collections, objects,
materials, cameras, custom ownership properties, parenting, transforms, and
state visibility; run small diagnostic Python snippets; and render screenshots
or close-ups. Keep the frozen baseline untouched.

Use the deterministic background scripts below for packet generation, projection
bakes, exports, and publication staging. MCP is the interactive review path;
the scripts are the reproducible handoff path. Record the `.blend` file, script,
arguments, and output hashes for every accepted change.

Every background render or bake takes a lease from one machine-wide pool of
four slots: `refinement/render_slots.py`, locks in
`work/needs-review/lincoln-refinement/render-slots/`, FIFO waiters. All maps, workers and
lossy derivation share that pool, so call `render_slots.acquire()` before
loading a large scene and never start a private pool.

Run inexpensive input, dependency, and runtime-contract checks before entering
the heavy-work queue, and recheck mutable inputs after admission. Generate and
verify canonical hashes with the same serialization rules; Python and JavaScript
can serialize identical numeric values differently.

Do not release a render lease and then wait for another lease while retaining a
large loaded scene. For separate render and readback phases, save the result,
exit the first process, and load it in a fresh process only after the next
admission. Otherwise an apparently idle queued worker can consume the memory
needed for every other worker to pass its resource guard. Keep network-only
texture requests outside the render pool; their local bakes still use it.

The following scripts form the reusable core. They should accept a map config,
asset ID, source image, collection, camera set, and output directory rather
than embedding Derby names or paths.

| Script | Role |
|---|---|
| `blender/refinement_inventory.py` | Inventory meshes, parents, source nodes, masks, states, materials, UVs, and transforms. |
| `blender/group_assets.py` | Reconcile logical groups, stable names, source ownership, and standalone catalog entries. |
| `blender/refinement_workspace.py` | Create frozen input packets and deterministic modified packets. |
| `blender/refinement_review.py` | Render solid, source-known, textured, and context review views. |
| `blender/render_multiview_asset.py` | Render the fixed 4×2 camera sheet and per-view PNGs. |
| `blender/source_projection_bake.py` | Apply source projection with masks, ownership, and protected-pixel checks. |
| `blender/project_reviewed_texture.py` | Reproject an approved texture packet onto reviewed geometry. |
| `blender/occlusion_constraints.py` | Apply covered/revealed and foreground occlusion constraints. |
| `blender/interior_layers.py` | Resolve state-specific interior receivers and patch layers. |
| `blender/review_sunlight.py` | Render deterministic neutral solid lighting with configurable world-space light. |
| `blender/build_review_gallery.py` | Build the pending-only approval gallery and archive prior evidence. |
| `blender/export_editor.py` | Export the complete map and standalone named assets with metadata. |
| `blender/integrate_refinement.py` | Import validated geometry/material packets into a publication stage. |
| `blender/stage_reviewed_publication.py` | Stage guarded publication changes and rollback evidence. |
| `blender/bake_approved_packets.py` | Bake approved texture packets while retaining raw/protected outputs. |
| `blender/verify_publication_assets.py` | Verify hashes, group counts, materials, meshes, and standalone assets. |
| `blender/lossy_assets.py` | Derive lossy browser models and previews; backfill or roll back a library. |

The previous generic `--config` examples were illustrative, not implemented
interfaces, and have been removed. Use the actual command parsers and Python
entry points; several core files are libraries rather than standalone CLIs.
For an existing frozen workspace, the implemented modified-packet command is:

```bash
/usr/bin/blender --background <asset.blend> --threads 2 \
  --python level-editor/refinement/blender/refinement_workspace.py -- modified <asset-dir>
python3 level-editor/refinement/blender/build_review_gallery.py \
  <review-candidates.json> <gallery-dir> --pending-only
```

Use `refinement_workspace.py --help` and its `prepare --help` subcommand for
required inventory/grouping/source arguments when creating a workspace.
Section 8 gives the implemented generation, baking and publication commands.
The gallery uses stable asset anchors and asset-plus-content-hash image URLs,
so hiding approved cards cannot show cached images of another asset.
Add `source_trace`, `projection_errors`, and `source_comparison` image fields
to the manifest when appropriate. Keep report image paths local to its directory
or child directories, never relying on `..` in the user's Markdown viewer.

Scripts must fail loudly when required source nodes, masks, receivers, states
or assets are missing; they must not silently fall back to empty/unowned output.

## 14. Map-specific recipes and how to generalize them

Files named `derby_asset_*.py` and `derby_round*_*.py` in `level-editor/blender/`, and
the recipes under `level-editor/blender/<map>/`, are useful geometry recipes, but they are map-specific worker
implementations. For another map, copy the recipe pattern and parameterize:

- source node IDs and logical asset ID;
- source-image crop and camera set;
- masks, patch layers, and state names;
- measured wall/roof/stair anchors;
- repeated-element counts and phase;
- output and validation paths.

Keep geometry recipes idempotent: running one twice must not add duplicate
meshes, repeated battlements, or extra caps. Each recipe should emit a compact
JSON report containing changed objects, vertex/face counts, source nodes,
repeated-element counts, world-transform drift, and validation results.

Map-specific scripts should call the reusable workspace, projection, review,
and export helpers instead of duplicating their own mask, camera, naming, or
hash logic. This keeps the same review contract across all maps.

### Map publication format

Map exports use `<map>.rhlos-map.json` and one reusable local catalog under
`map-assets/3d-assets/`. Both map instances and palette entries reference the same
`<source-map>/<asset-id>/model.glb`, with lowercase source-map directories.
Resolve descriptors and models through `3d-assets/index.json`; do not construct
paths from the asset ID alone. Private payloads are embedded; `blobs/` contains only
cross-asset payloads whose sharing saves at least 256 KiB. Named scenes are
reusable appearances, never map-coordinate versions.
See [the library format](../docs/library-format.md).

After publication, refresh the editor page. Its local development and preview
servers read the library directly and generate the map index on request.
The editor saves map copies in browser OPFS; use **Download** to export a map JSON
for review or publication. It never writes assets or published maps over HTTP.

`scene_filename` in publication plans must end in `.rhlos-map.json`.
`export_editor(..., asset_id=None)` requires the source `level` and JSON output.
It writes local catalog assets and placed instances directly. Temporary Blender
geometry and raw standalone exports are conversion inputs, not published maps.
The staging wrapper exports selected assets/appearances first, then creates the
map and canonical palette references together. Raw asset exports are retained in
`backups/asset-export/`; placement evidence is outside reusable descriptors.

`stage_reviewed_publication.py` reads framing from `editor_document` or the current
library document. Otherwise it starts unbounded. Editing has no fixed boundary;
`exportBounds` records an optional intentional compile crop.

Mission triggers, patch-state graphics and map coordinates remain in map JSON.
The local asset contains only reusable appearances and source identity metadata.
Ordinary float32 conversion roundoff is acceptable; topology, textures, ownership,
collision flags and mission behavior must be preserved. No custom precision
extension is part of the format.

`verify_publication_assets.py` verifies pinned resources and authored coverage.
`prepare_publication_browser.py` preserves editor poses when local export origins
change, writes `browser-document.rhlos-map.json`, and audits the runtime format.
Use `--document <staged-map.rhlos-map.json>` for a first publication.
`promote_staged_publication.py` publishes the canonical map catalog and palette
index with the existing lock, hash guards, backups and rollback behavior. Resources
are installed before their manifests. Keep approval and independent handoff checks
in the existing workflow; conversion is not a new approval.

The browser check drives the current editor through its HTTP library:
`node refinement/browser/verify_publication.mjs <config.json> [editor URL]` (default
`http://127.0.0.1:5180`) intercepts `/library/` at document start and serves only
the hash-pinned files from the `prepare_publication_browser.py` config, which
include lossy models and their receipts. It opens the map through the Map chooser,
checks group and part selection, inserts each group and checks that it pins its own
catalog asset, and reloads the saved copy. Promotion requires a passing
`<stage>/browser-result.json`. If the check cannot run, the user may explicitly
waive it for a named stage. Only then prepare with
`promote_staged_publication.py … --waive-browser-check "<reason>"`. The reason
should name who waived it, when and why, and it is recorded as
`browser_check: {status: WAIVED, reason}` in `promotion.json`. Never waive on your
own judgement or carry a waiver to another stage without the user's decision.

Frozen handoffs created before this format must be imported explicitly, without
editing their original files:

```bash
python3 level-editor/refinement/scene_manifest.py \
  <old-stage/map.scene.glb> <old-stage/map.rhlos-map.json> <fresh-import-stage>
```

Keep the frozen workers and approval evidence. Run the current staging and browser
verification tools against the imported JSON/assets before preparing promotion;
previously prepared promotion manifests must not be reused across a format change.

## 15. Work storage and completion cleanup

`work/` is not a disposable cache. It currently contains editable assets and
paid texture-generation results as well as reproducible output. Use these
directories for new work and when migrating existing work:

| Directory | Contents | Removal policy |
| --- | --- | --- |
| `work/active/<map>/` | Current models, candidates, source inputs, retries and review packets | Keep until that map's final handoff is verified. |
| `work/final/<map>/` | Final editable assets, final synthesis outputs and their dependencies | Keep. Never include in scratch cleanup. |
| `work/disposable/<job>/` | Verified superseded work or reproducible build, render and deployment output | Cleanup candidate; show the exact deletion list and size to the user before deleting. |
| `work/needs-review/<job>/` | Mixed or unclassified material whose final dependencies have not been established | Keep until classified. Completion of a map alone does not make the whole directory disposable. |
| `work/storage-maintenance/` | Retention manifests, relocation maps and cleanup receipts | Keep; these explain where the surviving assets are. |

York, Croisement01 and Croisement03 use `work/active/york/`,
`work/active/croisement01/` and `work/active/croisement03/`, respectively.
Croisement02 is complete: its final assets and dependencies remain in
`work/final/croisement02/`. Its superseded historical revisions have been removed;
`work/needs-review/croisement02-completed-work-nov08/` retains only small
provenance and recipe records. Historical payload paths in those records may
intentionally be absent. The [cleanup receipt](../work/storage-maintenance/cleanup-nov08/progress.json)
records the authorized deletion and final-source verification. Earlier
compressed-history restoration instructions are retired.
Do not recreate `work/active/croisement02/`. The November relocation
[receipt](../work/storage-maintenance/c02-completed-relocation-nov08/result.json)
and [path mapping](../work/storage-maintenance/c02-completed-relocation-nov08/path-map.json)
record the move and localized evidence inputs. The separate
`work/active/c02-review-followup-oct29/` contains ongoing cross-map work and is
outside that relocation.
Their October 2026 relocation receipts and historical-to-operational path
mappings are retained in `work/storage-maintenance/migration-20261012/`.
Historical approval records retain their original bytes; current scripts use
the relocated paths or explicitly verified operational copies.
Derby, Leicester, Lincoln, Nottingham and Sherwood are complete, but their
legacy refinement directories now live in `work/needs-review/<map>-refinement/`
until their final manifests and dependencies are verified. Verified packed
master copies live in `work/final/{derby,leicester,lincoln,sherwood}/`; Nottingham
remains protected pending repair of a pre-existing missing external image.
Raw synthesis outputs and newer standalone variants remain protected in the
legacy archives; a packed master does not replace their retention audit.
Unclassified legacy directories and loose files also live in `needs-review/`.
Do not infer that an unprefixed directory
is disposable. The published `library/` remains the canonical editor/runtime
asset store and is outside work-directory cleanup.

### Final retention manifest

For every completed asset and every required covered, revealed, animated or
material state, record the following in `work/final/<map>/retention.json`:

- Stable asset/state IDs and the corresponding published library entries.
- Final editable Blender model(s), catalogs, ownership data, recipes and all
  external images, linked libraries and other inputs needed to reopen/export
  them. A verified complete map master may replace per-asset copies; an export
  alone does not replace an editable source.
- The exact **final raw texture synthesis output**, even when the published
  texture uses a source-preserved composite. Also retain that selected composite,
  generation prompt/settings, input hashes and the approval/publication record
  binding them to the final model. Record every selected retry or additional
  state; do not pick the newest file by modification time.
- Each retained file's path, SHA-256 and role. Use paths relative to the manifest
  for files inside the final bundle. Record external dependencies explicitly.

Retain only the final asset set after completion. Earlier geometry revisions,
failed synthesis retries, copied API caches, baselines, repeated review renders,
old galleries and publishing snapshots may move to `disposable/` once the
manifest proves they are not final dependencies or inputs to another active map.
Keep the small final decision/provenance records; do not preserve every old
review directory merely because it contains an approval snapshot.

### Renaming and script migration

Move files without deleting them first. Update the producing and consuming
scripts, configuration, command examples and tests to the new paths. Do not
leave compatibility symlinks, add a fallback that silently searches the old
directory, or allow a producer to recreate the old layout. New default
deployment output goes to `work/disposable/{library,editor}-publish/`.

Directory renames must also account for paths inside Blender files, generation
metadata and publication manifests. Reopen retained models and check external
images and linked libraries after relocation. Fix path construction and
repository-root discovery in scripts moved to a different depth. Preserve
hash-bound historical approvals as evidence; record their old-to-new path
mapping separately instead of silently editing them and pretending the old
hashes still match. Produce and verify a new operational manifest where needed.

### Consolidated immutable archives

Exact duplicate files in `needs-review/` may share a read-only inode after a
hash-verified consolidation. Their filenames, bytes, relative dependency roots
and approval hashes remain unchanged, so readers use their existing paths.
This is physical storage consolidation, not a compatibility symlink or a
change to the published library. The consolidation tool excludes groups with
unreviewed external hardlinks and records original modes and every replacement.

Before modifying a consolidated file, detach an independent writable copy:

```sh
python3 refinement/consolidate_archived_duplicates.py edit work/needs-review/<job>/<file>
```

Use that operation in a replay/edit workflow before any in-place writer. Do not
make a shared archive writable with `chmod`: that would expose every other
snapshot sharing its inode to the same edits. New work should go to `active/`;
copying an archive into a fresh workspace also keeps edits independent. The
verified final master bundles remain separate editable assets.

### Before deletion

Prepare an exact file list with reasons and the retained replacement or
reproduction command. Verify final files and all active-map dependencies first.
Count allocated space by unique inode, excluding hard links that survive
elsewhere. Show the scope and expected reclaimed space to the user before any
deletion. A `disposable/` name is a classification, not authorization to delete
it while a job is using it. Record actual deletions and verify the retained
manifest afterward. Never classify entire `experiments`, `variants`, `review`
or `approved-evidence` directories from their names: final production inputs
have historically lived in all of them.
