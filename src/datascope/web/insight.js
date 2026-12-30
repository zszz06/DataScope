let topic = -1,
    opinion = -1,
    metric = '点赞数',
    period = '按日',
    dedup = false

function analysisControls() {
    return scope(false) + B('刷新分析', 'RefreshCw', 'refreshAnalysis(this)', 'primary',
        'id="refreshAnalysis" title="重新读取本地最新成功批次，退出时间筛选或自选范围，不重新采集"')
}

function comments(a) {
    return a.map(r => `<div class="row click" onclick="detail(${r.id})"><div class="grow"><div class="flex wrap">${badge(r.e)}${supportBadge(r)}<span class="sub">${subjects[r.t]||other} · ${time(r)}　${I('ThumbsUp',13)} ${r.like??"—"}</span></div><p style="margin-top:6px;overflow-wrap:anywhere">${esc(r.text)}</p></div>${ib('ChevronRight',`event.stopPropagation();detail(${r.id})`,'查看原文')}</div>`).join('') || empty('该范围暂无评论')
}

function stats() {
    let a = scoped(),
        h = header('基础统计', analysisControls()) + tabs(['统计概览', '高赞排行榜', '相关性分析'])
    if (!a.length) return h + empty('暂无数据')
    if (metric === '点赞数' || tab > 0) a = a.filter(r => r.like !== null)
    if (!a.length) return h + panel('缺少点赞数', '当前选择没有有效点赞数，可切换为评论字数统计。', select('metric', ['点赞数', '评论字数'], metric, 'metric=this.value;setTab(0)'))
    let n = a.length,
        x = a.map(r => r.text.length),
        y = a.map(r => r.like),
        v = (metric === '点赞数' ? y : x).slice().sort((a, b) => a - b),
        avg = sum(v) / n,
        median = (v[Math.floor(n / 2)] + v[Math.floor((n - 1) / 2)]) / 2,
        std = Math.sqrt(sum(v, z => (z - avg) ** 2) / n),
        m = Math.max(1, Math.ceil((v[n - 1] + 1) / 8)),
        bins = idx(8).map(i => v.filter(z => Math.floor(z / m) === i).length)
    if (tab === 1) return h + panel('点赞最高的 10 条评论', comments(a.sort((a, b) => b.like - a.like).slice(0, 10)), B('全部评论', 'ArrowRight', 'drill()', 'link'))
    if (tab === 2) {
        let ax = sum(x) / n,
            ay = sum(y) / n,
            den = Math.sqrt(sum(x, z => (z - ax) ** 2) * sum(y, z => (z - ay) ** 2)),
            r = den ? sum(x, (z, i) => (z - ax) * (y[i] - ay)) / den : NaN,
            max = x.reduce((m, z) => Math.max(m, z), 1),
            high = y.reduce((m, z) => Math.max(m, z), 1)
        return h + panel('评论长度与点赞数', `<div class="box">Pearson 相关系数　<b>${isNaN(r)?'无法计算':r.toFixed(3)}</b>　　有效样本 ${N(n)} 条　　<span class="sub">相关性不代表因果关系</span></div><svg viewBox="0 0 820 305" width="100%">${idx(5).map(i=>`<path d="M48 ${260-i*58}H800" stroke="var(--line)"/><text fill="var(--dim)" text-anchor="end" font-size="11" x="42" y="${264-i*58}">${Math.round(i*high/4)}</text><text x="${48+i*185}" y="280" fill="var(--dim)" font-size="11">${Math.round(max*i/4)}</text>`).join('')}${a.slice(0,1500).map(r=>`<circle data-tip="${r.text.length} 字 · ${r.like} 赞" class="click" onclick="detail(${r.id})" r="4" cx="${48+r.text.length/max*740}" cy="${260-r.like/high*232}" fill="${ec[r.e]}" opacity=".48"/>`).join('')}</svg><div class="sub">横轴为评论字数，纵轴为点赞数。图中最多显示 1,500 个点，点击可查看原文。</div>`)
    }
    return h + `<div class="between"><b>指标分布</b>${select('metric',['点赞数','评论字数'],metric,'metric=this.value;render()')}</div><div class="kpis">${[N(n),avg.toFixed(2),median.toFixed(1),std.toFixed(2)].map((v,i)=>kpi(['样本量','平均值','中位数','总体标准差'][i],['MessagesSquare','Activity','Layers3','ChartSpline'][i],v,i?metric:'条评论',col[i])).join('')}</div><div class="cols">${panel(metric+'分布',chart(idx(8).map(i=>i*m+'+'),[['区间内评论数',bins,col[0]]],true)+`<small>横轴为区间下界，每组跨度 ${m}。</small>`)}${panel('各任务评论数',bars(s.tasks.map(t=>[t.name,a.filter(r=>r.src===t.id).length,t.id]).filter(x=>x[1]).sort((a,b)=>b[1]-a[1]),'taskData'))}</div>`
}

