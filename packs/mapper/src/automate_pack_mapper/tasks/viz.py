"""Tarefa ``graph:viz``: export estático do mapa (sem servidor).

Gera um ``index.html`` autocontido com abas Contexto, Código e Outline. O
arquivo abre offline e não inicia processo persistente.
"""

from __future__ import annotations

import json
import os

from .. import graphdb
from automate_pack_mapper.core.catalog import register
from automate_pack_mapper.core.task_types import TaskResult, TaskSpec
from automate_pack_mapper.core.util import ensure_allowed, write_text

TEMPLATE = """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mapper — __TITLE__</title>
<style>
  :root { color-scheme: light dark; --bg:#0f172a; --panel:#111c33; --line:#26364f; --text:#e6edf7; --muted:#93a4bd; --accent:#60a5fa; }
  * { box-sizing: border-box; }
  body { margin:0; font:14px/1.45 system-ui, Segoe UI, sans-serif; background:var(--bg); color:var(--text); }
  header { padding:18px 22px; border-bottom:1px solid var(--line); }
  h1 { margin:0 0 4px; font-size:20px; }
  .muted { color:var(--muted); }
  nav { display:flex; gap:8px; padding:12px 22px; border-bottom:1px solid var(--line); flex-wrap:wrap; }
  button { background:var(--panel); color:var(--text); border:1px solid var(--line); padding:8px 14px; border-radius:8px; cursor:pointer; }
  button.active { border-color:var(--accent); color:var(--accent); }
  main { padding:18px 22px; }
  section { display:none; }
  section.active { display:block; }
  table { width:100%; border-collapse:collapse; margin:8px 0 18px; }
  th, td { text-align:left; padding:7px 9px; border-bottom:1px solid var(--line); vertical-align:top; }
  th { color:var(--muted); font-weight:600; }
  code { color:var(--accent); }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:12px; }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:12px; }
  .num { font-size:22px; font-weight:700; }
</style>
</head>
<body>
<header>
  <h1>Mapper — __TITLE__</h1>
  <div class="muted">Export estático · __GENERATED_AT__ · sem servidor</div>
</header>
<nav>
  <button data-tab="context" class="active">Contexto</button>
  <button data-tab="code">Código</button>
  <button data-tab="outline">Outline</button>
</nav>
<main>
  <section id="context" class="active"></section>
  <section id="code"></section>
  <section id="outline"></section>
</main>
<script id="mapper-data" type="application/json">__DATA__</script>
<script>
const data = JSON.parse(document.getElementById('mapper-data').textContent);
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const table = (rows, columns) => {
  if (!rows.length) return '<p class="muted">(vazio)</p>';
  const head = columns.map((col) => `<th>${esc(col.label)}</th>`).join('');
  const body = rows.map((row) => `<tr>${columns.map((col) => `<td>${col.render ? col.render(row) : esc(row[col.key])}</td>`).join('')}</tr>`).join('');
  return `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
};
const renderContext = () => {
  const dirs = {};
  data.files.forEach((file) => { dirs[file.dir || '.'] = (dirs[file.dir || '.'] || 0) + 1; });
  const dirRows = Object.keys(dirs).sort().map((dir) => ({ dir, files: dirs[dir] }));
  document.getElementById('context').innerHTML = `
    <div class="grid">
      <div class="card"><div class="muted">Arquivos</div><div class="num">${data.counts.files}</div></div>
      <div class="card"><div class="muted">Símbolos</div><div class="num">${data.counts.symbols}</div></div>
      <div class="card"><div class="muted">Tabelas</div><div class="num">${data.counts.tables}</div></div>
      <div class="card"><div class="muted">Operações SQL</div><div class="num">${data.counts.table_ops}</div></div>
    </div>
    <h3>Diretórios</h3>
    ${table(dirRows, [{label:'Diretório', key:'dir'}, {label:'Arquivos', key:'files'}])}
    <h3>Hubs por in-degree</h3>
    ${table(data.hubs, [{label:'Arquivo', render:(row)=>`<code>${esc(row.path)}</code>`}, {label:'Referências', key:'count'}])}
    <h3>Tabelas</h3>
    ${table(data.tables, [{label:'Tabela', render:(row)=>`<code>${esc(row.name)}</code>`}, {label:'Escritas', key:'writes'}, {label:'Leituras', key:'reads'}])}
  `;
};
const renderCode = () => {
  document.getElementById('code').innerHTML = `
    <h3>Símbolos (${data.symbols.length})</h3>
    ${table(data.symbols, [
      {label:'Símbolo', render:(row)=>`<code>${esc(row.name)}</code>`},
      {label:'Tipo', key:'kind'},
      {label:'Arquivo', render:(row)=>`<code>${esc(row.file_path)}:${esc(row.line_start)}-${esc(row.line_end)}</code>`}
    ])}
    <h3>Imports/includes (${data.imports.length})</h3>
    ${table(data.imports, [
      {label:'Arquivo', render:(row)=>`<code>${esc(row.file_path)}</code>`},
      {label:'Alvo', key:'target_path'},
      {label:'Tipo', key:'kind'}
    ])}
  `;
};
const renderOutline = () => {
  const groups = {};
  data.symbols.forEach((symbol) => {
    const key = symbol.file_path;
    (groups[key] = groups[key] || []).push(symbol);
  });
  const html = Object.keys(groups).sort().map((file) => {
    const rows = groups[file].map((symbol) => ({ ...symbol }));
    return `<h3><code>${esc(file)}</code></h3>` + table(rows, [
      {label:'Símbolo', render:(row)=>`<code>${esc(row.name)}</code>`},
      {label:'Tipo', key:'kind'},
      {label:'Linhas', render:(row)=>`${esc(row.line_start)}-${esc(row.line_end)}`}
    ]);
  }).join('');
  document.getElementById('outline').innerHTML = html || '<p class="muted">(nenhum símbolo; rode <code>code:skeleton</code>)</p>';
};
document.querySelectorAll('nav button').forEach((button) => {
  button.addEventListener('click', () => {
    document.querySelectorAll('nav button').forEach((item) => item.classList.remove('active'));
    document.querySelectorAll('main section').forEach((item) => item.classList.remove('active'));
    button.classList.add('active');
    document.getElementById(button.dataset.tab).classList.add('active');
  });
});
renderContext(); renderCode(); renderOutline();
</script>
</body>
</html>
"""


