# READ-ONLY: terrain height grid of the current space (downward raycasts) to locate landmasses
# such as the preparation island. No game state is changed.
import BigWorld, Math
out = open(OUT, 'w')
p = BigWorld.player()
sid = p.spaceID
out.write('space %r\n' % sid)
STEP = 1000
R = 26000
for z in range(R, -R - 1, -STEP):
    row = []
    for x in range(-R, R + 1, STEP):
        try:
            hit = BigWorld.collide(sid, Math.Vector3(x, 30000, z), Math.Vector3(x, -5000, z))
        except Exception as e:
            hit = None
        if hit is None:
            row.append('N')
        else:
            row.append('%d' % int(hit[0][1]))
    out.write('%d:%s\n' % (z, ','.join(row)))
out.close()
