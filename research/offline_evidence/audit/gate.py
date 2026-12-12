"""Offline health evidence validator. Never executes a repair."""
import json, sys
from datetime import datetime, timezone
from pathlib import Path

IDS = tuple(f'ACS-{n:02}' for n in range(1,6))
def stamp(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None: raise ValueError('timezone required')
    return d

def inspect(report, now):
    generated=stamp(report['generated_at_utc'])
    if not 0 <= (now-generated).total_seconds() <= 129600:
        raise ValueError('snapshot outside 36h window')
    results={}
    for name in IDS:
        a=report['agents'].get(name,{})
        try:
            executed=stamp(a['last_execution_utc'])
            limit=a['stale_after_seconds']
            if type(limit) not in (int,float) or not 0 < limit <= 129600:
                raise ValueError()
            if executed>generated or (now-executed).total_seconds()>limit:
                results[name]='invalid time or stale'
            elif a['verified'] is not True or a['status']!='current' or a['health_status'] not in ('healthy','ok'):
                results[name]='unhealthy or unverified'
            else: results[name]='current'
        except (KeyError,ValueError,TypeError,AttributeError):
            results[name]='missing or invalid'
    return results

def strict(pairs):
    result={}
    for k,v in pairs:
        if k in result: raise ValueError('duplicate key')
        result[k]=v
    return result

if __name__=='__main__':
    try:
        report=json.loads(Path(sys.argv[1]).read_text(),object_pairs_hook=strict)
        result=inspect(report,datetime.now(timezone.utc))
    except (ValueError,OSError,KeyError,AttributeError,TypeError,IndexError,OverflowError):
        sys.exit('Invalid or stale evidence')
    print(json.dumps(result))
    sys.exit(0 if all(x=='current' for x in result.values()) else 2)
