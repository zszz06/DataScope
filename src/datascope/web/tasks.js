let account={saved:false,current:false}
const coverCache=new Map()
function sourceURL(t) {
    if(!t?.url || t.type==='旧工作区') return ''
    const code=videoCode(t.url||'')
    if(code) return 'https://www.bilibili.com/video/'+code
    try {
        const url=new URL(t.url)
        return ['https:','http:'].includes(url.protocol) && !url.username && !url.password ? url.href : ''
    } catch { return '' }
}
function sourceLine(t) {
    const url=sourceURL(t)
    if(!url) return ''
    return `<div class="source-line" data-url="${esc(url)}">
        <button class="link source-open" title="在浏览器中打开 ${esc(url)}" onclick="sourceAction(this)">
        ${I('ExternalLink',13)}<span class="ellipsis">${esc(url)}</span></button>
        ${ib('Copy','sourceAction(this,true)','复制来源链接')}</div>`
}
async function sourceAction(btn,copy=false) {
    const url=btn.closest('.source-line').dataset.url
    await rpc(copy?'copySource':'openSource',{url})
    if(copy) toast('已复制来源链接')
}

const coverObserver=new IntersectionObserver(entries=>{
    for(const {target,isIntersecting} of entries){
        if(!target.isConnected || !isIntersecting) continue
        coverObserver.unobserve(target)
        const bvid=target.dataset.bvid
        if(!coverCache.has(bvid)) {
            const pic=s?.tasks?.find(t=>t.capture?.thread?.bvid===bvid)?.capture.thread.pic
            coverCache.set(bvid,rpc('cover',{bvid,pic}).catch(()=>''))
        }
        coverCache.get(bvid).then(data=>{
            if(!data) {coverCache.delete(bvid);return}
            if(!target.isConnected) return
            const img=new Image()
            img.alt='视频封面'
            img.onload=()=>target.replaceChildren(img)
            img.src=data
        })
    }
})
function taskArt(t,fallback) {
    const bvid=t?.capture?.thread?.bvid || sourceIdentity(sourceURL(t)).match(/^video:(BV1[a-zA-Z0-9]{9})$/)?.[1]
    if(!bvid || !/^BV1[a-zA-Z0-9]{9}$/.test(bvid)) return fallback
    const id='art'+graphId++
    queueMicrotask(()=>{if($(id))coverObserver.observe($(id))})
    return `<span class="video-art" id="${id}" data-bvid="${bvid}">${I('Monitor',19)}</span>`
}
function rememberOption(){
    return '<label class="remember-option"><input class="remember-bili" type="checkbox" checked>记住登录</label>'
}
function accountLabel(){
    return account.saved?'已保存登录':account.current?'本次已登录':'B 站登录'
}
function accountDialog(){
    modal('B 站登录',`<div class="stack"><b>${account.saved?'本机已保存登录状态':account.current?'仅本次运行使用':'当前没有保存登录'}</b>
        <p>勾选后，下次打开 DataScope 会自动使用本机的 B 站登录状态。登录失效时需要重新扫码。公用电脑建议取消勾选。</p>
        ${rememberOption()}<small>登录信息独立保存在此 Windows 用户的本地应用目录，工作区备份不包含登录信息。</small>
        <div class="tools">${B(account.saved||account.current?'切换账号':'登录 B 站','Monitor','connectBili()','primary')}
        ${account.saved||account.current?B('清除本地登录','','clearBili()'):''}</div></div>`)
}

function statusBadge(t) {
    let c = t.status === '监控中' ? 'var(--mint)' : t.status === '已完成' ? 'var(--blue)' : 'var(--dim)';
    return pill(dot(c) + t.status, c)
}

function taskData(id) {
    go(2);
    df.src = id;
    render()
}

function logDialog() {
    modal('运行记录', logs())
}

function logs() {
    return s.logs.map(l => `<div class="row">${tile('History')}<div class="grow"><h3>${esc(s.tasks[l.task].name)}</h3><small>${esc(l.msg)}</small></div><span class="sub">${esc(l.date)}</span></div>`).join('') || empty('本工作区暂无运行记录')
}

