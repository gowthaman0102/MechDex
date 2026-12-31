viewer=account()
grant(viewer,'viewer')
empty=api(owner,"/projects","POST",201,data={"name":"Empty project","minimum":100})["id"]
m=model()
part,ob=uid(),uid()
def design(y):return assembly([(part,box(200)),(ob,box(100,y,5,20,10,10))])
r=upload(m,design(5))
k=r['id']
rule(m)
spec(k,'installation',r['parts'][0]['id'],direction=[1,0,0],travel=200,from_destination=True)
blocked=bundle(k,True)
designate(m)
submit(rev,blocked,'request_changes',200)
new=bundle(upload(m,design(30),k)['id'])
app=submit(rev,new,'approve',200)
submit(rev,new,'reject',200,app['id'])
log('history prepared')
eligiblemodel=model()
eligible=bundle(upload(eligiblemodel,110)['id'])
designate(eligiblemodel)
api(owner,root,"PATCH",data={"minimum":100})
phys=model()
a=upload(phys,65,minimum=100)
first=bundle(a['id'])
second=bundle(upload(phys,110,a['id'],100)['id'])
api(owner,root,"PATCH",data={"minimum":60})
changed=bundle(a['id'],True)
eligible=bundle(eligible['revision_id'],True)
log('static pairs prepared')
api(owner,root,'PATCH',data={'minimum':100})
fixtures={}
exec(frag(682,721)+'\n    fixtures[n]=result')
approvedbundle=new
exec(frag(746,761))
new=approvedbundle
log('fixtures confirmed, incomplete dashboard, static revisions and two decisions')
anon=browser.new_context().new_page()
def info(q):
 return q.evaluate("""()=>{let $=s=>document.querySelector(s),r=e=>e&&['x','y','width','height'].map(k=>Math.round(e.getBoundingClientRect()[k])),c='body,header,main,.updates,.metrics,section,button,a,label,input,select,.comparison .scroll,.comparison table,canvas,.readout,dialog[open],:focus';return {zoom:devicePixelRatio,scroll:scrollY,width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,focus:document.activeElement.tagName,rect:Object.fromEntries(c.split(',').map(s=>[s,r($(s))])),styles:Object.fromEntries(c.split(',').filter(s=>$(s)).map(s=>{let z=getComputedStyle($(s));return[s,[z.color,z.backgroundColor,z.fontFamily,z.fontSize,z.fontVariantNumeric,z.padding,z.gap,z.borderColor,z.outline,z.transitionDuration]]})),small:[...document.querySelectorAll('a,button,input,select,summary')].filter(e=>e.offsetHeight&&Math.min(e.offsetWidth,e.offsetHeight)<24).length}}""")
def lens(b):
 return path(b).split('?')[0]+'?inspect=1&bundle='+b['id']
def motion(b):
 x=b['snapshot']['motions'][0]
 return lens(b)+'&motion='+x['id']+'&obstacle='+next(y['obstacle_id'] for y in x['obstacles'] if y['role']=='obstacle')
def visit(q,link,sel):
 q.goto(base+'/#'+link)
 q.locator(sel).first.wait_for(timeout=35000)
 q.evaluate('document.fonts.ready')

eligible=bundle(eligible['revision_id'],True)
B=compiled
Cpath=build
from PIL import Image
from io import BytesIO
import base64,hashlib
flags=['--use-gl=angle','--use-angle=swiftshader']
def nativezoom(headed=False):
 ctx=pw.chromium.launch_persistent_context('',viewport=dict(width=1366,height=768),headless=not headed,executable_path=os.environ['MECHDEX_CHROMIUM'],args=flags)
 ctx.add_cookies(eng.context.cookies(devbase))
 z=ctx.new_page()
 z.goto('chrome://settings/appearance')
 z.evaluate('chrome.settingsPrivate.setDefaultZoom(2)')
 q=ctx.new_page()
 q.set_default_timeout(15000)
 return ctx,q
