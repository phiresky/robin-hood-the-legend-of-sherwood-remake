#include <algorithm>
#include <cmath>
#include <vector>

// Bilinear surface splats. Density becomes opacity through exponential
// attenuation. The backward pass uses the same four samples as the forward
// pass.
extern "C" double loss(int n, int poses, int views, int size,
                       const float *camera, const float *points,
                       const float *weight, const float *target,
                       float *gradient) {
  std::vector<float> grid(size * size);
  std::vector<float> u(n), v(n);
  std::vector<int> cell(n);
  double value = 0;
  for (int k = 0; k < poses; ++k) {
    for (int d = 0; d < views; ++d) {
      auto a = camera + 6 * d;
      std::fill(grid.begin(), grid.end(), 0.f);
      for (int i = 0; i < n; ++i) {
        auto p = points + 3 * (k * n + i);
        float x = a[0] * p[0] + a[1] * p[1] + a[2] * p[2] + size / 2 - .5f;
        float y = a[3] * p[0] + a[4] * p[1] + a[5] * p[2] + size / 2 - .5f;
        if (!(x >= 0 && y >= 0 && x < size - 1 && y < size - 1)) {
          cell[i] = -1;
          continue;
        }
        float s = u[i] = x - int(x), t = v[i] = y - int(y);
        int j = cell[i] = int(x) + size * int(y);
        float w = weight[i];
        grid[j] += w * (1 - s) * (1 - t);
        grid[j + 1] += w * s * (1 - t);
        grid[j + size] += w * (1 - s) * t;
        grid[j + size + 1] += w * s * t;
      }
      const float *mask = target + (k * views + d) * size * size;
      for (int j = 0; j < size * size; ++j) {
        float e = grid[j] == 0 ? 1 : std::exp(-grid[j]);
        float r = 1 - e - mask[j];
        value += .5 * r * r;
        grid[j] = e * r;
      }
      for (int i = 0; i < n; ++i) {
        int j = cell[i];
        if (j < 0)
          continue;
        float s = u[i], t = v[i];
        float dx = (grid[j + 1] - grid[j]) * (1 - t) +
                   (grid[j + size + 1] - grid[j + size]) * t;
        float dy = (grid[j + size] - grid[j]) * (1 - s) +
                   (grid[j + size + 1] - grid[j + 1]) * s;
        for (int h = 0; h < 3; ++h)
          gradient[3 * (k * n + i) + h] +=
              weight[i] * (dx * a[h] + dy * a[h + 3]);
      }
    }
  }
  return value;
}
