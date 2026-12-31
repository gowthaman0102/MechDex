assert all((E/'screens/after'/img.name).exists() for img in (E/'screens/before').glob('*.png')), 'retry missing pairs before withdrawal'
def check1(key,actual,predicate):
 emit('checks',dict(key=key,actual=actual,passed=bool(predicate)))
 log(f'R1 {key} {actual} pass={predicate}')
 assert predicate,key
base=devbase
q=eng
q.set_default_timeout(30000)
q.set_viewport_size(dict(width=390,height=844))
visit(q,motion(blocked),'canvas[data-visible]')
t1=q.locator('.compactEvidence').inner_text()
check1('Distinct scopes',t1,all(x in t1 for x in ['Overall','Selected','80','120']))
vol=q.locator('.readout .precision').first
check1('Approximation primary',q.locator('.readout').inner_text()[:240],'≈ 2,000' in q.locator('.readout').inner_text() and '1999.' in vol.inner_text())
for key in ['Enter','Space']:
 vol.locator('summary').press(key)
 check1('toggle '+key,vol.evaluate('e=>e.open'),vol.evaluate('e=>e.open')==(key=='Space'))
tc=browser.new_context(has_touch=True,viewport={'width':390,'height':844})
tc.add_cookies(eng.context.cookies(devbase))
try:
 tq=tc.new_page()
 visit(tq,motion(blocked),'canvas[data-visible]')
 d1=tq.locator('.readout .precision').first
 d1.locator('summary').tap()
 d1.locator('summary').tap()
 check1('touch disclosure',d1.inner_text(),'1999.9999999999995' in d1.inner_text())
finally:tc.close()
visit(q,path(second,first),'.comparison table')
for cell in [0,1]:
 for back in [False,True]:
  td=q.locator('.comparison tbody td').nth(cell)
  detail=td.locator('.identities')
  if not detail.evaluate('e=>e.open'):detail.locator('summary').press('Enter')
  link1=td.locator('a').first
  ids1=detail.inner_text()
  link1.press('Enter')
  q.locator('canvas[data-visible]').wait_for()
  if back:q.go_back()
  else:button(q,'Return to comparison').press('Enter')
  link1.wait_for()
  settle(q)
  state1=link1.evaluate('a=>[a===document.activeElement,a.getBoundingClientRect().top,a.getBoundingClientRect().bottom,innerHeight]')
  check1(f'expanded side {cell} back {back}',state1,state1[0] and 0<=state1[1]<state1[2]<=state1[3] and detail.evaluate('e=>e.open') and ids1==detail.inner_text())
# Isolate missing-origin UI branch. No change to an API response or any measurement.
q.locator('.comparison tbody tr').first.evaluate("r=>r.dataset.row='detached-origin-test'")
q.locator('.comparison tbody a').first.press('Enter')
q.locator('canvas[data-visible]').wait_for()
q.go_back()
q.locator('.returnNote').wait_for()
settle(q)
check1('absent DOM origin',q.locator('.returnNote').inner_text(),q.locator('.comparison h2:focus').count()==1)
q.locator('.comparison tbody a').first.press('Enter')
q.locator('canvas[data-visible]').wait_for()
q.get_by_text('Compare and review',exact=True).first.press('Enter')
q.locator('.comparison').wait_for()
check1('changed scope',q.evaluate('document.activeElement.tagName'),q.locator('.comparison a:focus').count()==0 and not q.locator('.returnNote').inner_text())
visit(viewer,path(second,first),'.comparison table')
viewer.locator('.comparison tbody a').first.press('Enter')
viewer.locator('canvas[data-visible]').wait_for()
api(owner,root+'/members/'+api(viewer,'/me')['id'],'DELETE',204)
viewer.go_back()
viewer.get_by_text('Resource unavailable',exact=False).first.wait_for()
check1('withdrawn access',viewer.locator('.comparison,canvas,.readout').count(),viewer.locator('.comparison,canvas,.readout').count()==0)
log('R1 end of additional checks')
