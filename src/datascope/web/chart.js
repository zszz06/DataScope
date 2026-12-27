let graphId = 0

function count(a, key, num) {
    let res = Array(num).fill(0);
    for (let r of a) res[r[key]]++;
    return res
}

function series(a, fn = () => 1, size = range) {
    let y = Array(size).fill(0);
    for (let r of a)
        if (r.d !== null && r.d > -size && r.d <= 0) y[size - 1 + r.d] += fn(r);
    return y
}

function pathLine(v, w, h, m) {
    let pts = v.map((n, i) => [i * w / Math.max(1, v.length - 1), h - n * h / m]);
    return pts.reduce((p, [x, y], i) => {
        if (!i) return `M0 ${y}`;
        let [u, t] = pts[i - 1], z = (u + x) / 2;
        return p + ` C${z} ${t} ${z} ${y} ${x} ${y}`
    }, '')
}

function spark(v, c) {
    let g = 'g' + graphId++,
        m = Math.max(...v, 1),
        l = pathLine(v, 95, 32, m)
    return `<svg class="spark" viewBox="-2 -3 100 41"><defs><linearGradient id="${g}" x2="0" y2="1"><stop stop-color="${c}" stop-opacity=".24"/><stop offset="1" stop-color="${c}" stop-opacity="0"/></linearGradient></defs><path d="${l} V37 H0Z" fill="url(#${g})"/><path d="${l}" fill="none" stroke="${c}" stroke-width="2.2" stroke-linecap="round"/></svg>`
}

function chart(labels, sets, bar = false, wide = false) {
    let width = wide ? 970 : 570,
        h = wide ? 224 : 168,
        top = 12,
        w = width - 57,
        step = w / (labels.length - (bar ? 0 : 1) || 1),
        m = Math.max(1, ...sets.flatMap(s => s[1])),
        unit = 10 ** Math.floor(Math.log10(m / 4)),
        max = Math.ceil(m / (4 * unit)) * 4 * unit
    let content = idx(5).map(i => `<path d="M0 ${h*i/4}h${w}" stroke="var(--line)" stroke-dasharray="4 4"/><text x="-10" y="${h*i/4+4}" text-anchor="end">${+((4-i)*max/4).toFixed(2)}</text>`).join('')
    sets.forEach(([name, v, c], k) => {
        let id = 'a' + graphId++,
            d = pathLine(v, w, h, max)
        content += bar ? v.map((n, i) => `<rect x="${i*step+step*.13+k*step*.74/sets.length}" y="${h-h*n/max}" width="${step*.74/sets.length}" height="${h*n/max}" fill="${c}" rx="3"/>`).join('') : `<defs><linearGradient id="${id}" x2="0" y2="1"><stop stop-color="${c}" stop-opacity=".19"/><stop offset="1" stop-color="${c}" stop-opacity=".01"/></linearGradient></defs><path d="${d}V${h}H0Z" fill="url(#${id})"/><path d="${d}" fill="none" stroke="${c}" stroke-width="2.6" stroke-linecap="round"/>${v.map((n,i)=>`<circle cx="${i*step}" cy="${h-h*n/max}" r="${v.length>20?1:3.1}" stroke="${c}" stroke-width="1.9" fill="var(--card)"/>`).join('')}`
    })
    content += labels.map((l, i) => {
        let x = step * (i + (bar ? .5 : 0)),
            skip = Math.ceil(labels.length / (wide ? 15 : 7));
        return `${i%skip===0&&i<=(labels.length-Math.ceil(skip*.65)-1)||i===labels.length-1?`<text x="${x}" y="${h+24}" text-anchor="middle">${esc(l)}</text>`:''}<rect data-tip="${esc(l)}&#10;${sets.map(([name,v])=>name+'　'+N(v[i])).join('&#10;')}" x="${x-step/2}" y="0" width="${step}" height="${h}" fill="transparent" onmouseover="this.style.fill='#6d96bf12'" onmouseout="this.style.fill='transparent'"/>`
    }).join('')
    return `<div class="flex leg" style="margin-bottom:10px">${sets.map(([t,v,c])=>`<span>${dot(c)}${t}</span>`).join('')}</div><div class="chart"><svg viewBox="0 0 ${width} ${h+46}"><g transform="translate(39 ${top})" font-size="${wide?12:11}" fill="var(--more)">${content}</g></svg></div>`
}

