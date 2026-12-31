def behavior(addr):
 global base
 base=addr
 for prefer in ['no-preference','reduce']:
  cx=browser.new_context(viewport=dict(width=390,height=844),device_scale_factor=1,has_touch=True,color_scheme='dark',reduced_motion=prefer)
  cx.add_cookies(eng.context.cookies(B))
  qx=cx.new_page()
  try:
   visit(qx,root,'.metrics')
   settle(qx)
   accessible=qx.locator('main').aria_snapshot()
   assert 'combobox "Project"' in accessible and 'combobox "Check scope"' in accessible
   qx.locator('.menuButton').focus()
   qx.keyboard.press('Enter')
   qx.locator('dialog[open]').wait_for()
   style=qx.evaluate("""()=>{let result={};for(let s of ['body','.rail','.drawer a','.drawer button','.item','.rate','.dashboardTools','.dashboardTools button','.dashboard label','button:focus','.filterBar input','nav b','nav select','.stats','.scopeNote','.metrics strong','.drawer']){let e=document.querySelector(s);if(e){const c=getComputedStyle(e);result[s]={text:c.color,bg:c.backgroundColor,border:c.borderColor,font:c.fontSize,focus:c.outline,transition:c.transitionDuration,animation:c.animationDuration,scheme:c.colorScheme,rect:[e.offsetWidth,e.offsetHeight]}}}return result}""")
   buttonStyle=style['.drawer button']
   assert buttonStyle['text']=='rgb(255, 255, 255)' and buttonStyle['bg']=='rgb(16, 40, 61)'
   emit('accessibility',dict(prefer=prefer,styles=style))
   assert all('light' in x['scheme'] for x in style.values())
   if prefer=='reduce':assert all(x['transition']=='0s' and x['animation']=='0s' for x in style.values())
   else:assert style['.drawer']['animation']=='0.14s'
   qx.keyboard.press('Escape')
   qx.locator('.menuButton:focus').wait_for()
   qx.locator('#models input').fill('Drive')
   qx.evaluate("window.dispatchEvent(new Event('blur'));window.dispatchEvent(new Event('focus'))")
   assert qx.locator('#models input').input_value()=='Drive'
   visit(qx,motion(blocked),'canvas[data-visible]')
   cv=qx.locator('canvas')
   press(qx,'Top')
   qx.locator('canvas[data-transition]').wait_for(state='detached')
   settle(qx)
   start=cv.get_attribute('data-camera')
   qx.locator('.menuButton').tap()
   qx.get_by_role('button',name='Close navigation').tap()
   qx.set_viewport_size(dict(width=768,height=390))
   settle(qx)
   assert cv.get_attribute('data-camera')==start
   cv.scroll_into_view_if_needed()
   b1=cv.bounding_box()
   ids=qx.locator('[data-part]').evaluate_all('els=>els.map(e=>e.dataset.part)')
   seen=[]
   import numpy as np
   data1=cv.screenshot()
   (E/('resize-'+prefer+'.png')).write_bytes(data1)
   px=np.array(Image.open(BytesIO(data1)).convert('RGB')).astype(int)
   red,green,blue=[px[:,:,j] for j in range(3)]
   centers=[]
   for mask in [(blue-red>70)&(green-red>35),(red-blue>75)&(red-green>45)]:
    ys,xs=np.where(mask)
    assert len(ys)>30
    centers.append((float(np.median(xs)/px.shape[1]),float(np.median(ys)/px.shape[0])))
   log('Post resize actual projected highlights '+str([b1,centers]))
   for dx,dy in centers:
    cv.click(position=dict(x=b1['width']*dx,y=b1['height']*dy))
    settle(qx)
    selected=qx.locator('[data-part][aria-pressed=true]').evaluate_all('els=>els.map(e=>e.dataset.part)')
    seen+=selected
    log('post drawer resize pick '+prefer+' '+str((dx,selected)))
    assert len(selected)==1 and selected[0] in ids
   assert len(set(seen))==2
   emit('resize',dict(prefer=prefer,canvas=b1,ids=ids,picks=seen))
  finally:cx.close()
 log('Actual styles, semantic labels, blur/focus, drawer orientation and picks complete')
with vite(p,Cpath,True) as addr:behavior(addr)
