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

## Вторая версия: «Итоги 2026»

`XroMax_itogi_2026_1080x1920.mp4` — полноэкранный ролик на русском, 30 с, без монитора и стола:
3D-призрак, стеклянные карточки и переходы-линзы поверх фотографий Poly Haven.

Все цифры в ролике (вопросы, темы, месяц) — придуманный пример, это подписано на экране.

Сборка (пути абсолютные; `$W` — рабочая папка, панорамы скачивает `src/assets.py`):

    python3 src/assets.py $W
    python3 recap/walls.py $W/assets/hdri $W/recap/wall        # папку wall создать заранее
    blender -b -noaudio -P recap/ghost.py -- $W/recap/ghost 61 40
    python3 recap/shoot.py $W/recap
    python3 recap/sound.py $W/recap/audio.wav
    ffmpeg -framerate 30 -i $W/recap/frames/%04d.jpg -i $W/recap/audio.wav -c:v libx264 -crf 18 -pix_fmt yuv420p -af loudnorm=I=-14:TP=-1.5 -ar 48000 -c:a aac -t 30 out.mp4
