"""Preserve an embedded shield texture's format during a material transfer."""

import unittest
from unittest.mock import Mock

from uniform_review import image_payload


class ImageTests(unittest.TestCase):
    def test_jpeg_in_a_png_slot(self):
        image = {"bufferView": 12, "mimeType": "image/png"}
        donor = dict(image, mimeType="image/jpeg")
        model = Mock()
        model.view.return_value = b"\xff\xd8example"
        self.assertEqual(image_payload(image, donor, model), model.view.return_value)
        model.view.assert_called_once_with(12)
        self.assertEqual(image, donor)

    def test_layout_and_encoding_are_checked_before_replacement(self):
        image = {"bufferView": 12, "mimeType": "image/png"}
        model = Mock()
        model.view.return_value = b"\x89PNG\r\n\x1a\n"
        with self.assertRaisesRegex(ValueError, "layout"):
            image_payload(image, dict(image, bufferView=14), model)
        with self.assertRaisesRegex(ValueError, "encoding"):
            image_payload(image, dict(image, mimeType="image/jpeg"), model)
        self.assertEqual(image["mimeType"], "image/png")
