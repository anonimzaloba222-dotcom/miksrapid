import subprocess
import tempfile
from pathlib import Path

OURS, THEIRS = "#1f6f5c", "#3b4a8c"


def flow(title, color, steps):
    boxes = "<div class='arrow'>↓</div>".join(
        f"<div class='box {cls}' style='border-color:{color}'><b>{name}</b><span>{text}</span></div>"
        for name, text, cls in steps)
    return f"<div class='col'><h3 style='color:{color}'>{title}</h3>{boxes}</div>"


def bars(title, rows):
    top = max(v for _, v, _ in rows)
    body = "".join(
        f"<div class='bar'><label>{name}</label><div class='track'><i style='width:{v / top * 100:.1f}%;background:{c}'></i></div>"
        f"<em>{str(f'{v:.2f}').replace('.', ',')}</em></div>" for name, v, c in rows)
    return f"<h3>{title}</h3>{body}"


def table(head, rows):
    return ("<table><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr>" +
            "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>")


ours = [
    ("1. Сбор", "краулер и выгрузки открытых корпусов", ""),
    ("2. Очистка", "спам, повторы, лицензии, синтаксис Python", ""),
    ("3. Смесь и токенизатор", "код, веб, тексты, терминал, 3D, чат → BPE", ""),
    ("4. Предобучение", "Muon + AdamW, сначала короткий контекст", ""),
    ("5. SFT", "примеры «запрос → ответ»", ""),
    ("6. DPO", "выбор лучшего из двух ответов; критика по принципам", ""),
    ("7. Проверка", "код запускается с тестами в Docker без сети", ""),
]
theirs = [
    ("1. Сбор и очистка", "триллионы токенов; детали раскрыты не полностью", ""),
    ("2. Токенизатор", "словарь 201 088", ""),
    ("3. Предобучение", "MoE на картах H100; оптимизатор: в найденном не раскрыт", ""),
    ("4. SFT", "обучение с учителем", ""),
    ("5. Обучение с подкреплением", "много вычислений: рассуждения и работа с инструментами", ""),
    ("6. Безопасность", "обучение следовать правилам и иерархии инструкций", ""),
    ("7. Оценка", "бенчмарки, в том числе SWE-bench Verified", ""),
]

block_ours = [
    ("Токены → эмбеддинг", "без таблицы позиций", "slim"),
    ("RMSNorm → внимание", "RoPE, QK-norm, GQA; все прошлые токены", ""),
    ("+ остаток", "", "slim"),
    ("RMSNorm → SwiGLU", "одна общая сеть на все токены", ""),
    ("+ остаток", "повторить по числу слоёв", "slim"),
    ("RMSNorm → выход", "вероятности следующего токена", "slim"),
]
block_theirs = [
    ("Токены → эмбеддинг", "без таблицы позиций", "slim"),
    ("RMSNorm → внимание", "RoPE, GQA; слои чередуют полное и оконное", ""),
    ("+ остаток", "", "slim"),
    ("RMSNorm → маршрутизатор → эксперты", "из 128 экспертов работают 4", ""),
    ("+ остаток", "36 слоёв", "slim"),
    ("RMSNorm → выход", "вероятности следующего токена", "slim"),
]