def _collect(ctx) -> dict:
    conn = graphdb.connect(ctx)
    try:
        files = [
            dict(row)
            for row in conn.execute(
                "SELECT path, dir, loc, size, language, surface FROM files ORDER BY path"
            )
        ]
        symbols = [
            dict(row)
            for row in conn.execute(
                "SELECT name, kind, file_path, line_start, line_end, confidence "
                "FROM symbols ORDER BY file_path, line_start, name"
            )
        ]
        imports = [
            dict(row)
            for row in conn.execute(
                "SELECT file_path, target_path, kind, line FROM imports ORDER BY file_path, line"
            )
        ]
        tables = []
        for row in conn.execute(
            "SELECT database, name FROM tables ORDER BY database, name"
        ):
            database = row["database"] or ""
            name = row["name"]
            label = f"{database}.{name}" if database else name
            ops = conn.execute(
                "SELECT "
                "SUM(CASE WHEN access='write' THEN 1 ELSE 0 END) AS writes, "
                "SUM(CASE WHEN access<>'write' THEN 1 ELSE 0 END) AS reads "
                "FROM table_ops WHERE table_name=? AND database=?",
                (name, database),
            ).fetchone()
            tables.append(
                {
                    "name": label,
                    "database": database,
                    "writes": int(ops["writes"] or 0) if ops else 0,
                    "reads": int(ops["reads"] or 0) if ops else 0,
                }
            )
        counts = {
            "files": len(files),
            "symbols": len(symbols),
            "tables": len(tables),
            "table_ops": conn.execute("SELECT COUNT(*) AS n FROM table_ops").fetchone()["n"],
        }
    finally:
        conn.close()
    inbound = graphdb.inbound_by_file(ctx)
    hubs = [
        {"path": path, "count": count}
        for path, count in sorted(inbound.items(), key=lambda item: (-item[1], item[0]))[:20]
    ]
    return {
        "files": files,
        "symbols": symbols,
        "imports": imports,
        "tables": tables,
        "counts": counts,
        "hubs": hubs,
    }


def handle(ctx, params):
    export = params.get("export")
    if not export:
        return TaskResult(False, "parâmetro 'export' obrigatório", exit_code=2)
    try:
        target = ensure_allowed(ctx, str(export))
    except PermissionError as exc:
        return TaskResult(False, f"caminho negado: {exc}", exit_code=3, status="denied")

    data = _collect(ctx)
    title = params.get("title") or os.path.basename(os.path.abspath(ctx.workspace))
    generated = __import__("datetime").datetime.now().isoformat(timespec="seconds")
    payload = json.dumps(
        {
            "schema": "mapper.viz.v1",
            "generated_at": generated,
            **data,
        },
        ensure_ascii=False,
        sort_keys=True,
    ).replace("</", "<\\/")
    html = (
        TEMPLATE.replace("__TITLE__", str(title))
        .replace("__GENERATED_AT__", generated)
        .replace("__DATA__", payload)
    )
    os.makedirs(target, exist_ok=True)
    path = os.path.join(target, "index.html")
    write_text(path, html)
    return TaskResult(
        True,
        f"viz: {path} ({len(html)} bytes)",
        details=(
            f"index.html: {path}\n"
            f"abas: Contexto, Código, Outline\n"
            f"nenhum servidor/processo persistente foi iniciado."
        ),
        artifacts=[path],
    )


register(
    TaskSpec(
        name="graph:viz",
        pack="mapper",
        intent="write",
        description="Exporta o mapa para um index.html estático (Contexto/Código/Outline)",
        required=["export"],
        optional=["title"],
        handler=handle,
    )
)