def meta(q,sel):
 return q.evaluate("""s=>{
 const t=document.querySelector(s),b=t.getBoundingClientRect(),a=document.querySelector('.updates'),y0=Math.max(0,a&&getComputedStyle(a).position=='sticky'?a.getBoundingClientRect().bottom:0),v=visualViewport,l=document.querySelector('.comparison .scroll'),c=document.querySelector('canvas');
 let y=Math.max(y0,b.top),h=Math.max(0,Math.min(innerHeight,b.bottom)-y),x=Math.max(0,b.left),w=Math.max(0,Math.min(innerWidth,b.right)-x),el=document.elementFromPoint(x+w/2,y+h/2)
 let walker=document.createTreeWalker(t,NodeFilter.SHOW_TEXT),words=[],node
 while(node=walker.nextNode()){let r=document.createRange();r.selectNodeContents(node);let d=r.getBoundingClientRect();if(d.bottom>y0&&d.y<innerHeight&&d.right>(l?l.getBoundingClientRect().left:0)&&d.x<(l?l.getBoundingClientRect().right:innerWidth)&&node.textContent.trim())words.push(node.textContent.trim())}
 return {route:location.hash,viewport:[innerWidth,innerHeight,devicePixelRatio,v.width,v.height,v.offsetLeft,v.offsetTop,v.scale],body:[document.body.scrollWidth,document.body.scrollHeight],owner:document.scrollingElement.tagName,scroll:[scrollX,scrollY],table:l?[l.clientWidth,l.scrollWidth,l.scrollLeft,l.scrollTop]:null,box:[b.x,b.y,b.width,b.height],usable:[x,y,w,h],sticky:y0,hit:el&&el.tagName,inside:t.contains(el),focus:document.activeElement.tagName,anchors:words.join(' ').slice(0,700),camera:c?.dataset.camera}
 }""",sel)