function taskPage() {
    if (tab===5 && s.tasks[resultId]?.capture) return resultView(s.tasks[resultId])
    let list = s.tasks.filter(t => !tab || t.status === ['', '监控中', '已暂停', '已完成'][tab])
    return header('采集任务', B(accountLabel(),'Monitor','accountDialog()')+B('导入评论', 'Upload', 'importDialog()') + addBtn()) + (tab===0 ? recentResult()+panel('任务工作区',taskFolders(),pill(taskLibrary.length+' 个工作区')) : '') + tabs(['当前工作区', '监控中', '已暂停', '已完成', '运行记录']) + (tab === 4 ? panel('任务时间线', logs()) : panel('', list.length ? `<div class="scroll"><table><thead><tr><th>任务名称</th><th>状态</th><th>采集方式</th><th>评论数</th><th>操作</th></tr></thead><tbody>${list.slice().reverse().map(t=>`<tr><td><div class="task-cell">${taskArt(t,tile(sourceURL(t)?'Globe':'Database'))}<div class="grow"><button class="bare folder-title" onclick="taskData(${t.id})"><span class="ellipsis">${esc(t.name)}</span></button><small>${t.capture?.thread?.bvid?'B 站视频':t.capture?.thread?'B 站动态':esc(t.type)}</small>${sourceLine(t)}</div></div></td><td>${statusBadge(t)}</td><td>${t.freq}</td><td>${N(s.db.filter(r=>r.src===t.id&&!r.bin).length)}</td><td>${t.capture?B('采集结果','',`showResults(${t.id})`,'link'):B('查看数据','',`taskData(${t.id})`,'link')}${t.type!=='网页'?'':ib(t.status==='监控中'?'Pause':t.status==='已暂停'?'Play':'RefreshCw',`runTask(${t.id})`,t.status==='监控中'?'暂停':t.status==='已暂停'?'恢复':'再次采集')}${ib('Ellipsis',`taskInfo(${t.id})`,'任务详情')}</td></tr>`).join('')}</tbody></table></div>` : empty('没有符合条件的任务'), '', 'compact')) + `<div class="sub">网页任务在应用运行且工作区打开时更新。导入同一文件或来源可增量更新。</div>`
}

let resultId = -1, resultFilter = '全部', resultPage = 0

function showResults(id) {
    resultId = id
    resultFilter = '全部'
    resultPage = 0
    go(1, 5)
}

function latestCapture() {
    return s?.tasks.filter(t => t.capture).sort((a,b) => b.capture.at.localeCompare(a.capture.at))[0]
}

function recentResult() {
    const task = latestCapture()
    if (!task) return ''
    const c = task.capture
    return `<button class="result-link" onclick="showResults(${task.id})">
        ${taskArt(task,tile('CloudDownload'))}<span class="grow ellipsis"><b>最近采集　${esc(task.name)}</b>
        <small>${esc(c.at.slice(0,16).replace('T',' '))}　·　采集 ${N(c.count)} 条　·　新增 ${N(c.added)} 条${c.thread?.bvid?'　·　B 站视频评论':c.thread?'　·　B 站动态评论':''}</small></span>
        查看采集结果 ${I('ArrowRight')}</button>`
}

function resultRows(task) {
    const ids = new Set(task.capture.ids)
    return s.db.filter(r => r.src === task.id && ids.has(r.id) && !r.bin)
        .sort((a,b) => (b.like??-1) - (a.like??-1))
}

function analyzeResult(id) {
    src = id
    focusIds=null
    followLatest=true
    go(4)
}

