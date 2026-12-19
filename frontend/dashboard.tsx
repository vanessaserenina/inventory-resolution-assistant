import {useEffect, useState} from 'react'
import {Activity, ArrowRight, ArrowUpRight, Banknote, BookOpen, BriefcaseBusiness, Check,
  ChevronRight, CircleHelp, Clock3, FileText, FolderOpen, History, LayoutDashboard,
  Mail, Menu, MessageSquareText, Moon, Package, PanelLeftOpen, ReceiptText, Sparkles,
  RefreshCw, Sun, Tag, Wallet} from 'lucide-react'
import type {LucideIcon} from 'lucide-react'
import {guide, money, titles} from './guide'
import type {Guide} from './guide'
import {Modal,Review,Source} from './review'
import {IssueEditor} from './issues'
import {Investigations} from './delivery'
import {FindingSummary} from './review-summary'
import {ActivityRecords} from './activity'
import {Tour} from './tour'
import {preference, remember, startDispute, startsDark} from './visit'
import {Communication} from './communication'
import {actorLabel, request, retryAnalysis} from './workspace'
import type {Case,Demo} from './workspace'

export function Brand(){
  return <div className="brand"><img src="/assets/fern.svg" alt=""/>Fern</div>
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
    <span className="cap"><Wallet/>{g.balance==null?'Invoice total':'Outstanding balance'}</span>
    <strong>{money(g.balance??g.original)}</strong>
    <span className="breakdown">{g.balance==null?'View invoice':'View breakdown'} <ArrowUpRight/></span>
  </button>
}

function Metrics({g,inspect}:{g:Guide;inspect:(kind:string)=>void}) {
  const {delivery,price,payment,unit,billed,wire,original}=g
  const signed=delivery?.signed
  const rate=price?.basis?.agreed_unit_sen
  const comparison=rate
  const transfer=wire?Number(wire.received_sen):null
  const applied=payment?.state==='Resolved' && !!payment.basis?.amount_sen
  const fraction=billed && signed!=null ? signed/billed : 0
  function label(icon:LucideIcon,title:string) {
    const Icon=icon
    return <span className="spread"><span className="cap"><span className="tile"><Icon/></span>{title}</span><ArrowUpRight/></span>
  }
  return <div className="metrics">
    {delivery && <button className="card metric" onClick={()=>inspect('receipt')}>
      {label(Package,'Delivery')}
      <span className="number">{signed??'—'} <small>/ {billed??'—'} units</small></span>
      <span className="segments" aria-hidden="true">{Array.from({length:25},(_,i)=><i key={i} className={i<Math.round(fraction*25)?'fill':''}/>)}</span>
      <span className="muted">{delivery?.final_unshipped ? delivery.final_unshipped+' confirmed unshipped' :
        delivery?.unverified!=null ? delivery.unverified+' units unverified' : 'Checking signed receipts'}</span>
    </button>}
    {unit!=null && price && <button className="card metric" onClick={()=>inspect(rate?'agreement':'invoice')}>
      {label(Tag,'Pricing')}
      <span className="number">{money(unit)} <small>/ unit billed</small></span>
      <span className={comparison==null?'bars billed-only':'bars'} aria-hidden="true">
        {comparison!=null && <i style={{width:unit?Math.min(100,comparison/unit*100)+'%':'0%'}}/>}
      </span>
      <span className="muted">{rate!=null ? money(rate)+' agreed per unit':comparison!=null?
        'Customer claims '+money(comparison)+' per unit':billed+' units billed'}</span>
    </button>}
    {payment && !wire && <button className="card metric" onClick={()=>inspect('invoice')}>
      {label(Banknote,'Payment')}
      <span className="number missing-reference">{g.missingTransfer?'No matching transfer':'Needs review'}</span>
      <span className="muted">Check the invoice and payment reference</span>
    </button>}
    {payment && wire && <button className="card metric" onClick={()=>inspect('transfer')}>
      {label(Banknote,'Payment')}
      <span className="number">{money(transfer)} <small>{applied?'applied':'received'}</small></span>
      <span className="meter" aria-hidden="true"><i style={{width:original && transfer?Math.min(100,transfer/original*100)+'%':'0%'}}/></span>
      <span className="muted">{applied?'Payment applied':transfer && original?
        Math.round(transfer/original*100)+'% of the original bill':'Checking transfer'}</span>
    </button>}
  </div>
}

