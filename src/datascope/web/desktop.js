let bridge, serial = 0,
    pending = new Map()

function rpc(action, params = {}) {
    return new Promise((resolve, reject) => {
        let key = ++serial;
        pending.set(key, {
            resolve,
            reject
        })
        bridge.request(key, action, JSON.stringify(params, (_, v) => v instanceof Set ? [...v] : v))
    })
}

function failure(msg) {
    if ($('pop').open) {
        let d = $('pop').querySelector('.warn');
        if (!d) {
            d = document.createElement('p');
            d.className = 'warn';
            $('pop').append(d)
        }
        d.textContent = msg
    } else toast(msg)
}
window.addEventListener('unhandledrejection', e => {
    if (e.reason?.message !== 'cancel') failure(e.reason?.message || '请求失败')
})
async function sync(beforeRender) {
    account=await rpc('biliState')
    let state = await rpc('get')
    if (s && state.data && s.path!==state.data.path) resetWorkspaceView()
    if(config.taskRoot!==state.config.taskRoot) chosenProjects.clear()
    config = state.config
    taskLibrary=state.library||[]
    const knownFolders=new Set(selectableProjects().map(t=>t.folder))
    for(const folder of chosenProjects) if(!knownFolders.has(folder)) chosenProjects.delete(folder)
    if (!state.data) {
        s=null
        $('main').innerHTML = `<div class="panel blank"><h2>原工作区无法访问</h2><p>${esc(config.workspace)}</p>${spaceButtons()}</div>${taskFolders()}`;
        return
    }
    if(s?.revision!==state.data.revision) {
        topic=opinion=-1
        resultFilter='全部'
        resultPage=0
    }
    s = state.data;
    subjects.splice(0, subjects.length, ...s.labels.map(esc));
    reference.today = Date.parse(s.date)
    for (let c of s.charts)
        if (c.ids) c.ids = new Set(c.ids)
    document.body.classList.toggle('dark', config.theme === '深色' || config.theme === '跟随系统' && matchMedia('(prefers-color-scheme:dark)').matches)
    bridge.surfaceTheme(document.body.classList.contains('dark'))
    beforeRender?.()
    render()
}

async function refreshAnalysis(button) {
    if (button.disabled) return
    button.disabled = true
    button.setAttribute('aria-busy', 'true')
    const label = button.innerHTML
    button.textContent = '刷新中…'
    try {
        await sync(() => {
            // Do not change the scope if the user navigated away while the database was read.
            if (!button.isConnected || view < 3 || view > 5) return
            let task = scopeTask()
            if (focusIds) {
                const sources = new Set(s.db.filter(r => focusIds.has(r.id)).map(r => r.src))
                task = sources.size === 1 ? s.tasks[[...sources][0]] : null
            }
            if (!task && (focusIds || src < 0)) task = latestCapture()
            topic = opinion = -1
            if (task?.capture) {
                src = task.id
                focusIds = null
                followLatest = true
                toast('已刷新最新批次 · ' + N(resultRows(task).length) + ' 条')
            } else {
                toast('暂无采集批次，已刷新当前范围')
            }
        })
    } catch (error) {
        failure('刷新分析失败 · ' + error.message)
    } finally {
        if (button.isConnected) {
            button.disabled = false
            button.removeAttribute('aria-busy')
            button.innerHTML = label
        }
    }
}

new QWebChannel(qt.webChannelTransport, async channel => {
    bridge = channel.objects.desktop;
    // A second animation frame lets Chromium submit the resized layout first.
    window.addEventListener('resize', () => {
        requestAnimationFrame(() => requestAnimationFrame(() =>
            bridge.viewportReady(innerWidth, innerHeight)))
    })
    bridge.answer.connect((id, raw) => {
        let p = pending.get(id);
        pending.delete(id);
        if (!p) return
        let o = JSON.parse(raw);
        if (o.error || o.cancel) p.reject(new Error(o.error || 'cancel'));
        else p.resolve(o.result)
    })
    bridge.videoProgress.connect(msg=>{
        const label=$('autoStatus')
        if(label)label.textContent=msg
        const form=$('taskForm')
        if(form?.getAttribute('aria-busy')==='true') form.querySelector('.warn').textContent=msg?msg+'…':'正在整理样本…'
    })
    await sync();
    if(bridge.openTasks && s) go(1)
    else if (bridge.openCloud && s) go(4,3)
    else if (bridge.openResults && latestCapture()) showResults(latestCapture().id)
    window.smokeReady = true
    // Other windows can refresh the same workspace. Read only its batch revision while idle.
    async function checkCapture(){
        if(!s || pending.size || document.hidden || $('pop').open || view<3 || view>8) return
        const current=s
        const revision=await rpc('revision')
        if(current===s && revision!==s.revision) await sync()
    }
    window.addEventListener('focus',checkCapture)
    setInterval(checkCapture,5000)
    bridge.monitored.connect(async () => {
        const dialog=$('interval')
        const before=dialog?.value
        await sync()
        if(dialog && $('pop').open && $('interval')===dialog && s?.tasks[resultId]) {
            monitorDialog(resultId)
            $('interval').value=before
        }
        toast('监控已运行，详见长线监测记录')
    })
})