function resultView(t) {
    const c = t.capture, a = resultRows(t), web = !!c.thread
    const date = esc(c.at.slice(0,19).replace('T',' '))
    const stat = (label,value,help) => `<div><span>${label}</span><strong>${value}</strong><small>${help}</small></div>`
    const controls = B('任务列表','PanelLeft','go(1)') +
        (t.type==='网页' ? B('再次采集','RefreshCw',`runTask(${t.id},true)`,'','id="runAgain"') : '') +
        (a.length ? B('分析本次样本','ChartColumnBig',`analyzeResult(${t.id})`,'primary') : '')
    const notice = web ? (scanSummary(c.rootScan)+
        autoSummary(c.videoPage)+(c.localRoots?`文件补充 ${c.localRoots} 条。 `:'')+(c.expansion ?
        `读取 ${N(c.expansion.pages)} 页公开回复${c.expansion.limited?'（已达本次读取上限）':''}。${esc(c.expansion.warning||"")}仅在可见候选中抽样，不能代表全部评论。` :
        '未额外展开楼中楼，仅代表可见候选。')) : t.type==='网页' ? '仅从本次网页匹配到的非空正文中取样。' : '本批样本来自导入文件。'
    const metrics = stat('实际采集',N(c.count),`新增 ${N(c.added)} · 更新 ${N(c.updated)}`) +
        (web ? stat('一级评论',N(c.count-c.replies),'本批选中') + stat('楼中楼',N(c.replies),c.expansion?'抽中回复':'随附回复') +
            stat('平台显示总数',c.total==null?'—':N(c.total),'采集时接口返回') :
            stat('已有记录',N(c.count-c.added),'含更新记录') + stat('任务累计',N(s.db.filter(r=>r.src===t.id&&!r.bin).length),'不含回收站'))
    const options = web || c.replies ? ['全部','一级评论','楼中楼'] : ['全部']
    if (a.some(r=>r.copies>1)) options.push('已合并')
    if (!options.includes(resultFilter)) resultFilter='全部'
    const filtered = a.filter(r => resultFilter==='已合并' ? r.copies>1 : resultFilter==='全部' || r.reply===(resultFilter==='楼中楼'))
    resultPage = Math.min(resultPage, Math.floor(Math.max(0,filtered.length-1)/20))
    const start = resultPage*20
    const filter = `<div class="seg">${options.map(label=>B(label,'',`resultFilter='${label}';resultPage=0;render()`,label===resultFilter?'ghost on':'ghost')).join('')}</div>`
    const list = filtered.slice(start,start+20).map(r => `<button class="sample-row" onclick="detail(${r.id})">
        <span class="grow"><span class="sample-body">${esc(r.text.slice(0,250))}${r.text.length>250?'…':''}</span>
        <small>${web||c.replies?(r.reply?'楼中楼':'一级评论')+'　·　':''}${esc(r.stamp)}</small></span>
        ${supportBadge(r)}
        ${r.like==null?'':`<span class="sample-likes">${I('ThumbsUp',14)} ${N(r.like)}</span>`}${I('ChevronRight',15)}</button>`).join('')
    const pages = filtered.length>20?`<div class="tools">${start?B('上一页','','resultPage--;render()'):''} ${start+1} – ${Math.min(start+20,filtered.length)} / ${N(filtered.length)} ${start+20<filtered.length?B('下一页','','resultPage++;render()'):''}</div>`:''
    const log = s.logs.find(l=>l.task===t.id)
    return header('采集结果',controls) +
        `<section class="panel result-summary"><div class="flex">${taskArt(t,tile(web?'MessagesSquare':'CloudDownload'))}
        <div class="grow ellipsis"><h2 class="ellipsis">${esc(t.name)}</h2>
        <small class="ellipsis">${c.thread?.bvid?'B 站视频 · '+esc(c.thread.title):sourceURL(t)?'采集来源':esc(t.url)}</small>${sourceLine(t)}</div>
        <span class="sub">上次成功　${date}</span></div>
        <div class="workspace-path"><span class="ellipsis" title="${esc(s.path)}">${esc(s.path)}</span>${B('打开文件夹','FolderOpen',`rpc('openFolder')`,'link')}</div>
        ${t.type==='网页'?`<div class="tools monitor-row">${B('长线监测','Radio',`monitorDialog(${t.id})`,'link','id="monitor"')}<small>${esc(nextRun(t))}</small></div>`:''}
        <div class="result-stats">${metrics}</div>
        <div class="sample-summary">${samplingSummary(c.sample,c.count)}
            ${t.type==='网页'?`<div class="stack">${fillCapacity(c.sample)?B('改用数量优先','',`adjustSample(${t.id},true)`,'primary'):''}${c.thread?.bvid && c.sample?.rootPct!==0?B('登录并自动采集','MessagesSquare',`connectBili(${t.id})`,'link','id="pageRead"')+rememberOption()+(account.saved||account.current?B('清除本地登录','','clearBili()','link'):''):''}${B('调整采样','SlidersHorizontal',`adjustSample(${t.id})`,'link')}</div>`:''}</div>
        <div class="sub">${notice}${a.length!==c.count?` 当前可见 ${N(a.length)} 条，已排除移入回收站或删除的记录。`:''}</div>
        <div class="quota-line" id="autoStatus" role="status"></div>
        ${c.thread?.bvid && c.sample?.availableRoots<c.sample?.targetRoots?`<div class="quota-note">一级候选还差 ${N(c.sample.targetRoots-c.sample.availableRoots)} 条。平台总数包含楼中楼。${!c.sample.widen?"请启用自动翻页。":!c.videoPage || c.videoPage.reason==="需要登录"?"游客范围有限，可登录后自动翻页。":"已按本次可见范围抽样。"}</div>`:''}
        ${log?.msg.startsWith('采集失败')?`<p class="warn">${esc(log.msg)}，保留上次结果。</p>`:''}</section>` +
        panel(web?'评论原文 · 按点赞排序':'采集原文',(list||empty('没有可见的记录'))+pages,
            `<div class="tools">${options.length>1?filter:''}${B('任务全部数据','ArrowRight',`taskData(${t.id})`,'link')}</div>`,'sample-list')
}

