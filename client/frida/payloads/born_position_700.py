# READ-ONLY: map born-position / birth-info tables (BORN_POSITION_TABLE 700) from gametoolslib.properties.
import sys
out = open(OUT, 'w')
P = sys.modules.get('shared.lib.gametoolslib.properties')
for fn in ('iterMapBornPositionRawData', 'iterMapBirthInfoRawData'):
    f = getattr(P, fn, None)
    out.write('== %s\n' % fn)
    try:
        n = 0
        for row in f():
            n += 1
            if n <= 60:
                out.write('%s\n' % (repr(row)[:500],))
        out.write('rows %d\n' % n)
    except Exception as e:
        out.write('ERR %r\n' % (e,))
for fn, arg in (('getMapBornPositionData', 700), ('getMapBirthInfoData', 700)):
    try:
        out.write('== %s(%r) = %s\n' % (fn, arg, repr(getattr(P, fn)(arg))[:3000]))
    except Exception as e:
        out.write('== %s(%r) ERR %r\n' % (fn, arg, e))
try:
    import maps_utils
    out.write('== maps_utils.getMapBirthPosition(700) = %s\n' % repr(maps_utils.getMapBirthPosition(700))[:2000])
except Exception as e:
    out.write('== getMapBirthPosition ERR %r\n' % (e,))
out.close()
