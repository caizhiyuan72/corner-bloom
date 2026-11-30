#!/usr/bin/env python3
"""Compare release policies on paired synthetic trials and optional TapJournal rows.

The device replay uses logged coordinates, physical hold times and 1.1.8
dispatch/callback timings. Display synchronization and target behavior are
modeled in both modes. Delivery latency runs from physical UP to synthetic UP.
"""

import argparse
from collections import Counter
from dataclasses import dataclass, replace
from itertools import product
import json
from math import ceil, cos, floor, hypot, inf, sin, tau
from pathlib import Path
from random import Random
import re
from statistics import median


PROFILES = tuple(product((60, 90, 120, 144), (False, True)))
NEGATIVES = ("up swipe", "folded swipe", "side swipe", "down swipe", "long press", "cancel")
FAILURES = ("classify path", "classify release", "classify upward", "classify hold/cancel",
            "pre-dispatch timeout", "busy at dispatch", "input window still intercepts",
            "edge input dropped", "wrong target", "rapid tap collision",
            "stroke too short", "accepted cancelled", "accepted timeout before UP")
FOLD_PEAK_SQUARED = .5625
FOLD_RETURN_SQUARED = .1225


@dataclass(frozen=True)
class Policy:
    version: str
    slop: tuple
    frames: int
    settle: int
    stroke: int
    retries: tuple
    detach_timeout: int
    callback_timeout: int
    margin: int
    detach_from_handler: bool = False
    reattach_frames: int = 0
    reattach_fallback: int = 0


V102 = Policy("1.0.2", (), 2, 32, 48, (32,), 800, 800, 0)
V118 = Policy("1.1.8", (), 1, 0, 24, (), 250, 274, 0)


def touch_path(rng, kind, stress):
    timeout = rng.choice((400, 500, 500, 700))
    if kind == "tap":
        dx = rng.choice((-1, 1)) * rng.lognormvariate(1.55, .63)
        dy = rng.gauss(2.6, 2.9 + .35 * stress)
        points = [(p * dx + rng.gauss(0, .65), p * dy + rng.gauss(0, .6))
                  for p in (.18, .46, .76, 1, rng.uniform(.62, 1.19))]
        elapsed = rng.lognormvariate(4.58, .46)
    elif kind in ("long press", "cancel"):
        points = [(rng.gauss(0, 1.8), rng.gauss(0, 1.8)) for _ in range(5)]
        elapsed = timeout + rng.uniform(0, 550)
    else:
        # Include small strokes near the tap boundary and folds ending near DOWN.
        borderline = rng.random() < (.009 if stress else .006)
        if kind == "up swipe":
            dx, dy = rng.gauss(0, 3), -rng.uniform(8.5 if borderline else 14, 44)
        elif kind == "side swipe":
            dx = rng.choice((-1, 1)) * rng.uniform(10 if borderline else 18, 49)
            dy = rng.gauss(0, 3)
        elif kind == "down swipe":
            dx, dy = rng.gauss(0, 4), rng.uniform(10 if borderline else 16, 44)
        else:
            angle = rng.uniform(0, tau)
            travel = rng.uniform(9 if borderline else 13, 44)
            dx, dy = travel * cos(angle), travel * sin(angle)
        parts = (.2, .6, 1, .4, .07) if kind == "folded swipe" else (.2, .44, .67, .91, 1)
        points = [(dx * part, dy * part) for part in parts]
        elapsed = rng.uniform(74, 320)
    return points, elapsed < timeout


def radial_limits(points, touch_slop, rel, path):
    distances = [hypot(x, y) for x, y in points]
    if rel is None:
        return "classify path" if max(distances) > max(8, touch_slop) else None
    if any(distance > rel and -y >= .7 * abs(x)
           for (x, y), distance in zip(points, distances)):
        return "classify upward"
    if max(distances) > path:
        return "classify path"
    return "classify release" if distances[-1] > rel else None