function reps(a) {
    let found = new Set(),
        list = [];
    for (let r of a.slice().sort((x, y) => (x.rank || 99) - (y.rank || 99))) {
        let k = r.t + '-' + r.e;
        if (!found.has(k) && r.text.trim().length >= 5) {
            found.add(k);
            list.push(r)
        }
    }
    return list
}

let cloudMode = 'all'
const cloudLabels = {all:'综合',noun:'话题名词',opinion:'评价词'}

function keywords(a, mode='all') {
    const ignored=new Set(s.cloudIgnore||[])
    const pool=new Map()
    for(const r of a) {
        for(const [word,kind] of Object.entries(r.cloudTerms||{})) {
            if(ignored.has(word) || (mode!=='all' && kind!==mode)) continue
            if(!pool.has(word)) pool.set(word,{word,kind,count:0})
            pool.get(word).count++
        }
    }
    const sorted=[...pool.values()].sort((x,y)=>y.count-x.count || x.word.localeCompare(y.word,'zh'))
    // Prefer recurring words, keeping small samples useful. Reserve room for each class.
    const repeated=sorted.filter(t=>t.count>1)
    const candidates=repeated.length>=12?repeated:sorted
    if(mode!=='all') return candidates.slice(0,32)
    const selected=new Set()
    for(const kind of ['noun','opinion']) {
        for(const item of candidates.filter(t=>t.kind===kind).slice(0,10)) selected.add(item)
    }
    for(const item of candidates) {
        if(selected.size>=32) break
        selected.add(item)
    }
    return candidates.filter(t=>selected.has(t))
}

function keywordPick(word) {
    const rangeIds=new Set(scoped().map(r=>r.id))
    go(2)
    df.ids=rangeIds
    df.q=word
    df.cloudWord=true
    render()
}

function cloudLegend() {
    return `<div class="cloud-legend">${dot('var(--accent)')}话题名词 ${dot('var(--purple)')}评价词</div>`
}

function cloud(a, words=keywords(a)) {
    if(!words.length) return empty('当前范围没有符合条件的词，可扩大样本或调整忽略词')
    const ctx=document.createElement('canvas').getContext('2d')
    const boxes=[], labels=[]
    const top=words[0].count
    const min=words[words.length-1].count
    const family=getComputedStyle(document.body).fontFamily
    // Position large terms first. Measure each label in the actual UI font.
    for(const {word,kind,count} of words) {
        const size=top===min ? (words.length<8?44:28) : 23+Math.round(39*(count-min)/(top-min))
        const weight=count===top?700:600
        ctx.font=`${weight} ${size}px ${family}`
        const width=ctx.measureText(word).width
        const fontSize=Math.min(size,Math.floor(570*size/Math.max(1,width)))
        const w=width*fontSize/size+14,h=fontSize*1.38+3
        for(let step=0;step<1600;step++) {
            const theta=step*2.399963
            const radius=Math.sqrt(step)*5.8
            const x=Math.round(310+Math.cos(theta)*radius*1.65)
            const y=Math.round(185+Math.sin(theta)*radius)
            if(x<w/2 || x>620-w/2 || y<h/2 || y>370-h/2) continue
            if(boxes.some(b=>Math.abs(x-b.x)*2 < w+b.w && Math.abs(y-b.y)*2 < h+b.h)) continue
            boxes.push({x,y,w,h})
            const tip=esc(word)+' · '+cloudLabels[kind]+' · '+N(count)+' 条评论'
            labels.push(`<text role="button" tabindex="0" class="term ${kind}" data-tip="${tip}" aria-label="${tip}" onclick="keywordPick(this.textContent)" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();keywordPick(this.textContent)}" x="${x}" y="${y}" text-anchor="middle" dominant-baseline="central" font-size="${fontSize}" font-weight="${weight}">${esc(word)}</text>`)
            break
        }
    }
    return `<div class="cloud"><svg viewBox="0 0 620 370" role="group" aria-label="关键词云">${labels.join('')}</svg></div>`
}

