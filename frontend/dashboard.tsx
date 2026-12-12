import {useState} from 'react'
import {Activity, ArrowRight, ArrowUpRight, Banknote, BookOpen, BriefcaseBusiness, Check,
  ChevronRight, CircleHelp, Clock3, FileText, FolderOpen, History, LayoutDashboard,
  Mail, Menu, MessageSquareText, Moon, Package, PanelLeftOpen, ReceiptText, Sparkles,
  Sun, Tag, Wallet} from 'lucide-react'
import type {LucideIcon} from 'lucide-react'
import {guide, money, titles} from './guide'
import type {Guide} from './guide'
import {Modal,Review,Source} from './review'
import type {Case,Demo} from './workspace'

export function Brand(){
  return <div className="brand"><svg viewBox="0 0 40 40" aria-hidden="true">
    {Array.from({length:10},(_,i)=><rect key={i} x="17" y="1" width="6" height="17" rx="3" transform={'rotate('+i*36+' 20 20)'}/>)}
  </svg>Fern</div>
}

function Balance({g,open}:{g:Guide;open:()=>void}) {
  return <button className="balance card" onClick={open}>
    <svg className="contour" viewBox="0 0 275 200" preserveAspectRatio="xMaxYMid slice" aria-hidden="true">
      <defs><linearGradient id="ember" x2="1" y2="1">
        <stop stopColor="#ffaf82"/><stop offset=".6" stopColor="#ff622c"/><stop offset="1" stopColor="#ff6230" stopOpacity="0"/>
      </linearGradient></defs>
      {Array.from({length:36},(_,i)=><ellipse key={i} cx={179+i*1.5} cy={112-i*.4} rx={70+i*1.62} ry={43+i*.35}
        transform={'rotate('+(-65+i*3.3)+' 193 101)'} stroke="url(#ember)" fill="none" strokeWidth=".85"/>)}
    </svg>
    <span className="cap"><Wallet/>Outstanding balance</span>
    <strong>{money(g.balance)}</strong>
    <span className="breakdown">View breakdown <ArrowUpRight/></span>
  </button>
}

function Metrics({g,inspect}:{g:Guide;inspect:(kind:string)=>void}) {
  const {delivery,price,payment,unit,billed,wire,original}=g
  const signed=delivery?.signed
  const rate=price?.basis?.agreed_unit_sen
  const transfer=wire?Number(wire.received_sen):null
  const applied=payment?.state==='Resolved' && payment.balance_sen===0
  const fraction=billed && signed!=null ? signed/billed : 0
  function label(icon:LucideIcon,title:string) {
    const Icon=icon
    return <span className="spread"><span className="cap"><span className="tile"><Icon/></span>{title}</span><ArrowUpRight/></span>
  }
  return <div className="metrics">
    <button className="card metric" onClick={()=>inspect('receipt')}>
      {label(Package,'Delivery')}
      <span className="number">{signed??'—'} <small>/ {billed??'—'} boxes</small></span>
      <span className="segments" aria-hidden="true">{Array.from({length:25},(_,i)=><i key={i} className={i<Math.round(fraction*25)?'fill':''}/>)}</span>
      <span className="muted">{delivery?.final_unshipped ? delivery.final_unshipped+' confirmed unshipped' :
        delivery?.unverified!=null ? delivery.unverified+' boxes unverified' : 'Checking signed receipts'}</span>
    </button>
    <button className="card metric" onClick={()=>inspect(rate?'agreement':'invoice')}>
      {label(Tag,'Pricing')}
      <span className="number">{money(unit)} <small>/ box billed</small></span>
      <span className="bars" aria-hidden="true"><i style={{width:unit?Math.min(100,(rate??2000)/unit*100)+'%':'0%'}}/></span>
      <span className="muted">{rate ? money(rate)+' agreed per box':'Customer claims RM20 per box'}</span>
    </button>
    <button className="card metric" onClick={()=>inspect('transfer')}>
      {label(Banknote,'Payment')}
      <span className="number">{money(transfer)} <small>{applied?'applied':'received'}</small></span>
      <span className="meter" aria-hidden="true"><i style={{width:original && transfer?Math.min(100,transfer/original*100)+'%':'0%'}}/></span>
      <span className="muted">{applied?'Reminders '+payment.reminders:transfer && original?
        Math.round(transfer/original*100)+'% of the original bill':'Checking transfer'}</span>
    </button>
  </div>
}

function Ledger({g}:{g:Guide}) {
  const posted=g.delivery?.completion?.posted_sen
  const applied=g.payment?.state==='Resolved' && g.payment.basis?.amount_sen
  return <>
    <p className="muted">{g.bill?.invoice} · Malaysian ringgit</p>
    <div className="pair"><span>{g.billed} boxes × {money(g.unit)}</span><b>{money(g.original)}</b></div>
    <div className="pair"><span>Posted credits</span><b>{posted?'−'+money(posted):'None'}</b></div>
    <div className="pair"><span>Payment applied</span><b>{applied?'−'+money(applied):'None'}</b></div>
    <div className="pair"><strong>Still due</strong><strong>{money(g.balance)}</strong></div>
    {g.payment?.reminders && <p>Reminders · {g.payment.reminders}</p>}
    {g.step==='billing' && <p>Approved credits are waiting for billing confirmation.</p>}
  </>
}

