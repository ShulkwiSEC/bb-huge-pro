# Pi BB Huge: inicio en tu carpeta de bug bounty

El paquete esta creado, pero no esta instalado en tu WSL ni subido a GitHub. El repositorio indicado devolvio 404 a la conexion disponible. La integracion se hace sobre tu copia local y conserva la configuracion existente.

## Instalacion local

Necesitas Node 22.19 o posterior y Pi oficial con MCP nativo. Comprueba primero `node --version` y `command -v pi`. No borres un Pi/OMP existente sin identificarlo. Para reinstalar la distribucion oficial:

```bash
npm install -g @earendil-works/pi-coding-agent
pi --version
```

Descomprime el ZIP, por ejemplo en `$HOME/Downloads`. Estando dentro de tu carpeta actual de bug bounty:

```bash
node "$HOME/Downloads/pi-bb-huge/bin/pi-bb.mjs" integrate --root .
node packages/pi-bb-huge/bin/pi-bb.mjs doctor --root .
```

La ruta de Downloads es un ejemplo: usa la ruta real donde descomprimiste. El instalador crea `packages/pi-bb-huge`, registra el paquete en `.pi/settings.json`, respalda la configuracion previa y excluye del Git la memoria y las credenciales locales. No modifica el package.json principal, no ejecuta commit/push y no sobrescribe una carpeta del paquete que ya exista.

## Los cuatro MCP

Las integraciones estan implementadas, pero nacen desactivadas porque tus servicios, credenciales y navegador no estan en este entorno. Consulta `docs/MCP.md` para prepararlos. Los nombres en Pi son `bb_playwright`, `bb_chrome`, `bb_caido` y `bb_scopeweaver`. La memoria local se llama `bb_memory`.

```bash
node packages/pi-bb-huge/bin/pi-bb.mjs enable playwright --root .
node packages/pi-bb-huge/bin/pi-bb.mjs enable chrome --root .
# Preparar antes Caido y ScopeWeaver siguiendo docs/MCP.md.
node packages/pi-bb-huge/bin/pi-bb.mjs enable caido --root .
node packages/pi-bb-huge/bin/pi-bb.mjs enable scopeweaver --root .
```

Completa tu alcance real y la referencia de autorizacion en `.pi/bb.json`. No copies example.com como si fuera tu programa. Abre Pi desde la raiz del repositorio:

```text
/mcp
/bb status
/skill:bb-workflow
/bb-00-recon
```

Para empezar, usa un pedido concreto: "Lee el alcance y mis evidencias locales. Mapea activos e hipotesis por separado, recupera rutas anteriores y asigna hasta tres revisiones independientes. No marques nada verificado sin evidencia y mi comprobacion final".

El agente principal puede usar operaciones de navegador/proxy aprobadas por vos. Los siete roles incluidos son revisores de evidencia local: no son siete atacantes autonomos, no ejecutan requests y no heredan MCP. ScopeWeaver se conecta para leer tareas, cobertura y findings; este paquete no activa su planificador autonomo.

## Extras y resultados

El perfil `balanced` agrega versiones fijadas de pi-cache-optimizer y pi-usage. Primero muestra la seleccion; solo `--apply` instala terceros. `research` agrega pi-web-access y `external-delegation` permite evaluar pi-subagents como alternativa, no como segundo scheduler simultaneo.

```bash
node packages/pi-bb-huge/bin/pi-bb.mjs addons balanced --root .
node packages/pi-bb-huge/bin/pi-bb.mjs addons balanced --apply --root .
node packages/pi-bb-huge/bin/pi-bb.mjs graph --root .
```

El grafo abre desde `.pi/bb/exports/graph.html`. La memoria, las evidencias con hashes, los checkpoints y los borradores quedan en `.pi/bb/`. El cierre de una fase significa que su handoff esta documentado, no que haya una vulnerabilidad confirmada.

Hay 8 skills, 7 roles, 14 prompts y 10 herramientas propias. Los resultados de pruebas y limites estan en `docs/VERIFICATION.md`. El rastreo completo del catalogo no se pudo ejecutar aqui: se incluye el crawler probado con fixtures, sin presentar la revision parcial como auditoria de los 5.566 paquetes.
