import SwiftUI
import AppKit
typealias LocalState<T> = SwiftUI.State<T>
extension Color {
    init(_ hex:Int) { self.init(red:Double((hex>>16)&255)/255,green:Double((hex>>8)&255)/255,blue:Double(hex&255)/255) }
}
let bg=Color(0x141518), panel=Color(0x1b1d21), lifted=Color(0x24262b), edge=Color(0x34363c)
let ink=Color(0xe4e6ea), dim=Color(0x999ea9), mint=Color(0x7cddbd), redline=Color(0xff828e)
let colors=[Color(0x9cafff),Color(0x64cebb),Color(0xe5ab72)]
let gutter:CGFloat=174
func icon(_ symbol:String,_ tip:String,_ action:@escaping ()->Void) -> some View {
    Button(action:action){Image(systemName:symbol).font(.system(size:13,weight:.medium)).frame(width:25,height:26).contentShape(Rectangle())}.buttonStyle(.plain).help(tip)
}
func label(_ text:String) -> some View {
    Text(text).font(.system(size:10,weight:.semibold)).tracking(1.1).foregroundStyle(dim)
}
func pill(_ text:String,_ highlight:Bool=false,_ action:@escaping ()->Void) -> some View {
    Button(action:action){ Text(text).font(.system(size:12,weight:.medium)).padding(.horizontal,11).frame(height:28).foregroundStyle(highlight ? bg : ink).background(highlight ? mint : lifted,in:RoundedRectangle(cornerRadius:6)) }.buttonStyle(.plain)
}
struct Hairline:View {
    var vertical=false
    var body:some View { if vertical { edge.frame(width:1) } else { edge.frame(height:1) } }
}
struct Transport:View {
    @ObservedObject var m:Studio
    var body:some View {
        HStack(spacing:10) {
            Image(systemName:"waveform.path").font(.system(size:22,weight:.bold)).foregroundStyle(mint)
            Text("Concorde").font(.system(size:15,weight:.bold))
            Hairline(vertical:true).frame(height:18)
            Text(m.title).lineLimit(1).foregroundStyle(dim)
            Spacer()
            HStack(spacing:8){
                icon("backward.end.fill","回到开头"){m.seek(0)}
                Button { m.play() } label:{Image(systemName:m.playing ? "pause.fill":"play.fill").font(.system(size:14)).frame(width:36,height:30).foregroundStyle(bg).background(mint,in:RoundedRectangle(cornerRadius:6))}.buttonStyle(.plain).help("播放 / 暂停  Space")
                icon("stop.fill","停止"){m.stop()}
                icon("repeat","循环四小节"){m.loop.toggle();m.player?.numberOfLoops=m.loop ? -1 : 0}.foregroundStyle(m.loop ? mint:dim)
            }
            HStack(spacing:12) {
                Text(String(format:"%02d . %02d . %02d",Int(m.playhead)/8+1,Int(m.playhead)%8/2+1,Int(m.playhead.truncatingRemainder(dividingBy:2)*50))).foregroundStyle(ink)
                Hairline(vertical:true).frame(height:16)
                HStack(spacing:5){Text("\(m.score.bpm)");Text("BPM").font(.system(size:10)).foregroundStyle(dim)
                    Stepper("",value:Binding(get:{m.score.bpm},set:{ bpm in m.change{$0.bpm=bpm} }),in:50...200).labelsHidden().controlSize(.mini).disabled(m.proposal != nil || m.working)}
                Hairline(vertical:true).frame(height:16); Text("4/4")
            }.monospacedDigit().padding(.horizontal,12).frame(height:33).background(bg,in:RoundedRectangle(cornerRadius:6))
            Spacer()
            icon("arrow.uturn.backward","撤销 ⌘Z"){m.undo()}.disabled(m.past.isEmpty || m.proposal != nil)
            icon("arrow.uturn.forward","重做 ⇧⌘Z"){m.undo(true)}.disabled(m.future.isEmpty || m.proposal != nil)
            Menu { Button("打开工程…"){m.open()};Button("保存已采纳工程…"){m.save("concorde")}; Divider();Button("分轨 MIDI…"){m.save("mid")};Button("混音 WAV…"){m.save("wav")} } label:{Label("文件",systemImage:"square.and.arrow.up")}.fixedSize().menuStyle(.borderlessButton)
            icon("sidebar.right","指令面板"){m.sidebar.toggle()}.foregroundStyle(m.sidebar ? mint:ink)
        }.padding(.horizontal,16).frame(height:55).background(panel)
    }
}

