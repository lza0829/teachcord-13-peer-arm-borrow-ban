import React, { useCallback, useEffect, useState } from 'react'

const PAGES = ["教索屏", "租约门", "录点链", "回放轨", "急停栓", "围栏区", "关节态", "传感册", "教索核"]
const LIST_MAP = {
  录点链: '录点链',
  回放轨: '回放轨',
  急停栓: '急停栓',
  围栏区: '围栏区',
  关节态: '关节态',
  传感册: '传感册',
  教索核: null,
  教索屏: null,
  租约门: null,
}

async function api(path, opts) {
  const r = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  })
  if (!r.ok) throw new Error(await r.text())
  return r.json()
}

function 回执文案(path, r) {
  if (!r || typeof r !== 'object') return String(r)
  if (r.ok === false) return `未成：${r.错码 || '未知原因'}`
  if (path.includes('清场归零')) return `已清场。急停${r.急停 || '松'}，围栏 ${r.围栏 ?? '—'} 区开着。租约切口已同步复位。`
  if (path.includes('灌一撮录点')) {
    const rows = r.行 || []
    const list = rows.map((x) => `${x.点号}（序 ${x.序}）`).join('、')
    return `已灌录点 ${rows.length} 条${list ? '：' + list : '。'}`
  }
  if (path.includes('开回放')) return `已开回放。轨号 ${r.轨号 || '—'}，进度序 ${r.进度序 ?? '—'}。`
  if (path.includes('扳急停')) return `急停已扳。打断回放轨 ${r.打断轨 ?? 0} 条。`
  if (path.includes('松急停')) return `急停已松。`
  if (path.includes('半截录点')) return r.半截脏 ? '已打半截录点脏标，教索核会未齐。' : '半截录点已执行。'
  return '操作完成。'
}

function 租约回执文案(path, r) {
  if (!r || typeof r !== 'object') return String(r)
  if (path.includes('揭证复测')) {
    const 揭 = r.揭证 || {}
    const 撞 = r.复测对撞 || {}
    return `揭证：${揭.租约证有无 || '无'}（通道 ${揭.通道 || '—'}，核证 ${揭.核证 || '—'}）。复测双租：${
      撞.ok ? '意外成功（口径被破坏）' : `被拒［${撞.租斥号 || 撞.错码}｜臂号 ${撞.臂号}］${撞.文案 || ''}`
    }`
  }
  if (path.includes('邻臂对照')) {
    return `邻臂对照：跨臂验票 ${r.对照?.length || 0} 次，串票全部拦截=${r.串票全部拦截 ? '是' : '否'}；邻臂承租 ${r.邻臂承租?.ok ? '成功' : '未成'}。`
  }
  if (path.includes('拉起恢复')) {
    const 明细 = (r.回滚 || []).map((x) => `${x.臂号}/${x.原因}`).join('、') || '无'
    return `拉起恢复：回滚 ${r.回滚数 ?? 0} 份（${明细}）；恢复后活租约 ${r.恢复后活租约 ?? '—'}，核证位 ${r.核证位}。`
  }
  if (path.includes('制造半写')) return `已制造半写残留：${r.臂号} ${r.契号}（态=${r.态}，活约=${r.活租约}）。下一步点「拉起恢复」。`
  if (path.includes('制造双通道')) return `已注入双通道并记：${r.契号 || ''}。核证应判错，可点「拉起恢复」失败闭合。`
  if (path.includes('重置态')) return '租约运行态已重置（租契流水保留）。'
  if (path.includes('清场')) return '租约切口已整体清场（含流水），臂册保留。'
  if (r.ok === true) return r.文案 || `承租成功：${r.器号} 持 ${r.契号} 租 ${r.臂号}（${r.证通道}）。`
  return `拒包［${r.租斥号 || r.错码}｜臂号 ${r.臂号 || '—'}］${r.文案 || r.错码 || '未知原因'}`
}

