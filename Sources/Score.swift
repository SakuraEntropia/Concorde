import Foundation

// Beat positions are absolute eighth-note ticks in the four-bar study.
let length = 32
let names = ["Motif", "Counterpoint", "Foundation"]
let instruments = ["Felt piano", "Glass keys", "Soft bass"]
func pitchName(_ p: Int) -> String {
    ["C","C♯","D","D♯","E","F","F♯","G","G♯","A","A♯","B"][p % 12] + String(p / 12 - 1)
}
struct Note: Codable, Equatable, Identifiable {
    var id = UUID()
    var tick: Int
    var span: Int
    var pitch: Int
    var velocity = 85
    var locked = false
    var end: Int { tick + span }
    func sounds(_ t: Int) -> Bool { tick <= t && t < end }
}
struct Track: Codable, Equatable {
    var notes: [Note]
    var mute = false
    var solo = false
    var volume: Double = 0.75
}
struct Score: Codable, Equatable {
    var version = 1
    var bpm = 104
    var tracks: [Track]
    var seconds: Double { Double(length) * 30 / Double(bpm) }
    func audible(_ i: Int) -> Bool {
        !tracks[i].mute && (!tracks.contains(where: { $0.solo }) || tracks[i].solo)
    }
    func validate() throws {
        guard version == 1, tracks.count == 3, (50...200).contains(bpm) else { throw Problem("工程版本、轨数或速度不支持") }
        var ids = Set<UUID>()
        for track in tracks {
            guard (0...1).contains(track.volume), track.notes.count <= length else { throw Problem("音量或音符数量无效") }
            var head = 0
            for n in track.notes {
                guard (head..<length).contains(n.tick), (1...length).contains(n.span), n.end <= length,
                      (36...84).contains(n.pitch), (1...127).contains(n.velocity), ids.insert(n.id).inserted else {
                    throw Problem("工程内有越界、重叠或身份重复的音符")
                }
                head = n.end
            }
        }
    }
    static func demo() -> Score {
        func phrase(_ pitches: [Int], _ durations: [Int], _ start: Int = 0) -> Track {
            var t = start
            return Track(notes: zip(pitches,durations).enumerated().map { i, pair in
                defer { t += pair.1 }
                return Note(tick:t, span:pair.1,pitch:pair.0,velocity:[99,76,88,69,94,78,84][i%7])
            })
        }
        return Score(tracks:[
            phrase([62,65,69,67,65,64, 62,64,65,69,72, 74,72,69,67,65, 64,67,65,64,62],
                   [2,1,1,2,1,1, 2,1,1,2,2, 3,1,2,1,1, 2,1,1,1,3]),
            phrase([55,58,62,60, 57,53,55,60, 62,65,64,60, 57,55,57,53],
                   [2,1,1,2, 3,1,2,2, 2,2,3,1, 2,2,1,3],2),
            phrase([38,45,34+12,41,43,50,45,38],Array(repeating:4,count:8))
        ])
    }
}
struct Problem: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}
struct Proposal {
    var score: Score
    var track: Int
    var explanation: String
    var prompt: String
    var base: Score
    var removed: [Note] { base.tracks[track].notes.filter { !score.tracks[track].notes.contains($0) } }
    var added: [Note] { score.tracks[track].notes.filter { !base.tracks[track].notes.contains($0) } }
}

