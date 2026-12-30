const $ = id => document.getElementById(id),
    $$ = s => Array.from(document.querySelectorAll(s)),
    esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    } [c])),
    N = n => n.toLocaleString('en-US'),
    pct = (a, b) => b ? (a * 100 / b).toFixed(1) + '%' : '—',
    sum = (a, f = r => r) => a.reduce((n, r) => n + f(r), 0),
    idx = n => Array.from({
        length: n
    }, (_, i) => i),
    reference = {
        today: 0
    },
    day = d => new Date(reference.today + d * 86400000).toISOString().slice(5, 10).replace('-', '/'),
    pd = n => String(n).padStart(2, '0'),
    time = r => r.stamp
const navs = [
    ['House', '概览'],
    ['CloudDownload', '采集任务'],
    ['Database', '数据中心'],
    ['ChartColumnBig', '基础统计'],
    ['MessagesSquare', '评论洞察'],
    ['ChartSpline', '趋势分析'],
    ['PanelsTopLeft', '图表工作室'],
    ['FileText', '分析报告'],
    ['Sparkles', 'AI 助手'],
    ['Settings', '设置']
]
const col = ['#1478e1', '#1bb397', '#ff896c', '#9975e3', '#edac45', '#4c9aab'],
    emo = ['正面', '中性', '负面', '待判断'],
    ec = ['#1aae95', '#458bf0', '#f47c63', '#a08adc'],
    tones = ['var(--mint)', 'var(--blue)', 'var(--red)', 'var(--purple)'],
    subjects = [],
    other = '其他'
let s = null,
    view = 0,
    tab = 0,
    range = 14,
    src = -1,
    sel = new Set(),
    focusIds = null,
    followLatest = true,
    toastTimer, config = {},
    tool = '趋势折线图',
    aiMsg = '',
    aiType = '',
    selectedReport = -1
const I = (n, z = 17) => `<svg class="ic" width="${z}" height="${z}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[n]||icons.Info}</svg>`,
    B = (t, i, f, c = '', attr = '') => `<button class="${c}" onclick="${f}" ${attr}>${i?I(i):''}${t}</button>`,
    ib = (n, f, t) => B('', n, f, 'icon', `title="${t}" aria-label="${t}"`),
    dot = c => `<i class="dot" style="--tone:${c}"></i>`,
    pill = (t, c = 'var(--accent)') => `<span class="pill" style="--tone:${c}">${t}</span>`,
    tile = (i, c = 'var(--accent)') => `<span class="tile" style="--tone:${c}">${I(i,18)}</span>`,
    badge = e => pill(emo[e], tones[e]),
    panel = (t, body, right = '', cl = '') => `<section class="panel ${cl}">${t?`<div class="title"><h2>${t}</h2>${right}</div>`:''}${body}</section>`,
    empty = t => `<div class="empty">${I('SearchX',28)}${t}</div>`,
    opt = (list, a) => list.map(o => {
        let [v, t] = Array.isArray(o) ? o : [o, o];
        return `<option value="${esc(v)}" ${v==a?'selected':''}>${esc(t)}</option>`
    }).join(''),
    select = (id, list, a, f = '', label = '选项') => `<select id="${id}" aria-label="${label}" onchange="${f}">${opt(list,a)}</select>`,
    tabs = list => `<div class="tabs">${list.map((t,i)=>B(t,'',`setTab(${i})`,'ghost '+(tab===i?'on':''))).join('')}</div>`,
    header = (t, r = '', desc = '') => `<div class="head"><div><h1>${t}</h1>${desc?`<small>${desc}</small>`:''}</div><div class="tools">${r}</div></div>`,
    actions = (t, f) => `<div class="actions">${B('取消','','closePop()')}${B(t,'',f,'primary')}</div>`,
    rangeSel = () => select('range', [
        [7, '近 7 天'],
        [14, '近 14 天'],
        [30, '近 30 天'],
        [60, '近 60 天']
    ], range, 'range=+this.value;render()', '时间范围'),
    srcOpts = () => [
        [-1, '全部任务'], ...s.tasks.map(t => [t.id, t.name])
    ],
    srcSel = () => select('src', srcOpts(), src, 'src=+this.value;render()', '采集任务'),

    addBtn = () => B('新建采集', 'Plus', 'newTask()', 'primary')

// A live analysis resolves the task again after every sync, even if its count is unchanged.
function scopeTask(){
    const task=src>=0?s.tasks[src]:s.tasks.length===1?s.tasks[0]:null
    return task?.capture?task:null
}

function liveTask(){
    return !focusIds && followLatest && view>=3 && view<=8 ? scopeTask() : null
}

function scope(showLatest=true){
    if(focusIds) return pill('自选 '+N(scoped().length)+' 条')+B('清除选择','X','focusIds=null;render()')
    const task=liveTask()
    if(task) return (s.tasks.length>1?srcSel():'')+pill('最新批次 · '+N(scoped().length)+' 条')+
        `<small>采集于 ${esc(task.capture.at.slice(5,19).replace('T',' '))}</small>`+
        B('按时间筛选','SlidersHorizontal','setFollow(false)')
    return srcSel()+rangeSel()+(showLatest && scopeTask()?B('最新批次','RefreshCw','setFollow(true)'):'')
}

function setFollow(on){
    followLatest=on
    topic=opinion=-1
    render()
}

