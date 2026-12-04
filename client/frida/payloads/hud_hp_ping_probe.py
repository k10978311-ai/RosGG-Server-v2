# READ-ONLY: HUD state for health and ping (Globals.currentHeartbeatPing, UIPanelMain hp widgets, player hp).
import BigWorld, Globals
out = open(OUT, 'w')
p = BigWorld.player()
out.write('player %s hp=%r maxHp=%r\n' % (type(p).__name__, getattr(p, 'hp', None), getattr(p, 'maxHp', None)))
out.write('currentHeartbeatPing=%r\n' % (getattr(Globals, 'currentHeartbeatPing', '<none>'),))
um = getattr(Globals, 'uiMgr', None)
for name in ('UIPanelMain', 'UIBattlegroundsInGame'):
    ui = None
    for getter in ('getUI', 'get_ui', 'getUIByName'):
        f = getattr(um, getter, None)
        if f:
            try:
                ui = f(name)
            except Exception:
                ui = None
            if ui is not None:
                break
    out.write('%s: %r\n' % (name, type(ui).__name__ if ui is not None else None))
    if ui is not None:
        for a in sorted(dir(ui)):
            if any(k in a.lower() for k in ('hp', 'ping', 'health', 'blood')) and not a.startswith('__'):
                try:
                    v = getattr(ui, a)
                    if callable(v):
                        continue
                    if hasattr(v, 'getPercent'):
                        v = 'percent=%r' % (v.getPercent(),)
                    out.write('   %s = %s\n' % (a, repr(v)[:120]))
                except Exception as e:
                    out.write('   %s ERR %r\n' % (a, e))
out.close()
