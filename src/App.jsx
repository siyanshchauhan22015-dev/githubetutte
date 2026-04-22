import React, { useState, useEffect, useRef, useCallback } from 'react';
import axios from 'axios';
import './App.css';

const API = 'http://127.0.0.1:8001';

const CODE_EXAMPLES = [
  { label: '🧮 Simple Arithmetic', code: 'x = 5\ny = 3\nresult = x + y * 10' },
  { label: '🔀 If / Else Branch', code: 'x = 10\nif (x > 5) {\n  y = x + 1\n} else {\n  y = x - 1\n}' },
  { label: '🔁 While Loop', code: 'i = 0\nsum = 0\nwhile (i < 5) {\n  sum = sum + i\n  i = i + 1\n}' },
  { label: '🖨️ Print Statement', code: 'a = 42\nb = a + 8\nprint(b)' },
  { label: '📐 Multi-Statement', code: 'a = 5\nb = a * 2\nc = b + a - 3\nresult = c / 2' },
  { label: '🔄 For Loop', code: 'sum = 0;\nfor (i = 0; i < 10; i = i + 1) {\n  sum = sum + i\n}\nprint(sum)' },
  { label: '🔗 Logical Operators', code: 'x = 10\ny = 5\nif (x > 3 && y < 8) {\n  result = x + y\n}\nif (x > 20 || y < 3) {\n  result = 0\n}' },
  { label: '📦 Functions', code: 'func add(a, b) {\n  return a + b;\n}\nresult = add(10, 20)\nprint(result)' },
  { label: '🧩 Modulo & Strings', code: '// Check if even\nx = 42\nrem = x % 2\nif (rem == 0) {\n  msg = "even"\n} else {\n  msg = "odd"\n}' },
  { label: '🏗️ Complex Nested', code: '// Fibonacci-like\nfunc fib(n) {\n  if (n < 2) {\n    return n;\n  }\n  return n + 1;\n}\nresult = fib(5)\nprint(result)' },
];

/* ────── Token Category Colors ────── */
const TOKEN_COLORS = {
  keyword: { bg: 'rgba(247, 120, 186, 0.18)', border: '#f778ba', text: '#f778ba' },
  literal: { bg: 'rgba(63, 185, 80, 0.18)', border: '#3fb950', text: '#3fb950' },
  string: { bg: 'rgba(255, 166, 87, 0.18)', border: '#ffa657', text: '#ffa657' },
  identifier: { bg: 'rgba(121, 192, 255, 0.18)', border: '#79c0ff', text: '#79c0ff' },
  operator: { bg: 'rgba(188, 140, 255, 0.18)', border: '#bc8cff', text: '#bc8cff' },
  punctuation: { bg: 'rgba(139, 148, 158, 0.18)', border: '#8b949e', text: '#8b949e' },
  other: { bg: 'rgba(139, 148, 158, 0.12)', border: '#6e7681', text: '#6e7681' },
};

/* ────── AST Node Colors ────── */
const NODE_COLORS = {
  Program: '#58a6ff',
  Assignment: '#f0883e',
  BinaryOp: '#bc8cff',
  Literal: '#3fb950',
  StringLiteral: '#ffa657',
  Variable: '#79c0ff',
  IfStatement: '#f778ba',
  WhileLoop: '#d2a8ff',
  ForLoop: '#d2a8ff',
  Comparison: '#ffa657',
  Block: '#8b949e',
  PrintCall: '#7ee787',
  UnaryMinus: '#ff7b72',
  FuncDecl: '#58a6ff',
  FuncCall: '#79c0ff',
  ReturnStmt: '#ff7b72',
  Param: '#8b949e',
  LogicalOp: '#f778ba',
  LogicalNot: '#ff7b72',
};

