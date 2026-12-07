import React, { useCallback, useEffect, useState } from 'react'

const PAGES = ["链眉栏", "目标匣", "符号簿", "重定位笺", "映像本", "段映轨", "装载谱", "链核位", "满表闸"]
const LIST_MAP = {
  目标匣: '目标匣',
  符号簿: '符号簿',
  重定位笺: '重定位笺',
  映像本: '映像本',
  段映轨: '段映轨',
  装载谱: '装载谱',
  链核位: null,
  链眉栏: null,
  满表闸: null,
}

// 07 水位同源条：链眉栏顶部水位与符号簿页、满表闸页共用同一个 ``概`` 对象
// （来自 /api/链况览，后端由 sym_full_gate.水位摘要 一次算出），不另立源。
function WaterBar({ 水 }) {
  const used = 水?.已用 ?? 水?.符定
  const cap = 水?.上限
  const pct = cap ? Math.max(0, Math.min(100, Math.round(((used ?? 0) / cap) * 100))) : 0
  const 态 = 水?.灯态 || (水?.满表 ? '满表仍并' : '可并')
  const cls = 态 === '可并' ? 'ok' : (态 === '满表证残' ? 'torn' : 'full')
  return (
    <div className={`水闸 ${cls}`}>
      <div className="水闸-row">
        <span className="水灯"><i className={`灯 dot-${cls}`} />{态}</span>
        <span className="水数">已用 <b>{used ?? '—'}</b><em>/</em>上限 <b>{cap ?? '—'}</b></span>
        <span className="水号">批号 <b>{水?.批号 || '—'}</b>　满表号 <b>{水?.证号 || '无证'}</b></span>
      </div>
      <div className="水轨" role="progressbar" aria-valuenow={used ?? 0} aria-valuemax={cap ?? 0}>
        <div className="水fill" style={{ width: `${pct}%` }} />
      </div>
      {水?.故障 ? <div className="水fault">闸态故障：{水.故障}（失败闭，需残清或对账处理）</div> : null}
    </div>
  )
}

function 读错(err) {
  let raw = err?.message || String(err || '')
  if (raw.startsWith('Error: ')) raw = raw.slice(7)
  try {
    const j = JSON.parse(raw)
    const d = j.detail
    if (typeof d === 'string') {
      if (d === 'Not Found') return '接口不存在或路径写错了'
      return d
    }
    if (Array.isArray(d) && d[0]?.msg) return d.map((x) => x.msg).join('；')
    if (j.错码) return String(j.错码)
  } catch (_) { /* 非 JSON */ }
  if (/not found/i.test(raw)) return '接口不存在或路径写错了'
  return raw || '请求失败'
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
  if (path.includes('链面清匣')) return '链面已清匣。目标与映像归空，满表闸账同步归位。'
  if (path.includes('纳入目标件')) return `目标件 ${r.件名 || ''} 已入（${r.件号 || ''}）。`
  if (path.includes('归并符号')) return r.满表证
    ? `归并 ${r.归并数 ?? 0} 个符号，恰好封顶，满表证 ${r.满表证.证号}（${r.满表证.批号}）同刻落账。`
    : `归并 ${r.归并数 ?? 0} 个符号。`
  if (path.includes('写重定位')) return `重定位笺 ${r.笺号 || ''} 已写 → ${r.址值 || '—'}`
  if (path.includes('落盘映像')) return `映像 ${r.像号 || ''} 已落，入口 ${r.入口址 || '—'}`
  if (path.includes('钉段映轨')) return `段映轨 ${r.轨号 || ''} 已钉。`
  if (path.includes('抽装载谱')) return `装载谱 ${r.谱号 || ''} 已抽。`
  if (path.includes('打半截链票')) return '已打半截链票，链核位会未齐。'
  if (path.includes('满表装袋')) return `料袋 ${r.袋名} 已铺：已用 ${r.水位?.已用}/${r.水位?.上限}，灯态 ${r.水位?.灯态}，证号 ${r.水位?.证号 || '无证'}。`
  if (path.includes('满表灌满')) return `灌满定符 ${r.灌满数 ?? 0} 个至上限；满表证 ${r.证?.证号 || '—'}（${r.证?.批号 || '—'}）。`
  if (path.includes('废符号')) return `已废符 ${r.废符 || '—'}${r.旧证号 ? `；旧满表证 ${r.旧证号} 已作废、世代推进` : ''}。`
  if (path.includes('满表证半写')) return `已注入半写残证 ${r.残证号 || ''}（残行+截断载荷+残文件），请残清回空。`
  if (path.includes('满表证残清')) return `残清：删残证 ${r.清掉残证 ?? 0}、残文件 ${r.清掉残文件 ?? 0}；回空=${r.回空 ? '是' : '否'}，有效证 ${r.有效证数 ?? 0}。`
  return '操作完成。'
}

