# READ-ONLY: is the battle avatar's characterType a key of properties.getCharactersData?
import sys, BigWorld
out = open(OUT, 'w')
P = sys.modules.get('shared.lib.gametoolslib.properties')
p = BigWorld.player()
for a in ('characterType', 'charType', 'baseCharacterType', 'dtsAppearanceGender', 'gender', 'identityType'):
    out.write('player.%s = %r\n' % (a, getattr(p, a, '<none>')))
ct = getattr(p, 'characterType', None)
for k in (ct, 20001, 20002, 1, 2, 10001, 10002, 0):
    try:
        d = P.getCharactersData(k)
    except Exception as e:
        d = 'ERR %r' % (e,)
    out.write('getCharactersData(%r) -> %s\n' % (k, (repr(d)[:160] if not hasattr(d, '__dict__') else type(d).__name__ + ' newHurtVO=%r' % (getattr(d, 'newHurtVO', None),))))
keys = []
try:
    for row in P.iterCharactersRawData():
        keys.append(row[0])
except Exception as e:
    out.write('iter ERR %r\n' % (e,))
out.write('characters keys (%d): %r\n' % (len(keys), keys[:80]))
snd = None
try:
    go = p.model if hasattr(p, 'model') else None
except Exception:
    go = None
out.write('done\n')
out.close()