function checkViews() {
    let result = []
    for (let i = 0; i < navs.length; i++) {
        go(i)
        let n = $$('.tabs button').length
        for (let j = 0; j < n; j++) setTab(j)
        result.push($('main').innerText.slice(0, 30))
    }
    go(0)
    return JSON.stringify(result)
}

function welcome() {
    return header('工作区概览', addBtn()) + panel('', `<div class="blank">${tile('MessagesSquare')}<h2>从一组评论开始</h2><p>粘贴 BV 号、B 站视频或动态链接，导入评论文件，或提取静态网页正文。<br>原始记录和分析结果保存在你的电脑上。</p><div class="tools">${B('导入评论','Upload','importDialog()','primary')}${B('载入示例数据','CirclePlay','demo()')}</div></div>`) + `<div class="three">${[['数据中心','筛选原评、星标和批量导出',2],['评论洞察','对比话题、情感和代表原评',4],['图表工作室','配置图表和下载快照',6]].map(([t,d,i])=>panel(t,`<small>${d}</small>`,ib('ArrowRight',`go(${i})`,t))).join('')}</div>` + panel('本地工作区', `<div class="between"><span class="mono">${esc(s.path)}</span>${B('打开其他工作区','FolderOpen','workspace()')}</div>`)
}
async function demo() {
    toast('正在生成本地示例…');
    await rpc('demo');
    await sync();
    go(0)
}

function help() {
    modal('DataScope · 快速上手', `<div class="stack"><p>点击新建采集，输入 BV 号、B 站视频链接、动态链接或静态网页地址，预览后保存。可在采集任务中查看每次任务的最新结果，也可导入本地文件。点击评论可校正情感，勾选后可联合分析。</p><p>日期范围以库中最新有效发表日期为准。无日期评论只进入内容分析。情感判断采用本地词典规则，建议人工复核反讽和多重否定。</p><p class="sub">Ctrl + K 搜索　·　Ctrl + F 筛选评论　·　Esc 关闭弹窗</p>${B('导入评论','Upload','importDialog()','primary')}</div>`)
}

function saveFile(name, body) {
    rpc('export', {
        name,
        body
    }).then(linked => toast(linked?'已导出并关联当前项目':'已另存独立副本'))
}
async function saveState(key) {
    await rpc('save', {
        key,
        value: s[key]
    });
    toast('已保存到当前工作区')
}

function persistCharts() {
    saveState('charts')
}
async function mutate(action, ids, value) {
    await rpc('mutate', {
        action,
        ids,
        value
    });
    closePop();
    sel.clear();
    await sync()
}

function star(id) {
    mutate('star', [id], +!s.db.find(r => r.id === id).star)
}

function bulk(type) {
    mutate(type === 1 ? 'star' : 'bin', [...sel], +(tab !== type))
}

