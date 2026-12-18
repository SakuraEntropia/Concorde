/**
 * Concorde music-only fork of @deepseek-ai/dsh-agent-loop 0.3.0-rc.1
 * https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/core/agent-loop
 * Adapted ReactLoopAgent.turn and inbox splice. Native app owns the model,
 * score and compiler. No shell, filesystem tools, credential or chat storage.
 *
MIT License

Copyright (c) 2026 DeepSeek

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

*/
import {createInterface} from "node:readline";
const lines=createInterface({input:process.stdin,crlfDelay:Infinity})[Symbol.asyncIterator]();
const send = data=>process.stdout.write(JSON.stringify(data)+"\n");
async function receive(){
    const {done,value}=await lines.next();
    if(done)throw Error('host disconnected');
    return JSON.parse(value);
}
function spliceQueue(inbox, splice, removedCount) {
	const { target, start, inserted } = splice;
	const queue = inbox[target].slice();
	const removed = queue.splice(start, removedCount, ...inserted);
	const queues = {
		...inbox,
		[target]: queue
	};
	const ids = /* @__PURE__ */ new Set();
	for (const pending of [queues["next-turn"], queues["next-step"]]) for (const { id } of pending) {
		if (ids.has(id)) throw new Error(`message "${id}" is already pending`);
		ids.add(id);
	}
	return {
		queues,
		removed
	};
}

class ScoreAgent {
    constructor(initial) {
        this.phase={kind:"running",abort:new AbortController(),turn:0,step:0};
        this.trace=[];
        this.session={append:(event,data)=>this.trace.push([event,data])};
        this.messages=[];
        this.inbox={ "next-turn":[{id:"brief",messages:initial}],"next-step":[],
            get nextStep(){return this["next-step"]},
            get hasPending(){return this["next-turn"].length>0}};
    }
    throwError(e){throw e}
    async preStep(target,{step}){
        if(step>4)return {kind:"reject"};
        const {removed}=spliceQueue(this.inbox,{target,start:0,inserted:[]},this.inbox[target].length);
        this.inbox[target].length=0;
        const messages=removed.flatMap(m=>m.messages);
        if(!messages.length) return {kind:"reject"};
        this.messages.push(...messages);
        return {kind:"enter",messages,step};
    }
    async step({step}){
        send({kind:"compose",step,messages:this.messages});
        const result=await receive();
        if(result.kind==="accept")return {kind:"completed"};
        if(result.kind!=="revise")throw Error("invalid response");
        const item={id:"review-"+step,messages:result.messages};
        const {queues}=spliceQueue(this.inbox,{target:"next-step",start:0,inserted:[item]},0);
        this.inbox["next-step"]=queues["next-step"];
        return null;
    }
    async beforeStop({signal}){signal.throwIfAborted()}
	async turn() {
		if (this.phase.kind !== "running") this.throwError(/* @__PURE__ */ new Error(`agent "${this.id}": turn without driver reservation`));
		const phase = this.phase;
		const { signal } = phase.abort;
		signal.throwIfAborted();
		const turn = phase.turn + 1;
		try {
			this.session.append("turn/start", { turn });
		} catch (error) {
			this.throwError(error);
		}
		phase.turn = turn;
		let turnEnds = null;
		let target = "next-turn";
		try {
			while (true) {
				signal.throwIfAborted();
				const step = phase.step + 1;
				const decision = await this.preStep(target, {
					turn,
					step
				});
				if (decision.kind === "reject") {
					turnEnds = { kind: "blocked" };
					return false;
				}
				if (turnEnds && decision.messages.length === 0) break;
				if (phase.step === 0 && decision.messages.length === 0) {
					turnEnds = { kind: "completed" };
					return false;
				}
				signal.throwIfAborted();
				this.session.append("step/start", {
					turn,
					step
				});
				phase.step = step;
                try {
                    turnEnds = await this.step(decision);
                } finally {
                    this.session.append("step/end", {turn, step});
                }
				signal.throwIfAborted();
				if (turnEnds && this.inbox.nextStep.length === 0) {
					await this.beforeStop({
						turn,
						signal
					});
					signal.throwIfAborted();
				}
				if (turnEnds && this.inbox.nextStep.length === 0) break;
				target = "next-step";
			}
		} catch (error) {
            turnEnds = {kind:signal.aborted ? 'aborted' : 'error'};
            throw error;
		} finally {
			try {
				this.session.append("turn/end", {
					turn,
					reason: turnEnds
				});
			} catch (error) {
				this.throwError(error);
			}
		}
		if (!this.inbox.hasPending) return false;
		phase.abort = new AbortController();
		phase.wakeRequested = false;
		phase.step = 0;
		return true;
	}

}
const agent=new ScoreAgent(await receive());
await agent.turn();
const reason=agent.trace.at(-1)[1].reason.kind;
send({kind:reason,steps:agent.phase.step});
