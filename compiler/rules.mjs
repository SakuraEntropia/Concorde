import {inspect} from './src/compiler.mjs';
import {createHash} from 'node:crypto';
import {tasks,attack,qn,columns,event,validPitch,byTime,readEvents} from './score.mjs';
import {describe,clearance,chord} from './features.mjs';

export const version='concorde.mrc/0.1';
export const revision = input => createHash('sha256').update(JSON.stringify(input)).digest('hex');
export function verdict(checks) {
  const required=checks.filter(c=>c.severity==='hard');
  if (required.some(c=>c.status==='fail')) return 'fail';
  if (required.some(c=>c.status==='unknown')) return 'unknown';
  return checks.some(c=>c.status==='fail')?'advisory':'pass';
}

export function check(id,severity,expected,evidence=[],known=true) {
  return {id,severity,expected,status:!known?'unknown':evidence.length?'fail':'pass',evidence};
}

// A policy is explicit. There is no global ban on doubling the lead or playing in unison.
export function policyFor(task) {
  if (task==='melody_to_keys') return {clearance:{min:1,severity:'soft'}};
  return {};
}

export function validatePolicy(task,policy) {
  const out=tasks.get(task).output;
  if (!policy || typeof policy!=='object'||Array.isArray(policy)) throw Error('Expected a policy object');
  for (const [name,r] of Object.entries(policy)) {
    if(name==='theory')continue;
    if (!['soft','hard'].includes(r.severity)) throw Error('Set hard or soft severity for '+name);
    if (name==='clearance' && task==='melody_to_keys' && Number.isInteger(r.min) && r.min>=0) continue;
    if (name==='chordEntry' && task==='melody_to_keys') continue;
    if (!out.includes(r.role)) throw Error('Invalid target role for '+name);
    if (name==='range' && r.role!=='drums' && validPitch(r.min) && validPitch(r.max) && r.max>=r.min) continue;
    if (name==='density' && Number.isFinite(r.min) && Number.isFinite(r.max) && r.min>=0 && r.max>=r.min) continue;
    throw Error('Unsupported or invalid rule '+name);
  }
}

// Explicit conditional task only. No measurements of the target part in this map.
function changes(clip) {
  return (clip.labels.chords??[]).map(({at,end,label})=>({
    atQN:qn(at),endQN:qn(end),label,tones:chord(label)?.tones??null
  }));
}

export function checkClip(clip,policy=policyFor(clip.task)) {
  validatePolicy(clip.task,policy);
  const {parts,length}=clip;
  const checks=[check('SYS-001','hard','valid normalized event spans and MIDI fields')];
  for (const role of tasks.get(clip.task).output) {
    const present=parts[role]?.some(attack)??false;
    checks.push(check('TASK-001','hard',{requiredAttackRole:role},present?[]:[{role,actual:0}]));
  }
  if (policy.clearance) {
    const {min,severity}=policy.clearance;
    const {limits}=clearance(parts.lead??[],parts.keys??[]);
    const evidence=limits.filter(({n,ceiling})=>ceiling-n.pitch<min).map(({n,u,at,ceiling})=>
      ({id:n.id,atQN:qn(at),pitch:n.pitch,leadId:u.id,leadPitch:u.pitch,
        actualGap:ceiling-n.pitch,maxPitch:ceiling-min}));
    checks.push(check('TEX-001',severity,{minLeadMinusKeys:min},evidence,limits.length>0));
  }
  if (policy.range) {
    const {min,max,severity,role}=policy.range;
    const notes=parts[role]??[];
    checks.push(check('MEL-001',severity,{role,min,max},notes.filter(n=>n.pitch<min||n.pitch>max)
      .map(n=>({id:n.id,atQN:qn(n.at),pitch:n.pitch})),!!notes.length));
  }
  if (policy.chordEntry) {
    const map=changes(clip);
    const evidence=[];
    let count=0;
    for (const {atQN,label,tones} of map) {
      if (!tones) continue;
      for (const n of parts.keys??[]) {
        if (qn(n.at)!==atQN || !attack(n)) continue;
        count++;
        if (!tones.includes(n.pitch%12)) evidence.push({id:n.id,atQN,pitch:n.pitch,label,tones});
      }
    }
    checks.push(check('HAR-001',policy.chordEntry.severity,
      {predicate:'keys attacks exactly at labeled segment starts use chord tones',eligibleAttacks:count},
      evidence,count>0));
  }
  if (policy.density) {
    const {min,max,severity,role}=policy.density;
    const ns=parts[role]??[];
    const actual=ns.filter(attack).length/qn(length);
    checks.push(check('RHY-002',severity,{role,min,max,unit:'attacks/QN'},
      actual<min||actual>max?[{actual}]:[],!!ns.length));
  }
  const result={verdict:verdict(checks),checks};
  if(policy.theory){
    const task=tasks.get(clip.task);
    const select=Object.fromEntries([...task.input,...task.output].map(r=>[r,parts[r]??[]]));
    result.theory=inspect(select,length,policy.theory);
    result.verdict=['fail','unknown','advisory','pass'].find(v=>v===result.verdict||v===result.theory.verdict);
  }
  return result;
}

