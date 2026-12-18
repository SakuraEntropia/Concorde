import Foundation

struct RuleBook: Codable {
    struct Profile: Codable { var works:Int; var pairs:Int; var p99:Int; var complete:Bool }
    var version:Int
    var evidence:[String:[String]]
    var reviewOnly:[String]
    var pop909:Profile?
    static func read(_ url:URL) throws -> Self {
        let rules = try JSONDecoder().decode(Self.self,from:Data(contentsOf:url))
        guard rules.version==1, !rules.evidence.isEmpty,
              rules.evidence.values.allSatisfy({ Set($0).isDisjoint(with:rules.reviewOnly) }) else { throw Problem("规则库无效") }
        return rules
    }
}
struct Finding: Codable, Equatable {
    let code, level:String
    let track, tick:Int
    let reason, repair:String
    let evidence:[String]
    var summary:String { "\(names[track]) · \(tick/8+1).\(tick%8/2+1)\(tick%2==1 ? "+" : "")  \(reason) \(repair)" }
}
struct Harness {
    let rules:RuleBook
    func check(_ proposal:Proposal, range:Range<Int>) -> [Finding] {
        let i = proposal.track
        var items = [Finding]()
        func emit(_ code:String,_ level:String,_ t:Int,_ why:String,_ fix:String,_ refs:[String]=[]) {
            items.append(Finding(code:code,level:level,track:i,tick:t,reason:why,repair:fix,evidence:refs))
        }
        do { try proposal.score.validate() } catch {
            emit("score.invalid","error",range.lowerBound,error.localizedDescription,"请修正音域、长度或重叠。")
            return items
        }
        let base = proposal.base, score = proposal.score
        if score.bpm != base.bpm || score.tracks.indices.contains(where:{ j in
            var channel = score.tracks[j]
            if j==i { channel.notes=base.tracks[j].notes }
            return channel != base.tracks[j]
        }) { emit("scope.track","error",range.lowerBound,"非目标轨或混音设置发生改变。","只返回目标声部。") }
        for n in proposal.removed + proposal.added {
            if n.tick < range.lowerBound || n.end > range.upperBound { emit("scope.time","error",n.tick,"改动越过选区。","缩短时值或移回选区。") }
        }
        for n in proposal.removed where n.locked {
            emit("lock.changed","error",n.tick,"改写了锁定的 \(pitchName(n.pitch))。","保留原音、原起点和时值。")
        }
        let line = score.tracks[i].notes
        let added = Set(proposal.added.map(\.id))
        if i == 0, let stats = rules.pop909, stats.complete {
            for (a,b) in zip(line,line.dropFirst()) where added.contains(a.id) || added.contains(b.id) {
                let jump = abs(a.pitch-b.pitch)
                if jump > stats.p99 {
                    emit("melody.leap","warning",b.tick,"跳进 \(jump) 半音，超过 POP909 主旋律 P99（\(stats.p99)）。","若想连贯，可换八度或插入经过音。刻意跳进可保留。",["pop909:MELODY"])
                }
            }
        }
        if i<2 {
            let other = score.tracks[1-i].notes
            for n in proposal.added {
                for o in other where o.tick < n.end && n.tick < o.end && abs(n.pitch-o.pitch)==1 {
                    emit("voices.minorSecond","warning",max(n.tick,o.tick),"\(pitchName(n.pitch)) 与 \(pitchName(o.pitch)) 相距半音。","需要摩擦可保留，想放松可将低音下移全音。",["interval:1"])
                }
            }
        }
        if !proposal.added.isEmpty && proposal.added.reduce(0,{$0+$1.span}) == proposal.removed.reduce(0,{$0+$1.span}) &&
            proposal.added.map(\.span) != proposal.removed.map(\.span) {
            emit("time.redistribution","info",range.lowerBound,"改变了音符时值，发声总时长不变。","试听重音是否仍合适。",rules.evidence["redistribute_time"] ?? [])
        }
        return items
    }
}

// Only validated, bounded note text crosses the model boundary. No scripts or filesystem access.
struct ModelLoop {
    let harness:Harness
    typealias Provider = (String) async throws -> String
    func generate(_ q:String, score:Score, track:Int, range:Range<Int>, provider:Provider) async throws -> (Proposal,[Finding],Int) {
        let context = score.tracks.enumerated().map { j,part in
            names[j] + ": " + part.notes.filter{$0.tick < range.upperBound && $0.end > range.lowerBound}.map{
                "\($0.tick) \(pitchName($0.pitch)):\($0.span)" + ($0.locked ? " LOCK" : "")
            }.joined(separator:", ")
        }.joined(separator:"\n")
        let prompt = """
        Write one monophonic replacement for \(names[track]) within ticks [\(range.lowerBound),\(range.upperBound)).
        Return only notes D4:2 F4:1 -:1 A4:2 etc. Use ASCII # or b, C2 to C6. A tick is an eighth note.
        Start at the range start. - means rest. Keep locked notes. Use leading rests for delayed entries.
        Cover the entire selection including rests. Other tracks are read-only.
        \(context)
        Request: \(q)
        """
        var feedback = ""
        for round in 1...3 {
            try Task.checkCancellation()
            let raw = try await provider(prompt+feedback)
            try Task.checkCancellation()
            do {
                guard raw.utf8.count<=2048,raw.lowercased().hasPrefix("notes ") else { throw Problem("只返回 notes 音列。") }
                var p = try Writer.plan(raw,on:score,track:track,range:range)
                let parts = raw.split(separator:" ").dropFirst()
                let sum = parts.reduce(0){ total,part in total+(Int(part.split(separator:":").last ?? "") ?? 2) }
                guard sum == range.count else { throw Problem("选区长 \(range.count) 格，返回了 \(sum) 格。请补齐休止或缩短。") }
                p.prompt = q
                let issues = harness.check(p,range:range)
                let errors = issues.filter{$0.level=="error"}
                let warnings = issues.filter{$0.level=="warning"}
                if errors.isEmpty && (warnings.isEmpty || round == 3 || q.contains("保留摩擦") || q.contains("故意")) {
                    p.explanation = "模型第 \(round) 轮通过硬约束，仍需试听。"
                    return (p,issues,round)
                }
                let report = try JSONEncoder().encode(Array((errors+warnings).prefix(8)))
                feedback = "\nPrevious: \(raw)\nDiagnostics: \(String(decoding:report,as:UTF8.self))\nFix errors. Consider warnings in light of the request."
            } catch {
                feedback = "\nPrevious: \(raw.prefix(256))\nInvalid: \(error.localizedDescription) Return corrected notes."
            }
        }
        throw Problem("三轮未通过校验。\(feedback.suffix(220))")
    }
}
