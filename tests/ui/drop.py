with vite(p,Cpath,True) as addr:
 base=addr
 def dropJourney():
  import base64
  q=account()
  pid=api(q,'/projects','POST',201,data={'name':'Corrected drop journey','minimum':100})['id']
  dest='/projects/'+pid
  mid=api(q,dest+'/models','POST',201,data={'name':'Casting'})['id']
  for sample1 in [65,110]:
   visit(q,dest+'/models/'+mid,'input[type=file]')
   if sample1==110:q.get_by_label('Intended parent').select_option(original)
   q.locator('input[type=file]').evaluate("""(el,body)=>{let dt=new DataTransfer(),bytes=Uint8Array.from(atob(body),a=>a.charCodeAt(0));dt.items.add(new File([bytes],'casting.stp'));for(let t of ['dragover','drop'])el.dispatchEvent(new DragEvent(t,{bubbles:true,dataTransfer:dt,cancelable:true}))}""",base64.b64encode((ROOT/('backend/samples/gap_'+str(sample1)+'.step')).read_bytes()).decode())
   button(q,'Upload STEP').evaluate("b=>{b.click();b.click()}")
   q.get_by_text('Gap '+str(sample1)+' mm',exact=False).first.wait_for(timeout=125000)
   receipts=[x for x in api(q,'/revisions?project_id='+pid)['items'] if x['model_id']==mid]
   if sample1==65:
    assert len(receipts)==1
    original=receipts[0]['id']
   else:assert len(receipts)==2 and any(x['parent_id']==original for x in receipts)
   log('Real drag upload and double click '+str(sample1)+' mm catalog '+str(len(receipts)))
  q.context.close()
 dropJourney()
log('Native zoom supplemental views and drop journey complete')
