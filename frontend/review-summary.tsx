import {ArrowRight, Banknote, CheckCircle2, CircleDashed, CircleHelp, ClipboardCheck, Clock3,
  Mail, Package, ReceiptText, Sparkles, Tag, UserRound, Wallet} from 'lucide-react'
import type {LucideIcon} from 'lucide-react'
import type {ReactNode} from 'react'
import {money, ringgit} from './guide'
import type {Attempt, Case, Category, DeliveryFinding} from './workspace'

const names={delivery:'Delivery',price:'Pricing',payment:'Payment'}
const icons={delivery:Package,price:Tag,payment:Banknote}

export function MatchSummary({message,attempt,revision,ambiguous}:{
  message:Case['messages'][number];attempt?:Attempt;revision:number;ambiguous:boolean
}) {
  const older=attempt && attempt.facts_revision!==revision
  const result=!older && attempt?.status==='completed'?attempt.result:null
  const claims=result?.claims || []
  const extra=result?.additional || []
  const failed=attempt?.status==='failed'
  const status=older?'Earlier evidence':failed?'Analysis failed':!attempt?'No analysis':
    !result?'Checking records':claims.length?claims.length+(claims.length===1?' claim':' claims'):'Needs review'
  const prompt=ambiguous?'Choose the correct invoice before confirming.':
    !claims.length?'Identify the disputed item in the original message.':
    'Verify the selected records before confirming.'
  return <>
    <blockquote className="review-message">
      <span className="cap"><Mail/>{message.sender==='customer'?'Customer':message.sender} message</span>
      {message.body}
    </blockquote>
    <div className="match-notes">
      <div className="agent-note">
        <div className="cap"><Sparkles/>AI agent <small>{status}</small></div>
        {failed?<p role="alert">{attempt.error || 'Check the message and try again.'}</p>:
          older?<p>Records have changed. Review the latest evidence.</p>:
          claims.length?<div className="suggestions">{claims.map((claim,i)=>{
            const Icon=icons[claim.category]
            return <span key={i}><Icon/>{names[claim.category]} · {claim.handle || 'Invoice to confirm'}</span>
          })}</div>:<p>{result?'No claim was matched.':attempt?'Checking the invoice and message…':'Review the message manually.'}</p>}
        {result?.answer_span && <p>Reply to the earlier request · {result.answer_span}</p>}
      </div>
      <div className="clerk-note">
        <div className="cap"><ClipboardCheck/>For clerk review</div>
        {extra.length?<ul>{extra.map((text,i)=><li key={i}>“{text}”</li>)}</ul>:<p>{prompt}</p>}
      </div>
    </div>
  </>
}

export function ScopeTips({paymentOnly}:{paymentOnly:boolean}) {
  return <ul className="scope-tips">
    <li>Check the <b>invoice</b> and {paymentOnly?'transfer reference':'line for each claim'}.</li>
    {!paymentOnly && <li>Choose <b>Whole line</b> for the entire order line.</li>}
    <li>Leave uncertain matches <b>unresolved</b>.</li>
  </ul>
}

function Figure({icon:Icon,label,value,children}:{icon:LucideIcon;label:string;value:ReactNode;children?:ReactNode}) {
  return <div className="figure">
    <span><Icon/>{label}</span><strong>{value}</strong>{children}
  </div>
}

function Portion({value,total}:{value?:number|null;total?:number|null}) {
  if(value==null || !total || total<0 || value<0 || value>total)return null
  const fraction=value/total
  return <svg viewBox="0 0 50 50" className="portion" aria-hidden="true">
    <circle cx="25" cy="25" r="20" fill="none" stroke="var(--line)" strokeWidth="6"/>
    <circle cx="25" cy="25" r="20" fill="none" stroke="var(--accent)" strokeWidth="6"
      pathLength="100" strokeDasharray={fraction*100+' 100'} transform="rotate(-90 25 25)"/>
  </svg>
}

