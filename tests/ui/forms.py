def formProbe(site,flavour):
 global base
 base=site
 pg=account()
 pg.set_viewport_size(dict(width=390,height=844))
 pg.set_default_timeout(16000)
 def note(t,**kw):
  emit('formAudit',dict(test=t,build=flavour,**pg.evaluate("()=>({path:location.hash,role:'owner',viewport:[innerWidth,innerHeight],focus:document.activeElement.name||document.activeElement.textContent.slice(0,35),overflow:document.documentElement.scrollWidth>innerWidth,scroll:scrollY})"),**kw))
 try:
  pg.locator('button.createAction').wait_for()
  assert not pg.locator('.item,canvas,.nameForm').count()
  b=button(pg,'New project')
  b.focus();pg.keyboard.press('Enter')
  n=pg.locator('input[name=name]')
  v=pg.locator('input[name=minimum]')
  n.wait_for()
  assert n.evaluate('e=>document.activeElement===e') and not v.input_value() and not n.input_value()
  note('new account, blank')
  n.fill('   ')
  assert not n.evaluate('e=>e.checkValidity()')
  n.press('Escape')
  assert b.evaluate('e=>document.activeElement===e')
  b.press('Enter')
  name1='Gear 框 Δ '+('齿轮试验'*14)
  n.fill(name1)
  n.press('Tab')
  assert v.evaluate('e=>document.activeElement===e')
  for value,want in [('',False),('-0.01',False),('0',True),('0.0001',True),('10000',True),('10000.1',False)]:
   v.fill(value)
   assert v.evaluate('e=>e.checkValidity()')==want
   note('validity',value=value,valid=want)
  v.fill('0')
  def reject(r):
   if r.request.method=='POST':r.abort()
   else:r.continue_()
  pg.route('**/api/projects',reject)
  v.press('Enter')
  pg.locator('.updates').filter(has_text='retrying').wait_for()
  assert not api(pg,'/projects') and n.input_value()==name1
  note('failed POST, draft retained')
  pg.unroute('**/api/projects')
  parked=[]
  def hold(r):
   if r.request.method=='POST':parked.append(r)
   else:r.continue_()
  pg.route('**/api/projects',hold)
  button(pg,'Create project').evaluate('a=>{a.click();a.click()}')
  pg.wait_for_timeout(500)
  assert len(parked)==1 and button(pg,'Create project').is_disabled()
  with pg.expect_response(lambda r:r.status==201 and r.url.endswith('/api/projects')) as event:parked[0].continue_()
  pid=event.value.json()['id']
  dest='/projects/'+pid
  pg.wait_for_url('**'+dest)
  n.wait_for()
  assert len(api(pg,'/projects'))==1 and api(pg,'/projects')[0]['minimum']==0
  pg.unroute('**/api/projects')
  note('delayed project created once',id=pid)
  n.focus()
  hit=n.evaluate("e=>{let r=e.getBoundingClientRect();return [r.toJSON(),document.elementFromPoint(r.x+10,r.y+10)===e,e===document.activeElement]}")
  assert hit[1] and hit[2]
  note('name input',hit=hit)
  n.fill('Rotor Δ')
  n.press('Enter')
  pg.locator('.transfer').wait_for()
  link=pg.url
  pg.locator('input[type=file]').set_input_files(str(ROOT/'backend/samples/gap_65.step'))
  button(pg,'Remove file').press('Enter')
  pg.go_back()
  pg.locator('#models .item').wait_for()
  button(pg,'New model').click()
  n.fill('cancel')
  button(pg,'Cancel').press('Enter')
  assert not pg.locator('.nameForm').count()
  pg.reload()
  pg.locator('#models .item').first.press('Enter')
  pg.locator('.transfer').wait_for()
  assert pg.url==link and len(api(pg,dest+'/models'))==1
  note('remove / Back / cancel / reload / resume',model=link.split('/')[-1])
  twin=api(pg,'/projects','POST',201,data={'name':name1,'minimum':10000})['id']
  pg.goto(site+'/?library#/projects')
  pg.locator('.item').nth(1).wait_for()
  note('two distinct matching names',names=pg.locator('.item').all_inner_texts(),ids=[pid,twin])
  for key0 in [pid,twin]:
   entry0=pg.locator('.item[href$="'+key0+'"]')
   assert entry0.count()==1 and key0 in entry0.text_content() and key0 in entry0.inner_text().lower()
   assert name1 in entry0.text_content()
  inp=pg.locator('.filterBar input')
  inp.fill('impossible')
  assert not pg.locator('.item').count() and not pg.locator('.nameForm').count()
  note('filtered-empty',visible=pg.locator('main').inner_text()[:240])
  button(pg,'Clear filter').click()
  assert pg.locator('.item').count()==2
  assert not pg.evaluate('document.documentElement.scrollWidth>innerWidth')
  note('same names',ids=[pid,twin])
 finally:pg.context.close()
with vite(p,Cpath,True) as addr:formProbe(addr,'compiled')
formProbe(devbase,'dev')
