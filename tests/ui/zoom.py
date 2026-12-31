def magnify(addr,stage):
 ctx0,view0=nativezoom()
 try:
  settings0=ctx0.new_page()
  settings0.goto('chrome://settings/appearance')
  for percent in [125,200]:
   settings0.evaluate('x=>chrome.settingsPrivate.setDefaultZoom(x)',percent/100)
   pp=ctx0.new_page()
   pp.goto(addr+'/#'+motion(blocked))
   pp.locator('canvas[data-visible]').wait_for()
   pp.wait_for_timeout(350)
   meta0=pp.evaluate("""()=>{let c=document.querySelector('canvas');return {screen:[innerWidth,innerHeight,devicePixelRatio],overflow:document.documentElement.scrollWidth>innerWidth,canvas:c.getBoundingClientRect().toJSON(),camera:c.dataset.camera,route:location.hash,scroll:scrollY,focus:document.activeElement.tagName}}""")
   folder0=E/'zoom';folder0.mkdir(exist_ok=True)
   target=folder0/(stage+str(percent)+'.png')
   import base64
   s0=ctx0.new_cdp_session(pp)
   target.write_bytes(base64.b64decode(s0.send('Page.captureScreenshot',{'fromSurface':True,'captureBeyondViewport':False})['data']))
   size0=Image.open(target).size
   emit('zoom',dict(stage=stage,percent=percent,size=size0,**meta0))
   assert not meta0['overflow'] and all(abs(a-b)<=1 for a,b in zip(size0,[1366,768])) and abs(meta0['screen'][2]-percent/100)<.01
   pp.close()
 finally:ctx0.close()
magnify(B,'before')
with vite(p,Cpath,True) as addr:magnify(addr,'after')
