from contextlib import ExitStack
import ctypes as ct
def systemTimes():
 a,b,c=ct.c_ulonglong(),ct.c_ulonglong(),ct.c_ulonglong()
 assert ct.windll.kernel32.GetSystemTimes(ct.byref(a),ct.byref(b),ct.byref(c))
 return a.value,b.value+c.value
def cpu(before):
 ia,ta=before
 ib,tb=systemTimes()
 return round(100-100*(ib-ia)/max(1,tb-ta),1)
def monitor(q):
 cdp=q.context.new_cdp_session(q)
 urls,codes={},{}
 cdp.send('Network.enable')
 cdp.on('Network.requestWillBeSent',lambda x: urls.update({x['requestId']:x['request']['url'].split('/')[-1]}) if '/assets/' in x['request']['url'] else None)
 cdp.on('Network.responseReceivedExtraInfo',lambda x: codes.update({x['requestId']:x['statusCode']}))
 return cdp,urls,codes
def context(browser1,direct,normal=False):
 ctx=browser1.new_context(viewport=dict(width=1366,height=768),device_scale_factor=1,reduced_motion='no-preference' if normal else 'reduce',color_scheme='light')
 ctx.add_cookies(owner.context.cookies(B))
 q=ctx.new_page()
 q.set_default_timeout(24000)
 q.bring_to_front()
 if direct:q.add_init_script(read(LIB/'direct.js'))
 return ctx,q
def validate(item):
 s=item['changes'][-1]
 assert s['previous']!=s['pressed'] and s['pressed']==[s['target']] and s['event']<=s['draw']<=s['evidence']<=s['frame1']<=s['frame2']
 assert s['old']!=s['material']
 s.update(proxy=s['frame2']-s['event'],action=s['down']-s['armed'],eventToDraw=s['draw']-s['event'],eventToEvidence=s['evidence']-s['event'])
 return s
def complete(q):
 return q.evaluate("""async()=>{await Promise.race([window.changed,new Promise((_,reject)=>setTimeout(()=>reject('no synchronized selection'),4000))]);return timing}""")
def session(tag):
 return browser if tag=='swift' else accelerated
def hosts(stack):
 return {'A':B,'B':stack.enter_context(vite(p,build,True)),'R':stack.enter_context(vite(p,build,True)),'C':stack.enter_context(vite(p,Cpath,True)),'D':stack.enter_context(vite(p,Cpath,True))}
def items(name):
 path1=E/(name+'.jsonl')
 return list(map(json.loads,read(path1).splitlines())) if path1.exists() else []
