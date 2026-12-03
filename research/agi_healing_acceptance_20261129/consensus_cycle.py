"""Isolated adapter for the Consensus MCL run_group/run_module contract.
No production modules, background loop, network or credentials.
"""
from coordinator import Coordinator

class TransientReadError(Exception): pass

def run_cycle(path, *, occurrence, plan, allowed, now, readers):
    """Run one bounded synthetic cycle; readers are trusted fixture callbacks."""
    with Coordinator(path, occurrence=occurrence, plan=plan, allowed=allowed,
                     now=now, mode='synthetic') as c:
        for _ in range(6):
            request=c.next()
            if request is None:
                return c.finish()
            source=request['source']
            if source not in readers: raise PermissionError('reader unavailable')
            try:
                value=readers[source]()
            except TransientReadError:
                c.fail(request)
                continue
            c.accept(request, value)
        if c.next() is None:
            return c.finish()
        raise RuntimeError('cycle budget exhausted')