def take(q,key,sel,stage='attempts',method='cdp'):
 start=time.monotonic()
 path1=E/stage/(key+'.png')
 assert not path1.exists(),key
 measure=meta(q,sel)
 if method=='pw':data=q.screenshot()
 else:
  channel=q.context.new_cdp_session(q)
  data=base64.b64decode(channel.send('Page.captureScreenshot',dict(format='png',fromSurface=True,captureBeyondViewport=False))['data'])
  channel.detach()
 path1.write_bytes(data)
 im=Image.open(BytesIO(data)).convert('RGB')
 colors=im.getcolors(2**24)
 n=im.width*im.height
 row=dict(key=key,stage=stage,method=method,utc=datetime.now(timezone.utc).isoformat(),size=im.size,pixels=n,colors=len(colors),dominant=round(max(colors)[0]/n,5),ms=round((time.monotonic()-start)*1000),**measure)
 with (E/'paint.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(row)+'\n')
 log(f'{stage}/{key}.png {method} {len(colors)} colors '+('BLANK' if len(colors)==1 else 'captured'))
 return row
def settle(q):
 q.evaluate("async()=>{await document.fonts.ready;for(let i=0;i<4;i++)await new Promise(r=>requestAnimationFrame(r))}")
 q.wait_for_timeout(350)
def scroll(q,sel,dy=0,top=56):
 q.locator(sel).first.evaluate('(e,p)=>window.scrollBy(0,e.getBoundingClientRect().top-p[0]+p[1])',[top,dy])
 settle(q)
import statistics as stats
def emit(name,row):
 row['utc']=datetime.now(timezone.utc).isoformat()
 with (E/(name+'.jsonl')).open('a',encoding='utf8') as stream:stream.write(json.dumps(row)+'\n')
def own():
 ctx=browser.new_context(viewport=dict(width=1366,height=768),device_scale_factor=1,reduced_motion='reduce',color_scheme='light')
 ctx.add_cookies(owner.context.cookies(B))
 q=ctx.new_page()
 q.set_default_timeout(18000)
 q.bring_to_front()
 return ctx,q
def startJourney(addr,stage,label='foundry',minimum=100):
 global base
 base=addr
 page=account()
 page.set_default_timeout(18000)
 current=True
 path=E/'journey'/stage
 path.mkdir(exist_ok=True,parents=True)
 records=[]
 def shot(tag,sel,layouts=False):
  page.locator(sel).first.wait_for(state='visible')
  for width,height in ([(1366,768),(390,844),(320,740),(768,1024),(1920,1080)] if layouts else [(1366,768)]):
   page.set_viewport_size(dict(width=width,height=height))
   page.wait_for_timeout(220)
   meta=page.locator(sel).first.evaluate("""e=>{const r=e.getBoundingClientRect(),c=document.querySelector('canvas'),x=r.left+r.width/2,y=r.top+r.height/2;return {path:location.hash,role:'owner',focus:document.activeElement.outerHTML.split('>')[0].split('value=')[0].slice(0,70),scroll:scrollY,action:r.toJSON(),hit:e.contains(document.elementFromPoint(x,y)),width:innerWidth,height:innerHeight,dpr:devicePixelRatio,overflow:document.documentElement.scrollWidth>innerWidth,camera:c?.dataset.camera,visible:c?.dataset.visible,canvas:c?.getBoundingClientRect().toJSON(),lazy:performance.getEntriesByType('resource').some(x=>x.name.includes('Inspector')),api:performance.getEntriesByType('resource').filter(x=>x.name.includes('/api/')).length}}""")
   name=f'{tag}-{width}.png'
   page.screenshot(path=path/name)
   emit('journey',dict(stage=stage,name=name,**meta))
   if stage!='before':
    assert not meta['overflow'],name
    if tag=='03-empty' and width in (390,1366):assert meta['hit'] and not meta['scroll'],meta
  page.set_viewport_size(dict(width=1366,height=768))
 def click(text):page.get_by_role('button',name=text,exact=True).click()
 def create(name):
  if current:click('New project')
  n=page.get_by_label('Project name' if current else 'Name',exact=True)
  val=page.locator('input[name=minimum]')
  assert not val.input_value() and not n.input_value()
  n.fill(name);val.fill(str(minimum))
  if name==label:
   shot('02-project','input[name=minimum]')
  with page.expect_response(lambda a:a.url.endswith('/api/projects') and a.request.method=='POST') as event:
   page.get_by_role('button',name='Create project',exact=True).evaluate('b=>{b.click();b.click()}')
  row=event.value.json()
  assert event.value.status==201 and row['name']==name and row['minimum']==minimum
  page.wait_for_url('**/projects/'+row['id'])
  page.locator('input[name=name]').first.wait_for()
  assert sum(t['name']==name for t in api(page,'/projects'))==1
  return row['id']
 shot('01-fresh','.work button',True)
 firstId=create(label)
 shot('03-empty','button:has-text("Create model")',True)
 def makeModel(pid):
  field=page.locator('input[name=name]').first
  assert not field.input_value()
  field.fill('Carrier · '+label)
  with page.expect_response(lambda a:a.url.endswith('/models') and a.request.method=='POST') as response:
   field.press('Enter')
  mid=response.value.json()['id']
  page.locator('.transfer').wait_for()
  assert page.url.endswith(pid+'/models/'+mid)
  assert len(api(page,'/projects/'+pid+'/models'))==1
  return mid
 mid=makeModel(firstId)
 shot('04-upload','.transfer',True)
 page.reload();page.locator('.transfer').wait_for()
 assert len(api(page,'/projects/'+firstId+'/models'))==1
 def loadFile(pid,modelid,gap,parent=None):
  data=(ROOT/'backend/samples'/f'gap_{gap}.step').read_bytes()
  if parent:page.get_by_label('Intended parent').select_option(parent)
  page.locator('input[type=file]').set_input_files(dict(name='carrier.step',mimeType='application/octet-stream',buffer=data))
  if gap==65 and not parent:shot('05-selected','.transfer',True)
  with page.expect_response(lambda a:a.url.endswith('/api/revisions') and a.request.method=='POST',timeout=120000) as response:click('Upload STEP')
  row=response.value.json()
  assert row['digest']==hashlib.sha256(data).hexdigest() and row['model_id']==modelid and row['project_id']==pid and row['parent_id']==parent
  if not current:
   page.get_by_role('link',name='Inspect in 3D',exact=True).click()
  page.locator('canvas[data-visible]').wait_for(timeout=45000)
  assert row['id'] in page.url
  record=dict(project=pid,model=modelid,revision=row['id'],parent=parent,digest=row['digest'],route=page.evaluate('location.hash'),parts=[t['id'] for t in row['parts']],gap=row['pairs'][0]['gap'])
  records.append(record);emit('identities',dict(stage=stage,**record))
  assert abs(record['gap']-gap)<1e-6
  return row['id']
 ra=loadFile(firstId,mid,65)
 shot('06-designA','canvas',True)
 page.goto(addr+'/#/projects/'+firstId+'/models/'+mid)
 page.locator('.transfer').wait_for()
 rb=loadFile(firstId,mid,110,ra)
 shot('07-correction','canvas',True)
 page.goto(addr+'/#/projects');page.locator('.work').wait_for()
 shot('08-library','.item',True)
 pid2=create('Axle '+label)
 mid2=makeModel(pid2)
 rc=loadFile(pid2,mid2,110)
 shot('09-designB','canvas',True)
 page.goto(addr+'/'+records[0]['route'])
 page.locator('canvas[data-visible]').wait_for()
 shot('10-return','canvas')
 assert records[0]['digest']!=records[2]['digest'] and records[0]['revision'] in page.url
 log('Journey completed '+stage)
 return page,records