function 证pill类(v) {
  if (v === '有') return 'pill pill-ok'
  if (v === '无') return 'pill pill-bad'
  return 'pill pill-warn'
}
function 态pill类(v) {
  if (v === '承租中') return 'pill pill-ok'
  if (v === '对撞被拒') return 'pill pill-warn'
  return 'pill pill-muted'
}

function 租约核表({ 租核 }) {
  if (!租核) return <p className="hint">租约核加载中…</p>
  return (
    <table className="lease-table">
      <thead>
        <tr><th>臂号</th><th>租约证有无</th><th>甲器态</th><th>乙器态</th></tr>
      </thead>
      <tbody>
        {租核.行.map((r) => (
          <tr key={r.臂号} className={租核.核证位 === '错' ? 'row-bad' : ''}>
            <td><b>{r.臂号}</b>{r.名 ? <span className="arm-name">（{r.名}）</span> : null}</td>
            <td><span className={证pill类(r.租约证有无)}>{r.租约证有无}</span></td>
            <td><span className={态pill类(r.甲器态)}>{r.甲器态}</span></td>
            <td><span className={态pill类(r.乙器态)}>{r.乙器态}</span></td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export default function App() {
  const [page, setPage] = useState('教索屏')
  const [概, set概] = useState(null)
  const [rows, setRows] = useState([])
  const [核, set核] = useState(null)
  const [msg, setMsg] = useState('')
  const [租核, set租核] = useState(null)
  const [流水, set流水] = useState([])

  const refresh = useCallback(async () => {
    const g = await api('/api/情概况')
    set概(g)
    set租核(await api('/api/租约/核'))
    if (page === '教索核') {
      set核(await api('/api/教索核'))
      setRows([])
    } else if (LIST_MAP[page]) {
      setRows(await api('/api/列表/' + LIST_MAP[page]))
      set核(null)
    } else {
      setRows([])
      set核(null)
    }
    if (page === '租约门') {
      const f = await api('/api/租约/流水')
      set流水(f.行 || [])
    }
  }, [page])

  useEffect(() => { refresh().catch((e) => setMsg(String(e))) }, [refresh])

  async function act(path, body) {
    setMsg('')
    try {
      const r = await api(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined })
      setMsg(回执文案(path, r))
      await refresh()
    } catch (e) {
      setMsg(`失败：${e.message || String(e)}`)
    }
  }

  async function 租约call(path, body) {
    setMsg('')
    try {
      const r = await api(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined })
      setMsg(租约回执文案(path, r))
      await refresh()
    } catch (e) {
      setMsg(`失败：${e.message || String(e)}`)
    }
  }

  async function 读证() {
    setMsg('')
    try {
      const r = await api('/api/租约/读证?臂号=' + encodeURIComponent('臂甲'))
      if (r.ok) {
        setMsg(`读租约证：${r.臂号} ${r.契号}；通道=${r.通道}，核证=${r.核证}，摘要=${String(r.证摘要).slice(0, 16)}…`)
      } else {
        setMsg(`读租约证未成［${r.租斥号 || r.错码}］${r.文案 || ''}`)
      }
      await refresh()
    } catch (e) {
      setMsg(`失败：${e.message || String(e)}`)
    }
  }

  async function 导出流水() {
    try {
      const r = await api('/api/租约/流水')
      const blob = new Blob([JSON.stringify(r.行, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = '租契流水.json'
      a.click()
      URL.revokeObjectURL(url)
      setMsg(`已导出租契流水 ${r.行.length} 条（下载 租契流水.json）。`)
    } catch (e) {
      setMsg(`导出失败：${e.message || String(e)}`)
    }
  }

  const cols = rows[0] ? Object.keys(rows[0]) : []

  return (
    <div className="shell">
      <header className="hero">
        <div>
          <p className="eyebrow">机器人示教控制</p>
          <h1>教索</h1>
          <p className="lede">录点成链，回放受急停与围栏约束；示教器租约按臂独占，租约证单通道核证。</p>
        </div>
        <div className="stats">
          <div><b>{概?.录点活 ?? '—'}</b><span>录点活</span></div>
          <div><b>{概?.回放中 ?? '—'}</b><span>回放中</span></div>
          <div className={概?.急停态 === '扳' ? 'danger' : ''}><b>{概?.急停态 ?? '—'}</b><span>急停</span></div>
        </div>
      </header>

      <main className="panel">
        {page === '教索屏' && (
          <section>
            <h2>教索屏</h2>
            <div className="actions">
              <button onClick={() => act('/api/清场归零')}>清场归零</button>
              <button onClick={() => act('/api/灌一撮录点', { 条数: 3 })}>灌一撮录点</button>
              <button onClick={() => act('/api/开回放')}>开回放</button>
              <button className="warn" onClick={() => act('/api/扳急停')}>扳急停</button>
              <button onClick={() => act('/api/松急停')}>松急停</button>
              <button onClick={() => act('/api/半截录点')}>半截录点</button>
              <button className="lease-nav" onClick={() => setPage('租约门')}>打开租约门 →</button>
            </div>
            <p className="hint">先清场灌点，再开回放；急停扳起后回放须停。租约徽与关节态页同按臂号对齐，数字只认后端核证。</p>

            <div className="lease-badge-band">
              <div className="lease-badge-head">
                <h3>租约徽 · 教索租约核</h3>
                <span className={租核?.核证位 === '通过' ? 'ok' : 'bad'}>核证位：{租核?.核证位 ?? '—'}</span>
              </div>
              <div className="badges">
                {租核?.行.map((r) => (
                  <div
                    key={r.臂号}
                    className={`lease-badge ${r.活租约 === 1 && r.租约证有无 === '有' ? 'is-live' : ''} ${租核.核证位 === '错' ? 'is-bad' : ''}`}
                  >
                    <span className="badge-arm">{r.臂号}</span>
                    <b className="badge-num">{r.活租约}</b>
                    <span className="badge-meta">证{r.租约证有无} · {r.持约器 ? `${r.持约器}持约` : '无持约'}</span>
                  </div>
                ))}
              </div>
              <租约核表 租核={租核} />
              <p className="hint">
                列序钉死：臂号 / 租约证有无 / 甲器态 / 乙器态。租约徽禁前端加减；两台示教器同抢同一臂时徽数恒为一，
                败方收固定「租约互斥」文案，租斥号与臂号同屏。
              </p>
            </div>
          </section>
        )}

        {page === '租约门' && (
          <section>
            <h2>示教器租约独占门 <span className="tag">pendant_lease_gate.py</span></h2>
            <p className={租核?.核证位 === '通过' ? 'ok' : 'bad'}>
              租约核证位：{租核?.核证位 ?? '加载中'}　｜　活租约总数：{租核?.活租约总数 ?? '—'}
              {租核?.问题?.length ? `　｜　问题：${租核.问题.map((p) => `${p.臂号 || ''}${p.错码}`).join('、')}` : ''}
            </p>

            <div className="entry-grid">
              <div className="entry-card entry-a">
                <h3>甲器入口（示教器 A）</h3>
                <p className="hint">独立入口 POST /api/租约/甲器承租</p>
                <div className="actions">
                  <button onClick={() => 租约call('/api/租约/甲器承租', { 臂号: '臂甲' })}>甲器承租·臂甲</button>
                  <button onClick={() => 租约call('/api/租约/甲器承租', { 臂号: '臂乙' })}>甲器承租·臂乙（邻臂）</button>
                </div>
              </div>
              <div className="entry-card entry-b">
                <h3>乙器入口（示教器 B）</h3>
                <p className="hint">独立入口 POST /api/租约/乙器承租；同臂双抢收固定租约互斥拒包</p>
                <div className="actions">
                  <button className="warn" onClick={() => 租约call('/api/租约/乙器承租', { 臂号: '臂甲' })}>乙器对撞·臂甲</button>
                  <button onClick={() => 租约call('/api/租约/乙器承租', { 臂号: '臂乙' })}>乙器承租·臂乙</button>
                </div>
              </div>
            </div>

            <div className="actions chain">
              <button onClick={读证}>读租约证（臂甲）</button>
              <button onClick={() => 租约call('/api/租约/揭证复测', { 臂号: '臂甲' })}>揭证复测</button>
              <button onClick={() => 租约call('/api/租约/邻臂对照')}>邻臂对照</button>
              <button className="warn" onClick={() => 租约call('/api/租约/制造半写', { 臂号: '臂甲', 器号: '甲器' })}>制造半写</button>
              <button onClick={() => 租约call('/api/租约/拉起恢复')}>拉起恢复·半写回滚</button>
              <button className="warn" onClick={() => 租约call('/api/租约/制造双通道', { 臂号: '臂甲', 器号: '甲器' })}>制造双通道（负例）</button>
              <button onClick={() => 租约call('/api/租约/重置态')}>重置运行态</button>
              <button onClick={() => 租约call('/api/租约/清场')}>清场租约</button>
              <button onClick={导出流水}>导出租契流水</button>
            </div>

            <租约核表 租核={租核} />

            <h3 className="ledger-title">租契流水（{流水.length} 条，最新在上）</h3>
            <div className="ledger-scroll">
              <table>
                <thead>
                  <tr><th>时</th><th>动作</th><th>臂号</th><th>器号</th><th>契号</th><th>结果</th><th>租斥号</th><th>文案</th></tr>
                </thead>
                <tbody>
                  {[...流水].reverse().map((x, i) => (
                    <tr key={x.流水号 || i}>
                      <td>{x.时 ? new Date(x.时 * 1000).toLocaleTimeString('zh-CN', { hour12: false }) : ''}</td>
                      <td>{x.动作}</td>
                      <td>{x.臂号 || ''}</td>
                      <td>{x.器号 || ''}</td>
                      <td className="mono">{x.契号 || ''}</td>
                      <td>{x.结果}</td>
                      <td className="rej-code">{x.租斥号 || ''}</td>
                      <td className="wrap">{x.文案 || ''}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {page === '教索核' && 核 && (
          <section>
            <h2>教索核</h2>
            <p className={核.核对位 === '通过' ? 'ok' : 'bad'}>核对位：{核.核对位}</p>
            <table>
              <tbody>
                {Object.entries(核).map(([k, v]) => (
                  <tr key={k}><th>{k}</th><td>{String(v)}</td></tr>
                ))}
              </tbody>
            </table>
          </section>
        )}

        {LIST_MAP[page] && (
          <section>
            <h2>{page}</h2>
            <div className="actions">
              {page === '录点链' && <button onClick={() => act('/api/灌一撮录点', { 条数: 3 })}>灌一撮录点</button>}
              {page === '回放轨' && <button onClick={() => act('/api/开回放')}>开回放</button>}
              {page === '急停栓' && (
                <>
                  <button className="warn" onClick={() => act('/api/扳急停')}>扳急停</button>
                  <button onClick={() => act('/api/松急停')}>松急停</button>
                </>
              )}
              {page === '关节态' && <button className="lease-nav" onClick={() => setPage('租约门')}>看租约徽对齐 →</button>}
            </div>
            <table>
              <thead>
                <tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr>
              </thead>
              <tbody>
                {rows.map((row, i) => (
                  <tr key={i}>
                    {cols.map((c) => <td key={c}>{String(row[c])}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}

        {msg && <p className="msg">{msg}</p>}
      </main>

      <nav className="dock">
        {PAGES.map((p) => (
          <button key={p} className={page === p ? 'on' : ''} onClick={() => setPage(p)}>{p}</button>
        ))}
      </nav>
    </div>
  )
}
