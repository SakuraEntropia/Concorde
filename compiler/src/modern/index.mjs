import {attack,qn} from '../../score.mjs';
// Treat groove and planing as optional resources. No hard prohibition by style.
export function modern({parts,beat,changes,emit}) {
  const accents=[],extensions=[],blocks=[];
  for(const [role,line] of Object.entries(parts)) {
    const groups=new Map();
    for(const n of line.filter(attack)) {
      if(n.at%beat && (n.velocity>=96 || n.end>n.at+beat-n.at%beat)){
        accents.push({role,id:n.id,atQN:qn(n.at),velocity:n.velocity});
        emit('modern.offbeat',n,{phase:n.at%beat/beat,velocity:n.velocity},'弱位重音或跨越下一拍的延音形成切分候选。','需要稳拍时移向拍点，需要律动时保留。');
      }
      if(role==='drums')continue;
      const group=groups.get(n.at)??[];group.push(n.pitch);groups.set(n.at,group);
    }
    let prev;
    for(const [at,ps] of groups){
      if(prev?.length===ps.length && ps.length>=3 && ps[0]!==prev[0] &&
          ps.every((p,i)=>p-prev[i]===ps[0]-prev[0]))
        blocks.push({role,atQN:qn(at),shift:ps[0]-prev[0]});
      prev=ps;
    }
  }
  for(const c of changes)if(/:(maj|min)?(9|11|13)\b|\((?:[#b]?(?:9|11|13))(?:,|\))/.test(c.label))
    extensions.push({atQN:qn(c.at),label:c.label});
  return {accentCandidates:accents,parallelBlocks:blocks,extensionSymbols:extensions};
}
