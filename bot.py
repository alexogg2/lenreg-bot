"""Telegram-пульт авто-бронировщика талонов (zdrav.lenreg.ru).

Зависимости: pip install -r requirements.txt
Запуск: python bot.py
Секреты (BOT_TOKEN, ADMIN_CHAT_ID) читаются из переменных окружения.
Остальные настройки — config.json и patients.json рядом со скриптом.
"""
import asyncio
import json
import logging
import os

from aiohttp import ClientSession
from aiogram import Bot, Dispatcher
from aiogram.types import Message
from aiogram.filters import Command

from lenreg import LenregAPI, LenregError, wait_until_msk

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("lenreg-bot")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


config = load_json(os.path.join(BASE_DIR, "config.json"), {})
# ПИФ пациентов можно передать как JSON в переменной PATIENTS_JSON (не попадает в Git)
_patients_env = os.environ.get("PATIENTS_JSON")
patients = json.loads(_patients_env) if _patients_env else load_json(os.path.join(BASE_DIR, "patients.json"), [])

# Секреты и настройки — из окружения (безопасно для Git-репозитория)
def _env(key, default=None):
    return os.environ.get(key, default)

TOKEN = _env("BOT_TOKEN") or config.get("bot_token", "")
ADMIN_ID = int(_env("ADMIN_CHAT_ID") or config.get("admin_chat_id", 0))
DISTRICT_ID = int(_env("DISTRICT_ID", config.get("district_id", 4)))
CLINIC_ID = int(_env("CLINIC_ID", config.get("clinic_id", 309)))
START_TIME = _env("START_TIME", config.get("start_time", "12:00:00"))
POLL_INTERVAL = float(_env("POLL_INTERVAL", config.get("poll_interval", 0.25)))
TUNE = float(_env("TUNE", config.get("tune", 0.05)))
DRY_RUN = str(_env("DRY_RUN", config.get("dry_run", True))).lower() in ("1", "true", "yes")

bot = Bot(TOKEN)
dp = Dispatcher()

state = {
    "running": False, "task": None, "cycles": 0, "found": 0,
    "last_error": None, "api": None,
}


def time_in_window(slot_start: str, window: dict) -> bool:
    """Слот формата 2026-12-09T09:00:00 сравнивается с интервалом времени."""
    if not window:
        return True
    from datetime import datetime
    t = datetime.fromisoformat(slot_start).time()
    start = datetime.fromisoformat(window.get("from", "00:00")).time()
    end = datetime.fromisoformat(window.get("to", "23:59")).time()
    return start <= t <= end


async def resolve_patient(api: LenregAPI, patient: dict):
    payload = await api.check_patient(
        CLINIC_ID,
        patient["last_name"], patient["first_name"],
        patient["middle_name"], patient["birthday"],
    )
    if not api.ok(payload):
        raise LenregError(f"{patient['last_name']}: {api.err(payload)}")
    return payload["response"]["patient_id"], payload["response"]["history_id"]


async def poll_patient(api: LenregAPI, patient: dict) -> int:
    pid, hid = await resolve_patient(api, patient)
    doctors = [str(d["id"]) if isinstance(d, dict) else str(d)
               for d in (patient.get("doctors") or [])]
    if not doctors:
        sp = await api.speciality_list(CLINIC_ID, pid, hid)
        if not api.ok(sp):
            raise LenregError(api.err(sp))
        specs = sp["response"]
        wanted = {str(x) for x in (patient.get("specialities") or [])}
        if wanted:
            specs = [s for s in specs if str(s.get("IdSpesiality")) in wanted]
        for s in specs:
            dl = await api.doctor_list(s["IdSpesiality"], CLINIC_ID, pid, hid)
            if api.ok(dl):
                doctors += [str(d["IdDoc"]) for d in dl["response"]]

    if not doctors:
        return 0

    async def check_doc(doc_id):
        slots = await api.appointment_list(
            doc_id, CLINIC_ID, pid, hid, patient.get("appointment_type", "")
        )
        if not api.ok(slots):
            return None
        window = patient.get("window") or {}
        for day in sorted(slots["response"]):
            for slot in slots["response"][day]:
                if time_in_window(slot["date_start"]["iso"], window):
                    return doc_id, slot
        return None

    for result in await asyncio.gather(*(check_doc(d) for d in doctors)):
        if not result:
            continue
        doc_id, slot = result
        if DRY_RUN:
            log.info("DRY RUN: слот %s у врача %s", slot["id"], doc_id)
            return 1
        signed = await api.signup(
            slot["id"], pid, CLINIC_ID, hid, patient.get("referral_id", "")
        )
        if api.ok(signed):
            await bot.send_message(
                ADMIN_ID,
                f"✅ Записан! {patient['last_name']} {patient['first_name']}\n"
                f"{slot['date_start']['iso']}\nТалон: {slot['id']}",
            )
            return 1
        log.warning("не удалось записаться: %s", api.err(signed))
    return 0


async def worker():
    state["running"] = True
    log.info("старт worker, ожидание %s МСК (รรม clinic %s)", START_TIME, CLINIC_ID)
    await wait_until_msk(START_TIME, TUNE)
    async with ClientSession() as session:
        state["api"] = api = LenregAPI(session)
        while state["running"]:
            try:
                state["cycles"] += 1
                n = sum(await asyncio.gather(
                    *(poll_patient(api, p) for p in patients),
                    return_exceptions=True,
                ))
                if n:
                    state["found"] += n
            except Exception as e:
                state["last_error"] = str(e)
                log.exception("ошибка цикла")
            await asyncio.sleep(POLL_INTERVAL)


@dp.message(Command("start"))
async def cmd_start(msg: Message):
    await msg.answer(
        "Бот авто-записи (Ленобласть).\n"
        "/status — статус\n/patients — пациенты (без ФИО)\n"
        "/watch — запустить\n/stop — остановить\n/resume — перезапустить"
    )


@dp.message(Command("status"))
async def cmd_status(msg: Message):
    await msg.answer(
        f"Работает: {state['running']}\nЦиклов: {state['cycles']}\n"
        f"Найдено: {state['found']}\nРежим: {'DRY RUN' if DRY_RUN else 'БОЙ'}\n"
        f"Клиника: {CLINIC_ID}, район: {DISTRICT_ID}\n"
        f"Последняя ошибка: {state['last_error']}"
    )


@dp.message(Command("patients"))
async def cmd_patients(msg: Message):
    # Не показываем ПИФ и дату рождения в чат
    lines = [f"Пациент {i+1}: окно {p.get('window', {})}, врачи {p.get('doctors', [])}"
             for i, p in enumerate(patients)]
    await msg.answer("\n".join(lines) or "Список пациентов пуст")


@dp.message(Command("watch"))
async def cmd_watch(msg: Message):
    if state["running"]:
        return await msg.answer("Уже работает")
    state["task"] = asyncio.create_task(worker())
    await msg.answer(f"Запущено. Ожидаю {START_TIME} МСК.")


@dp.message(Command("stop"))
async def cmd_stop(msg: Message):
    state["running"] = False
    if state["task"]:
        state["task"].cancel()
    await msg.answer("Остановлено")


@dp.message(Command("resume"))
async def cmd_resume(msg: Message):
    await cmd_stop(msg)
    state["task"] = asyncio.create_task(worker())
    await msg.answer("Перезапущено")


async def main():
    if not TOKEN:
        log.error("Не задан BOT_TOKEN в переменных окружения")
        return
    state["task"] = asyncio.create_task(worker())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