enum Writer {
    static func plan(_ request: String, on score: Score, track: Int, range: Range<Int>) throws -> Proposal {
        try score.validate()
        guard score.tracks.indices.contains(track), !range.isEmpty, range.lowerBound >= 0, range.upperBound <= length else { throw Problem("请选择有效乐句") }
        let q = request.trimmingCharacters(in:.whitespacesAndNewlines).lowercased()
        func has(_ words: String...) -> Bool { words.contains { q.contains($0) } }
        let inverse = has("倒影","invert","inversion")
        let answer = has("复调","模仿","对位","回答","canon","imitat","counterpoint","低声部")
        let clash = has("摩擦","小二度","紧张","顶点","碰撞","tension")
        let target = clash || answer ? 1 : track
        let old = score.tracks[target].notes
        let inScope = old.filter { range.contains($0.tick) && $0.end <= range.upperBound }
        let keep = old.filter { !inScope.contains($0) }
        let source = score.tracks[0].notes.filter { range.contains($0.tick) && $0.end <= range.upperBound }
        var result = score
        var edited = inScope
        var why = ""
        if has("不要","禁止","别","not ","don't") { throw Problem("本地模式暂不能可靠解释否定句。请先锁定要保留的音，再给出单项变换。") }
        if answer && clash { throw Problem("请先生成回答并采纳，再单独添加最高点摩擦。") }
        if clash {
            guard let peak = source.map(\.pitch).max(), let hit = source.first(where: { $0.pitch == peak }) else { throw Problem("选区没有主旋律") }
            let t = hit.tick
            guard t + 4 <= range.upperBound else { throw Problem("最高点后需要两拍空间，请扩展选区或移动最高音。") }
            guard (t..<t+4).allSatisfy({ tick in source.contains { $0.sounds(tick) && $0.pitch == peak } }) else {
                throw Problem("主旋律最高音需要维持两拍。请先延长，或让下一拍保持同音。")
            }
            var cut = [Note]()
            for n in edited {
                if n.end <= t || n.tick >= t+4 { cut.append(n); continue }
                if n.tick < t { var a = n; a.span = t-n.tick; cut.append(a) }
                if n.end > t+4 { cut.append(Note(tick:t+4,span:n.end-t-4,pitch:n.pitch,velocity:n.velocity)) }
            }
            edited = cut + [Note(tick:t,span:2,pitch:peak-1),Note(tick:t+2,span:2,pitch:peak-3)]
            guard edited.allSatisfy({ n in n.tick == t || !source.contains { u in u.tick < n.end && n.tick < u.end && abs(n.pitch-u.pitch) == 1 } }) else { throw Problem("选区其他位置也有小二度，请先调整或缩小范围。") }
            why = "最高点 \(pitchName(peak)) 下方保留一次小二度，下一拍下行全音，间距从 1 打开到 3 半音。"
        } else if answer {
            let delay = has("两拍","2拍","2 beats") ? 4 : (has("同时","同步") ? 0 : 2)
            let src = source.filter { $0.tick + delay < range.upperBound }
            guard src.count >= 2 else { throw Problem("延迟进入后至少要有两个源音留在选区内。") }
            let free = has("自由","反向","反行","复调","对位","counterpoint")
            let notes = try solve(src, all:score.tracks[0].notes, delay:delay,inverse:inverse,free:free)
            edited = zip(src,notes).map { n,p in
                let t = n.tick + delay
                return Note(tick:t,span:min(n.span,range.upperBound-t),pitch:p,velocity:max(1,n.velocity-8))
            }
            why = "以 Motif 为源，延迟 \(delay/2) 拍，首音下移纯五度。" + (inverse ? "围绕回答首音倒影。" : "保留开头音程。") + (free ? "后续按反向运动、协和间距和小跳选路。" : "严格跟随源音程。")
        } else if q.hasPrefix("notes ") || q.hasPrefix("音符 ") {
            let keys = ["c":0,"d":2,"e":4,"f":5,"g":7,"a":9,"b":11]
            var at = range.lowerBound
            edited = []
            for part in q.split(separator:" ").dropFirst() {
                let items = part.split(separator:":",omittingEmptySubsequences:false)
                guard items.count <= 2, let d = Int(items.count == 2 ? String(items[1]) : "2"), (1...length).contains(d), at+d <= range.upperBound else { throw Problem("音长需为正整数个八分音符，且不超出选区。") }
                defer { at += d }
                if items[0] == "-" { continue }
                let key = String(items[0])
                guard let first = key.first, let value = keys[String(first)], let oct = key.last?.wholeNumberValue, key.count == 2 || (key.count == 3 && ["#","b"].contains(String(key.dropFirst().first!))) else { throw Problem("音符格式如 notes D4:2 F4:1 A4:1 -:2") }
                let pitch = 12*(oct+1)+value+(key.contains("#") ? 1 : (key.count==3 ? -1 : 0))
                edited.append(Note(tick:at,span:d,pitch:pitch))
            }
            guard !edited.isEmpty else { throw Problem("请输入至少一个音符。") }
            why = "按输入顺序替换所选区间，冒号后的时值单位为八分音符。"
        } else {
            guard let first = edited.first else { throw Problem("选区没有完整音符。") }
            if inverse {
                for i in edited.indices { edited[i].pitch = 2*first.pitch-edited[i].pitch }
                why = "以 \(pitchName(first.pitch)) 为轴反转音程，起音与力度不变。"
            } else if has("逆行","reverse","retrograde") {
                for i in edited.indices { edited[i].tick = range.lowerBound + range.upperBound - edited[i].end }
                why = "在选区内反转音符和休止的时间顺序，保留各音时值。"
            } else if has("舒展","从容","拉长","展开") {
                guard edited.count >= 2, let i = edited.indices.dropFirst().first(where: { edited[$0].span >= 2 && edited[$0].tick == edited[$0-1].end }) else { throw Problem("缺少能让出半拍的相邻长音。") }
                edited[i-1].span += 1; edited[i].tick += 1; edited[i].span -= 1
                why = "从第 \(i+1) 个音借半拍给前音，句尾时间不变。对应先验 redistribute_time。"
            } else if has("上移","下移","升高","降低","升八度","降八度","transpose","octave") {
                let amount = has("八度","octave") ? 12 : (has("五度") ? 7 : (has("全音") ? 2 : 1))
                let delta = has("下移","降","down","-") ? -amount : amount
                for i in edited.indices { edited[i].pitch += delta }
                why = "整段移调 \(delta) 个半音，保留节奏。"
            } else { throw Problem("本地规则支持模仿、复调、倒影、逆行、最高点摩擦、舒展、升降八度或 notes 音列。请一次选择一个操作。") }
        }
        for n in inScope where n.locked {
            guard let i = edited.firstIndex(where: { $0.tick == n.tick && $0.span == n.span && $0.pitch == n.pitch }) else { throw Problem("第 \(n.tick/8+1) 小节的 \(pitchName(n.pitch)) 已锁定。请调整选区或手动解锁。") }
            edited[i] = n
        }
        for i in edited.indices {
            let a = edited[i]
            if let n = inScope.first(where: { $0.tick == a.tick && $0.pitch == a.pitch && $0.span == a.span && $0.velocity == a.velocity }) { edited[i] = n }
        }
        result.tracks[target].notes = (keep+edited).sorted { $0.tick < $1.tick }
        guard edited.allSatisfy({ (36...84).contains($0.pitch) }) else { throw Problem("结果超出 C2–C6，请调整音区。") }
        guard result != score else { throw Problem("当前乐句已经符合这条指令。") }
        try result.validate()
        return Proposal(score:result,track:target,explanation:why,prompt:request,base:score)
    }

