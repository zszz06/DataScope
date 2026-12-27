"""Run on a desktop session. Uses a disposable database, no network, no visible window."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from datascope.app import QApplication, QTimer, Window
from datascope.service import Service

SCRIPT = """
(async () => {
    await demo()
    const total=s.db.length
    if (total<100) throw Error("no sample")
    go(2)
    choose(s.db[0].id,true)
    analyzeRows()
    if(scoped().length!==1)throw Error("scope")
    focusIds=null
    go(6)
    saveChart()
    go(7)
    buildReport()
    await sync()
    if(!s.charts.length || !s.reports.length)throw Error("persistence")
    let id=s.db[0].id
    await mutate('star',[id],1)
    await detail(id)
    closePop()
    await mutate('bin',[id],1)
    await mutate('bin',[id],0)
    await preference('theme','深色')
    const views=JSON.parse(checkViews())
    for(let i=0;i<10;i++){
        go(i)
        for(let t=0;t<Math.max(1,$$('.tabs button').length);t++){
            setTab(t)
            for(const el of document.querySelectorAll('[onclick],[oninput],[onchange]')){
                for(const key of ['onclick','oninput','onchange']) {
                    if(el.hasAttribute(key)&&!el[key]) throw Error('invalid handler '+el.outerHTML.slice(0,150))
                }
            }
        }
    }
    window.checked=views.length===10?'passed':'missing views'
})().catch(e=>window.checked=e.message+' '+e.stack)
"""


def main():
    app = QApplication([])
    with TemporaryDirectory() as temp:
        base = Path(temp) / "测试 数据"
        w = Window(Service(base))

        def finish(value):
            print(value, w.errors)
            app.exit(0 if value == "passed" and not w.errors else 1)

        def check(value):
            if value:
                finish(value)
            else:
                QTimer.singleShot(250, poll)

        def poll():
            w.page().runJavaScript("window.checked", check)

        def start(ok):
            if ok:
                w.page().runJavaScript(SCRIPT)
                poll()
            else:
                QTimer.singleShot(300, ready)

        def ready():
            w.page().runJavaScript("window.smokeReady===true", start)

        QTimer.singleShot(1000, ready)
        QTimer.singleShot(35000, lambda: finish("timeout"))
        status = app.exec()
        w.bridge.executor.shutdown()
        if not status:
            state = Service(base).store.snapshot()
            assert state["db"][0]["star"] and state["reports"] and state["charts"]
        return status


if __name__ == "__main__":
    sys.exit(main())
