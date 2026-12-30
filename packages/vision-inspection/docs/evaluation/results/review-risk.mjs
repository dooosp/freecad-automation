// Replay only aggregate camera-specific pairs. No inference or data download.
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
const {m2} = JSON.parse(readFileSync(new URL('vision-m2.json',import.meta.url)))
const pairs = {...m2.conditions,...m2.follow_up.mixed}
const rows = Object.entries(pairs).map(([condition,v])=>{
 const {v26:a,v27:b,lost,corrected,recovered,introduced}=v
 assert.equal(a.tp+recovered-lost,b.tp)
 assert.equal(a.fp+introduced-corrected,b.fp)
 assert.equal(a.review_ng,b.review_ng)
 assert.equal(a.review_ok,b.review_ok)
 assert.equal(a.requested,1000)
 // Retain v2.7 flags and escalate if v2.6 alone flagged the photo.
 const extra=lost+corrected
 const remaining=b.fn-lost
 const review=b.review_ng+b.review_ok+extra
 assert.equal(b.tp+remaining+review+b.fp+b.tn-corrected,1000)
 return {condition,lost,corrected,recovered,introduced,extra,remaining,review,misses:b.fn,falseAlerts:b.fp}
})
assert.equal(rows.length,19)
console.log(JSON.stringify({scope:'Retrospective review workload, not new performance. Original + 18 correlated transforms. No assumption reviewers identify defects.',rows},null,2))