    // Dynamic programming over a single answer voice. Keep the two-note head exact.
    static func solve(_ source: [Note], all:[Note], delay:Int, inverse:Bool, free:Bool) throws -> [Int] {
        var paths = [Int:(Int,[Int])]()
        func upper(_ i:Int) -> Int? { all.first(where: { $0.sounds(source[i].tick + delay) })?.pitch }
        let scale = Set([0,2,4,5,7,9,10])
        for (i,n) in source.enumerated() {
            let ideal = source[0].pitch-7 + (inverse ? -1 : 1)*(n.pitch-source[0].pitch)
            let options = !free || i<2 ? [ideal] : Array(43...72).filter { scale.contains($0%12) }
            var next = [Int:(Int,[Int])]()
            for p in options where (36...84).contains(p) {
                if i==0 { next[p]=(0,[p]); continue }
                let high = upper(i), last = upper(i-1)
                let gap = (high ?? p+7)-p
                var cost = abs(p-ideal) + (gap<3 ? 20 : 0)
                if ![0,3,4,7,8,9].contains(abs(gap)%12) { cost += 12 }
                for prev in paths.keys.sorted() {
                    let (score,line) = paths[prev]!
                    let jump = abs(p-prev)
                    var penalty = jump + max(0,jump-5)*3 + (jump==0 ? 4 : 0)
                    if let high, let last, (high-last)*(p-prev)>0 {
                        penalty += 8
                        if [0,7].contains(abs(gap)%12) && gap == last-prev { penalty += 16 }
                    }
                    let total = score+cost+penalty
                    if total < (next[p]?.0 ?? Int.max) { next[p] = (total,line+[p]) }
                }
            }
            paths = next
        }
        guard let p = paths.keys.sorted().min(by:{paths[$0]!.0 < paths[$1]!.0}) else { throw Problem("回答声部超出可用音区。") }
        return paths[p]!.1
    }
}
