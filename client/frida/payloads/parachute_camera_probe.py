# READ-ONLY: parachute camera table (getCameraParachuteData / getParachuteData) and which ids it is keyed by.
import sys, BigWorld
out = open(OUT, 'w')
P = sys.modules.get('shared.lib.gametoolslib.properties')
L = None
for k, m in sys.modules.items():
    if m is not None and k.endswith('legacyProperties'):
        L = m; break
for mod, tag in ((P, 'properties'), (L, 'legacyProperties')):
    if mod is None:
        out.write('%s missing\n' % tag); continue
    out.write('%s funcs: %r\n' % (tag, [a for a in dir(mod) if 'arachute' in a or 'CameraParachute' in a][:30]))
for fn in ('iterCameraParachuteRawData', 'iterParachuteRawData', 'iterCameraParachuteData', 'iterParachuteData'):
    f = getattr(P, fn, None) if P else None
    if f is None:
        continue
    out.write('== %s\n' % fn)
    n = 0
    for row in f():
        n += 1
        if n <= 12:
            out.write('  %s\n' % repr(row)[:300])
    out.write('  rows %d\n' % n)
p = BigWorld.player()
out.write('player %s dtsBattlegroundPropAppearanceList=%r\n' % (type(p).__name__, getattr(p, 'dtsBattlegroundPropAppearanceList', None)))
out.close()
