import numpy as np
def verifiedPicks():
 with ExitStack() as stack:
  sites=hosts(stack)
  for dev1 in ['gpu','swift']:
   for tag1 in 'ABRCD':
    for preference in [False,True]:
     name=dev1+tag1+('normal' if preference else 'reduced')
     if any(x['name']==name for x in items('picks')):continue
     ctx,q=context(session(dev1),True,preference)
     try:
      q.goto(sites[tag1]+'/?inspect#'+motion(blocked))
      cv=q.locator('canvas[data-visible]')
      cv.wait_for()
      press(q,'Top')
      q.locator('canvas[data-transition]').wait_for(state='detached')
      cv.scroll_into_view_if_needed()
      settle(q)
      def capture1(label):
       data=cv.screenshot()
       (E/(name+'-'+label+'.png')).write_bytes(data)
       return np.array(Image.open(BytesIO(data)).convert('RGB')).astype(int)
      initial=capture1('initial')
      ids=q.evaluate('[timing.first,timing.second]')
      button1=q.locator('[data-part="'+ids[1]+'"]')
      button1.scroll_into_view_if_needed()
      q.evaluate("()=>arm('tree',timing.second,performance.now())")
      button1.click()
      t=validate(complete(q))
      cv.scroll_into_view_if_needed()
      settle(q)
      img=capture1('selected')
      def pixels(x):
       r,g,b=x[:,:,0],x[:,:,1],x[:,:,2]
       return [int(((b-r>70)&(g-r>35)).sum()),int(((r-b>75)&(r-g>45)).sum())]
      change=int((abs(initial-img).max(axis=2)>30).sum())
      assert change>30 and pixels(initial)[1]>20 and pixels(img)[1]<pixels(initial)[1] and pixels(img)[0]>20
      b=cv.bounding_box()
      q.evaluate("()=>arm('mesh',timing.first,performance.now())")
      cv.click(position=dict(x=b['width']*.83,y=b['height']*.50))
      detail=complete(q)
      m1=validate(detail)
      assert m1['pressed']==[ids[0]]
      final=capture1('picked')
      count=int((abs(img-final).max(axis=2)>30).sum())
      assert count>30 and pixels(final)[0]>20
      emit('picks',dict(name=name,device=dev1,build=tag1,normal=preference,tree=t,mesh=m1,palette=list(map(pixels,[initial,img,final])),treePixels=change,meshPixels=count,renderer=cv.evaluate("c=>{let g=c.getContext('webgl2');return g.getParameter(g.getExtension('WEBGL_debug_renderer_info').UNMASKED_RENDERER_WEBGL)}")))
      log('verified tree and mesh '+name+' pixels '+str((change,count)))
     finally:ctx.close()


accelerated=pw.chromium.launch(executable_path=os.environ['MECHDEX_CHROMIUM'])
try:verifiedPicks()
finally:accelerated.close()
log('mesh verification finished')