function purge() {
    modal('永久删除 ' + sel.size + ' 条记录？', '已导出的文件和旧备份不受影响，当前工作区无法撤销。' + actions('永久删除', `mutate('purge',[...sel])`))
}
async function detail(id) {
    let r = s.db.find(r => r.id === id),
        parent = s.db.find(x => r.reply && x.src === r.src && x.external === r.parent && !x.bin)
    let versions = await rpc('versions', {
        id
    })
    modal('评论详情', `<div class="stack"><div class="flex">${cover(r.src)}<div class="grow"><b>${esc(s.tasks[r.src].name)}</b><small>${r.stamp}　·　${r.reply?'楼中楼':'一级评论'}　·　${r.like??'未知'} 赞</small></div>${badge(r.e)}</div>${parent?'<div class="box sub">上文　'+esc(parent.text)+'</div>':r.reply?'<div class="sub">当前任务中没有可见的上文。</div>':''}<p class="quote">${esc(r.text)}</p><div class="sub">主题　${subjects[r.t]||other}　·　编号 ${r.id}　${supportBadge(r)}</div>${r.copies>1?`<details ontoggle="if(this.open)loadEvidence(${id})"><summary>查看另外 ${N(r.copies-1)} 条相似原评</summary><div class="stack" id="evidence"></div></details>`:''}<div class="form"><label>人工校正情感${select('fix',emo,emo[r.e])}</label></div>${versions.length?'<details><summary>历史版本</summary>'+versions.map(v=>`<p class="sub">${v.at} · ${v.likes??'未知'} 赞<br>${esc(v.body)}</p>`).join('')+'</details>':''}<div class="between">${B(r.star?'取消星标':'添加星标','Star',`star(${id})`)}${B('保存校正','Check',`mutate('override',[${id}],$('fix').selectedIndex)`,'primary')}</div></div>`)
}

function groupChoices() {
    const names=[...new Set(taskLibrary.map(t=>t.group).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'zh'))
    return select('taskGroup',[['','未分组（总目录）'],...names,[':new','＋ 新建分组…']],'','chooseTaskGroup()','所属分组')
}

function videoCode(value) {
    const code=value.trim()
    if (/^BV1[a-z0-9]{9}$/i.test(code)) return 'BV'+code.slice(2)
    if (/^av[1-9][0-9]{0,18}$/i.test(code)) return 'av'+code.slice(2)
    return ''
}

function sourceIdentity(value) {
    const code=videoCode(value)
    if (code) return 'video:'+code
    try {
        const url=new URL(value.trim())
        const host=url.hostname.toLowerCase()
        if (['www.bilibili.com','m.bilibili.com','bilibili.com'].includes(host)) {
            const video=videoCode(url.pathname.match(/^\/video\/([^/]+)\/?$/)?.[1]||'')
            if (video) return 'video:'+video
        }
        const match=host==='t.bilibili.com' ? url.pathname.match(/^\/(\d+)\/?$/)
            : ['www.bilibili.com','bilibili.com'].includes(host) && url.pathname.match(/^\/opus\/(\d+)\/?$/)
        if (match) return 'opus:'+match[1]
    } catch {}
    return value.trim()
}

function suggestTaskGroup(resolved="") {
    const control=$('taskGroup')
    if (control.dataset.manual) return
    const field=[$('biliUrl'),null,$('sourceUrl')][+$('mode').value]
    const source=sourceIdentity(resolved||field?.value||'')
    const matches=new Set(taskLibrary.filter(t=>source && sourceIdentity(t.url||'')===source).map(t=>t.group))
    control.value=matches.size===1 ? [...matches][0] : ''
    showTaskDestination()
}

function chooseTaskGroup() {
    $('taskGroup').dataset.manual='true'
    showTaskDestination()
}

function taskGroupName() {
    return $('taskGroup').value===':new' ? $('newGroupName').value.trim() : $('taskGroup').value
}

function showTaskDestination() {
    const control=$('taskGroup')
    const group=taskGroupName()
    $('newGroupName').hidden=control.value!==':new'
    $('groupHint').textContent=group && !control.dataset.manual ? '已匹配同一来源' : ''
    $('groupPath').textContent=config.taskRoot+(group?'\\'+group:'')+'\\任务文件夹'
}

