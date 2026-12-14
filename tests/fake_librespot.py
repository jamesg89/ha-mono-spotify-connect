#!/usr/bin/env python3
"""Pretends to be librespot: fires onevent 'playing' and writes stereo PCM (L=440Hz, R=1000Hz) to stdout."""
import math, os, struct, subprocess, sys, time
args = sys.argv[1:]
onevent = args[args.index("--onevent")+1]
def fire(ev, **kw):
    subprocess.run([sys.executable, onevent], env={**os.environ, "PLAYER_EVENT": ev, **kw})
time.sleep(0.5)
fire("playing"); fire("volume_changed", VOLUME="32768")
sr=44100; n=0; out=sys.stdout.buffer
start=time.time()
for _ in range(int(4/0.05)):
    frames=[]
    for i in range(int(sr*0.05)):
        t=(n+i)/sr
        frames.append(struct.pack("<hh", int(12000*math.sin(2*math.pi*440*t)), int(12000*math.sin(2*math.pi*1000*t))))
    n+=int(sr*0.05); out.write(b"".join(frames)); out.flush()
fire("paused")
time.sleep(30)
