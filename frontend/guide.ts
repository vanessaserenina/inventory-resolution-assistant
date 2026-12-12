import type {Case, Category, Demo, Selection} from './workspace'

export function money(sen?: number | null) {
  return sen == null || !Number.isFinite(sen) ? '—' : 'RM' + (sen / 100).toLocaleString('en-MY', {
    minimumFractionDigits: sen % 100 ? 2 : 0, maximumFractionDigits: 2
  })
}

// Format generated instructions for display without changing the signed proposal.
export function ringgit(text:string) {
  return text.replace(/\bboxes\b/gi,'units').replace(/\bbox\b/gi,'unit').replace(/\b(\d+) sen\b/g,(_,amount)=>money(Number(amount)))
}

export const titles: Record<string,string> = {
  receipt:'Signed receipt', dispatch:'Dispatch record', invoice:'Original invoice',
  transfer:'Bank transfer', remittance:'Payment advice', agreement:'Accepted sales terms',
  fulfillment:'Warehouse confirmation', billing_completion:'Billing confirmation'
}

export const steps = {
  loading: [0, 'Reading the complaint', 'The assistant is checking the invoice and matching records.', 'Checking records'],
  review: [0, 'Review the agent’s matches', 'Check the delivery, price and payment against the records before confirming the claims.', 'Review claims'],
  warehouse: [1, 'What did the warehouse confirm?', 'Choose a simulated reply to find out what happened to the missing units.', 'Choose reply'],
  proof: [1, 'Request proof of delivery', 'Dispatch does not prove receipt. Ask the delivery investigator for carrier evidence.', 'Review request'],
  interim: [3, 'Keep the customer informed', 'The delivery investigator owns the open request. Explain what is still missing.', 'Review update'],
  waiting: [3, 'Waiting for carrier evidence', 'Your interim update was sent. Leave this case open and try a separate saved example with a confirmed shortage.', 'Open saved example'],
  terms: [1, 'Check the agreed price', 'The warehouse confirmed a shortage. Review the sales agreement for the units the customer kept.', 'Review sales terms'],
  credits: [2, 'Review both credits', 'The assistant calculated separate credits for the unshipped units and the retained units.', 'Review credits'],
  billing: [2, 'Confirm the credit with billing', 'The credits are approved. The balance will change when billing confirms the posting.', 'Review billing reply'],
  recheck: [2, 'Rechecking the payment', 'The assistant is checking the transfer against the updated balance.', 'Checking records'],
  allocate: [2, 'Apply the matched transfer', 'The payment has been rechecked against the revised invoice. Review it before posting.', 'Review payment'],
  final: [3, 'Send the customer a summary', 'Check the itemized credits, payment and remaining balance before sending.', 'Review final update'],
  close: [3, 'Ready to close', 'The final update was sent. Record the outcome to close this complaint.', 'Close complaint'],
  closed: [4, 'Complaint closed', 'The customer has been updated. You can still inspect all records and decisions.', 'View activity'],
  manual: [0, 'Check the invoice and claims', 'Review the customer’s words and select the invoice and any affected lines.', 'Review matches']
} as const
export type Step = keyof typeof steps

