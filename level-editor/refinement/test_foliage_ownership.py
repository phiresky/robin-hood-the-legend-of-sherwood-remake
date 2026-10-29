"""Mixed foliage RGB provenance never relaxes conservative edit protection."""
import copy
import json
from pathlib import Path
import sys
import unittest
import numpy as np
sys.path.insert(0, str(Path(__file__).parent / 'blender'))
from foliage_ownership import DETAIL, metadata, validate, reference_metadata


class FoliageOwnershipTest(unittest.TestCase):
    def setUp(self):
        self.rgba = np.array([[[10, 20, 30, 255], [40, 50, 60, 0]],
                              [[70, 80, 90, 255], [100, 110, 120, 255]]], dtype=np.uint8)
        self.mask = np.array([[True, False], [False, False]])
        self.extras = metadata(self.mask, self.rgba, 'a' * 64)

    def test_roundtrip_keeps_bottom_origin_mask_and_declares_mixed_provenance(self):
        actual = validate(self.extras, self.rgba)
        np.testing.assert_array_equal(actual, self.mask)
        self.assertIs(self.extras['foliage_fully_observed'], False)
        self.assertEqual(self.extras['source_ownership_vertex_policy'], 'conservative-protection')

    def test_visible_rgb_alpha_and_dimension_changes_invalidate_binding(self):
        color = self.rgba.copy(); color[0, 0, 0] ^= 1
        alpha = self.rgba.copy(); alpha[1, 0, 3] = 0
        for changed in (color, alpha, self.rgba[:1]):
            with self.assertRaises(ValueError): validate(self.extras, changed)

    def test_truncated_mask_or_wrong_count_is_rejected(self):
        for update in ({'data': ''}, {'inferred_texels': 2}, {'width': 3}):
            extras = copy.deepcopy(self.extras)
            record = json.loads(extras[DETAIL]); record.update(update); extras[DETAIL] = json.dumps(record)
            with self.assertRaises(ValueError): validate(extras)

    def test_incomplete_and_fully_observed_claims_are_rejected(self):
        with self.assertRaises(ValueError): validate({'source_ownership_hidden_texel_proof': 'a' * 64})
        extras = dict(self.extras); extras['foliage_fully_observed'] = True
        with self.assertRaises(ValueError): validate(extras)
        self.assertIsNone(validate({'source_ownership_channel': 'vertex-color-r'}))

    def test_physical_holes_cannot_be_inferred_rgb(self):
        mask = self.mask.copy(); mask[1, 1] = True
        with self.assertRaises(ValueError): metadata(mask, self.rgba, 'a' * 64)

    def test_lossy_derivative_declares_original_domain_and_transform(self):
        extras = reference_metadata(self.extras, 'b' * 64, [0, 1, 2, 2], [1, 1])
        np.testing.assert_array_equal(validate(extras, np.zeros((1, 1, 4), np.uint8)), self.mask)
        self.assertEqual(extras['source_ownership_texture_domain'], 'source-atlas')
        self.assertEqual(extras[DETAIL], self.extras[DETAIL])
        with self.assertRaises(ValueError): validate(extras, self.rgba)
        with self.assertRaises(ValueError): reference_metadata(extras, 'c' * 64, [0, 0, 1, 1], [1, 1])
        with self.assertRaises(ValueError): reference_metadata(self.extras, 'b' * 64, [0, 0, 3, 3], [1, 1])


if __name__ == '__main__': unittest.main()
