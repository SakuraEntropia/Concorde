import numpy as np, wave
from pathlib import Path
sr=44100
out=np.zeros((sr*30,2))
def play(pos,length,midi,amp,pan=0,mel=False):
    t=np.arange(int((length+.45)*sr))/sr
    f=440*2**((midi-69)/12)
    osc=np.zeros_like(t)
    for h,c in enumerate(([1,.4,.145,.075,.04,.014] if mel else [1,.31,.16,.041,.018]),1):
        osc+=c*np.sin((f*h*(1+.000042*h*h))*2*np.pi*t)*np.exp(-t*h*.65)
    env=(1-np.exp(-t/.007))*(.44+.56*np.exp(-6*t))*np.exp(-np.maximum(0,t-length)*13)
    s=osc*env*amp
    i=round(sr*pos)
    out[i:i+len(t)]+=s[:,None]*np.sqrt([.5-.5*pan,.5+.5*pan])
def voicing(t,notes,l):
    for i,m in enumerate(notes):play(t+.009*i,l,m,.14 if i==0 else .079,(i-2)*.14)
def phrase(t,notes,amp,pan):
    for dt,n,d in zip([0,.5,1],notes,[.42,.45,1.27]):play(t+dt,d,n,amp,pan,True)
for n,phrase_notes in enumerate([[74,77,76],[71,74,73],[74,77,76],[71,74,72],[74,77,76]]):
    t=6*n+.06
    voicing(t,[36,48,55,64,67],.86)
    voicing(t+1,[41,48,53,57,64],.88)
    voicing(t+2,[43,50,53,59,62] if n==0 else [40,47,52,56,62],.92)
    voicing(t+3,[36,48,55,60,64] if n==0 else [45,52,57,60,64],1.37)
    voicing(t+4.5,[36,48,55,60,64],.75)
    phrase(t+2,phrase_notes,.25 if n==4 else .32,.25 if n==4 else 0)
    if n==4:phrase(t+2,[59,62,60],.224,-.28)
for delay,vol in [(.029,.09),(.043,.063),(.067,.051),(.102,.033),(.181,.025)]:
    d=round(sr*delay)
    out[d:]+=vol*out[:-d,::-1]
out*=.87/np.max(abs(out))
with wave.open(str(Path(__file__).resolve().parents[1] / 'Concorde-Motif-Study.wav'),'wb') as f:
    f.setparams((2,2,sr,0,'NONE','not compressed'))
    f.writeframes((out*32767).astype('<i2').tobytes())
m=[74,77,76]
assert [v-3 for v in m]==[71,74,73]
assert [(x-y)%12 for x,y in zip(m,[67,67,60])]==[7,10,4]
assert [(x-y)%12 for x,y in zip([71,74,72],[64,64,57])]==[7,10,3]
for n in range(5):
    x=out[n*sr*6:(n+1)*sr*6];print(n,round(20*np.log10(np.mean(x*x)**.5),2),np.max(abs(x)))
