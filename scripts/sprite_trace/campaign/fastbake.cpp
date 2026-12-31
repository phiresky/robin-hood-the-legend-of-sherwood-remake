#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <type_traits>
#include <vector>

// Packed vertex layout shared with fastbake.py.
struct V {
  float x, y, z, nx, ny, nz, u, v, r, g, b;
};
struct P {
  float x, y, z;
};
struct Tex {
  const unsigned char *p;
  int w, h;
};
struct Sample {
  float z, u, v;
  int face;
};
struct Surface {
  bool casts = true;
  bool ledge = false;
  float height = 0, depth = 0;
};
static inline float mix(float a, float b, float c, float u, float v) {
  return a + (b - a) * u + (c - a) * v;
}
template <bool SH, bool Rotated = false>
static inline void raster(P a, P b, P c, int idx, int S, Sample *buf,
                          uint8_t *sh) {
  constexpr float pad = Rotated ? .25f : 0.f;
  int x0 = std::ceil(std::min({a.x, b.x, c.x}) - pad),
      x1 = std::floor(std::max({a.x, b.x, c.x}) + pad);
  if (x0 > x1)
    return;
  int y0 = std::ceil(std::min({a.y, b.y, c.y}) - pad),
      y1 = std::floor(std::max({a.y, b.y, c.y}) + pad);
  if (y0 > y1)
    return;
  float dx = b.x - a.x, dy = b.y - a.y, ex = c.x - a.x, ey = c.y - a.y;
  float det = dx * ey - dy * ex;
  if (std::abs(det) < 1e-8f)
    return;
  float inv = 1.f / det;
  for (int y = y0; y <= y1; ++y)
    for (int x = x0; x <= x1; ++x) {
      int i = y * S + x;
      if (SH && sh[i])
        continue;
      // A rotated grid puts each of the four samples in its own row
      // and column. The pattern is constant between animation keys.
      float px = x, py = y;
      if constexpr (Rotated) {
        px += (y & 1) ? -.25f : .25f;
        py += (x & 1) ? .25f : -.25f;
      }
      float u = ((px - a.x) * ey - (py - a.y) * ex) * inv;
      float v = ((py - a.y) * dx - (px - a.x) * dy) * inv;
      if (u >= 0 && v >= 0 && u + v <= 1) {
        if (SH)
          sh[i] = 1;
        else {
          float z = mix(a.z, b.z, c.z, u, v);
          if (z > buf[i].z)
            buf[i] = {z, u, v, idx};
        }
      }
    }
}
// These flags correspond to STYLES in fastbake.py.
constexpr int HardLight = 1;
constexpr int FineDetail = 2;

static bool isKey(const uint8_t *q) {
  return q[0] == 0 &&
         ((q[1] == 251 && q[2] == 0) || (q[1] == 0 && q[2] == 255));
}

