# READ-ONLY: where the original puts players before the plane (preparation island) on map 700.
# Dumps mapData / battle-ground params whose names mention born, prepare, ready, island, spawn or wait,
# plus the player's and space's current position and gameStatus.
import BigWorld
out = open(OUT, 'w')
KEYS = ('BORN', 'PREPARE', 'READY', 'ISLAND', 'SPAWN', 'WAIT', 'START_POS', 'INIT_POS', 'AREA', 'BIRTH', 'POS')
def dump(tag, obj):
    if obj is None:
        out.write('%s: None\n' % tag); return
    for a in sorted(dir(obj)):
        if a.startswith('_'):
            continue
        if any(k in a.upper() for k in KEYS):
            try:
                v = getattr(obj, a)
            except Exception as e:
                v = 'ERR %r' % (e,)
            if callable(v):
                continue
            out.write('%s.%s = %s\n' % (tag, a, repr(v)[:400]))
p = BigWorld.player()
out.write('player %r pos=%r\n' % (type(p).__name__, getattr(p, 'position', None)))
md = getattr(p, 'mapData', None)
out.write('mapData type %r\n' % (type(md).__name__,))
dump('mapData', md)
sp = BigWorld.entities.get(20001)
out.write('space %r gameStatus=%r\n' % (type(sp).__name__, getattr(sp, 'gameStatus', None)))
dump('spaceMapData', getattr(sp, 'mapData', None))
try:
    import maps_utils
    prm = maps_utils.getBattleGroundParamData(700)
    out.write('param type %r\n' % (type(prm).__name__,))
    if isinstance(prm, dict):
        for k in sorted(prm):
            if any(x in str(k).upper() for x in KEYS):
                out.write('param[%r] = %s\n' % (k, repr(prm[k])[:400]))
    else:
        dump('param', prm)
except Exception as e:
    out.write('param ERR %r\n' % (e,))
out.close()
