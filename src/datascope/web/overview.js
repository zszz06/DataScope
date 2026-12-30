let homeChart = false
const dayLabels = n => idx(n).map(i => day(i - n + 1)),
    dates = () => focusIds || liveTask() ? 60 : range

function change(a, b) {
    let r = (a - b) / b;
    return !b ? '暂无上期数据' : `较上期 <span style="color:var(--${r>=0?'mint':'red'})">${r>=0?'↑':'↓'} ${Math.abs(r*100).toFixed(1)}%</span>`
}

function overview() {
    let a = scoped(),
        b = scoped(1),
        pos = a.filter(r => !r.e),
        oldPos = b.filter(r => !r.e),
        ts = s.tasks.filter(t => t.status === '监控中'),
        y = series(a),
        p = series(a, r => +(r.e === 0)),
        likes = series(a, r => r.like)
    return header('工作区概览', rangeSel() + addBtn()) + recentResult() +
        `<div class="kpis">${kpi('评论总数','MessagesSquare',N(a.length),change(sum(y),b.length),col[0],y,'drill(-1)')}${kpi('累计点赞','ThumbsUp',N(sum(likes)),change(sum(likes),sum(b,r=>r.like)),col[3],likes,'go(3)')}${kpi('正面评论占比','Heart',pct(pos.length,a.length),b.length&&a.length?'较上期 '+(pos.length/a.length>=oldPos.length/b.length?'↑ ':'↓ ')+Math.abs((pos.length/a.length-oldPos.length/b.length)*100).toFixed(1)+' 个百分点':'暂无对照',col[1],p.map((v,i)=>v/(y[i]||1)),'drill(0)')}${kpi('监控中任务','Radio',ts.length,`共 ${s.tasks.length} 个采集任务`,col[2],null,'go(1)')}</div>
<div class="cols">${panel('评论趋势',chart(dayLabels(range),[['新增评论',y,col[0]],['正面评论',p,col[3]]],homeChart),`<div class="seg">${B('','ChartSpline','homeChart=false;render()',homeChart?'ghost':'ghost on','aria-label="折线图"')}${B('','ChartColumnBig','homeChart=true;render()',homeChart?'ghost on':'ghost','aria-label="柱状图"')}</div>`)}${panel('情感分布',ring(a),B('查看洞察','ArrowRight','go(4)','link'))}</div>
<div class="cols">${panel('最近任务',s.tasks.length?`<div>${s.tasks.slice().sort((a,b)=>s.logs.findIndex(l=>l.task===a.id)-s.logs.findIndex(l=>l.task===b.id)).slice(0,4).map(t=>`<div class="row click" onclick="taskData(${t.id})">${taskArt(t,cover(t.id))}<div class="grow ellipsis"><h3 class="ellipsis">${esc(t.name)}</h3><small>${t.type}　·　${t.freq}</small></div><span class="sub">${N(a.filter(r=>r.src===t.id).length)} 条</span>${statusBadge(t)}${I('ChevronRight',15)}</div>`).join('')}</div>`:empty('暂无采集任务'),B('全部任务','ArrowRight','go(1)','link'))}${panel('热门话题',a.length?bars(topics(a).slice(0,6),'topicDetails'):empty('暂无话题'),B('全部话题','ArrowRight','go(4,1)','link'))}</div><div class="muted">数据时段　${day(1-range)} – ${day(0)}　·　无时间记录仅计入总量，不进入趋势图。点击情感或话题查看原文。</div>`
}

function topicDetails(i) {
    go(4, 1);
    topic = i;
    render()
}

function drill(e = -1, t = -1) {
    let ids = liveTask() ? new Set(scoped().map(r=>r.id)) : focusIds,
        range0 = liveTask()?0:dates(),
        task = src;
    go(2);
    df.e = e;
    df.t = t;
    df.src = task;
    df.span = range0;
    df.ids = ids;
    render()
}
