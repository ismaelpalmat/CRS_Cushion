# AGENTS — CRS_Cushion

Instrucciones para trabajar en este proyecto sin contexto previo. Léelo entero antes de tocar nada.

## Qué es

Add-on de Blender 5.3, en un solo archivo (`CRS_Cushion.py`), que genera cojines bordados en punto cruz a medida: eliges una imagen de patrón (cada píxel es una puntada) y el tamaño en centímetros, y crea el cojín con el bordado ya puesto, listo para renderizar. Pensado para escenas de producto tipo IKEA.

## Estado

**Completo y verificado.** Versión 1.22.0: presets de física y operador de colisionadores. La comprobación automática pasa (`OK`) e incluye una aserción de que el radio de lana llegue a la geometría. Queda pendiente probar el panel a mano en Blender, porque la interfaz no se puede probar en segundo plano, y revisar un render tras el arreglo del radio de lana.

## Entorno

- Windows, PowerShell.
- Blender 5.3 por Steam (instalado 5.3.1): `C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe`.
- La instalación tiene la extensión `ucupaint`, que interfiere en segundo plano. **Siempre** lanza los scripts con `--factory-startup`.
- Repositorio git: rama `main`, remoto `origin` = https://github.com/ismaelpalmat/CRS_Cushion.git (público). **No hagas push sin preguntar.** `patrones/FATIMA_.png` es una foto del usuario; no la metas en tus commits.

## Cómo comprobar

```
& 'C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe' -b --factory-startup --python-exit-code 1 --python pruebas\comprobar.py
```

Sale `OK` y código 0 si todo está bien. La comprobación crea `pruebas/patron_*.png` (sin seguimiento, en `.gitignore`).

## Arquitectura

El add-on crea dos mallas por cojín:

- **`CRS_Cushion`**: la malla detallada, con una celda por píxel del patrón. Lleva `Proxy Deform` (Surface Deform) y `Cushion Embroidery` (Geometry Nodes), que instancia una cruz por celda y construye la costura del borde.
- **`CRS_Cushion [Proxy]`**: una malla triangulada de ~30×30 lados (`PROXY_TARGET_SIDE`), hija y oculta, marcada con la propiedad `crs_is_proxy`. Lleva el modificador `Cloth Physics`; el detalle la sigue con Surface Deform.

Materiales: `Cross-Stitch Thread`, `Canvas` y `Backing Fabric`. Todo queda dentro del `.blend`, así que **el cojín funciona en cualquier `.blend` aunque el add-on no esté instalado**.

La física tiene presets (`PLUSH`, `FIRM`, `SOFT_DOWN`, `FLOOR` en `PHYSICS_PRESETS`), más `plumpness` y `physics_quality` para afinar encima del preset; al cambiar de preset el panel pone esos dos campos a los valores del preset y reaplica. Hay operadores para hornear la caché, limpiarla, congelar la pose y `cushion.make_collider` ("Set Selected as Collider"), que añade un modificador Collision a los objetos seleccionados (sofá, alfombra, suelo) con 6 mm de grosor exterior y fricción 35. La simulación corre en el proxy; el detalle se deforma con Surface Deform.

- El patrón entra como imagen: cada píxel es una puntada, los píxeles transparentes no llevan puntada, y hay una casilla "Ignore Background" para patrones con fondo de color.
- En el trabajo real del usuario **hasta el blanco se borda**: el patrón va con fondo blanco opaco (cobertura total), no transparente.
- Las puntadas son **instancias** (`GeometryNodeInstanceOnPoints`), nunca geometría realizada; hay una versión ligera para el viewport (LOD).
- El tamaño de puntada se deduce del tamaño del cojín y del patrón; el panel lo muestra en centímetros y milímetros.

## Decisiones y convenciones