function sampleControls(sample = {}, allowReplies = true) {
    return `<div class="sample-controls">
        <label>采集数量（去重后）<input type="number" min="1" max="20000" step="1" id="sampleSize"
            value="${sample.limit??''}" placeholder="留空取全部" oninput="samplingChanged()"></label>
        <label>采样方式${select('sampleMode',[['random','随机抽样'],['order','按来源顺序']],sample.mode||'random','samplingChanged()','采样方式')}</label>
        ${ratioControls(sample,allowReplies)}
        <small>先合并高度相似的评论，每组只占一个名额。重复表达会适度增加风向权重。</small>
    </div>`
}

function ratioControls(sample,allowReplies) {
    const pct = sample.rootPct??50
    return `<div class="layer-settings">
        <div class="between"><label class="line"><input id="stratify" type="checkbox" ${allowReplies&&sample.rootPct!==null?'checked':''} onchange="ratioChanged()">按评论层级分配</label>
        <b id="ratioText"></b></div>
        <div class="layer-inputs">
            <div class="tools">
                <label>一级评论 %<input id="rootPct" type="number" min="0" max="100" step="1" value="${pct}" oninput="ratioChanged()"></label>
                <input aria-label="一级评论百分比" type="range" min="0" max="100" id="share" value="${pct}" oninput="$('rootPct').value=this.value;ratioChanged()">
                <label>楼中楼 %<input id="replyPct" type="number" min="0" max="100" step="1" value="${100-pct}" oninput="ratioChanged(true)"></label>
            </div>
            <label class="line">候选不足时 ${select('fillQuota',[[1,'数量优先，用另一层补足'],[0,'比例优先，减少总数']],sample.fill===false?0:1,'samplingChanged()','候选不足时')}</label>
        </div>
    </div>` + (allowReplies?`<div class="root-options">
        <div class="tools"><label class="line"><input type="checkbox" id="widenRoots" ${sample.widen===false?'':'checked'} onchange="samplingChanged()">扩展一级评论（自动翻页）</label>
        <label class="line"><input type="checkbox" id="sampleExpand" ${sample.expand===false?'':'checked'} onchange="samplingChanged()">展开公开回复</label></div>
        <div class="tools">${B('补充一级评论','Upload','chooseRoots()','link')}
        <span class="sub grow ellipsis" id="rootFile" data-path="${esc(sample.supplement||'')}">${esc(sample.supplement||'同一评论区的 CSV / JSON，须含评论编号')}</span>
        ${ib('X','setRootsFile()','移除补充文件')}</div>
    </div>`:'')
}

function isBiliSource() {
    const form=$('taskForm')
    return form ? form.dataset.mode==='2' && form.dataset.bili==='true' : !!$('sampleExpand')
}

function setRootsFile(path='') {
    const el=$('rootFile')
    if(!el) return
    el.dataset.path=path
    el.title=path
    el.textContent=path||'同一评论区的 CSV / JSON，须含评论编号'
    samplingChanged()
}
async function chooseRoots() {
    const path=await rpc('chooseRoots')
    if(path) setRootsFile(path)
}
function ratioChanged(fromReply=false) {
    if(fromReply && $('replyPct').value!=='') $('rootPct').value=100-Number($('replyPct').value)
    const pct=Number($('rootPct').value)
    if(!fromReply) $('replyPct').value=100-pct
    $('share').value=pct
    samplingChanged()
}

function ratioHint() {
    const n=Number($('sampleSize').value), pct=Number($('rootPct').value)
    const roots=Math.round(n*pct/100)
    $('fillQuota').disabled=pct===0 || pct===100
    if ($('sampleExpand')) {
        $('sampleExpand').disabled=$('stratify').checked && pct===100
        $('widenRoots').disabled=$('stratify').checked && pct===0
    }
    $('ratioText').textContent=$('stratify').checked && pct>=0 && pct<=100 ?
        (n>0 && Number.isInteger(n)?`目标 一级 ${roots} · 楼中楼 ${n-roots}`:`一级 ${pct}% · 楼中楼 ${100-pct}%`):'混合抽样'
}

