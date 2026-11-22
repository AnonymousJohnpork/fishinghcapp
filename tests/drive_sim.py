"""
Driving simulation: a simple car model drives a winding road and a road with tight 90-degree turns using
the real driving code. No game, no screen. Fails if the car drifts too far from the road centre.
Run: python tests/drive_sim.py
"""
import importlib.util
import math
import os
import sys
import tempfile
import types

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
sys.path.insert(0, APP)
os.environ.setdefault("HC_DATA_DIR", tempfile.mkdtemp())


def load(path, name):
    held = {}; log = []
    Q = types.ModuleType("Quartz")
    def post(t, e): held[e[0]] = e[1]; log.append(e)
    Q.CGEventCreateKeyboardEvent = lambda s, c, d: (c, d); Q.CGEventPost = post; Q.kCGHIDEventTap = 0
    Q.CGEventSourceKeyState = lambda s, c: False; Q.kCGEventSourceStateHIDSystemState = 0
    sys.modules["Quartz"] = Q
    sys.modules["mss"] = types.ModuleType("mss")
    for m in ["Vision", "Foundation"]:
        sys.modules.setdefault(m, types.ModuleType(m))
    spec = importlib.util.spec_from_file_location(name, path); mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.load_modules(); return mod, held, log


def make_road(segs):
    pts = []; x = y = 0; h = 0.0
    for L, k in segs:
        for _ in range(int(L)):
            h += k; x += math.sin(h); y += math.cos(h); pts.append((x, y))
    return np.array(pts)


def run(path, name, P, HZ=30):
    mod, held, log = load(path, name)
    import hud, session as S
    mod.time.sleep=lambda x:None; mod.beep=lambda *a:None
    class A: pass
    app=A(); app.cfg=mod.load_json('/x', mod.DEFAULT_CONFIG); app.preview_visible=False
    app.cfg['avoid_trees']=False
    app.session=S.Session(tempfile.mkdtemp(),os.path.join(ROOT,'web')); app.session.pub.send=lambda *a,**k:None
    prof=dict(mod.DEFAULT_ROUTES['Highway']); app.profile=lambda:prof
    mod.Sensors.start=lambda self: None
    d=mod.Driver(app); app.driver=d; sn=d.sensors
    clock=[0.0]; mod.time.time=lambda: clock[0]
    d.start_driving()
    x,y,h,v,steer=0.0,0.0,0.0,10.0,0.0   # v in studs/s ~ mph
    errs=[]; steer_hist=[]; speeds=[]; i0=0
    for step in range(int(HZ*90)):
        dt=1.0/HZ; clock[0]+=dt
        # sensors
        sn.speed,sn.speed_t=round(v),clock[0]; sn.signs,sn.signs_t={'stop':0,'warning':0},clock[0]
        sn.lights={'red':0,'green':0,'yellow':0,'rail_pair':False}; sn.gear,sn.gear_t='3',clock[0]
        # geometry -> angle to look-ahead point (like the minimap)
        dists=np.hypot(P[:,0]-x,P[:,1]-y); i=int(np.argmin(dists[i0:i0+400]))+i0; i0=i
        if i>=len(P)-60: break
        def ang(k):
            tx,ty=P[min(i+k,len(P)-1)]; a=math.degrees(math.atan2(tx-x,ty-y))-math.degrees(h)
            return (a+180)%360-180
        la=int(12+v*0.6)
        a=ang(la)+np.random.normal(0,1.5)          # minimap pixel noise
        d.far_angle=ang(la*2)
        d.drive(a, prof, clock[0])
        # vehicle: Roblox-like chassis
        A_,D_,W_,S_=held.get(0),held.get(2),held.get(13),held.get(1)
        tgt=(1 if D_ else 0)-(1 if A_ else 0)
        rate=5.0 if tgt else 3.0
        steer+=max(-rate*dt,min(rate*dt,tgt-steer))
        h+=steer*0.9*dt*min(1,v/15)                # yaw rate
        v+= (9 if W_ else 0)*dt - (22 if S_ else 0)*dt - 0.03*v*dt - 0.8*dt
        v=max(0,v); x+=math.sin(h)*v*dt; y+=math.cos(h)*v*dt
        # lateral error vs road centre
        seg=P[i+1]-P[i]; n=np.array([seg[1],-seg[0]])/np.linalg.norm(seg); errs.append(abs(np.dot([x-P[i][0],y-P[i][1]],n)))
        steer_hist.append(steer); speeds.append(v)
    T=step/HZ
    toggles=lambda codes: sum(1 for c,dn in log if c in codes and dn)/T
    sh=np.array(steer_hist); sp=np.array(speeds)
    return {"steer presses/s":toggles((0,2)),"gas/brake presses/s":toggles((13,1)),
            "steering jerk":float(np.std(np.diff(sh))*HZ),"lane error (avg)":float(np.mean(errs)),
            "speed wobble":float(np.std(np.diff(sp))*HZ),"distance":float(i0)}


if __name__ == "__main__":
    ok = True
    for title, segs, limit in (("winding road", [(300,0),(250,0.004),(200,0),(220,-0.006),(150,0),(120,0.012),(250,0),(300,-0.003),(200,0)], 2.5),
                               ("tight 90-degree turns", [(250,0),(45,0.035),(200,0),(45,-0.035),(250,0),(40,0.039),(250,0)], 3.0)):
        np.random.seed(1)
        P = make_road(segs)
        r = run(os.path.join(APP, "hc_driver.py"), "sim_" + title.split()[0], P)
        done = r["distance"] >= len(P) - 120
        good = done and r["lane error (avg)"] <= limit
        ok &= good
        print(f"{'PASS' if good else 'FAIL'} {title}: lane error {r['lane error (avg)']:.2f} (max {limit}), "
              f"distance {r['distance']:.0f}/{len(P)}, steering jerk {r['steering jerk']:.2f}")
    sys.exit(0 if ok else 1)
