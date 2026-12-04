# READ-ONLY: visible widgets under the open supply page's right side, with texture files.
import traceback

out = open(OUT, 'w')


def w(*a):
    out.write(' '.join(str(x) for x in a) + '\n')


def tex(node):
    for fn in ('getRenderFile', 'getTextureFile'):
        f = getattr(node, fn, None)
        if f:
            try:
                r = f()
                return getattr(r, 'file', r)
            except Exception as e:
                return 'ERR %s' % e
    return ''


def walk(node, path, depth):
    try:
        name = node.getName()
    except Exception:
        name = '?'
    p = path + '/' + name
    try:
        vis = node.isVisible()
    except Exception:
        vis = '?'
    if not vis:
        return
    t = tex(node)
    w('  ' * depth + p.split('/')[-1], 'vis', vis, 'tex', repr(t)[:120], 'type', type(node).__name__)
    try:
        for c in node.getChildren():
            walk(c, p, depth + 1)
    except Exception:
        pass


try:
    import Globals
    for name in ('UIMonthlySupplyPackage', 'UIAdvanceSupplyPackage', 'UISupplyPackage'):
        ui = getattr(Globals.uiMgr, name, None)
        if ui is None:
            continue
        w('UI', name, 'selected', getattr(ui, 'currentSelectedSupplementID', None))
        for path in ('dlg/box_select_panel/box_adv', 'dlg/box_select_panel/box_right_new', 'dlg/box_select_panel/Right'):
            try:
                node = ui.get_widget_by_path(path)
            except Exception as e:
                w(path, 'ERR', e)
                continue
            w('==', path)
            if node is not None:
                walk(node, '', 0)
except Exception:
    w('ERROR', traceback.format_exc())
out.close()