function samplingChanged() {
    ratioHint()
    if ($('taskForm')) resetWebPreview()
}

function samplingParams() {
    const input = $('sampleSize')
    if (!input.checkValidity()) throw Error('采集数量请输入 1 到 20,000 的整数，或留空。')
    const form=$('taskForm'), bili=isBiliSource()
    const split=(bili || (form && form.dataset.mode!=='2')) && $('stratify').checked
    const pct=split?Number($('rootPct').value):null
    if(split && ['rootPct','replyPct'].some(k=>!$(k).checkValidity() || $(k).value==='')) throw Error('占比请填写 0 至 100 的整数。')
    return {limit:input.value===''?null:Number(input.value),mode:$('sampleMode').value,
        rootPct:pct,fill:split && $('fillQuota').value==='1',
        widen:bili && pct!==0 && $('widenRoots').checked,
        expand:bili && pct!==100 && $('sampleExpand').checked,
        supplement:bili && pct!==0 ? $('rootFile').dataset.path : ''}
}

function fillCapacity(x) {
    if (!x || x.fill || !(x.rootPct>0 && x.rootPct<100)) return 0
    const cap=Math.min(x.limit??x.unique, x.availableRoots+x.availableReplies)
    return cap>x.selectedRoots+x.selectedReplies ? cap : 0
}

function quotaSummary(x) {
    if(x.rootPct==null) return ''
    const n=x.selectedRoots+x.selectedReplies
    const actual=n ? +(100*x.selectedRoots/n).toFixed(1) : 0
    const cap=fillCapacity(x)
    const mixed=x.rootPct>0 && x.rootPct<100
    let reason=''
    if(cap) reason=`按比例缩减到 ${N(n)} 条。改用数量优先，本批最多可选 ${N(cap)} 条。`
    else if(mixed && x.fill && (x.selectedRoots>x.targetRoots || x.selectedReplies>x.targetReplies))
        reason='已用另一层补足，样本比例发生变化。'
    else if (mixed && x.fill && x.limit>n) reason='两层可用候选均已用完。'
    else if (!mixed && x.limit>n) reason='仅采指定层级，不从另一层补足。'
    return `<div class="quota-line">目标一级 ${x.rootPct}% · 楼中楼 ${100-x.rootPct}%　${mixed?(x.fill?'数量优先':'比例优先'):'单层采集'}</div>
        <div class="quota-detail">一级可选 ${N(x.availableRoots)} / 目标 ${N(x.targetRoots)}　楼中楼可选 ${N(x.availableReplies)} / 目标 ${N(x.targetReplies)}
        <br><b>实际一级 ${N(x.selectedRoots)} 条（${actual}%） · 楼中楼 ${N(x.selectedReplies)} 条（${+(100-actual).toFixed(1)}%）</b></div>
        ${reason?`<div>${reason}</div>`:''}`
}

function autoSummary(scan) {
    if (!scan) return ''
    return `自动翻页${scan.pages!=null?' '+scan.pages+' 批':''}，另获一级 ${N(scan.roots)} 条、回复 ${N(scan.replies)} 条。${scan.reason?esc(scan.reason)+'。':''} `
}

function scanSummary(scan) {
    if (!scan) return ''
    const notes=[]
    if(scan.emptyPages) notes.push(`${scan.emptyPages} 页为空`)
    if(scan.repeatPages) notes.push(`${scan.repeatPages} 页重复或页码不符`)
    if(scan.limited) notes.push('已达读取上限')
    if(scan.checks) notes.push(`首页 ${scan.initial} 条，后续新增 ${scan.online-scan.initial} 条`)
    return `一级评论已查 ${scan.pages} 页${notes.length?'（'+notes.join('，')+'）':''}，可见 ${scan.online} 条。 `
}

function samplingSummary(sample, count) {
    if (!sample) return ''
    const {raw, unique, limit, mode, merged} = sample
    const title = limit==null ? (sample.rootPct==null?'全部取样':'按比例尽量多取') : (mode==='random'?'随机抽样':'按来源顺序')+' · 目标 '+N(limit)+' 条'
    return `<div class="sampling-info">
        <b>${title}</b>　候选 ${N(raw)} 条 → 去重后 ${N(unique)} 组 → 选中 ${N(count)} 组
        ${merged ? '　·　选中组另含 '+N(merged)+' 条相似原评' : ''}
        ${quotaSummary(sample)}
        ${limit>count?`<div class="quota-note">距目标还差 ${N(limit-count)} 条。仅保存实际选中的评论。</div>`:''}
    </div>`
}

