import {attack,shape,qn} from '../../score.mjs';
// Explicit phrase boundaries only. Do not infer an entire form from two similar notes.
export function form({parts,sections,emit}) {
  const result=[];
  for(const [role,notes] of Object.entries(parts)){
    if(role==='drums'||shape(notes)!=='monophonic')continue;
    const seen=new Map();
    for(const s of sections){
      const line=notes.filter(n=>attack(n)&&n.at>=s.at&&n.at<s.end);
      if(line.length<3)continue;
      const head=line[0];
      const pitch=line.map(n=>n.pitch-head.pitch), rhythm=line.map(n=>n.at-s.at);
      const earlier=seen.get(s.theme??s.name);
      const change=!earlier?'first':JSON.stringify(pitch)!==JSON.stringify(earlier.pitch)?'changed-intervals':
        JSON.stringify(rhythm)!==JSON.stringify(earlier.rhythm)?'changed-rhythm':'transposed-recall';
      if(!earlier)seen.set(s.theme??s.name,{pitch,rhythm});
      if(earlier&&change!=='transposed-recall')emit('form.return',head,{name:s.name,change},'同名段落的相对音程或起音位置发生变化。','若要求明确再现，可恢复首句骨架。发展段可保留差异。');
      result.push({role,name:s.name,atQN:qn(s.at),pitch,onsetsQN:rhythm.map(qn),change});
    }
  }
  return {status:result.length?'known':'unknown',phrases:result};
}
