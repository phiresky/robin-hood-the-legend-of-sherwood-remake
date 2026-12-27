// Surface correspondences for the campaign baker. Reuse its depth test and
// vertex layout so props and the body occlude the same texels as in a bake.
#include "fastbake.cpp"

struct Hit {
  float triangle, u, v, facing, highlight;
};

static void project(int nv, int nf, const V *src, const int *tri,
                    const int *bones, const float *weights,
                    const float *matrices, float scale, int side,
                    Hit *out, float *depth) {
  std::vector<V> skin(nv);
  for (int i = 0; i < nv; ++i) {
    auto &a = src[i];
    auto &b = skin[i];
    for (int j = 4 * i; j < 4 * i + 4; ++j) {
      float w = weights[j];
      if (!w)
        continue;
      auto m = matrices + 16 * bones[j];
      b.x += w * (m[0] * a.x + m[1] * a.y + m[2] * a.z + m[3]);
      b.y += w * (m[4] * a.x + m[5] * a.y + m[6] * a.z + m[7]);
      b.z += w * (m[8] * a.x + m[9] * a.y + m[10] * a.z + m[11]);
      b.nx += w * (m[0] * a.nx + m[1] * a.ny + m[2] * a.nz);
      b.ny += w * (m[4] * a.nx + m[5] * a.ny + m[6] * a.nz);
      b.nz += w * (m[8] * a.nx + m[9] * a.ny + m[10] * a.nz);
    }
  }

  std::vector<P> pos(nv);
  std::vector<Sample> samples(side * side);
  constexpr float ct = .838670568f, st = .544639035f;
  float mid = side * .5f - .5f;
  for (int d = 0; d < 16; ++d) {
    double angle = (8 - d) * M_PI / 8;
    float C = std::cos(angle), D = std::sin(angle);
    for (int i = 0; i < nv; ++i) {
      const auto &p = skin[i];
      float x = C * p.x + D * p.z, z = C * p.z - D * p.x;
      pos[i] = {mid + scale * x, mid + scale * (-ct * p.y + st * z),
                st * p.y + ct * z};
    }
    std::fill(samples.begin(), samples.end(), Sample{-1e20f, 0, 0, -1});
    for (int f = 0; f < nf * 3; f += 3) {
      auto a = pos[tri[f]], b = pos[tri[f + 1]], c = pos[tri[f + 2]];
      // The small correspondence canvas is deliberately cropped for tall props.
      auto inside = [side](P p) {
        return p.x >= 0 && p.y >= 0 && p.x < side && p.y < side;
      };
      if (inside(a) && inside(b) && inside(c))
        raster<false>(a, b, c, f, side, samples.data(), nullptr);
    }
    for (auto sample : samples) {
      if (depth) {
        *depth++ = sample.z * scale;
        continue;
      }
      auto &dst = *out++;
      int f = sample.face;
      if (f < 0) {
        dst = {};
        continue;
      }
      auto &a = skin[tri[f]], &b = skin[tri[f + 1]], &c = skin[tri[f + 2]];
      auto normal = [&](float V::*attr) {
        return mix(a.*attr, b.*attr, c.*attr, sample.u, sample.v);
      };
      float nx = normal(&V::nx), ny = normal(&V::ny), nz = normal(&V::nz);
      float inv = 1.f / std::sqrt(nx * nx + ny * ny + nz * nz + 1e-20f);
      float X = (C * nx + D * nz) * inv, Y = ny * inv,
            Z = (C * nz - D * nx) * inv;
      float rim = (1 - std::abs(Z)) * (1 - std::abs(Z)) *
                  std::max(0.f, X + .4f * Y - .6f * Z) * 45.505f;
      float spec = std::max(0.f, -.26f * X + .72f * Y + .64f * Z);
      dst = {float(f / 3 + 1), sample.u, sample.v, st * Y + ct * Z,
             .42f * rim + 44.f * std::pow(spec, 16.f)};
    }
  }
}

extern "C" void project_surface(int nv, int nf, const V *src, const int *tri,
                                const int *bones, const float *weights,
                                const float *matrices, float scale, int side,
                                Hit *out) {
  project(nv, nf, src, tri, bones, weights, matrices, scale, side, out, nullptr);
}

extern "C" void project_depth(int nv, int nf, const V *src, const int *tri,
                              const int *bones, const float *weights,
                              const float *matrices, float scale, int side,
                              float *depth) {
  project(nv, nf, src, tri, bones, weights, matrices, scale, side, nullptr, depth);
}

extern "C" void transfer_uv(int nf, const int *tri, const float *uv,
                            const float *values, int w, int h, float *image) {
  // Interpolate a smooth correction, not the source pixels. The underlying
  // albedo keeps its original resolution and detail across UV seams.
  for (int f = 0; f < nf * 3; f += 3) {
    int a = tri[f], b = tri[f + 1], c = tri[f + 2];
    auto point = [=](int j) {
      return P{uv[j * 2] * w - .5f, uv[j * 2 + 1] * h - .5f, 0};
    };
    P A = point(a), B = point(b), C = point(c);
    int l = std::max(0, int(std::ceil(std::min({A.x, B.x, C.x}))));
    int r = std::min(w - 1, int(std::floor(std::max({A.x, B.x, C.x}))));
    int t = std::max(0, int(std::ceil(std::min({A.y, B.y, C.y}))));
    int bottom = std::min(h - 1, int(std::floor(std::max({A.y, B.y, C.y}))));
    float dx = B.x - A.x, dy = B.y - A.y, ex = C.x - A.x, ey = C.y - A.y;
    float det = dx * ey - dy * ex;
    if (std::abs(det) < 1e-8f)
      continue;
    for (int y = t; y <= bottom; ++y)
      for (int x = l; x <= r; ++x) {
        float u = ((x - A.x) * ey - (y - A.y) * ex) / det;
        float v = ((y - A.y) * dx - (x - A.x) * dy) / det;
        if (u < 0 || v < 0 || u + v > 1)
          continue;
        float *p = image + 4 * (y * w + x);
        for (int j = 0; j < 3; ++j)
          p[j] += mix(values[3 * a + j], values[3 * b + j], values[3 * c + j],
                      u, v);
        p[3] += 1;
      }
  }
}