function Ledger({g}:{g:Guide}) {
  const posted=g.item.ledger?.credit_sen ?? g.delivery?.completion?.posted_sen ?? g.price?.completion?.posted_sen
  const applied=g.item.ledger?.applied_sen ?? (g.payment?.state==='Resolved' && g.payment.basis?.amount_sen)
  return <>
    <p className="muted">{g.invoiceLabel} · Malaysian ringgit</p>
    <div className="pair"><span>{g.billed} units × {money(g.unit)}</span><b>{money(g.original)}</b></div>
    <div className="pair"><span>Posted credits</span><b>{posted?'−'+money(posted):'None'}</b></div>
    <div className="pair"><span>Payment applied</span><b>{applied?'−'+money(applied):'None'}</b></div>
    <div className="pair"><strong>Still due</strong><strong>{money(g.balance)}</strong></div>
    {g.step==='billing' && <p>Approved credits are waiting for billing confirmation.</p>}
  </>
}

const pages={Overview:LayoutDashboard, Evidence:FolderOpen, Messages:MessageSquareText, Activity:History}
type Page=keyof typeof pages|'Review matches'|'Review findings'
type Panel='review'|'help'|'balance'|'source'|'menu'
function Timeline({g}:{g:Guide}) {
  return <div className="feed">{g.item.history.slice().reverse().map(h=><article key={h.seq}>
    <span className="tile"><Clock3/></span>
    <div><strong>{h.kind.replaceAll('_',' ')}</strong><p>{actorLabel(h.actor)} · Evidence version {h.facts_revision}</p>
    {h.kind==='update_sent' && <p>{g.item.updates.find(u=>u.receipt.id===h.details.id)?.preview.text}</p>}
    {h.details.outcome_reason && <p>{h.details.outcome_reason}</p>}</div>
  </article>)}</div>
}

