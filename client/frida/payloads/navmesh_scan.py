# READ-ONLY: walkable height (scene navmesh, client_utils.getHeight) on a grid, to locate the prep island.
import client_utils, Math
out = open(OUT, 'w')
def h(x, z):
    for y in (3000.0, 1000.0, 0.0):
        try:
            r = client_utils.getHeight(Math.Vector3(x, y, z))
        except Exception as e:
            return 'E'
        if r is not None:
            try:
                return int(r.y if hasattr(r, 'y') else r[1])
            except Exception:
                return repr(r)[:20]
    return None
out.write('probe origin %r  island-est %r\n' % (h(0, 0), h(11110, -2458)))
STEP = 1500
for x in range(16500, -31501, -STEP):          # north (+x) at the top
    row = []
    for z in range(19500, -29001, -STEP):      # west (+z) on the left, east (-z) on the right
        v = h(x, z)
        row.append('.' if v is None else ('E' if v == 'E' else str(v)))
    out.write('%6d:%s\n' % (x, ','.join(row)))
out.close()
