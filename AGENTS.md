# AGENTS — CRS_Cushion

Instrucciones para trabajar en este proyecto sin contexto previo. Léelo entero antes de tocar nada.

## Qué es

Add-on de Blender 5.3, en un solo archivo (`CRS_Cushion.py`), que genera cojines bordados en punto cruz a medida: eliges una imagen de patrón (cada píxel es una puntada) y el tamaño en centímetros, y crea el cojín con el bordado ya puesto, listo para renderizar. Pensado para escenas de producto tipo IKEA.

## Estado

**Completo y verificado.** Las cuatro tareas del plan están hechas, fusionadas en `main` y la comprobación automática pasa (`OK`). Queda pendiente probar el panel a mano en Blender, porque la interfaz no se puede probar en segundo plano.

## Entorno

- Windows, PowerShell.
- Blender 5.3.0 por Steam: `C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe`.
- La instalación tiene la extensión `ucupaint`, que interfiere en segundo plano. **Siempre** lanza los scripts con `--factory-startup`.
- Repositorio git: rama `main`, remoto `origin` = https://github.com/ismaelpalmat/cr_stitch.git (público). **No hagas push sin preguntar.** `patrones/FATIMA_.png` es una foto del usuario; no la metas en tus commits.

## Cómo comprobar

```
& 'C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe' -b --factory-startup --python-exit-code 1 --python pruebas\comprobar.py
```

Sale `OK` y código 0 si todo está bien. La comprobación crea `pruebas/patron_prueba.png` y `pruebas/patron_fondo.png` (sin seguimiento, en `.gitignore`).

## Arquitectura

El add-on construye una malla real cerrada del cojín y le apila dos modificadores: "Cloth Physics" (simulación) y "Cushion Embroidery" (Geometry Nodes que instancia las puntadas y la costura). Crea el objeto "CRS_Cushion" y los materiales "Cross-Stitch Thread", "Canvas" y "Backing Fabric". Todo queda dentro del `.blend`, así que **el cojín funciona en cualquier `.blend` aunque el add-on no esté instalado**.

- El patrón entra como imagen: cada píxel es una puntada, los píxeles transparentes no llevan puntada, y hay una casilla "Ignorar fondo" para patrones con fondo de color.
- En el trabajo real del usuario **hasta el blanco se borda**: el patrón va con fondo blanco opaco (cobertura total), no transparente.
- Las puntadas son **instancias** (`GeometryNodeInstanceOnPoints`), nunca geometría realizada.
- El tamaño de puntada se deduce del tamaño del cojín y del patrón; el panel lo muestra en milímetros.

## Decisiones y convenciones

- Un solo archivo `CRS_Cushion.py`. Interfaz en inglés.
- Unidades: **centímetros en el panel, metros dentro del modificador** (cm → m dividiendo por 100).
- Los colores se guardan en lineal. Hueso = `(0.85, 0.77, 0.60, 1.0)`.
- Nombres exactos: objeto `CRS_Cushion`, grupo de nodos `Cushion Embroidery`, materiales `Cross-Stitch Thread`, `Canvas` y `Backing Fabric`; atributos `stitch_uv`, `is_front`, `fabric_color`, `thread_color`, `face_normal`, `tangent_u`, `cell_size`.
- La imagen del patrón se empaqueta dentro del `.blend` al crear el cojín (`imagen.pack()`).
- El cojín se crea de pie, frente hacia −Y, altura hacia +Z.
- Constante actual `MIN_STITCH_MM = 1.5`: el operador rechaza crear el cojín si la puntada saldría menor.

## Gotchas de Blender 5.3 (comprobados)

- Las entradas del modificador se fijan con `getattr(mod.properties.inputs, item.identifier).value = valor`. `mod["Socket_1"]` ya no existe; los identificadores salen de `grupo.interface.items_tree`.
- Toda malla evaluada por Geometry Nodes trae un hueco de material vacío (índice 0) que ninguna cara usa. No indexar materiales por posición.
- El nodo Random Value ya no tiene tipo color; el color por instancia va con atributos (`INSTANCER`).
- Los nodos con entrada de menú (`Mode`) no tienen propiedad `mode`; se fijan por el socket.

## Estructura

| Ruta | Qué es |
|---|---|
| `CRS_Cushion.py` | El add-on completo |
| `pruebas/comprobar.py` | Comprobación automática |
| `pruebas/render_prueba.py` | Render de prueba (Cycles) para revisar a ojo |
| `patrones/FATIMA_.png` | Foto del cojín real de referencia (no es un patrón) |
| `docs/2026-12-05-cojin-punto-cruz-design.md` | Diseño aprobado |
| `docs/superpowers/plans/2026-12-05-cojin-punto-cruz.md` | Plan de implementación |
| `README.md` | Instalación y uso para el usuario final |

## Pendientes

- Falta el patrón real en cuadrícula: `patrones/FATIMA_.png` es una foto del cojín real; sacar de ahí el patrón es trabajo aparte y aproximado.
