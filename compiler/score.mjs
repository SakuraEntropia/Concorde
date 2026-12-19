// At 480 PPQ each native MIDI tick spans 2,500 internal ticks. The same
// clock preserves triplets and V1's five-decimal sixteenth units (3 ticks).
export const Q = 1_200_000;
export const qn = t => t / Q;
export const round = x => Math.round(x * 1e6) / 1e6;
export const ratio = (a, b) => b ? round(a / b) : null;
export const roles = ['keys','bass','drums','lead','bridge','guitar','other'];
export const tasks = new Map([
  ['melody_to_keys', {input:['lead'], output:['keys']}],
  ['band_infill', {input:['keys','guitar'], output:['bass','drums']}],
  ['drum_groove', {input:[], output:['drums']}],
  ['drum_fill', {input:[], output:['drums']}],
]);
export const attack = n => !(n.tie & 1);
export const byTime = (a,b) => a.at - b.at || a.pitch - b.pitch || a.id.localeCompare(b.id);
export const validPitch = p => Number.isInteger(p) && p >= 0 && p <= 127;
const ticks = u => Math.round(u * (Q/4));

export function importClip(row) {
  const length = ticks(row.units);
  const task = tasks.get(row.task);
  if (!task || !Number.isSafeInteger(length) || length <= 0 || !row.events?.length)
    throw Error('SYS-001 invalid task, length or events: ' + row.id);
  const parts = {};
  let clampedEnds = 0;
  for (const [i, tuple] of row.events.entries()) {
    const [p,t,pitch,d,velocity,track,tie] = tuple;
    const role = roles[p], at = ticks(t), end = at + ticks(d);
    // Each position/duration is independently rounded by the dataset writer.
    if (!tuple.every(Number.isFinite) || !Number.isInteger(p) || !role ||
        !row.mask[p] || !validPitch(pitch) || !validPitch(velocity) || !velocity ||
        !Number.isInteger(track) || track < 0 || !Number.isInteger(tie) || tie < 0 || tie > 3 ||
        at < 0 || at >= length || end <= at || end > length + 3 ||
        ((tie & 1) && at !== 0) || ((tie & 2) && Math.abs(end-length) > 3))
      throw Error('SYS-001 ' + row.id + ' event ' + i + ': ' + JSON.stringify(tuple));
    const normalizedEnd = (tie&2) ? length : Math.min(length,end);
    if (end !== normalizedEnd) clampedEnds++;
    const notes = parts[role] ??= [];
    notes.push({id:role+'-'+(notes.length+1), role, at, end:normalizedEnd,
      pitch,velocity,track,tie});
  }
  for (const notes of Object.values(parts)) notes.sort(byTime);
  if (!row.tempo?.length || row.tempo.some(([t,bpm]) =>
    !Number.isFinite(t) || t<0 || !Number.isFinite(bpm) || bpm<=0))
    throw Error('SYS-001 invalid tempo: '+row.id);
  return {id:row.id, task:row.task, length, parts, clampedEnds,
    tempo:row.tempo.map(([t,bpm])=>[qn(ticks(t)),bpm]), style:row.style??null,
    labels:{key:row.key??null, chords:row.chords?.map(([t,d,label]) =>
      ({at:ticks(t),end:ticks(t)+ticks(d),label})) ?? null,
      phrases:row.phrases?.map(list=>list.map(([t,d,s])=>[t/4,d/4,s])) ?? null}};
}

// Half-open slices: release before attack, including boundaries where one voice rests.
export function* slices(...parts) {
  const edges = [];
  for (let i=0; i<parts.length; i++) for (const n of parts[i]) {
    edges.push({t:n.at,i,n,on:true},{t:n.end,i,n,on:false});
  }
  edges.sort((a,b)=>a.t-b.t || Number(a.on)-Number(b.on));
  const sets = parts.map(()=>new Set());
  let t=0;
  for (const e of edges) {
    if (e.t>t) yield {at:t,end:e.t,active:sets.map(s=>[...s])};
    if (e.on) sets[e.i].add(e.n);
    else sets[e.i].delete(e.n);
    t=e.t;
  }
}

export function shape(notes) {
  let end=-1, overlap=false, lastAttack=-1;
  for (const n of notes) {
    if (attack(n) && n.at===lastAttack) return 'simultaneous-attacks';
    if (attack(n)) lastAttack=n.at;
    if (n.at < end) overlap=true;
    end=Math.max(end,n.end);
  }
  return overlap ? 'overlapping' : 'monophonic';
}

export const columns = ['id','atQN','durationQN','pitchOrDrumKey','velocity','tieBits'];
export const event = n => [n.id,qn(n.at),qn(n.end-n.at),n.pitch,n.velocity,n.tie];

export function tick(v) {
  const t=Math.round(v*Q);
  if (!Number.isFinite(v)||!Number.isSafeInteger(t)||Math.abs(t-v*Q)>1e-6)
    throw Error('SYS-001 unsupported QN precision');
  return t;
}

export function readEvents(rows,role,length,ids) {
  return rows.map(row=>{
    const [id,start,duration,pitch,velocity,tie]=row;
    const at=tick(start),end=at+tick(duration);
    if (row.length!==6||typeof id!=='string'||!id||ids.has(id)||at<0||end<=at||end>length||
        !validPitch(pitch)||!validPitch(velocity)||!velocity||![0,1,2,3].includes(tie)||
        ((tie&1)&&at!==0)||((tie&2)&&end!==length)) throw Error('SYS-001 malformed event '+id);
    ids.add(id);
    return {id,role,at,end,pitch,velocity,tie};
  }).sort(byTime);
}
