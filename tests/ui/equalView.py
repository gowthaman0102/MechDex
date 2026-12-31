def equalCamera(url,stage):
 ctx=browser.new_context(viewport=dict(width=1366,height=768),device_scale_factor=1,reduced_motion='reduce')
 ctx.add_cookies(eng.context.cookies(B))
 page=ctx.new_page()
 try:
  page.goto(url+'/#'+motion(blocked))
  cv=page.locator('canvas[data-visible]')
  cv.wait_for()
  page.wait_for_timeout(300)
  state=cv.evaluate("""el=>({camera:el.dataset.camera,ids:el.dataset.visible,buffer:[el.width,el.height],scroll:scrollY,viewport:[innerWidth,innerHeight],route:location.hash})""")
  page.screenshot(path=E/('matched-'+stage+'.png'))
  emit('matched',dict(stage=stage,role='engineer',**state))
  return state
 finally:ctx.close()
with vite(p,Cpath,True) as addr:
 aView=equalCamera(B,'before')
 bView=equalCamera(addr,'after')
 assert aView==bView and aView['scroll']==0
log('Matched desktop installation entry in two fresh engineer contexts with exact route, selected IDs, buffer, camera and scroll.')
