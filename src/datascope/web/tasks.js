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
    let list = s.tasks.filter(t => !tab || t.status === ['', '监控中', '已暂停', '已完成'][tab])
    return header('采集任务', B('导入评论', 'Upload', 'importDialog()') + addBtn()) + tabs(['全部任务', '监控中', '已暂停', '已完成', '运行记录']) + (tab === 4 ? panel('任务时间线', logs()) : panel('', list.length ? `<div class="scroll"><table><thead><tr><th>任务名称</th><th>状态</th><th>采集方式</th><th>评论数</th><th>操作</th></tr></thead><tbody>${list.slice().reverse().map(t=>`<tr><td><button class="bare" onclick="taskData(${t.id})">${cover(t.id)}<span style="text-align:left;max-width:220px" class="ellipsis">${esc(t.name)}<small>${t.type}</small></span></button></td><td>${statusBadge(t)}</td><td>${t.freq}</td><td>${N(s.db.filter(r=>r.src===t.id&&!r.bin).length)}</td><td>${B('查看数据','',`taskData(${t.id})`,'link')}${t.type!=='网页'?'':ib(t.status==='监控中'?'Pause':t.status==='已暂停'?'Play':'RefreshCw',`runTask(${t.id})`,t.status==='监控中'?'暂停':t.status==='已暂停'?'恢复':'再次采集')}${ib('Ellipsis',`taskInfo(${t.id})`,'任务详情')}</td></tr>`).join('')}</tbody></table></div>` : empty('没有符合条件的任务'), '', 'compact')) + `<div class="sub">网页任务在应用运行且工作区打开时更新。导入同一文件或来源可增量更新。</div>`
}