function editCloudIgnore() {
    modal('话题与词云忽略词',`<div class="form">
        <p class="sub">自动过滤“不是”“这么”等常用词、疑问词及表情代码。下方词表仅作用于当前项目的话题聚类和词云，不改动原评、情感判断或导入的话题标签。</p>
        <label>自定义忽略词<textarea rows="5" id="cloudIgnore" placeholder="用空格、逗号或换行分隔">${esc((s.cloudIgnore||[]).join(' '))}</textarea></label>
        <div class="between"><small>按完整词匹配，清空并保存即可恢复默认。</small>${B('清空','','$(\'cloudIgnore\').value=\'\'','link')}</div>
        <div class="warn" role="status"></div>
    </div>`+actions('保存并更新','saveCloudIgnore()'))
}

async function saveCloudIgnore() {
    const values=$('cloudIgnore').value.toLowerCase().split(/[\s,，、;；]+/).filter(Boolean)
    const value=[...new Set(values)]
    await rpc('save',{key:'cloudIgnore',value})
    topic=opinion=-1
    closePop()
    await sync()
}

function cloudPanel(a) {
    const words=keywords(a,cloudMode)
    const modes=Object.entries(cloudLabels).map(([key,label])=>B(label,'',`cloudMode='${key}';render()`,cloudMode===key?'ghost on':'ghost',`aria-pressed="${key===cloudMode}"`)).join('')
    const controls=`<div class="seg">${modes}</div>`
    const chart=cloud(a,words)+`<div class="cloud-foot">${cloudLegend()}${B('忽略词'+(s.cloudIgnore?.length?' ('+s.cloudIgnore.length+')':''),'SlidersHorizontal','editCloudIgnore()','link')}</div>
        <small>字号表示提到该词的评论数。同一条评论重复提及只计一次。点击词语查看原文。</small>`
    const bars=words.slice(0,10).map(({word,kind,count})=>`<button class="cloud-rank ghost ${kind}" onclick="keywordPick(this.dataset.word)" data-word="${esc(word)}" data-tip="${esc(word)} · ${cloudLabels[kind]} · ${N(count)} 条">
        <span class="ellipsis">${esc(word)}</span><i><b style="width:${100*count/words[0].count}%"></b></i><span>${N(count)}</span></button>`).join('')
    return `<div class="cols word-panels">${panel('关键词云',chart,controls)}${panel('提及评论数',bars||empty('暂无匹配词'),pill(N(a.length)+' 条样本'))}</div>`
}

function insight() {
    let a = scoped(),
        title = header('评论洞察', analysisControls()) + tabs(['舆情概览', '讨论话题', '代表评论', '关键词与词云', '复读识别'])
    if (!a.length) return title + empty('暂无可分析的评论')
    let list = topics(a),
        selTopic = topic === -1 || !list.some(x => x[2] === topic) ? list[0][2] : topic,
        sub = a.filter(r => r.t === selTopic)
    if (tab === 0) return title + opinionPanel(a) + `<div class="equal">${panel('评论情感',ring(a))}${panel('话题热度',bars(list,'topicDetails'))}</div>` + panel('不同话题中的情感占比', `<div class="flex leg">${emo.map((e,i)=>`<span>${dot(ec[i])}${e}</span>`).join('')}</div>${list.map(([name,n,i])=>`<div class="row click" onclick="topicDetails(${i})"><span style="min-width:70px">${name}</span><div class="grow flex" style="gap:2px">${count(a.filter(r=>r.t===i),'e',4).map((v,j)=>v?`<i data-tip="${emo[j]} ${pct(v,n)}" style="background:${ec[j]};flex:${v};height:13px;border-radius:3px"></i>`:'').join('')}</div><span style="min-width:70px;text-align:right">${N(n)} 条</span>${I('ChevronRight',14)}</div>`).join('')}`) + `<small>主题与情感按导入标签或本地算法估算。评论的情绪不等同于对某个观点的支持率。</small>`
    if (tab === 1 || tab === 2) {
        title += '<div class="between"><small>按主题词和评价聚类，优先使用名词命名话题。</small>'+B('忽略词'+(s.cloudIgnore?.length?' ('+s.cloudIgnore.length+')':''),'SlidersHorizontal','editCloudIgnore()','link','id="topicIgnore"')+'</div>'
        let arr = tab === 1 ? sub : a.filter(r => (topic < 0 || r.t === topic) && (opinion < 0 || opinion === r.e))
        return title + `<div class="chips">${tab===2?B('全部话题','','topic=-1;render()',topic===-1?'on':''):''}${list.map(([name,n,i])=>B(name+' '+N(n),'',`topic=${i};render()`,(tab===1?selTopic:topic)===i?'on':'')).join('')}</div>` + (tab === 1 ? `<div class="cols">${panel('话题代表原评',comments(reps(arr).slice(0,3)),B('查看全部原文','ArrowRight',`drill(-1,${selTopic})`,'link'))}${panel('情感分布',ring(arr).replaceAll('drill(','topicDrill('))}</div>` : panel('代表性原评', comments(reps(arr)), select('op', [
            [-1, '全部情感'], ...emo.map((e, i) => [i, e])
        ], opinion, 'opinion=+this.value;render()'))) + `<small>按主题与情感分组，优先选取 TF-IDF 典型原评，筛选后无候选时取组内首条有效文本。展示条数不代表实际占比。</small>`
    }
    if (tab === 3) return title + cloudPanel(a)
    let groups = new Map();
    a.forEach(r => {
        let k = r.text.trim();
        if (!groups.has(k)) groups.set(k, []);
        groups.get(k).push(r)
    })
    const merged=a.filter(r=>r.copies>1).sort((x,y)=>y.copies-x.copies)
    return title + panel('采集时合并的相似评论', merged.length ?
        `<p class="sub">共 ${N(merged.length)} 组，另含 ${N(sum(merged,r=>r.copies-1))} 条相似原评。点击代表评论查看同组原文。</p>${comments(merged.slice(0,20))}` :
        '<p class="sub">本范围内没有合并记录。历史数据和普通文件导入保留原始条数。</p>') + panel('相同文本分组', `<div class="box">原始评论 ${N(a.length)} 条　·　独立文本 ${N(groups.size)} 条　·　重复 ${N(a.length-groups.size)} 条</div>` + Array.from(groups.values()).filter(g => g.length > 1).sort((a, b) => b.length - a.length).slice(0, 12).map(g => `<div class="row"><span class="grow ellipsis">${esc(g[0].text)}</span>${pill(N(g.length)+' 条')}${B('查看原文','',`groupData(${g[0].id})`,'link')}</div>`).join('') + '<small>此处仅比较已保存样本中的完全相同文本，不删除记录。</small>')
}

