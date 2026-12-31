import base64
def studyR2(addr,stage,production=False):
 global base
 base=addr
 after=stage!='before'
 folder2=E/'r2'/stage
 folder2.mkdir(parents=True,exist_ok=True)
 dims=[(320,740),(390,844),(1366,768)]
 def check(test,good,**obs):
  emit('r2',dict(stage=stage,test=test,passed=bool(good),**obs))
  if after and not good:raise AssertionError((test,str(obs)[:210]))
 def snap(pg,label,t,shot=True):
  state=t.evaluate("""el=>{
   const bounds=e=>{if(!e)return null;let r=e.getBoundingClientRect(),pts=[[.5,.5],[.08,.5],[.92,.5],[.5,.11],[.5,.89]];return {rect:r.toJSON(),inside:r.top>=0&&r.left>=0&&r.right<=innerWidth+.1&&r.bottom<=innerHeight+.1,hit:pts.map(([i,j])=>e.contains(document.elementFromPoint(r.x+i*r.width,r.y+j*r.height)))}}
   let c=document.querySelector('canvas'),s=document.querySelector('input[type=range]'),n=document.querySelector('.dock input[type=number]')
   return {time:performance.now(),route:location.hash,role:'owner',viewport:[innerWidth,innerHeight,devicePixelRatio],scroll:scrollY,focus:[document.activeElement.tagName,document.activeElement.name],name:el.innerText,enabled:!el.disabled,action:bounds(el),canvas:bounds(c),buffer:c&&[c.width,c.height],camera:c?.dataset.camera,geometry:c?.dataset.visible,slider:bounds(s),raw:s?.value,number:n?.value,output:document.querySelector('.playback output')?.textContent,overflow:document.documentElement.scrollWidth>innerWidth}
  }""")
  if shot:
   if label.startswith(('picker','drop')):pg.wait_for_timeout(300)
   pg.screenshot(path=folder2/(label+'.png'))
  emit('r2Frames',dict(stage=stage,label=label,**state))
  return state
 def good(a):return a and a['inside'] and all(a['hit'])
 pg=account()
 pg.set_default_timeout(25000)
 data=(ROOT/'backend/samples/gap_65.step').read_bytes()
 name='carrier.step'
 try:
  pid=api(pg,'/projects','POST',201,data={'name':'foundry','minimum':100})['id']
  dst='/projects/'+pid
  mid=api(pg,dst+'/models','POST',201,data={'name':'Carrier · foundry'})['id']
  target=dst+'/models/'+mid
  for w,h in dims:
   pg.set_viewport_size(dict(width=w,height=h))
   visit(pg,dst,'.metrics')
   pg.evaluate('document.fonts.ready')
   a=pg.locator('.resumeUpload') if after else pg.locator('.dashboard')
   a.wait_for()
   st=snap(pg,'return-'+str(w),a)
   check('Return destination '+str(w),a.get_attribute('href')=='#'+target and '1 model · 0 versions' in pg.locator('.dashboard').inner_text() and 'Some checks are incomplete' not in pg.locator('.dashboard').inner_text(),summary=pg.locator('.dashboard').inner_text()[:340])
   if after:a.press('Enter')
   else:pg.locator('#models .item').first.click()
   file=pg.locator('input[type=file]')
   file.wait_for()
   pg.evaluate('document.fonts.ready')
   pg.wait_for_timeout(250)
   assert pg.url.endswith(target)
   btn=button(pg,'Upload STEP')
   st=snap(pg,'upload-'+str(w),btn)
   for kind in ['picker','drop']:
    if kind=='picker':file.set_input_files(dict(name=name,mimeType='application/octet-stream',buffer=data))
    else:
     file.evaluate("""(f,s)=>{let d=new DataTransfer();d.items.add(new File([Uint8Array.from(atob(s),a=>a.charCodeAt(0))],'carrier.step'));for(let type of ['dragover','drop'])f.dispatchEvent(new DragEvent(type,{dataTransfer:d,bubbles:true,cancelable:true}))}""",base64.b64encode(data).decode())
    pg.locator('.transfer button:enabled').first.wait_for()
    st=snap(pg,kind+'-'+str(w),btn)
    check('Submit '+kind+' '+str(w),st['enabled'] and not st['scroll'] and not st['overflow'] and good(st['action']) and name in pg.locator('#fileState').inner_text() and str(len(data)) in pg.locator('#fileState').inner_text(),bottom=st['action']['rect']['bottom'],hit=st['action']['hit'],scroll=st['scroll'])
    button(pg,'Remove file').click()
    assert btn.is_disabled()
    if not after:pg.evaluate('scrollTo(0,0)')
   if w==320:
    file.set_input_files(dict(name='精密传动器Δ'*22+'.step',mimeType='application/octet-stream',buffer=data))
    assert not pg.evaluate("document.documentElement.scrollWidth>innerWidth")
    button(pg,'Remove file').click()
  api(pg,dst+'/models','POST',201,data={'name':'Carrier alternative'})
  visit(pg,dst,'.metrics')
  pg.locator('#models .item').nth(1).wait_for()
  check('multiple destinations',not pg.locator('.resumeUpload').count() and pg.locator('#models .item').count()==2)
  dup=api(pg,'/projects','POST',201,data={'name':'foundry','minimum':0})['id']
  pg.goto(addr+'/?ids#/projects')
  pg.locator('.item').nth(1).wait_for()
  for x in [pid,dup]:
   item=pg.locator('.item[href$="'+x+'"]')
   r=item.evaluate("""async(el,id)=>{let m=el.querySelector('em'),n=Array.from(m.childNodes).find(x=>x.textContent.includes(id));if(!n)n=m;let rg=new Range();rg.selectNodeContents(n);getSelection().removeAllRanges();getSelection().addRange(rg);let selected=getSelection().toString(),clip='';document.addEventListener('copy',e=>{clip=getSelection().toString();e.preventDefault()},{once:true});let ok=document.execCommand('copy');return {display:m.innerText,dom:m.textContent,selected,clip,ok,href:el.getAttribute('href')}}""",x)
   check('Disambiguate UUID',all(x in r[k] for k in ['display','dom','selected','clip','href']) and r['ok'],**r)
 finally:pg.context.close()
 ctx,pg=own()
 try:
  for w,h in dims:
   pg.set_viewport_size(dict(width=w,height=h))
   visit(pg,lens(first),'canvas[data-visible]')
   pg.locator('.quickCheck').first.click()
   pg.wait_for_timeout(260)
   act=pg.locator('.readout .editDesign')
   st=snap(pg,'issue-'+str(w),act)
   check('selected laptop next action '+str(w),not st['overflow'] and (w!=1366 or good(st['action'])),bottom=st['action']['rect']['bottom'])
   if after:
    summary=pg.locator('.readout .resultSummary').inner_text()
    assert all(t in summary for t in ['35 mm','65 mm','100 mm'])
    tech=pg.locator('.readout .technical summary').first
    tech.press('Enter')
    assert 'Magenta witnesses' in pg.locator('.readout').inner_text()
    tech.press('Space')
    assert tech.evaluate('e=>e===document.activeElement')
  c=pg.locator('canvas')
  c.focus()
  for key in ['Control+=','Control+-','Control+0','Meta+=','Meta+-','Meta+0','Alt+ArrowRight','Control+ArrowUp','ArrowRight','Shift+ArrowRight','+','-']:
   pg.evaluate("()=>{window.ks=null;window.addEventListener('keydown',e=>{if(!['Control','Shift','Alt','Meta'].includes(e.key))ks={key:e.key,consumed:e.defaultPrevented} })}")
   start=c.get_attribute('data-camera')
   pg.keyboard.press(key)
   end=c.get_attribute('data-camera')
   result=pg.evaluate('ks')
   modified=key.startswith(('Control','Meta','Alt'))
   check('key '+key,result is not None and result['consumed']!=modified and (start==end)==modified,event=result,cameraChanged=start!=end)
 finally:ctx.close()
 for w,h,device in [(1366,768,'mouse'),(390,844,'touch'),(320,740,'keyboard')]:
  ctx=browser.new_context(viewport=dict(width=w,height=h),device_scale_factor=1,has_touch=device=='touch',reduced_motion='no-preference')
  ctx.add_cookies(owner.context.cookies(B))
  pg=ctx.new_page()
  pg.set_default_timeout(24000)
  pg.bring_to_front()
  try:
   for scenario,description in [('blocked',blocked),('narrow',fixtures['install_narrow']),('removal',fixtures['remove_blocked'])]:
    key=scenario+'-'+device+'-'
    pg.goto(addr+'/?s='+scenario+'#'+motion(description))
    cv=pg.locator('canvas[data-visible]');cv.wait_for()
    pg.wait_for_timeout(350)
    def act(label):
     action=button(pg,label)
     if device=='keyboard':
      for ix in range(140):
       if action.evaluate('e=>document.activeElement===e'):break
       pg.keyboard.press('Tab')
      assert action.evaluate('e=>document.activeElement===e')
      pg.keyboard.press('Enter')
     else:
      b=action.bounding_box()
      if b['y']<0 or b['y']+b['height']>h:
       pg.mouse.move(3,10);pg.mouse.wheel(0,int(b['y']+b['height']-h+32));pg.wait_for_timeout(350)
       b=action.bounding_box()
      x,y=b['x']+b['width']/2,b['y']+b['height']/2
      if device=='touch':pg.touchscreen.tap(x,y)
      else:pg.mouse.click(x,y)
    play=button(pg,'Play')
    snap(pg,key+'start',play)
    act('Play')
    pause=button(pg,'Pause');pause.wait_for()
    live=pg.evaluate("""async()=>{let t=performance.now(),rows=[];await new Promise(done=>{function tick(){let c=document.querySelector('canvas'),s=document.querySelector('input[type=range]'),p=document.querySelector('.playback button');let visible=e=>{let b=e.getBoundingClientRect();return b.y>=0&&b.bottom<=innerHeight&&b.x>=0&&b.right<=innerWidth};rows.push([performance.now(),+s.value,JSON.parse(c.dataset.visible),visible(c),visible(p),visible(s),scrollY]);if(performance.now()-t>530)done();else requestAnimationFrame(tick)}requestAnimationFrame(tick)});return rows}""")
    emit('continuity',dict(stage=stage,case=key,samples=live))
    snap(pg,key+'playing',pause)
    act('Pause')
    play.wait_for()
    pg.wait_for_timeout(100)
    frozen=snap(pg,key+'paused',play)
    assert frozen['raw']==pg.locator('input[type=range]').input_value()
    check('path '+key,all(all(t[3:6]) for t in live) and live[-1][1]>live[0][1] and good(frozen['action']) and not frozen['overflow'],frames=len(live),canvas=frozen['canvas']['rect'],scroll=frozen['scroll'],raw=frozen['raw'])
    if scenario=='narrow':
     for val in ['72.125','73.375']:
      button(pg,'Contact '+val).evaluate('e=>e.click()')
      pg.wait_for_timeout(100)
      pose2=snap(pg,key+'contact'+val,play)
      assert pose2['raw']==pose2['number']==val
    if scenario=='blocked' and device=='mouse':
     button(pg,'Restart').evaluate('e=>e.click()')
     pause.wait_for()
     snap(pg,key+'restart',pause)
     button(pg,'Replay').wait_for()
     shot=snap(pg,key+'end',button(pg,'Replay'))
     assert float(shot['raw'])==200
  finally:ctx.close()
 log('R2 direct inputs and paused playback completed '+stage)

studyR2(devbase,'dev')
with vite(p,Cpath,True) as addr:studyR2(addr,'after')