function newTask(k = 2, group = null) {
    modal('新建采集任务', `<div class="form" id="taskForm" data-mode="${k}">
        <label>数据来源${select('mode',[[2,'在线采集（BV 号 / 视频 / 动态 / 静态网页）'],[0,'B 站评论文件'],[1,'通用评论文件']],k,'changeTaskMode()', '数据来源')}</label>
        <label>任务名称<input id="tname" maxlength="60" placeholder="可留空，默认使用视频标题、文件名或网页域名"></label>
        <div class="workspace-dest"><div class="group-fields"><label>所属分组 ${groupChoices()}</label><small id="groupHint"></small></div>
        <input id="newGroupName" aria-label="新分组名称" placeholder="输入分组名称，如明日方舟" maxlength="42" oninput="showTaskDestination()" hidden>
        <span class="mono" id="groupPath"></span>
        <label class="line"><input type="checkbox" id="forceNew">同名同来源也另建工作区</label></div>
        <label class="bili-only">关联来源（选填）<input id="biliUrl" oninput="suggestTaskGroup()" placeholder="BV 号、动态或图文链接"></label>
        <p class="file-only sub">
            <span class="bili-only">链接用于标记来源，请选择有权使用的导出文件。支持 data.replies 与楼中楼。</span>
            <span class="general-only">支持 CSV、JSON 或已保存的静态 HTML。</span>
            <br>必填列　评论 / text / message<br>可选列　时间、点赞、评论编号、情感、主题
        </p>
        <label class="file-only">本地 HTML 选择器（CSV、JSON 可忽略）<input id="selector" value=".comment .text"></label>
        <label class="line file-only"><input id="fileSampling" type="checkbox">抽样导入并合并相似评论</label>
        <div class="form web-only">
            <label>网页地址或 BV 号<input id="sourceUrl" placeholder="输入 BV 号，或粘贴 B 站视频、动态及静态网页链接" oninput="resetWebPreview(true)"></label>
            <div class="tools" id="videoSession" hidden>${B(account.saved||account.current?'切换账号':'登录 B 站','Monitor','connectBili()','link','id="connectVideo"')}${rememberOption()}${B('清除登录','','clearBili()','link')}<small id="sessionHint">${account.saved?'已保存登录，采集时自动复用':'仅在自己的电脑上记住登录'}</small></div>
            <p class="opus-note sub">可分层抽取一级评论和楼中楼。定时监测仅在应用运行且本工作区打开时生效。</p>
            <div class="task-options">
                <label class="static-only">评论正文 CSS 选择器<input id="webSelector" value=".comment .text" oninput="resetWebPreview()"></label>
                <label>采集周期${select('freq',periods,0,"$('consent').checked=false",'采集周期')}</label>
            </div>
        </div>
        ${sampleControls()}
        <div class="form web-only">
            <label class="line"><input type="checkbox" id="consent"><span id="consentHint">已确认该网页允许自动采集</span></label>
            <div class="tools">${B('预览采集结果','Eye','submitTask(true)')}
            <button id="reusePool" type="button" onclick="submitTask(true,true)" hidden>用本批候选重新抽样</button></div>
            <div id="webPreview" class="sub"></div>
        </div>
        <div class="warn" role="status"></div>
    </div>${actions(k===2?'开始采集':'选择文件并导入','submitTask(false)')}`)
    if(group!==null) {
        $('taskGroup').value=group
        chooseTaskGroup()
    } else suggestTaskGroup()
    $('stratify').checked=k===2
    ratioHint()
}

function resetWebPreview(urlChanged = false) {
    $('webPreview').textContent = ''
    const form = $('taskForm')
    delete form.dataset.ticket
    if (urlChanged) delete form.dataset.pool
    updatePoolButton()
    form.querySelector('.warn').textContent = ''
    $('pop').querySelector('.actions .primary').textContent = $('mode').value==='2' ? '开始采集' : '选择文件并导入'
    if (urlChanged) {
        suggestTaskGroup()
        $('freq').value='0'
        $('consent').checked = false
        if ($('rootFile')?.dataset.path) setRootsFile()
        let host = ''
        try { host = new URL($('sourceUrl').value.trim()).hostname } catch {}
        const value=$('sourceUrl').value.trim()
        form.dataset.bili = String(/^(bv|av)/i.test(value) || /(^|\.)(bilibili\.com|b23\.tv)\.?$/i.test(host))
        $('videoSession').hidden=!(sourceIdentity(value)?.startsWith('video:')||host==='b23.tv')
        $('consentHint').textContent = form.dataset.bili==='true' ? '已确认允许按所选周期采集，仅采集当前会话可见的评论' : '已确认该网页允许自动采集'
    }
}

function changeTaskMode() {
    const mode = $('mode').value
    $('taskForm').dataset.mode = mode
    $('stratify').checked = mode==='2'
    ratioHint()
    $('taskForm').querySelector('.warn').textContent = ''
    resetWebPreview(true)
}