html = f"""<!doctype html><html lang="ru"><meta charset="utf-8"><style>
@page {{ size: A4; margin: 14mm 14mm 14mm 14mm; }}
body {{ font: 10.5pt/1.4 "DejaVu Sans", sans-serif; color:#1b1b1b; margin:0 }}
h1 {{ font-size:20pt; margin:0 0 2mm }} h2 {{ font-size:14pt; margin:0 0 3mm }} h3 {{ font-size:11pt; margin:4mm 0 2mm }}
section {{ break-after: page }} section:last-child {{ break-after: auto }}
.cols {{ display:grid; grid-template-columns:1fr 1fr; gap:7mm }}
.box {{ border:1.5px solid; border-radius:3mm; padding:2mm 3mm; min-height:12mm; text-align:center }}
.box b {{ display:block }} .box span {{ font-size:9pt; color:#444 }} .slim {{ min-height:8mm }}
.arrow {{ text-align:center; line-height:5mm; color:#777 }}
table {{ width:100%; border-collapse:collapse; font-size:9.5pt }} th,td {{ border:1px solid #ccc; padding:1.6mm 2mm; text-align:left; vertical-align:top }} th {{ background:#f0f0f0 }}
.bar {{ display:grid; grid-template-columns:62mm 1fr 14mm; gap:3mm; align-items:center; margin:1mm 0; font-size:9.5pt }}
.track {{ background:#eee; height:4.5mm }} .track i {{ display:block; height:100% }} em {{ font-style:normal; text-align:right }}
.note {{ background:#fff5d6; border-radius:2mm; padding:2.5mm 3mm; margin-top:4mm }}
.small {{ font-size:8.5pt; color:#555 }}
</style><body>
<section><h1>XroMax LAB 1.6 и OpenAI: как это работает</h1>
<p>Сравнение с <b>gpt-oss-120b</b> (август 2025), открытой моделью OpenAI. Внутреннее устройство GPT-5 в найденных материалах не раскрыто.</p>
<h2>Путь обучения</h2>
<div class="cols">{flow("XroMax LAB 1.6", OURS, ours)}{flow("OpenAI (gpt-oss)", THEIRS, theirs)}</div>
<div class="note">У OpenAI это обученная большая модель. У нас это работающий код, проверенный на крошечных моделях на процессоре.</div></section>
<section><h2>Что внутри модели</h2>
<p>Модель читает текст по кусочкам (токенам) и предсказывает следующий. Внимание выбирает, на какие прошлые токены смотреть; вторая часть слоя преобразует то, что собрано.</p>
<div class="cols">{flow("XroMax LAB 1.6", OURS, block_ours)}{flow("gpt-oss-120b", THEIRS, block_theirs)}</div>
<p>В коде есть и вариант <b>--arch oss</b> с экспертами, чередованием внимания и «стоком внимания». На нашем крошечном размере он проиграл основному, поэтому по умолчанию выключен.</p>
<h3>Сравнение</h3>
{table(["", "XroMax LAB 1.6", "OpenAI gpt-oss-120b"], [
    ["Параметры", "0,8–3 млн в замерах", "116,8 млрд, на токен работают 5,1 млрд"],
    ["Слои", "4 в замерах", "36"],
    ["Токенизатор", "BPE, 4096", "201 088"],
    ["Данные", "4 МБ кода Python", "триллионы токенов"],
    ["Вычисления", "минуты на процессоре", "2,1 млн часов H100"],
    ["Код (SWE-bench Verified)", "не измерялся", "до 62,4%"]])}</section>
<section><h2>Что показали замеры</h2>
<p>Все сравнения только между нашими вариантами. <b>Меньше — лучше.</b> Это не сравнение скорости с OpenAI.</p>
{bars("Новая модель и Muon против стиля GPT-2, ошибка после 600 шагов", [("GPT-2 + AdamW", 1.81, "#999"), ("Новая модель + Muon", 1.34, OURS)])}
{bars("Токенизатор: бит на байт за 60 с", [("по байтам", 2.04, "#999"), ("BPE", 1.90, OURS)])}
{bars("Эксперты в духе OpenAI: бит на байт за 60 с", [("основной вариант", 1.90, OURS), ("с экспертами (--arch oss)", 2.03, THEIRS)])}
{bars("Настройки обучения: бит на байт за 60 с, новые запуски", [("прежние", 1.93, "#999"), ("выше скорость обучения", 1.86, "#999"), ("сначала короткий контекст", 1.87, "#999"), ("оба вместе (по умолчанию)", 1.84, OURS)])}
<p class="small">Средние по 3 запускам. Разные графики получены в разных условиях, сравнивайте столбцы только внутри одного графика.</p>
<h3>Чего у нас пока нет</h3>
<ul><li>Запусков на видеокартах.</li><li>Разделения большой модели между картами (FSDP): 100 млрд параметров код сейчас не обучит.</li>
<li>Обучения с подкреплением.</li><li>Больших данных и модели, умеющей писать код.</li></ul>
<h3>Источники по OpenAI</h3>
<p class="small">Цифры взяты из поисковых выдержек, карточка модели целиком не читалась. Часть деталей устройства описана только сторонними обзорами.<br>
Карточка модели: cdn.openai.com/pdf/419b6906-9da6-406c-a19d-1bb078ac7637/oai_gpt-oss_model_card.pdf<br>
Обзор: sebastianraschka.com/llm-architecture-gallery/models/gpt-oss-120b/<br>
GroqDocs: console.groq.com/docs/model/openai/gpt-oss-120b</p></section></body></html>"""

out = Path(__file__).with_name("architecture.pdf")
JS = """const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto('file://' + process.argv[1]);
  await page.pdf({ path: process.argv[2], printBackground: true, preferCSSPageSize: true });
  await browser.close();
})();"""

with tempfile.TemporaryDirectory() as tmp:
    source = Path(tmp) / "page.html"
    source.write_text(html, encoding="utf-8")
    subprocess.run(["node", "-e", JS, str(source), str(out)], check=True)
print(out)
