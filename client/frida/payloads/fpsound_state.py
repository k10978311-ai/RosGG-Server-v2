# READ-ONLY: live PlayerFPSound instances (which attributes setCharacter managed to set) and the
# code objects of setCharacter / onJumpEndSound / onJumpEnd (names, consts, line table, raw code).
import gc, sys
out = open(OUT, 'w')
for o in gc.get_objects():
    try:
        tn = type(o).__name__
    except Exception:
        continue
    if tn in ('PlayerFPSound', 'PlayerTPSound', 'PlayerCommonSound'):
        try:
            keys = sorted(o.__dict__.keys())
        except Exception as e:
            keys = 'ERR %r' % (e,)
        out.write('INSTANCE %s id=%x keys=%r\n' % (tn, id(o), keys))
        for a in ('hurtLight', '_flyClip', '_jump_down_land', 'characterType', 'entity'):
            out.write('   has %s: %r\n' % (a, a in (o.__dict__ if hasattr(o, '__dict__') else {})))
def dumpcode(tag, fn):
    c = getattr(fn, 'func_code', None) or getattr(getattr(fn, 'im_func', None), 'func_code', None)
    if c is None:
        out.write('%s: no code\n' % tag); return
    out.write('CODE %s first=%d argc=%d\n' % (tag, c.co_firstlineno, c.co_argcount))
    out.write('  names=%r\n' % (c.co_names,))
    out.write('  varnames=%r\n' % (c.co_varnames,))
    out.write('  consts=%r\n' % ([repr(x)[:80] for x in c.co_consts],))
    out.write('  lnotab=%s\n' % c.co_lnotab.encode('hex'))
    out.write('  code=%s\n' % c.co_code.encode('hex'))
for modname, cls, meths in (('PlayerFPSound', 'PlayerFPSound', ('Awake', 'setCharacter', 'onJumpEndSound')),
                            ('PlayerCommonSound', 'PlayerCommonSound', ('Awake', 'setCharacter')),
                            ('PlayerFPAppear', 'PlayerFPAppear', ('onJumpEnd',))):
    m = None
    for k, v in sys.modules.items():
        if v is not None and k.split('.')[-1] == modname:
            m = v; break
    if m is None:
        out.write('module %s not loaded\n' % modname); continue
    C = getattr(m, cls, None)
    for meth in meths:
        f = C.__dict__.get(meth) if C is not None else None
        dumpcode('%s.%s' % (cls, meth), f)
out.close()