function taskParams(preview) {
    const mode = $('mode').value
    const web = mode === '2'
    const url = web ? $('sourceUrl').value.trim() : mode === '0' ? $('biliUrl').value.trim() : ''
    const bili = web && $('taskForm').dataset.bili === 'true'
    const group=taskGroupName()
    if ($('taskGroup').value===':new' && !group) throw Error('请输入分组名称')
    if (web && !$('consent').checked) throw Error(bili?'请先确认采集范围':'请确认自动采集许可')
    if (web && !videoCode(url) && !/^https?:\/\/\S+$/i.test(url)) throw Error('请输入完整视频链接、有效 BV 号或网页地址')
    return {
        name: $('tname').value.trim() || (web && !bili ? new URL(url).hostname : ''),
        url,
        selector: $(web ? 'webSelector' : 'selector').value.trim(),
        preview,
        group,
        forceNew: $('forceNew').checked,
        sampling: web || $('fileSampling').checked ? samplingParams() : undefined,
        ticket: web && !preview ? $('taskForm').dataset.ticket : undefined,
        freq: web ? +$('freq').value : 0
    }
}

function importDialog() {
    newTask(1)
}

function taskError(message) {
    failure(message)
    $('taskForm').querySelector('.warn').scrollIntoView({block:'nearest'})
}

function poolScope() {
    if(!isBiliSource()) return ''
    const split=$('stratify').checked
    const pct=split?Number($('rootPct').value):null
    return JSON.stringify([$('sourceUrl').value.trim(),pct!==0 && $('widenRoots').checked,
        pct!==100 && $('sampleExpand').checked,pct!==0 ? $('rootFile').dataset.path : ''])
}

function updatePoolButton() {
    const data=$('taskForm').dataset
    $('reusePool').hidden=!data.pool || data.scope!==poolScope()
}

function previewByCount() {
    $('fillQuota').value='1'
    samplingChanged()
    return submitTask(true,true)
}

async function submitTask(preview, reuse=false) {
    const web = $('mode').value === '2'
    let params
    try { params = taskParams(preview) }
    catch (e) { return taskError(e.message) }
    const form = $('taskForm')
    if(reuse) {
        if(!form.dataset.pool || form.dataset.scope!==poolScope()) return taskError('来源已变化，请重新预览。')
        params.ticket=form.dataset.pool
    }
    const controls = $$('#pop button, #pop input, #pop select')
    const warning = form.querySelector('.warn')
    if (preview) resetWebPreview()
    controls.forEach(el => el.disabled = true)
    warning.textContent = reuse ? '正在从本批候选重新抽样…' : web ? ((params.sampling?.expand || params.sampling?.widen) && !params.ticket ? '正在分层读取一级评论及公开回复，请稍候…' : '正在读取网页和评论，请稍候…') : '处理中…'
    const button = $('pop').querySelector('.actions .primary')
    const label = button.textContent
    button.textContent = preview ? '正在预览…' : '正在保存…'
    let nextLabel = label
    form.setAttribute('aria-busy','true')
    try {
        let res = await rpc(web ? 'web' : 'import', params)
        if (preview) {
            if (!form.isConnected || !$('pop').open) return
            form.dataset.ticket = res.ticket
            form.dataset.pool = res.thread ? res.ticket : ''
            form.dataset.scope = poolScope()
            updatePoolButton()
            nextLabel = '保存 ' + N(res.count) + ' 条'
            const video=res.thread?.bvid
            if(video) suggestTaskGroup(video)
            $('webPreview').innerHTML = `${video?`<div class="quota-line"><b>B 站视频 · ${esc(video)}</b><br>${esc(res.thread.title)}</div>`:''}
                <b>采集样本 ${N(res.count)} 条${res.total==null?'':'　·　平台显示 '+N(res.total)+' 条'}</b>
                ${samplingSummary(res.sample,res.count)}
                <div>${scanSummary(res.rootScan)}${autoSummary(res.videoPage)}${esc(res.warning||"")}${res.reused?'已复用本批候选，未重新联网。':''}</div>
                ${res.thread && fillCapacity(res.sample)?B('用本批候选补至 '+N(fillCapacity(res.sample))+' 条','','previewByCount()','link'):''}
                <div>预览前 ${res.examples.length} 条，首次读取后 5 分钟内可保存</div>
                ${res.examples.map((x,i)=>`<p>${i+1}. ${esc(x)}</p>`).join('')}`
            $('webPreview').scrollIntoView({block:'nearest'})
            return
        }
        const current = form.isConnected && $('pop').open
        if (current) closePop()
        await sync()
        if (!current) return toast(res.message)
        if (web || params.sampling) return showResults(res.id)
        go(1);
        modal('数据已保存', `<p>${esc(res.message)}</p><div class="actions">${B('查看数据','Database',`taskData(${res.id})`)}${B('查看评论洞察','MessagesSquare',`src=${res.id};focusIds=null;go(4)`,'primary')}</div>`)
    } catch (e) {
        if (!form.isConnected || !$('pop').open) throw e
        if (e.message !== 'cancel') {
            if (params.ticket) {
                delete form.dataset.pool
                resetWebPreview()
                nextLabel = '开始采集'
            }
            taskError(e.message)
        }
    } finally {
        form.removeAttribute('aria-busy')
        controls.forEach(el => el.disabled = false)
        button.textContent = nextLabel
        if (form.isConnected) ratioHint()
        if (warning.textContent.endsWith('…')) warning.textContent = ''
    }
}