/* ────── Token Ribbon Component ────── */
function TokenRibbon({ tokens }) {
  const [hoveredIdx, setHoveredIdx] = useState(null);
  if (!tokens || tokens.length === 0) return null;

  return (
    <div className="token-ribbon-container">
      <div className="token-ribbon">
        {tokens.map((tok, i) => {
          const colors = TOKEN_COLORS[tok.category] || TOKEN_COLORS.other;
          return (
            <div
              key={i}
              className={`token-pill ${hoveredIdx === i ? 'hovered' : ''}`}
              style={{
                background: colors.bg,
                borderColor: colors.border,
                color: colors.text,
                animationDelay: `${i * 30}ms`,
              }}
              onMouseEnter={() => setHoveredIdx(i)}
              onMouseLeave={() => setHoveredIdx(null)}
              title={`${tok.type} | Line ${tok.line}:${tok.column}`}
            >
              <span className="token-value">{tok.value}</span>
              <span className="token-type">{tok.type}</span>
            </div>
          );
        })}
      </div>
      <div className="token-legend">
        {Object.entries(TOKEN_COLORS).map(([cat, colors]) => (
          <span key={cat} className="legend-item" style={{ color: colors.text }}>
            <span className="legend-dot" style={{ background: colors.border }} />
            {cat}
          </span>
        ))}
      </div>
    </div>
  );
}

