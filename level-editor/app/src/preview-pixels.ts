/** WebGL readback is bottom-up and premultiplied; ImageData is top-down, straight RGBA. */
export function copyPreviewPixels(
  source: Uint8Array,
  target: Uint8ClampedArray,
  width: number,
  height: number,
) {
  if (source.length !== width * height * 4 || target.length !== source.length)
    throw new Error("Preview pixel dimensions differ");
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const src = ((height - 1 - y) * width + x) * 4;
      const dst = (y * width + x) * 4;
      const alpha = source[src + 3]!;
      for (let channel = 0; channel < 3; channel++)
        target[dst + channel] = alpha ? Math.round((source[src + channel]! * 255) / alpha) : 0;
      target[dst + 3] = alpha;
    }
  }
}
