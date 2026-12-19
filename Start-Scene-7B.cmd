@echo off
setlocal
set "CONCORDE_MIDI_DEVICE=cpu"
set "CONCORDE_MIDI_CPU_INT8=1"
set "CONCORDE_SCENE_7B=cue"
call "%~dp0Start-Scene.cmd"