template <bool Calibrated>
static int render(int nv, int nf, const V *src, const int *tri,
                  const int *bones, const float *weights, const float *matrices,
                  const unsigned char *img, int tw, int th, float zoom, int S,
                  int threads, uint8_t *output, int *boxes, int style,
                  const float *gain, float dx = 0, float dz = .065f,
                  int dilation = Calibrated ? 3 : 0, const float *fit = nullptr,
                  const float *profile = nullptr, Surface surface = {}) {
  // There is no penumbra under a suspended actor. At a ledge the shadow
  // must stop at the edge, including the last supersample.
  if (!surface.casts || surface.ledge)
    dilation = 0;
  std::vector<V> w(nv);
  // Skin once, then rasterize the same pose from all 16 directions.
  for (int i = 0; i < nv; ++i) {
    V a = src[i];
    auto &r = w[i];
    r = a;
    float m[12] = {};
    for (int j = 4 * i; j < 4 * i + 4; ++j)
      if (weights[j]) {
        const float *M = matrices + 16 * bones[j];
        for (int k = 0; k < 12; ++k)
          m[k] += M[k] * weights[j];
      }
    float xyz[3], normal[3];
    for (int k = 0; k < 3; ++k) {
      const float *b = m + 4 * k;
      xyz[k] = (b[0] * a.x + b[1] * a.y + b[2] * a.z + b[3]) * zoom;
      normal[k] = b[0] * a.nx + b[1] * a.ny + b[2] * a.nz;
    }
    r.x = xyz[0];
    r.y = xyz[1];
    r.z = xyz[2];
    r.nx = normal[0];
    r.ny = normal[1];
    r.nz = normal[2];
  }
  Tex mip[20];
  int levels = 0;
  for (;;) {
    mip[levels++] = {img, tw, th};
    if (tw == 1 && th == 1)
      break;
    img += tw * th * 3;
    tw = std::max(1, tw / 2);
    th = std::max(1, th / 2);
  }
  // Legacy members keep the exact original coefficients. New profiles
  // specify camera elevation, subpixel origin, lamp direction and resolve.
  float ct = .838670568f, st = .544639035f;
  float shiftX = 0, shiftY = 0;
  P lamp = {-.46f, .79f, .40f}, half = {-.26f, .72f, .64f};
  int shadowCoverage = 2, mipBias = 0;
  bool rotated = false;
  if (profile) {
    if (profile[0] != 33) {
      ct = std::cos(profile[0] * M_PI / 180);
      st = std::sin(profile[0] * M_PI / 180);
    }
    shiftX = profile[1] * 2;
    shiftY = profile[2] * 2;
    if (profile[4] > 0) {
      double az = profile[3] * M_PI / 180, el = profile[4] * M_PI / 180;
      lamp = {float(std::sin(az) * std::cos(el)), float(std::sin(el)),
              float(std::cos(az) * std::cos(el))};
      half = {lamp.x, lamp.y + st, lamp.z + ct};
      float inv =
          1.f / std::sqrt(half.x * half.x + half.y * half.y + half.z * half.z);
      half = {half.x * inv, half.y * inv, half.z * inv};
    }
    shadowCoverage = int(profile[5]);
    rotated = profile[6] != 0;
    mipBias = int(profile[7]);
  }
  int error = 0;
#pragma omp parallel for num_threads(threads) reduction(| : error)             \
    schedule(static)
  for (int d = 0; d < 16; ++d) {
    double angle = (8 - d) * M_PI / 8;
    float C = std::cos(angle), D = std::sin(angle);
    std::vector<P> pos(nv), shadow(nv);
    float mid = S * .5f - .5f;
    int L = S, T = S, R = 0, B = 0;
    for (int i = 0; i < nv; ++i) {
      const V &q = w[i];
      float x = C * q.x + D * q.z + mid, z = C * q.z - D * q.x;
      float y = mid - ct * q.y + st * z;
      // Ground-relative displacement leaves contacts fixed in all facings.
      float sx = x + dx * q.y, s = mid + st * (z + dz * q.y);
      if (fit) {
        // Adjust the penumbra of raised geometry only. Foot contacts at
        // y=0 stay fixed even when the light or projection changes.
        float lift = std::clamp(q.y / 32.f, 0.f, 1.f);
        sx += lift * fit[0] * (x - mid);
        s += lift * (fit[1] * st * z + 2.f * fit[2]);
      }
      x += shiftX;
      y += shiftY;
      sx += shiftX;
      s += shiftY;
      if (!surface.casts) {
        sx = x;
        s = y;
      }
      pos[i] = {x, y, st * q.y + ct * z};
      shadow[i] = {sx, s, 0};
      L = std::min(L, int(std::min(x, sx)));
      R = std::max(R, int(std::max(x, sx)));
      T = std::min(T, int(std::min(y, s)));
      B = std::max(B, int(std::max(y, s)));
    }
    if (rotated) {
      --L;
      --T;
      ++R;
      ++B;
    }
    if (dilation) {
      // Leave room for one native pixel of penumbra on every side.
      L -= 2;
      R += 2;
      T -= 2;
      B += 2;
    }
    if (L < 1 || R > S - 2 || T < 1 || B > S - 2) {
      error |= 1;
      continue;
    }
    static thread_local std::vector<Sample> buf;
    static thread_local std::vector<uint8_t> sh;
    buf.resize(S * S);
    sh.resize(S * S);
    L &= ~1;
    T &= ~1;
    R |= 1;
    B |= 1;
    for (int y = T; y <= B; ++y) {
      std::fill_n(buf.data() + y * S + L, R - L + 1, Sample{-1e20f, 0, 0, -1});
      std::memset(sh.data() + y * S + L, 0, R - L + 1);
    }
    auto project = [&](auto pattern) {
      constexpr bool rotate = decltype(pattern)::value;
      for (int i = 0; i < nf * 3; i += 3) {
        int a = tri[i], b = tri[i + 1], c = tri[i + 2];
        raster<false, rotate>(pos[a], pos[b], pos[c], i, S, buf.data(),
                              sh.data());
        if (surface.casts)
          raster<true, rotate>(shadow[a], shadow[b], shadow[c], i, S,
                               buf.data(), sh.data());
      }
    };
    if (rotated)
      project(std::true_type{});
    else
      project(std::false_type{});
    // Resolve 2x supersampling. Pure blue marks shadow and green marks
    // transparency.
    int l = S, t = S, r = 0, bottom = 0;
    for (int y = T; y <= B; y += 2)
      for (int x = L; x <= R; x += 2) {
        float color[3] = {};
        int h = 0, n = 0;
        for (int j : {0, 1, S, S + 1}) {
          int i = y * S + x + j;
          auto p = buf[i];
          if (surface.ledge) {
            // Invert the orthographic projection at the height of the
            // landing. The walkable half-plane extends along local +Z.
            int sx = i % S, sy = i / S;
            float u = sx - mid - shiftX, v = sy - mid - shiftY;
            if (rotated) {
              u += (sy & 1) ? -.25f : .25f;
              v += (sx & 1) ? .25f : -.25f;
            }
            float landingZ = D * u + C * (v + ct * surface.height) / st;
            if (landingZ >= surface.depth) {
              h += sh[i];
              if (C > .001f && -ct * v + st * p.z < surface.height)
                continue;
            }
          } else {
            h += sh[i];
          }
          if (p.face < 0)
            continue;
          int a0 = tri[p.face], a1 = tri[p.face + 1], a2 = tri[p.face + 2];
          const V &a = w[a0], &b = w[a1], &c = w[a2];
          float u = p.u, v = p.v;
#define IP(k) mix(a.k, b.k, c.k, u, v)
          float nx = IP(nx), ny = IP(ny), nz = IP(nz);
          float inv = 1.f / std::sqrt(nx * nx + ny * ny + nz * nz + 1e-20f);
          float X = (C * nx + D * nz) * inv, Y = ny * inv,
                Z = (C * nz - D * nx) * inv;
          float sun =
              std::max(0.f, (-.72f * X + .92f * Y + .72f * Z) * .728703f);
          float rim = (1 - std::abs(Z)) * (1 - std::abs(Z)) *
                      std::max(0.f, X + .4f * Y - .6f * Z) * 45.505f;
          float base[3];
          if (a.u < 0) {
            base[0] = 255 * IP(r);
            base[1] = 255 * IP(g);
            base[2] = 255 * IP(b);
          } else {
            auto A = pos[a0], F = pos[a1], G = pos[a2];
            float dx = F.x - A.x, dy = F.y - A.y, ex = G.x - A.x,
                  ey = G.y - A.y;
            float du = (b.u - a.u) * mip[0].w, dv = (b.v - a.v) * mip[0].h,
                  eu = (c.u - a.u) * mip[0].w, ev = (c.v - a.v) * mip[0].h;
            float det = dx * ey - dy * ex;
            auto sq = [](float x) { return x * x; };
            float footprint =
                std::max(sq(du * ey - eu * dy) + sq(dv * ey - ev * dy),
                         sq(dx * eu - ex * du) + sq(dx * ev - ex * dv)) /
                (det * det);
            int level = footprint <= 1
                            ? 0
                            : std::min(levels - 1,
                                       int(.5f + .5f * std::log2(footprint)));
            // Reduce grazing-angle blur while keeping mip filtering on receding
            // surfaces.
            if ((style & FineDetail) && level > 0)
              --level;
            if (mipBias)
              level = std::clamp(level + mipBias, 0, levels - 1);
            Tex m = mip[level];
            float U = IP(u) * m.w - .5f, W = IP(v) * m.h - .5f;
            int x0 = std::floor(U), y0 = std::floor(W);
            U -= x0;
            W -= y0;

            x0 = (x0 % m.w + m.w) % m.w;
            y0 = (y0 % m.h + m.h) % m.h;
            int x1 = (x0 + 1) % m.w, y1 = (y0 + 1) % m.h;
            for (int k = 0; k < 3; ++k) {
              const uint8_t *tex = m.p + k;
              base[k] = (tex[3 * (x0 + y0 * m.w)] * (1 - U) +
                         tex[3 * (x1 + y0 * m.w)] * U) *
                            (1 - W) +
                        (tex[3 * (x0 + y1 * m.w)] * (1 - U) +
                         tex[3 * (x1 + y1 * m.w)] * U) *
                            W;
            }
            // Textured vertices carry a unit multiplier unless the asset
            // specifies a separate color for the native sprite renderer.
            base[0] *= IP(r);
            base[1] *= IP(g);
            base[2] *= IP(b);
          }
#undef IP
          float light[3] = {.62f + .14f * Y + .74f * sun,
                            .60f + .14f * Y + .67f * sun,
                            .59f + .14f * Y + .55f * sun};
          if (style & HardLight) {
            // Sharper overhead key and tight highlights for folds and small
            // facets.
            float key = std::max(0.f, lamp.x * X + lamp.y * Y + lamp.z * Z);
            float spec = std::max(0.f, half.x * X + half.y * Y + half.z * Z);
            spec *= spec;
            spec *= spec;
            spec *= spec;
            spec *= spec;
            if constexpr (Calibrated) {
              // Correct the diffuse color only. Highlights stay neutral.
              for (int k = 0; k < 3; ++k)
                base[k] *= gain[k];
              light[0] = .27f + .10f * Y + 1.21f * key;
              light[1] = .255f + .10f * Y + 1.14f * key;
              light[2] = .235f + .10f * Y + 1.f * key;
            } else {
              light[0] = .31f + .10f * Y + 1.12f * key;
              light[1] = .29f + .10f * Y + 1.05f * key;
              light[2] = .28f + .10f * Y + .90f * key;
            }
            rim = rim * .42f + 44.f * spec;
          }
          if (fit && fit[3] != 0) {
            // Vary key/fill ratio without tinting the neutral highlights.
            constexpr float fill[] = {.84f, .8f, .73f};
            for (int k = 0; k < 3; ++k)
              light[k] += fit[3] * (fill[k] - light[k]);
            rim *= 1.f - fit[3];
          }
          for (int k = 0; k < 3; ++k)
            color[k] += std::min(255.f, base[k] * light[k] + rim);
          ++n;
        }
        int coverage = fit ? int(fit[5]) : 2;
        // The blue key also marks a partly covered contour when the
        // reference pose has no ground plane under it.
        if ((!surface.casts || surface.ledge) && n > 0 && n < coverage)
          h = shadowCoverage;
        if (n >= coverage || h) {
          l = std::min(l, x);
          r = std::max(r, x);
          t = std::min(t, y);
          bottom = std::max(bottom, y);
        }
        auto dst = output + 3 * ((d * S / 2 + y / 2) * S / 2 + x / 2);
        if (n >= coverage) {
          for (int k = 0; k < 3; ++k)
            dst[k] = int(color[k] / n + .5f);
        } else {
          dst[0] = 0;
          dst[1] = h >= shadowCoverage ? 0 : 251;
          dst[2] = h >= shadowCoverage ? 255 : 0;
        }
      }
    // A native-pixel detail pass. Never mix shadow or transparency keys
    // into the model. Isolated thin weapons keep an opaque silhouette.
    if (style & FineDetail) {
      auto plane = output + 3 * d * S * S / 4;
      int stride = S / 2;
      for (int y = t / 2; y <= bottom / 2; ++y)
        for (int x = l / 2; x <= r / 2; ++x) {
          auto at = [&](int a, int b) -> const uint8_t * {
            if (a < L / 2 || b < T / 2 || a > R / 2 || b > B / 2)
              return nullptr;
            auto q = plane + 3 * (a + b * stride);
            if (isKey(q))
              return nullptr;
            return q;
          };
          auto center = at(x, y);
          if (!center)
            continue;
          int n = 0, sum[3] = {};
          for (auto q :
               {at(x - 1, y), at(x + 1, y), at(x, y - 1), at(x, y + 1)})
            if (q) {
              ++n;
              for (int k = 0; k < 3; ++k)
                sum[k] += q[k];
            }
          // Reuse the now redundant shadow plane as a separate resolve target.
          for (int k = 0; k < 3; ++k) {
            constexpr float strength = Calibrated ? .075f : .21f;
            constexpr float border = Calibrated ? .88f : .78f;
            constexpr float thin = Calibrated ? .76f : .64f;
            float high = (n * center[k] - sum[k]) * strength;
            float edge = n == 4 ? 1.f : n == 3 ? border : thin;
            if (fit)
              edge += fit[4] * (1.f - edge);
            // Reserve zero red for the two engine color keys.
            sh[3 * (x + y * stride) + k] = std::clamp(
                int(edge * (center[k] + std::clamp(high, -40.f, 40.f)) + .5f),
                k == 0 ? 1 : 0, 255);
          }
        }
      for (int y = t / 2; y <= bottom / 2; ++y)
        for (int x = l / 2; x <= r / 2; ++x) {
          int i = 3 * (x + y * stride);
          auto q = plane + i;
          if (isKey(q))
            continue;
          std::memcpy(q, sh.data() + i, 3);
        }
    }
    if (dilation) {
      // Expand the resolved ground shadow once, without touching the model.
      // Reuse the supersampling buffer to keep this independent of scan order.
      auto plane = output + 3 * d * S * S / 4;
      int stride = S / 2;
      for (int y = T / 2; y <= B / 2; ++y)
        for (int x = L / 2; x <= R / 2; ++x) {
          int i = y * stride + x;
          auto q = plane + 3 * i;
          sh[i] = q[0] == 0 && q[1] == 0 && q[2] == 255;
        }
      for (int y = T / 2 + 1; y < B / 2; ++y)
        for (int x = L / 2 + 1; x < R / 2; ++x) {
          int i = y * stride + x;
          if (!sh[i])
            continue;
          for (int j : {i - 1, i + 1, i - stride, i + stride}) {
            if (!(dilation & (std::abs(i - j) == 1 ? 1 : 2)))
              continue;
            auto q = plane + 3 * j;
            if (!isKey(q))
              continue;
            q[1] = 0;
            q[2] = 255;
            l = std::min(l, 2 * (j % stride));
            r = std::max(r, 2 * (j % stride));
            t = std::min(t, 2 * (j / stride));
            bottom = std::max(bottom, 2 * (j / stride));
          }
        }
    }
    boxes[d * 4] = l / 2;
    boxes[d * 4 + 1] = t / 2;
    boxes[d * 4 + 2] = r / 2 + 1;
    boxes[d * 4 + 3] = bottom / 2 + 1;
  }
  return error;
}