- Un solo archivo `CRS_Cushion.py`. Interfaz en inglés. Los identificadores internos de `wool_type` siguen en español (`EXTRA_FINA`, `FINA`, `GRUESA`): no renombrarlos sin migrar los `.blend` existentes.
- Unidades: **centímetros en el panel, metros dentro del modificador** (cm → m dividiendo por 100).
- Los colores se guardan en lineal. Hueso = `(0.85, 0.77, 0.60, 1.0)`.
- Nombres exactos: objeto `CRS_Cushion`, proxy `CRS_Cushion [Proxy]`, grupo `Cushion Embroidery v2`, modificadores `Proxy Deform`, `Cloth Physics` y `Cushion Embroidery`; materiales `Cross-Stitch Thread`, `Canvas` y `Backing Fabric`; atributos `stitch_uv`, `is_front`, `fabric_color`, `thread_color`, `face_normal`, `tangent_u`, `cell_size`.
- La imagen del patrón se empaqueta dentro del `.blend` al crear el cojín (`image.pack()`).
- El cojín se crea de pie, frente hacia −Y, altura hacia +Z.
- Constante `MIN_STITCH_MM = 1.5`: el operador rechaza crear el cojín si la puntada saldría menor.

## Gotchas de Blender 5.3 (comprobados)

- **Curve to Mesh ya no usa el radio de la spline.** El grosor de la lana se aplica con la entrada `Scale` de `GeometryNodeCurveToMesh`; conectar `Set Curve Radius` no hace nada. Si todas las puntadas salen de una celda entera de ancho y los calibres de lana se ven iguales, es esto.
- Las entradas del modificador se fijan con `getattr(mod.properties.inputs, item.identifier).value = valor`. `mod["Socket_1"]` ya no existe; los identificadores salen de `grupo.interface.items_tree`.
- Toda malla evaluada por Geometry Nodes trae un hueco de material vacío (índice 0) que ninguna cara usa. No indexar materiales por posición.
- El nodo Random Value ya no tiene tipo color; el color por instancia va con atributos (`INSTANCER`).
- Los nodos con entrada de menú (`Mode`) no tienen propiedad `mode`; se fijan por el socket.
- `get_embroidery_group()` reutiliza el grupo que ya exista en el `.blend` por nombre. Si cambias el árbol de nodos, sube el nombre (por eso va en `v2`), o los `.blend` viejos seguirán usando el árbol anterior.
- `_bind_surface_deform()` mueve el timeline a `scene.frame_start` antes de enlazar: enlazar en un frame simulado tuerce la deformación.
- Al buscar el modificador Cloth no uses `proxy.modifiers[MOD_PHYSICS]`: pasa por `_get_cloth_mod()`, porque el nombre lo renombra el usuario o Blender. `_sync_physics_state` y los operadores de bake ya lo hacen.

## Estructura

| Ruta | Qué es |
|---|---|
| `CRS_Cushion.py` | El add-on completo |
| `pruebas/comprobar.py` | Comprobación automática |
| `pruebas/render_prueba.py` | Render de prueba (Cycles) para revisar a ojo |
| `pruebas/galeria.html` | Galería de renders |
| `patrones/FATIMA_.png` | Foto del cojín real de referencia (no es un patrón) |
| `docs/2026-12-05-cojin-punto-cruz-design.md` | Diseño aprobado |
| `docs/superpowers/plans/2026-12-05-cojin-punto-cruz.md` | Plan de implementación |
| `README.md` | Instalación y uso para el usuario final |
| `DESCRIPCION.md` | Descripción antigua del proyecto (desfasada; manda este archivo) |
| `LICENSE` | GPL-2.0-or-later |

## Pendientes

- Falta el patrón real en cuadrícula: `patrones/FATIMA_.png` es una foto del cojín real; sacar de ahí el patrón es trabajo aparte y aproximado.
- Probar el panel a mano en Blender.
- Revisar el render de prueba: con el arreglo del radio de lana las puntadas quedan más finas que en los renders guardados en `pruebas/` (hechos antes del arreglo).
- El README todavía dice `Simulate physics (Cloth)` (ahora es `Simulate physics (Fast Proxy)`) y no menciona los presets de física, el proxy, el operador de colisionadores ni los operadores de horneado.
- `DESCRIPCION.md` está desfasado (URL vieja del repo, sin proxy ni presets).