function adjustSample(id, preferCount=false) {
    const task = s.tasks[id]
    modal('调整采样', `<div class="form"><b>${esc(task.name)}</b>
        ${sampleControls(preferCount?{...task.capture.sample,fill:true}:task.capture.sample,!!task.capture.thread)}
        ${preferCount?'<div class="quota-note">已选择数量优先。重新采集时会尽量补足，实际比例和可见数量可能变化。</div>':''}
        <p class="sub">重新读取当前来源并抽样，历史记录仍保留在任务全部数据中。随机抽样只覆盖本次来源实际返回的评论。</p>
        <div class="warn"></div></div>${actions('重新采集',`resample(${id})`)}`)
    ratioHint()
}

function resample(id) {
    let sampling
    try { sampling=samplingParams() } catch(e) { return failure(e.message) }
    return runTask(id,true,sampling)
}

function supportBadge(r) {
    return r.copies>1 ? pill(`同组 ${N(r.copies)} 条 · 权重 ${r.weight}`) : ''
}

async function loadEvidence(id) {
    const node = $('evidence')
    if (!node || node.childElementCount) return
    const rows = await rpc('similar',{id})
    if (!node.isConnected) return
    let index=0
    function more() {
        for(const row of rows.slice(index,index+20)) {
            const el=document.createElement('div')
            el.className='box'
            el.innerHTML=`<p class="quote">${esc(row.text)}</p><small>${esc(row.at?.slice(0,16).replace('T',' ')||'时间未知')} · ${row.like??'—'} 赞</small>`
            node.append(el)
        }
        index+=20
        if(index<rows.length) {
            const next=document.createElement('button')
            next.textContent='查看更多'
            next.onclick=()=>{next.remove();more()}
            node.append(next)
        }
    }
    more()
}

const periods = [[0,'单次采集'],[30,'每 30 分钟'],[60,'每小时'],[360,'每 6 小时'],[1440,'每天']]

function nextRun(t) {
    if (!t.minutes) return '未开启定时采集'
    if (t.paused) return '监控已暂停'
    const next = t.due*1000
    return t.freq+' · '+(next<=Date.now()?'等待执行':'下次 '+new Date(next).toLocaleString('zh-CN',{hour12:false}))
}

function monitorDialog(id) {
    const t = s.tasks[id]
    const runs = s.observations.filter(r=>r.task===id)
    const history = runs.map((r,i)=>{
        const prev = runs.slice(i+1).find(x=>!x.error)
        const delta = r.total!=null && prev?.total!=null ? r.total-prev.total : null
        const total = r.total==null?'—':N(r.total)+(delta==null?'':` (${delta>0?'+':''}${delta})`)
        return `<tr><td>${esc(r.at.slice(0,19).replace('T',' '))}<small>${esc(r.origin)}${r.missed?' · 错过 '+r.missed+' 轮':''}</small></td>`+
            (r.error?`<td colspan="3" class="warn">采集失败 · ${esc(r.error)}</td>`:
            `<td>${total}</td><td>${r.roots} / ${r.replies}</td><td>${r.added} / ${r.updated}</td>`)+`</tr>`
    }).join('')
    modal('长线监测', `<div class="stack">
        <b>${esc(t.name)}</b>
        <div class="tools">${statusBadge(t)}<span>${esc(nextRun(t))}</span>
        ${t.minutes?B(t.paused?'恢复':'暂停',t.paused?'Play':'Pause',`runTask(${id})`,'link'):''}</div>
        <label>采集周期　${select('interval',periods,t.minutes,'','采集周期')}</label>
        <small>仅在应用运行且当前工作区打开时执行，可最小化到托盘。错过多个周期后补查一次。保存周期后重新计时。${t.capture.thread?.bvid?'定时采集可复用本地登录。登录过期时会暂停已依赖登录的任务。':''}</small>
        <h3>运行对比</h3>
        ${history?`<div class="scroll"><table><thead><tr><th>时间 / 方式</th><th>平台总数 (变化)</th><th>一级 / 回复</th><th>新增 / 更新</th></tr></thead><tbody>${history}</tbody></table></div>`:'<small>下次运行后显示对比，旧记录请在任务时间线查看。</small>'}
        <small>显示工作区最近 100 次运行中本任务的记录。平台总数与上次成功对比，新增指首次入库，随机抽样可能抽中历史评论。</small>
    </div>${actions('保存周期',`mutate('interval',[${id}],+$('interval').value)`)}`,true)
}
