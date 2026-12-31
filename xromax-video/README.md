# XroMax — промо-ролик

`XroMax_intro_1080x1920.mp4` — 30 с, 1080×1920, 30 fps, H.264 + AAC.

| Время | Сцена |
|---|---|
| 0–4.5 с | Тёмный монитор, печатается «Don't wait for the future.» |
| 4.5–9.5 с | Экран загорается, «What if intelligence could change everything?» |
| 9.5–15 с | Интерфейс XroMax, «Meet your new intelligence.» |
| 15–23.7 с | «Think faster.» / «Create more.» / «Go beyond limits.» |
| 23.7–30 с | Серый призрак, XroMax, «THE FUTURE OF INTELLIGENCE.» |

Сгенерировано кодом, без сервисов ИИ-генерации видео: Blender Cycles (стол), WebGL-шейдер
(жидкое стекло), HTML (интерфейс), Python (монтаж и звук), FFmpeg (кодирование).

Ассеты: растения, текстуры и панорамы — [Poly Haven](https://polyhaven.com), лицензия CC0.
Шрифт — Inter (OFL). Музыка и звуки синтезированы в `src/sound.py`.

Тексты ответов в интерфейсе демонстрационные — это не работающий продукт.

## Пересборка
    BLENDER=/path/to/blender src/build.sh /tmp/xromax-work
