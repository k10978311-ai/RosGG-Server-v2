# READ-ONLY: CharacterData fields PlayerFPSound.setCharacter reads, for 20001 and 10001.
import sys
out = open(OUT, 'w')
P = sys.modules.get('shared.lib.gametoolslib.properties')
for k in (20001, 10002, 81001, 10006):
    d = P.getCharactersData(k)
    out.write('== %s\n' % k)
    for a in sorted(x for x in dir(d) if not x.startswith('_')):
        try:
            v = getattr(d, a)
        except Exception as e:
            v = 'ERR %r' % (e,)
        if callable(v):
            continue
        out.write('  %s = %s\n' % (a, repr(v)[:200]))
out.close()
