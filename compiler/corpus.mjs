import {createReadStream,createWriteStream,mkdirSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {createInterface} from 'node:readline';
import {pipeline} from 'node:stream/promises';
import {importClip,qn,ratio,tasks,shape} from './score.mjs';
import {analyze} from './features.mjs';
import {relations} from './pair.mjs';
import {checkClip,feedback,generation,version} from './rules.mjs';

export async function* clips(data) {
  for (const split of ['validation','train','test']) {
    for (const table of ['clips4','clips16','fills']) {
      const input=createReadStream(join(data,split,table+'.jsonl'));
      try {
        for await (const line of createInterface({input,crlfDelay:Infinity})) {
          if (!line.trim()) continue;
          const row=JSON.parse(line);
          if (row.split!==split) throw Error('Unexpected split: '+row.id);
          yield {split,table,clip:importClip(row)};
        }
      } finally {input.destroy();}
    }
  }
}

export async function findClip(data,id) {
  for await (const {clip} of clips(data)) if (clip.id===id) return clip;
  throw Error('No such clip: '+id);
}

const inc=(o,k,n=1)=>{o[k]=(o[k]??0)+n;};
function summary() {
  return {clips:0,split:{},tables:{},roles:{},verdicts:{},checks:{},coverage:{},
    simultaneousPairClips:0,observedMotions:{},generationBytes:0,reviewBytes:0};
}

function aggregate(s,clip,features,report) {
  inc(s,'clips');
  inc(s.verdicts,report.verdict);
  for (const c of report.checks) {
    const k=c.id+(c.id==='TASK-001'?':'+c.expected.requiredAttackRole:'');
    inc(s.checks[k]??={},c.status);
  }
  for (const [role,stats] of Object.entries(features.roles)) {
    const r=s.roles[role]??={clips:0,events:0,attacks:0,tieIn:0,windowQN:0,
      lineClips:0,peakClips:0,shapes:{}};
    for (const k of ['events','attacks','tieIn']) inc(r,k,stats[k]);
    inc(r,'windowQN',qn(clip.length));
    inc(r,'clips');
    if (stats.line) inc(r,'lineClips');
    if (stats.firstHighestAttack) inc(r,'peakClips');
    if (stats.shape) inc(r.shapes,stats.shape);
    if (stats.range) {
      r.minPitch=Math.min(r.minPitch??127,stats.range[0]);
      r.maxPitch=Math.max(r.maxPitch??0,stats.range[1]);
    }
  }
  if (features.harmony) {
    const h=features.harmony;
    if (h.key) inc(s.coverage,'keyClips');
    if (h.phrases) inc(s.coverage,'phraseClips');
    inc(s.coverage,'chordSegments',h.segments.length);
    inc(s.coverage,'classifiedChordSegments',h.classified);
    inc(s.coverage,'eligibleKeyAttacks',h.eligibleKeyAttacks);
    inc(s.coverage,'chordToneAttacks',h.chordToneAttacks);
  }
  if (features.bassNearKickRatio!=null) inc(s.coverage,'bassKickClips');
  if (features.pair?.vertical.length) {
    inc(s,'simultaneousPairClips');
    for (const t of features.pair.transitions) inc(s.observedMotions,t.motion);
  }
  const contact=report.checks.find(c=>c.id==='TEX-001');
  if (contact) {
    inc(s.coverage,'flaggedKeys',contact.evidence.length);
    const starts=new Map(clip.parts.keys.map(n=>[n.id,qn(n.at)]));
    inc(s.coverage,'heldKeysAtWorstGap',contact.evidence.filter(e=>e.atQN>starts.get(e.id)).length);
  }
}

export function matchedPair(clip) {
  const [hi,lo]=clip.task==='melody_to_keys'?['lead','keys']:['guitar','bass'];
  const u=clip.parts[hi],l=clip.parts[lo];
  if (!u||!l||[u,l].some(ns=>shape(ns)!=='monophonic')) return null;
  return {upperRole:hi,lowerRole:lo,...relations(u,l)};
}

export function extract(clip) {
  return {...analyze(clip),pair:matchedPair(clip)};
}

export async function scan(data,out) {
  mkdirSync(out,{recursive:true});
  const totals={schema:version,clips:0,eventRows:0,clampedEnds:0,splits:{},tasks:{}};
  const seen=new Set();
  async function* records() {
    for await (const {clip,split,table} of clips(data)) {
      if (seen.has(clip.id)) throw Error('Duplicate: '+clip.id);
      seen.add(clip.id);
      const features=extract(clip);
      const report=checkClip(clip);
      const s=totals.tasks[clip.task]??=summary();
      inc(totals,'clips');
      inc(totals.splits,split);
      inc(totals,'eventRows',Object.values(clip.parts).reduce((n,ns)=>n+ns.length,0));
      inc(totals,'clampedEnds',clip.clampedEnds);
      inc(s.split,split);
      inc(s.tables,table);
      aggregate(s,clip,features,report);
      const gen=generation(clip);
      const review=feedback(clip,gen.target.policy,report);
      inc(s,'generationBytes',Buffer.byteLength(JSON.stringify(gen)));
      inc(s,'reviewBytes',Buffer.byteLength(JSON.stringify(review)));
      if (review.mode==='repair') inc(s.coverage,'repairPackets');
      yield JSON.stringify({id:clip.id,split,table,task:clip.task,lengthQN:qn(clip.length),
        features,report})+'\n';
    }
  }
  await pipeline(records(),createWriteStream(join(out,'features.jsonl')));
  for (const [task,s] of Object.entries(totals.tasks)) {
    for (const r of Object.values(s.roles)) {
      r.attacksPerQN=ratio(r.attacks,r.windowQN);
      r.windowQN=Number(r.windowQN.toFixed(6));
    }
    s.outputRoles=tasks.get(task).output;
    s.meanGenerationBytes=ratio(s.generationBytes,s.clips);
    s.meanReviewBytes=ratio(s.reviewBytes,s.clips);
  }
  writeFileSync(join(out,'summary.json'),JSON.stringify(totals,null,2)+'\n');
  return totals;
}
