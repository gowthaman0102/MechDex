(()=>{
const now=()=>performance.now(), d=window.timing={long:[],draws:0,renders:0,events:0,changes:[]}
let state=d.entry={},ready,done
window.presented=new Promise(r=>ready=r)
new PerformanceObserver(list=>{for(const e of list.getEntries())d.long.push([e.startTime,e.duration])}).observe({type:'longtask',buffered:true})
function parts(){return Array.from(document.querySelectorAll('[data-part][aria-pressed=true]'),v=>v.dataset.part)}
const blue=0x0b8cba,orange=0xed7135
function colors(c){return JSON.parse(c.dataset.visible||'[]').map(([id,p,k])=>[id,k])}
function sync(){
 if(!state.draw||state.evidence)return
 let c=document.querySelector('canvas[data-visible]'),r=document.querySelector('.readout')
 if(!r||!c)return
 const ids=parts(),v=colors(c)
 let text=Array.from(r.querySelectorAll('p'),p=>p.textContent)
 const has=(id,k)=>v.some(([n,col])=>n===id&&col===k)
 if(state===d.entry){
  if(ids.length!==2||!r.textContent.includes('120')||!r.textContent.includes('blocked')||!Array.from(document.querySelectorAll('button')).some(x=>x.textContent==='Fit'&&!x.disabled))return
  const first=v.find(x=>x[1]===blue)?.[0],second=v.find(x=>x[1]===orange)?.[0]
  if(!first||!second||!ids.includes(first)||!ids.includes(second)||!text.some(t=>t.startsWith('Orange B')&&t.includes(second)))return
  d.first=first;d.second=second
 }else if(ids.length!==1||ids[0]!==state.target||!has(state.target,blue)||v.some(x=>x[1]===orange)||!text.some(t=>t.startsWith('Blue A')&&t.includes(state.target))||text.some(t=>t.startsWith('Orange B')))return
 const s=state,resolve=s===d.entry?ready:done
 s.evidence=now();s.pressed=ids;s.material=v
 requestAnimationFrame(()=>{s.frame1=now();requestAnimationFrame(()=>{s.frame2=now();resolve(true)})})
}
for(const key of ['drawElements','drawArrays']){
 const proto=WebGL2RenderingContext.prototype,fn=proto[key]
 proto[key]=function(...args){
  const out=fn.apply(this,args)
  d.draws++
  if(!state.draw&&(state===d.entry||state.event)){
   const v=colors(this.canvas)
   if(state===d.entry?v.some(x=>x[1]===orange):v.some(x=>x[0]===state.target&&x[1]===blue)&&!v.some(x=>x[1]===orange)){state.draw=now();state.drawIndex=d.draws}
  }
  return out
 }
}
new MutationObserver(events=>{
 for(const e of events)if(e.attributeName==='data-camera')d.renders++
 sync()
}).observe(document,{subtree:true,childList:true,attributes:true,characterData:true})
window.arm=(kind,target,command)=>{
 state={kind,target,previous:parts(),old:colors(document.querySelector('canvas')),command}
 d.changes.push(state)
 window.changed=new Promise(r=>done=r)
 state.armed=now()
}
addEventListener('pointerdown',()=>{if(state.kind&&!state.event)state.down=now()},true)
for(const evt of ['click','pointerup'])addEventListener(evt,e=>{
 if(!state.kind||state.event)return
 if(state.kind==='tree'?evt==='click'&&e.target.closest('[data-part]')?.dataset.part===state.target:evt==='pointerup'&&e.target.nodeName==='CANVAS'){
  state.event=now();d.events++;state.dispatch=now()-e.timeStamp
 }
},true)
})()