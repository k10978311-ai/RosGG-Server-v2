# READ-ONLY: what UIMeetPage.onGetCurUserData receives. Calls meethttp.httpMeetMyInfo (the same
# HTTP POST My Page sends) with a logging callback, and logs meetconfigs plus the HTTP helper's
# _HTTPConnection state when the reply comes back. Changes no game state.
import sys, time, traceback

out = open(OUT, 'w')


def log(*a):
    f = open(OUT, 'a')
    f.write(' '.join(str(x) for x in a) + '\n')
    f.close()


out.write('probe start %s\n' % time.time())
out.close()
try:
    import BigWorld, meethttp, meetconfigs
    log('MEET_URL', repr(getattr(meetconfigs, 'MEET_URL', None)), 'MEET_MY_INFO', repr(getattr(meetconfigs, 'MEET_MY_INFO', None)))
    p = BigWorld.player()
    log('player', p, 'gid', getattr(p, 'gid', None), 'msToken', repr(getattr(p, 'msToken', None))[:40],
        'msTicket', repr(getattr(p, 'msTicket', None))[:40])
    from helpers import SimpleHttpClient as S
    orig_close = S._HTTPConnection.handle_close

    def handle_close(self):
        try:
            data = ''.join(self.received_data)
            log('handle_close state', self.state, 'FINISH', S.STATE_FINISH, 'len', len(data), 'data', repr(data[:600]))
        except Exception:
            log('handle_close log failed', traceback.format_exc())
        S._HTTPConnection.handle_close = orig_close     # restore after the first reply
        return orig_close(self)
    S._HTTPConnection.handle_close = handle_close
    orig_to = S._HTTPConnection.timeout

    def timeout(self, now=None):
        log('TIMEOUT fired', time.time(), 'timeoutTime', getattr(self, 'timeoutTime', None), 'state', getattr(self, 'state', None))
        S._HTTPConnection.timeout = orig_to
        return orig_to(self, now) if now is not None else orig_to(self)
    S._HTTPConnection.timeout = timeout

    def cb(reply):
        log('CALLBACK at', time.time(), 'type', type(reply), 'reply', repr(reply)[:800])
    meethttp.httpMeetMyInfo(p.gid, cb)
    log('request sent at', time.time())
except Exception:
    log('ERROR', traceback.format_exc())