extern "C" int bake(int nv, int nf, const V *src, const int *tri,
                    const int *bones, const float *weights,
                    const float *matrices, const unsigned char *img, int tw,
                    int th, float zoom, int S, int threads, uint8_t *output,
                    int *boxes, int style) {
  return render<false>(nv, nf, src, tri, bones, weights, matrices, img, tw, th,
                       zoom, S, threads, output, boxes, style, nullptr);
}

// Separate entry point so callers compiled for bake never need a gain pointer.
extern "C" int bake_calibrated(int nv, int nf, const V *src, const int *tri,
                               const int *bones, const float *weights,
                               const float *matrices, const unsigned char *img,
                               int tw, int th, float zoom, int S, int threads,
                               uint8_t *output, int *boxes, const float *gain) {
  return render<true>(nv, nf, src, tri, bones, weights, matrices, img, tw, th,
                      zoom, S, threads, output, boxes, HardLight | FineDetail,
                      gain);
}

// Optional fitted ground projection. A null gain keeps the selected base style.
extern "C" int bake_shadow(int nv, int nf, const V *src, const int *tri,
                           const int *bones, const float *weights,
                           const float *matrices, const unsigned char *img,
                           int tw, int th, float zoom, int S, int threads,
                           uint8_t *output, int *boxes, int style,
                           const float *gain, float dx, float dz,
                           int dilation) {
  return (gain ? render<true>
               : render<false>)(nv, nf, src, tri, bones, weights, matrices, img,
                                tw, th, zoom, S, threads, output, boxes, style,
                                gain, dx, dz, dilation, nullptr, nullptr, {});
}

