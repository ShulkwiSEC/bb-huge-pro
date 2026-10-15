# Pi bb-huge — agente Pi integrado en bb-huge-pro

Paquete Pi reutilizable en `packages/pi-bb-huge`: workspace local de caza con
10 herramientas `bb_*`, 8 skills, 7 revisores acotados, 14 prompts y 5 registros MCP
nativos (1 memoria local + 4 externos). **Complementa** al portal Flask y a
`mcp_server.py`; no los sustituye. Interoperabilidad detallada:
`packages/pi-bb-huge/docs/BB_HUGE_INTEROP.md`.

> No se ejecuta ninguna prueba ofensiva contra objetivos externos durante la instalación.
> La primera puesta en marcha usa solo fixtures locales y cuentas propias del investigador.

## 1. Arquitectura

```text
Sesión Pi en la raíz de bb-huge-pro
  extensión principal (commands, tools, hooks, aprobaciones)
    |-- .pi/bb/state.sqlite (WAL + FTS5): working-set local por programa
    |-- grafo de activos <--- aristas con procedencia ---> grafo de exploración
    |-- evidencia textual redactada + doble SHA-256 (original/almacenado)
    |-- pool de revisores read-only (máx. 3, con turnos/tiempo/salida acotados)
    |-- MCP nativo de Pi (registerMcpServer, herramientas diferidas)
          |-- bb_memory:      servidor stdio incluido (sin red, sin SQL arbitrario)
          |-- bb_playwright:  Microsoft Playwright MCP, perfil aislado
          |-- bb_chrome:      Chrome DevTools MCP, perfil aislado separado
          |-- bb_caido:       c0tton-fluff/caido-mcp-server (serve, instancia local)
          `-- bb_scopeweaver: adaptador real adapters/agent/src/mcp.js (solo lectura)
