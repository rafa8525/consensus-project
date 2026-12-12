"""Independent fixture gate. Only validates an explicitly defined roster."""
from adapter import ROLES, ALLOWED

def check(roster, action, report):
    ids = tuple(roster)
    if not ids or len(ids) != len(set(ids)) or not set(ids) <= ROLES.keys():
        raise ValueError('invalid roster')
    if action not in ALLOWED:
        raise PermissionError(action)
    expected = {(rid, action) for rid in ids}
    results = report.get('results')
    if not isinstance(results, dict) or set(results) != expected:
        raise ValueError('coverage mismatch')
    if report.get('live_complete') is not False:
        raise ValueError('unsupported live claim')
    if report.get('fixture_complete') is not True or any(
            x not in ('verified_fixture','reused') for x in results.values()):
        raise ValueError('incomplete report')
    return dict(roles=len(ids), fresh=sum(x=='verified_fixture' for x in results.values()),
                reused=sum(x=='reused' for x in results.values()), live_verified=0)