def classify(gesture, touch_slop, policy):
    points, short = gesture
    if not short:
        return "classify hold/cancel"
    if policy.version == "1.0.2":
        return radial_limits(points, touch_slop, None, None)
    if policy.version == "1.1.8":
        return radial_limits(points, touch_slop, max(8, touch_slop), max(14, touch_slop))

    extra = min(1, max(0, (touch_slop - 8) * .25))
    lateral, up, down, path = (limit + extra for limit in policy.slop)
    down_path = down + path - lateral
    peak = 0
    outside_path = False
    for x, y in points:
        if -y >= .7 * abs(x) and hypot(x, y) > up:
            return "classify upward"
        release_score = (x / lateral) ** 2 + (y / (up if y < 0 else down)) ** 2
        peak = max(peak, release_score)
        if ((x / path) ** 2 + (y / (up if y < 0 else down_path)) ** 2 > 1
                or (peak > FOLD_PEAK_SQUARED and release_score < FOLD_RETURN_SQUARED * peak)):
            outside_path = True
    if outside_path:
        return "classify path"
    return "classify release" if release_score > 1 else None


@dataclass(frozen=True)
class Runtime:
    frames: tuple
    frame_period: float
    removal_sync: float
    relayout_sync: float
    busy_until: float
    busy_attempts: tuple
    inject_delay: float
    minimum_stroke: float
    callback_delay: float
    cancelled: bool
    next_down: float
    next_up: float
    axes: tuple
    unsafe_edge: float


def runtime(rng, profile, density, stress):
    hz, heavy = PROFILES[profile]
    period = 1000 / hz
    pressure = float(heavy) + .6 * stress
    now = rng.uniform(0, period)
    frames = []
    for _ in range(5):
        if rng.random() < .012 + .09 * pressure:
            now += rng.choice((1, 1, 2)) * period
        frames.append(now)
        now += period
    if rng.random() < .001 + .003 * pressure:
        stalled_at = rng.randrange(len(frames))
        stall = rng.uniform(90, 330)
        frames = [time + (stall if index >= stalled_at else 0) for index, time in enumerate(frames)]

    # The first frame issues the remove/relayout. Window-manager work,
    # SurfaceFlinger transactions and InputFlinger publication share this delay.
    compositor = period * rng.uniform(.15, .85) + rng.gammavariate(2, 1.5 + 2.35 * pressure)
    input_publish = rng.gammavariate(2, 1.35 + 2.7 * pressure)
    if rng.random() < .01 + .045 * pressure:
        input_publish += rng.uniform(10, 38 + 14 * pressure)
    removal_sync = compositor + input_publish
    relayout_sync = removal_sync + period * rng.uniform(.25, .85)

    # Physical UP may still be processing. Some trials also see a competing
    # gesture burst or a short synchronous rejection on a specific submission.
    busy_until = rng.uniform(4, 23 + 10 * pressure)
    if rng.random() < .06 + .10 * pressure:
        busy_until += rng.gammavariate(1.9, 21 + 11 * pressure)
    attempts = tuple(rng.random() < .009 + .018 * pressure for _ in range(4))
    inject = rng.uniform(0, min(12, period)) + rng.expovariate(1 / (1.25 + 1.5 * pressure))

    target = rng.choices(("native", "ime", "webview"), weights=(.32, .43, .25))[0]
    if target == "native":
        minimum_stroke = rng.uniform(0, 10 + 8 * pressure)
    else:
        # A target may observe DOWN on a later sampling phase, including 60 Hz
        # rendering on faster displays and occasional skipped application frames.
        app_frame = 1000 / rng.choice((60, 60, 60, hz))
        minimum_stroke = rng.uniform(0, app_frame) + rng.uniform(2, 7 + 5 * pressure)
        if rng.random() < .13 + .15 * pressure:
            minimum_stroke += rng.uniform(.45, 1.2) * app_frame

    callback = rng.gammavariate(2, 2.8 + 3.6 * pressure)
    if rng.random() < .006 + .007 * pressure:
        callback = inf
    elif rng.random() < .02 + .025 * pressure:
        callback += rng.uniform(30, 155 + 35 * pressure)
    next_down = rng.uniform(25, 185) if rng.random() < .14 + .03 * pressure else inf
    next_up = next_down + rng.uniform(23, 60)

    # Per axis, retain the distance to the closest display edge, its direction,
    # and the available room before reaching the neighboring control.
    axes = tuple((rng.uniform(-.5, 5) if rng.random() < edge_chance else rng.uniform(8, 80),
                  rng.choice((-1, 1)), rng.uniform(1.8, 20) * density,
                  rng.uniform(1.8, 20) * density) for edge_chance in (.085, .055))
    return Runtime(tuple(frames), period, removal_sync, relayout_sync, busy_until, attempts, inject,
                   minimum_stroke, callback, rng.random() < .005, next_down, next_up,
                   axes, rng.choice((.01, 1, 2, 2.999)))


