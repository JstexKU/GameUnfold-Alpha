"""Conservative, read-only suggestions from local performance evidence."""
import math
from dataclasses import dataclass

EVIDENCE_VERSION = 1
MIN_GAIN = 0.05


@dataclass(frozen=True)
class Advice:
    reason: str
    candidate: str | None = None
    setting: str | None = None


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def pair(result, label):
    rows = [row for row in result['metrics'] if row['label'] == label]
    if len(rows) != 1:
        return None
    row = rows[0]
    values = row.get('a'), row.get('b')
    if not all(finite(v) and v > 0 for v in values) or not finite(row.get('delta')):
        return None
    return values


def advise(result):
    """A single pair can nominate a retest, not a winner or a settings change."""
    if result.get('adaptive_evidence_version') != EVIDENCE_VERSION:
        return Advice('legacy')
    if result.get('comparable') is not True or result.get('issues') not in ([], ()):
        return Advice('quality')
    a, b = (result[side]['configuration'] for side in ('a', 'b'))
    if any('fps_limit' not in c or c['fps_limit'] is not None for c in (a, b)):
        return Advice('cap')
    changes = set(result['changes'])
    if changes == {'runner'}:
        setting = 'runner'
    elif changes == {'gamemode'}:
        setting = 'gamemode'
    elif 'profile' in changes and changes <= {'profile', 'effective_mode', 'gamemode'}:
        setting = 'profile'
    else:
        return Advice('variables')
    fps = pair(result, 'FPS mean')
    frame = pair(result, 'Frame time P99 (ms)')
    if fps is None or frame is None:
        return Advice('metrics')
    for candidate, new, old in (('B', 1, 0), ('A', 0, 1)):
        if (fps[new] >= fps[old] * (1 + MIN_GAIN)
                and frame[new] <= frame[old] * (1 - MIN_GAIN)):
            return Advice('retest', candidate, setting)
    return Advice('inconclusive')


def load_hint(record, issues, cap):
    """Report load patterns, not a diagnosis of a CPU/GPU bottleneck."""
    if issues:
        return 'quality'
    if cap is not None:
        return 'cap'
    values = []
    for key in ('gpu_load', 'cpu_load'):
        data = record['stats'].get(key, {})
        count, mean = data.get('count'), data.get('mean')
        if not finite(count) or count < 0.95 * record['samples']:
            return 'unknown_load'
        if not finite(mean) or not 0 < mean <= 100:
            return 'unknown_load'
        values.append(mean)
    gpu, cpu = values
    if gpu >= 95 and cpu < 85:
        return 'high_gpu'
    if cpu >= 90 and gpu < 80:
        return 'high_cpu'
    return 'no_pattern'
