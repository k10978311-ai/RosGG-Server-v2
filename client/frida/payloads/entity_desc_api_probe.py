# READ-ONLY: does the client expose entity type descriptions (property lists with flags) to Python?
import BigWorld, sys
out = open(OUT, 'w')
names = [a for a in dir(BigWorld) if any(k in a.lower() for k in ('desc', 'def', 'entitytype', 'propert', 'typeinfo', 'getentity'))]
out.write('BigWorld: %r\n' % names)
for mod in ('ResMgr', 'EntityDef', 'entitydef', 'EntityDescription'):
    m = sys.modules.get(mod)
    if m is not None:
        out.write('%s: %r\n' % (mod, [a for a in dir(m) if not a.startswith('_')][:60]))
try:
    import ResMgr
    for path in ('entities/defs/BattleGroundAvatar.def', 'entities/defs/Avatar.def', 'entities/entities.xml'):
        s = ResMgr.openSection(path)
        out.write('ResMgr %s -> %r\n' % (path, None if s is None else [k for k in s.keys()][:40]))
except Exception as e:
    out.write('ResMgr ERR %r\n' % (e,))
out.close()