// Build model input from an allowlist. Even the revision hash excludes target notes.
export function generation(clip,policy=policyFor(clip.task)) {
  validatePolicy(clip.task,policy);
  const {input,output}=tasks.get(clip.task);
  const visible={};
  for (const role of input) {
    const notes=clip.parts[role];
    visible[role]=notes ? {features:describe(notes,clip.length),events:notes.map(event)} : null;
  }
  const context={task:clip.task,lengthQN:qn(clip.length),tempoQN_BPM:clip.tempo,
    style:clip.style,eventColumns:columns,tieBits:'1 carry-in, 2 carry-out',visible};
  if(policy.theory){
    const sources=Object.fromEntries(input.map(r=>[r,clip.parts[r]??[]]));
    context.musicFeatures=inspect(sources,clip.length,policy.theory).features;
  }
  if (policy.chordEntry) {
    context.suppliedChanges=changes(clip);
    if (!context.suppliedChanges.some(c=>c.tones)) throw Error('HAR-001 missing supplied chords');
  }
  const target={generate:output,preserve:input,policy,required:'At least one attack per generated role'};
  if (policy.chordEntry) target.chordEntry='At labeled segment starts, use listed pitch classes for keys attacks.';
  return {schema:version,mode:'generate',revision:revision({context,target}),context,target,
    response:{format:'JSON object keyed by generated role',eventColumns:columns,
      constraints:'Use unique IDs, MIDI integers, positive durations and local QN positions. No prose.'}};
}

function identity(clip,policy) {
  return revision([version,clip.id,clip.length,clip.tempo,clip.style,policy,policy.chordEntry?changes(clip):null,
    [...tasks.get(clip.task).input,...tasks.get(clip.task).output].map(r=>clip.parts[r]?.map(event))]);
}

