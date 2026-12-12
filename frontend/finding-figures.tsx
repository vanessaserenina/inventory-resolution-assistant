import type {DeliveryFinding} from './workspace'
import {money} from './guide'

export function FindingFigures({finding, investigation=false, inRinggit=false}: {finding:DeliveryFinding; investigation?:boolean;inRinggit?:boolean}) {
  const amount = finding.effect?.amount_sen
  const figures = [
    ['due_sen', 'Invoice balance', finding.balance_sen, 'sen'],
    ['available_sen', 'Available funds', finding.available_sen, 'sen'],
    ['reminders', 'Reminders', finding.reminders, ''],
    ['verified_boxes', 'Signed', finding.signed, 'boxes'],
    ['unverified_boxes', 'Unverified', finding.unverified, 'boxes'],
    ['credit_sen', 'Proposed credit', finding.action==='credit' ? amount ?? finding.basis?.adjustment_sen : null, 'sen'],
    ['allocation_sen', 'Proposed allocation', finding.action==='allocate' ? amount : null, 'sen'],
  ] as const
  const visible = figures.filter(([metric])=>!investigation ||
    !((finding.category==='payment' && (metric==='due_sen' || metric==='reminders')) ||
      (finding.category!=='price' && finding.category!=='payment' && (metric==='verified_boxes' || metric==='unverified_boxes'))))
  return <>{visible.map(([metric,label,value,unit])=>value!=null &&
    <p key={metric}>{label} · <span data-figure={metric}>{inRinggit && unit==='sen' ? money(Number(value)) : value+(inRinggit && unit==='boxes'?' units':unit?' '+unit:'')}</span></p>)}</>
}
