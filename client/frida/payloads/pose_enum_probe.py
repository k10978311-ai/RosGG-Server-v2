# READ-ONLY: const.PlayerPose values.
import sys
out = open(OUT, 'w')
c = sys.modules.get('const') or sys.modules.get('common.const')
pp = getattr(c, 'PlayerPose', None)
out.write('PlayerPose %r\n' % (sorted((k, getattr(pp, k)) for k in dir(pp) if k.isupper()),))
import BigWorld
p = BigWorld.player()
out.write('player pose=%r\n' % (getattr(p, 'pose', None),))
out.close()
