# Cross-Stitch Cushion

A Blender add-on that turns a pattern image into a cross-stitch cushion you can drop straight into a render.

I build product scenes for a small shop, and I kept needing stitched cushions that read as real up close. Modelling every little cross by hand wasn't going to happen, so I wrote this instead. You load a picture where each pixel is a stitch, and it builds the cushion for you: the canvas, the wool crosses, the seam around the border, and a soft padded body.

It's a personal project and it's still growing. The panel is in English now, and I'm slowly making the whole thing more universal.

## What you get

- **One pixel, one stitch.** Load a pattern and each cell gets the right colour.
- **Wool that looks like wool.** Volumetric threads, with the top leg of every cross always going the same way, and small variations so it doesn't look machine-stamped.
- **Plastic canvas underneath**, with the embroidery running right to the edge. No bare border.
- **A shaped cushion, not a slab.** Domed faces, a natural sag and pinched corners.
- **An edge seam** you can thicken or flatten to taste.
- **Optional cloth physics** with a plumpness slider. Play the timeline to let it settle, then freeze the pose if you want to bake it.
- **Three wool gauges:** extra fine (around 2 mm stitches), fine (around 3 mm) and coarse (around 5 mm).
- **Stitch size is worked out for you** from the cushion size and the picture, and shown in cm and mm. It won't go below 1.5 mm.
- **Your colours:** canvas and backing are separate, you can ignore a solid background, and transparency is respected. White gets stitched, transparent doesn't.
- **Reads PNG, JPG, WebP, BMP, TGA and TIFF,** and packs the image into the .blend.
- **Stays editable.** Everything is procedural and saved inside the file, so a cushion keeps working even if the add-on isn't installed.

## Install

As an add-on: *Edit → Preferences → Add-ons → Install from Disk* and pick `cojin_punto_cruz.py`. Turn it on in the list if it doesn't enable itself.

If you'd rather not install it, open the file in Blender's Text Editor and hit *Run Script*. The panel stays around until you close Blender.

## Use it

1. In the 3D Viewport, open the sidebar with **N** and go to the **Cushion** tab.
2. Hit **Load Pattern** and pick your image.
3. Set the width, height and thickness in cm, plus the seam radius and wool gauge.
4. Choose the canvas and backing colours.
5. Turn on **Puffy front** and **Simulate physics (Cloth)** with the **Plumpness** slider if you want it soft and padded.
6. Hit **Create Cushion**. It shows up at the 3D cursor, standing and facing you.
7. To simulate, play the timeline, then hit **Freeze Pose** when it looks right to bake the shape and keep the scene light.

The panel tells you the stitch size as you go, in cm and mm. Below 1.5 mm the *Create* button greys out and it suggests using fewer pixels or a bigger cushion.

## About the pattern

Any image works, as long as each pixel is one stitch. Transparent pixels are skipped and white ones are stitched. If your pattern sits on a solid background colour, turn on **Ignore background** and pick that colour.

The panel also suggests the ideal pattern resolution for the gauge you picked, which is handy when you're preparing images outside Blender.

## How it's put together

It's a single Python file. When you create a cushion it builds a real closed mesh (one cell per pixel), then stacks two modifiers on it:

1. **Cloth Physics** simulates the soft body with pressure and padding. You can switch it off from the panel and freeze the pose when you like the result.
2. **Cushion Embroidery** (Geometry Nodes) reads the deformed mesh and puts one cross on each cell, plus the cord around the edge.

No external texture files anywhere. It's all procedural and it all lives in the .blend.

## Files

| Path | What it is |
|---|---|
| `cojin_punto_cruz.py` | The add-on, in one file |
| `pruebas/` | The automatic check and test renders |
| `patrones/` | Example and reference patterns |
| `docs/` | Design notes and the plan |
| `LICENSE` | GPL-2.0-or-later |

## There's still work to do

A photo-to-pattern converter, more canvas and seam presets, and maybe an export-friendly version with baked maps.

Issues and pull requests are welcome. This started as my own tool and I'm making it more universal bit by bit.

## License

GPL-2.0-or-later. See [`LICENSE`](LICENSE). Blender's Python API is GPL, so an add-on that uses it has to stay GPL-compatible.

Repo: <https://github.com/ismaelpalmat/cr_stitch>

---
---

# Cojín de punto cruz

Un add-on para Blender que convierte una imagen de patrón en un cojín bordado en punto cruz, listo para meter en un render.

Trabajo en escenas de producto para una tienda y necesitaba cojines bordados que se vieran reales de cerca. Modelar cada cruce a mano no era una opción, así que escribí esto. Cargas una imagen donde cada píxel es una puntada y te arma el cojín: la tela, las cruces de lana, la costura del borde y un cuerpo blando con relleno.

