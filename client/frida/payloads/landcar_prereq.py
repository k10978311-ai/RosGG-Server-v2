# READ-ONLY (lane 5, 2026-12-02): why a LandCar has no `prerequisiteReady`.
# Phone run: "Entity::prerequisites ... AttributeError: 'LandCar' object has no attribute 'prerequisiteReady'"
# every frame after the gateway created LandCar 26000 (characterType 115501, tpsVehicleID 1).
# Answers, without calling any entity or game method:
#   1. the LandCar class MRO and which class defines __init__ / prerequisites / enterWorld / onEnterWorld
#   2. every code object in that MRO (and ClientEntity) whose names mention prerequisiteReady
#      (the one that assigns it is the step the LandCar never reached)
#   3. if a LandCar is live: its instance __dict__ keys and the create values it holds
#      (characterType, tpsVehicleID, mapID, vehicleData presence)
# Run while a LandCar exists (WORLD_VEHICLES=on run) for part 3; parts 1-2 work at any time in battle.
import sys, types
f = open(OUT, 'w')
def w(s): f.write(s + '\n')

def find_cls(name):
    for k, m in sys.modules.items():
        if m is None: continue
        c = getattr(m, name, None)
        if isinstance(c, (type, types.ClassType)) and c.__name__ == name:
            return c
    return None

def code_of(v):
    if isinstance(v, property): v = v.fget
    if isinstance(v, (staticmethod, classmethod)): v = v.__func__
    v = getattr(v, '__func__', v)
    while isinstance(v, types.FunctionType) and v.func_closure:
        inner = [c.cell_contents for c in v.func_closure
                 if isinstance(getattr(c, 'cell_contents', None), types.FunctionType)]
        if not inner: break
        v = inner[0]
    return getattr(v, 'func_code', None)

def walk(co, path, depth=0):
    if co is None or depth > 6: return
    if 'prerequisiteReady' in co.co_names:
        w('HIT %s (line %d) names=%s' % (path, co.co_firstlineno, list(co.co_names)[:60]))
    for c in co.co_consts:
        if isinstance(c, types.CodeType): walk(c, path + '.' + c.co_name, depth + 1)

try:
    LC = find_cls('LandCar')
    w('LandCar class=%r module=%r' % (LC, getattr(LC, '__module__', None)))
    mro = list(getattr(LC, '__mro__', ()) or ())
    CE = find_cls('ClientEntity')
    if CE is not None and CE not in mro: mro.append(CE)
    w('MRO=%s' % [c.__module__ + '.' + c.__name__ for c in mro])
    for meth in ('__init__', 'prerequisites', 'enterWorld', 'onEnterWorld', 'getPreloadModel', 'vehicleData'):
        owner = next((c for c in mro if meth in c.__dict__), None)
        w('%s defined in %s' % (meth, owner.__module__ + '.' + owner.__name__ if owner else None))
    for c in mro:
        for k, v in list(c.__dict__.items()):
            walk(code_of(v), '%s.%s' % (c.__name__, k))
    import BigWorld
    ents = getattr(BigWorld, 'entities', {}) or {}
    for e in list(ents.values()):
        if type(e).__name__ != 'LandCar': continue
        d = getattr(e, '__dict__', {})
        w('live LandCar id=%r keys=%s' % (getattr(e, 'id', '?'), sorted(d.keys())))
        for a in ('characterType', 'tpsVehicleID', 'mapID', 'hp', 'bActive', 'prerequisiteReady'):
            try: w('  %s=%r' % (a, getattr(e, a)))
            except Exception as ex: w('  %s ERR %r' % (a, ex))
        w('  vehicleData in __dict__=%r' % ('vehicleData' in d))
except Exception:
    import traceback
    w(traceback.format_exc())
f.close()
