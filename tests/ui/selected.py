def reopenLive(site):
 global base
 base=site
 rolePage=account()
 finalOwner=owner
 finalIds=[dict(project=project,model=phys,route='#'+lens(b),parts=[i['id'] for i in api(owner,'/revisions/'+b['revision_id']+'?run_id='+b['run_id'])['parts']]) for b in (changed,second)]
 dest='/projects/'+finalIds[0]['project']
 member=dest+'/members/'+api(rolePage,'/me')['id']
 api(finalOwner,member,'PUT',data={'role':'viewer'})
 reqs=[]
 rolePage.on('request',lambda r:reqs.append([r.method,r.url.split('/api/')[-1]]) if '/api/' in r.url else None)
 rolePage.set_viewport_size(dict(width=390,height=844))
 rolePage.set_default_timeout(20000)
 try:
  visit(rolePage,dest,'#models .item')
  assert not rolePage.locator('button.createAction').count()
  for name,entry in [('R1',finalIds[0]),('R2',finalIds[1]),('R1',finalIds[0])]:
   visit(rolePage,dest+'/models/'+entry['model'],'h2.lineage')
   assert not rolePage.locator('input[type=file]').count()
   button(rolePage,'View in 3D · '+name).press('Enter')
   rolePage.locator('canvas[data-visible]').wait_for()
   assert rolePage.evaluate('location.hash')==entry['route']
   assert {i[0] for i in json.loads(rolePage.locator('canvas').get_attribute('data-visible'))}==set(entry['parts'])
   emit('selected',dict(role='viewer',path=entry['route'],label=name,controls=rolePage.locator('canvas').count(),visible=rolePage.locator('canvas').get_attribute('data-visible')))
   assert rolePage.locator('canvas').count()==1
  assert not any('/source' in u or m!='GET' for m,u in reqs)
  emit('restricted',dict(role='viewer',requests=reqs))
  button(rolePage,'Expand view').click()
  api(finalOwner,member,'DELETE',204)
  rolePage.reload()
  rolePage.get_by_text('Resource unavailable',exact=False).first.wait_for()
  assert not rolePage.locator('canvas,dialog[open],.readout,.work').count()
  log('Read-only viewer opened exact R1 R2 R1 from model library, no STEP or writes, expanded access withdrawal cleared.')
 finally:rolePage.context.close()
with vite(p,Cpath,True) as site0:reopenLive(site0)
