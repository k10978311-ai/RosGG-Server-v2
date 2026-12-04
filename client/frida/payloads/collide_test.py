# READ-ONLY: check which raycast API answers near the player (no state change).
import BigWorld, Math
out = open(OUT, 'w')
p = BigWorld.player(); x, y, z = tuple(p.position)
out.write('pos %r space %r\n' % ((x, y, z), p.spaceID))
for dy, label in ((50, 'short'), (2000, 'mid'), (30000, 'long')):
    for d in (0, 500, 3000, 10000):
        try:
            h = BigWorld.collide(p.spaceID, Math.Vector3(x + d, y + dy, z), Math.Vector3(x + d, y - dy, z))
        except Exception as e:
            h = 'ERR %r' % (e,)
        out.write('%s dx=%d -> %r\n' % (label, d, h if h is None or isinstance(h, str) else h[0]))
import maps_utils
for fn in ('getMapMinY', 'getMapSceneName', 'getMapResData'):
    try:
        out.write('%s(700) = %r\n' % (fn, getattr(maps_utils, fn)(700)))
    except Exception as e:
        out.write('%s ERR %r\n' % (fn, e))
out.write('BigWorld attrs: %r\n' % [a for a in dir(BigWorld) if any(k in a.lower() for k in ('collide','height','terrain','ray','ground'))])
out.close()
