def recordExtra(site):
 global base
 base=site
 out=E/'proof2'
 out.mkdir(exist_ok=True)
 ctx,pg=own()
 pg.set_default_timeout(22000)
 def record(key):
  state=pg.evaluate("""()=>{const c=document.querySelector('canvas'),s=document.querySelector('input[type=range]');return {heading:document.querySelector('.modelHeading')?.innerText,route:location.hash,viewport:[innerWidth,innerHeight,devicePixelRatio],scroll:scrollY,overflow:document.documentElement.scrollWidth>innerWidth,buffer:c&&[c.width,c.height],canvas:c?.getBoundingClientRect().toJSON(),start:c?.dataset.start,cam:c?.dataset.camera,geometry:c?.dataset.visible,travel:s?.value,raw:document.querySelector('.exactTravel input')?.value,summary:document.querySelector('.compactEvidence')?.innerText,verdict:document.querySelector('.resultSummary')?.innerText}}""")
  pg.screenshot(path=out/(key+'.png'))
  emit('extra2',dict(label=key,role='owner',**state))
  assert not state['overflow']
  return state
 try:
  for label,doc,gap,need,diff in [('issue',first,65,100,35),('repair',second,110,100,10),('policy',changed,65,60,5)]:
   pg.set_viewport_size(dict(width=1366,height=768))
   pg.goto(site+'/?pair='+label+'#'+lens(doc))
   pg.locator('canvas[data-visible]').wait_for()
   pg.locator('.quickCheck').first.click()
   pg.locator('.resultSummary').wait_for()
   pg.wait_for_timeout(220)
   saved=pg.url
   sample=record(label)
   assert doc['id'] in saved and all((str(t)+' mm') in sample['verdict'] for t in [gap,need,diff])
   for w,h in [(390,844),(320,740)]:
    pg.set_viewport_size(dict(width=w,height=h))
    pg.goto(site+'/?reopen='+label+str(w)+'#'+saved.split('#')[1])
    pg.locator('canvas[data-visible]').wait_for()
    pg.locator('.resultSummary').wait_for()
    pg.wait_for_timeout(300)
    a=record(label+str(w))
    assert not a['scroll'] and a['route']==sample['route'] and all((str(t)+' mm') in a['summary'] for t in [gap,need,diff])
  for label,doc in [('blocked',blocked),('narrow',fixtures['install_narrow']),('removal',fixtures['remove_blocked'])]:
   pg.set_viewport_size(dict(width=1366,height=768))
   pg.goto(site+'/?path='+label+'#'+motion(doc))
   pg.locator('canvas[data-visible]').wait_for()
   pg.wait_for_timeout(350)
   row=record(label)
   assert row['travel']=='0'
   pg.locator('.exactTravel summary').press('Enter')
   num=pg.get_by_label('Pose mm')
   num.fill('72.8751234567')
   num.press('Tab')
   pg.wait_for_timeout(200)
   at=record(label+'Exact')
   assert at['raw']=='72.8751234567' and abs(float(at['travel'])-float(at['raw']))<1e-10
   num.focus()
   num.press('Tab')
   assert num.input_value()==at['raw']
   pg.locator('.exactTravel summary').press('Enter')
   pg.goto(site+'/?path=end'+label+'#'+motion(doc))
   pg.locator('canvas[data-visible]').wait_for()
   pg.locator('.dock button').filter(has_text='End ').first.evaluate('e=>e.click()')
   pg.wait_for_timeout(200)
   record(label+'End')
  pg.goto(site+'/?nav#a')
  pg.goto(site+'/?back#'+lens(first))
  pg.locator('canvas[data-visible]').wait_for()
  pg.locator('canvas').focus()
  priorUrl=pg.url
  pg.goto(site+'/?next#'+lens(second))
  pg.locator('canvas[data-visible]').wait_for()
  pg.locator('canvas').focus()
  pg.keyboard.press('Alt+ArrowLeft')
  prev=pg.url
  pg.wait_for_timeout(300)
  if pg.url!=priorUrl:pg.go_back()
  pg.locator('canvas[data-visible]').wait_for()
  assert pg.url==priorUrl
  emit('historyKey',dict(browserAlt=prev==priorUrl,back=pg.url.split('#')[-1]))
 finally:ctx.close()
 pg=account()
 guest=account()
 try:
  d='/projects/'+api(pg,'/projects','POST',201,data={'name':'Returned version','minimum':100})['id']
  m=api(pg,d+'/models','POST',201,data={'name':'Transfer'})['id']
  api(pg,d+'/members/'+api(guest,'/me')['id'],'PUT',data={'role':'viewer'})
  visit(guest,d,'.metrics')
  assert 'An owner or engineer' in guest.locator('.dashboard').inner_text() and not guest.locator('.resumeUpload').count()
  emit('rolesR2',dict(role='viewer',single=m,guide=guest.locator('.nextVersion').inner_text()))
  visit(pg,d,'.metrics')
  pg.locator('.resumeUpload').press('Enter')
  file=pg.locator('input[type=file]')
  file.wait_for()
  file.set_input_files(ROOT/'backend/samples/gap_65.step')
  with pg.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/api/revisions'),timeout=120000) as req:
   button(pg,'Upload STEP').click()
  assert req.value.ok,req.value.status
  rev=req.value.json()
  assert rev['model_id']==m and rev['project_id']==d.split('/')[-1]
  assert sum(x['model_id']==m for x in api(pg,'/revisions?project_id='+rev['project_id'])['items'])==1
  emit('rolesR2',dict(role='owner',single=m,version=rev['id'],count=1))
 finally:
  pg.context.close()
  guest.context.close()
with vite(p,Cpath,True) as host2:recordExtra(host2)
log('Direct historical result links, exact travel, read-only single model and returning upload verified')
