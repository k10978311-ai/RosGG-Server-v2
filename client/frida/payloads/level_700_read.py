# READ-ONLY: read map 700's level data file (res LEVEL_PATH 'data_level_700.py') through the engine's file API.
import sys
out = open(OUT, 'w')
FILES = '/storage/emulated/0/Android/data/com.netease.chiji/files/'
names = ['data_level_700.py', 'scene/xiutz/data_level_700.py', 'level/data_level_700.py', 'data/level/data_level_700.py', 'scene/xiutz/data_level_700']
try:
    import C_file
    out.write('C_file attrs %r\n' % [a for a in dir(C_file) if not a.startswith('_')])
    for n in names:
        for fn in ('find_file', 'get_file', 'read_file', 'open_file', 'file_exists'):
            f = getattr(C_file, fn, None)
            if f is None:
                continue
            try:
                r = f(n)
            except TypeError:
                try:
                    r = f(n, '')
                except Exception as e:
                    r = 'ERR %r' % (e,)
            except Exception as e:
                r = 'ERR %r' % (e,)
            if isinstance(r, str) and len(r) > 200 and not r.startswith('ERR'):
                open(FILES + 'level_700_raw.bin', 'wb').write(r)
                out.write('%s(%s) -> %d bytes saved\n' % (fn, n, len(r)))
            else:
                out.write('%s(%s) -> %r\n' % (fn, n, r if not isinstance(r, str) else r[:120]))
except Exception as e:
    out.write('C_file ERR %r\n' % (e,))
mods = [m for m in sys.modules if 'level' in m.lower()]
out.write('level modules %r\n' % mods)
out.close()
