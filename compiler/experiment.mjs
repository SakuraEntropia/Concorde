// Exercise the same compiler on real sources, keeping artificial targets separate.
import {strict as assert} from 'node:assert';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import {mkdirSync,writeFileSync,readFileSync} from 'node:fs';
import {clips,matchedPair,extract} from './corpus.mjs';
import {shape,qn,attack,event,tasks} from './score.mjs';
import {compilePair} from './pair.mjs';
import {feedback,generation,policyFor,replay,checkClip,withCandidate} from './rules.mjs';

const local=fileURLToPath(new URL('../.concorde-local/',import.meta.url));
const data=process.argv[2]??join(local,'Symbolic-Music-Dataset-V1.0','data');
const out=process.argv[3]??join(local,'run');
mkdirSync(out,{recursive:true});
const save=(file,obj)=>writeFileSync(join(out,file+'.json'),JSON.stringify(obj,null,2)+'\n');
const conditioned=JSON.parse(readFileSync(new URL('examples/harmony.json',import.meta.url),'utf8'));
const counts={eligibleSources:0,transpositions:0,inversions:0,lockConflicts:0,
  roundTrips:0,singleNoteRepairs:0,fullyCleared:0,chordEntry:{pass:0,fail:0,unknown:0}};
const demos=new Map([['P565@1026.33333+64','piano'],['S008@0+64','band'],
  ['G0041@0+64','groove'],['G0036@0+19.00833','fill']]);

for await (const {clip} of clips(data)) {
  const policy=policyFor(clip.task);
  const answer=Object.fromEntries(tasks.get(clip.task).output.map(r=>[r,clip.parts[r].map(event)]));
  const reconstructed=withCandidate(clip,answer);
  const report=checkClip(clip,policy);
  assert.deepEqual(checkClip(reconstructed,policy),report);
  counts.roundTrips++;
  const packet=feedback(clip,policy,report);
  if (clip.task==='melody_to_keys') {
    const entry=checkClip(clip,conditioned).checks.find(c=>c.id==='HAR-001');
    counts.chordEntry[entry.status]++;
    if (clip.id==='P565@1026.33333+64') {
      save('piano.conditioned.generate',generation(clip,conditioned));
      save('piano.conditioned.review',feedback(clip,conditioned));
    }
  }
  if (demos.has(clip.id)) {
    const name=demos.get(clip.id);
    save(name+'.generate',generation(clip));
    save(name+'.review',packet);
    save(name+'.features',{id:clip.id,features:extract(clip),report});
    demos.delete(clip.id);
  }
  if (clip.id==='S018@1408+64') save('observed-pair',{id:clip.id,pair:matchedPair(clip)});
  if (packet.edit) {
    const {id,field,before,allowedInclusive:[lo,hi]}=packet.edit;
    // Nearest lower octave in the permitted domain. Skip if it duplicates
    // another simultaneously sounding keys pitch or no octave is available.
    const ns=clip.parts.keys, focus=ns.find(n=>n.id===id);
    const after=before-12*Math.ceil((before-hi)/12);
    if (after>=lo && !ns.some(n=>n.pitch===after && n.at<focus.end && n.end>focus.at)) {
      const patch={revision:packet.revision,id,field,before,after};
      const next=replay(clip,policy,patch);
      const hits=r=>r.checks.find(c=>c.id==='TEX-001').evidence.length;
      assert.equal(hits(next.report),hits(report)-1);
      counts.singleNoteRepairs++;
      if (next.report.verdict==='pass') counts.fullyCleared++;
      if (clip.id==='P565@1026.33333+64') {
        save('piano.patch',patch);
        save('piano.after',feedback(next.clip,policy));
      }
    }
  }

  const lead=clip.parts.lead;
  if (!lead || shape(lead)!=='monophonic') continue;
  const source=lead.filter(attack).slice(0,2);
  if (source.length<2 || source.some(n=>n.tie)) continue;
  const [a,b]=source.map(n=>n.pitch);
  const expected=[a-7,b-7,2*a-b-7];
  if (expected.some(p=>p<0||p>127)) continue;
  counts.eligibleSources++;
  // Use a one-QN extension only in the derived exercise. No reference is modified.
  const doc={lengthQN:qn(clip.length)+1,upper:source.map(event),
    lower:source.map((n,i)=>['answer'+i,qn(n.at)+1,qn(n.end-n.at),60,80,0]),
    motif:{kind:'transpose',shift:-7,count:2,delayQN:1,keepDuration:true}};
  const transposed=compilePair(doc);
  assert.deepEqual(transposed.lower.map(e=>e[3]),[a-7,b-7]);
  counts.transpositions++;
  doc.motif={kind:'invert',first:a-7,count:2,delayQN:1,keepDuration:true};
  doc.lower=transposed.lower;
  const inverted=compilePair(doc);
  assert.deepEqual(inverted.lower.map(e=>e[3]),[a-7,2*a-b-7]);
  counts.inversions++;
  if (a!==b) {
    const conflict=compilePair({...doc,locks:[{id:'answer1',field:'pitch',value:b-7}]});
    assert.equal(conflict.verdict,'fail');
    assert.deepEqual(conflict.patch,[]);
    counts.lockConflicts++;
    if (counts.lockConflicts===1) save('derived-motif',{id:clip.id,
      provenance:'Only upper attacks are observed. The lower voice and lock are synthetic.',
      input:doc,inverted,conflict});
  }
}
assert.equal(demos.size,0);
const peak=JSON.parse(readFileSync(new URL('examples/peak.json',import.meta.url),'utf8'));
const first=compilePair(peak);
peak.upper[6][3]=peak.upper[7][3]=74;
save('peak-results',{first,rebound:compilePair(peak)});
save('experiment',counts);
console.log(counts);
