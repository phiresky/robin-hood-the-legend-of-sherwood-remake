// The carrier selects the passenger's native frame. Robin remains stationary
// during the walk, including the extra samples between the carrier's strides.
export function timeline(stages) {
  const keys = [];
  let duration = 0;
  for (const stage of stages) {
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
    carrierTime: carrier[key.carrier] + offset,
    passengerTime:
      passenger.length === 2 ? 0 : passenger[key.passenger] + offset,
  };
}

export function directions(yaw) {
  const first = (8 - Math.round(yaw / 22.5)) & 15;
  return [first, (first - 4) & 15];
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
