# READ-ONLY: which maps use which BORN_POSITION_TABLE, and the full area lists of tables 900-902.
import sys
out = open(OUT, 'w')
import maps_utils
P = sys.modules.get('shared.lib.gametoolslib.properties')
for mid in (3, 9, 20, 22, 700, 701, 702, 703, 704, 705, 710, 711, 720, 721, 722, 723, 730, 800, 801, 900, 901, 902, 1000):
    try:
        md = maps_utils.getMapData(mid) if hasattr(maps_utils, 'getMapData') else None
    except Exception as e:
        md = None
    if md is None:
        try:
            cls = maps_utils.MAP_CLASS_TYPE.get(mid) if hasattr(maps_utils, 'MAP_CLASS_TYPE') else None
        except Exception:
            cls = None
        md = cls
    if md is None:
        continue
    out.write('map %s %s BORN_POSITION_TABLE=%r SELECT=%r NAME=%r SCENE=%r\n' % (
        mid, getattr(md, '__name__', type(md).__name__), getattr(md, 'BORN_POSITION_TABLE', None),
        getattr(md, 'SELECT_BORN_POSITION', None), getattr(md, 'MAP_NAME', None), getattr(md, 'SCENE_NAME', getattr(md, 'SCENE', None))))
for row in P.iterMapBornPositionRawData():
    tid, d = row
    areas = d['value']['AREAS']
    out.write('table %s: %d areas\n' % (tid, len(areas)))
    for a in areas:
        pl = a['POSITION_LIST']
        xs = [p[0] for p in pl]; ys = [p[1] for p in pl]; zs = [p[2] for p in pl]
        out.write('  %s n=%d limit=%s x[%.0f..%.0f] y[%.0f..%.0f] z[%.0f..%.0f] first=%r\n' % (
            a.get('NAME'), len(pl), a.get('PLAYER_LIMIT'), min(xs), max(xs), min(ys), max(ys), min(zs), max(zs), pl[0]))
    out.write('  other keys: %r\n' % [k for k in d['value'] if k != 'AREAS'])
out.write('maps_utils funcs: %r\n' % [a for a in dir(maps_utils) if 'map' in a.lower() or 'Map' in a][:60])
out.close()
