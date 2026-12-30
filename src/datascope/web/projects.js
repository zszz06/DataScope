// Project actions use a fresh inventory and a single-use confirmation ticket.
let projectView = null, recycled = []

async function manageProject(index) {
    const folder = taskLibrary[index].folder
    const info = await rpc('projectInfo', {folder})
    projectView = {...info, folder}
    const metric = (title,n) => `<div><b>${N(n)}</b><small>${title}</small></div>`
    modal('管理项目', `<div class="stack project">
        <div><h3>${esc(info.name)}</h3><small class="mono">${esc(info.path)}</small></div>
        <div class="project-counts">${metric('评论记录',info.comments)}${metric('采集记录',info.observations)}${metric('图表',info.charts)}${metric('报告',info.reports)}</div>
        <small>含回收站内的评论，另有 ${N(info.history)} 条历史版本。${info.monitor?'此项目已启用定时监测。':''}</small>
        <div class="box"><b>已关联导出文件 · ${N(info.linked.length)}</b>
        ${fileList(info.linked)||'<small>将图表、报告或数据导出到项目目录即可自动关联。</small>'}</div>
        <div class="tools">${B('打开目录','FolderOpen',"rpc('openFolder',{folder:projectView.folder})")}
            ${B('进入项目','ArrowRight','enterProject()')}</div>
        </div><div class="actions">${B('删除项目','Trash2','confirmProject()','danger','id="deleteProject"')}${B('关闭','','closePop()','push')}</div>`,true)
}

function fileList(names) {
    return names.length ? '<div class="project-files">'+names.map(name=>'<small>'+esc(name)+'</small>').join('')+'</div>' : ''
}

function enterProject() {
    const index=taskLibrary.findIndex(t=>t.folder===projectView.folder)
    if(index<0) return failure('项目已移动，请重新打开项目列表。')
    return switchTask(index)
}

function confirmProject() {
    const p=projectView
    modal('删除项目',`<div class="stack project">
        <div><h3>${esc(p.name)}</h3><small class="mono">${esc(p.path)}</small></div>
        <div class="box">将停止此项目的监测，并移入项目回收站。可在原位置还原。
        <p>${N(p.comments)} 条评论、${N(p.observations)} 条采集记录、全部历史与日志、${N(p.charts)} 个图表、${N(p.reports)} 份报告及 ${N(p.linked.length)} 个关联文件。</p>${fileList(p.linked)}</div>
        ${p.optional.length?`<div><b>同时移入其他图片或文档</b><small>以下文件未关联或已修改，默认保留。</small>
        <div class="project-files">${p.optional.map((f,i)=>`<label class="line"><input class="project-extra" type="checkbox" value="${i}">${esc(f)}</label>`).join('')}</div></div>`:''}
        <small>同组的其他项目、原始导入文件和项目外的导出副本不受影响。</small></div>
        <div class="actions">${B('取消','','closePop()')}${B('移入项目回收站','Trash2','removeProject(this)','danger','id="confirmProject"')}</div>`,true)
}

async function removeProject(button) {
    const files=$$('.project-extra:checked').map(el=>projectView.optional[+el.value])
    await changeProject(button,'removeProject',{ticket:projectView.ticket,files},'项目已移入回收站')
}

async function projectTrash() {
    recycled=await rpc('projectTrash')
    modal('项目回收站',`<div class="project stack">
        <small>已删除项目保留在原任务总目录，仍占用磁盘空间。还原后定时监测保持暂停。</small>
        <div class="project-list">${recycled.map((p,i)=>`<div class="row">
            <div class="grow"><h3>${esc(p.name)}</h3><small>${esc(p.folder)} · ${esc(p.at.slice(0,16).replace('T',' '))}</small>
            <small>${N(p.comments)} 条评论 · ${N(p.charts)} 个图表 · ${N(p.reports)} 份报告 · ${N(p.files.length)} 个文件</small></div>
            ${B('还原','',`restoreProject(this,${i})`,'link','data-restore')}
            ${B('彻底删除','',`confirmPurge(${i})`,'link danger','data-purge')}
            </div>`).join('')||empty('没有已删除的项目')}</div>
        </div><div class="actions">${B('关闭','','closePop()')}</div>`,true)
}

function restoreProject(button,index) {
    return changeProject(button,'restoreProject',{id:recycled[index].id},'项目已还原，监测保持暂停')
}

function confirmPurge(index) {
    const p=recycled[index]
    modal('彻底删除项目',`<div class="stack project">
        <div><h3>${esc(p.name)}</h3><small>${esc(p.folder)}</small></div>
        <div>将永久删除 ${N(p.comments)} 条评论、全部历史和日志、${N(p.charts)} 个图表、${N(p.reports)} 份报告及 ${N(p.files.length)} 个文件。${fileList(p.files)}</div>
        <b class="danger">此操作无法撤销。</b></div>
        <div class="actions">${B('取消','','projectTrash()')}${B('确认彻底删除','Trash2',`changeProject(this,'purgeProject',{id:recycled[${index}].id},'项目已彻底删除')`,'danger','id="purgeProject"')}</div>`)
}

async function changeProject(button,op,params,message) {
    if(button.disabled) return
    button.disabled=true
    try {
        await rpc(op,params)
        projectView=null
        closePop()
        await sync()
        if(s) go(1)
        if(op==='purgeProject') await projectTrash()
        toast(message)
    } catch(error) {
        failure(error.message)
        button.disabled=false
    }
}