export function Dashboard({item,demo,refresh,error}:{
  item:Case;demo:Demo;refresh:()=>Promise<void>;error:string
}) {
  const g=guide(item,demo)
  const agent=demo.router==='openai'
  const latest=item.runs.filter(r=>r.operation==='interpret').at(-1)
  const failed=agent && latest?.status==='failed' && latest.facts_revision===item.facts_revision && item.state!=='Closed'
  const [retrying,setRetrying]=useState(false)
  const [retryError,setRetryError]=useState('')
  const reason=latest?.trace?.failure
  const timedOut=reason==='timeout'||reason==='deadline'
  const limited=reason==='limit'||item.ai_remaining===0
  const dispute=demo.active?'/?case='+encodeURIComponent(demo.active):'/'
  const [tour,setTour]=useState(()=>agent && preference('fern-tour')!=='done')
  const [followup,setFollowup]=useState('')
  const [messageId,setMessageId]=useState(()=>crypto.randomUUID())
  const [sending,setSending]=useState(false)
  const [failure,setFailure]=useState('')
  async function submitFollowup(){
    setSending(true);setFailure('')
    try {
      await request('/inbox/events',{sender:'customer',message_id:messageId,thread_ref:item.id,text:followup})
      await refresh()
      setFollowup('');setMessageId(crypto.randomUUID())
      navigate(item.issues.length && !g.sentQuestion && !item.clarification?'Review matches':'Overview')
    } catch(e){setFailure((e as Error).message)} finally {setSending(false)}
  }
  const [page,setPage]=useState<Page>('Overview')
  const [panel,setPanel]=useState<Panel>()
  const [record,setRecord]=useState('')
  const [dark,setDark]=useState(startsDark)
  const [index,heading,description,button]=g.action
  const waiting=g.step==='loading'||g.step==='recheck'
  useEffect(()=>{
    if(page==='Overview')window.scrollTo(0,0)
  },[g.step,page])
  function sourceLink(ref:string,label:string) {
    return <button className="record-link" key={ref} onClick={()=>source(ref)}><FileText/>{titles[g.records.find(r=>r.ref===ref)?.kind||'']||label}</button>
  }
  const reviewProps={item,refresh,sourceLink}
  function close(){setPanel(undefined)}
  function navigate(p:Page){setPage(p);close();window.scrollTo(0,0)}
  async function retry() {
    if(!failed || retrying || limited)return
    setRetryError('')
    setRetrying(true)
    try {
      await retryAnalysis(item,latest)
    } catch(e) {
      setRetryError((e as Error).message)
    } finally {
      try {await refresh()} catch {setRetryError('Refresh this case to check the latest result.')}
      setRetrying(false)
    }
  }
  function source(ref:string){setRecord(ref);setPanel('source')}
  function inspect(kind:string) {
    const matches=g.records.filter(r=>r.kind===kind)
    if(matches.length===1) source(matches[0].ref)
    else navigate('Evidence')
  }
  function act(){
    if(g.step==='awaiting')navigate('Messages')
    else if(g.step==='waiting')location.assign(agent?'/?cases':g.saved)
    else if(g.step==='manual' && item.issues.length)navigate('Review findings')
    else if(g.step==='closed')navigate('Activity')
    else setPanel('review')
  }
  const asking=g.step==='clarification'||g.step==='awaiting'
  const replyForm=agent && item.state!=='Closed' && <div className="reply-entry">
    <label>Customer follow-up<textarea rows={2} value={followup} maxLength={2000} disabled={sending || waiting}
      placeholder="Paste the customer’s reply here" onChange={e=>{setFollowup(e.target.value);setMessageId(crypto.randomUUID())}}/></label>
    <button className="primary" disabled={sending || waiting || !followup.trim() || item.ai_remaining===0}
      onClick={submitFollowup}>{sending?'Checking…':'Analyze follow-up'}<ArrowRight/></button>
    {item.ai_remaining===0 && <p role="status">AI limit reached. You can still review the case manually.</p>}
    {failure && <p role="alert">{failure}</p>}
  </div>
  const nav=<>
    <div className="nav-label">This case</div>
    <div className="case-nav">{(Object.keys(pages) as (keyof typeof pages)[]).map(name=>{
      const Icon=pages[name]
      return <button key={name} aria-current={page===name?'page':undefined} onClick={()=>navigate(name)}>
        <Icon/>{name}{name==='Evidence' && <small>{g.records.length}</small>}</button>
    })}</div>
    <div className="nav-label">Cases</div>
    {agent ? <>
      <a href="/?cases"><BriefcaseBusiness/>My cases</a>
      <a href="/" onClick={startDispute}><Sparkles/>New dispute</a>
    </> : <>
    <a href={dispute} className={!g.checkpoint?'current':''}><BriefcaseBusiness/>Live dispute</a>
    <a href={g.saved} className={g.checkpoint?'current':''}><BookOpen/>Saved example</a>
    <a href="/?case=D01&tools=1#intake"><ReceiptText/>Receipt practice</a></>}
    <div className="nav-bottom">
      {!agent && <a href={g.tools}><PanelLeftOpen/>Full workspace<ArrowUpRight/></a>}
      <div className="profile"><span>AR</span><div><b>Invoice clerk</b><small>Accounts receivable</small></div></div>
    </div>
  </>
  const records=<div className="records">{!g.records.length && <p>No records matched yet. Review the invoice number and claims on Overview.</p>}
    {g.records.map(r=><button key={r.ref} className="choice" onClick={()=>source(r.ref)}>
      <FileText/><span><b>{titles[r.kind]||r.kind.replaceAll('_',' ')}</b><small>{r.role} · Version {r.ref.split('@').at(-1)}</small></span><ChevronRight/>
    </button>)}</div>
  return <div className={'desk'+(dark?' dark':'')}>
    <aside><Brand/><nav>{nav}</nav></aside>
    <main>
      <div className="topline spread">
        <div className="crumb"><button className="mobile round" aria-label="Open menu" onClick={()=>setPanel('menu')}><Menu/></button>
          {agent && <span><a href="/?cases">My cases</a></span>}<ChevronRight/><b>{g.invoiceLabel}</b>
        </div>
        <div className="utilities">
          <span className={'mode'+(failed?' failed':'')}>{!agent?'Fixed rules':failed?'AI review failed':
            latest?.trace?.model?'AI agent · '+String(latest.trace.model).replace(/-\d{4}-\d{2}-\d{2}$/,''):'AI agent'}</span>
          <button className="round" aria-label={dark?'Light mode':'Dark mode'} onClick={()=>{
            remember('fern-theme',dark?'light':'dark');setDark(!dark)
          }}>{dark?<Sun/>:<Moon/>}</button>
          <button className="round" aria-label="How it works" onClick={()=>setPanel('help')}><CircleHelp/></button>
        </div>
      </div>
      {error && <p role="alert">{error} <a href="">Refresh</a></p>}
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
        {failed && <section className="next card" aria-live="polite" aria-busy={retrying}>
          <span className="spark"><Clock3/></span>
          <div><span className="eyebrow">Message saved</span>
            <h2>{retrying?'Checking the message…':limited?'AI limit reached':timedOut?'Analysis timed out':'The agent couldn’t finish'}</h2>
            <p>{retrying?'The agent is matching the saved message to invoice records.':
              limited?(reason==='limit'?latest.error:'This visit has no AI calls left.'):
              'Retry with the same message. This uses one AI call.'}</p>
            {!limited && <button className="subtle manual-review" disabled={retrying} onClick={()=>navigate('Review matches')}>
              Review manually <ArrowUpRight/></button>}
            {retryError && <p role="alert">{retryError} <a href="">Refresh case</a></p>}
          </div>
          {limited?<button className="primary" onClick={()=>navigate('Review matches')}>Review manually <ArrowRight/></button>:
            <button className="primary" disabled={retrying} onClick={retry}><RefreshCw/>{retrying?'Retrying…':'Retry analysis'}</button>}
        </section>}
        {(!failed || item.issues.length>0) && <section className="next card" aria-live="polite">
          <span className="spark"><Sparkles/></span>
          <div><span className="eyebrow">{g.step==='closed'||g.step==='waiting'?'Case outcome':'Next action'}</span>
            <h2>{heading}</h2><p>{description}</p></div>
          <button disabled={waiting} className="primary" onClick={act}>{button}<ArrowRight/></button>
        </section>}
        {asking && !failed && <section className="card question-card">
          <div className="cap"><Mail/>{g.sentQuestion?'Sent to customer':'Suggested reply'}</div>
          <blockquote>{g.sentQuestion?.preview.text ?? item.clarification?.question}</blockquote>
          {replyForm}
          <button className="subtle" onClick={()=>navigate('Review matches')}>Review manually <ArrowUpRight/></button>
        </section>}
        <div className="summary-grid">
          {g.bill && <Balance g={g} open={()=>g.balance==null?inspect('invoice'):setPanel('balance')}/>}
          <article className="card customer">
            <div className="spread"><span className="cap"><span className="tile"><Mail/></span>Customer message</span>
              <button className="round" aria-label="View messages" onClick={()=>navigate('Messages')}><ArrowUpRight/></button></div>
            <blockquote>“{g.reviewMessage.body}”</blockquote>
            {g.latestCustomer.id!==g.reviewMessage.id && <p><b>Customer follow-up</b> · {g.latestCustomer.body}</p>}
          </article>
        </div>
        {g.bill && <>
        <div className="section-head spread"><h2>{g.walkthrough?'Claim breakdown':'Invoice details'}</h2>
          <button className="subtle" onClick={()=>navigate('Evidence')}>View evidence <ArrowUpRight/></button></div>
        <Metrics g={g} inspect={inspect}/>
        </>}
        {!asking && !g.walkthrough && g.run?.facts_revision===item.facts_revision && !!g.run.result?.claims.length && <details className="card content findings">
          <summary>Review the agent’s findings</summary>
          {g.run.result.claims.map((c,i)=>{
            const finding=g.run?.result?.inspection?.[c.category]
            return <div className="match" key={i}>
              <strong>{c.category}</strong> · “{c.span}”
              {finding && <FindingSummary item={item} f={finding} category={c.category}/>}
            </div>
          })}
        </details>}
        <div className="under spread">
          <button className="subtle" onClick={()=>navigate('Activity')}><Activity/>Case activity<ChevronRight/></button>
           {item.issues.length>0 && g.step!=='manual' && g.step!=='closed' &&
            <button className="subtle" onClick={()=>navigate('Review findings')}>Review findings</button>}
        </div>
      </>:<section className={page==='Review matches'||page==='Review findings'?'content review-board':'card content'}>
        {page==='Evidence' && <><h2>Current source records</h2><p className="muted">Select a record to review the details or download a copy for Excel.</p>{records}</>}
        {page==='Review matches' && <div className="tools matching"><IssueEditor {...reviewProps} compact onSaved={()=>navigate('Overview')}/></div>}
        {page==='Review findings' && <div className="tools investigations">
          <Investigations category="delivery" {...reviewProps}/>
          <Investigations category="price" {...reviewProps}/>
          <Investigations category="payment" {...reviewProps}/>
          <Communication {...reviewProps}/>
          <button className="edit-matches" onClick={()=>navigate('Review matches')}>Edit matches</button>
        </div>}
        {page==='Messages' && <>
          <h2>Incoming messages</h2>
          {item.messages.map(m=><article key={m.id} className="match"><strong>{m.sender}</strong>
            <p>{m.body}</p>{m.attachments.map(a=><small key={a.position}>{a.filename} · {a.status} {a.reason}</small>)}</article>)}
          {replyForm}
          <h2>Customer updates</h2>
          {!item.updates.length && <p>No updates sent yet.</p>}
          {item.updates.map(u=><article className="match" key={u.version}>
            <strong>Sent {u.preview.kind==='clarification'?'follow-up':u.preview.kind+' update'}</strong>{u.historical && <small> · Earlier evidence version</small>}<blockquote>{u.preview.text}</blockquote>
            <details><summary>Send receipt</summary>{u.receipt.id}</details></article>)}
        </>}
        {page==='Activity' && <>
          <ActivityRecords item={item} agent={agent}/>
          <h2>Case history</h2><Timeline g={g}/>
        </>}
        <button className="secondary" onClick={()=>navigate('Overview')}>Back to overview</button>
      </section>}
    </main>
    {tour && !waiting && !failed && page==='Overview' && !panel && <Tour stage="overview" close={()=>setTour(false)}/>}
    {panel==='menu' && <Modal title="Fern" close={close}><nav>{nav}</nav></Modal>}
    {panel==='balance' && <Modal title="Invoice breakdown" close={close}><Ledger g={g}/></Modal>}
    {panel==='source' && <Source guide={g} record={record} close={close}/>}
    {panel==='review' && <Review edit={()=>navigate('Review matches')} guide={g} refresh={refresh} close={close}/>}
    {panel==='help' && <Modal title="How it works" close={close}>
      <p>The agent matches customer claims to invoice records. You decide which actions to approve.</p>
      <ol className="instructions">
        <li>Follow the next action on Overview. Check the supporting records in Evidence.</li>
        <li>Review any correction, payment or customer update before approving it.</li>
        <li>Open Messages for correspondence or Activity for the history of this dispute.</li>
      </ol>
      {agent && <p>Use My cases to switch disputes. Starting another dispute keeps your existing cases in this visit.</p>}
      {agent && <button className="secondary" onClick={()=>{navigate('Overview');setTour(true)}}>Replay case tour</button>}
      <button className="primary" onClick={close}>Got it <Check/></button>
    </Modal>}
  </div>
}
