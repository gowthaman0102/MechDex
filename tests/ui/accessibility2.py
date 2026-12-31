def nativeCase(site,side):
 global base
 base=site
 pg=account()
 try:
  pg.set_default_timeout(15000)
  dst='/projects/'+api(pg,'/projects','POST',201,data={'name':'Assembly','minimum':100})['id']
  mid=api(pg,dst+'/models','POST',201,data={'name':'Housing'})['id']
  file=(ROOT/'backend/samples/gap_65.step').read_bytes()
  for w,h in [(320,740),(390,844)]:
   pg.set_viewport_size(dict(width=w,height=h))
   visit(pg,dst+'/models/'+mid,'.transfer')
   pg.evaluate('document.fonts.ready')
   upload=pg.get_by_role('button',name='Upload STEP',exact=True)
   picker=pg.locator('input[type=file]')
   assert not upload.is_enabled()
   with pg.expect_file_chooser() as capturePicker:
    picker.press('Enter')
   capturePicker.value.set_files(dict(name='carrier.step',mimeType='application/octet-stream',buffer=file))
   seen=upload.evaluate("""e=>{let r=e.getBoundingClientRect();return {button:e.innerText,picker:document.querySelector('.dropZone label span').innerText,focus:document.activeElement.type,enabled:!e.disabled,route:location.hash,viewport:[innerWidth,innerHeight],scroll:scrollY,rect:r.toJSON(),hits:[[.5,.5],[.1,.1],[.1,.9],[.9,.1],[.9,.9]].map(([i,j])=>e.contains(document.elementFromPoint(r.x+r.width*i,r.y+r.height*j)))}}""")
   emit('picker',dict(build=side,role='owner',**seen))
   assert not seen['scroll'] and all(seen['hits']) and seen['rect']['bottom']<=h and seen['enabled']
   button(pg,'Remove file').press('Enter')
   assert not upload.is_enabled()
  assert len(api(pg,'/revisions?project_id='+dst.split('/')[-1])['items'])==0
 finally:pg.context.close()
 ctx,pg=own()
 try:
  pg.goto(site+'/?first#'+lens(first))
  pg.locator('canvas[data-visible]').wait_for()
  earlier=pg.url
  pg.goto(site+'/?next#'+lens(second))
  cv=pg.locator('canvas[data-visible]')
  cv.wait_for()
  later=pg.url
  cv.focus()
  pg.evaluate("""()=>{window.addEventListener('keydown',e=>{if(e.altKey&&e.key==='ArrowLeft')sessionStorage.setItem('navTest',String(e.defaultPrevented))})}""")
  pg.keyboard.press('Alt+ArrowLeft')
  pg.wait_for_timeout(500)
  alt=pg.url==earlier
  if not alt:pg.go_back()
  pg.locator('canvas[data-visible]').wait_for()
  assert pg.url==earlier
  assert pg.evaluate("sessionStorage.getItem('navTest')")=='false'
  pg.go_forward()
  pg.locator('canvas[data-visible]').wait_for()
  assert pg.url==later
  pg.locator('.versionData summary').press('Enter')
  field=pg.get_by_label('Search designs')
  field.fill('drive')
  initial=cv.get_attribute('data-camera')
  field.press('ArrowLeft')
  field.press('-')
  assert field.input_value()=='driv-e' and cv.get_attribute('data-camera')==initial
  emit('navigation',dict(build=side,back=earlier.split('#')[-1],forward=later.split('#')[-1],altDefaultPrevented=False,altNavigated=alt,edited=field.input_value(),cameraStable=True))
 finally:ctx.close()

nativeCase(devbase,'development')
with vite(p,Cpath,True) as site2:nativeCase(site2,'compiled')
