import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {Q,importClip,event,readEvents} from './score.mjs';
import {analyze,describe,chord,clearance} from './features.mjs';
import {compilePair} from './pair.mjs';
import {generation,feedback,checkClip,replay,withCandidate,policyFor} from './rules.mjs';

const base=()=>JSON.parse(readFileSync(new URL('examples/peak.json',import.meta.url),'utf8'));
const rows=(ps,r)=>ps.map((p,i)=>[r+i,i,1,p,90,0]);
const two=(u,l)=>({upper:rows(u,'u'),lower:rows(l,'l'),lengthQN:u.length});
const raw=()=>({id:'fixture',units:16,mask:[true,true,true,true],tempo:[[0,110]],task:'melody_to_keys',
  energy_proxy:[99],key:'C:maj',chords:[[0,16,'C:maj',0]],
  events:[[0,0,71,12,90,0,0],[3,0,74,4,80,1,0],[3,4,70,4,90,1,0],[3,8,73,4,100,1,0]]});
const policy=policyFor('melody_to_keys');

test('first maximum, rebound, exact three edits, manual velocity and immutable base',()=>{
  const d=base(),first=compilePair(d);
  assert.equal(first.anchorQN,4);
  assert.deepEqual(first.lower.map(n=>n[3]),[65,64,67,71,69,67,65]);
  assert.equal(d.lower[3][3],64);
  d.upper[6][3]=d.upper[7][3]=74;
  const moved=compilePair(d);
  assert.equal(moved.anchorQN,6);
  assert.deepEqual(moved.lower.map(n=>n[3]),[65,64,67,64,69,73,71]);
  assert.deepEqual(moved.lower.filter((n,i)=>n[3]!==first.lower[i][3]).map(n=>n[0]),['L5','L7','L8']);
  assert.equal(moved.lower[1][4],47);
  assert.deepEqual(moved.facts.vertical.slice(-2).map(s=>s.gap),[1,3]);
  d.locks.push({id:'L7',field:'pitch',value:67});
  const conflict=compilePair(d);
  assert.equal(conflict.checks[0].id,'SYS-003');
  assert.deepEqual(conflict.patch,[]);
});

test('anchors, last beat and unintended repeat produce separate results',()=>{
  const d=base();
  d.exception.anchor={kind:'event',id:'deleted'};
  assert.equal(compilePair(d).verdict,'unknown');
  d.exception.anchor={kind:'beat',atQN:7};
  assert.equal(compilePair(d).checks[0].id,'EXC-003');
  d.exception.anchor={kind:'event',id:'U5'};
  d.lower[5][3]=70;
  assert.equal(compilePair(d).checks.find(c=>c.id==='EXC-002').status,'fail');
  d.lower[5][3]=58; // thirteen semitones
  assert.equal(compilePair(d).verdict,'pass');
});

test('imitation, inversion, lock conflict and wrong entrance',()=>{
  const d=two([67,69,67,71],[60,60,60,60]);
  d.lower.shift();
  d.motif={kind:'transpose',count:2,shift:-7,delayQN:1,keepDuration:true};
  assert.deepEqual(compilePair(d).lower.slice(0,2).map(n=>n[3]),[60,62]);
  d.motif={kind:'invert',count:2,first:60,delayQN:1};
  assert.equal(compilePair(d).lower[1][3],58);
  d.locks=[{id:'l2',field:'pitch',value:60}];
  assert.equal(compilePair(d).verdict,'fail');
  d.motif.delayQN=0;
  assert.equal(compilePair(d).checks[0].id,'MOT-001');
});

test('motion, parallel families, crossing and disjoint spans',()=>{
  const d=two([67,69,71,74],[60,62,59,62]);
  const result=compilePair(d);
  assert.deepEqual(result.facts.transitions.map(t=>t.motion),['parallel','contrary','parallel']);
  assert.equal(compilePair({...d,forbid:['fifth','octave']}).checks.filter(c=>c.status==='fail').length,2);
  assert.equal(compilePair({...two([60],[62]),forbid:['crossing']}).verdict,'fail');
  const s=two([67,69],[60,62]);
  s.upper[0][2]=0.5;
  assert.equal(compilePair(s).facts.transitions.length,0);
});

