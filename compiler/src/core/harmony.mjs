import {qn,attack,shape} from '../../score.mjs';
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

const scales={maj:[0,2,4,5,7,9,11],min:[0,2,3,5,7,8,10],dorian:[0,2,3,5,7,9,10],mixolydian:[0,2,4,5,7,9,10]};
const pc=x=>(x%12+12)%12;
export function kernel(p,key) {
  const m=/^([A-G])([b#]?):(maj|min|dorian|mixolydian)$/.exec(key);
  if(!m)return null;
  const tonic=pc(pcs[m[1]]+({'':0,b:-1,'#':1})[m[2]]);
  const offset=pc(p-tonic), degree=scales[m[3]].indexOf(offset)+1;
  // Two narrow major-key tendencies. No blanket rule for modal or chromatic notes.
  const tendency=m[3]==='maj'?({4:-1,7:1}[degree]??null):null;
  return {tonic,offset,degree:degree||null,tendency};
}
export function shell(p,label) {
  const c=chord(label);
  if(!c)return null;
  const interval=pc(p-c.root), member=c.tones.includes(pc(p));
  const names=['root','b9','9','b3','3','11','#11/b5','5','b13/#5','6/13','b7','7'];
  return {root:c.root,interval,member,role:member?names[interval]:'outside-symbol'};
}
export function harmony({parts,key,keyAreas=[],changes,emit}) {
  const events=[];
  for(const [role,line] of Object.entries(parts)) {
    if(role==='drums')continue;
    const mono=shape(line)==='monophonic';
    for(const [i,n] of line.entries()) {
      const active=t=>keyAreas.find(s=>s.at<=t&&t<s.end)?.key??key;
      const k=kernel(n.pitch,active(n.at)), next=line[i+1];
      const cuts=new Set([n.at,n.end]);
      for(const c of [...changes,...keyAreas]) for(const t of [c.at,c.end])if(n.at<t&&t<n.end)cuts.add(t);
      const times=[...cuts].sort((a,b)=>a-b);
      for(const [j,t] of times.slice(0,-1).entries()) {
        const label=changes.find(c=>c.at<=t&&t<c.end)?.label??null;
        const s=shell(n.pitch,label);
        events.push({role,id:n.id,atQN:qn(t),endQN:qn(times[j+1]),pitch:n.pitch,kernel:kernel(n.pitch,active(t)),shell:s,label});
        if(s&&!s.member)emit('harmony.outside',n,{label,interval:s.interval},'音高不在给定和弦符号所列音集中，可作色彩或经过音。','比较最近和弦音与保留原音的听感。',t);
      }
      if(!mono||!attack(n)||!k?.tendency||!next||active(n.at)!==active(next.at)||n.end!==next.at||!attack(next))continue;
      if(next.pitch-n.pitch!==k.tendency)
        emit('harmony.tendency',next,{from:n.pitch,actual:next.pitch,expected:n.pitch+k.tendency,degree:k.degree},
          '大调第 '+k.degree+' 级没有按常用半音方向解决。','可改为 MIDI '+(n.pitch+k.tendency)+'，也可保留延迟或跳进。');
    }
  }
  return {key:key??null,events};
}
