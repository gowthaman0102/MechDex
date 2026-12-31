def geometryProof(addr):
 ctx,pg=own()
 c=pg.locator('canvas[data-visible]')
 out=E/'audit3d';out.mkdir(exist_ok=True)
 def record(key):
  st=pg.evaluate("""()=>{let c=document.querySelector('canvas');return {url:location.hash,scroll:scrollY,view:JSON.parse(c.dataset.camera),ids:JSON.parse(c.dataset.visible),sel:[...document.querySelectorAll('[data-part][aria-pressed=true]')].map(e=>e.dataset.part),time:performance.now(),state:document.querySelector('.readout').innerText.slice(0,300),focus:document.activeElement.tagName,viewport:[innerWidth,innerHeight,devicePixelRatio]}}""")
  c.screenshot(path=out/(key+'.png'))
  emit('active',dict(key=key,**st))
  return st
 try:
  tests=[]
  for tag,doc in [('A',first),('B',second),('criteria',changed),('reopen',first)]:
   with pg.expect_response(lambda r:'?run_id=' in r.url and r.status==200) as e0:
    pg.goto(addr+'/?audit='+tag+'#'+lens(doc))
   row=e0.value.json()
   c.wait_for()
   pg.wait_for_timeout(260)
   assert row['id']==doc['revision_id'] and row['run_id']==doc['run_id']
   state=record(tag)
   assert set(x['id'] for x in row['parts'])==set(i[0] for i in state['ids'])
   geom=hashlib.sha256(json.dumps([[x['v'],x['f']] for x in row['parts']]).encode()).hexdigest()
   emit('shape',dict(key=tag,mesh=geom,digest=row['digest'],rev=row['id'],model=row['model_id'],run=row['run_id'],parts=[x['id'] for x in row['parts']],gap=row['pairs'][0]['gap'],minimum=row['minimum'],vertices=[len(x['v']) for x in row['parts']]))
   tests.append(geom)
  assert tests[0]==tests[2]==tests[3]!=tests[1]
  pg.locator('[data-part]').first.click()
  assert len(record('part')['sel'])==1
  box=c.bounding_box()
  x=box['x']+box['width']*.45
  y=box['y']+box['height']*.4
  pg.mouse.move(x,y);pg.mouse.down()
  poses=[]
  for n0 in range(1,7):
   pg.mouse.move(x+16*n0,y+6*n0,steps=3)
   poses.append(str(record('orbit'+str(n0))['view']))
  pg.mouse.up()
  assert len(set(poses))==6
  pg.goto(addr+'/?delay#'+root)
  pg.locator('.metrics').wait_for()
  pg.evaluate("""()=>{let original=window.fetch;window.fetch=async(...a)=>{let response=await original(...a);if(String(a[0]).includes('?run_id=')){window.fetch=original;let copy=new Response(await response.arrayBuffer(),{headers:response.headers,status:response.status});await new Promise(done=>window.resume=done);return copy}return response}}""")
  pg.evaluate("x=>location.hash=x",lens(first))
  pg.wait_for_function('!!window.resume')
  pg.evaluate("x=>location.hash=x",'/projects/'+empty)
  pg.locator('.nameForm').wait_for()
  trace=pg.evaluate("""async ids=>{let frames=0,bad=0,start=performance.now();resume();await new Promise(done=>{function tick(){frames++;if(document.querySelector('canvas,.readout,dialog[open],.exports')||ids.some(id=>document.body.innerText.includes(id)))bad++;if(performance.now()-start>1000)done();else requestAnimationFrame(tick)}requestAnimationFrame(tick)});return {frames,bad,path:location.hash}}""",[first['id'],first['model_id'],first['revision_id']])
  emit('withdrawn',trace)
  assert trace['frames']>1 and not trace['bad']
  log('Historical geometry, six orbit frames and delayed old response observation complete')
 finally:ctx.close()
with vite(p,Cpath,True) as addr:geometryProof(addr)
