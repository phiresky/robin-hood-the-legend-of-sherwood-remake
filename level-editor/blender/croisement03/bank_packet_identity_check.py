"""Static placement-identity checks across initial and reload browser phases."""
import json
import re
from pathlib import Path


def check_phase(text, name):
    lookups = re.findall(r'\.groupViews\.get\(([^)]+)\)', text)
    assert lookups, f'{name}: no placed-model inspection'
    assert all(arg.strip() == 'groupId' for arg in lookups), f'{name}: group view must use placement identity'
    assert re.search(r'\bgroupId\s*=\s*pin\.placement_id\b', text), f'{name}: placement identity not pinned'
    # Asset-source records intentionally use asset IDs; only placement APIs
    # and the group-selection contract must reject that identity.
    assert not re.search(r'\.group\s*===\s*id\b|\.groups\.find\([^;\n]*?\.id\s*===\s*id\b|selection\(\)\?\.id\s*===\s*id\b', text), f'{name}: asset identity used as placement'
    return len(lookups)


def check_packet(packet):
    packet = Path(packet)
    cfg = json.loads((packet / 'config.json').read_text())
    placement_ids = [pin['placement_id'] for pin in cfg['assets'].values()]
    assert len(placement_ids) == len(set(placement_ids)) == 7
    assert all(aid != pin['placement_id'] for aid, pin in cfg['assets'].items())
    counts = {name: check_phase((packet / name).read_text(), name) for name in ['check.js', 'reload-check.js']}
    main = (packet / 'check.js').read_text()
    reload = (packet / 'reload-check.js').read_text()
    # Identity repair must preserve the substantive checks in both phases.
    for label in ['Exact installed triangles ', 'Group selected by UI ', 'Stored placement ', 'Inserted exact parts ']:
        assert label in main, label
    for label in ['Reload exact ', 'Reload triangles ', 'Reload bank part (normalised) ', 'Reload fetched installed model ']:
        assert label in reload, label
    assert "p.id===pin.placement_id" in main
    return counts


if __name__ == '__main__':
    import sys
    print(json.dumps({'status': 'PASS', 'phase_lookups': check_packet(sys.argv[1])}))
