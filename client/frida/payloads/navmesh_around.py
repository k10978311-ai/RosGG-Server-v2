# READ-ONLY: walkable height (scene navmesh) on a grid around the player: where is land near the spawn?
import client_utils, Math, BigWorld
out = open(OUT, 'w')
p = BigWorld.player(); px, py, pz = tuple(p.position)
out.write('player (%.0f, %.0f, %.0f)\n' % (px, py, pz))
def h(x, z):
    for y in (4000.0, 1500.0, 500.0, 0.0):
        try:
            r = client_utils.getHeight(Math.Vector3(x, y, z))
        except Exception:
            return None
        if r is not None:
            try:
                return float(r.y if hasattr(r, 'y') else r[1])
            except Exception:
                return None
    return None
STEP = 250; R = 4000
hits = []
for dx in range(R, -R - 1, -STEP):
    row = []
    for dz in range(R, -R - 1, -STEP):
        v = h(px + dx, pz + dz)
        row.append('.' if v is None else '#')
        if v is not None:
            hits.append((px + dx, v, pz + dz))
    out.write('%6d %s\n' % (dx, ''.join(row)))
out.write('hits %d\n' % len(hits))
if hits:
    xs = [a[0] for a in hits]; zs = [a[2] for a in hits]; ys = [a[1] for a in hits]
    cx = sum(xs) / len(xs); cz = sum(zs) / len(zs)
    best = min(hits, key=lambda a: (a[0] - cx) ** 2 + (a[2] - cz) ** 2)
    out.write('x[%.0f..%.0f] z[%.0f..%.0f] y[%.0f..%.0f] centroid (%.0f, %.0f) nearest-hit %r\n' % (
        min(xs), max(xs), min(zs), max(zs), min(ys), max(ys), cx, cz, tuple(int(v) for v in best)))
out.close()