function taskInfo(id) {
    let t = s.tasks[id];
    modal('任务详情', `<div class="stack">${taskArt(t,'')}${sourceLine(t)||`<p class="mono">${esc(t.url)}</p>`}<div>${statusBadge(t)}　${t.freq}　${t.type}</div><p>${esc(t.selector)}</p><input id="rename" value="${esc(t.name)}" maxlength="60">${B('保存名称','Check',`mutate('rename',[${id}],$('rename').value.trim())`)}${t.type==='网页'?B('立即更新','RefreshCw',`runTask(${id},true)`):''}</div>`)
}
async function connectBili(id) {
    const form=$('taskForm')
    const remember=document.querySelector('dialog[open] .remember-bili')?.checked ?? document.querySelector('main .remember-bili')?.checked ?? false
    const ok=await rpc('biliLogin',{remember})
    if(!ok) return
    account=await rpc('biliState')
    if(id===undefined && !form?.isConnected) {closePop();await sync();return toast(account.saved?'已在本机记住登录':'已登录，仅本次使用')}
    if(id!==undefined) {
        const x=s.tasks[id].capture.sample
        return runTask(id,true,{...x,widen:true})
    }
    if(form?.isConnected) {
        delete form.dataset.pool
        resetWebPreview()
        $('connectVideo').textContent='已登录 · 切换账号'
        $('sessionHint').textContent=account.saved?'已在本机记住登录':'仅本次使用'
        if($('consent').checked && $('sourceUrl').value.trim()) await submitTask(true)
    }
}
async function clearBili(){
    await rpc('biliLogout')
    account=await rpc('biliState')
    if($('pop').open && $('taskForm')){
        delete $('taskForm').dataset.pool
        resetWebPreview()
        $('connectVideo').textContent='登录 B 站'
        $('sessionHint').textContent='未保存登录'
    }else{closePop();await sync()}
    toast('已清除本地 B 站登录')
}
async function runTask(id, once = false, sampling) {
    let t = s.tasks[id];
    if (once || !t.minutes) {
        closePop();
        if ($('runAgain')) {
            $('runAgain').disabled = true
            $('runAgain').textContent = '更新中…'
        }
        toast('正在更新…');
        try {
            if ($('pageRead')) $('pageRead').disabled=true
            let res = await rpc('refresh', {
                id,sampling
            });
            toast(res.message)
            if (view===1 && tab===5 && resultId===id) {
                resultFilter = '全部'
                resultPage = 0
            }
        } catch(e) {
            if(e.message!=='cancel') throw e
        } finally {
            await sync()
        }
    } else await mutate('pause', [id], !t.paused)
}

