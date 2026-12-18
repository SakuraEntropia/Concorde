import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {analyzeDocument} from '../src/compiler.mjs';
import {compilePair} from '../pair.mjs';
import {generation,feedback} from '../rules.mjs';
import {kernel,shell} from '../src/core/harmony.mjs';
import {importClip} from '../score.mjs';
const fixture=name=>JSON.parse(readFileSync(new URL('../examples/'+name+'.json',import.meta.url)));
const analyze=(theory={},upper=[['n',0,2,65,86,0]])=>analyzeDocument({lengthQN:2,parts:{upper},theory});

test('one Kernel, different Shell across the same held note',()=>{
  const {features:{harmony:{events}}}=analyze({key:'C:maj',chords:[[0,1,'G:7'],[1,2,'F:maj']]});
  assert.deepEqual(events.map(n=>n.shell.role),['b7','root']);
  assert.deepEqual(events.map(n=>n.kernel.degree),[4,4]);
  assert.equal(kernel(71,'C:maj').tendency,1);
  assert.equal(kernel(71,'D:dorian').tendency,null);
  assert.equal(shell(61,'A:min').member,false);
});
test('missing context is not a violation and cannot certify hard rules',()=>{
  const r=analyze({policy:{'harmony.outside':'hard'}});
  assert.equal(r.verdict,'unknown');assert.equal(r.llm.action,'request_context');
  assert.equal(r.features.harmony.events[0].kernel,null);
  assert.equal(r.features.harmony.events[0].shell,null);
  assert.equal(r.findings.length,0);
});
test('LMT preference switches remain independent of the facts',()=>{
  const t={key:'C:maj'}, ns=[['a',0,1,65,70,0],['b',1,1,67,65,0]];
  const r=analyze(t,ns),s=analyze({...t,policy:{'harmony.tendency':'soft'}},ns);
  assert.deepEqual(r.features,s.features);assert.equal(r.verdict,'pass');assert.equal(s.verdict,'advisory');
  assert.equal(s.llm.fix[0].actual.expected,64);
});
test('explicit intention is scoped by rule, ID, and time',()=>{
  const d=fixture('modern'), r=analyzeDocument(d);
  assert.equal(r.llm.keep[0].id,'u6');assert.equal(r.llm.keep[0].repair,null);
  d.theory.intentional[0].atQN=5;
  assert.equal(analyzeDocument(d).unmatchedIntent.length,1);
  d.theory.policy['harmony.outside']='hard';
  assert.throws(()=>analyzeDocument(d),/non-hard/);
});
test('four disciplines and modern layer can run in isolation',()=>{
  for(const name of ['harmony','counterpoint','form','orchestration','modern'])
    assert.deepEqual(Object.keys(analyze({enabled:[name]}).features),[name]);
  assert.throws(()=>analyze({enabled:['unknown']}),/modules/);
  assert.throws(()=>analyze({chords:[[0,1,'G:7'],[0,2,'C:maj']]}),/span/);
});
test('form compares motif spacing, relative intervals and onset grid',()=>{
  const d=fixture('modern');
  assert.equal(analyzeDocument(d).features.form.phrases[1].change,'transposed-recall');
  d.parts.upper[5][3]--;
  assert.equal(analyzeDocument(d).features.form.phrases[1].change,'changed-intervals');
});
test('orchestration takes overlap, range, and drum semantics into account',()=>{
  const r=analyze({instruments:{upper:{voices:1,range:[55,70]}}},[['a',0,2,60,80,0],['b',1,1,72,80,0]]);
  assert.equal(r.features.orchestration.upper.maxActive,2);
  assert.deepEqual(r.findings.map(f=>f.rule),['orchestration.capacity','orchestration.range']);
  assert.throws(()=>analyze({instruments:{drums:{range:[30,80]}}}),/range/);
});
test('modern profile detects exact planing and off-beat accents',()=>{
  const block=(t,p)=>[0,4,7].map(d=>['n'+t+d,t,.5,p+d,105,0]);
  const r=analyze({enabled:['modern']},[...block(0,60),...block(.5,62)]);
  assert.equal(r.features.modern.parallelBlocks[0].shift,2);
  assert.equal(r.features.modern.accentCandidates.length,3);
  assert.equal(r.verdict,'pass');
});
test('hard orchestration constraint blocks pair output and never changes source',()=>{
  const d=fixture('peak');d.theory={instruments:{lower:{range:[40,70]}},policy:{'orchestration.range':'hard'}};
  const r=compilePair(d);assert.equal(r.verdict,'fail');assert.deepEqual(r.patch,[]);
  assert.equal(r.lower,undefined);assert.equal(d.lower[3][3],64);
});
test('generation hides targets even with theory enabled, review names protected roles',()=>{
  const row={id:'a',task:'melody_to_keys',units:8,tempo:[[0,100]],mask:[true,true,true,true],
    events:[[0,0,65,8,90,0,0],[3,0,72,4,80,1,0]]};
  const p={theory:{key:'C:maj',chords:[[0,2,'C:maj']],policy:{'harmony.outside':'soft'}}};
  const clip=importClip(row), first=generation(clip,p);
  assert.equal(feedback(clip,p).theory.llm.fix[0].id,'keys-1');
  assert.deepEqual(feedback(clip,p).theory.llm.preserveRoles,['lead']);
  row.events[0][2]=60;assert.deepEqual(first,generation(importClip(row),p));
});

test('a local key change reinterprets a held F sharp under G major',()=>{
  const doc=analyze({key:'C:maj',keyAreas:[[1,2,'G:maj']]},[['held',0,2,66,78,0]]);
  assert.deepEqual(doc.features.harmony.events.map(n=>n.kernel.degree),[null,7]);
  assert.throws(()=>analyze({keyAreas:[[0,2,'C:maj'],[1,2,'G:maj']]}));
});
