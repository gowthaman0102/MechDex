def revokeDuringUpload(addr):
 global base
 base=addr
 q1=account()
 q2=account()
 local=api(q1,'/projects','POST',201,data={'name':'Equipment clearance','minimum':100})['id']
 dest='/projects/'+local
 member=dest+'/members/'+api(q2,'/me')['id']
 api(q1,member,'PUT',data={'role':'engineer'})
 names=['Housing-'+'TransmissionStage'*4+str(k1) for k1 in range(2)]
 rec=[api(q1,dest+'/models','POST',201,data={'name':k1})['id'] for k1 in names]
 q2.set_viewport_size(dict(width=320,height=740))
 visit(q2,dest,'#models .item')
 for name1,mid in zip(names,rec):
  item=q2.locator('#models a').filter(has_text=name1)
  assert item.count()==1 and item.get_attribute('href').endswith(mid) and mid in item.inner_text()
 assert q2.evaluate('document.documentElement.scrollWidth<=innerWidth')
 log('Verified two long names with identical prefix and distinct full IDs at 320')
 q2.locator('#models a').filter(has_text=names[1]).press('Enter')
 q2.locator('input[type=file]').wait_for()
 waiting=[]
 q2.route('**/api/revisions',lambda route:waiting.append(route))
 q2.locator('input[type=file]').set_input_files(str(ROOT/'backend/samples/gap_65.step'))
 button(q2,'Upload STEP').click()
 for step in range(100):
  if waiting:break
  q2.wait_for_timeout(100)
 assert len(waiting)==1
 api(q1,member,'DELETE',204)
 with q2.expect_response(lambda r:r.url.endswith('/api/revisions') and r.request.method=='POST') as resp:waiting.pop().continue_()
 assert resp.value.status in [403,404]
 q2.get_by_text('Resource unavailable',exact=True).wait_for()
 assert not q2.locator('.work,canvas,dialog,input[type=file]').count() and not api(q1,'/revisions?project_id='+local)['items']
 log('Held actual STEP upload during withdrawal. Returned '+str(resp.value.status)+'. No revision created and no remaining private content.')
 q1.context.close();q2.context.close()
with vite(p,Cpath,True) as addr:revokeDuringUpload(addr)