test('integer triplet clock, duplicate ID rejection and invalid input',()=>{
  const notes=readEvents([0,1,2].map(i=>['t'+i,i/3,1/3,60,90,0]),'lead',Q,new Set());
  assert.equal(notes.at(-1).end,Q);
  assert.equal(describe(notes,Q).occupiedRatio,1);
  assert.throws(()=>compilePair({...two([67],[60]),lower:rows([60],'u')}),/SYS-001/);
  const r=raw();
  r.events[0][3]=0;
  assert.throws(()=>importClip(r),/SYS-001/);
});

test('all 480 native MIDI positions survive at both ends of a 64-bar score',()=>{
  const starts=[0,255].flatMap(beat=>Array.from({length:480},(_,i)=>beat*480+i));
  const rows=starts.map(t=>['n'+t,t/480,1/480,65,80,0]);
  const notes=readEvents(JSON.parse(JSON.stringify(rows)),'lead',256*Q,new Set());
  assert.deepEqual(notes.map(event),rows);
  assert.equal(notes.at(-1).end,256*Q);
  assert.equal(notes.reduce((sum,n)=>sum+(n.end-n.at),0),2*Q);
  // V1 sixteenth-based microtiming must not be rounded to the MIDI grid.
  const clip=importClip({...raw(),events:[[3,0.00001,72,4,95,0,0]]});
  assert.equal(event(clip.parts.lead[0])[1],0.00001/4);
});

function viaNode(script,args,lines) {
  const path=fileURLToPath(new URL(script,import.meta.url));
  const input=lines.map(line=>JSON.stringify(line)).join('\n')+'\n';
  const result=spawnSync(process.execPath,[path,...args],{input,encoding:'utf8',timeout:10000,windowsHide:true});
  assert.ifError(result.error);
  assert.equal(result.status,0,result.stderr);
  return result.stdout.trim();
}

test('desktop JSON loop and compiler CLI retain one-tick attacks and half-open releases',()=>{
  const lower=[['a',478/480,1/480,60,85,0],['b',479/480,1/480,61,85,0]];
  const upper=[['u',479/480,1/480,68,88,0]];
  const doc={upper,lower,lengthQN:16};
  const messages=[{role:'user',content:doc}];
  const reply=viaNode('../apps/desktop/score_loop.mjs',[],[messages,{kind:'accept'}]);
  const [step,done]=reply.split(/\r?\n/).map(s=>JSON.parse(s));
  assert.deepEqual(step.messages,messages);
  assert.equal(done.kind,'completed');
  const pair=JSON.parse(viaNode('./cli.mjs',['pair','-'],[step.messages[0].content]));
  assert.deepEqual(pair.lower,lower);
  assert.deepEqual(pair.facts.vertical.map(s=>[s.lower,s.atQN,s.endQN]),[['b',479/480,1]]);
  const packet={lengthQN:16,parts:{upper,lower:pair.lower},
    theory:{enabled:['harmony','orchestration'],instruments:{lower:{voices:1}},
      chords:[[0,479/480,'C:maj'],[479/480,16,'Db:maj']]}};
  const review=JSON.parse(viaNode('./cli.mjs',['analyze','-'],[packet]));
  assert.equal(review.features.orchestration.lower.maxActive,1);
  assert.deepEqual(review.features.harmony.events.filter(n=>n.role==='lower')
    .map(n=>[n.id,n.atQN,n.endQN,n.label]),[
    ['a',478/480,479/480,'C:maj'],['b',479/480,1,'Db:maj']
  ]);
});

test('tie and rounding do not create a new attack, chords have no forced contour',()=>{
  const r=raw();
  r.events=[[3,0,72,4,99,0,1],[3,4,73,12.00001,90,0,2],[3,4,74,4,95,0,0]];
  const clip=importClip(r),f=analyze(clip).roles.lead;
  assert.equal(clip.clampedEnds,1);
  assert.equal(f.attacks,2);
  assert.equal(f.line,null);
  assert.equal(f.firstHighestAttack.pitch,74);
  assert.equal(checkClip(clip).verdict,'fail');
});

test('parse harmony from the symbol, preserve slash bass and unknown',()=>{
  assert.deepEqual(chord('D:min/5'),{root:2,bass:9,tones:[2,5,9]});
  assert.equal(chord('Eb:maj/3').bass,7);
  assert.equal(chord('N'),null);
  assert.equal(chord('C:unsupported'),null);
});