function topicDrill(e) {
    drill(e, topics(scoped()).some(x => x[2] === topic) ? topic : topics(scoped())[0][2])
}

function groupData(id) {
    let t = s.db.find(r => r.id === id).text;
    let ids = new Set(scoped().filter(r => r.text === t).map(r => r.id));
    go(2);
    df.ids = ids;
    render()
}

function trend() {
    let a = scoped().filter(r => r.d !== null),
        n = dates(),
        labs = dayLabels(n),
        v = series(a, () => 1, n),
        neg = series(a, r => +(r.e === 2), n)
    let h = header('趋势分析', analysisControls()) + tabs(['讨论趋势', '活跃时段', '热点时间线', '历史对比']);
    if (!a.length) return h + empty('暂无记录')
    if (tab === 1) {
        let grid = idx(7).map(() => idx(24).fill(0));
        a.forEach(r => grid[(new Date(reference.today + r.d * 86400000).getUTCDay() + 6) % 7][r.h]++);
        let high = Math.max(...grid.flat())
        return h + panel('评论活跃时段', `<div class="barcells"><span></span>${idx(24).map(i=>`<span>${i%3?'':i+'时'}</span>`).join('')}${grid.map((row,i)=>`<span>周${'一二三四五六日'[i]}</span>`+row.map((c,k)=>`<i data-tip="${k} 时　${c} 条" style="background:var(--blue);opacity:${.05+.95*c/high}"></i>`).join('')).join('')}</div><br><small>按北京时间统计发言次数。颜色越深，评论越集中。</small>`)
    }
    if (tab === 2) return h + panel('讨论高峰', idx(n).sort((i, j) => v[j] - v[i]).filter(i => v[i]).slice(0, 8).map(i => {
        let prev = v.slice(Math.max(0, i - 5), i),
            inc = prev.length === 5 && prev.every(Boolean) && v[i] > sum(prev) / 5 * 1.3,
            r = a.filter(r => r.d === i - n + 1)
        return `<div class="row"><b>${labs[i]}</b>${tile('TrendingUp')}<div class="grow"><h3>${N(v[i])} 条评论　${inc?pill('异常上升','var(--red)'):''}</h3><small>${topics(r).slice(0,3).map(x=>x[0]).join(' · ')}</small></div>${B('查看评论','',`dayData(${i-n+1})`,'link')}</div>`
    }).join('') + '<small>连续 5 天有记录且当日评论量高出此前 5 天均值 30% 时标注异常上升。</small>')
    if (tab === 3) {
        let split = Math.floor(n / 2),
            p = a.filter(r => r.d <= split - n),
            q = a.filter(r => r.d > split - n);
        return h + panel('前后两个时段', `<div class="scroll"><table><thead><tr><th>指标</th><th>${labs[0]} – ${labs[split-1]}</th><th>${labs[split]} – ${labs[n-1]}</th><th>变化</th></tr></thead><tbody><tr><td>评论量</td><td>${p.length}</td><td>${q.length}</td><td>${p.length&&q.length?q.length-p.length:'—'}</td></tr>${emo.map((e,i)=>{let x=count(p,'e',4)[i],y=count(q,'e',4)[i];return `<tr><td>${e}占比</td><td>${pct(x,p.length)}</td><td>${pct(y,q.length)}</td><td>${p.length&&q.length?((y/q.length-x/p.length)*100).toFixed(1)+' 个百分点':'—'}</td></tr>`}).join('')}</tbody></table></div>`)
    }
    let bins = new Map();
    labs.forEach((l, i) => {
        let d = new Date(reference.today + (i - n + 1) * 86400000),
            k = period === '按日' ? l : period === '按月' ? l.slice(0, 2) + '月' : day(i - n + 1 - (d.getUTCDay() + 6) % 7);
        if (!bins.has(k)) bins.set(k, [0, 0]);
        bins.get(k)[0] += v[i];
        bins.get(k)[1] += neg[i]
    })
    return h + panel('评论量与负面评论', chart([...bins.keys()], [
        ['评论量', [...bins.values()].map(x => x[0]), col[0]],
        ['负面评论', [...bins.values()].map(x => x[1]), col[2]]
    ], period !== '按日', true), select('freqshow', ['按日', '按周', '按月'], period, 'period=this.value;render()')) + panel('近期变化', v.slice(-5).reverse().map((x, i) => `<div class="row"><span>${labs[n-i-1]}</span><b class="grow">${x} 条</b><span>${change(x,v[n-i-2])}</span></div>`).join('') + '<small>周一为每周起点。图表显示当前样本内的评论条数，无样本的日期按 0 条展示。</small>')
}

