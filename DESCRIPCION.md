# CRS_Cushion

Descripción del proyecto para retomar el trabajo sin contexto previo. 5 de diciembre de 2026.

## Qué es

Un add-on de Blender 5.3 con un panel que genera cojines bordados en punto cruz, a medida, con el bordado ya puesto y listos para renderizar. El usuario los usa en escenas de producto tipo IKEA para una tienda.

## Estado

- Diseño aprobado por el usuario: `docs/2026-12-05-cojin-punto-cruz-design.md`.
- Plan de implementación: `docs/superpowers/plans/2026-12-05-cojin-punto-cruz.md`. Las cuatro tareas están hechas, fusionadas en `main` y la comprobación automática pasa (`OK`).
- El add-on existe y funciona. La guía de trabajo es `AGENTS.md`.

## Entorno

- Windows con PowerShell. Blender 5.3.0 instalado por Steam: `C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe`.
- Los scripts en segundo plano se ejecutan con `-b --factory-startup --python-exit-code 1 --python <script>`. La instalación tiene una extensión (ucupaint) que interfiere sin ese indicador.
- Repositorio git: rama `main`, remoto `origin` = https://github.com/ismaelpalmat/cr_stitch.git (público). El primer commit tiene el diseño, el plan, la descripción y la foto de referencia.

## Archivos

| Ruta | Qué es |
|---|---|
| `docs/2026-12-05-cojin-punto-cruz-design.md` | Diseño aprobado |
| `docs/superpowers/plans/2026-12-05-cojin-punto-cruz.md` | Plan de implementación |
| `patrones/FATIMA_.png` | Foto del cojín real de la tienda. Sirve de referencia visual; no es un patrón |
| `CRS_Cushion.py` | El add-on. Lo creará el plan |
| `pruebas/` | Comprobación automática y render de prueba. Los creará el plan |
| `README.md` | Descripción del proyecto. El plan le añadirá la instalación y el uso |

## Decisiones ya tomadas

- Un solo archivo `CRS_Cushion.py`. El cojín es un objeto de malla con un modificador de Geometry Nodes, así que funciona aunque el add-on no esté instalado.
- El patrón entra como imagen: cada píxel es una puntada, los píxeles transparentes no llevan puntada, y hay una casilla para ignorar un color de fondo.
- El tamaño de puntada se deduce del tamaño del cojín y del patrón; el panel lo muestra en milímetros.
- El frente entero es esterilla, como en el cojín real, y el dorso lleva la tela de funda. Son dos colores distintos.
- Las puntadas son instancias, nunca geometría realizada.
- La imagen del patrón se empaqueta dentro del .blend.
- La interfaz va en español. Los colores se guardan en lineal; hueso = (0.85, 0.77, 0.60, 1.0).

## Datos de Blender 5.3 comprobados

Están en la sección "API de Blender 5.3 comprobada" del plan. Lo principal: las entradas del modificador se fijan con `getattr(mod.properties.inputs, identificador).value`; `mod["Socket_1"]` ya no existe.

## Pendientes

- Falta el patrón real en cuadrícula. `patrones/FATIMA_.png` es una foto; sacarlo de ahí es un trabajo aparte y aproximado.
- Boxeador para un comercial (tema aparte, sin empezar): la opción candidate es BlendCap, un add-on que convierte video en movimiento dentro de Blender ($60, pago único). Quedó sin responder si el usuario ya tiene el video de los movimientos o hay que grabarlo.