const pages={Overview:LayoutDashboard, Evidence:FolderOpen, Messages:MessageSquareText, Activity:History}
type Page=keyof typeof pages
type Panel='review'|'help'|'balance'|'source'|'menu'
function Timeline({g}:{g:Guide}) {
  return <div className="feed">{g.item.history.slice().reverse().map(h=><article key={h.seq}>
    <span className="tile"><Clock3/></span>
    <div><strong>{h.kind.replaceAll('_',' ')}</strong><p>{h.actor} · Evidence version {h.facts_revision}</p>
    {h.details.outcome_reason && <p>{h.details.outcome_reason}</p>}</div>
  </article>)}</div>
}

export function Dashboard({item,demo,refresh,error}:{
  item:Case;demo:Demo;refresh:()=>Promise<void>;error:string
}) {
  const g=guide(item,demo)
  const agent=demo.router==='openai'
  const latest=item.runs.filter(r=>r.operation==='interpret').at(-1)
  const failed=agent && latest?.status==='failed'
  const dispute=demo.active?'/?case='+encodeURIComponent(demo.active):'/'
  const [page,setPage]=useState<Page>('Overview')
  const [panel,setPanel]=useState<Panel>()
  const [record,setRecord]=useState('')
  const [dark,setDark]=useState(()=>localStorage.getItem('fern-theme')==='dark')
  const [index,heading,description,button]=g.action
  const waiting=g.step==='loading'||g.step==='recheck'
  function close(){setPanel(undefined)}
  function navigate(p:Page){setPage(p);close();window.scrollTo(0,0)}
  function source(ref:string){setRecord(ref);setPanel('source')}
  function inspect(kind:string) {
    const matches=g.records.filter(r=>r.kind===kind)
    if(matches.length===1) source(matches[0].ref)
    else navigate('Evidence')
  }
  function act(){
    if(g.step==='waiting')location.assign(g.saved)
    else if(g.step==='manual')location.assign(g.tools+'#issues')
    else if(g.step==='closed')navigate('Activity')
    else setPanel('review')
  }
  const nav=<>
    <div className="nav-label">Workspace</div>
    {(Object.keys(pages) as Page[]).map(name=>{
      const Icon=pages[name]
      return <button key={name} aria-current={page===name?'page':undefined} onClick={()=>navigate(name)}>
        <Icon/>{name}{name==='Evidence' && <small>{g.records.length}</small>}</button>
    })}
    <div className="nav-label">Cases</div>
    {agent && <a href="/"><Sparkles/>AI inbox</a>}
    <a href={dispute} className={!g.checkpoint?'current':''}><BriefcaseBusiness/>Live dispute</a>
    <a href={g.saved} className={g.checkpoint?'current':''}><BookOpen/>Saved example</a>
    <a href="/?case=D01&tools=1#intake"><ReceiptText/>Receipt practice</a>
    <div className="nav-bottom">
      <a href={g.tools}><PanelLeftOpen/>Full workspace<ArrowUpRight/></a>
      <div className="profile"><span>AR</span><div><b>Invoice clerk</b><small>Accounts receivable</small></div></div>
    </div>
  </>
  const records=<div className="records">{!g.records.length && <p>Waiting for the assistant to match the records.</p>}
    {g.records.map(r=><button key={r.ref} className="choice" onClick={()=>source(r.ref)}>
      <FileText/><span><b>{titles[r.kind]||r.kind.replaceAll('_',' ')}</b><small>{r.role} · Version {r.ref.split('@').at(-1)}</small></span><ChevronRight/>
    </button>)}</div>
  return <div className={'desk'+(dark?' dark':'')}>
    <aside><Brand/><nav>{nav}</nav></aside>
    <main>
      <div className="topline spread">
        <div className="crumb"><button className="mobile round" aria-label="Open menu" onClick={()=>setPanel('menu')}><Menu/></button>
          <span>Fern Distribution</span><ChevronRight/><b>{g.bill?.invoice||'Invoice review'}</b>
        </div>
        <div className="utilities">
          <span className={'mode'+(failed?' failed':'')}>{!agent?'Demo · Fixed rules':failed?'AI review failed':
            latest?.trace?.model?'AI agent · '+String(latest.trace.model).replace(/-\d{4}-\d{2}-\d{2}$/,''):'AI agent'}</span>
          <button className="round" aria-label={dark?'Light mode':'Dark mode'} onClick={()=>{
            localStorage.setItem('fern-theme',dark?'light':'dark');setDark(!dark)
          }}>{dark?<Sun/>:<Moon/>}</button>
          <button className="round" aria-label="How it works" onClick={()=>setPanel('help')}><CircleHelp/></button>
        </div>
      </div>
      {error && <p role="alert">{error} <a href="">Refresh</a></p>}
      {failed && <div className="banner" role="alert">AI analysis failed. {latest.error} <a href={g.tools+'#issues'}>Review message</a></div>}
      {g.checkpoint && <div className="banner">Saved shortage example · Separate invoice with warehouse and sales evidence. <a href={dispute}>Return to live dispute</a></div>}
      <div className="page-heading spread">
        <div className="cap"><h1>{page==='Overview'?'Invoice dispute':page}</h1>
          <span className={'badge'+(item.state==='Closed'?' done':'')}>{item.state}</span></div>
        {page==='Overview' && <ol className="steps" aria-label="Case progress">
          {['Review','Evidence','Resolution','Update'].map((text,i)=><li key={text}
            className={i<index?'past':''} aria-current={index===i?'step':undefined}>
            <span>{i<index?<Check/>:i+1}</span>{text}</li>)}
        </ol>}
      </div>
      {page==='Overview'?<>
        <div className="summary-grid">
          <Balance g={g} open={()=>setPanel('balance')}/>
          <article className="card customer">
            <div className="spread"><span className="cap"><span className="tile"><Mail/></span>Customer message</span>
              <button className="round" aria-label="View messages" onClick={()=>navigate('Messages')}><ArrowUpRight/></button></div>
            <blockquote>“{g.opening.body.replace(/ Invoice INV-D\d+\.$/,'')}”</blockquote>
          </article>
        </div>
        <div className="section-head spread"><h2>Claim breakdown</h2>
          <button className="subtle" onClick={()=>navigate('Evidence')}>View evidence <ArrowUpRight/></button></div>
        <Metrics g={g} inspect={inspect}/>
        <section className="next card" aria-live="polite">
          <span className="spark"><Sparkles/></span>
          <div><span className="eyebrow">{g.step==='closed'||g.step==='waiting'?'Case outcome':'Next action'}</span>
            <h2>{heading}</h2><p>{description}</p></div>
          <button disabled={waiting} className="primary" onClick={act}>{button}<ArrowRight/></button>
        </section>
        <div className="under spread">
          <button className="subtle" onClick={()=>navigate('Activity')}><Activity/>Case activity<ChevronRight/></button>
          <span>Fictional records · Simulated payments and messages</span>
        </div>
      </>:<section className="card content">
        {page==='Evidence' && <><h2>Current source records</h2><p className="muted">Open a record to verify its original row. Earlier versions are in the full workspace.</p>{records}</>}
        {page==='Messages' && <>
          <h2>Incoming messages</h2>
          {item.messages.map(m=><article key={m.id} className="match"><strong>{m.sender}</strong>
            <p>{m.body}</p>{m.attachments.map(a=><small key={a.position}>{a.filename} · {a.status} {a.reason}</small>)}</article>)}
          <h2>Customer updates</h2>
          {!item.updates.length && <p>No updates sent yet.</p>}
          {item.updates.map(u=><article className="match" key={u.version}>
            <strong>Sent {u.preview.kind} update</strong>{u.historical && <small> · Earlier evidence version</small>}<blockquote>{u.preview.text}</blockquote>
            <details><summary>Send receipt</summary>{u.receipt.id}</details></article>)}
        </>}
        {page==='Activity' && <><h2>Case history</h2><Timeline g={g}/>
          <details><summary>Decision receipts</summary>{item.decisions.map(d=><p key={d.id}>{d.decision} · {d.id} · {d.preview.text}</p>)}</details>
          <details><summary>Interpretation trace</summary><pre>{JSON.stringify(item.runs,null,2)}</pre></details></>}
        <button className="secondary" onClick={()=>navigate('Overview')}>Back to overview</button>
      </section>}
    </main>
    {panel==='menu' && <Modal title="Fern" close={close}><nav>{nav}</nav></Modal>}
    {panel==='balance' && <Modal title="Invoice breakdown" close={close}><Ledger g={g}/></Modal>}
    {panel==='source' && <Source guide={g} record={record} close={close}/>}
    {panel==='review' && <Review guide={g} refresh={refresh} close={close}/>}
    {panel==='help' && <Modal title="How it works" close={close}>
      <p>You’re the accounts receivable clerk at Fern Distribution. A customer disputes the bill. Decide whether to keep sending reminders.</p>
      <ol className="instructions"><li>Inspect the signed receipt, price and bank transfer by selecting the claim cards.</li>
      <li>Follow the next action. Choose a warehouse reply to see how the evidence changes the outcome.</li>
      <li>Review each proposed correction and payment. Send a final update only when the records support it.</li></ol>
      <p>The saved example is a separate confirmed shortage. Use the full workspace for editing, imports and earlier source versions.</p>
      <p className="muted">{agent?'OpenAI interprets submitted messages and invoice matches. Use fictional data only.':'Local rules interpret the example.'} All postings and messages are simulated.</p>
      <button className="primary" onClick={close}>Got it <Check/></button>
    </Modal>}
  </div>
}
