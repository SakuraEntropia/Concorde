import {slices} from '../../score.mjs';
export function orchestration({parts,instruments,emit}) {
  const result={};
  for(const [role,notes] of Object.entries(parts)) {
    const cfg=instruments[role];
    let maxActive=0;
    for(const {at,active:[ns]} of slices(notes)){
      maxActive=Math.max(maxActive,ns.length);
      if(cfg?.voices && ns.length>cfg.voices)
        emit('orchestration.capacity',ns.at(-1),{actual:ns.length,limit:cfg.voices,active:ns.map(n=>n.id)},'同时发音数超过指定的乐器容量。','可拆分声部或调整前音释放。',at);
    }
    if(role!=='drums'&&cfg?.range)for(const n of notes){
      const [lo,hi]=cfg.range;
      if(n.pitch<lo||n.pitch>hi)emit('orchestration.range',n,{pitch:n.pitch,range:cfg.range},'超出给定的乐器实音区间。','优先保留音级换八度，或更换乐器。');
    }
    result[role]={maxActive,instrument:cfg?.name??null,rangeKnown:role!=='drums'&&!!cfg?.range};
  }
  return result;
}