function assistant() {
    return header('AI 助手', B('接口设置', 'Settings', 'go(9,2)')) + panel('', `<div class="stack"><div class="flex">${tile('Sparkles','var(--purple)')}<h2>用一句话描述图表</h2></div><p class="sub">${config.ai?'仅将你输入的提示词发送到配置的服务，评论数据在本地绘图。':'当前未启用 AI，仍可手动制作图表。'}</p><div class="tools">${scope()}</div><div class="chips">${prompts.map((t,i)=>B(t,'',`$('prompt').value=prompts[${i}]`)).join('')}</div><textarea id="prompt" maxlength="2000">${esc(aiMsg)}</textarea><div class="tools">${B('手动制作图表','PanelsTopLeft','go(6)')}${B('发送提示词','Send','ask()','primary push',config.ai?'':'disabled')}</div></div>`) + (aiType ? panel('图表方案 · ' + esc(aiType), preview(scoped(), aiType), B('在工作室编辑', 'SquarePen', 'tool=aiType;chartName=String();go(6)', 'link')) : '')
}
async function ask() {
    aiMsg = $('prompt').value.trim();
    if (!aiMsg) return;
    toast('正在选择图表…');
    aiType = await rpc('ai', {
        prompt: aiMsg
    });
    render()
}

function setting(t, d, ctrl) {
    return `<div class="setting"><div class="grow"><b>${t}</b><p class="sub">${d}</p></div>${ctrl}</div>`
}

function sw(k) {
    return `<button role="switch" aria-label="${k}" aria-checked="${config[k]}" class="switch ${config[k]?'on':''}" onclick="preference('${k}',!config.${k})"></button>`
}
async function preference(k, v) {
    await rpc('settings', {
        [k]: v
    });
    await sync()
}

function themeSwitch() {
    preference('theme', document.body.classList.contains('dark') ? '浅色' : '深色')
}
matchMedia('(prefers-color-scheme:dark)').onchange = () => {
    if (config.theme === '跟随系统') sync()
}

function spaceButtons() {
    return `<div class="tools">${B('打开已有目录','FolderOpen',`chooseFolder('open')`)}${B('新建工作区','FolderPlus',`chooseFolder('create')`,'primary')}</div>`
}

let taskLibrary=[]
function toggleGroup(button) {
    const list=button.parentElement.nextElementSibling
    list.hidden=!list.hidden
    button.setAttribute('aria-expanded',String(!list.hidden))
}

function taskFolders() {
    const groups=new Map()
    taskLibrary.forEach((t,i)=>{
        if (!groups.has(t.group)) groups.set(t.group,[])
        groups.get(t.group).push(i)
    })
    const list=[...groups.entries()].sort((a,b)=>Number(b[1].some(i=>taskLibrary[i].active))-Number(a[1].some(i=>taskLibrary[i].active))).map(([name,ids])=>{
        const current=ids.some(i=>taskLibrary[i].active)
        const rows=ids.map(i=>{
            const t=taskLibrary[i]
            return `<div class="folder-row ${t.active?'current':''}" onclick="if(!event.target.closest('button,input,label'))switchTask(${i})">
            ${t.type==='旧工作区'?'':`<input type="checkbox" aria-label="选择项目 ${esc(t.name)}" data-folder="${esc(t.folder)}" onchange="markProjects(this)">`}
            ${taskArt(t,tile(sourceURL(t)?'Globe':'Database'))}<div class="grow"><button class="bare folder-title" onclick="switchTask(${i})"><span class="ellipsis">${esc(t.name)}</span></button>
            <small class="ellipsis">${t.url.includes('/video/')?'B 站视频':sourceIdentity(t.url).startsWith('opus:')?'B 站动态':esc(t.type)}　·　累计 ${N(t.count)} 条${t.folder.split('/').pop()!==t.name?'　·　'+esc(t.folder.split('/').pop()):''}</small>${sourceLine(t)}</div>
            ${t.active?pill('当前'):''}${t.type==='旧工作区'?'':B('管理','',`manageProject(${i})`,'link','data-project title="管理项目"')}${ib('ChevronRight',`switchTask(${i})`,'打开任务')}</div>`
        }).join('')
        const first=ids[0]
        return `<section class="task-group"><div class="group-head">
            ${ids.some(i=>taskLibrary[i].type!=='旧工作区')?`<input type="checkbox" data-project-set data-group="${esc(name)}" aria-label="全选分组 ${esc(name||'未分组')}" onchange="markProjects(this)">`:''}
            <button class="group-toggle ghost" aria-expanded="${current||groups.size===1}" onclick="toggleGroup(this)">
            ${I('ChevronRight',14)}${I('FolderOpen')}<b class="ellipsis">${esc(name||'未分组')}</b>${pill(ids.length+' 个任务')}</button>
            ${B('打开目录','',`rpc('openFolder',{root:true,group:taskLibrary[${first}].group})`,'link')}
            ${B('在此新建','Plus',`newTask(2,taskLibrary[${first}].group)`,'link')}</div>
            <div class="group-rows" ${current||groups.size===1?'':'hidden'}>${rows}</div></section>`
    }).join('')
    return `<div class="stack">
        <div class="between"><b>项目总目录</b><div class="tools">${B('项目回收站','Trash2','projectTrash()','link','data-trash')}${B('打开目录','FolderOpen',"rpc('openFolder',{root:true})",'link')}${B('更改目录','','chooseFolder(\'root\')','link')}</div></div>
        <div class="mono">${esc(config.taskRoot)}</div>
        ${projectToolbar()}
        <div class="folder-list">${list||empty('新任务将在此目录下创建独立文件夹')}</div>
        <small>切换后仅当前工作区的定时采集继续运行。更改总目录不会移动原有文件。</small></div>`
}
function workspace() {
    modal('项目管理',taskFolders()+`<div class="actions">${B('打开其他数据库','FolderOpen',`chooseFolder('open')`)}${B('新建采集','Plus','newTask()','primary')}</div>`,true)
}

