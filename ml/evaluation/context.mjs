// A reference diagnostic, independent of models. Accept a model-generated fixture by path.
import {readFileSync} from 'node:fs';
import {kernel,shell} from '../../compiler/src/core/harmony.mjs';
import {validPitch} from '../../compiler/score.mjs';
const config=JSON.parse(readFileSync(process.argv[2]??new URL('../configs/context.json',import.meta.url)));
function features(notes,labels) {
  if (!Array.isArray(notes)||!notes.length||notes.length!==labels.length||!notes.every(validPitch))
    throw Error('Supply one chord symbol per MIDI pitch');
  return {
    kernel:notes.map(n=>kernel(n,config.key)?.offset??null),
    intervals:notes.slice(1).map((p,i)=>p-notes[i]),
    shell:notes.map((p,i)=>{
      const s=shell(p,labels[i]);
      if(!s)return null;
      if(!s.member)return 'outside';
      return ['3','b3'].includes(s.role)?'third':s.role;
    })
  };
}
const original=features(config.source,config.sourceHarmony);
for(const [name,notes] of Object.entries(config.candidates)) {
  const actual=features(notes,config.targetHarmony);
  const match={};
  for(const k of Object.keys(original)) {
    const obs=actual[k], ref=original[k];
    match[k]=!ref.length||[...ref,...obs].some(x=>x===null||x==='outside')?null:
      obs.length===ref.length&&obs.every((x,i)=>x===ref[i]);
  }
  console.log(JSON.stringify({name,notes,match,actual}));
}