// A repair packet names only candidate facts. Never append it to a blind generation prompt.
export function feedback(clip,policy=policyFor(clip.task),report=checkClip(clip,policy)) {
  const failing=report.checks.filter(c=>c.status!=='pass');
  const problem=failing.find(c=>c.status==='fail' && c.severity==='hard')??failing[0];
  const observed={};
  for (const role of tasks.get(clip.task).output) {
    const notes=clip.parts[role];
    if (!notes?.length) continue;
    const {attacks,densityPerQN,attacksPer4QN,meanVelocity,maxActive,range,drumKeys,gridPhaseCounts}=
      describe(notes,clip.length);
    observed[role]={attacks,densityPerQN,attacksPer4QN,meanVelocity,maxActive,range,drumKeys,gridPhaseCounts};
  }
  const base={schema:version,mode:'review',task:clip.task,revision:identity(clip,policy),observed,
    verdict:report.verdict,policy,diagnostics:report.checks.map(({evidence,...c})=>
      ({...c,count:evidence.length,first:evidence[0]??null}))};
  if(report.theory){
    base.theory={...report.theory,llm:{...report.theory.llm,
      allowedRoles:tasks.get(clip.task).output,preserveRoles:tasks.get(clip.task).input}};
  }
  if (!problem) return base;
  if (problem.id==='HAR-001')
    return {...base,action:'Check chord-entry pitch classes against supplied changes.',changes:changes(clip)};
  if (!['TEX-001','MEL-001'].includes(problem.id) || problem.status==='unknown')
    return {...base,action:'review missing evidence or revise rhythm/role coverage'};
  const role=problem.id==='TEX-001'?'keys':policy.range.role;
  const notes=clip.parts[role];
  const item=problem.evidence.find(e=>!notes.find(n=>n.id===e.id).tie);
  if (!item) return {...base,action:'resolve ties in the parent score before editing'};
  const i=notes.findIndex(n=>n.id===item.id), n=notes[i];
  const range=policy.range?.role===role?policy.range:{min:0,max:127};
  const limit=report.checks.find(c=>c.id==='TEX-001')?.evidence.find(e=>e.id===item.id);
  const overlaps=role==='keys' ? (clip.parts.lead??[]).filter(u=>u.at<n.end&&u.end>n.at) : [];
  const ceiling=policy.clearance && overlaps.length ?
    Math.min(...overlaps.map(u=>u.pitch))-policy.clearance.min : 127;
  const max=Math.min(range.max,limit?.maxPitch??127,ceiling);
  if (range.min>max) return {...base,action:'no pitch satisfies these combined targets, review priorities'};
  const entry=policy.chordEntry && changes(clip).find(c=>c.atQN===qn(n.at));
  const allowedPitchClasses=entry?.tones??undefined;
  if (allowedPitchClasses && !allowedPitchClasses.some(pc=>range.min+(pc-range.min%12+12)%12<=max))
    return {...base,action:'no pitch satisfies the combined range and chord constraints'};
  return {...base,mode:'repair',rule:problem.id,focus:item,
    context:{columns,nearby:notes.filter((x,j)=>Math.abs(i-j)<=2 || (x.at<n.end&&x.end>n.at)).map(event),
      overlappingLead:overlaps.map(event)},
    edit:{id:n.id,role,field:'pitch',before:n.pitch,allowedInclusive:[range.min,max],allowedPitchClasses,
      preserve:'All other events and fields. Prefer the same pitch class if feasible.'},
    response:'Return only a JSON object with revision, id, field, before, after (integer MIDI pitch).'};
}

// Propose a new snapshot. Recheck all rules even when a patch fits the local domain.
export function replay(clip,policy,patch) {
  const packet=feedback(clip,policy);
  if (patch.revision!==packet.revision) throw Error('SYS-004 stale revision');
  const edit=packet.edit;
  if (!edit || patch.id!==edit.id || patch.field!==edit.field || patch.before!==edit.before ||
      Object.keys(patch).some(k=>!['revision','id','field','before','after'].includes(k)))
    throw Error('SYS-003 unauthorized patch');
  const [lo,hi]=edit.allowedInclusive;
  if (!validPitch(patch.after) || patch.after<lo || patch.after>hi) throw Error('MEL-001 outside domain');
  if (edit.allowedPitchClasses && !edit.allowedPitchClasses.includes(patch.after%12))
    throw Error('HAR-001 outside chord');
  const changed=clip.parts[edit.role].map(n=>n.id===edit.id?{...n,pitch:patch.after}:n).sort(byTime);
  const next={...clip,parts:{...clip.parts,[edit.role]:changed}};
  return {clip:next,report:checkClip(next,policy)};
}

export function withCandidate(source,response,policy=policyFor(source.task)) {
  const {input,output}=tasks.get(source.task);
  if (Object.keys(response).length!==output.length || output.some(r=>!Array.isArray(response[r])))
    throw Error('SYS-004 expected only '+output.join(','));
  const parts=Object.fromEntries(input.filter(r=>source.parts[r]).map(r=>[r,source.parts[r]]));
  const ids=new Set(Object.values(parts).flat().map(n=>n.id));
  for (const r of output) parts[r]=readEvents(response[r],r,source.length,ids);
  return {...source,parts,labels:policy.chordEntry?{chords:source.labels.chords}:{}};
}
