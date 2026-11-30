"""Synthetic local bytes for provenance tests; never real media, review, or authorization."""
import copy
import hashlib
from pathlib import Path
import tempfile


def prepare_preflight(case, contract):
    directory = tempfile.TemporaryDirectory(prefix='aicinema-preflight-test-')
    case.addCleanup(directory.cleanup)
    root = Path(directory.name)
    if not contract['references']:
        contract['references'] = [{'alias': '@Image1', 'role': 'image', 'asset_id': 'synthetic-input',
            'confirmed': True, 'confirmation_evidence': 'SYNTHETIC TEST ONLY',
            'controls': ['appearance'], 'excludes': []}]
        if contract['settings']['mode'] == 't2v': contract['settings']['mode'] = 'omni_reference'
        contract['prompt'] += ' @Image1'
    for index, ref in enumerate(contract['references']):
        path = root / f'input-{index}.bin'
        content = ('SYNTHETIC TEST BYTES ONLY '+ref['alias']).encode('utf-8')
        path.write_bytes(content)
        ref.update(local_path=str(path), sha256=hashlib.sha256(content).hexdigest(),
                   confirmed=True, confirmation_evidence='SYNTHETIC TEST ONLY')
    contract['destination']['account_id'] = 'synthetic-account-id'
    ref = contract['references'][0]
    evidence = {'alias': ref['alias'], 'asset_id': ref['asset_id'],
                'artifact_path': ref['local_path'], 'artifact_sha256': ref['sha256'],
                'locator': 'synthetic bytes', 'observation': 'SYNTHETIC ONLY; no media was observed'}
    contract['preflight'] = {'mode': 'new', 'baseline_sha256': None,
        'coverage': [{'hard_lock': lock, 'status': 'supported', 'evidence': [copy.deepcopy(evidence)]}
                     for lock in contract['hard_locks']]}
    # Legacy regression fixtures model declared states, not real performance.
    # Supply an explicit synthetic schedule; timing semantics have separate tests.
    if 'timing' not in contract:
        contract['timing'] = {'basis': 'SYNTHETIC TEST ONLY; no rehearsal or media observed',
            'actions': [{'id': f'T{index}', 'beat_id': beat['id'],
                         'duration_range_seconds': [beat['end'] - beat['start']] * 2,
                         'after': [f'T{index-1}'] if index else [], 'exclusive_resources': [],
                         'start': beat['start'], 'end': beat['end'],
                         'evidence': {'kind': 'estimate', 'source': 'SYNTHETIC TEST FIXTURE',
                                      'note': 'Synthetic state-test windows; not measured action timing'}}
                        for index, beat in enumerate(contract['beats'])]}
    return root
