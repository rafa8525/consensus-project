"""In-process HTTP contract only. Fixture tokens; never expose on a network."""
import json,re
class Transport:
    def __init__(self,gateway): self.gateway=gateway
    def request(self,method,path,authorization,body=b''):
        def reply(status,data): return status,{'Cache-Control':'no-store','Content-Type':'application/json'},data
        if type(authorization) is not str or not authorization.startswith('Bearer '): return reply(401,{'error':'unauthorized'})
        token=authorization[7:]
        try:
            self.gateway.authenticate(token)
            if type(body) is not bytes or len(body)>4096: return reply(413,{'error':'body limit'})
            if method=='POST' and path=='/tasks':
                def unique(pairs):
                    d={}
                    for k,v in pairs:
                        if k in d: raise ValueError('duplicate')
                        d[k]=v
                    return d
                data=json.loads(body,object_pairs_hook=unique)
                if type(data) is not dict or set(data)!={'id','objective'} or any(type(v) is not str for v in data.values()): raise ValueError('schema')
                state=self.gateway.submit(token,data['id'],data['objective'])
                return reply({'denied':403,'stopped':409,'capacity':429}.get(state,200),{'state':state})
            if method=='GET' and re.fullmatch(r'/tasks/[a-zA-Z0-9_-]{1,64}',path) and not body:
                return reply(200,self.gateway.status(token,path[7:]))
            return reply(404,{'error':'not found'})
        except PermissionError: return reply(403,{'error':'denied'})
        except (ValueError,TypeError,RecursionError): return reply(400,{'error':'invalid request'})