test('no answer leakage via IDs, hash, annotations or energy',()=>{
  const r=raw(),original=generation(importClip(r));
  r.events.unshift([0,1,60,1,80,0,0]);
  r.energy_proxy=[0]; r.key='F:min'; r.chords=[];
  assert.deepEqual(generation(importClip(r)),original);
  assert.deepEqual(Object.keys(original.context.visible),['lead']);
  assert.equal(original.context.visible.lead.features.line.stepRatio,0);
  assert.equal(original.context.visible.lead.features.line.leapRatio,1);
});

test('held note is checked through its whole span, half-open boundary excluded',()=>{
  const clip=importClip(raw());
  const f=feedback(clip);
  assert.equal(f.focus.atQN,1);
  assert.equal(f.focus.actualGap,-1);
  assert.equal(f.verdict,'advisory');
  assert.deepEqual(f.edit.allowedInclusive,[0,69]);
  const r=raw();
  r.events[0][3]=4;
  assert.equal(checkClip(importClip(r)).verdict,'pass');
  assert.equal(clearance(clip.parts.lead,[]).minGap,null);
  assert.equal(checkClip(clip,{clearance:{min:1,severity:'hard'}}).verdict,'fail');
});

test('replay validates the preimage, bounds, scope and revision and preserves source',()=>{
  const clip=importClip(raw()),f=feedback(clip);
  const patch={revision:f.revision,id:'keys-1',field:'pitch',before:71,after:59};
  assert.equal(replay(clip,policy,patch).report.verdict,'pass');
  assert.equal(clip.parts.keys[0].pitch,71);
  assert.throws(()=>replay(clip,policy,{...patch,after:70}),/MEL-001/);
  assert.throws(()=>replay(clip,policy,{...patch,field:'velocity'}),/SYS-003/);
  clip.parts.lead[1].pitch=75;
  assert.throws(()=>replay(clip,policy,patch),/SYS-004/);
});

test('external response cannot edit source roles or reference unavailable harmony',()=>{
  const clip=importClip(raw());
  const candidate=withCandidate(clip,{keys:clip.parts.keys.map(event)});
  assert.equal(analyze(candidate).harmony,null);
  assert.deepEqual(checkClip(candidate),checkClip(clip));
  assert.throws(()=>withCandidate(clip,{lead:[]}),/SYS-004/);
  assert.throws(()=>withCandidate(clip,{keys:[['lead-1',0,1,60,80,0]]}),/SYS-001/);
  const profile={range:{min:40,max:65,role:'keys',severity:'hard'}};
  assert.equal(feedback(candidate,profile).rule,'MEL-001');
});

test('drums are unpitched and blind prompts expose style and length only',()=>{
  const d=importClip({...raw(),task:'drum_fill',style:'funk',events:[[2,0,36,1,90,0,0]]});
  const f=analyze(d).roles.drums;
  assert.deepEqual(f.drumKeys,{36:1});
  assert.equal(f.range,undefined);
  assert.deepEqual(generation(d).context.visible,{});
  assert.equal(checkClip(d,{density:{min:1,max:4,role:'drums',severity:'soft'}}).verdict,'advisory');
  assert.throws(()=>generation(d,{range:{role:'drums',severity:'hard',min:1,max:80}}));
});

test('supplied harmony is opt-in, constrains pitch class, and ignores off-boundary notes',()=>{
  const clip=importClip(raw()),p={...policy,chordEntry:{severity:'soft'}};
  assert.equal(generation(clip).context.suppliedChanges,undefined);
  assert.deepEqual(generation(clip,p).context.suppliedChanges[0].tones,[0,4,7]);
  const packet=feedback(clip,p);
  assert.equal(packet.diagnostics.find(c=>c.id==='HAR-001').status,'fail');
  const patch={revision:packet.revision,id:'keys-1',field:'pitch',before:71,after:59};
  assert.throws(()=>replay(clip,p,patch),/HAR-001/);
  assert.equal(replay(clip,p,{...patch,after:60}).report.verdict,'pass');
  const other=withCandidate(clip,{keys:[['k',1,1,71,80,0]]},p);
  assert.equal(checkClip(other,p).checks.find(c=>c.id==='HAR-001').status,'unknown');
});
