# READ-ONLY: find any loaded table that holds born / prepare-island positions (BORN_POSITION_TABLE 700).
import sys
out = open(OUT, 'w')
mods = sorted(k for k in sys.modules.keys() if sys.modules.get(k) is not None)
out.write('modules %d\n' % len(mods))
hit = [m for m in mods if any(s in m.lower() for s in ('born', 'prepare', 'spawn', 'birth', 'island'))]
out.write('name hits: %r\n' % hit[:80])
data_pk = [m for m in mods if m.split('.')[0] in ('data', 'tables', 'datas', 'shared_data', 'config')]
out.write('data pkgs (%d): %r\n' % (len(data_pk), data_pk[:200]))
for m in mods:
    mod = sys.modules[m]
    try:
        names = [a for a in dir(mod) if any(s in a.upper() for s in ('BORN', 'PREPARE_ISLAND', 'PREPARE_POS', 'BIRTH'))]
    except Exception:
        continue
    if names:
        out.write('%s: %r\n' % (m, names[:20]))
        for a in names[:6]:
            try:
                v = getattr(mod, a)
                if not callable(v):
                    r = repr(v)
                    out.write('   %s = %s\n' % (a, r[:600]))
            except Exception as e:
                out.write('   %s ERR %r\n' % (a, e))
out.close()
