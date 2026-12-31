row=>{
 const cells=[...row.querySelectorAll('td')],delta=row.querySelector('.delta')
 const grid=row.closest('.scroll'),vp=[innerWidth,innerHeight,devicePixelRatio]
 const parts=[],lines=[]
 function observe(name,el){
  const style=getComputedStyle(el),text=el.textContent.trim(),rect=el.getBoundingClientRect()
  const visible=el.checkVisibility({opacityProperty:true,visibilityProperty:true})
  let bounds=[],hits=[]
  let walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT)
  while(walker.nextNode()){
    const n=walker.currentNode
    if(!n.textContent.trim())continue
    let r=new Range();r.selectNodeContents(n)
    for(let b of r.getClientRects()){
     if(!b.width)continue
     const v=[b.x,b.y,b.width,b.height]
     bounds.push(v)
     lines.push({v,name})
     hits.push([.1,.5,.9].every(t=>el.contains(document.elementFromPoint(b.x+b.width*t,b.y+b.height/2))))
    }
  }
  const within=bounds.every(([x,y,w,h])=>x>=0&&y>=0&&x+w<=innerWidth&&y+h<=innerHeight)
  parts.push({name,text,visible,display:style.display,visibility:style.visibility,size:style.fontSize,rect:[rect.x,rect.y,rect.width,rect.height],bounds,hits,within,pass:visible&&within&&hits.length>0&&hits.every(Boolean)})
 }
 observe('change',delta)
 const summaries=[...row.querySelectorAll('.gapValue')].filter(e=>e.checkVisibility())
 summaries.forEach((s,i)=>{
   const key=i?'After':'Before'
   observe(key,s.closest('.compactSide,td').querySelector('.sideLabel'))
   observe(key+' values',s)
 })
 const overlap=lines.some(({v:[x,y,w,h],name},i)=>lines.slice(i+1).some(({v:[a,b,c,d],name:k})=>Math.min(x+w,a+c)-Math.max(x,a)>1&&Math.min(y+h,b+d)-Math.max(y,b)>1))
 const overflow=[document.documentElement,grid,row,...row.querySelectorAll('td,th,.gapValue,.gapValue>*')].some(e=>e.clientWidth&&e.scrollWidth>e.clientWidth+1)
 return {vp,budget:grid.clientWidth,top:row.getBoundingClientRect().top,parts,overlap,overflow,links:cells.map(c=>[...c.querySelectorAll('a')].map(a=>a.hash)),fit:!overflow&&!overlap&&parts.length===5&&parts.every(p=>p.pass),header:row.querySelector('th').innerText}
}