function dayData(d) {
    let ids = new Set(scoped().filter(r => r.d === d).map(r => r.id));
    go(2);
    df.ids = ids;
    render()
}

function weightedBreakdown(a) {
    const emotions = Array(4).fill(0), topicWeights = Array(subjects.length+1).fill(0)
    let total=0, originals=0
    for (const r of a) {
        const w=r.weight??1
        total+=w
        originals+=r.copies??1
        emotions[r.e]+=w
        topicWeights[r.t]+=w
    }
    return {emotions,topicWeights,total,originals}
}

function opinionPanel(a) {
    const {emotions,topicWeights,total,originals}=weightedBreakdown(a)
    const plain=count(a,'e',4)
    const line=(name,n,w,color)=>`<div class="weight-line">
        <span class="ellipsis">${name}</span><span class="sub">${pct(n,a.length)}</span>
        <div class="weight-track"><i style="background:${color};width:${w*100/total}%"></i></div>
        <b>${pct(w,total)}</b></div>`
    const head='<div class="weight-caption sub">左侧为按条数占比，右侧为加权占比</div>'
    const t=topics(a).sort((x,y)=>topicWeights[y[2]]-topicWeights[x[2]])
    return panel('加权风向',`<div class="equal">
        <div><h3>情感分布</h3>${head}${emotions.map((w,i)=>line(emo[i],plain[i],w,ec[i])).join('')}</div>
        <div><h3>主要话题</h3>${head}${t.slice(0,4).map(([name,n,i],k)=>line(name,n,topicWeights[i],col[k])).join('')}</div>
        </div><small>同组原评 1、2、4、8、16 条分别计 1、1.5、2、2.5、3 倍，最高 3 倍。仅调整风向占比，样本量和点赞数不变。权重不代表独立用户数。</small>`,
        pill(N(a.length)+' 条样本 · '+N(originals)+' 条原评'))
}

function weightedReport(a) {
    const {emotions,topicWeights,total,originals}=weightedBreakdown(a)
    return ['## 加权风向', '', `样本 ${a.length} 条，含原评 ${originals} 条。同组原评数每翻倍增加 0.5 倍权重，最高 3 倍。仅对加权占比生效。`,
        '', ...emotions.map((w,i)=>emo[i]+'　'+pct(w,total)), '',
        ...topics(a).sort((x,y)=>topicWeights[y[2]]-topicWeights[x[2]]).map(([name,,i])=>name+'　'+pct(topicWeights[i],total))].join('\n')
}
