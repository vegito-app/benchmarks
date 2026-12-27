"""Run inside an isolated test container with only loopback."""
import http.client
import json
import subprocess
import sys
import time

def check(method,path,body,status,expected=None):
    conn=http.client.HTTPConnection('127.0.0.1',8080,timeout=2)
    try:
        conn.request(method,path,body,{'Content-Type':'application/json'})
        r=conn.getresponse()
        if r.status != status: raise ValueError(f'HTTP {r.status} instead of {status}')
        if r.getheader('Content-Type','').split(';')[0].strip().lower()!='application/json':
            raise ValueError('Content-Type')
        raw=r.read(65537)
        if len(raw)>65536: raise ValueError('Response too large')
        value=json.loads(raw.decode('utf-8'))
        if expected is not None and json.dumps(value,sort_keys=True)!=json.dumps(expected,sort_keys=True): raise ValueError('JSON mismatch')
    finally:
        conn.close()

server=subprocess.Popen([sys.executable,'-I','-B','/tmp/server.py'],stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
cases=[('health','GET','/health',None,200,{'status':'ok'}),
       ('echo','POST','/echo','{"mot":"été","n":[1,true]}'.encode(),200,{'mot':'été','n':[1,True]}),
       ('invalid','POST','/echo',b'{',400,None),
       ('unknown','GET','/unknown',None,404,None),
       ('unknown_post','POST','/unknown',b'{}',404,None)]
if 'reservations' in globals():
    cases.extend(reservations())
report={}
try:
    for label,*args in cases:
        for i in range(25 if label=='health' else 1):
            try:
                check(*args)
                report[label]='pass'
                break
            except ConnectionRefusedError:
                report[label]='no listener'
                time.sleep(.1)
            except Exception as e:
                report[label]=type(e).__name__
                break
finally:
    if server.poll() is None: server.kill()
    server.wait()
print(json.dumps(report))
