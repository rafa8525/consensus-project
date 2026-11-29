"""Research-only request compiler; deliberately no live transport or credential access."""
from urllib.parse import urlencode
from datetime import date,timedelta
from gateway import Gateway
PAGE='00000000-0000-4000-8000-000000000001'
SCOPES={'calendar':'https://www.googleapis.com/auth/calendar.events.owned.readonly','bills':'https://www.googleapis.com/auth/gmail.readonly','packages':'https://www.googleapis.com/auth/gmail.readonly','policy':'notion:read_content'}

def compile_read(op,day):
    if type(day) is not date or op not in SCOPES: raise ValueError('unsupported request')
    if op=='policy':
        url=f'https://api.notion.com/v1/blocks/{PAGE}/children?page_size=50'
    elif op=='calendar':
        from datetime import datetime,time
        from zoneinfo import ZoneInfo
        tz=ZoneInfo('America/Los_Angeles')
        start=datetime.combine(day,time.min,tz).isoformat(); end=datetime.combine(day+timedelta(days=1),time.min,tz).isoformat()
        url='https://www.googleapis.com/calendar/v3/calendars/primary/events?'+urlencode(dict(timeMin=start,timeMax=end,singleEvents='true',showDeleted='false',maxResults=50,fields='items(status),nextPageToken'))
    else:
        terms={'bills':'{subject:statement subject:"payment due" subject:"bill ready"}','packages':'{subject:shipped subject:delivered subject:delivery}'}
        q=f'in:inbox after:{(day-timedelta(days=4)).strftime("%Y/%m/%d")} before:{(day+timedelta(days=1)).strftime("%Y/%m/%d")} {terms[op]} -category:promotions'
        url='https://gmail.googleapis.com/gmail/v1/users/me/messages?'+urlencode(dict(q=q,maxResults=50,fields='messages(id),nextPageToken'))
    return dict(method='GET',url=url,scope=SCOPES[op])

def sanitize(op,body):
    if type(body) is not dict or 'error' in body: raise ValueError('invalid provider response')
    if op=='policy':
        if body.get('has_more') is not False or type(body.get('results')) is not list: raise ValueError('incomplete policy')
        lines=[]
        for b in body['results']:
            if b.get('has_children'): raise ValueError('nested policy unsupported')
            for t in b.get(b.get('type'),{}).get('rich_text',[]): lines.append(t.get('plain_text',''))
        s=' '.join(lines)
        return dict(roadmap_present='OpenClaw functional parity' in s,bounded_policy_present='No additional spending, new schedules, production changes or independent agent activation' in s,single_prompt_protocol_present='Single-prompt operating protocol' in s)
    if op not in ('calendar','bills','packages'): raise ValueError('unknown operation')
    key='items' if op=='calendar' else 'messages'
    rows=body.get(key,[])
    if type(rows) is not list or len(rows)>50 or any(type(r) is not dict for r in rows): raise ValueError('invalid rows')
    if op=='calendar' and any(r.get('status') not in ('confirmed','tentative','cancelled') for r in rows): raise ValueError('unknown event state')
    return dict(count=sum(r.get('status')!='cancelled' for r in rows) if op=='calendar' else len(rows),more=bool(body.get('nextPageToken')))

def run_fixture(path,day,observed,transport):
    """Only exact fixture transport accepted; no live activation switch."""
    if type(transport) is not FixtureTransport: raise PermissionError('live transport not authorized')
    g=Gateway(path)
    try:
        while (req:=g.next()) is not None:
            op=req['operation']; g.accept(req,sanitize(op,transport.read(op,compile_read(op,day))))
        return g.finish(observed)
    finally:g.close()

class FixtureTransport:
    def __init__(self,fixtures):self.fixtures=fixtures;self.calls=[]
    def read(self,op,request):
        self.calls.append(op);return self.fixtures[op]
