// Decode and re-encode one RGB campaign sprite, releasing the Python GIL.
#include <cstddef>
#include <cstdint>
#include <png.h>
#include <vector>

extern "C" size_t lift_rgb(const uint8_t *src, size_t size,
                           const uint8_t *table, uint8_t *dest,
                           size_t capacity) {
  png_image image{};
  image.version = PNG_IMAGE_VERSION;
  if (!png_image_begin_read_from_memory(&image, src, size))
    return 0;
  if (image.format != PNG_FORMAT_RGB || image.width > 2048 ||
      image.height > 2048) {
    png_image_free(&image);
    return 0;
  }
  static thread_local std::vector<uint8_t> rgb;
  rgb.resize(PNG_IMAGE_SIZE(image));
  if (!png_image_finish_read(&image, nullptr, rgb.data(), 0, nullptr))
    return 0;
  for (size_t i = 0; i < rgb.size(); i += 3) {
    rgb[i] = table[rgb[i]];
    rgb[i + 1] = table[256 + rgb[i + 1]];
    rgb[i + 2] = table[512 + rgb[i + 2]];
  }
  image.flags |= PNG_IMAGE_FLAG_FAST;
  if (!png_image_write_to_memory(&image, dest, &capacity, 0, rgb.data(), 0,
                                 nullptr))
    return 0;
  return capacity;
}
