import SwiftUI
import AVFoundation
import UniformTypeIdentifiers

struct Endpoint {
    let url:URL, model:String
    static func configured() -> Self? {
        let env = ProcessInfo.processInfo.environment
        guard let s=env["CONCORDE_CHAT_URL"], let url=URL(string:s), let model=env["CONCORDE_MODEL"],
              url.scheme=="https" || (url.scheme=="http" && ["localhost","127.0.0.1"].contains(url.host ?? "")) else { return nil }
        return Self(url:url,model:model)
    }
    func ask(_ prompt:String) async throws -> String {
        var req = URLRequest(url:url, timeoutInterval:35)
        req.httpMethod="POST"; req.setValue("application/json",forHTTPHeaderField:"Content-Type")
        if let token = ProcessInfo.processInfo.environment["CONCORDE_API_KEY"] {
            req.setValue("Bearer \(token)",forHTTPHeaderField:"Authorization")
        }
        req.httpBody = try JSONSerialization.data(withJSONObject:["model":model,"messages":[["role":"user","content":prompt]]])
        let (data,r) = try await URLSession.shared.data(for:req)
        guard let http = r as? HTTPURLResponse,http.statusCode==200,
              let json = try JSONSerialization.jsonObject(with:data) as? [String:Any],
              let c = json["choices"] as? [[String:Any]],let m = c.first?["message"] as? [String:Any],
              let text = m["content"] as? String else { throw Problem("模型服务响应错误，未应用修改。") }
        return text.trimmingCharacters(in:.whitespacesAndNewlines)
    }
}

