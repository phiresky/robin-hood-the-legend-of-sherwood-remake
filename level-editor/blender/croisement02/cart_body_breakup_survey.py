"""Pin native breakup views before deriving separate rigid panel trajectories."""
import hashlib
import json
from PIL import Image, ImageDraw
from cart_motion_glb_survey import OUT, LIB


def main():
    scope = json.loads((OUT / 'inputs/cart-scoped-inputs.json').read_text())['rows'][0]
    contract_bytes = (LIB / scope['contract']['path']).read_bytes()
    contract = json.loads(contract_bytes)
    owner = next(item for item in contract['native']['elements'] if item['id'] == 'target31')
    frames = [60, 64, 68, 72, 76, 80, 84, 88, 92, 96, 98, 99]
    crop = (965, 710, 1305, 970)
    sheet = Image.new('RGB', (1020, 1120), (18, 27, 43))
    draw = ImageDraw.Draw(sheet)
    samples = []
    for index, frame_index in enumerate(frames):
        frame = owner['frames'][frame_index]
        raw = (LIB / frame['path']).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == frame['sha256']
        source = Image.open(LIB / frame['path']).convert('RGBA')
        origin = [a + b for a, b in zip(owner['display_position'], frame['offset'])]
        canvas = Image.new('RGBA', (1792, 1152))
        canvas.alpha_composite(source, tuple(origin))
        view = canvas.crop(crop)
        location = (index % 3 * 340, index // 3 * 280 + 18)
        sheet.paste(view, location, view)
        draw.text((location[0] + 4, location[1] - 16), f'Native frame {frame_index}', fill='white')
        samples.append(dict(native_frame=frame_index, source_sha256=frame['sha256'], origin=origin))
    dest = OUT / 'south-cart/body-breakup-source-v1'
    dest.mkdir(exist_ok=True)
    sheet.save(dest / 'source-survey.png')
    report = dict(
        status='Source interpretation survey; no geometry change or complete motion claim',
        contract_sha256=hashlib.sha256(contract_bytes).hexdigest(), source_owner='target31',
        common_world_crop=crop, samples=samples,
        observations=[
            'Roof silhouette separates into independently angled pieces by native frame64.',
            'Native frames72 through84 retain a recognizable cabin side while the assembly overturns.',
            'Revealed wheel discs continue changing plank orientation after the body settles.',
            'Primary frame99 omits the upper wheels at the independent secondary-owner handoff; this is not physical wheel disappearance.'
        ],
        limitations=[
            'A wider projected wreck does not establish a wider physical cabin; orientation and visibility change.',
            'Existing initial and wreck dimensions are competing reconstruction hypotheses, not measured physical stretch.',
            'Top-half wheel silhouette fits hit center/radius bounds; attached axle, thickness and partial contour prevent a reliable ellipse-derived plane.',
            'Separate roof boards and cabin panels need persistent source features and rigid pose fits before geometry consolidation.',
            'Actors, harness, ground, and separate fence pixels in this source composite remain outside cart geometry ownership.'
        ])
    (dest / 'survey.json').write_text(json.dumps(report, indent=2) + '\n')
    print(dest)


if __name__ == '__main__':
    main()
