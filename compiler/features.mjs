import {Q,qn,round,ratio,attack,shape,slices} from './score.mjs';

const differences = xs => xs.slice(1).map((v,i)=>v-xs[i]);
const count = (xs,test) => xs.filter(test).length;
const sum = xs => xs.reduce((a,b)=>a+b,0);

function lineFeatures(notes) {
  const pitches = notes.map(n=>n.pitch);
  const intervals = differences(pitches);
  const steps = intervals.filter(d=>d && Math.abs(d)<=2);
  const signs = intervals.map(Math.sign).filter(Boolean);
  const recoverable = intervals.slice(0,-1).flatMap((d,i)=>Math.abs(d)>2 ?
    [d*intervals[i+1]<0 && Math.abs(intervals[i+1])<=2] : []);
  const motifCounts = new Map();
  for (let i=2; i<intervals.length; i++) {
    const key = intervals.slice(i-2,i+1).join(',');
    motifCounts.set(key,(motifCounts.get(key)??0)+1);
  }
  return {
    intervals, contour:intervals.map(Math.sign), directionChanges:count(differences(signs),Boolean),
    first:pitches[0], last:pitches.at(-1),
    stepRatio:ratio(steps.length,intervals.length),
    repeatRatio:ratio(count(intervals,d=>d===0),intervals.length),
    leapRatio:ratio(count(intervals,d=>Math.abs(d)>2),intervals.length),
    maxInterval:intervals.length ? Math.max(...intervals.map(Math.abs)) : null,
    leapRecovery:ratio(count(recoverable,Boolean),recoverable.length),
    repeatedIntervalTriples:[...motifCounts].filter(([,v])=>v>1)
  };
}

export function describe(notes,length) {
  const hits = notes.filter(attack), drums=notes[0].role==='drums';
  const starts = [...new Set(hits.map(n=>n.at))];
  const iois = differences(starts);
  const bars = Array.from({length:Math.ceil(length/(4*Q))},()=>0);
  const velocities = hits.map(n=>n.velocity);
  const pulse = [0,0,0,0]; // nearest sixteenth position in a QN
  let deviation = 0;
  for (const n of hits) {
    bars[Math.floor(n.at/(4*Q))]++;
    const slot=Math.round(n.at/(Q/4));
    pulse[slot%4]++;
    deviation+=Math.abs(n.at-slot*(Q/4));
  }
  let occupied=0, weighted=0, maxActive=0, span=0;
  for (const {at,end,active:[ns]} of slices(notes)) {
    if (!ns.length) continue;
    occupied+=end-at;
    weighted+=(end-at)*ns.length;
    maxActive=Math.max(maxActive,ns.length);
    if (!drums) {
      const ps=ns.map(n=>n.pitch);
      span=Math.max(span,Math.max(...ps)-Math.min(...ps));
    }
  }
  const result={
    events:notes.length, attacks:hits.length, tieIn:notes.length-hits.length,
    tieOut:count(notes,n=>n.tie&2), distinctOnsets:starts.length,
    densityPerQN:ratio(hits.length,qn(length)), attacksPer4QN:bars,
    occupiedRatio:ratio(occupied,length), meanActive:ratio(weighted,length), maxActive,
    meanVelocity:ratio(sum(velocities),hits.length),
    meanIOIQN:ratio(qn(sum(iois)),iois.length),
    gridPhaseCounts:pulse, meanAbsGridDeviationQN:ratio(qn(deviation),hits.length)
  };
  if (drums) {
    result.drumKeys={};
    for (const n of hits) result.drumKeys[n.pitch]=(result.drumKeys[n.pitch]??0)+1;
    return result;
  }
  const ps=notes.map(n=>n.pitch);
  result.range=[Math.min(...ps),Math.max(...ps)];
  result.maxVerticalSpan=span;
  result.shape=shape(notes);
  const top=hits.length ? Math.max(...hits.map(n=>n.pitch)) : null;
  const peak=hits.find(n=>n.pitch===top);
  result.firstHighestAttack=peak ? {id:peak.id,pitch:top,atQN:qn(peak.at)} : null;
  // With overlaps only attack order is known. Chords have no unique ordering.
  result.line=hits.length && result.shape!=='simultaneous-attacks' ? lineFeatures(hits) : null;
  return result;
}

