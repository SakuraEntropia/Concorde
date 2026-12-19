"""Offline audition of the demo with Concorde's own GM sample bank."""
from pathlib import Path
import wave

import mido
import numpy as np
import tinysoundfont
from scipy.signal import fftconvolve, lfilter

SR = 44100
SF = Path(__file__).resolve().parents[2]/"plugins/Orchestra/TimGM6mb.sf2"


def stem(events, program, stop):
    engine = tinysoundfont.Synth(samplerate=SR)
    bank = engine.sfload(str(SF))
    engine.program_select(0,bank,0,program)
    pcm = np.zeros((stop,2),np.float32)
    cursor = 0
    for at,msg in events+[(stop,None)]:
        if at>cursor:
            data = engine.generate(at-cursor)
            pcm[cursor:at] = np.frombuffer(data,np.float32).reshape(-1,2)
            cursor = at
        if msg is None:
            break
        if msg.type=="note_on" and msg.velocity>0:
            if not engine.noteon(0,msg.note,msg.velocity):
                raise ValueError("sample bank rejected note")
        else:
            engine.noteoff(0,msg.note)
    return pcm


def render(source,destination):
    programs,events = {},{}
    seconds = 0
    for msg in mido.MidiFile(source):
        seconds += msg.time
        if msg.type=="program_change":
            programs[msg.channel] = msg.program
        if msg.type in ("note_on","note_off"):
            events.setdefault(msg.channel,[]).append((round(seconds*SR),msg))
    stop = round((seconds+2.6)*SR)
    mix = np.zeros((stop,2),np.float64)
    for ch, notes in events.items():
        program = programs[ch]
        pcm = stem(notes,program,stop)
        # Match active stem levels, keeping the individual notes' relative dynamics.
        gain,pan = {73:(1.0,.16),0:(.7,-.24),42:(.72,.03)}[program]
        scale = np.percentile(np.abs(pcm),98.5)
        if not np.isfinite(scale) or scale<1e-6:
            raise ValueError("silent stem")
        mix += pcm*gain/scale*np.sqrt([1-pan,1+pan])
    # Decorrelated short stereo room, with 24 ms pre-delay and a soft high end.
    dry = mix.mean(axis=1)
    rng = np.random.default_rng(39)
    for ch in range(2):
        t = np.arange(2*SR)/SR
        ir = lfilter([.24],[1,-.76],rng.normal(size=len(t))) * np.exp(-4.4*t)
        ir[:int(.024*SR)] = 0
        ir /= np.linalg.norm(ir)
        mix[:,ch] += .18*fftconvolve(dry,ir)[:stop]
    mix[-SR:] *= np.linspace(1,0,SR)[:,None]
    mix *= .87/np.abs(mix).max()
    with wave.open(str(destination),"wb") as f:
        f.setparams((2,2,SR,0,"NONE",""))
        f.writeframes(np.round(mix*32767).astype("<i2").tobytes())