def replay(policy, sample, release_delta, observed_dispatch=None):
    first_frame = sample.frames[0]
    if policy.version == "1.0.2":
        dispatch = max(policy.settle, sample.frames[policy.frames - 1])
        window_ready = first_frame + sample.relayout_sync
    elif policy.detach_from_handler:
        # Use a short main-queue turnaround correlated with scheduler load.
        detached = min(first_frame, .35 * sample.inject_delay)
        dispatch = max(detached + policy.settle, sample.frames[policy.frames - 1])
        window_ready = detached + sample.removal_sync
    else:
        dispatch = max(first_frame + policy.settle, sample.frames[policy.frames])
        window_ready = first_frame + sample.removal_sync
    if observed_dispatch is not None:
        dispatch = observed_dispatch

    for attempt, busy in enumerate(sample.busy_attempts):
        if dispatch >= policy.detach_timeout:
            return "pre-dispatch timeout", None, policy.detach_timeout
        if dispatch >= sample.busy_until and not busy:
            break
        if attempt == len(policy.retries):
            return "busy at dispatch", None, dispatch
        dispatch += policy.retries[attempt]

    # From the first accepted submission onward, every outcome is terminal.
    start = dispatch + sample.inject_delay
    end = start + policy.stroke
    if policy.version == "1.0.2":
        deadline = policy.detach_timeout
    else:
        deadline = dispatch + policy.callback_timeout
        if policy.detach_from_handler:
            deadline += policy.stroke
    callback = end + sample.callback_delay
    restored = min(deadline, callback)
    if start < window_ready:
        return "input window still intercepts", None, restored
    for drift, (edge, direction, before, after) in zip(release_delta, sample.axes):
        projected = edge + drift * direction if policy.version == "1.1.8" else edge
        inset = max(projected, policy.margin) if policy.margin else projected
        if inset < sample.unsafe_edge:
            return "edge input dropped", None, restored
        if not -before <= inset - edge <= after:
            return "wrong target", None, restored
    if sample.next_down < end and sample.next_up > start and sample.next_down >= window_ready:
        return "rapid tap collision", None, restored
    if policy.stroke < sample.minimum_stroke:
        return "stroke too short", None, restored
    if sample.cancelled:
        return "accepted cancelled", None, restored
    if end >= deadline:
        return "accepted timeout before UP", None, restored
    if callback < deadline and policy.reattach_frames:
        period = sample.frame_period
        frames_until_restore = floor((callback - first_frame) / period) + policy.reattach_frames
        next_frame = first_frame + frames_until_restore * period
        # Paired scheduling scenarios reuse the longest modeled gap as a stall.
        stall = max(0, max(b - a for a, b in zip(sample.frames, sample.frames[1:])) - period)
        restored = min(next_frame + stall, callback + policy.reattach_fallback)
    return "delivered", end, restored


def trials(seed, per_profile, stress=False):
    rng = Random(seed)
    for profile in range(len(PROFILES)):
        for _ in range(per_profile):
            density = rng.choice((1.5, 2, 2.625, 3, 3.5))
            touch_slop = round(density * max(4, rng.gauss(8, 1.65))) / density
            tap = touch_path(rng, "tap", stress)
            dx, dy = tap[0][-1]
            yield (profile, touch_slop, tap, (dx * density, dy * density),
                   runtime(rng, profile, density, stress),
                   [touch_path(rng, kind, stress) for kind in NEGATIVES])


def percentile(values, quantile):
    return values[ceil(len(values) * quantile) - 1] if values else inf