// Optional per-bank penumbra, key/fill, edge response and coverage.
extern "C" int bake_fitted(int nv, int nf, const V *src, const int *tri,
                           const int *bones, const float *weights,
                           const float *matrices, const unsigned char *img,
                           int tw, int th, float zoom, int S, int threads,
                           uint8_t *output, int *boxes, int style,
                           const float *gain, float dx, float dz, int dilation,
                           const float *fit) {
  return (gain ? render<true>
               : render<false>)(nv, nf, src, tri, bones, weights, matrices, img,
                                tw, th, zoom, S, threads, output, boxes, style,
                                gain, dx, dz, dilation, fit, nullptr, {});
}

// The expanded profile adds camera, lighting and sampling parameters.
extern "C" int bake_profile(int nv, int nf, const V *src, const int *tri,
                            const int *bones, const float *weights,
                            const float *matrices, const unsigned char *img,
                            int tw, int th, float zoom, int S, int threads,
                            uint8_t *output, int *boxes, int style,
                            const float *gain, float dx, float dz, int dilation,
                            const float *fit) {
  return (gain ? render<true>
               : render<false>)(nv, nf, src, tri, bones, weights, matrices, img,
                                tw, th, zoom, S, threads, output, boxes, style,
                                gain, dx, dz, dilation, fit, fit + 6, {});
}

// Special poses either have no receiver or a ledge in model metres.
extern "C" int bake_surface(int nv, int nf, const V *src, const int *tri,
                            const int *bones, const float *weights,
                            const float *matrices, const unsigned char *img,
                            int tw, int th, float zoom, int S, int threads,
                            uint8_t *output, int *boxes, int style,
                            const float *gain, float dx, float dz, int dilation,
                            const float *fit, int profiled, const float *edge) {
  Surface surface{false};
  if (edge)
    surface = {true, true, edge[0] * zoom, edge[1] * zoom};
  return (gain ? render<true>
               : render<false>)(nv, nf, src, tri, bones, weights, matrices, img,
                                tw, th, zoom, S, threads, output, boxes, style,
                                gain, dx, dz, dilation, fit,
                                profiled ? fit + 6 : nullptr, surface);
}