struct Ruler:View {
    @ObservedObject var m:Studio
    @LocalState<Int?> var anchor = nil
    var body:some View {
        GeometryReader { geo in
            let w=geo.size.width/CGFloat(length)
            Canvas { ctx,size in
                ctx.fill(Path(CGRect(x:w*CGFloat(m.area.lowerBound),y:0,width:w*CGFloat(m.area.count),height:2)),with:.color(colors[m.track]))
                for b in 0..<16 {
                    let x=CGFloat(b*2)*w
                    ctx.fill(Path(CGRect(x:x,y:b%4==0 ? 8:18,width:1,height:14)),with:.color(edge))
                    if b%4==0 { ctx.draw(Text("\(b/4+1)").font(.system(size:11,weight:.medium)).foregroundColor(ink),at:CGPoint(x:x+6,y:13),anchor:.leading) }
                }
                let x=CGFloat(m.playhead)*w
                var p=Path();p.move(to:CGPoint(x:x-5,y:15));p.addLine(to:CGPoint(x:x+5,y:15));p.addLine(to:CGPoint(x:x,y:22));p.closeSubpath();ctx.fill(p,with:.color(.white))
            }.contentShape(Rectangle()).gesture(DragGesture(minimumDistance:0).onChanged { v in
                if anchor==nil {anchor=max(0,min(31,Int(v.startLocation.x/w)))}
                if abs(v.translation.width)>4 && m.proposal==nil && !m.working,let a=anchor {
                    let t=max(0,min(31,Int(v.location.x/w)))
                    m.area=min(a,t)..<(max(a,t)+1);m.selected=nil
                }
            }.onEnded{v in if abs(v.translation.width)<=4 {m.seek(v.location.x/w)};anchor=nil})
        }.frame(height:24).background(panel).help("单击定位，拖动选择编辑范围")
    }
}
struct Clips:View {
    @ObservedObject var m:Studio
    let row:Int
    var body:some View {
        Canvas { ctx,size in
            let w=size.width/32, h=size.height
            let c=colors[row], notes=m.active.tracks[row].notes
            let low=notes.map(\.pitch).min() ?? 48, high=notes.map(\.pitch).max() ?? 72
            for b in 0..<16 { ctx.fill(Path(CGRect(x:CGFloat(2*b)*w,y:0,width:1,height:h)),with:.color(b%4==0 ? edge:lifted)) }
            for bar in 0..<4 {
                let x=CGFloat(bar*8)*w
                let box=Path(roundedRect:CGRect(x:x+2,y:4,width:w*8-4,height:h-8),cornerRadius:4)
                ctx.fill(box,with:.color(c.opacity(m.track==row ? 0.23:0.135)))
                ctx.stroke(box,with:.color(c.opacity(m.track==row ? 0.65:0.22)),lineWidth:0.8)
                ctx.draw(Text(["Theme","Answer","Bass"][row]+"  0\(bar+1)").font(.system(size:10,weight:.medium)).foregroundColor(c),at:CGPoint(x:x+8,y:14),anchor:.leading)
            }
            for n in notes {
                let y=h-12-CGFloat(n.pitch-low)/CGFloat(max(1,high-low))*(h-36)
                ctx.fill(Path(roundedRect:CGRect(x:CGFloat(n.tick)*w+3,y:y,width:CGFloat(n.span)*w-5,height:2.5),cornerRadius:1.2),with:.color(c))
            }
            ctx.fill(Path(CGRect(x:CGFloat(m.playhead)*w,y:0,width:1,height:h)),with:.color(.white.opacity(0.88)))
        }.opacity(m.active.audible(row) ? 1:0.4)
    }
}
struct Channel:View {
    @ObservedObject var m:Studio
    let row:Int
    var body:some View {
        let c=colors[row], channel=m.active.tracks[row]
        HStack(spacing:0) {
            HStack(spacing:9){
                (m.track==row ? c:Color.clear).frame(width:3)
                VStack(alignment:.leading,spacing:6){
                    HStack(spacing:7){Image(systemName:["pianokeys","waveform","tuningfork"][row]).foregroundStyle(c)
                        Text(names[row]).font(.system(size:12,weight:.semibold)); Spacer()
                        Text("0\(row+1)").font(.system(size:10,design:.monospaced)).foregroundStyle(dim)}
                    HStack(spacing:5){
                        ForEach(["M","S"],id:\.self){ key in
                            let on=key=="M" ? channel.mute:channel.solo
                            Button { m.change { s in if key=="M" {s.tracks[row].mute.toggle()} else {s.tracks[row].solo.toggle()} } } label:{
                                Text(key).font(.system(size:10,weight:.semibold)).frame(width:20,height:17).background(on ? c:edge,in:RoundedRectangle(cornerRadius:3)).foregroundStyle(on ? bg : ink)
                            }.buttonStyle(.plain)
                        }
                        Slider(value:Binding(get:{channel.volume},set:{ v in m.change{$0.tracks[row].volume=v} }),in:0...1).controlSize(.mini).tint(c)
                    }.disabled(m.proposal != nil || m.working)
                }.padding(.trailing,12)
            }.frame(width:gutter).background(m.track==row ? lifted:panel)
            Clips(m:m,row:row)
        }.frame(height:61).contentShape(Rectangle()).onTapGesture{ if m.proposal==nil && !m.working {m.track=row;m.selected=nil} }
        Hairline()
    }
}
struct Piano:View {
    @ObservedObject var m:Studio
    @LocalState<Note?> var drag = nil
    @LocalState<CGSize> var delta=CGSize.zero
    var body:some View {
        GeometryReader { geo in
            let w=(geo.size.width-gutter)/32
            let notes=m.active.tracks[m.track].notes
            let removed = m.useNew ? m.proposal?.removed ?? [] : []
            let ps=(notes+removed).map(\.pitch)
            let top=min(84,(ps.max() ?? [74,66,50][m.track])+3)
            let bottom=max(36,min(top-21,(ps.min() ?? top-16)-3))
            let rows=top-bottom+1
            let h=geo.size.height/CGFloat(rows)
            Canvas { ctx,size in
                func box(_ x:CGFloat,_ y:CGFloat,_ a:CGFloat,_ b:CGFloat,_ c:Color,_ r:CGFloat=0) {
                    ctx.fill(Path(roundedRect:CGRect(x:x,y:y,width:max(0,a),height:max(0,b)),cornerRadius:r),with:.color(c))
                }
                for j in 0..<rows {
                    let y=CGFloat(j)*h, p=top-j
                    let black=[1,3,6,8,10].contains(p%12)
                    box(0,y,gutter,h-0.7,black ? Color(0x24262a):Color(0x37393f))
                    box(gutter,y,size.width-gutter,h-0.5,black ? Color(0x16171a):Color(0x1d1f23))
                    if black { box(0,y,gutter*0.64,h-0.5,Color(0x101114)) }
                    if p%12==0 || (h>13 && !black) {ctx.draw(Text(pitchName(p)).font(.system(size:10,weight:.medium)).foregroundColor(p%12==0 ? ink:dim),at:CGPoint(x:gutter-9,y:y+h/2),anchor:.trailing)}
                }
                for t in 0..<32 {
                    let x=gutter+CGFloat(t)*w
                    box(x,0,1,size.height,Color.white.opacity(t%8==0 ? 0.17:(t%2==0 ? 0.07:0.026)))
                    if !m.area.contains(t) { box(x,0,w,size.height,.black.opacity(0.32)) }
                }
                for j in 0..<3 where j != m.track {
                    for n in m.active.tracks[j].notes where (bottom...top).contains(n.pitch) {
                        box(gutter+CGFloat(n.tick)*w+1,CGFloat(top-n.pitch)*h+2,w*CGFloat(n.span)-2,h-4,colors[j].opacity(0.16),2)
                    }
                }
                for n in removed {
                    let x=gutter+CGFloat(n.tick)*w+1,y=CGFloat(top-n.pitch)*h+1
                    box(x,y,w*CGFloat(n.span)-2,h-2,redline.opacity(0.31),2); box(x,y+h/2-1,w*CGFloat(n.span)-2,1,redline)
                }
                for n in notes {
                    let isDrag=drag?.id==n.id
                    let x=gutter+CGFloat(n.tick)*w+1+(isDrag ? delta.width:0)
                    let y=CGFloat(top-n.pitch)*h+1+(isDrag ? delta.height:0)
                    let width=w*CGFloat(n.span)-2
                    let c = m.useNew && (m.proposal?.added.contains(n) ?? false) ? mint:colors[m.track]
                    box(x,y,width,h-2,n.id==m.selected ? .white:c.opacity(0.71+Double(n.velocity)/440),2)
                    if h>11 && width>24 {
                        ctx.draw(Text((n.locked ? "• ":"")+pitchName(n.pitch)).font(.system(size:9,weight:.semibold)).foregroundColor(bg),at:CGPoint(x:x+4,y:y+(h-2)/2),anchor:.leading)
                    } else if n.locked {box(x+3,y+2,3,3,bg)}
                }
                box(gutter+CGFloat(m.playhead)*w,0,1.2,size.height,.white.opacity(0.85))
            }.contentShape(Rectangle()).gesture(DragGesture(minimumDistance:0).onChanged { v in
                guard m.proposal==nil,!m.working,v.startLocation.x>=gutter else { return }
                let t=Int((v.startLocation.x-gutter)/w), p=top-Int(v.startLocation.y/h)
                if drag==nil,let n=notes.first(where:{$0.sounds(t) && $0.pitch==p}) {drag=n;m.selected=n.id}
                if drag?.locked==false { delta = v.translation }
            }.onEnded { v in
                defer {drag=nil;delta = .zero}
                guard m.proposal==nil,!m.working,v.startLocation.x>=gutter else {return}
                if let n=drag {
                    if !n.locked {m.edit(n.id){$0.tick += Int((delta.width/w).rounded());$0.pitch -= Int((delta.height/h).rounded())}}
                } else {
                    let t=Int((v.startLocation.x-gutter)/w), p=top-Int(v.startLocation.y/h)
                    if let n=notes.first(where:{$0.sounds(t)}) {m.selected=n.id;m.notice="当前轨为单声部，拖动已有音符可改音高"}
                    else if (0..<32).contains(t) {m.add(t,p)}
                }
            })
        }
    }
}
