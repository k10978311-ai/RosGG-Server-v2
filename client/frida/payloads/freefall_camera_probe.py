# READ-ONLY: camera / observer state during free fall (why the camera stays far from the player).
import BigWorld, gc
out = open(OUT, 'w')
p = BigWorld.player()
out.write('player pos=%r planeID=%r fallPhase=%r battleState=%r flightStage=%r\n' % (
    tuple(int(v) for v in p.position), getattr(p, 'planeID', None), getattr(p, 'fallPhase', None),
    getattr(p, 'battleState', None), getattr(p, 'flightStage', None)))
for a in ('isObserver', 'lastPlaneID', 'observeTarget', 'observeEntity', 'inObserverMode'):
    v = getattr(p, a, '<none>')
    try:
        v = v() if callable(v) else v
    except Exception as e:
        v = 'ERR %r' % (e,)
    out.write('player.%s = %r\n' % (a, v))
for o in gc.get_objects():
    try:
        tn = type(o).__name__
    except Exception:
        continue
    if tn in ('PlayerAvatarController', 'CameraController', 'PlayerCameraController', 'CameraMgr', 'ThirdPersonCamera'):
        d = getattr(o, '__dict__', {})
        keys = [k for k in d if any(s in k.lower() for s in ('observ', 'camera', 'dist', 'mode', 'target', 'plane', 'fall', 'state'))]
        out.write('%s: %s\n' % (tn, ', '.join('%s=%s' % (k, repr(d[k])[:60]) for k in sorted(keys))[:1500]))
out.close()