function ring(a) {
    let counts = count(a, 'e', 4),
        acc = 0
    return `<div class="donut"><div class="ring"><svg viewBox="0 0 120 120"><circle cx="60" cy="60" r="50" stroke="var(--line)" stroke-width="14" fill="none"/>${counts.map((n,i)=>{let p=n*100/(a.length||1),k=acc;acc+=p;return n?`<circle data-e="${i}" onclick="drill(${i})" data-tip="${emo[i]} ${N(n)} 条" cx="60" cy="60" r="50" fill="none" stroke="${ec[i]}" pathLength="100" stroke-width="15" stroke-dasharray="${Math.max(.1,p-.5)} 100" stroke-dashoffset="${-k}"/>`:''}).join('')}</svg><div><b class="big">${N(a.length)}</b><small>评论总数</small></div></div><div class="dist">${counts.map((n,i)=>B(`<span class="flex">${dot(ec[i])}${emo[i]}</span><small>${N(n)}</small><b>${pct(n,a.length)}</b>`,'',`drill(${i})`,'ghost')).join('')}</div></div>`
}

function bars(list, fun = '') {
    let m = Math.max(1, ...list.map(l => l[1]));
    return list.map(([t, n, i], k) => `<${fun?'button':'div'} class="hbar bare" ${fun?`onclick="${fun}(${i})"`:''}><span class="rank">${k+1}</span><span class="name ellipsis">${esc(t)}</span><div class="track grow"><i style="width:${n*100/m}%;--tone:${col[k%col.length]}"></i></div><span class="val">${N(n)}</span></${fun?'button':'div'}>`).join('')
}

function topics(a) {
    return count(a, 't', subjects.length + 1).map((n, i) => [subjects[i] || other, n, i]).filter(x => x[1]).sort((a, b) => b[1] - a[1])
}

function kpi(name, icon, val, desc, c, arr, fn) {
    return `<${fn?'button onclick="'+fn+'"':'section'} class="kpi"><div class="flex">${tile(icon,c)}${name}</div><b class="big">${val}</b><small>${desc}</small>${arr?spark(arr,c):''}</${fn?'button':'section'}>`
}

function cover(n) {
    let [a, b, c, d] = [
        ['#1762be', '#92d9fb', '#438fc7', '#15407b'],
        ['#834680', '#ffc899', '#c56b74', '#593c69'],
        ['#4d32ad', '#f1b4ff', '#8257bf', '#351e65'],
        ['#008592', '#bbe7af', '#459989', '#0c515e']
    ][n % 4], id = 'c' + graphId++
    return `<svg class="thumb" viewBox="0 0 128 80"><defs><linearGradient id="${id}" x2="0" y2="1"><stop stop-color="${a}"/><stop offset=".74" stop-color="${b}"/></linearGradient></defs><path fill="url(#${id})" d="M0 0h128v80H0z"/><circle cx="${n%2?86:39}" cy="${n%2?37:29}" r="${n%2?19:17}" fill="#fff7de" opacity=".87"/><path d="M5 25L94 8 58 16zM54 38l70-15-37 11" fill="#fff" opacity=".48"/><path d="M0 54L25 40 41 46 66 21 94 49 115 35 128 42V80H0" fill="${c}"/><path d="M41 46L66 21 79 34 64 28 57 40 54 36" fill="#fff" opacity=".75"/><path d="M0 42L35 57 49 65 74 60 101 51 128 39V80H0" fill="${d}"/><path d="M46 65l41-3-23 7 19 11H49l12-9" fill="${b}" opacity=".85"/>${idx(9).map(i=>`<path transform="translate(${i<4?i*8+3:65+i*7},${i%3*5+34})" fill="${d}" d="M0 0l-3 11h2l-5 10h12L1 11h2z"/>`).join('')}</svg>`
}
