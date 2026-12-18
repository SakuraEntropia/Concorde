import Foundation

private extension Data {
    mutating func be<T:FixedWidthInteger>(_ value:T) {
        var v = value.bigEndian
        Swift.withUnsafeBytes(of:&v) { append(contentsOf:$0) }
    }
    mutating func ascii(_ s:String) { append(contentsOf:s.utf8) }
    mutating func vlq(_ n:Int) {
        var value = n
        var bytes = [UInt8(value&127)]
        value >>= 7
        while value > 0 { bytes.append(UInt8(value&127)|128); value >>= 7 }
        append(contentsOf:bytes.reversed())
    }
}
enum Render {
    static func midi(_ score:Score) -> Data {
        var out = Data()
        out.ascii("MThd"); out.be(UInt32(6)); out.be(UInt16(1)); out.be(UInt16(4)); out.be(UInt16(480))
        func chunk(_ data:Data) { out.ascii("MTrk"); out.be(UInt32(data.count)); out.append(data) }
        let us = 60_000_000 / score.bpm
        var conductor = Data([0,255,81,3,UInt8(us>>16),UInt8((us>>8)&255),UInt8(us&255),0,255,88,4,4,2,24,8])
        conductor.vlq(length*240); conductor.append(contentsOf:[255,47,0]); chunk(conductor)
        for (i,part) in score.tracks.enumerated() {
            let ch = UInt8(i)
            var data = Data([0,255,3,UInt8(names[i].utf8.count)])
            data.ascii(names[i])
            data.append(contentsOf:[0,192+ch,[0,10,33][i]])
            var t = 0
            for n in part.notes {
                data.vlq((n.tick-t)*240); data.append(contentsOf:[144+ch,UInt8(n.pitch),UInt8(n.velocity)])
                data.vlq(n.span*240); data.append(contentsOf:[128+ch,UInt8(n.pitch),0]); t = n.end
            }
            data.vlq((length-t)*240); data.append(contentsOf:[255,47,0]); chunk(data)
        }
        return out
    }
    static func wav(_ score:Score) -> Data {
        let sr = 44100
        let frames = Int((score.seconds*Double(sr)).rounded())
        var pcm = [Double](repeating:0,count:frames*2)
        for (i,track) in score.tracks.enumerated() where score.audible(i) {
            let pan = [0.38,0.66,0.5][i]
            for n in track.notes {
                let from = n.tick*frames/length, to = n.end*frames/length
                let omega = 2 * Double.pi * 440 * pow(2,Double(n.pitch-69)/12)
                let amp = track.volume * Double(n.velocity)/127 * 0.38
                for f in from..<to {
                    let t = Double(f-from)/Double(sr)
                    let a = omega*t
                    let env = min(1,t*175) * min(1,Double(to-f)/320) * exp(-t * [2.4,3.6,1.25][i])
                    let body = sin(a) + 0.24*sin(a*2) + [0.13,0.23,0.06][i]*sin(a*[3.002,4.01,3.0][i])
                    let s = amp * env * body
                    pcm[2*f] += s*sqrt(1-pan); pcm[2*f+1] += s*sqrt(pan)
                }
            }
        }
        var out = Data()
        func le(_ n:Int) { out.be(UInt32(n).byteSwapped) }
        out.ascii("RIFF"); le(36+frames*4); out.ascii("WAVEfmt "); le(16); le(0x20001)
        le(sr); le(sr*4); le(0x100004); out.ascii("data"); le(frames*4)
        let samples = pcm.map { Int16(max(-1,min(1,$0))*32767).littleEndian }
        samples.withUnsafeBytes { out.append(contentsOf:$0) }
        return out
    }
}