function Figures({item,f}:{item:Case;f:DeliveryFinding}) {
  if(f.category==='payment')return <>
    <Figure icon={Wallet} label="Invoice balance" value={money(f.balance_sen)}/>
    <Figure icon={Banknote} label="Available funds" value={money(f.available_sen)}>
      <Portion value={f.available_sen} total={f.balance_sen}/>
    </Figure>
    <Figure icon={ReceiptText} label="Payment outcome" value={f.outcome || 'To verify'}/>
    {f.action==='allocate' && f.effect?.amount_sen!=null &&
      <Figure icon={CheckCircle2} label="Proposed allocation" value={money(f.effect.amount_sen)}/>}
  </>
  if(f.category==='price'){
    const bill=item.records?.find(r=>r.kind==='invoice' && r.invoice===f.invoice && r.line===f.line)
    const rate=f.basis?.billed_unit_sen ?? (bill?.unit_sen?Number(bill.unit_sen):null)
    return <>
      <Figure icon={ReceiptText} label="Posted line total" value={money(f.posted_line_sen)}/>
      <Figure icon={Package} label="Units billed" value={f.billed??'—'}/>
      <Figure icon={Tag} label="Billed per unit" value={money(rate)}/>
      {f.basis?.agreed_unit_sen!=null && <Figure icon={Tag} label="Agreed per unit" value={money(f.basis.agreed_unit_sen)}/>}
      {!f.completion && f.projected_line_sen!=null &&
        <Figure icon={ReceiptText} label="Projected line total" value={money(f.projected_line_sen)}/>}
    </>
  }
  return <>
    <Figure icon={Package} label="Units billed" value={f.billed??'—'}/>
    <Figure icon={CheckCircle2} label="Signed for" value={f.signed??'—'}>
      <Portion value={f.signed} total={f.billed}/>
    </Figure>
    <Figure icon={CircleDashed} label="Unverified" value={f.unverified??'—'}/>
    <Figure icon={ReceiptText} label="Unshipped" value={f.final_unshipped??'—'}/>
  </>
}

export function FindingSummary({item,f,category,pending}:{item:Case;f:DeliveryFinding;category:Category;pending?:Case['pending_rechecks'][number]}) {
  const Icon=icons[category]
  const state=pending?'Rechecking records':f.state
  const done=state==='Resolved'
  const Status=done?CheckCircle2:state==='Needs review'?CircleHelp:Clock3
  return <>
    <div className="spread investigation-title">
      <div className="cap"><span className="tile"><Icon/></span>
        <div><h2>{names[category]} investigation</h2><small>{f.invoice?'Invoice number '+f.invoice:'Unlinked invoice'} · {category==='payment'?'Invoice-wide payment':f.scope || 'Coverage to confirm'}</small></div>
      </div>
      <div className="finding-owner"><b className={done?'resolved':''}><Status/>{state}</b>
        <span><UserRound/>Owner · {pending?'AR clerk':f.owner}</span></div>
    </div>
    {pending?<p role="status">Wait for the updated evidence before approving a change.
      {pending.balance_sen!=null && ' Posted balance '+money(pending.balance_sen)+'.'}</p>:<>
      <div className="figures">
        <Figures item={item} f={f}/>
        {f.action==='credit' && <Figure icon={Banknote} label="Proposed credit" value={money(f.effect?.amount_sen??f.basis?.adjustment_sen)}/>}
      </div>
      <p className="finding-reason">{ringgit(f.reason)}</p>
    </>}
  </>
}

export function BalanceChange({before,amount,after,credit=false}:{
  before?:number;amount?:number;after?:number;credit?:boolean
}){
  return <div className="figures balance-change">
    <Figure icon={Wallet} label="Balance" value={money(before)}/>
    <Figure icon={credit?Tag:Banknote} label={credit?'Total credit':'Payment'} value={money(amount)}/>
    <Figure icon={ArrowRight} label="After posting" value={money(after)}/>
  </div>
}

type CreditPart = {reason:string;coverage:string;quantity_boxes:number;amount_sen:number}
type Rates = {billed_unit_sen?:number;agreed_unit_sen?:number}
export type CreditPreview = {
  invoice:string;balance_sen?:number;projected_balance_sen?:number
  basis?:Rates;bundle_basis?:Rates
  effect:{amount_sen?:number;unit_sen?:number;component?:CreditPart;components?:CreditPart[]}
}

export function CreditSummary({preview}:{preview:CreditPreview}) {
  const {effect,balance_sen,projected_balance_sen}=preview
  const parts=effect.components ?? (effect.component?[effect.component]:[])
  const rates=preview.bundle_basis ?? preview.basis
  const billed=rates?.billed_unit_sen
  const agreed=rates?.agreed_unit_sen
  return <>
    <BalanceChange credit before={balance_sen} amount={effect.amount_sen} after={projected_balance_sen}/>
    <table className="credits" aria-label={'Credit calculation for '+preview.invoice}>
      <thead><tr><th>Credit</th><th>Calculation</th><th>Amount</th></tr></thead>
      <tbody>{parts.map(c=>{
        const shortage=c.reason==='shortage'
        const rate=shortage ? effect.unit_sen ?? billed :
          billed!=null && agreed!=null ? billed-agreed : null
        return <tr key={c.reason}><td>{shortage?'Unshipped':'Price difference'}</td>
          <td>{c.quantity_boxes} {c.quantity_boxes===1?'unit':'units'}{rate!=null && c.quantity_boxes*rate===c.amount_sen &&
            (shortage?' × '+money(rate):' × ('+money(billed)+' − '+money(agreed)+')')}</td>
          <td><b>{money(c.amount_sen)}</b></td></tr>
      })}</tbody>
    </table>
    <p>Approval sends the {parts.length===1?'credit':'credits'} to billing. The balance changes when billing confirms the posting.</p>
  </>
}
