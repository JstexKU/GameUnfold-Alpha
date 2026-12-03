from copy import deepcopy

import pytest

from gameunfold.runners.adaptive import advise, load_hint


@pytest.fixture
def comparison():
    return {
        'adaptive_evidence_version': 1, 'comparable': True, 'issues': [],
        'a': {'configuration': {'fps_limit': None}},
        'b': {'configuration': {'fps_limit': None}},
        'changes': {'runner': ['/a', '/b']},
        'metrics': [
            {'label': 'FPS mean', 'a': 60, 'b': 75, 'delta': 15},
            {'label': 'Frame time P99 (ms)', 'a': 20, 'b': 15, 'delta': -5},
        ],
    }


def test_retest_either_side(comparison):
    assert advise(comparison).candidate == 'B'
    for row in comparison['metrics']:
        row['a'], row['b'] = row['b'], row['a']
        row['delta'] *= -1
    assert advise(comparison).candidate == 'A'


@pytest.mark.parametrize('field,value,reason', [
    ('adaptive_evidence_version', None, 'legacy'),
    ('comparable', False, 'quality'),
    ('issues', ['unknown_context:gpu'], 'quality'),
    ('changes', {}, 'variables'),
    ('changes', {'runner': [], 'gamemode': []}, 'variables'),
    ('changes', {'signature': []}, 'variables'),
    ('metrics', [], 'metrics'),
])
def test_reject_unsupported_evidence(comparison, field, value, reason):
    comparison[field] = value
    assert advise(comparison).reason == reason
    assert advise(comparison).candidate is None


def test_cap_and_unknown_cap(comparison):
    comparison['b']['configuration']['fps_limit'] = 60
    assert advise(comparison).reason == 'cap'
    comparison['b']['configuration'].clear()
    assert advise(comparison).reason == 'cap'


@pytest.mark.parametrize('setting', ['gamemode', 'profile'])
def test_supported_setting_group(comparison, setting):
    comparison['changes'] = {setting: ['a', 'b']}
    if setting == 'profile':
        comparison['changes']['effective_mode'] = ['custom', 'performance']
        comparison['changes']['gamemode'] = [False, True]
    assert advise(comparison).setting == setting


@pytest.mark.parametrize('value', [20, 25, 19.5])
def test_tradeoff_or_small_gain(comparison, value):
    comparison['metrics'][1]['b'] = value
    assert advise(comparison).reason == 'inconclusive'


@pytest.mark.parametrize('value', [None, 0, float('nan'), float('inf'), True])
def test_invalid_measurement(comparison, value):
    comparison['metrics'][0]['b'] = value
    assert advise(comparison).reason == 'metrics'


def test_advice_does_not_modify_input(comparison):
    before = deepcopy(comparison)
    advise(comparison)
    assert comparison == before


@pytest.mark.parametrize('gpu,cpu,hint', [
    (97, 55, 'high_gpu'), (60, 95, 'high_cpu'), (70, 55, 'no_pattern'),
    (0, 95, 'unknown_load'), (99, 0, 'unknown_load'), (99, 95, 'no_pattern'),
])
def test_load_patterns(gpu, cpu, hint):
    record = {'samples': 100, 'stats': {
        'gpu_load': {'mean': gpu, 'count': 100},
        'cpu_load': {'mean': cpu, 'count': 100},
    }}
    assert load_hint(record, [], None) == hint
    assert load_hint(record, ['short'], None) == 'quality'
    assert load_hint(record, [], 60) == 'cap'
    record['stats']['gpu_load']['count'] = 94
    assert load_hint(record, [], None) == 'unknown_load'


def test_fresh_dataclass_tuple_issues(comparison):
    comparison['issues'] = ()
    assert advise(comparison).candidate == 'B'
