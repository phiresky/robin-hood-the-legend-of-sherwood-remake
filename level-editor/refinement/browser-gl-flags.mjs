// Chromium WebGL flags for headless editor checks: the host GPU when a render node is
// visible (a sandbox may pass /dev/dri through), SwiftShader otherwise.
// RH_SWIFTSHADER=1 forces software rendering, e.g. to reproduce an older capture bit-for-bit.
import { existsSync } from "node:fs";

export const usesGpu = process.env.RH_SWIFTSHADER !== "1" && existsSync("/dev/dri/renderD128");

export function glFlags() {
  return usesGpu
    ? ["--use-angle=gl", "--enable-gpu", "--ignore-gpu-blocklist"]
    : ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"];
}
