def longtest(addr):
 global base
 base=addr
 model1=model()
 part1,part2=uid(),uid()
 def data1(x):return assembly([(part1,box(0)),(part2,__import__("cadquery").Solid.makeCylinder(9,20,(x+9,10,0)))])
 before1=upload(model1,data1(86.123456789),minimum=100)
 orig=bundle(before1['id'])
 api(owner,root,'PATCH',data={'minimum':60})
 try:mod=bundle(before1['id'],True)
 finally:api(owner,root,'PATCH',data={'minimum':100})
 for width in [304,320,359,360,367,390,631,768,1366]:
  rev.set_viewport_size(dict(width=width,height=844))
  visit(rev,path(mod,orig),'.comparison tbody tr')
  row=rev.locator('.comparison tbody tr').first
  settle(rev)
  row.evaluate('r=>scrollBy(0,Math.floor(r.getBoundingClientRect().top))')
  settle(rev)
  val=row.evaluate(read(LIB/'visibility.js'))
  emit('long',dict(**val))
  log(f'long {width} '+str([val['fit'],val['overflow'],val['overlap']]))
  assert not val['overflow'] and not val['overlap']
  assert len(row.locator('.gapValue strong:visible').first.inner_text())>=10
  if width<700:assert val['fit']
  if width in (320,390):rev.screenshot(path=E/f'long-{width}.png')
with vite(p,Cpath,True) as addr:longtest(addr)
log('real precision fixture complete')
