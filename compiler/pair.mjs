// Exact, bounded two-voice compiler. Source of truth is a base score, not a prior overlay.
import {qn,validPitch,tick,readEvents,shape,slices,attack,columns,event} from './score.mjs';
import {version,revision,check,verdict} from './rules.mjs';

export function relations(upper,lower) {
  const vertical=[],transitions=[];
  let prev=null;
  for (const {at,end,active:[[u],[l]]} of slices(upper,lower)) {
    if (!u||!l) {prev=null; continue;}
    const gap=Math.abs(u.pitch-l.pitch);
    const now={atQN:qn(at),endQN:qn(end),upper:u.id,lower:l.id,
      pitches:[u.pitch,l.pitch],gap,intervalClass:gap%12,crossed:u.pitch<l.pitch};
    vertical.push(now);
    if (prev) {
      const a=u.pitch-prev.pitches[0], b=l.pitch-prev.pitches[1];
      const motion=!a&&!b?'static':!a||!b?'oblique':a*b<0?'contrary':a===b?'parallel':'similar';
      const family=g=>g%12===7?'fifth':g>0&&g%12===0?'octave':null;
      const perfect=a*b>0 && family(gap);
      transitions.push({from:[prev.upper,prev.lower],to:[u.id,l.id],atQN:qn(at),motion,
        steps:[a,b],overlap:u.pitch<prev.pitches[1]||l.pitch>prev.pitches[0],
        parallel:perfect && perfect===family(prev.gap)?perfect:null,
        direct:perfect && perfect!==family(prev.gap)?perfect:null});
    }
    prev=now;
  }
  return {vertical,transitions};
}

function anchorTime(anchor,upper) {
  if (anchor.kind==='beat') return tick(anchor.atQN);
  if (anchor.kind==='event') return upper.find(n=>n.id===anchor.id)?.at;
  if (anchor.kind!=='firstHighest') throw Error('Unsupported anchor kind');
  const pitched=upper.filter(attack);
  const max=Math.max(...pitched.map(n=>n.pitch));
  return pitched.find(n=>n.pitch===max)?.at;
}

function result(doc,checks,extra={}) {
  const status=verdict(checks);
  return {schema:version,revision:revision(doc),verdict:status,checks,patch:[],...extra};
}