Es un proyecto personal y todavía está creciendo. El panel ya está en inglés, y de a poco lo voy haciendo más universal.

## Qué trae

- **Un píxel, una puntada.** Cargas el patrón y cada celda toma su color.
- **Lana que parece lana.** Hebras con volumen, con la pata de arriba de cada cruz siempre en el mismo sentido, y pequeñas variaciones para que no se vea estampado.
- **Esterilla debajo**, con el bordado llegando hasta el borde. Sin franja de tela desnuda.
- **Un cojín con forma, no una tabla.** Caras abombadas, caída natural y esquinas recogidas.
- **Costura de borde** que puedes engordar o dejar plana.
- **Física de tela opcional** con un slider de mullido. Reproduce la línea de tiempo para que se asiente y luego congela la pose si quieres hornearla.
- **Tres calibres de lana:** extra fina (cruces de unos 2 mm), fina (de unos 3 mm) y gruesa (de unos 5 mm).
- **El tamaño de puntada sale solo** del tamaño del cojín y de la imagen, y se muestra en cm y mm. No baja de 1,5 mm.
- **Tus colores:** esterilla y funda van por separado, puedes ignorar un fondo sólido y se respeta la transparencia. El blanco se borda, lo transparente no.
- **Lee PNG, JPG, WebP, BMP, TGA y TIFF,** y empaqueta la imagen dentro del .blend.
- **Queda editable.** Todo es procedural y vive dentro del archivo, así que el cojín sigue funcionando aunque el add-on no esté instalado.

## Instalar

Como add-on: *Editar → Preferencias → Complementos → Instalar desde disco* y eliges `cojin_punto_cruz.py`. Si no se activa solo, lo activas en la lista.

Si prefieres no instalarlo, abre el archivo en el Editor de texto de Blender y pulsa *Ejecutar script*. El panel queda hasta que cierres Blender.

## Usarlo

1. En la Vista 3D, abre la barra lateral con **N** y entra en la pestaña **Cushion**.
2. Pulsa **Load Pattern** y elige tu imagen.
3. Ajusta ancho, alto y grosor en cm, más el radio de la costura y el calibre de lana.
4. Elige los colores de esterilla y funda.
5. Activa **Puffy front** y **Simulate physics (Cloth)** con el slider **Plumpness** si lo quieres blando y con relleno.
6. Pulsa **Create Cushion**. Aparece en el cursor 3D, de pie y mirándote.
7. Para simular, reproduce la línea de tiempo y, cuando te guste, pulsa **Freeze Pose** para hornear la forma y aligerar la escena.

El panel te va diciendo el tamaño de puntada, en cm y mm. Por debajo de 1,5 mm el botón *Create* se desactiva y te sugiere usar menos píxeles o un cojín más grande.

## Sobre el patrón

Sirve cualquier imagen donde cada píxel sea una puntada. Los píxeles transparentes se saltan y los blancos se bordan. Si tu patrón tiene un fondo de color sólido, activa **Ignore background** y elige ese color.

El panel también te sugiere la resolución ideal del patrón para el calibre que elegiste, que viene bien cuando preparas las imágenes fuera de Blender.

## Cómo está hecho

Es un solo archivo Python. Al crear un cojín se construye una malla real cerrada (una celda por píxel) y encima se apilan dos modificadores:

1. **Cloth Physics** simula el cuerpo blando con presión y relleno. La puedes apagar desde el panel y congelar la pose cuando te guste el resultado.
2. **Cushion Embroidery** (Geometry Nodes) lee la malla deformada y pone una cruz en cada celda, más el cordón del borde.

Nada de texturas externas. Todo es procedural y todo vive dentro del .blend.

## Archivos

| Ruta | Qué es |
|---|---|
| `cojin_punto_cruz.py` | El add-on, en un solo archivo |
| `pruebas/` | La comprobación automática y los renders de prueba |
| `patrones/` | Patrones de ejemplo y de referencia |
| `docs/` | Notas de diseño y el plan |
| `LICENSE` | GPL-2.0-or-later |

## Queda trabajo

Un conversor de foto a patrón, más presets de esterilla y costura, y quizá una versión lista para exportar con mapas horneados.

Las incidencias y pull requests son bienvenidos. Esto empezó como mi herramienta y lo voy haciendo más universal de a poco.

## Licencia

GPL-2.0-or-later. Ver [`LICENSE`](LICENSE). El API de Python de Blender es GPL, así que un add-on que lo usa tiene que quedarse compatible con GPL.

Repo: <https://github.com/ismaelpalmat/cr_stitch>
