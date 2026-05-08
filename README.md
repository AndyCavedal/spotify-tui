# Spotify TUI

Cliente de Spotify para la terminal, con interfaz de texto interactiva. Permite controlar la reproducción, navegar tus playlists y canciones favoritas, y ver la carátula del álbum renderizada en ASCII/half-blocks — todo desde la terminal.

![status](https://img.shields.io/badge/status-en%20construcci%C3%B3n-orange)
![python](https://img.shields.io/badge/python-3.10+-blue)
![license](https://img.shields.io/badge/license-MIT-green)

> ⚠️ **Proyecto en construcción.** Esto es un experimento personal en desarrollo activo — las funcionalidades disponibles son limitadas y pueden cambiar, romperse o desaparecer entre commits. Úsalo bajo tu propio riesgo y espera bordes ásperos.

## Limitaciones conocidas

- Requiere una cuenta de **Spotify Premium** (la API de control de reproducción no funciona con cuentas gratuitas).
- No reproduce audio por sí mismo: necesita un dispositivo Spotify ya activo (app de escritorio, móvil o web player).
- Búsqueda, podcasts, álbumes y artistas todavía no están implementados — solo playlists y Liked Songs.
- La carátula se renderiza con caracteres half-block; la calidad depende del tamaño de la terminal y de la fuente usada.
- No hay tests automatizados todavía.

## Funcionalidades

- Reproducción: play/pause, siguiente, anterior, shuffle, repeat, volumen
- Navegación de playlists y canciones favoritas (Liked Songs)
- Carátula del álbum renderizada en la terminal con colores
- Fondo ambiente que se adapta al color dominante del álbum
- Cola de reproducción ("Up Next")
- Control con teclado y con mouse (botones, barra de volumen arrastrable)

## Requisitos

- Python 3.10 o superior
- Una cuenta de **Spotify Premium** (la API de control de reproducción la requiere)
- Credenciales de la [Spotify Developer Dashboard](https://developer.spotify.com/dashboard)

## Instalación

```bash
git clone https://github.com/AndyCavedal/spotify-tui.git
cd spotify-tui
./setup.sh
```

Esto crea un entorno virtual (`.venv/`) e instala las dependencias.

## Configuración

1. Crea una app en https://developer.spotify.com/dashboard
2. Agrega como Redirect URI: `http://127.0.0.1:8888/callback`
3. Copia el ejemplo y rellena tus credenciales:

```bash
cp .env.example .env
# edita .env con tu Client ID y Client Secret
```

## Uso

```bash
./run.sh
```

La primera vez se abrirá el navegador para autorizar la app con tu cuenta de Spotify.

> **Nota:** Spotify TUI no reproduce audio por sí mismo — controla un dispositivo Spotify ya activo (la app de escritorio, móvil, web player, etc.). Asegúrate de tener Spotify abierto en algún dispositivo antes de reproducir.

## Atajos de teclado

| Tecla       | Acción              |
|-------------|---------------------|
| `Space`     | Play / Pausa        |
| `n`         | Siguiente canción   |
| `p`         | Canción anterior    |
| `s`         | Toggle shuffle      |
| `r`         | Ciclar repeat       |
| `↑` / `↓`   | Subir / bajar volumen |
| `q`         | Salir               |

## Stack

- [Textual](https://textual.textualize.io/) — framework TUI
- [Spotipy](https://spotipy.readthedocs.io/) — cliente de la Web API de Spotify
- [Pillow](https://pillow.readthedocs.io/) — procesamiento de la carátula

## Licencia

MIT — ver [LICENSE](LICENSE).
