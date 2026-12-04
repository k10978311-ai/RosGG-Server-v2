# READ-ONLY: every plain attribute of map 700's resource record and battle-ground param record.
import maps_utils
out = open(OUT, 'w')
for tag, obj in (('res', maps_utils.getMapResData(700)), ('param', maps_utils.getBattleGroundParamData(700))):
    for a in sorted(dir(obj)):
        if a.startswith('_'):
            continue
        try:
            v = getattr(obj, a)
        except Exception as e:
            continue
        if callable(v):
            continue
        out.write('%s.%s = %s\n' % (tag, a, repr(v)[:260]))
out.close()
