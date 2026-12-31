// The shoulder walk and Robin's balance are independent 25 Hz clocks.
// Track their integer waits so Float32 timestamps cannot split a shared key.
function clockTicks(times) {
  const ticks = times.map((x) => Math.round(x * 25));
  if (
    ticks.length < 2 ||
    ticks[0] !== 0 ||
    ticks.some(
      (t, i) =>
        !Number.isSafeInteger(t) ||
        Math.abs(t / 25 - times[i]) > 0.0001 ||
        (i && t <= ticks[i - 1]),
    )
  )
    throw Error("Invalid 25 Hz action clock.");
  return ticks;
}

function loopClock(times) {
  const ticks = clockTicks(times);
  if (ticks.length === 2)
    return { period: 1, at: () => ({ frame: 0, time: 0 }) };
  const period = ticks.at(-1);
  return {
    period,
    at(tick) {
      const local = tick % period;
      const frame = ticks.findLastIndex((start) => start <= local);
      return { frame, time: times[frame] + (local - ticks[frame]) / 25 };
    },
  };
}

function gcd(a, b) {
  return b ? gcd(b, a % b) : a;
}

function loops(keys, stage, start) {
  const a = loopClock(stage.carrier);
  const b = loopClock(stage.passenger);
  const ticks = (a.period / gcd(a.period, b.period)) * b.period;
  for (let t = 0; t < ticks; ++t) {
    const x = a.at(t);
    const y = b.at(t);
    const prev = keys.at(-1);
    if (t && prev.carrier === x.frame && prev.passenger === y.frame) continue;
    keys.push({
      stage,
      start: start + t / 25,
      carrier: x.frame,
      passenger: y.frame,
      carrierTime: x.time,
      passengerTime: y.time,
    });
  }
  return ticks / 25;
}

// John's eight-tick release continues independently of Robin's launch.
// When Robin starts flying, show his own sprite in the inspection panes.
// In 3D the carrier finishes his release and holds the last upright pose.
function jump(keys, stage, start) {
  const a = clockTicks(stage.carrier);
  const b = clockTicks(stage.passenger);
  const c = clockTicks(stage.flight.passenger);
  const last = b.at(-1);
  const floating = { ...stage, ...stage.flight, airborne: true };
  const ticks = new Set([
    ...a.slice(0, -1).filter((t) => t < last),
    ...b.slice(0, -1),
    ...c.slice(0, -1).map((t) => t + last),
  ]);
  for (const t of Array.from(ticks).sort((x, y) => x - y)) {
    const active = t >= last ? floating : stage;
    const local = t >= last ? t - last : t;
    const phases = t >= last ? c : b;
    const carrier = Math.min(
      a.length - 2,
      a.findLastIndex((i) => i <= t),
    );
    const passenger = phases.findLastIndex((i) => i <= local);
    keys.push({
      stage: active,
      start: start + t / 25,
      carrier,
      passenger,
      carrierTime: stage.carrier[carrier] + (t - a[carrier]) / 25,
      passengerTime:
        active.passenger[passenger] + (local - phases[passenger]) / 25,
    });
  }
  return (last + c.at(-1)) / 25;
}

// The lift and descent are synchronized. For the over-the-shoulder carry
// the passenger has a single pose throughout the carrier's stride.
export function timeline(stages) {
  const keys = [];
  let duration = 0;
  for (const stage of stages) {
    if (stage.flight) {
      duration += jump(keys, stage, duration);
      continue;
    }
    if (stage.independent) {
      duration += loops(keys, stage, duration);
      continue;
    }
    const { carrier: a, passenger: b } = stage;
    if (
      b.length !== 2 &&
      (a.length !== b.length || a.some((t, i) => t !== b[i]))
    )
      throw Error("The paired animations have different timing.");
    for (let i = 0; i < a.length - 1; ++i) {
      keys.push({
        stage,
        start: duration + a[i],
        carrier: i,
        passenger: b.length === 2 ? 0 : i,
      });
    }
    duration += a.at(-1);
  }
  if (!keys.length || !(duration > 0)) throw Error("Empty carry sequence.");
  return { keys, duration };
}

export function sample(sequence, time) {
  const { keys, duration } = sequence;
  if (!(time >= 0 && time < duration))
    throw Error("Outside the carry sequence.");
  let index = 0;
  while (index + 1 < keys.length && keys[index + 1].start <= time) ++index;
  const key = keys[index];
  const { carrier, passenger } = key.stage;
  const offset = time - key.start;
  return {
    key,
    index,
    carrierTime:
      carrier.length === 2
        ? 0
        : Math.min(
            carrier.at(-1),
            (key.carrierTime ?? carrier[key.carrier]) + offset,
          ),
    passengerTime:
      passenger.length === 2 && !key.stage.airborne
        ? 0
        : Math.min(
            passenger.at(-1),
            (key.passengerTime ?? passenger[key.passenger]) + offset,
          ),
  };
}

export function directions(yaw, turn = 4) {
  const first = (8 - Math.round(yaw / 22.5)) & 15;
  return [first, (first - turn) & 15];
}

// Simulate the two sprite layers. A shadow never covers either character.
export function combine(carrier, passenger) {
  if (carrier.length !== passenger.length)
    throw Error("Different canvas sizes.");
  const output = carrier.slice();
  for (let i = 0; i < output.length; i += 4) {
    if (passenger[i + 3] === 255 || !carrier[i + 3]) {
      output[i] = passenger[i];
      output[i + 1] = passenger[i + 1];
      output[i + 2] = passenger[i + 2];
      output[i + 3] = passenger[i + 3];
    }
  }
  return output;
}

// Foreground coverage is already resolved. Only choose between the two
// materials in pixels where both sprites contain a character.
export function layered(carrier, passenger, margin) {
  const output = combine(carrier.color, passenger.color);
  if (!Number.isFinite(margin)) return output;
  for (let i = 0, j = 0; i < output.length; i += 4, ++j) {
    if (carrier.color[i + 3] !== 255 || passenger.color[i + 3] !== 255)
      continue;
    if (carrier.depth[j] - passenger.depth[j] < margin) continue;
    for (let c = i; c < i + 3; c++) output[c] = carrier.color[c];
  }
  return output;
}

export function compare(before, after, highlight) {
  if (before.length !== after.length) throw Error("Different canvas sizes.");
  let common = 0,
    missing = 0,
    extra = 0,
    color = 0;
  const output = after.slice();
  for (let i = 0; i < before.length; i += 4) {
    const ref = before[i + 3] === 255;
    const fit = after[i + 3] === 255;
    if (ref && fit) {
      common++;
      for (let k = i; k < i + 3; k++) {
        color += Math.abs(before[k] - after[k]);
        if (highlight) output[k] = (after[k] + 68) / 2;
      }
    } else if (ref || fit) {
      if (ref) missing++;
      else extra++;
      if (highlight)
        output.set(ref ? [255, 139, 90, 255] : [104, 207, 255, 255], i);
    }
  }
  const union = common + missing + extra;
  return {
    output,
    missing,
    extra,
    overlap: union ? common / union : null,
    error: common ? color / (common * 3) : null,
  };
}