def tune(tuning):
    base = Policy("1.2.0", (15, 8, 13, 18), 2, 44, 40, (16, 32, 48), 280, 220, 3)
    best = None
    for lateral, up, down, path in product((12, 14, 16), (8, 9, 10), (11, 13, 15), (16, 18, 20)):
        if path <= lateral:
            continue
        policy = replace(base, slop=(lateral, up, down, path))
        accepted = [classify(tap, touch_slop, policy) is None
                    for _, touch_slop, tap, _, _, _ in tuning]
        false = [sum(classify(row[5][i], row[1], policy) is None for row in tuning)
                 for i in range(len(NEGATIVES))]
        if max(false) > .0015 * len(tuning):
            continue
        score = (sum(accepted), -sum(false), -(path + lateral + up + down))
        if best is None or score > best[0]:
            best = score, policy, accepted
    _, base, accepted = best
    counts = Counter(row[0] for row in tuning)
    replay_cases = [(row[0], row[3], row[4]) for row, ok in zip(tuning, accepted) if ok]

    def score_replay(policy):
        successes = Counter()
        latencies, restores = [], []
        for profile, drift, sample in replay_cases:
            _, latency, restored = replay(policy, sample, drift)
            restores.append(restored)
            if latency is not None:
                successes[profile] += 1
                latencies.append(latency)
        mean = sum(successes.values()) / len(tuning)
        worst = min(successes[p] / counts[p] for p in counts)
        latencies.sort()
        restores.sort()
        # Favor delivery across all refresh/load profiles and limit latency.
        score = (.6 * mean + .4 * worst - .0006 * percentile(latencies, .50)
                 - .00045 * percentile(latencies, .95) - .00008 * percentile(restores, .99))
        return score, -policy.detach_timeout, -policy.callback_timeout, -policy.margin

    delays = ((20,), (16, 36), (24, 48), (16, 32, 56), (20, 40, 64))
    timings = (replace(base, frames=f, settle=s, stroke=d, retries=r)
               for f, s, d, r in product((2, 3, 4), (24, 32, 40, 48, 56, 64),
                                          (32, 36, 40, 44, 48, 52), delays))
    best = max(timings, key=score_replay)
    budgets = (replace(best, margin=m, detach_timeout=t, callback_timeout=w)
               for m, t, w in product((1, 2, 3, 4), (180, 220, 260, 300, 360), (140, 180, 220, 260)))
    return max(budgets, key=score_replay)


def java_policy():
    source = Path(__file__).resolve().parents[1] / (
        "app/src/main/java/dev/corner/bloom/TapReplayPolicy.java")
    code = source.read_text()

    def integer(name):
        return int(re.search(rf"\b{name}\s*=\s*(\d+)\s*;", code).group(1))

    classifier = source.with_name("TapClassifier.java").read_text()
    for name, expected in (("FOLD_PEAK_SQUARED", FOLD_PEAK_SQUARED), ("FOLD_RETURN_SQUARED", FOLD_RETURN_SQUARED)):
        actual = float(re.search(rf"\b{name}\s*=\s*([.\d]+)\s*;", classifier).group(1))
        assert actual == expected, f"{name} differs from Java"
    delays = re.search(r"\bREJECTION_DELAYS_MS\s*=\s*\{([^}]+)\}", code)
    return Policy("1.2.0", tuple(integer(axis + "_SLOP_DP") for axis in
                                ("LATERAL", "UPWARD", "DOWNWARD", "PATH")),
                  integer("SETTLE_FRAMES"), integer("MIN_DETACH_SETTLE_MS"), integer("TAP_DURATION_MS"),
                  tuple(map(int, delays.group(1).split(","))), integer("DETACH_TIMEOUT_MS"),
                  integer("CALLBACK_TIMEOUT_MS"), integer("EDGE_MARGIN_PX"), detach_from_handler=True,
                  reattach_frames=integer("REATTACH_GRACE_FRAMES"), reattach_fallback=integer("REATTACH_FALLBACK_MS"))


