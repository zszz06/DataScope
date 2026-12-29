let df = {}

function resetData() {
    df = {
        p: 0,
        q: '',
        src: -1,
        e: -1,
        t: -1,
        span: 0,
        sort: '最新发表',
        ids: null
    };
    sel.clear()
}
resetData()

function dataPage() {
    return header('数据中心', B('导入', 'Upload', 'importDialog()') + B('导出数据', 'Download', 'exportDialog()', 'primary')) + tabs(['全部评论', '我的星标', '回收站']) + `<div class="panel compact"><div class="tools pad"><input id="q" class="grow" style="min-width:130px" placeholder="搜索评论　Ctrl+F" value="${esc(df.q)}" oninput="fchange('q',this.value)">${select('source',srcOpts(),df.src,"fchange('src',+this.value)",'任务')}${select('emotion',[[-1,'全部情感'],...emo.map((e,i)=>[i,e])],df.e,"fchange('e',+this.value)",'情感')}${select('sort',['最新发表','最早发表','点赞最高'],df.sort,"fchange('sort',this.value)",'排序')}${B('更多筛选','SlidersHorizontal','moreFilter()')}${B('重置','','resetData();render()','link')}</div><div id="table"></div></div><div class="sub">单击原评查看上下文，或勾选多条评论进行联合分析。发表时间以北京时间展示。</div>`
}

function moreFilter() {
    modal('更多筛选', `<div class="form"><label>主题${select('topsel',[[-1,'所有主题'],...[...subjects,other].map((e,i)=>[i,e])],df.t)}</label><label>时间范围${select('dspan',[[7,'近 7 天'],[14,'近 14 天'],[30,'近 30 天'],[60,'近 60 天'],[0,'全部日期']],df.span)}</label></div>${actions('应用',`df.t=+$('topsel').value;fchange('span',+$('dspan').value);closePop()`)}`)
}

function fchange(k, v) {
    if (k==='q') df.cloudWord=false
    df[k] = v;
    sel.clear();
    df.p = 0;
    drawTable()
}

function rows() {
    return s.db.filter(r => (tab === 2 ? r.bin : !tab && !r.bin || tab === 1 && !r.bin && r.star) && (!df.ids || df.ids.has(r.id)) && (df.span === 0 || r.d === null || r.d > -df.span) && (df.src < 0 || r.src === df.src) && (df.e < 0 || r.e === df.e) && (df.t < 0 || r.t === df.t) && (df.cloudWord ? Object.hasOwn(r.cloudTerms,df.q) : r.text.toLowerCase().includes(df.q.trim().toLowerCase()))).sort((a, b) => df.sort === '点赞最高' ? b.like - a.like : (((b.d ?? -99999) - (a.d ?? -99999)) * 1e6 + (b.h - a.h) * 1e4 + b.stamp.localeCompare(a.stamp)) * (df.sort === '最新发表' ? 1 : -1))
}

function drawTable() {
    let a = rows(),
        pages = Math.max(1, Math.ceil(a.length / 12));
    df.p = Math.min(pages - 1, df.p);
    let part = a.slice(df.p * 12, df.p * 12 + 12)
    let bulkBar = sel.size ? pill('已选 ' + N(sel.size)) + B('全选匹配', '', 'selectAll()', 'link') + B('清除', '', 'sel.clear();drawTable()', 'link') + (tab === 2 ? B('恢复', 'Undo2', 'bulk(2)') + B('彻底删除', 'Trash2', 'purge()', 'danger') : B(tab === 1 ? '取消星标' : '星标', 'Star', 'bulk(1)') + B('移入回收站', 'Trash2', 'bulk(2)')) : ''
    $('table').innerHTML = `<div class="tools pad" style="padding-top:0"><span class="sub">共 ${N(a.length)} 条　${df.span>0?'近 '+df.span+' 天 ':''}${df.t>=0?subjects[df.t]||other:''}${df.ids?' · 自选范围':''}</span>${bulkBar}${tab===2?'':B(sel.size?'分析选中评论':'分析筛选结果','ChartSpline','analyzeRows()','push',a.length?'':'disabled')}</div><div class="scroll"><table><thead><tr><th><input id="all" type="checkbox" aria-label="全选当前页"></th><th></th><th>评论内容</th><th>任务</th><th>情感</th><th>点赞</th><th>时间</th></tr></thead><tbody>${part.map(r=>`<tr class="${sel.has(r.id)?'selected':''}"><td><input type="checkbox" ${sel.has(r.id)?'checked':''} aria-label="选择评论" onchange="choose(${r.id},this.checked)"></td><td>${B('','Star',`star(${r.id})`,'bare '+(r.star?'gold':''),'title="切换星标"')}</td><td class="maxtext click" title="${esc(r.text)}" tabindex="0" onclick="detail(${r.id})" onkeydown="if(event.key==='Enter')detail(${r.id})">${supportBadge(r)} ${esc(r.text)}</td><td class="ellipsis" style="max-width:125px">${esc(s.tasks[r.src].name)}</td><td>${badge(r.e)}</td><td>${r.like??"—"}</td><td>${time(r)}</td></tr>`).join('')}</tbody></table></div>${a.length?'':empty('没有匹配的评论')}<div class="pad flex"><span class="sub grow">每页 12 条</span>${B('上一页','ChevronLeft','df.p--;drawTable()','',df.p?'':'disabled')}<span>${df.p+1} / ${N(pages)}</span>${B('下一页','ChevronRight','df.p++;drawTable()','',df.p+1===pages?'disabled':'')}</div>`
    $('all').checked = part.length > 0 && part.every(r => sel.has(r.id));
    $('all').indeterminate = !$('all').checked && part.some(r => sel.has(r.id));
    $('all').onchange = () => {
        part.forEach(r => sel[$('all').checked ? 'add' : 'delete'](r.id));
        drawTable()
    }
}

function choose(id, on) {
    sel[on ? 'add' : 'delete'](id);
    drawTable()
}

function selectAll() {
    sel = new Set(rows().map(r => r.id));
    drawTable()
}

function picked() {
    return rows().filter(r => !sel.size || sel.has(r.id))
}

function analyzeRows() {
    focusIds = new Set(picked().map(r => r.id));
    go(4)
}

function exportDialog() {
    let n = picked().length;
    if (!n) return toast('没有可导出的记录');
    modal('导出评论', `<div class="form"><p>${sel.size?'选中':'匹配'} ${N(n)} 条评论，请选择保存位置。</p>${select('filetype',['CSV','JSON'],'CSV')}</div>${actions('导出','exportRows()')}`)
}

function exportRows() {
    let json = $('filetype').value === 'JSON',
        arr = picked().map(r => ({
            评论: r.text,
            情感: emo[r.e],
            点赞: r.like ?? "",
            主题: subjects[r.t] || other,
            任务: s.tasks[r.src].name,
            时间: r.at || "",
            评论编号: r.external,
            同组原评数: r.copies,
            风向权重: r.weight,
            父评论: r.parent
        }));
    if (!arr.length) return
    let safe = x => '"' + String(x).replace(/^[=+@\-\t\r]/, "'$&").replaceAll('"', '""') + '"'
    saveFile('DataScope.' + (json ? 'json' : 'csv'), json ? JSON.stringify(arr, null, 2) : '\ufeff' + [Object.keys(arr[0]).join(','), ...arr.map(o => Object.values(o).map(safe).join(',')).join('\r\n')].join('\r\n'), json ? 'application/json' : 'text/csv');
    closePop()
}
