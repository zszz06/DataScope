"""Run on a desktop session. Uses a disposable database, no network, no visible window."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from datascope.app import QApplication, QTimer, Window
from datascope.service import Service
from datascope.video_reader import ADVANCE, READ

SCRIPT = """
(async () => {
    const fixture=document.createElement('bili-comments')
    document.body.append(fixture)
    const feed=fixture.attachShadow({mode:'open'})
    feed.innerHTML='<div id="contents"><bili-comment-thread-renderer>一级</bili-comment-thread-renderer></div>'
    const root=feed.querySelector('bili-comment-thread-renderer')
    root.data={rpid_str:'999999999999999999',type:1,oid:88,content:{message:'一级'},member:{mid:1}}
    root.attachShadow({mode:'open'}).innerHTML='<bili-comment-replies-renderer></bili-comment-replies-renderer>'
    const replies=root.shadowRoot.firstElementChild.attachShadow({mode:'open'})
    replies.innerHTML='<bili-comment-reply-renderer>回复</bili-comment-reply-renderer>'
    replies.firstElementChild.data={rpid_str:'22',root_str:root.data.rpid_str,type:1,oid:88,content:{message:'回复'}}
    const readPage=()=>__READ__
    const out=JSON.parse(readPage())
    if(out.length!==1 || out[0].rpid_str!==root.data.rpid_str || out[0].member || out[0].replies.length!==1)
        throw Error('Video page extraction')
    const expand=document.createElement('button')
    expand.innerText='展开更多评论'
    let clicks=0
    expand.onclick=()=>clicks++
    feed.append(expand)
    const advance=__ADVANCE__
    advance(1)
    if(clicks!==1) throw Error('Missing continuation button')
    feed.insertBefore(Object.assign(document.createElement('div'),{id:'limit-mask',innerText:'登录'}),feed.firstChild)
    if(readPage()!=='login') throw Error('Login limit')
    advance(1)
    if(clicks!==1) throw Error('Clicked under login mask')
    fixture.remove()
    go(1)
    newTask(0)
    const dialog = $('pop'), mode = $('mode'), name = $('tname')
    const position = () => JSON.stringify([dialog.getBoundingClientRect(),mode.getBoundingClientRect()])
    const initial = position()
    name.value = '新建测试'
    $('biliUrl').value = 'BV123'
    mode.focus()
    function switchSource(value) {
        mode.value = value
        mode.dispatchEvent(new Event('change'))
        if (!dialog.open || mode !== $('mode') || document.activeElement !== mode
            || name !== $('tname') || name.value !== '新建测试' || initial !== position())
            throw Error('Task dialog moved, lost focus or replaced fields')
        if (!!$('sourceUrl').offsetWidth !== (value === 2)
            || !!$('biliUrl').offsetWidth !== (value === 0))
            throw Error('Incorrect source fields')
    }
    switchSource(2)
    $('sourceUrl').value = 'https://example.org/'
    $('webSelector').value = '.web'
    $('freq').value = 60
    $('consent').checked = true
    const web = taskParams(true)
    if (web.freq !== 60 || web.selector !== '.web' || web.url !== 'https://example.org/')
        throw Error('Web parameters')
    switchSource(1)
    if (taskParams(false).url || taskParams(false).freq || taskParams(false).selector === '.web')
        throw Error('Web settings leaked into file import')
    switchSource(0)
    if (taskParams(false).url !== 'BV123') throw Error('Bilibili source lost')
    switchSource(2)
    if ($('consent').checked) throw Error('Consent carried over')
    closePop()
    importDialog()
    if ($('tname').value || $('mode').value !== '1') throw Error('Old draft retained')
    closePop()
    newTask()
    if ($('mode').value !== '2') throw Error('Web link should be the default')
    for (const value of ['BV1AbcDef123','https://www.bilibili.com/video/BV1AbcDef123/?p=2','https://m.bilibili.com/video/BV1AbcDef123']) {
        $('sourceUrl').value = value
        $('sourceUrl').dispatchEvent(new Event('input'))
        if ($('videoSession').hidden || !document.querySelector('#videoSession .remember-bili').checked) throw Error('Remember login control')
        if (!isBiliSource() || $('consent').checked || $('webSelector').offsetWidth || !$('rootPct').offsetWidth || sourceIdentity(value)!=='video:BV1AbcDef123') throw Error('Video input')
        $('consent').checked=true
        const sample=taskParams(true).sampling
        if (!sample.fill || sample.rootPct!==50 || sample.mode!=='random' || !sample.expand || !sample.widen) throw Error('Video settings')
    }
    $('sourceUrl').value = 'https://www.bilibili.com/opus/123456'
    $('sourceUrl').dispatchEvent(new Event('input'))
    if ($('webSelector').offsetWidth || !$('freq').offsetWidth || $('freq').value!=='0') throw Error('Scheduled capture controls')
    $('freq').value=30
    $('consent').checked=true
    if (taskParams(true).freq!==30) throw Error('Bili interval')
    $('sampleSize').value='1001'
    $('rootPct').value='70'
    ratioChanged()
    if (samplingParams().limit!==1001 || !$('ratioText').innerText.includes('701')) throw Error('Lost quantity')
    if (!$('videoSession').hidden) throw Error('Video login shown on dynamic')
    const oldSample={limit:100, rootPct:70,fill:false,availableRoots:3,availableReplies:62,targetRoots:70,targetReplies:30,selectedRoots:3,selectedReplies:1}
    if (fillCapacity(oldSample)!==65 || !quotaSummary(oldSample).includes('65')) throw Error('Capacity')
    $('sampleSize').value='10'
    $('rootPct').value='30'
    ratioChanged()
    if ($('replyPct').value!=='70' || !samplingParams().widen || samplingParams().rootPct!==30)
        throw Error('Ratio controls')
    $('replyPct').value='0'
    ratioChanged(true)
    if ($('rootPct').value!=='100' || samplingParams().expand) throw Error('Root only')
    closePop()
    await demo()
    const total=s.db.length
    if (total<100) throw Error("no sample")
    go(4,3)
    if (!document.querySelector('.term.noun')||!document.querySelector('.term.opinion')) throw Error('Cloud categories')
    const cloudSample=[{cloudTerms:{稳定:'opinion',比赛:'noun'}},{cloudTerms:{不稳定:'opinion',比赛:'noun'}}]
    if (keywords(cloudSample)[0].count!==2 || keywords(cloudSample,'opinion').length!==2) throw Error('Cloud counts')
    document.querySelectorAll('.word-panels .seg button')[2].click()
    if (document.querySelector('.term.noun')) throw Error('Cloud filter failed')
    const chosen=keywords(scoped(),'opinion')[0]
    editCloudIgnore()
    $('cloudIgnore').value=chosen.word
    await saveCloudIgnore()
    if (keywords(scoped(),'opinion').some(t=>t.word===chosen.word)) throw Error('Cloud ignore failed')
    go(4,1)
    $('topicIgnore').click()
    if ($('cloudIgnore').value!==chosen.word) throw Error('Topic and cloud ignores diverged')
    $('cloudIgnore').value=''
    await saveCloudIgnore()
    go(4,3)
    document.querySelector('.cloud-rank').click()
    if (view!==2 || rows().length!==chosen.count) throw Error('Cloud drilldown')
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
    newTask()
    $('sourceUrl').value = 'https://example.org/'
    $('sourceUrl').dispatchEvent(new Event('input'))
    $('consent').checked = true
    $('taskGroup').value=':new'
    chooseTaskGroup()
    $('newGroupName').value='测试主题'
    showTaskDestination()
    if (!$('groupPath').textContent.includes('测试主题')) throw Error('Group preview')
    $('sampleSize').value=5
    $('sampleMode').value='order'
    await submitTask(true)
    if (!$('taskForm').dataset.ticket || $('webPreview').querySelector('img'))
        throw Error('Unsafe or missing preview')
    await submitTask(false)
    if (view!==1 || tab!==5 || $$('.sample-row').length!==2) throw Error('Missing collection results')
    $('monitor').click()
    if (!$('interval') || !$('pop').innerText.includes('运行对比')) throw Error('Monitor UI')
    await mutate('interval',[resultId],60)
    if(s.tasks[resultId].minutes!==60)throw Error('Monitor setting')
    await runTask(resultId)
    if(!s.tasks[resultId].paused) throw Error('Monitor pause')
    await mutate('interval',[resultId],0)
    const task=s.tasks[resultId]
    if (task.capture.sample.merged!==3 || task.capture.count!==2 || task.capture.sample.limit!==5)
        throw Error('Sample count')
    document.querySelector('.sample-list .seg button:last-child').click()
    if ($$('.sample-row').length!==1) throw Error('Merged filter')
    const first=resultRows(task).find(r=>r.copies===4)
    if (!first || first.weight!==2) throw Error('Weight')
    await detail(first.id)
    await loadEvidence(first.id)
    if ($$('#evidence .box').length!==3) throw Error('Evidence missing')
    closePop()
    adjustSample(task.id)
    if ($('sampleSize').value!=='5'|| $('sampleMode').value!=='order') throw Error('Settings lost')
    closePop()
    go(0)
    document.querySelector('.result-link').click()
    if ($$('.sample-row').length!==2) throw Error('Recent results shortcut')
    analyzeResult(resultId)
    if (scoped().length!==2) throw Error('Sample scope')
    const totals=weightedBreakdown(scoped())
    if(totals.total!==3 || totals.originals!==5 || totals.emotions[0]!==2 || !weightedReport(scoped()).includes('66.7%'))
        throw Error('Weighted totals')
    const initialRevision=s.revision
    go(6)
    saveChart()
    go(4,3)
    await runTask(resultId,true)
    if(s.revision<=initialRevision || s.revision!==await rpc('revision') || scoped().length!==2
        || scoped().some(r=>r.id===first.id) || !scoped().some(r=>r.text==='比赛非常精彩')
        || !$('main').innerText.includes('最新批次') || view!==4 || tab!==3)
        throw Error('Live sample stale after refresh')
    setFollow(false)
    if(liveTask() || scoped().length!==3) throw Error('Date filter missing')
    go(6)
    openChart(0)
    if(!liveTask() || scoped().length!==2) throw Error('Saved chart lost current batch')
    focusIds=new Set([first.id])
    await sync()
    if(scoped().length!==1 || scoped()[0].id!==first.id) throw Error('Manual selection lost')
    go(4,3)
    const beforeManual=s.revision
    const currentId=s.tasks[resultId].capture.ids[0]
    await rpc('mutate',{action:'bin',ids:[currentId],value:1})
    const refreshButton=$('refreshAnalysis')
    refreshButton.click()
    if(!refreshButton.disabled) throw Error('Refresh not locked')
    while(refreshButton.isConnected && refreshButton.disabled) await new Promise(resolve=>setTimeout(resolve,25))
    if(!liveTask() || scoped().length!==1 || scoped()[0].id===first.id || tab!==3 ||
        view!==4 || !$('toast').innerText.includes('已刷新最新批次'))
        throw Error('Manual refresh did not read current database')
    await rpc('mutate',{action:'bin',ids:[currentId],value:0})
    go(3)
    setFollow(false)
    await refreshAnalysis($('refreshAnalysis'))
    if(!liveTask() || scoped().length!==2 || view!==3) throw Error('Refresh from date filter')
    go(5,1)
    await refreshAnalysis($('refreshAnalysis'))
    if(view!==5 || tab!==1 || s.revision!==beforeManual || scoped().length!==2)
        throw Error('Refresh changed tab or triggered collection')
    go(1)
    if (sourceLine({url:'javascript:alert(1)'}) || sourceLine({url:'file:///C:/example.csv'})) throw Error('Unsafe source link')
    if (!document.querySelector('.folder-row .source-open') || document.querySelector('.folder-row .source-line').dataset.url!=='https://example.org/') throw Error('Task link')
    document.querySelector('.folder-row .source-open').click()
    document.querySelector('.folder-row .source-line .icon').click()
    await rpc('biliState')
    if(view!==1 || tab!==0) throw Error('Source action changed workspace')
    if ($$('.folder-row').length!==1) throw Error('No task workspace')
    if (taskLibrary[0].group!=='测试主题') throw Error('Missing group')
    const toggle=document.querySelector('.group-toggle')
    toggle.click()
    if (document.querySelector('.folder-row').offsetWidth) throw Error('Collapse')
    toggle.click()
    newTask()
    $('sourceUrl').value='https://example.org/'
    resetWebPreview(true)
    if (taskGroupName()!=='测试主题') throw Error('Source suggestion')
    $('taskGroup').value=''
    chooseTaskGroup()
    resetWebPreview(true)
    if (taskGroupName()!=='') throw Error('Manual selection reset')
    if (sourceIdentity('https://www.bilibili.com/opus/111?ref=abc')!==sourceIdentity('https://t.bilibili.com/111')) throw Error('Dynamic identity')
    closePop()
    await manageProject(0)
    if (!$('deleteProject') || !$('pop').innerText.includes('管理项目') || projectView.comments!==3)
        throw Error('Project inventory')
    $('deleteProject').click()
    if (!$('confirmProject') || !$('pop').innerText.includes('移入项目回收站')) throw Error('Project confirmation')
    closePop()
    if ((await rpc('projectTrash')).length || s.db.length!==3) throw Error('Cancelled deletion')
    await manageProject(0)
    $('deleteProject').click()
    await removeProject($('confirmProject'))
    if (taskLibrary.length || s.db.length || !document.querySelector('[data-trash]'))
        throw Error('Project still visible')
    await projectTrash()
    if (recycled.length!==1 || !document.querySelector('[data-restore]')) throw Error('Project missing from trash')
    document.querySelector('[data-purge]').click()
    if (!$('purgeProject') || !$('pop').innerText.includes('无法撤销')) throw Error('Permanent deletion warning')
    await projectTrash()
    await restoreProject(document.querySelector('[data-restore]'),0)
    if ((await rpc('projectTrash')).length || taskLibrary.length!==1) throw Error('Project restore')
    await switchTask(0)
    if (resultId!==0 || tab!==5) throw Error('Task switch')
    await manageProject(0)
    $('editProject').click()
    $('projectName').value='改名验证'
    $('projectGroup').value=':new'
    $('projectGroup').dispatchEvent(new Event('change'))
    $('newProjectGroup').value='调整分组'
    await saveProjects($('saveProjects'))
    if(taskLibrary[0].name!=='改名验证'||s.name!=='改名验证'||taskLibrary[0].group!=='调整分组'||s.db.length!==3)
        throw Error('Edit project')
    const original=taskLibrary[0].folder
    await rpc('web',{url:'https://example.org/',name:'临时删除验证',forceNew:true,selector:'.web'})
    await sync()
    go(1)
    if (!await rpc('export',{name:'图表.html',body:'<html>test</html>'})) throw Error('Export registration')
    const disposable=taskLibrary.findIndex(t=>t.active)
    if (disposable<0 || taskLibrary[disposable].folder===original) throw Error('Project isolation')
    await manageProject(disposable)
    if (projectView.linked.join()!=='图表.html') throw Error('Linked chart')
    closePop()
    const allProjects=document.querySelector('input[data-project-set]:not([data-group])')
    document.querySelector('.folder-row input[data-folder]').click()
    if(!allProjects.indeterminate || chosenProjects.size!==1) throw Error('Partial selection')
    allProjects.click()
    if(chosenProjects.size!==2 || document.querySelector('[data-batch="move"]').disabled) throw Error('Select all')
    await batchAction('move')
    $('projectGroup').value='调整分组'
    await saveProjects($('saveProjects'))
    if(taskLibrary.some(t=>t.group!=='调整分组') || chosenProjects.size) throw Error('Batch move')
    document.querySelector('input[data-group]').click()
    await batchAction('delete')
    if($$('.project-summary').length!==2) throw Error('Batch confirmation')
    await removeProject($('confirmProject'))
    await projectTrash()
    if(recycled.length!==2 || taskLibrary.length || chosenProjects.size) throw Error('Batch removal')
    const restoreIndex=recycled.findIndex(t=>t.folder===original)
    await restoreProject($$('[data-restore]')[restoreIndex],restoreIndex)
    await projectTrash()
    if(recycled.length!==1 || recycled[0].files.join()!=='图表.html') throw Error('Chart not recycled')
    document.querySelector('[data-purge]').click()
    $('purgeProject').click()
    for(let n=0;n<100 && $('purgeProject');n++) await new Promise(resolve=>setTimeout(resolve,30))
    if ($('purgeProject') || (await rpc('projectTrash')).length || taskLibrary.length!==1 ||
        taskLibrary[0].folder!==original) throw Error('Project purge or isolation')
    closePop()
    await switchTask(0)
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
                w.page().runJavaScript(
                    SCRIPT.replace("__READ__", READ.strip()).replace("__ADVANCE__", ADVANCE.strip())
                )
                poll()
            else:
                QTimer.singleShot(300, ready)

        def ready():
            w.page().runJavaScript("window.smokeReady===true", start)

        QTimer.singleShot(1000, ready)
        QTimer.singleShot(35000, lambda: finish("timeout"))
        rows = [{"text": "<img src=x>正文很好看"}] * 4 + [{"text": "第二条"}]
        with (
            patch("datascope.service.fetch", return_value=rows) as fetch,
            patch(
                "datascope.store.fetch", return_value=[{"text": "比赛非常精彩"}, {"text": "第二条"}]
            ) as refresh,
            patch("datascope.app.QDesktopServices.openUrl", return_value=True) as opened,
            patch("datascope.app.QApplication.clipboard") as clipboard,
            patch(
                "datascope.app.QFileDialog.getSaveFileName",
                side_effect=lambda _w, _t, name: (name, ""),
            ) as save_dialog,
        ):
            status = app.exec()
            if not status:
                assert fetch.call_count == 2
                save_dialog.assert_called_once()
                assert not list(base.rglob("图表.html"))
                assert w.page().backgroundColor().name() == "#1b2330"
                refresh.assert_called_once()
                opened.assert_called_once()
                assert opened.call_args.args[0].toString() == "https://example.org/"
                clipboard.return_value.setText.assert_called_once_with("https://example.org/")
        w.bridge.executor.shutdown()
        if not status:
            active = Service(base)
            assert len(active.store.snapshot()["db"]) == 3
            assert len(active.library.list()) == 1
            active.call("workspace", {"mode": "open", "path": str(base / "我的数据")})
            state = active.store.snapshot()
            assert state["db"][0]["star"] and state["reports"] and state["charts"]
        return status


if __name__ == "__main__":
    sys.exit(main())
