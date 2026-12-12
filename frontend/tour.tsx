import {useLayoutEffect, useRef, useState} from 'react'
import {ArrowRight, Check} from 'lucide-react'

const inbox = [
  ['.examples', 'Try a customer message', 'Pick Full walkthrough to follow a dispute from claim to payment. You can edit any example before sending it to the agent.'],
  ['.browse', 'Make your own case', 'Explore ten fictional invoices. Insert a number, then describe a delivery, price or payment issue in your own words.'],
  ['.actions .primary', 'Ask the agent', 'Select Analyze with AI when your message is ready. The agent will look for matching records. You control every approval.']
]
const overview = [
  ['.next .primary', 'Follow the next action', 'Start here each time the case moves forward. Review the evidence before confirming a claim or approving a change.'],
  ['.crumb', 'Return to any dispute', 'Open My cases here or from the menu to switch disputes. Each has its own evidence, messages and activity.']
]

export function Tour({stage,close}:{stage:'inbox'|'overview';close:()=>void}) {
  const steps=stage==='inbox'?inbox:overview
  const [index,setIndex]=useState(0)
  const [selector,title,body]=steps[index]
  const last=index===steps.length-1
  const dialog=useRef<HTMLDialogElement>(null)
  const halo=useRef<HTMLDivElement>(null)
  const card=useRef<HTMLDivElement>(null)
  function finish(skip:boolean) {
    localStorage.setItem('fern-tour',skip || stage==='overview'?'done':'overview')
    close()
  }
  useLayoutEffect(()=>{
    const el=dialog.current!
    el.showModal()
    return ()=>el.close()
  },[])
  useLayoutEffect(()=>{
    const target=document.querySelector<HTMLElement>(selector)!
    const tip=card.current!
    const ring=halo.current!
    function place(){
      const rect=target.getBoundingClientRect()
      const clearance=tip.offsetHeight+28
      if(rect.top<clearance && innerHeight-rect.bottom<clearance){
        // On a small screen make space for the card above or below the control.
        const above=clearance-rect.top
        window.scrollBy(0,scrollY>=above ? -above : rect.bottom+clearance-innerHeight)
      }
      const {left,top,bottom,width,height}=target.getBoundingClientRect()
      Object.assign(ring.style,{left:left-4+'px',top:top-4+'px',width:width+8+'px',height:height+8+'px'})
      const x=Math.min(innerWidth-tip.offsetWidth-12,Math.max(12,left+width/2-tip.offsetWidth/2))
      const y=bottom+tip.offsetHeight+28<=innerHeight ? bottom+16 : top-tip.offsetHeight-16
      tip.style.left=x+'px'
      tip.style.top=Math.max(10,y)+'px'
    }
    target.scrollIntoView({block:'center',behavior:'instant'})
    const observer=new ResizeObserver(place)
    observer.observe(target)
    observer.observe(tip)
    place()
    window.addEventListener('resize',place)
    return ()=>{
      observer.disconnect()
      window.removeEventListener('resize',place)
    }
  },[selector])
  return <dialog className="tour" ref={dialog} aria-label="Fern tour"
    onCancel={e=>{e.preventDefault();finish(true)}}>
    <div ref={halo} className="halo"/>
    <div ref={card} className="tour-card">
      <div className="spread"><span className="eyebrow">{stage==='inbox'?'Welcome to Fern':'Your case'} · {index+1} / {steps.length}</span>
        <button className="subtle" onClick={()=>finish(true)}>Skip tour</button></div>
      <div aria-live="polite"><h2>{title}</h2><p>{body}</p></div>
      <div className="cap">
        {index>0 && <button className="subtle" onClick={()=>setIndex(index-1)}>Back</button>}
        <button className="primary" onClick={()=>last?finish(false):setIndex(index+1)}>
          {last?<>{stage==='inbox'?'Start exploring':'Got it'}<Check/></>:<>Next<ArrowRight/></>}</button>
      </div>
    </div>
  </dialog>
}