```

**Fuente de verdad** (tabla completa en `docs/BB_HUGE_INTEROP.md`):

| Capa | Verdad durable | Paquete Pi |
|---|---|---|
| Findings, assets, endpoints, recon, observations/hypotheses | Portal Flask (`instance/bb_huge.db`) vía `mcp_server.py` | Borrador local; promoción manual al portal |
| Conocimiento reutilizable | `memory/` + Graphify (`graphify-out/graph.json`) | FTS de sesión; lecciones duraderas van a `memory/` |
| Estado vivo de caza | `programs/<id>/PROGRESS.md` + claims del portal | Checkpoints `.pi/bb/` (reanudación local) |
| Skills (350+) | `.claude/skills/` (generan `.codex/`, `.opencode/`) | 8 skills `bb-*` de flujo Pi, sin colisiones |
| Grafos de código | Graphify repo-wide | Grafos de caza por programa (HTML/JSON/Mermaid) |

El ciclo de vida por defecto: `candidate → reviewed/rejected → verified`,
donde `verified` solo lo registra el operador por CLI tras revisión independiente.
Cerrar una fase documenta su handoff; no demuestra explotabilidad.

## 2. Requisitos

- Linux/WSL2, Node **≥22.19.0**, npm y Pi oficial con API MCP nativa.
  Verificado con `@earendil-works/pi-coding-agent@1.2.0` (`pi --version` → `1.2.0`;
  `registerMcpServer` presente en `dist/`). Existe `1.3.0` en npm; no se exige migrar.
- Python 3.10+ solo para el crawler del catálogo y sus tests.
- El núcleo no tiene dependencias npm de runtime (`node --test` directo, sin `npm install`).
- Binarios externos **no incluidos**: se instalan según `docs/MCP.md` del paquete.
  Estado en esta estación: `caido-mcp-server` presente (`~/.local/bin`, subcomandos
  `login`/`serve`); `@playwright/mcp@0.0.83` y `chrome-devtools-mcp@1.11.0`
  responden a `--help` vía `npx`; Caido sin `CAIDO_URL`/login y ScopeWeaver sin
  `SCOPEWEAVER_HOME` → ambos pendientes de autenticación (ver §4).

## 3. Instalación

El paquete ya vive en `packages/pi-bb-huge` (esta rama). Para registrarlo en un clon
fresco o tras limpiar `.pi/`:

```bash
command -v pi && node --version   # pi 1.2.x, node >=22.19
node packages/pi-bb-huge/bin/pi-bb.mjs init --root .
node packages/pi-bb-huge/bin/pi-bb.mjs doctor --root .
```

`init` crea `.pi/bb.json` (alcance, por defecto **no aprobado**), registra el paquete en
`.pi/settings.json` (conserva valores existentes + backup) y añade al `.gitignore`
`/.pi/bb/`, `/.pi/bb.json`, `/.pi/bb.mcp.json`. No toca `package.json` raíz, no hace
commit/push, no instala servicios ni guarda credenciales. Si la carpeta ya existe,
`init` la reutiliza; `integrate` se niega a sobrescribir.

Comprobaciones no invasivas:

```bash
node packages/pi-bb-huge/scripts/check.mjs   # sintaxis 23 ficheros, 8 skills, 7 roles, 14 prompts
npm --prefix packages/pi-bb-huge test         # 52 tests Node (core, workers, integración mock, MCP stdio real)
python3 -m unittest discover -s packages/pi-bb-huge/tests -p 'test_*.py'  # 7 tests crawler
```

`doctor` con salida distinta de cero al principio es **esperable**: alcance sin aprobar y
MCP externos desactivados. Es diagnóstico estático, no prueba de salud de servicios.

## 4. Configuración MCP

Guía completa: `packages/pi-bb-huge/docs/MCP.md`. Resumen operativo:

1. Editar `.pi/bb.json`: `program.id` = ID real del portal (`bb_get_program_brief`),
   `approved: true` solo con autorización escrita, `include`/`exclude` reales,
   `authorizationRef` y `validUntil`. `example.com` es ejemplo, nunca alcance.
2. Habilitar cada integración **por separado**, tras sus prerrequisitos:

```bash
node packages/pi-bb-huge/bin/pi-bb.mjs enable playwright --root .   # npx @playwright/mcp@0.0.83 --headless --isolated
node packages/pi-bb-huge/bin/pi-bb.mjs enable chrome --root .        # npx chrome-devtools-mcp@1.11.0 + --no-usage-statistics...
# Caido: export CAIDO_URL + `caido-mcp-server login` (misma URL canónica), luego:
node packages/pi-bb-huge/bin/pi-bb.mjs enable caido --root .
# ScopeWeaver: export SCOPEWEAVER_HOME (checkout existente) + backend corriendo + credenciales existentes, luego:
node packages/pi-bb-huge/bin/pi-bb.mjs enable scopeweaver --root .
```

3. Abrir Pi desde la raíz, aprobar el proyecto tras revisar extensiones y verificar en sesión:

```text
/mcp
```

Notas de entorno:

- Playwright y Chrome DevTools usan **perfiles aislados distintos**: no comparten
  cookies, sesión ni pestañas. Pedir el lease (`bb_browser acquire`) antes de usarlos.
- `browser.proxyUrl` en `.pi/bb.json` dirige ambos navegadores al proxy Caido indicado.
  En WSL con Caido en Windows, `127.0.0.1` puede no alcanzar al listener: usar el endpoint
  Windows realmente accesible desde WSL, sin exponerlo públicamente.
- `CAIDO_ACCESS_TOKEN` es token de la instancia local, no token personal de Caido Cloud.
  `SCOPEWEAVER_ALLOW_WRITES=false` está forzado: health, tareas, cobertura y findings sí;
  `scopeweaver_create_task` / `scopeweaver_control_task` bloqueados.
- Overrides raros y auditados van en `.pi/bb.mcp.json` (ignorado por Git); solo admite los
  cuatro `bb_*` externos. Una entrada homónima en el `mcp.json` propio de Pi prevalece:
  inspeccionar `/mcp` y eliminar duplicados.

## 5. Comandos

En sesión Pi (tras `/reload` si cambió la configuración):

```text
/mcp                  # verificar los 5 registros y sus herramientas
/bb status            # conteos, gates de fase, integridad de la cadena de auditoría
/bb workflow          # estado del state machine de 14 fases
/bb checkpoint        # checkpoint manual (también en compact y agent_end)
/bb graph             # exporta HTML/JSON/Mermaid a .pi/bb/exports/
```

Herramientas del modelo (`bb_*`, con redacción y truncado a evidencia ante salidas >16k):

| Herramienta | Uso |
|---|---|
| `bb_status` | Estado del workspace y gates |
| `bb_scope` | Validar URL explícita contra el alcance (no es aislamiento de red) |
| `bb_memory` | `search` FTS / `put` nodos / `link` / `neighbors` (siempre con procedencia) |
| `bb_evidence` | `capture` texto/HAR/JSON local ≤5 MiB / `read` paginado con digest |
| `bb_routes` | Rutas de investigación y negativos (reapertura exige evidencia nueva + mecanismo distinto) |
| `bb_findings` | Candidatos, `review` independiente, `report` borrador (nunca `verified` por el modelo) |
| `bb_workflow` | `show` / cierre de fase con artefacto |
| `bb_browser` | Lease exclusivo por integración de navegador |
| `bb_delegate` | Un revisor acotado read-only (`planner`, `surface-analyst`, `browser-analyst`, `api-auth-reviewer`, `verifier`, `reporter`, `memory-curator`) |
| `bb_graph` | Inspección acotada / exportación del grafo local |

CLI del operador:

```bash
node packages/pi-bb-huge/bin/pi-bb.mjs status --root .
node packages/pi-bb-huge/bin/pi-bb.mjs graph --root .
node packages/pi-bb-huge/bin/pi-bb.mjs checkpoint --root .
node packages/pi-bb-huge/bin/pi-bb.mjs capture evidence/resp.har --description "Observación cuenta propia" --root .
node packages/pi-bb-huge/bin/pi-bb.mjs verify FINDING_ID --operator <nombre> --reason "<comprobación real>" --root .
node packages/pi-bb-huge/bin/pi-bb.mjs addons balanced --root .          # solo muestra selección
node packages/pi-bb-huge/bin/pi-bb.mjs addons balanced --apply --root .  # instala terceros fijados
```

Prompts (`/bb-00-recon` … `/bb-10-duplicate-check`, 14) y skills (`/skill:bb-workflow` y 7 más)
siguen el orden adaptado de trabajo con entregables y evidencias de cierre.

## 6. Troubleshooting

| Síntoma | Causa probable | Acción |
|---|---|---|
| `BB workspace not initialized` | Falta `.pi/bb.json` | `pi-bb.mjs init --root .` y `/reload` |
| `doctor` no-ready tras instalar | Alcance sin aprobar / MCP desactivados | Esperable; completar §3–§4 |
| `/mcp` no lista `bb_*` | Sesión anterior a `init` o registro duplicado | `/reload`, luego `/mcp`; quitar duplicados en `mcp.json` propio |
| `Select a Pi model…` en `bb_delegate` | Sin modelo en sesión ni `workers.model` | Elegir modelo en Pi o fijar `workers.model` en `.pi/bb.json` |
| `All project worker slots are busy` | 3 leases ocupados | Esperar/liberar; cada slot expira con `timeoutMs` |
| `Resource is leased by …` (navegador) | Otro `owner` tiene el lease | `bb_browser release` desde el dueño o esperar TTL |
| Caido `login` vs `serve` confusos | Proyectos MCP distintos | Usar solo `c0tton-fluff/caido-mcp-server` con `serve`; misma `CAIDO_URL` en login y serve |
| ScopeWeaver `Set SCOPEWEAVER_HOME…` | Sin checkout o adapter | Apuntar a checkout existente con `adapters/agent/src/mcp.js` + `npm ci` previo |
| WSL no alcanza Caido/ScopeWeaver | `127.0.0.1` no es el mismo listener | Endpoint Windows accesible desde WSL; no reutilizar IPs viejas |
| `Reopening requires…` | Reapertura sin novedad | Aportar artefacto nuevo + mecanismo materialmente distinto |
| `Reviewer must differ…` | Mismo autor que candidato | Otro `reviewer` (string distinto; la independencia real la juzga el operador) |

## 7. Ejemplos de uso

Mapeo inicial (solo lectura, sin red):

```text
Lee .pi/bb.json y mis evidencias locales. Mapea activos e hipótesis por separado,
recupera rutas anteriores y asigna hasta tres revisiones independientes con bb_delegate.
No marques nada verificado sin evidencia y mi comprobación final.
```

Revisión independiente acotada (el padre conserva navegador/proxy con aprobación):

```text
bb_delegate role=verifier task="Lee evidence/<a>.har y evidence/<b>.har; compara el
límite de propiedad documentado, identifica controles ausentes y devuelve
soportado/insuficiente/contradicho con referencias a fuentes. No hagas requests."
```

Promoción al portal (único camino a finding durable):

```bash
# 1. candidato + review ya hechos con bb_findings (evidencia citada por ID)
# 2. atestación del operador tras reproducir por su cuenta:
node packages/pi-bb-huge/bin/pi-bb.mjs verify <FINDING_ID> \
  --operator <nombre> --reason "<qué comprobó y contra qué reglas>" --root .
# 3. registro durable en el portal (mismo REST que mcp_server.py usa):
#    bb_create_finding + bb_upload_attachment citando ID local y SHA-256
```

Crawler del catálogo (inventario, no auditoría):

```bash
python3 packages/pi-bb-huge/scripts/crawl_catalog.py --out .pi/bb/research/catalog --details
```

Exportar el grafo y abrir `.pi/bb/exports/graph.html` en el navegador
(artefacto local sensible; `examples/graph-demo.html` usa solo datos sintéticos).

## 8. Pendientes conocidos (no verificados aquí)

- Sesión real con el Pi/modelo del operador y `/mcp` en vivo (5 registros).
- Conexión autenticada Caido (login + `serve` contra instancia existente) y ScopeWeaver
  (backend + credenciales existentes, lectura benigna, writes bloqueados).
- Red Windows↔WSL y proxy Caido con CA dedicada (sin desactivar TLS global).
- Primer `bb_delegate` con modelo seleccionado (inicio/fin de proceso, cancelación, uso).
- Crawl completo del catálogo en red accesible antes de instalar perfiles `addons`.
- Revisión del workflow GitHub incluido como plantilla (no se autodetecta anidado).