/* ────── Interactive AST Tree (Canvas-style SVG) ────── */
function InteractiveAST({ ast }) {
  const [selectedNode, setSelectedNode] = useState(null);
  const [collapsedNodes, setCollapsedNodes] = useState(new Set());
  const [animateIn, setAnimateIn] = useState(true);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });
  const containerRef = useRef(null);

  useEffect(() => {
    setAnimateIn(true);
    setCollapsedNodes(new Set());
    setSelectedNode(null);
    setZoom(1);
    setPan({ x: 0, y: 0 });
  }, [ast]);

  if (!ast) return null;

  const toggleCollapse = (nodeId) => {
    setCollapsedNodes(prev => {
      const next = new Set(prev);
      if (next.has(nodeId)) next.delete(nodeId);
      else next.add(nodeId);
      return next;
    });
  };

  const NODE_H = 34;
  const LEVEL_H = 78;
  const CHILD_GAP = 24;

  const getSubtreeWidth = (n) => {
    const ch = n.children || [];
    const isCollapsed = collapsedNodes.has(n.id);
    if (ch.length === 0 || isCollapsed) {
      return Math.max((n.name || '').length * 7.5 + 30, 70) + 16;
    }
    let total = 0;
    ch.forEach((c, i) => {
      total += getSubtreeWidth(c);
      if (i < ch.length - 1) total += CHILD_GAP;
    });
    return Math.max(total, Math.max((n.name || '').length * 7.5 + 30, 70) + 16);
  };

  const getTreeDepth = (n) => {
    const ch = n.children || [];
    if (ch.length === 0 || collapsedNodes.has(n.id)) return 1;
    return 1 + Math.max(...ch.map(getTreeDepth));
  };

  const depth = getTreeDepth(ast);
  const width = Math.max(getSubtreeWidth(ast) + 80, 500);
  const height = depth * LEVEL_H + 80;

  const handleWheel = (e) => {
    e.preventDefault();
    const delta = e.deltaY > 0 ? -0.1 : 0.1;
    setZoom(z => Math.max(0.3, Math.min(3, z + delta)));
  };

  const handleMouseDown = (e) => {
    if (e.target.closest('.ast-node-group')) return;
    setIsDragging(true);
    setDragStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
  };

  const handleMouseMove = (e) => {
    if (!isDragging) return;
    setPan({ x: e.clientX - dragStart.x, y: e.clientY - dragStart.y });
  };

  const handleMouseUp = () => setIsDragging(false);

  const renderNode = (node, x, y, parentX, parentY, nodeIdx) => {
    const color = NODE_COLORS[node.kind || ''] || '#58a6ff';
    const label = node.name || node.kind || '';
    const children = node.children || [];
    const isCollapsed = collapsedNodes.has(node.id);
    const isSelected = selectedNode?.id === node.id;
    const hasChildren = children.length > 0;

    const nodeWidth = Math.max(label.length * 7.5 + 30, 70);
    const displayChildren = isCollapsed ? [] : children;

    const totalChildWidth = displayChildren.reduce((sum, c, i) => {
      return sum + getSubtreeWidth(c) + (i < displayChildren.length - 1 ? CHILD_GAP : 0);
    }, 0);

    let childX = x - totalChildWidth / 2;
    const delay = animateIn ? nodeIdx * 60 : 0;

    return (
      <g key={node.id} className="ast-node-group" style={{ animationDelay: `${delay}ms` }}>
        {/* Edge from parent */}
        {parentX !== undefined && parentY !== undefined && (
          <path
            d={`M ${parentX} ${parentY + NODE_H / 2} C ${parentX} ${(parentY + y) / 2 + 10}, ${x} ${(parentY + y) / 2 - 10}, ${x} ${y - NODE_H / 2}`}
            fill="none"
            stroke={isSelected ? color : 'rgba(88, 166, 255, 0.2)'}
            strokeWidth={isSelected ? 2.5 : 1.5}
            className={animateIn ? 'edge-animate' : ''}
            style={{ animationDelay: `${delay}ms` }}
          />
        )}

        {/* Glow filter for selected */}
        {isSelected && (
          <defs>
            <filter id={`glow-${node.id}`}>
              <feGaussianBlur stdDeviation="4" result="coloredBlur" />
              <feMerge>
                <feMergeNode in="coloredBlur" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          </defs>
        )}

        {/* Node body */}
        <rect
          x={x - nodeWidth / 2}
          y={y - NODE_H / 2}
          width={nodeWidth}
          height={NODE_H}
          rx={8}
          ry={8}
          fill={isSelected ? `${color}30` : `${color}15`}
          stroke={color}
          strokeWidth={isSelected ? 2.5 : 1.5}
          filter={isSelected ? `url(#glow-${node.id})` : undefined}
          className={`ast-node-rect ${animateIn ? 'node-animate' : ''}`}
          style={{ cursor: 'pointer', animationDelay: `${delay}ms` }}
          onClick={(e) => { e.stopPropagation(); setSelectedNode(node); }}
          onDoubleClick={(e) => { e.stopPropagation(); toggleCollapse(node.id); }}
        />

        {/* Node label */}
        <text
          x={x}
          y={y + 4}
          textAnchor="middle"
          fill={color}
          fontSize="11"
          fontFamily="'JetBrains Mono', Consolas, monospace"
          fontWeight="600"
          pointerEvents="none"
          className={animateIn ? 'node-animate' : ''}
          style={{ animationDelay: `${delay}ms` }}
        >
          {label.length > 20 ? label.slice(0, 18) + '…' : label}
        </text>

        {/* Collapse indicator */}
        {hasChildren && (
          <text
            x={x + nodeWidth / 2 - 10}
            y={y - NODE_H / 2 + 10}
            fill={color}
            fontSize="9"
            fontWeight="bold"
            pointerEvents="none"
            opacity={0.7}
          >
            {isCollapsed ? `+${children.length}` : ''}
          </text>
        )}

        {/* Children */}
        {displayChildren.map((child, i) => {
          const childWidth = getSubtreeWidth(child);
          const cx = childX + childWidth / 2;
          childX += childWidth + CHILD_GAP;
          return renderNode(child, cx, y + LEVEL_H, x, y, nodeIdx + i + 1);
        })}
      </g>
    );
  };

  return (
    <div className="ast-interactive-container">
      <div className="ast-controls">
        <button onClick={() => setZoom(z => Math.min(3, z + 0.2))} title="Zoom In">＋</button>
        <span className="zoom-label">{Math.round(zoom * 100)}%</span>
        <button onClick={() => setZoom(z => Math.max(0.3, z - 0.2))} title="Zoom Out">−</button>
        <button onClick={() => { setZoom(1); setPan({ x: 0, y: 0 }); }} title="Reset">⟲</button>
        <span className="ast-hint">Click node to inspect • Double-click to collapse</span>
      </div>
      <div
        className="ast-canvas"
        ref={containerRef}
        onWheel={handleWheel}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseUp}
      >
        <svg
          width={width}
          height={height}
          className="ast-svg-interactive"
          style={{
            transform: `scale(${zoom}) translate(${pan.x / zoom}px, ${pan.y / zoom}px)`,
            transformOrigin: 'center top',
          }}
        >
          {renderNode(ast, width / 2, 40, undefined, undefined, 0)}
        </svg>
      </div>
      {selectedNode && (
        <div className="ast-node-detail">
          <div className="detail-header">
            <span className="detail-kind" style={{ color: NODE_COLORS[selectedNode.kind] || '#58a6ff' }}>
              {selectedNode.kind || selectedNode.name}
            </span>
            <button className="detail-close" onClick={() => setSelectedNode(null)}>✕</button>
          </div>
          <div className="detail-body">
            {selectedNode.value !== undefined && <div><span className="detail-label">Value:</span> {selectedNode.value}</div>}
            {selectedNode.line > 0 && <div><span className="detail-label">Line:</span> {selectedNode.line}</div>}
            <div><span className="detail-label">Children:</span> {(selectedNode.children || []).length}</div>
            <div><span className="detail-label">Node ID:</span> <code>{selectedNode.id}</code></div>
          </div>
        </div>
      )}
    </div>
  );
}

