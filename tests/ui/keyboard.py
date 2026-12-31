base=devbase
q=eng
q.set_default_timeout(20000)
q.set_viewport_size(dict(width=1366,height=768))
visit(q,path(second,first),'.comparison table')
q.get_by_label('Change filter').select_option(label='Resolved')
q.wait_for_url('**/*filter=Resolved')
q.locator('.comparison table').wait_for()
settle(q)
def tabTo(locator):
 for _ in range(120):
  if locator.evaluate('e=>e===document.activeElement'):return
  q.keyboard.press('Tab')
 raise AssertionError('keyboard destination')
for cell,idx,back in [(0,0,False),(0,1,True),(1,0,False),(1,1,True)]:
 loc=q.locator('.comparison tbody td').nth(cell).locator('a').nth(idx)
 tabTo(loc)
 hash1=q.url
 q.keyboard.press("Enter")
 q.locator("canvas[data-visible]").wait_for()
 if back:q.go_back()
 else:
  tabTo(button(q,'Return to comparison'))
  q.keyboard.press('Enter')
 q.locator('.comparison table').wait_for()
 settle(q)
 result=loc.evaluate('e=>[e===document.activeElement,e.getBoundingClientRect().top,e.getBoundingClientRect().bottom,innerHeight]')
 assertUI('A7 Tab navigation '+str(cell)+'/'+str(idx),result,q.url==hash1 and result[0] and result[1]>=0 and result[2]<=result[3])
for w1 in (304,367,631):
 q.set_viewport_size(dict(width=w1,height=800))
 settle(q)
 measure=q.locator('.comparison .scroll').evaluate('e=>[e.clientWidth,e.scrollWidth]')
 assertUI('A1 exact column budget '+str(w1-50),measure,measure[0]==measure[1]==w1-50)
log('Tab traversal complete')