def report(title, seed, per_profile, policies, stress=False, busy_duration_scale=1):
    counts = [Counter() for _ in policies]
    false = [Counter() for _ in policies]
    profiles = [Counter() for _ in policies]
    latencies = [[] for _ in policies]
    restores = [[] for _ in policies]
    total = 0
    for profile, touch_slop, tap, drift, sample, negatives in trials(seed, per_profile, stress):
        total += 1
        if busy_duration_scale != 1:
            sample = replace(sample, busy_until=sample.busy_until * busy_duration_scale)
        for i, policy in enumerate(policies):
            failure = classify(tap, touch_slop, policy)
            if failure:
                counts[i][failure] += 1
            else:
                outcome, latency, restored = replay(policy, sample, drift)
                counts[i][outcome] += 1
                restores[i].append(restored)
                if latency is not None:
                    latencies[i].append(latency)
                    profiles[i][profile] += 1
            false[i].update(kind for kind, gesture in zip(NEGATIVES, negatives)
                            if classify(gesture, touch_slop, policy) is None)

    print(f"\n{title}, seed {seed}: {total:,} taps and {total * len(NEGATIVES):,} negatives")
    print(f"{'Metric':33} {'1.0.2':>10} {'1.1.8':>10} {'1.2.0':>10}")

    def line(metric, values, fmt):
        print(f"{metric:33} " + " ".join(format(value, fmt).rjust(10) for value in values))

    for outcome in ("delivered", *FAILURES):
        line(outcome, (version[outcome] / total for version in counts), ".2%")
    for values, title, q in ((latencies, "delivery P50 (ms)", .50), (latencies, "delivery P95 (ms)", .95),
                             (restores, "restore P99 (ms)", .99)):
        line(title, (percentile(sorted(version), q) for version in values), ".1f")
    for profile, (hz, heavy) in enumerate(PROFILES):
        line(f"{hz} Hz {'high' if heavy else 'normal'} load",
             (version[profile] / per_profile for version in profiles), ".2%")
    for kind in NEGATIVES:
        line(f"false accept / {kind}", (version[kind] / total for version in false), ".3%")
    line("false accept / all", (sum(version.values()) / (total * len(NEGATIVES)) for version in false), ".3%")

    assert all(sum(version.values()) == total for version in counts)
    assert all(profiles[2][p] > max(profiles[1][p], profiles[0][p]) for p in range(len(PROFILES)))
    assert sum(false[2].values()) / (total * len(NEGATIVES)) < .001
    assert max(false[2].values(), default=0) / total < .0025