export function compilePair(doc) {
  const ids=new Set(), length=tick(doc.lengthQN);
  if (length<=0) throw Error('SYS-001 invalid length');
  const upper=readEvents(doc.upper,'upper',length,ids);
  const lower=readEvents(doc.lower,'lower',length,ids);
  const {motif,exception,forbid=[],locks=[]}=doc;
  if (forbid.some(k=>!['fifth','octave','crossing'].includes(k))) throw Error('Unsupported prohibition');
  if ([upper,lower].some(ns=>shape(ns)!=='monophonic'))
    return result(doc,[check('SYS-001','hard','select one monophonic voice per part',[],false)]);
  const checks=[], assignments=new Map();
  const requirePitch=(n,pitch,source)=>{
    const old=assignments.get(n.id);
    if (old && old.pitch!==pitch) {
      checks.push(check('SYS-003','hard',old,[{id:n.id,pitch,source}]));
    } else if (!validPitch(pitch)) {
      checks.push(check('MEL-001','hard','MIDI 0..127',[{id:n.id,pitch,source}]));
    } else assignments.set(n.id,{pitch,source});
  };
  for (const n of lower) if (n.tie) requirePitch(n,n.pitch,'clip boundary tie');
  for (const lock of locks) {
    const n=lower.find(x=>x.id===lock.id);
    if (!n || !['pitch','velocity'].includes(lock.field)||n[lock.field]!==lock.value)
      checks.push(check('SYS-003','hard',lock,[{actual:n?.[lock.field]??null}]));
    else if (lock.field==='pitch') requirePitch(n,lock.value,'manual pitch lock');
  }
  if (motif) {
    const src=upper.filter(attack), dst=lower.filter(attack);
    const {count,delayQN,kind,shift,first}=motif;
    if (!Number.isInteger(count)||count<1||!['transpose','invert'].includes(kind)||
      (kind==='transpose'?!Number.isInteger(shift):!validPitch(first))) throw Error('Invalid motif');
    const delay=tick(delayQN);
    if (src.length<count||dst.length<count) return result(doc,[...checks,
      check('MOT-001','hard','sufficient aligned attacks',[{requested:count,source:src.length,answer:dst.length}])]);
    for (let i=0;i<count;i++) {
      const u=src[i],l=dst[i];
      const onset=u.at+delay;
      if (l.at!==onset || (!i&&l!==lower[0]))
        checks.push(check(i?'MOT-004':'MOT-001','hard',{atQN:qn(onset),initialSilence:!i},[event(l)]));
      if (motif.keepDuration && u.end-u.at!==l.end-l.at)
        checks.push(check('MOT-004','hard',{durationQN:qn(u.end-u.at)},[event(l)]));
      if (kind==='transpose') requirePitch(l,u.pitch+shift,'MOT-002');
      else requirePitch(l,first-(u.pitch-src[0].pitch),'MOT-003');
    }
  }
  let anchor=null;
  if (exception) {
    anchor=anchorTime(exception.anchor,upper);
    const delta=tick(exception.afterQN??1);
    if (delta<=0) throw Error('EXC-003 resolution delay must be positive');
    if (anchor==null||anchor<0||anchor>=length)
      return result(doc,[...checks,check('ANC-001','hard',exception.anchor,[],false)]);
    const next=anchor+delta;
    const sounding=t=>upper.find(n=>n.at<=t&&n.end>t);
    const u=sounding(anchor), v=sounding(next);
    const l=lower.find(n=>n.at===anchor), r=lower.find(n=>n.at===next);
    if (!u||!l) checks.push(check('EXC-001','hard','upper sounding and lower attack',[{atQN:qn(anchor)}]));
    else {
      requirePitch(l,u.pitch-1,'EXC-001');
      if (!r || v?.pitch!==u.pitch)
        checks.push(check('EXC-003','hard','same upper pitch and lower attack at resolution',
          [{atQN:qn(next),cause:next>=length?'outside phrase':'missing attack or upper changed'}]));
      else requirePitch(r,u.pitch-3,'EXC-003');
    }
  }
  if (checks.length) return result(doc,checks);
  const candidate=lower.map(n=>({...n,pitch:assignments.get(n.id)?.pitch??n.pitch}));
  const facts=relations(upper,candidate);
  if (motif) {
    const src=upper.filter(attack), dst=candidate.filter(attack);
    const bad=dst.slice(0,motif.count).filter((n,i)=>motif.kind==='transpose'?
      n.pitch-src[i].pitch!==motif.shift:n.pitch+src[i].pitch!==motif.first+src[0].pitch);
    checks.push(check(motif.kind==='transpose'?'MOT-002':'MOT-003','hard',motif,bad.map(event)));
  }
  if (exception) {
    const spans=facts.vertical.filter(s=>s.gap===1);
    const at=qn(anchor),next=qn(anchor+tick(exception.afterQN??1));
    const first=facts.vertical.find(s=>s.atQN===at);
    const second=facts.vertical.find(s=>s.atQN===next);
    checks.push(check('EXC-001','hard',{atQN:at,gap:1},first?.gap===1?[]:[{actual:first??null}]));
    checks.push(check('EXC-002','hard',{count:1},spans.length===1?[]:[{actual:spans.length,spans}]));
    checks.push(check('EXC-003','hard',{atQN:next,gap:3},first&&second?.gap===3&&
      second.pitches[1]-first.pitches[1]===-2&&second.pitches[0]===first.pitches[0]?[]:[{actual:second??null}]));
  }
  for (const kind of forbid) {
    if (kind==='crossing') checks.push(check('CPT-003','hard','no crossing',facts.vertical.filter(s=>s.crossed)));
    else checks.push(check(kind==='fifth'?'CPT-001':'CPT-002','hard','no parallel '+kind,
      facts.transitions.filter(t=>t.parallel===kind)));
  }
  const details={anchorQN:anchor==null?null:qn(anchor),facts};
  if (verdict(checks)!=='pass') return result(doc,checks,details);
  const patch=candidate.flatMap((n,i)=>n.pitch===lower[i].pitch?[]:[{id:n.id,field:'pitch',
    before:lower[i].pitch,after:n.pitch,source:assignments.get(n.id).source}]);
  return result(doc,checks,{...details,patch,columns,lower:candidate.map(event)});
}