/* ────── Stats Bar Component ────── */
function StatsBar({ stats }) {
  if (!stats) return null;
  const items = [
    { label: 'Tokens', value: stats.token_count, icon: '🔤' },
    { label: 'AST Nodes', value: stats.ast_nodes, icon: '🌳' },
    { label: 'AST Depth', value: stats.ast_depth, icon: '📏' },
    { label: 'TAC', value: stats.tac_instructions, icon: '📝' },
    { label: 'Optimized', value: stats.optimized_instructions, icon: '⚡' },
    { label: 'ASM Lines', value: stats.asm_lines, icon: '🖥️' },
  ];
  return (
    <div className="stats-bar">
      {items.map((s, i) => (
        <div key={i} className="stat-item" style={{ animationDelay: `${i * 80}ms` }}>
          <span className="stat-icon">{s.icon}</span>
          <span className="stat-value">{s.value}</span>
          <span className="stat-label">{s.label}</span>
        </div>
      ))}
    </div>
  );
}

/* ────── Pipeline Progress Bar ────── */
function PipelineProgress({ stagesMeta, animatingStage }) {
  if (!stagesMeta || stagesMeta.length === 0) return null;
  const total = stagesMeta.length;

  return (
    <div className="pipeline-progress">
      <div className="pipeline-track">
        {stagesMeta.map((s, i) => (
          <div
            key={i}
            className={`pipeline-step ${i <= animatingStage ? 'active' : ''} ${i === animatingStage ? 'current' : ''} ${s.status === 'error' ? 'error' : ''}`}
            style={{ width: `${100 / total}%`, animationDelay: `${i * 400}ms` }}
          >
            <div className="step-fill" />
            <span className="step-label">{s.name.split(' ')[0]}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ────── Warnings Panel ────── */
function WarningsPanel({ warnings }) {
  if (!warnings || warnings.length === 0) return null;
  return (
    <div className="warnings-panel">
      {warnings.map((w, i) => (
        <div key={i} className="warning-item">
          <span className="warning-icon">⚠️</span>
          <span>{w}</span>
        </div>
      ))}
    </div>
  );
}

/* ────── Main App ────── */
function App() {
  const [code, setCode] = useState(CODE_EXAMPLES[0].code);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [history, setHistory] = useState([]);
  const [expandedCards, setExpandedCards] = useState({});
  const [showHistory, setShowHistory] = useState(false);
  const [astView, setAstView] = useState('interactive'); // 'interactive' | 'visual' | 'text' | 'json'
  const [animatingStage, setAnimatingStage] = useState(-1);
  const [stagesRevealed, setStagesRevealed] = useState(new Set());
  const textareaRef = useRef(null);

  const fetchHistory = useCallback(async () => {
    try {
      const res = await axios.get(`${API}/history`);
      setHistory(res.data);
    } catch (_) { /* ignore */ }
  }, []);

  const handleCompile = async () => {
    setError(null);
    setLoading(true);
    setData(null);
    setAnimatingStage(-1);
    setStagesRevealed(new Set());
    try {
      const res = await axios.post(`${API}/compile`, { code });
      if (res.data.error) {
        setError(res.data.error);
        setData(null);
        // Still animate stages up to the error
        if (res.data.stages_meta) {
          animateStages(res.data.stages_meta);
        }
      } else {
        setData(res.data);
        setExpandedCards({ 0: true, 1: true, 2: true, 3: true, 4: true, 5: true, 6: true, 7: true });
        // Animate stages sequentially
        if (res.data.stages_meta) {
          animateStages(res.data.stages_meta);
        }
      }
    } catch (err) {
      setError({ stage: 'Network', message: "Backend offline. Run 'python main.py' first.", line: 0, col: 0 });
    } finally {
      setLoading(false);
      fetchHistory();
    }
  };

  const animateStages = (meta) => {
    meta.forEach((_, i) => {
      setTimeout(() => {
        setAnimatingStage(i);
        setStagesRevealed(prev => new Set([...prev, i]));
      }, i * 400);
    });
  };

  const toggleCard = (idx) => {
    setExpandedCards(prev => ({ ...prev, [idx]: !prev[idx] }));
  };

  const copyToClipboard = (text) => {
    navigator.clipboard.writeText(text);
  };

  const lineCount = code.split('\n').length;

  const handleKeyDown = (e) => {
    if (e.key === 'Tab') {
      e.preventDefault();
      const start = e.target.selectionStart;
      const end = e.target.selectionEnd;
      const newCode = code.substring(0, start) + '  ' + code.substring(end);
      setCode(newCode);
      setTimeout(() => {
        e.target.selectionStart = e.target.selectionEnd = start + 2;
      }, 0);
    }
  };

  useEffect(() => { fetchHistory(); }, [fetchHistory]);

  const renderAstContent = () => {
    if (!data) return null;
    if (astView === 'interactive') {
      return <InteractiveAST ast={data.ast} />;
    }
    if (astView === 'text') {
      return <pre>{data.ast_text}</pre>;
    }
    return <pre>{JSON.stringify(data.ast, null, 2)}</pre>;
  };

  const phases = data ? [
    { title: '1. Lexical Analysis', subtitle: `${data.stats?.token_count || 0} Tokens`, icon: '🔤', isTokens: true },
    { title: '2. Abstract Syntax Tree', subtitle: `${data.stats?.ast_nodes || 0} Nodes, Depth ${data.stats?.ast_depth || 0}`, icon: '🌳', isTree: true },
    { title: '3. Semantic Analysis', subtitle: `${data.stats?.symbols_count || 0} Symbols`, icon: '📋', content: data.symbols, hasWarnings: data.warnings?.length > 0 },
    { title: '4. Intermediate Code', subtitle: `${data.stats?.tac_instructions || 0} TAC Instructions`, icon: '📝', content: data.tac },
    { title: '5. Optimization', subtitle: 'Constant Folding + Copy Prop + DCE', icon: '⚡', content: data.opt },
    { title: '6. Data Flow', subtitle: `${data.data_flow?.length || 0} Variables Tracked`, icon: '🔀', content: data.data_flow, isDataFlow: true },
    { title: '7. Target Code', subtitle: `${data.stats?.asm_lines || 0} x86-64 Lines`, icon: '🖥️', content: data.asm, isAsm: true },
  ] : [];

  return (
    <div className="app-shell">
      {/* Header */}
      <header className="top-bar">
        <div className="brand">
          <h1>Compil<span className="accent">EX</span></h1>
          <span className="version-badge">v6.0 Ultra</span>
        </div>
        <p className="subtitle">Extended Compiler Pipeline — LL(1) Parsing, Semantic Analysis, IR, Optimization &amp; Code Gen</p>
        <button className="history-toggle" onClick={() => setShowHistory(!showHistory)}>
          {showHistory ? '✕ Close' : '📜 History'} ({history.length})
        </button>
      </header>

      <div className="workspace-layout">
        {/* History Sidebar */}
        {showHistory && (
          <aside className="history-sidebar">
            <h3>Compilation History</h3>
            {history.length === 0 ? (
              <p className="empty-hint">No compilations yet.</p>
            ) : history.map((h, i) => (
              <div key={i} className={`history-item ${h.status === 'Success' ? 'success' : 'fail'}`}>
                <code>{h.code}</code>
                <div className="history-meta">
                  <span className={h.status === 'Success' ? 'tag-ok' : 'tag-err'}>{h.status}</span>
                  <span>{h.token_count} tokens</span>
                </div>
              </div>
            ))}
          </aside>
        )}

        {/* Editor Panel */}
        <section className="editor-section">
          <div className="editor-toolbar">
            <span className="toolbar-label">Source Code</span>
            <select
              className="example-select"
              onChange={(e) => {
                if (e.target.value !== '') {
                  setCode(CODE_EXAMPLES[parseInt(e.target.value)].code);
                  setData(null);
                  setError(null);
                }
              }}
              defaultValue=""
            >
              <option value="" disabled>Load Example…</option>
              {CODE_EXAMPLES.map((ex, i) => (
                <option key={i} value={i}>{ex.label}</option>
              ))}
            </select>
          </div>

          <div className="code-editor">
            <div className="line-numbers" aria-hidden="true">
              {Array.from({ length: lineCount }, (_, i) => (
                <div key={i} className="ln">{i + 1}</div>
              ))}
            </div>
            <textarea
              ref={textareaRef}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              onKeyDown={handleKeyDown}
              spellCheck="false"
              autoComplete="off"
              autoCorrect="off"
              autoCapitalize="off"
            />
          </div>

          <button className={`run-btn ${loading ? 'loading' : ''}`} onClick={handleCompile} disabled={loading}>
            {loading ? (
              <><span className="spinner" /> Compiling…</>
            ) : (
              <>🚀 RUN COMPILER PIPELINE</>
            )}
          </button>

          {error && (
            <div className="error-box">
              <div className="error-stage">⚠️ {error.stage} Error</div>
              <div className="error-msg">{error.message}</div>
              {error.line > 0 && <div className="error-loc">Line {error.line}, Column {error.col}</div>}
            </div>
          )}
        </section>

        {/* Output Panel */}
        <section className="output-section">
          {data && <StatsBar stats={data.stats} />}
          {data?.stages_meta && (
            <PipelineProgress stagesMeta={data.stages_meta} animatingStage={animatingStage} />
          )}

          {phases.length > 0 ? (
            <div className="phases-list">
              {phases.map((phase, idx) => (
                <div
                  key={idx}
                  className={`phase-card ${expandedCards[idx] ? 'expanded' : 'collapsed'} ${stagesRevealed.has(idx) ? 'revealed' : 'hidden-card'}`}
                  style={{ animationDelay: `${idx * 400}ms` }}
                >
                  <div className="card-header" onClick={() => toggleCard(idx)}>
                    <span className="card-icon">{phase.icon}</span>
                    <div className="card-titles">
                      <h4>{phase.title}</h4>
                      <small>{phase.subtitle}</small>
                    </div>
                    {data?.stages_meta?.[idx] && (
                      <span className="stage-timing">{data.stages_meta[idx].duration_ms}ms</span>
                    )}
                    <span className="chevron">{expandedCards[idx] ? '▾' : '▸'}</span>
                    {phase.isAsm && expandedCards[idx] && (
                      <button
                        className="copy-btn"
                        onClick={(e) => {
                          e.stopPropagation();
                          copyToClipboard(
                            Array.isArray(phase.content) ? phase.content.join('\n') : JSON.stringify(phase.content, null, 2)
                          );
                        }}
                        title="Copy to clipboard"
                      >
                        📋
                      </button>
                    )}
                  </div>

                  {/* Token Ribbon */}
                  {expandedCards[idx] && phase.isTokens && (
                    <div className="token-phase-content">
                      <TokenRibbon tokens={data.lex} />
                    </div>
                  )}

                  {/* AST Tree */}
                  {expandedCards[idx] && phase.isTree && (
                    <div className="tree-phase-content">
                      <div className="ast-view-tabs">
                        <button
                          className={`ast-tab ${astView === 'interactive' ? 'active' : ''}`}
                          onClick={() => setAstView('interactive')}
                        >
                          🎯 Interactive
                        </button>
                        <button
                          className={`ast-tab ${astView === 'text' ? 'active' : ''}`}
                          onClick={() => setAstView('text')}
                        >
                          📄 Text Tree
                        </button>
                        <button
                          className={`ast-tab ${astView === 'json' ? 'active' : ''}`}
                          onClick={() => setAstView('json')}
                        >
                          { '{ }' } JSON
                        </button>
                      </div>
                      <div className="ast-view-body">
                        {renderAstContent()}
                      </div>
                    </div>
                  )}

                  {/* Data Flow */}
                  {expandedCards[idx] && phase.isDataFlow && (
                    <div className="data-flow-content">
                      {(phase.content || []).map((chain, ci) => (
                        <div key={ci} className="flow-chain" style={{ animationDelay: `${ci * 100}ms` }}>
                          <span className="flow-var">{chain.variable}</span>
                          <span className="flow-arrow">→</span>
                          <span className="flow-info">
                            <span className="flow-defs">{chain.definitions.length} def{chain.definitions.length !== 1 ? 's' : ''}</span>
                            <span className="flow-uses">{chain.uses.length} use{chain.uses.length !== 1 ? 's' : ''}</span>
                          </span>
                          <div className="flow-bar">
                            <div className="flow-bar-defs" style={{ width: `${Math.min(chain.definitions.length * 20, 100)}%` }} />
                            <div className="flow-bar-uses" style={{ width: `${Math.min(chain.uses.length * 15, 100)}%` }} />
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {/* Semantic with warnings */}
                  {expandedCards[idx] && phase.hasWarnings && (
                    <WarningsPanel warnings={data.warnings} />
                  )}

                  {/* Standard pre output */}
                  {expandedCards[idx] && !phase.isTree && !phase.isTokens && !phase.isDataFlow && (
                    <pre className={phase.isAsm ? 'asm-output' : ''}>
                      {Array.isArray(phase.content)
                        ? phase.content.map(item =>
                            typeof item === 'object'
                              ? `${item.type}: '${item.value}' (${item.line}:${item.column})`
                              : item
                          ).join('\n')
                        : JSON.stringify(phase.content, null, 2)}
                    </pre>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-state">
              <div className="empty-icon">⚙️</div>
              <h3>Ready to Compile</h3>
              <p>Write code or pick an example, then click <strong>Run</strong>.</p>
              <div className="feature-pills">
                <span className="feature-pill">if/else</span>
                <span className="feature-pill">while</span>
                <span className="feature-pill">for</span>
                <span className="feature-pill">functions</span>
                <span className="feature-pill">strings</span>
                <span className="feature-pill">print</span>
                <span className="feature-pill">&& || !</span>
                <span className="feature-pill">comments</span>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

export default App;