import asyncio
import os
import logging
from aiogram import Bot, Dispatcher, types, F
from aiogram.fsm.state import StatesGroup, State
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.context import FSMContext
from aiogram.filters import Command
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web
import aiohttp
from dotenv import load_dotenv

load_dotenv()

# Логируем, чтобы видеть ошибки
logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "deepseek/deepseek-r1:free"

# Вебхук настройки
RENDER_EXTERNAL_URL = os.getenv("RENDER_EXTERNAL_URL")  # Render сам даст этот URL
WEBHOOK_PATH = f"/webhook/{BOT_TOKEN}"
WEBHOOK_URL = f"{RENDER_EXTERNAL_URL}{WEBHOOK_PATH}"

bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

# Вопросы
QUESTIONS = [
    "Расскажите, какие повторяющиеся мысли или беспокойства посещают вас чаще всего в последнее время?",
    "Вспомните ситуацию, когда вы чувствовали себя «не в порядке». Какие убеждения о себе всплывали в тот момент?",
    "Как вы обычно реагируете на критику или неудачу? Что при этом говорите себе внутри?",
    "Если бы ваша внутренняя «программа» имела девиз или правило, которому вы следуете неосознанно, как бы оно звучало?",
    "Что, по вашему мнению, мешает вам быть более свободным, спокойным или счастливым прямо сейчас?"
]

user_answers = {}

class Diagnostic(StatesGroup):
    waiting_for_start = State()
    question1 = State()
    question2 = State()
    question3 = State()
    question4 = State()
    question5 = State()
    awaiting_analysis = State()

SYSTEM_PROMPT = """Ты — опытный психолог-диагност, специализирующийся на выявлении глубинных внутренних программ, ограничивающих убеждений и эмоциональных схем. 
Проанализируй ответы клиента на 5 вопросов. Определи:
1. Ключевые негативные убеждения о себе, других и мире.
2. Вероятные ранние дезадаптивные схемы (по Джеффри Янгу).
3. Повторяющиеся когнитивные искажения.
4. Возможные «внутренние программы» (метафорические сценарии), управляющие поведением.
Сформулируй заключение в поддерживающем, понятном стиле, без стигматизации.
Обязательно добавь дисклеймер: «Данный анализ не является медицинским диагнозом и не заменяет консультацию специалиста».
Ответ оформи в виде структурированного отчёта."""

async def get_analysis(answers: dict) -> str:
    user_text = "\n".join([f"Вопрос {i+1}: {q}\nОтвет: {a}" for i, (q, a) in enumerate(answers.items())])
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_text}
    ]
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": MODEL,
        "messages": messages,
        "temperature": 0.7,
        "max_tokens": 1500
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(OPENROUTER_URL, headers=headers, json=payload) as resp:
            if resp.status == 200:
                data = await resp.json()
                return data["choices"][0]["message"]["content"]
            else:
                error_text = await resp.text()
                return f"⚠️ Ошибка при обращении к ИИ: {resp.status}. {error_text}"

# Обработчики команд точно такие же, как раньше
@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    user_answers.clear()
    await message.answer(
        "🧠 Добро пожаловать в бот диагностики внутренних программ.\n\n"
        "Я задам вам 5 вопросов о ваших мыслях и переживаниях. "
        "После этого нейросеть проанализирует ответы и выдаст заключение.\n\n"
        "❗️Напоминаю: этот бот не ставит медицинский диагноз и не заменяет психолога.\n"
        "Всё общение анонимно (история не сохраняется).\n\n"
        "Напишите «Готов», чтобы начать."
    )
    await state.set_state(Diagnostic.waiting_for_start)

@dp.message(Diagnostic.waiting_for_start, F.text.lower().contains("готов"))
async def start_diagnostic(message: types.Message, state: FSMContext):
    await message.answer(QUESTIONS[0])
    await state.set_state(Diagnostic.question1)

@dp.message(Diagnostic.question1)
async def process_q1(message: types.Message, state: FSMContext):
    user_answers["q1"] = message.text
    await message.answer(QUESTIONS[1])
    await state.set_state(Diagnostic.question2)

@dp.message(Diagnostic.question2)
async def process_q2(message: types.Message, state: FSMContext):
    user_answers["q2"] = message.text
    await message.answer(QUESTIONS[2])
    await state.set_state(Diagnostic.question3)

@dp.message(Diagnostic.question3)
async def process_q3(message: types.Message, state: FSMContext):
    user_answers["q3"] = message.text
    await message.answer(QUESTIONS[3])
    await state.set_state(Diagnostic.question4)

@dp.message(Diagnostic.question4)
async def process_q4(message: types.Message, state: FSMContext):
    user_answers["q4"] = message.text
    await message.answer(QUESTIONS[4])
    await state.set_state(Diagnostic.question5)

@dp.message(Diagnostic.question5)
async def process_q5(message: types.Message, state: FSMContext):
    user_answers["q5"] = message.text
    await message.answer("🔍 Анализирую ваши ответы... Это займёт несколько секунд.")
    answers_dict = {f"Вопрос {i+1}": ans for i, ans in enumerate(user_answers.values())}
    analysis = await get_analysis(answers_dict)
    if len(analysis) > 4000:
        for x in range(0, len(analysis), 4000):
            await message.answer(analysis[x:x+4000])
    else:
        await message.answer(analysis)
    await message.answer("🔁 Если хотите пройти диагностику заново, нажмите /start")
    await state.clear()
    user_answers.clear()

# Запуск aiohttp приложения для вебхука
async def on_startup(bot: Bot):
    await bot.set_webhook(WEBHOOK_URL)
    logging.info(f"Webhook set to {WEBHOOK_URL}")

async def on_shutdown(bot: Bot):
    await bot.delete_webhook()

def main():
    app = web.Application()
    SimpleRequestHandler(dispatcher=dp, bot=bot).register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)
    app.on_startup.append(lambda _: on_startup(bot))
    app.on_shutdown.append(lambda _: on_shutdown(bot))
    web.run_app(app, host="0.0.0.0", port=int(os.getenv("PORT", 8080)))

if __name__ == "__main__":
    main()