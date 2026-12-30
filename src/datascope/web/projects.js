// Project actions use a fresh inventory and a single-use confirmation ticket.
let projectView = null, recycled = []

const chosenProjects = new Set()

function selectableProjects(group) {
    return taskLibrary.filter(t=>t.type!=='旧工作区' && (group===undefined || group===t.group))
}

function markProjects(box) {
    const folders=box.hasAttribute('data-folder') ? [box.dataset.folder] :
        selectableProjects(box.dataset.group).map(t=>t.folder)
    for(const folder of folders) {
        if(box.checked) chosenProjects.add(folder)
        else chosenProjects.delete(folder)
    }
    refreshSelection()
}

function refreshSelection() {
    for(const box of $$('input[data-folder]')) box.checked=chosenProjects.has(box.dataset.folder)
    for(const box of $$('input[data-project-set]')) {
        const projects=selectableProjects(box.dataset.group)
        const count=projects.filter(t=>chosenProjects.has(t.folder)).length
        box.checked=count>0 && count===projects.length
        box.indeterminate=count>0 && count<projects.length
    }
    for(const el of $$('[data-project-count]')) el.textContent='已选 '+chosenProjects.size+' 个'
    for(const el of $$('[data-batch]')) el.disabled=!chosenProjects.size
}

function projectToolbar() {
    if(!selectableProjects().length) return ''
    queueMicrotask(refreshSelection)
    return `<div class="project-toolbar tools">
        <label class="line"><input type="checkbox" data-project-set onchange="markProjects(this)">全选</label>
        <small data-project-count></small>
        ${B('移动分组','FolderOpen',"batchAction('move')",'push','data-batch="move" disabled')}
        ${B('批量删除','Trash2',"batchAction('delete')",'danger','data-batch="delete" disabled')}</div>`
}

function projectSummary(items) {
    return '<div class="project-files box">'+items.map(p=>`<div class="project-summary">
        <b>${esc(p.name)}</b><small>${esc(p.folder)} · ${N(p.comments)} 条评论 · ${N(p.linked.length)} 个关联文件${p.monitor?' · 监测已启用':''}</small>
        </div>`).join('')+'</div>'
}

async function batchAction(mode) {
    const folders=[...chosenProjects]
    if(!folders.length) return
    projectView=await rpc('projectInfo',{folders})
    if(mode==='move') return editProjects()
    const items=projectView.items
    modal('批量删除项目',`<div class="stack project">
        <b>确认将这 ${items.length} 个项目移入项目回收站？</b>
        ${projectSummary(items)}
        <div>共 ${N(sum(items,p=>p.comments))} 条评论、${N(sum(items,p=>p.charts))} 个图表、${N(sum(items,p=>p.reports))} 份报告和 ${N(sum(items,p=>p.linked.length))} 个关联文件，含采集历史和日志。</div>
        <small>项目监测将停止，可逐个还原。未关联或已修改的文件会保留在原位置。</small></div>
        <div class="actions">${B('取消','','closePop()')}${B('移入项目回收站','Trash2','removeProject(this)','danger','id="confirmProject"')}</div>`,true)
}

function editProjects() {
    const p=projectView
    const groups=[...new Set(taskLibrary.map(t=>t.group).filter(Boolean))]
    const current=p.items?':choose':taskLibrary.find(t=>t.folder===p.folder)?.group
    const options=[['','未分组'],...groups,[':new','＋ 新建分组']]
    if(p.items) options.unshift([':choose','选择目标分组'])
    modal(p.items?'移动分组 · '+p.items.length+' 个项目':'编辑项目',`<div class="stack project">
        ${p.items?projectSummary(p.items):`<label>项目名称<input id="projectName" maxlength="120" value="${esc(p.name)}"></label>`}
        <label>所属分组${select('projectGroup',options,current,"$('newProjectGroup').hidden=this.value!==':new'",'所属分组')}</label>
        <input hidden id="newProjectGroup" aria-label="新分组名称" placeholder="输入新分组名称" maxlength="42">
        <small>重命名保留原文件夹名。更换分组会移动项目目录及其内容，同名文件夹自动加序号。客户端配置保留在原位置。</small>
        </div><div class="actions">${B('取消','','closePop()')}${B(p.items?'确认移动':'保存更改','','saveProjects(this)','primary','id="saveProjects"')}</div>`,true)
}

function saveProjects(button) {
    const params={ticket:projectView.ticket}
    const group=$('projectGroup').value
    if(group===':choose') return failure('请选择目标分组。')
    params.group=group===':new'?$('newProjectGroup').value.trim():group
    if(group===':new' && !params.group) return failure('请填写新分组名称。')
    if(!projectView.items) {
        const name=$('projectName').value.trim()
        if(!name) return failure('项目名称不能为空。')
        if(name!==projectView.name) params.name=name
    }
    return changeProject(button,'editProjects',params,'项目已更新')
}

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
        <div class="tools">${B('编辑名称和分组','','editProjects()','primary','id="editProject"')}
            ${B('打开目录','FolderOpen',"rpc('openFolder',{folder:projectView.folder})")}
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
        chosenProjects.clear()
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