const 证链列 = ["证号", "批号", "世代", "已用", "上限", "前证号", "状态", "残因", "件号", "时戳"]

export default function App() {
  const [page, setPage] = useState('链眉栏')
  const [概, set概] = useState(null)
  const [rows, setRows] = useState([])
  const [核, set核] = useState(null)
  const [档, set档] = useState(null)
  const [定符行, set定符行] = useState([])
  const [符选, set符选] = useState('')
  const [msg, setMsg] = useState('')
  const [bad, setBad] = useState(false)

  const refresh = useCallback(async () => {
    const g = await api('/api/链况览')
    set概(g)
    if (page === '链核位') {
      set核(await api('/api/链核位'))
      setRows([])
      set档(null)
    } else if (page === '满表闸') {
      set档(await api('/api/满表证'))
      const all = await api('/api/列表/符号簿')
      set定符行(all.filter((r) => r.态 === '定'))
      setRows([])
      set核(null)
    } else if (LIST_MAP[page]) {
      setRows(await api('/api/列表/' + LIST_MAP[page]))
      set核(null)
      set档(null)
    } else {
      setRows([])
      set核(null)
      set档(null)
    }
  }, [page])

  useEffect(() => {
    refresh()
      .then(() => { setBad(false) })
      .catch((e) => { setBad(true); setMsg(读错(e)) })
  }, [refresh])

  async function act(path, body) {
    setMsg('')
    setBad(false)
    try {
      const r = await api(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined })
      setMsg(回执文案(path, r))
      await refresh()
    } catch (e) {
      setBad(true)
      setMsg(读错(e))
    }
  }

  const cols = rows[0] ? Object.keys(rows[0]) : []

  return (
    <div className="shell">
      <aside className="rail" aria-label="主链导航">
        <div className="rail-brand">
          <div className="mark">链</div>
          <div>
            <div className="brand">链装</div>
            <div className="sub">linkload · 07</div>
          </div>
        </div>
        <nav className="rail-nav">
          {PAGES.map((p) => (
            <button key={p} className={`rail-item${page === p ? ' active' : ''}`} onClick={() => setPage(p)}>
              {p}
            </button>
          ))}
        </nav>
      </aside>

      <div className="stage">
        <header className="top">
          <h1 className="headline">链装</h1>
          <p className="tagline">目标入匣、符号归并、重定位写址、映像落盘；符号簿与映像本同票可核。07 满表闸：容量钉世代锁为唯一权威，满表证同刻落账可翻。</p>
        </header>

        <main className="main">
          <section className="panel">
            <h2>水位 · 同源</h2>
            <div className="stats">
              <div className="stat"><b>{概?.件入 ?? '—'}</b><span>件入</span></div>
              <div className="stat"><b>{概?.符定 ?? '—'}</b><span>符定</span></div>
              <div className="stat"><b>{概?.笺写 ?? '—'}</b><span>笺写</span></div>
              <div className="stat"><b>{概?.像落 ?? '—'}</b><span>像落</span></div>
              <div className="stat"><b>{概?.轨成 ?? '—'}</b><span>轨成</span></div>
              <div className="stat"><b>{概?.谱行 ?? '—'}</b><span>谱行</span></div>
            </div>
            <WaterBar 水={概} />
          </section>

          <section className="panel">
            <h2>{page}</h2>
            <div className="actions">
              <button className="act" onClick={() => act('/api/链面清匣')}>链面清匣</button>
              <button className="act" onClick={() => act('/api/纳入目标件', { 件名: 'boot.o' })}>纳入目标件</button>
              <button className="act" onClick={() => act('/api/归并符号')}>归并符号</button>
              <button className="act" onClick={() => act('/api/写重定位')}>写重定位</button>
              <button className="act" onClick={() => act('/api/落盘映像')}>落盘映像</button>
              <button className="act" onClick={() => act('/api/钉段映轨')}>钉段映轨</button>
              <button className="act" onClick={() => act('/api/抽装载谱')}>抽装载谱</button>
              <button className="act warn" onClick={() => act('/api/打半截链票')}>打半截链票</button>
            </div>
            {msg ? <div className={`msg${bad ? ' bad' : ' ok'}`}>{msg}</div> : null}

            {page === '链核位' && 核 ? (
              <div className="核格">
                <div className="cell">核对位 <strong>{核.核对位}</strong></div>
                <div className="cell">件入 <strong>{核.件入}</strong></div>
                <div className="cell">符定 <strong>{核.符定}</strong></div>
                <div className="cell">像落 <strong>{核.像落}</strong></div>
                <div className="cell">半截脏 <strong>{核.半截脏 ? '是' : '否'}</strong></div>
                <div className="cell">批号 <strong>{核.批号 || '—'}</strong></div>
                <div className="cell">满表证 <strong>{核.满表证有无 ? '有' : '无'}</strong></div>
                <div className="cell">已用 <strong>{核.已用 ?? '—'}</strong></div>
                <div className="cell">上限 <strong>{核.上限 ?? '—'}</strong></div>
                <div className="cell">满表号 <strong>{核.证号 || '无证'}</strong></div>
              </div>
            ) : null}

            {page === '链眉栏' ? (
              <p className="empty">从纳入目标件开始，再归并符号、写重定位、落盘映像；链核位看同票是否齐。顶部水位条与符号簿页同源；切到「满表闸」可装料袋、看满表证、走满表红→废符绿→半写回空→无证再并红。</p>
            ) : null}

            {page === '符号簿' ? <WaterBar 水={概} /> : null}

            {page === '满表闸' ? (
              <div className="gate-page">
                <div className="actions gate-actions">
                  <button className="act" onClick={() => act('/api/满表装袋', { 袋名: 'sym_full_ok' })}>装料袋 sym_full_ok（干净满表）</button>
                  <button className="act" onClick={() => act('/api/满表装袋', { 袋名: 'sym_full_torn' })}>装料袋 sym_full_torn（半写）</button>
                  <button className="act" onClick={() => act('/api/满表灌满')}>灌满定符</button>
                  <select className="符选" value={符选} onChange={(e) => set符选(e.target.value)} aria-label="选择要废的已定符">
                    <option value="">废末符（默认）</option>
                    {定符行.map((r) => <option key={r.符号} value={r.符号}>{r.符号}（{r.态}）</option>)}
                  </select>
                  <button className="act" onClick={() => act('/api/废符号', 符选 ? { 符号: 符选 } : {})}>废所选符</button>
                  <button className="act warn" onClick={() => act('/api/满表证半写')}>打半写残证</button>
                  <button className="act" onClick={() => act('/api/满表证残清')}>残清回空</button>
                  <button className="act primary" onClick={() => act('/api/归并符号')}>归并符号（看红/绿）</button>
                </div>

                <div className="证卡">
                  <h3>满表证 · 可翻（批号 / 已用 / 上限 / 证号）</h3>
                  {档?.最新 ? (
                    <div className="核格">
                      <div className="cell">满表号(证号) <strong className="证号">{档.最新.证号}</strong></div>
                      <div className="cell">批号 <strong>{档.最新.批号}</strong></div>
                      <div className="cell">已用 <strong>{档.最新.已用}</strong></div>
                      <div className="cell">上限 <strong>{档.最新.上限}</strong></div>
                      <div className="cell">世代 <strong>{档.最新.世代}</strong></div>
                      <div className="cell">前证号 <strong>{档.最新.前证号 || '—'}</strong></div>
                      <div className="cell">状态 <strong>{档.最新.状态}</strong></div>
                      <div className="cell">封证件 <strong>{档.最新.件号 || '—'}</strong></div>
                      <div className="cell">时戳 <strong>{档.最新.时戳}</strong></div>
                    </div>
                  ) : (
                    <p className="empty">当前无有效满表证。闸权威是容量钉＋世代锁：已用==上限时，即便无证归并也必红（test_无满表证再并红）。</p>
                  )}
                </div>

                {档?.链?.length ? (
                  <table className="证链表">
                    <thead>
                      <tr>{证链列.map((c) => <th key={c}>{c}</th>)}</tr>
                    </thead>
                    <tbody>
                      {档.链.map((r, i) => (
                        <tr key={r.证号 || i} className={r.状态 === '残' ? 'row-torn' : r.状态 === '作废' ? 'row-void' : ''}>
                          {证链列.map((c) => <td key={c}>{String(r[c] ?? '—')}</td>)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : null}

                <p className="empty">联调顺序：装 sym_full_ok → 归并看红（错码 满表仍并）→ 同屏翻证四要素 → 废符 → 归并转绿并出新证链 → 装 sym_full_torn（或打半写）→ 残清回空 → 无证再并红。</p>
              </div>
            ) : null}

            {LIST_MAP[page] ? (
              rows.length ? (
                <table>
                  <thead>
                    <tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr>
                  </thead>
                  <tbody>
                    {rows.map((r, i) => (
                      <tr key={i}>{cols.map((c) => <td key={c}>{String(r[c])}</td>)}</tr>
                    ))}
                  </tbody>
                </table>
              ) : <p className="empty">尚无行。</p>
            ) : null}
          </section>
        </main>
      </div>
    </div>
  )
}