const pcs = {C:0,D:2,E:4,F:5,G:7,A:9,B:11};
const templates = {
  maj:[0,4,7],min:[0,3,7],dim:[0,3,6],aug:[0,4,8],sus2:[0,2,7],sus4:[0,5,7],
  maj6:[0,4,7,9],min6:[0,3,7,9],7:[0,4,7,10],maj7:[0,4,7,11],min7:[0,3,7,10],
  hdim7:[0,3,6,10],dim7:[0,3,6,9],minmaj7:[0,3,7,11],
  9:[0,4,7,10,14],maj9:[0,4,7,11,14],min9:[0,3,7,10,14],min11:[0,3,7,10,14,17]
};
function degree(s) {
  const m=/^([b#]?)([1-9]|1[0-3])$/.exec(s);
  return m ? [0,2,4,5,7,9,11][(+m[2]-1)%7]+({b:-1,'':0,'#':1})[m[1]] : null;
}

// The extra numeric annotation can denote the inversion bass. Parse the label itself.
export function chord(label) {
  const m=/^([A-G])([b#]?):([a-z0-9]+)(?:\(([^)]+)\))?(?:\/(.+))?$/.exec(label);
  if (!m || !Object.hasOwn(templates,m[3])) return null;
  const root=(pcs[m[1]]+({b:-1,'':0,'#':1})[m[2]]+12)%12;
  const extras=m[4]?.split(',').map(degree)??[];
  const bass=degree(m[5]??'1');
  if (extras.includes(null) || bass===null) return null;
  return {root, bass:(root+bass+12)%12,
    tones:[...new Set([...templates[m[3]],...extras].map(d=>(root+d+12)%12))]};
}

export function harmony(labels,keys) {
  if (!labels.chords) return null;
  let known=0, matches=0, changes=0, prev=null, classified=0;
  const segments=labels.chords.map(({at,end,label})=>{
    const parsed=chord(label);
    if (prev!==null && prev!==label) changes++;
    prev=label;
    if (parsed) {
      classified++;
      for (const n of keys) {
        if (n.at>=end) break;
        if (n.at<at || !attack(n)) continue;
        known++;
        if (parsed.tones.includes(n.pitch%12)) matches++;
      }
    }
    return {atQN:qn(at),durationQN:qn(end-at),label,parsed};
  });
  return {key:labels.key,phrases:labels.phrases,segments,changes,classified,
    eligibleKeyAttacks:known, chordToneAttacks:matches, chordToneRatio:ratio(matches,known)};
}

// Keep envelope observations apart from inferred voice identities.
export function clearance(upper,lower) {
  let joint=0, contact=0, min=null;
  const limits=new Map();
  for (const {at,end,active:[us,ls]} of slices(upper,lower)) {
    if (!us.length || !ls.length) continue;
    const u=us.reduce((a,b)=>a.pitch<=b.pitch?a:b);
    const gap=u.pitch-Math.max(...ls.map(n=>n.pitch));
    joint+=end-at;
    if (gap<=0) contact+=end-at;
    min=min===null ? gap : Math.min(min,gap);
    for (const n of ls) {
      if (!limits.has(n.id) || limits.get(n.id).ceiling>u.pitch)
        limits.set(n.id,{n,u,at,ceiling:u.pitch});
    }
  }
  return {minGap:min, jointQN:qn(joint), atOrAboveQN:qn(contact),
    atOrAboveRatio:ratio(contact,joint), limits:[...limits.values()]};
}

export function analyze(clip) {
  const {parts,length,labels}=clip;
  const roles=Object.fromEntries(Object.entries(parts).map(([r,ns])=>[r,describe(ns,length)]));
  const features={roles, harmony:harmony(labels,parts.keys??[])};
  if (parts.lead && parts.keys) {
    const {limits,...stats}=clearance(parts.lead,parts.keys);
    features.keysVsLead=stats;
  }
  if (parts.bass && parts.drums) {
    const bass=parts.bass.filter(attack), kicks=parts.drums.filter(n=>attack(n)&&[35,36].includes(n.pitch));
    features.bassNearKickRatio=kicks.length ? ratio(count(bass,b=>kicks.some(k=>Math.abs(b.at-k.at)<=Q/16)),bass.length) : null;
  }
  return features;
}
