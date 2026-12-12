"""Read a trusted JSON list in publication order. Evaluate sampled coverage only."""
from datetime import datetime, timedelta, timezone
import json,sys
from pathlib import Path
from gate import IDS, inspect, stamp, strict

def evaluate(reports,now):
    if not reports: raise ValueError('no evidence')
    first=stamp(reports[0]['generated_at_utc'])
    previous=None
    failures=dict.fromkeys(IDS,0)
    gaps=0
    for report in reports:
        at=stamp(report['generated_at_utc'])
        if at>now or (previous and at<=previous):
            raise ValueError('future or non-increasing snapshot')
        if previous and at-previous>timedelta(hours=24): gaps+=1
        for agent,status in inspect(report,at).items():
            failures[agent]+=int(status!='current')
        previous=at
    current=inspect(reports[-1],now)
    span=previous-first
    return dict(samples=len(reports),span_seconds=span.total_seconds(),gaps=gaps,
                noncurrent=failures,sampled_week_ok=bool(
                    span>=timedelta(days=7) and not gaps and not any(failures.values())
                    and now-previous<=timedelta(hours=24)
                    and all(v=='current' for v in current.values())))

if __name__=='__main__':
    try:
        reports=json.loads(Path(sys.argv[1]).read_text(),object_pairs_hook=strict)
        result=evaluate(reports,datetime.now(timezone.utc))
    except (ValueError,TypeError,KeyError,OSError,IndexError,AttributeError,OverflowError):
        sys.exit('Missing, stale or invalid evidence')
    print(json.dumps(result))
    sys.exit(0 if result['sampled_week_ok'] else 2)
