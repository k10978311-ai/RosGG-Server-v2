# READ-ONLY: list the raycast / height query APIs the client itself uses (physicsAdapter, scene, world).
import sys
out = open(OUT, 'w')
import Globals
pa = getattr(Globals, 'physicsAdapter', None)
out.write('physicsAdapter %r\n' % (type(pa).__name__,))
out.write('  %r\n' % [a for a in dir(pa) if not a.startswith('__')])
for modname in ('world', 'collision', 'physics', 'C_physics', 'scene'):
    m = sys.modules.get(modname)
    if m is not None:
        out.write('%s: %r\n' % (modname, [a for a in dir(m) if any(k in a.lower() for k in ('ray', 'height', 'hit', 'collide', 'terrain', 'ground', 'sweep'))]))
for k, m in list(sys.modules.items()):
    if m is None:
        continue
    try:
        names = [a for a in dir(m) if a.lower() in ('raycast', 'ray_cast', 'getheight', 'get_height', 'getterrainheight', 'hit_by_ray', 'raycastwithscene', 'getgroundheight')]
    except Exception:
        continue
    if names:
        out.write('mod %s: %r\n' % (k, names))
out.close()