@MainActor final class Studio: ObservableObject {
    @Published var score = Score.demo()
    @Published var track = 0
    @Published var selected:UUID?
    @Published var area = 0..<length
    @Published var prompt = ""
    @Published var proposal:Proposal?
    @Published var findings = [Finding]()
    @Published var useNew = true
    @Published var inline = false
    @Published var sidebar = true
    @Published var loop = true
    @Published var playing = false
    @Published var playhead = 0.0
    @Published var notice = "就绪"
    @Published var history = [String]()
    @Published var past = [Score]()
    @Published var future = [Score]()
    @Published var remote = false
    @Published var working = false
    @Published var title = "First Light"
    @Published var errorText = ""
    var player:AVAudioPlayer?
    var audioTicket = UUID()
    var requestID = UUID()
    var job:Task<Void,Never>?
    let endpoint = Endpoint.configured()
    let harness:Harness?
    init() {
        if let url=Bundle.main.url(forResource:"rules",withExtension:"json"),let book=try? RuleBook.read(url) {
            harness=Harness(rules:book)
        } else { harness=nil; errorText="规则库不可用，请用 build.sh 构建完整应用。" }
    }
    var active:Score { useNew ? proposal?.score ?? score : score }
    var current:Note? { active.tracks[track].notes.first{$0.id==selected} }
    var areaName:String {
        let l = area.lowerBound, r = area.upperBound
        return l%8==0 && r%8==0 ? "Bars \(l/8+1)–\(r/8)" : "\(l/8+1).\(l%8/2+1)\(l%2==1 ? "+" : "") · \(area.count) × ⅛"
    }
    func stop(_ rewind:Bool=true) {
        audioTicket = UUID(); player?.stop(); player=nil; playing=false
        if rewind { playhead=0 }
    }
    func play() {
        if playing { stop(false); return }
        let ticket=UUID(); audioTicket=ticket; playing=true
        let s=active
        Task {
            let data = await Task.detached(priority:.userInitiated) { Render.wav(s) }.value
            guard ticket==audioTicket else { return }
            do {
                let a=try AVAudioPlayer(data:data)
                a.numberOfLoops = loop ? -1 : 0
                a.currentTime = playhead*s.seconds/Double(length)
                guard a.play() else { throw Problem("音频设备无法开始回放") }
                player=a
            } catch { stop(); errorText=error.localizedDescription }
        }
    }
    func tick() {
        if let p=player,playing {
            if p.isPlaying { playhead=p.currentTime/p.duration*Double(length) }
            else { stop() }
        }
    }
    func seek(_ tick:Double) {
        playhead = max(0,min(31.99,tick))
        if let a=player { a.currentTime=playhead*a.duration/Double(length) }
    }
    func refresh() { if playing { stop(false); play() } }
    func change(_ edit:(inout Score)->Void) {
        guard proposal==nil && !working else { notice="先处理当前提案"; return }
        var next=score; edit(&next)
        guard next != score else { return }
        do { try next.validate() } catch { notice=error.localizedDescription; return }
        past.append(score); if past.count>100 { past.removeFirst() }
        future.removeAll(); score=next; refresh(); notice="已编辑"
    }
    func undo(_ redo:Bool=false) {
        guard proposal==nil && !working else { return }
        if redo,let s=future.popLast() { past.append(score); score=s }
        else if !redo,let s=past.popLast() { future.append(score); score=s }
        selected=nil; refresh()
    }
    func edit(_ id:UUID,lock:Bool=false,_ action:(inout Note)->Void) {
        let j=track
        guard let i=score.tracks[j].notes.firstIndex(where:{$0.id==id}) else { return }
        guard lock || !score.tracks[j].notes[i].locked else { notice="该音已锁定"; return }
        change { s in action(&s.tracks[j].notes[i]); s.tracks[j].notes.sort{$0.tick<$1.tick} }
    }
    func delete() {
        guard let n=current,!n.locked else { notice="请先选中未锁定的音符";return }
        let t=track; change{$0.tracks[t].notes.removeAll{$0.id==n.id}}; selected=nil
    }
    func add(_ t:Int,_ p:Int) {
        let n=Note(tick:t,span:1,pitch:p)
        let j=track
        change { s in s.tracks[j].notes.append(n); s.tracks[j].notes.sort{$0.tick<$1.tick} }
        selected=n.id
    }
    func compare() { useNew.toggle(); refresh() }
    func discard() {
        requestID=UUID(); job?.cancel(); job=nil; working=false
        proposal=nil; findings=[]; useNew=true; errorText=""; inline=false; refresh()
    }
    func accept() {
        guard let p=proposal,p.base==score,!findings.contains(where:{$0.level=="error"}) else { return }
        proposal=nil; change{$0=p.score}; useNew=true; history.append(p.prompt); findings=[]; notice="已采纳 · ⌘Z 撤销"
    }
    func preview(_ p:Proposal,_ messages:[Finding]) throws {
        if let bad=messages.first(where:{$0.level=="error"}) { throw Problem(bad.summary) }
        selected=nil; track=p.track; proposal=p; findings=messages; useNew=true; prompt=""; notice="预览中"; refresh()
    }
    func submit() {
        guard !working, proposal==nil else { return }
        inline=false; sidebar=true; errorText=""
        guard let harness else { errorText="未找到规则库";return }
        let q=prompt.trimmingCharacters(in:.whitespacesAndNewlines)
        guard !q.isEmpty else { return }
        let t=track, r=area, s=score
        if remote,let endpoint {
            working=true; let id=UUID(); requestID=id
            job=Task {
                defer { if self.requestID==id { self.working=false } }
                do {
                    let (p,f,_)=try await ModelLoop(harness:harness).generate(q,score:s,track:t,range:r,provider:endpoint.ask)
                    guard id==requestID,s==score else { return }
                    try preview(p,f)
                } catch { if id==requestID { errorText=error.localizedDescription } }
            }
        } else {
            do { let p=try Writer.plan(q,on:s,track:t,range:r); try preview(p,harness.check(p,range:r)) }
            catch { errorText=error.localizedDescription; notice="未应用" }
        }
    }
    func save(_ ext:String) {
        let panel=NSSavePanel()
        panel.nameFieldStringValue=title+"."+ext
        panel.allowedContentTypes=[UTType(filenameExtension:ext) ?? .data]
        guard panel.runModal() == .OK,let url=panel.url else { return }
        do {
            let data:Data
            switch ext {
            case "wav": data=Render.wav(active)
            case "mid": data=Render.midi(active)
            default: data=try JSONEncoder().encode(score)
            }
            try data.write(to:url,options:.atomic); notice="已保存 \(url.lastPathComponent)"
        } catch { sidebar=true;errorText=error.localizedDescription }
    }
    func open() {
        let panel=NSOpenPanel()
        panel.allowedContentTypes=[UTType(filenameExtension:"concorde") ?? .data,.json]
        guard panel.runModal() == .OK,let url=panel.url else { return }
        do {
            let s=try JSONDecoder().decode(Score.self,from:Data(contentsOf:url)); try s.validate()
            stop();discard();change{$0=s}; title=url.deletingPathExtension().lastPathComponent; selected=nil; area=0..<length; history=[]
        } catch { sidebar=true;errorText=error.localizedDescription }
    }
}
