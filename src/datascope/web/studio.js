let chartTypes = ['趋势折线图', '情感环形图', '话题条形图', '关键词云', '评论柱状图'],
    chartNames = ['ChartSpline', 'ChartPie', 'ChartBar', 'ScanText', 'ChartColumnBig'],
    chartName = ''

function preview(a, type) {
    let n = dates();
    if (!a.length) return empty('暂无数据');
    if (type === chartTypes[1]) return ring(a);
    if (type === chartTypes[2]) return bars(topics(a), 'topicDetails');
    if (type === chartTypes[3]) return cloud(a)+cloudLegend();
    return chart(dayLabels(n), [
        ['全部评论', series(a, () => 1, n), col[0]],
        ['正面评论', series(a, r => +(r.e === 0), n), col[1]]
    ], type === chartTypes[4], n > 20)
}

function studio() {
    let a = scoped();
    return header('图表工作室', scope()) + tabs(['制作图表', '已保存图表']) + (tab === 1 ? panel('我的图表', s.charts.map((c, i) => `<div class="row">${tile(chartNames[chartTypes.indexOf(c.type)])}<div class="grow"><b>${esc(c.name)}</b><small>${c.type} · ${c.latest?'最新批次':c.range+' 天'} · ${c.ids?'选定样本':c.src===-1?'全部任务':esc(s.tasks[c.src]?.name||'全部任务')}</small></div>${B('打开','FolderOpen',`openChart(${i})`)}${ib('Trash2',`s.charts.splice(${i},1);persistCharts();render()`,'移除配置')}</div>`).join('') || empty('还没有保存的图表')) : `<div class="cols">${panel(esc(chartName||tool),preview(a,tool),pill(N(a.length)+' 条'))}${panel('图表设置',`<div class="form"><label>图表名称<input id="chartName" placeholder="${tool}" maxlength="48" value="${esc(chartName)}" oninput="chartName=this.value;document.querySelector('.cols h2').textContent=chartName||tool"></label><label>图表类型${select('ctype',chartTypes,tool,'tool=this.value;render()')}</label>${B('保存图表配置','Save','saveChart()','primary','id="saveChart"')}${B('下载图表 HTML','Download','exportChart()')}<small>图表配置可以重新打开，按当前数据重新计算。下载文件为静态快照。</small></div>`)}</div>`)
}

function saveChart() {
    s.charts.unshift({
        name: chartName || tool,
        type: tool,
        src:liveTask()?.id??src,
        range,
        latest:!!liveTask(),
        ids: focusIds
    });
    saveState('charts');
    setTab(1)
}

function openChart(i) {
    let c = s.charts[i];
    chartName = c.name;
    tool = c.type;
    src = c.src;
    range = c.range;
    focusIds = c.ids;
    followLatest = !!c.latest;
    setTab(0)
}

function exportChart() {
    let clone = document.querySelector('.cols .panel').cloneNode(true);
    clone.querySelectorAll('*').forEach(el => el.getAttributeNames().filter(n => n.startsWith('on')).forEach(n => el.removeAttribute(n)));
    saveFile('DataScope-chart.html', '<!doctype html><meta charset="utf-8"><title>DataScope</title><style>' + Array.from(document.styleSheets[0].cssRules, r => r.cssText).join(' ') + 'body{padding:30px;height:auto;overflow:auto}button{cursor:default!important}</style><p>DataScope · 本地数据快照</p>' + clone.outerHTML, 'text/html')
}

function buildReport() {
    let a = scoped();
    if (!a.length) return toast('请先选择非空数据范围');
    let t = topics(a),
        c = count(a, 'e', 4),
        name = src === -1 ? '评论风向分析' : s.tasks[src].name + ' · 风向分析';
    let content = `# ${name}\n\nDataScope · 统计快照 · ${focusIds?'自选样本':liveTask()?'采集批次 '+liveTask().capture.at:day(1-range)+' 至 '+day(0)} · 共 ${N(a.length)} 条\n\n## 情感分布\n\n${c.map((n,i)=>emo[i]+'　'+N(n)+' 条，'+pct(n,a.length)).join('\n')}\n\n## 主要讨论话题\n\n${t.map(([name,n])=>name+'　'+N(n)+' 条，'+pct(n,a.length)).join('\n')}\n\n${weightedReport(a)}\n\n## 分话题原评\n\n${t.slice(0,4).map(([name,n,i])=>name+'\n'+reps(a.filter(r=>r.t===i)).slice(0,2).map(r=>'「'+r.text+'」').join('\n')).join('\n\n')}\n\n## 样本说明\n\n除加权风向外，按样本条数统计。情感及话题来自本地算法或导入标签，结果供复核。`
    s.reports.unshift({
        name,
        content
    });
    saveState('reports');
    go(7);
    selectedReport = 0;
    render()
}

function reports() {
    if (selectedReport < 0) return header('分析报告', scope() + B('生成报告', 'Plus', 'buildReport()', 'primary')) + panel('报告记录', s.reports.map((r, i) => `<div class="row">${tile('FileText')}<div class="grow ellipsis">${esc(r.name)}<small>工作区 · 快照 ${s.reports.length-i}</small></div>${B('查看','Eye',`selectedReport=${i};render()`)}</div>`).join('') || `<div class="empty">${tile('FileText')}<h2>创建第一份评论分析报告</h2><p>基于当前的 ${N(scoped().length)} 条评论，整理情感分布、话题排行和代表原评。</p>${B('生成预览','FileText','buildReport()','primary')}</div>`)
    let r = s.reports[selectedReport];
    return header('报告预览', B('报告列表', 'ArrowLeft', 'selectedReport=-1;render()') + B('打印 / PDF', 'FileText', "rpc('print')") + B('导出 Markdown', 'Download', `saveFile('DataScope-report.md',s.reports[selectedReport].content)`, 'primary')) + `<article class="panel report wide">${esc(r.content).split('\n').map(l=>l.startsWith('# ')?'<h1>'+l.slice(2)+'</h1>':l.startsWith('## ')?'<h2>'+l.slice(3)+'</h2>':'<p>'+l+'</p>').join('')}</article>`
}
const prompts = ['分析评论情感，生成环形图', '比较各话题讨论量，生成条形图', '绘制评论量变化趋势', '生成评论关键词云']