async function switchTask(index) {
    const entry=taskLibrary[index]
    if(!entry) return
    await rpc('switchTask',{folder:entry.folder})
    closePop()
    await sync()
    const task=latestCapture()
    if(task) showResults(task.id)
    else go(1)
}

function resetWorkspaceView() {
    followLatest=true
    view=tab=0
    src=-1
    focusIds=null
    aiMsg=aiType=chartName=''
    selectedReport=resultId=-1
    topic=opinion=-1
    cloudMode="all"
    resetData()
}
async function chooseFolder(mode) {
    let res = await rpc('workspace', {
        mode
    });
    closePop()
    if (mode === 'root') { await sync(); return workspace() }
    if (mode === 'backup') return modal('备份完成', `<p>可通过打开工作区载入该副本。</p><span class="mono">${esc(res)}</span>`)
    view = tab = 0;
    src = -1;
    focusIds = null;
    aiMsg = aiType = chartName = '';
    sel.clear();
    await sync();
    toast('已切换到 ' + s.name)
}

function settings() {
    let h = header('设置') + tabs(['常规与外观', '数据与存储', 'AI 接口', '关于'])
    if (tab === 0) return h + panel('个性化', setting('应用主题', '更改整个工作区的配色', select('theme', ['浅色', '深色', '跟随系统'], config.theme, `preference('theme',this.value)`)) + setting('关闭窗口后最小化到托盘', '后台继续执行当前工作区网页任务', sw('tray'))) + panel('本地工作区', setting(esc(s.name), esc(s.path), B('管理工作区', 'FolderOpen', 'workspace()')))
    if (tab === 1) return h + panel('任务工作区',taskFolders()) + panel('存储位置', setting('当前工作区', esc(s.path), B('迁移到新目录', 'HardDrive', `chooseFolder('move')`)) + setting('独立工作区', '支持打开备份副本，迁移时保留原库。', spaceButtons())) + panel('备份与恢复', setting('数据库备份', N(s.db.length) + ' 条评论 · 包含所有任务、分析报告和配置', B('创建快照', 'Save', `chooseFolder('backup')`)))
    if (tab === 2) return h + panel('可选 AI 服务', setting('启用 AI 图表推荐', '只发送用户主动提交的提示词。服务只返回图表类型。', sw('ai')) + `<div class="box">兼容 Chat Completions。通过系统环境变量设置 DATASCOPE_AI_URL（完整 HTTPS 接口）、DATASCOPE_AI_KEY、DATASCOPE_AI_MODEL 后重启应用。密钥不会保存到工作区。</div>` + B('进入 AI 助手', 'Sparkles', 'go(8)', 'link'))
    return h + panel('DataScope '+esc(config.version), `<div class="stack"><p>Python · PySide6 · SQLite · jieba · Lucide</p><p>自动分析结果仅供参考。载入的合成样例会明确标记为示例并写入当前库，建议使用独立工作区试用。</p>${B('使用说明','CircleHelp','help()')}${B('载入示例数据','CirclePlay','demo()')}</div>`)
}
