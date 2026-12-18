import {slices,qn,shape} from '../../score.mjs';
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

export function counterpoint({parts,emit}) {
  const upper=parts.upper??parts.lead, lower=parts.lower??parts.keys;
  if(!upper?.length||!lower?.length||[upper,lower].some(s=>shape(s)!=='monophonic'))
    return {status:'unknown',reason:'需要两条独立的单声部旋律'};
  const facts=relations(upper,lower);
  for(const t of facts.transitions)if(t.parallel) {
    const n=lower.find(x=>x.id===t.to[1]);
    emit('counterpoint.parallel',n,{family:t.parallel,from:t.from,to:t.to},'两声部同向进入连续纯音程，独立感可能减弱。','可反向或斜向进行，齐奏或平行织体可保留。');
  }
  for (const v of facts.vertical) {
    if (!v.crossed) continue;
    const high = upper.find(n => n.id === v.upper);
    const low = lower.find(n => n.id === v.lower);
    emit('counterpoint.crossing', low, {upper:v.upper,pitches:v.pitches},
      '指定低声部高于上声部。','核对声部交换意图与音区。', Math.max(high.at,low.at));
  }
  return {...facts,status:facts.vertical.length?'known':'unknown'};
}