def report_journal(path, production):
    with path.open(encoding="utf-8") as log:
        rows = sorted((json.loads(line) for line in log if line.strip()), key=lambda row: row["time_ms"])
    completed = []
    for index, row in enumerate(rows):
        if row["result"] == "系统已完成补点手势":
            next_row = rows[index + 1] if index + 1 < len(rows) else None
            completed.append((row, next_row))
    if not completed:
        raise ValueError("No completed 1.1.8 replay records in the TapJournal export")

    print(f"\nTapJournal replay: {len(rows):,} logged gestures, {len(completed):,} completed callbacks")
    configurations = Counter((row["width_px"], row["height_px"], row["density"],
                              row["system_slop_px"], row["long_press_ms"]) for row in rows)
    for (width, height, density, slop, long_press), count in configurations.most_common():
        print(f"  {width}x{height}, density {density:g}, slop {slop}px, long press {long_press}ms ({count} rows)")
    durations = sorted(row["duration_ms"] for row, _ in completed)
    dispatches = [row["replay_delay_ms"] for row, _ in completed]
    print(f"  Observed physical press P50/P75/P90: {median(durations):g}/"
          f"{percentile(durations, .75):g}/{percentile(durations, .90):g}ms")
    print(f"  Observed dispatch median: {median(dispatches):g}ms, "
          f"{sum(delay < 30 for delay in dispatches) / len(dispatches):.1%} under 30ms")
    print("  Model conditions on accepted gestures. The log records callbacks and rounded endpoints.")
    print("  Refresh rate, detach publication, app response and target boundaries are modeled.")

    rng = Random(12642780)
    repeats = 32
    counts = [Counter(), Counter()]
    delivered = [[], []]
    restores = [[], []]
    overlap = [0, 0]
    profile_delivery = [Counter(), Counter()]
    for profile in range(len(PROFILES)):
        for row, next_row in completed:
            density = row["density"]
            starts = row["start_x"], row["start_y"]
            spans = row["width_px"], row["height_px"]
            drift = row["last_x"] - starts[0], row["last_y"] - starts[1]
            dispatch = row["replay_delay_ms"]
            baseline = replace(V118, stroke=row["replay_stroke_ms"])
            callback_overhead = max(0, row["replay_total_ms"] - dispatch - baseline.stroke)
            next_down, next_up = inf, inf
            if next_row is not None:
                since_up = next_row["time_ms"] - row["time_ms"] - row["duration_ms"]
                if since_up >= 0:
                    next_down, next_up = since_up, since_up + next_row["duration_ms"]

            for _ in range(repeats):
                sample = runtime(rng, profile, density, stress=False)
                old_detach = max(0, dispatch - sample.frame_period)
                old_frames = tuple(old_detach + frame - sample.frames[0] for frame in sample.frames)
                axes = tuple((min(start, span - start), 1 if start <= span / 2 else -1, before, after)
                             for start, span, (_, _, before, after) in zip(starts, spans, sample.axes))
                inject = min(sample.inject_delay, callback_overhead)
                sample = replace(sample, axes=axes, busy_until=0, busy_attempts=(False,), cancelled=False,
                                 inject_delay=inject, callback_delay=callback_overhead - inject,
                                 next_down=next_down, next_up=next_up)
                old_sample = replace(sample, frames=old_frames)
                # A proxy for pending target-side work after synthetic UP.
                target_up_delay = rng.uniform(0, 1000 / 60)
                for version, (policy, timeline, recorded) in enumerate(
                        ((baseline, old_sample, dispatch), (production, sample, None))):
                    result, end, restore = replay(policy, timeline, drift, observed_dispatch=recorded)
                    counts[version][result] += 1
                    if end is not None:
                        delivered[version].append(end)
                        restores[version].append(restore)
                        profile_delivery[version][profile] += 1
                        overlap[version] += restore < end + target_up_delay

    per_profile = len(completed) * repeats
    total = per_profile * len(PROFILES)
    print(f"  {total:,} paired scheduling scenarios from the logged taps")
    print(f"{'Modeled metric':33} {'1.1.8':>10} {'1.2.0':>10}")

    def line(metric, values, fmt):
        print(f"{metric:33} " + " ".join(format(value, fmt).rjust(10) for value in values))

    for outcome in ("delivered", *FAILURES):
        if any(count[outcome] for count in counts):
            line(outcome, (count[outcome] / total for count in counts), ".2%")
    for values, name, q in ((delivered, "delivery P50 (ms)", .50), (delivered, "delivery P95 (ms)", .95),
                             (restores, "reattach P50 (ms)", .50), (restores, "reattach P95 (ms)", .95)):
        line(name, (percentile(sorted(version), q) for version in values), ".1f")
    line("target UP / reattach overlap", (count / len(rows) if rows else 0
                                          for count, rows in zip(overlap, delivered)), ".2%")
    for profile, (hz, heavy) in enumerate(PROFILES):
        line(f"{hz} Hz {'high' if heavy else 'normal'} load",
             (version[profile] / per_profile for version in profile_delivery), ".2%")
    assert all(sum(count.values()) == total for count in counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal", type=Path, help="Optional 1.1.8 TapJournal JSONL export to replay")
    args = parser.parse_args()
    tune_seeds = (12020, 12021)
    tuning = [row for seed, stress in zip(tune_seeds, (False, True)) for row in trials(seed, 220, stress)]
    print(f"Synthetic model. Tuning seeds {tune_seeds}, {len(tuning):,} paired tap trials.", flush=True)
    selected = tune(tuning)
    print(f"Synthetic scan pick {selected}", flush=True)
    production = java_policy()
    expected = replace(selected, settle=56, stroke=48, detach_from_handler=True,
                       reattach_frames=1, reattach_fallback=64)
    assert expected == production, f"Production differs from the journal-adjusted policy: {production}"
    print(f"Journal-adjusted production {production}", flush=True)
    policies = V102, V118, production
    report("Held-out validation", 318341, 12500, policies)
    report("Heavier-load sensitivity", 832669, 3000, policies, stress=True)
    report("Short contention sensitivity (35% of modeled busy duration)", 541931, 3000,
           policies, busy_duration_scale=.35)
    if args.journal:
        report_journal(args.journal, production)
    print("\nPASS: production parameters verified and modeled delivery improved in all synthetic profiles.")


if __name__ == "__main__":
    main()
