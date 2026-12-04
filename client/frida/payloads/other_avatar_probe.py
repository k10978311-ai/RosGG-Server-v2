# READ-ONLY: other BattleGroundAvatars (ghost / bots): existence, position, identity, model and visibility state.
import BigWorld
out = open(OUT, 'w')
p = BigWorld.player()
out.write('player id=%r pos=%r\n' % (p.id, tuple(int(v) for v in p.position)))
for eid in sorted(BigWorld.entities.keys()):
    e = BigWorld.entities.get(eid)
    if e is None or e is p:
        continue
    tn = type(e).__name__
    out.write('ENT %s %s pos=%r inWorld=%r\n' % (eid, tn, tuple(int(v) for v in getattr(e, 'position', (0, 0, 0))), getattr(e, 'inWorld', None)))
    if 'Avatar' in tn or 'Robot' in tn:
        for a in ('characterType', 'gender', 'nickname', 'hp', 'maxHp', 'isVisible', 'campType', 'battleGroundTeamID',
                  'mapID', 'planeID', 'fallPhase', 'flightStage', 'battleState', 'model', 'gameObject', 'appearance'):
            try:
                v = getattr(e, a, '<none>')
            except Exception as ex:
                v = 'ERR %r' % (ex,)
            out.write('   %s = %s\n' % (a, repr(v)[:140]))
        go = getattr(e, 'gameObject', None)
        if go is not None:
            for a in ('active', 'activeSelf', 'activeInHierarchy', 'name'):
                out.write('   go.%s = %r\n' % (a, getattr(go, a, '<none>')))
out.close()
