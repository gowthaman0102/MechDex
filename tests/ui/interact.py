globals()['extraProj']='/projects/'+api(owner,'/projects','POST',201,data={'name':'Actuator qualification · '+('RevisionControl'*3),'minimum':100})['id']
globals()['extraModel']=extraProj+'/models/'+api(owner,extraProj+'/models','POST',201,data={'name':'Hydraulic actuator housing'})['id']
Cpath=build
assert Cpath.exists()
def verifyExtra(addr):
 global base
 base=addr
 q=owner
 def record(name,values,ok=True):
  emit('interactions',dict(name=name,values=values,ok=ok))
  log('interaction '+name+' '+str(values)[:210]+' '+str(ok))
  assert ok
 def checkPage(key):
  result=q.evaluate("""()=>({size:[innerWidth,innerHeight,devicePixelRatio],overflow:document.documentElement.scrollWidth-innerWidth,bad:[...document.querySelectorAll('form, .dashboard, .partRow, #models, .item, .hero')].filter(a=>a.clientWidth&&a.scrollWidth>a.clientWidth+1).map(a=>a.className)})""")
  record(key,result,not result['bad'] and result['overflow']<=0)
 q.set_viewport_size(dict(width=1366,height=768))
 visit(q,root,'.metrics')
 settle(q)
 result=q.evaluate("""()=>Object.fromEntries(['.dashboardTools','.metrics','.rate','#models','.item'].map(s=>{let r=document.querySelector(s).getBoundingClientRect();return [s,[r.top,r.bottom,scrollY]]}))""")
 record('dashboard geometry',result,result['.rate'][1]<768 and result['#models'][0]<768 and result['.metrics'][2]==0)
 for w1,h1 in [(320,740),(390,844),(844,390),(540,720),(541,720),(768,1024),(800,750),(801,750),(1080,720),(1081,720),(1150,768),(1151,768),(1366,768),(1920,1080)]:
  q.set_viewport_size(dict(width=w1,height=h1))
  settle(q)
  checkPage('library '+str(w1))
  if w1 in (320,390,768,800):
   menu=q.locator('.menuButton')
   menu.press('Enter')
   q.locator('dialog[open] button:focus').wait_for()
   for i in range(5):q.keyboard.press('Tab')
   record('drawer modal '+str(w1),q.evaluate('document.activeElement.tagName'),q.evaluate("!!document.activeElement.closest('dialog')||document.activeElement===document.body"))
   q.get_by_role('button',name='Close navigation').press('Enter')
   q.locator('.menuButton:focus').wait_for()
  if w1==1366:
   q.locator('.menuButton').press('Enter')
   q.locator('.rail a').first.focus()
   record('collapsed hint',q.locator('.rail a span').first.inner_text(),q.locator('.rail a span').first.is_visible())
 q.locator('#models input').fill('nonexistentzzz')
 assert q.locator('#models .item').count()==0
 button(q,'Clear filter').press('Enter')
 assert q.locator('#models input:focus').count() and q.url.endswith(root)
 target=q.locator('#models .item').first
 href=target.get_attribute('href')
 q.locator('#models input').fill(href.split('/')[-1])
 target.press('Enter')
 q.locator('input[type=file]').wait_for()
 assert q.url.endswith(href)
 q.go_back()
 q.locator('#models .item:focus').wait_for()
 record('return to filtered ID',q.locator('#models .item').count(),q.locator('#models .item:focus').get_attribute('href')==href and q.locator('#models .item').count()==1)
 q.go_forward()
 q.locator('input[type=file]').wait_for()
 record('forward',q.url.endswith(href),q.url.endswith(href))
 visit(q,root,'.metrics')
 q.get_by_label('Check scope').select_option(first['revision_id'])
 q.locator('.dashboard .recordId').wait_for()
 q.locator('.metrics').wait_for()
 record('scope change',q.locator('.dashboard .recordId').inner_text(),first['revision_id'] in q.locator('.dashboard .recordId').inner_text())
 with q.expect_response(lambda r:'/dashboard' in r.url and '?revision' not in r.url and r.status==200) as resp:
  button(q,'Refresh workspace').press('Enter')
 q.locator('.metrics').wait_for()
 assert resp.value.ok and not q.get_by_label('Check scope').input_value()
 button(q,'Settings').click()
 q.get_by_text('New rule',exact=True).click()
 button(q,'Create rule').click()
 record('linked errors',q.locator('.issues button').count(),q.locator('.issues button').count()>=2)
 q.locator('.issues button').first.click()
 assert q.locator('input:focus,select:focus').count()
 visit(q,extraModel,'input[type=file]')
 for ww in [320,390,768,1366]:
  q.set_viewport_size(dict(width=ww,height=740))
  q.locator('input[type=file]').set_input_files(dict(name='Z'*225+'.STP',mimeType='application/octet-stream',buffer=b'123'))
  checkPage('long filename '+str(ww))
  button(q,'Remove file').press('Enter')
  assert q.locator('input[type=file]:focus').count()
 f=q.locator('input[type=file]')
 for name,n,state in [('bad.txt',1,'invalid'),('fit.STP',5000000,'valid'),('big.step',5000001,'invalid'),('fit.step',0,'invalid'),('fit.step',1,'valid')]:
  status=f.evaluate("""(el,[name,n])=>{const dt=new DataTransfer();dt.items.add(new File([new Uint8Array(n)],name));el.dispatchEvent(new DragEvent('dragover',{dataTransfer:dt,bubbles:true,cancelable:true}))}""",[name,n])
  q.locator('.dropZone[data-drag='+state+']').wait_for()
  assert q.locator('.dropZone').get_attribute('data-drag')==state
  f.evaluate("""(el,[name,n])=>{const dt=new DataTransfer();dt.items.add(new File([new Uint8Array(n)],name));el.dispatchEvent(new DragEvent('drop',{dataTransfer:dt,bubbles:true,cancelable:true}))}""",[name,n])
  q.wait_for_function("""([name,valid])=>[...document.querySelectorAll('button')].some(e=>e.innerText.trim()==='Upload STEP' && e.disabled!==valid) && (!valid||document.querySelector('#fileState').innerText.includes(name))""",arg=[name,state=='valid'])
  record('drop '+name+' '+str(n),state,button(q,'Upload STEP').is_enabled()==(state=='valid'))
 button(q,'Remove file').click()
 for i in range(2):
  f.set_input_files(str(ROOT/'backend/samples/gap_65.step'))
  assert button(q,'Upload STEP').is_enabled()
  button(q,'Remove file').click()
 record('reselection','same file twice')
 visit(q,path(pending).split('?')[0],'h2:has-text("Components")')
 for width in (320,1366):
  q.set_viewport_size(dict(width=width,height=760))
  part=q.locator('.partRow').first
  part.locator('summary').press('Enter')
  oid=part.locator('p.recordId').inner_text().split(' · ')[1]
  q.get_by_label('Find occurrence').fill(oid)
  assert q.locator('.partRow').count()==1
  button(q,'Inspect occurrence').press('Enter')
  record('component search '+str(width),oid,oid in q.locator('.parts article').first.inner_text())
  checkPage('expanded '+str(width))
  q.get_by_label('Find occurrence').fill('')
  part.locator('summary').press('Enter')
 visit(anon,root,'input[name=username]')
 anon.set_viewport_size(dict(width=320,height=340))
 anon.keyboard.press('Tab')
 anon.get_by_label('Username').focus()
 for i in range(3):anon.keyboard.press('Tab')
 settle(anon)
 record('keyboard height',anon.evaluate('document.activeElement.tagName'),anon.evaluate("document.activeElement.matches('form button')&&document.activeElement.getBoundingClientRect().bottom<=innerHeight+1"))
 log('extra interactions finished')
with vite(p,Cpath,True) as addr:verifyExtra(addr)