// The dashboard only suggests a split when the interpreter and the originals
// agree on a single line and one supported transfer. Server checks still apply.
export function guide(item:Case, demo:Demo) {
  const checkpoint = item.id===demo.checkpoint
  const opening = item.messages.find(m=>m.message_id===demo.message_id) ?? item.messages[0]
  const walkthrough = checkpoint || opening.message_id===demo.message_id
  const run = item.runs.filter(r=>r.operation==='interpret' && r.message===opening.id).at(-1)
  const route = run?.facts_revision===item.facts_revision && run.status==='completed' ? run.result : null
  const records = item.records || []
  function single(kind:string) {
    const matches = records.filter(r=>r.kind===kind)
    return matches.length===1 ? matches[0] : undefined
  }
  const bill=single('invoice'), wire=single('transfer'), advice=single('remittance')
  const invoice=bill?.invoice, line=bill?.line
  const current = route?.inspection
  const delivery=item.delivery_findings.at(-1) ?? current?.delivery
  const price=item.price_findings.at(-1) ?? current?.price
  const payment=item.payment_findings.at(-1) ?? current?.payment
  const pending=item.pending_rechecks.find(q=>q.issue===payment?.issue)
  const balance=pending ? pending.balance_sen : payment?.balance_sen
  const unit=bill ? Number(bill.unit_sen) : undefined
  const billed=delivery?.billed ?? (bill ? Number(bill.billed_boxes) : undefined)
  const original=unit!=null && billed!=null ? unit*billed : undefined
  const categories:Category[]=['delivery','price','payment']
  const claims:Selection[]=[]
  if (invoice && line && route?.operation==='propose_issues' && route.claims.length===3 &&
      categories.every(k=>route.claims.some(c=>c.category===k && c.handle===invoice && opening.body.includes(c.span))) &&
      delivery?.line===line && price?.line===line && price.scope==='Whole line' && delivery.scope==='Whole line' &&
      wire?.invoice===invoice && advice?.invoice===invoice && wire.reference && advice.reference===wire.reference &&
      advice.remittance===wire.remittance && advice.amount_sen===wire.received_sen &&
      payment?.available_sen===Number(wire.received_sen) && payment.available_sen>0 &&
      Object.values(payment.transfers || {}).filter(t=>t.supported).length===1) {
    for (const {category,span} of route.claims) {
      const transfer=category==='payment'
      claims.push({category,span,invoice,line:transfer?null:line,coverage:transfer?null:'Whole line',
        reference:transfer?wire.reference:null})
    }
  }
  function next():Step {
    if (item.state==='Closed') return 'closed'
    if (item.state==='Ready to close') return 'close'
    if (item.pending_rechecks.length) return 'recheck'
    if (!item.issues.length) {
      if (run?.status==='queued' || run?.status==='running') return 'loading'
      return walkthrough && claims.length===3 ? 'review' : 'manual'
    }
    if (!walkthrough) return 'manual'
    if (!invoice || !line || !delivery || !price || !payment || item.issues.length!==3 ||
        !categories.every(k=>item.issues.some(i=>i.category===k && i.invoice===invoice &&
          !i.provisional && (k==='payment' || (i.line===line && i.coverage==='Whole line'))))) return 'manual'
    if (!item.final_blocker) return 'final'
    if (payment.action==='allocate' && delivery.completion) return 'allocate'
    if (delivery.action==='reconcile' && delivery.bundle_basis) return 'credits'
    if (delivery.state==='Awaiting completion' && delivery.remedy) return 'billing'
    if (checkpoint) return 'manual'
    if (delivery.owner==='delivery investigator') {
      if (delivery.request) {
        // A later revision can mark the send historical. Match it to this
        // outstanding request instead of prompting the clerk to send it twice.
        const request=item.history.find(h=>h.kind==='proposal_decided' && h.details.proposal===delivery.request)
        const sent=item.updates.some(u=>u.preview.kind==='interim' && (!u.historical ||
          (request && item.history.some(h=>h.kind==='update_sent' && h.details.id===u.receipt.id && h.seq>request.seq))))
        return sent ? 'waiting' : 'interim'
      }
      if (delivery.action==='request') return 'proof'
    }
    if (delivery.final_unshipped && !price.basis?.agreement_source) return 'terms'
    if (delivery.owner==='warehouse' && delivery.action==='request') return 'warehouse'
    return 'manual'
  }
  const step=next()
  const linked = [...new Set(item.issues.map(i=>i.invoice).filter(Boolean))]
  const number = linked.length===1 ? linked[0] : linked.length ? null : invoice
  const invoiceLabel = number ? 'Invoice number '+number : linked.length ? 'Multiple invoices' : 'Invoice to confirm'
  const autoReply=demo.router==='openai'
  const action = step==='warehouse' && autoReply
    ? [1, 'Check the warehouse reply', 'Compare the confirmed shortage with the signed receipt before adding the reply.', 'Review warehouse reply'] as const
    : step==='waiting' && demo.router==='openai'
    ? [3, 'Waiting for carrier evidence', 'The customer has been updated. This case stays open while the delivery investigator checks the shipment.', 'My cases'] as const
    : step==='manual' && item.issues.length
    ? [2, 'Review the investigation', 'Check each finding and decide what to request or approve. You can also prepare a customer update.', 'Review findings'] as const
    : steps[step]
  return {guidedOpening:walkthrough && opening.body===demo.opening,autoReply,item,opening,walkthrough,invoiceLabel,action,checkpoint,run,records,bill,wire,delivery,price,payment,balance,unit,billed,original,claims,
    step, path:'/cases/'+encodeURIComponent(item.id),
    tools:'/?tools=1&case='+encodeURIComponent(item.id), saved:'/?case='+encodeURIComponent(demo.checkpoint)}
}
export type Guide = ReturnType<typeof guide>
