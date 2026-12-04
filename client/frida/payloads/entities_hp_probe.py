# READ-ONLY: which entities the client holds (bots?), and the player's hp/maxHp/ping-related values.
import BigWorld
out = open(OUT, 'w')
ents = BigWorld.entities
rows = []
for eid in sorted(ents.keys()):
    e = ents.get(eid)
    rows.append((eid, type(e).__name__, tuple(int(v) for v in getattr(e, 'position', (0, 0, 0))), getattr(e, 'inWorld', None)))
out.write('entities %d\n' % len(rows))
for r in rows[:80]:
    out.write('  %r\n' % (r,))
p = BigWorld.player()
for a in ('hp', 'maxHp', 'battleState', 'fallPhase', 'flightStage', 'hasLanded', 'planeID', 'characterType', 'id'):
    out.write('player.%s = %r\n' % (a, getattr(p, a, '<none>')))
for a in ('getPing', 'ping', 'latency', 'serverPing'):
    v = getattr(BigWorld, a, None)
    try:
        out.write('BigWorld.%s = %r\n' % (a, v() if callable(v) else v))
    except Exception as e:
        out.write('BigWorld.%s ERR %r\n' % (a, e))
out.close()
