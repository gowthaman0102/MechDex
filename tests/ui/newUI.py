def touchKeyboard(addr):
 global base
 base=addr
 for touch in [False,True]:
  ctx1=browser.new_context(has_touch=touch,viewport=dict(width=320,height=740))
  try:
   ctx1.add_cookies(eng.context.cookies(devbase))
   q1=ctx1.new_page()
   q1.set_default_timeout(25000)
   visit(q1,path(second,first),'.comparison tbody tr')
   def tab(link):
    for _ in range(150):
     if link.evaluate('e=>e===document.activeElement'):return
     q1.keyboard.press('Tab')
    raise AssertionError('focus destination')
   for side in [0,1]:
    for index in [0,1,2]:
     if touch and index!=1:continue
     cell=q1.locator('.comparison tbody td').nth(side)
     anchor=cell.locator('a').nth(index)
     initialURL=q1.url
     href1=anchor.get_attribute('href')
     if touch:
      cell.locator('summary').last.tap()
      anchor.tap()
     else:
      tab(anchor)
      q1.keyboard.press('Enter')
     q1.locator('canvas[data-visible]').wait_for()
     if (index+side)%2:q1.go_back()
     else:
      ret=button(q1,'Return to comparison')
      if touch:ret.tap()
      else:tab(ret);q1.keyboard.press('Enter')
     anchor.wait_for()
     settle(q1)
     valid=anchor.evaluate('a=>[document.activeElement===a,a.getBoundingClientRect().top,a.getBoundingClientRect().bottom,innerHeight,!!a.closest("td").querySelector(".identities[open]")]')
     ok=q1.url==initialURL and href1==anchor.get_attribute('href') and valid[0] and 0<=valid[1]<valid[2]<=valid[3] and (not touch or valid[-1])
     emit('roundtrip',dict(side=side,index=index,touch=touch,rect=valid,ok=ok))
     log('320 roundtrip '+str([side,index,touch,valid,ok]))
     assert ok
  finally:ctx1.close()
with vite(p,Cpath,True) as addr:touchKeyboard(addr)
log('R2 focus complete')
