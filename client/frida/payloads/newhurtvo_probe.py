# READ-ONLY: newHurtVO.Light/Heavy/Hp per character id (PlayerFPSound.setCharacter line 87-91 reads them).
import sys
out = open(OUT, 'w')
P = sys.modules.get('shared.lib.gametoolslib.properties')
ids = [10001, 10002, 10003, 10004, 10006, 15001, 19999, 20001, 20002, 30001, 70000]
try:
    ids += [r[0] for r in P.iterCharactersRawData()]
except Exception:
    pass
seen = set()
for k in ids:
    if k in seen:
        continue
    seen.add(k)
    d = P.getCharactersData(k)
    if d is None:
        out.write('%s None\n' % k); continue
    v = getattr(d, 'newHurtVO', None)
    out.write('%s name=%r Light=%r Heavy=%r Hp=%r hurtVO=%r\n' % (k, getattr(d, 'name', getattr(d, 'NAME', '')),
              getattr(v, 'Light', '<na>'), getattr(v, 'Heavy', '<na>'), getattr(v, 'Hp', '<na>'), getattr(d, 'hurtVO', '')))
import BigWorld
p = BigWorld.player()
out.write('player characterType=%r model charType? %r\n' % (getattr(p, 'characterType', None), getattr(p, 'dtsCharacterType', None)))
out.close()