function scoped(prev = 0) {
    const task=liveTask()
    if(task) return prev?[]:resultRows(task)

    let base = s.db.filter(r => !r.bin && (focusIds ? focusIds.has(r.id) : src < 0 || r.src === src));
    if (focusIds) return base;
    return base.filter(r => r.d === null ? !prev : r.d > -range * (prev + 1) && r.d <= -range * prev)
}

function toast(msg) {
    clearTimeout(toastTimer);
    $('toast').textContent = msg;
    toastTimer = setTimeout(() => $('toast').textContent = '', 3000)
}

function closePop() {
    $('pop').close()
}

function modal(t, content, large = false) {
    $('pop').innerHTML = `<div class="title ${large?'large':''}"><h2>${t}</h2>${ib('X','closePop()','关闭')}</div>` + content;
    if (!$('pop').open) $('pop').showModal();
    $('pop').scrollTop = 0
}

function go(v, n = 0) {
    closePop();
    view = v;
    tab = n;
    if (v === 0) {
        src = -1;
        focusIds = null
    }
    if (v === 2) resetData();
    if (v === 4) {
        topic = -1;
        opinion = -1
    }
    if (v === 7) selectedReport = -1;
    render();
    $('main').scrollTop = 0;
    document.body.classList.remove('expanded')
}

function setTab(n) {
    tab = n;
    if (view === 2) {
        sel.clear();
        df.p = 0
    }
    render()
}

function shell() {
    $('top').innerHTML = `${ib('PanelLeft','collapseNav()','折叠 / 展开导航')}<svg class="logo" viewBox="0 0 32 32"><defs><linearGradient id="l" x2=".8" y2="1"><stop stop-color="#27baff"/><stop offset="1" stop-color="#1357c5"/></linearGradient></defs><rect x="1" y="1" width="30" height="30" rx="8" fill="url(#l)"/><path d="M2 25Q16 24 30 4V24Q30 31 21 31H8Z" fill="#1547b2" opacity=".4"/><path d="M9 22v-6m7 6V9m7 13V13" stroke="white" stroke-width="3.3" stroke-linecap="round"/></svg><b class="brand">DataScope</b><button class="search" onclick="searchAll()">${I('Search',15)}<span>搜索任务、评论或功能</span><kbd class="push">Ctrl K</kbd></button><span class="stamp push">本地工作区</span>${ib(document.body.classList.contains('dark')?'Sun':'Moon','themeSwitch()','切换明暗主题')}${ib('Bell','logDialog()','任务通知')}${ib('CircleHelp','help()','使用帮助')}`
    let nav = i => B(`<span class="txt">${navs[i][1]}</span>`, navs[i][0], `go(${i})`, 'nav ' + (view === i ? 'active' : ''), `title="${navs[i][1]}" data-nav="${i}"`)
    $('nav').innerHTML = `<button class="space" onclick="workspace()" title="切换工作区">${tile('FolderOpen')}<div class="grow ellipsis">${esc(s.name)}<small>本地工作区</small></div>${I('ChevronsUpDown',15)}</button>${[0,1,2].map(nav).join('')}<div class="group">数据分析</div>${[3,4,5].map(nav).join('')}<div class="group">创作与导出</div>${[6,7,8].map(nav).join('')}<div class="navfoot">${nav(9)}</div>`
}

function collapseNav() {
    document.body.classList.toggle(innerWidth <= 1080 ? 'expanded' : 'mini')
}

function render() {
    shell();
    $('tip').textContent = '';
    $('main').innerHTML = '<div id="page">' + [overview, taskPage, dataPage, stats, insight, trend, studio, reports, assistant, settings][view]() + '</div>';
    if (view === 2) drawTable();
    if (view === 0 && !s.db.length) $('page').innerHTML = welcome()
}

function searchAll() {
    modal('快速查找', '<input class="wide" id="lookup" placeholder="输入任务名、功能名或评论关键词" oninput="findAll()"><div id="results" style="max-height:50vh;overflow:auto;margin-top:12px"></div>');
    findAll();
    $('lookup').focus()
}

function findAll() {
    let v = $('lookup').value.trim();
    $('results').innerHTML = navs.map(([ico, t], i) => t.includes(v) ? B(t, ico, `go(${i})`, 'ghost wide') : '').join('') + s.tasks.map(t => t.name.includes(v) ? B(esc(t.name), 'Clapperboard', `taskData(${t.id})`, 'ghost wide') : '').join('') + (v ? B('在全部评论中搜索', 'Search', 'queryData()', 'primary wide') : '')
}

function queryData() {
    let v = $('lookup').value;
    go(2);
    df.q = v;
    render()
}
document.addEventListener('keydown', e => {
    if ($('pop').open && $('taskForm')?.getAttribute('aria-busy')==='true') {
        if (e.key==='Escape' || (e.ctrlKey && e.key.toLowerCase()==='k')) e.preventDefault()
        return
    }
    if (e.ctrlKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        searchAll()
    }
    if (view === 2 && e.ctrlKey && e.key.toLowerCase() === 'f' && !$('pop').open) {
        e.preventDefault();
        $('q').focus()
    }
})
document.addEventListener('mousemove', e => {
    let el = e.target.closest('[data-tip]'),
        tip = $('tip');
    if (!el) {
        tip.textContent = '';
        return
    }
    tip.textContent = el.dataset.tip;
    tip.style.left = Math.min(innerWidth - tip.offsetWidth - 12, e.clientX + 15) + 'px';
    tip.style.top = Math.max(5, e.clientY - tip.offsetHeight - 8) + 'px'
})
