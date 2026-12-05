"""Минимальный асинхронный клиент API портала здоровья Ленинградской области.

Основано на разведке страницы https://zdrav.lenreg.ru/signup/free/
и её JS (static/js/app/singup-built.js). Логин не требуется.
"""
import asyncio
import json
from datetime import datetime, timedelta, timezone

from aiohttp import ClientSession

BASE = "https://zdrav.lenreg.ru"
HEADERS = {
    "X-Requested-With": "XMLHttpRequest",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Referer": BASE + "/signup/free/",
    "User-Agent": "Mozilla/5.0",
}
MSK = timezone(timedelta(hours=3))


def msk_now() -> datetime:
    return datetime.now(MSK)


async def wait_until_msk(target_time: str, tune: float = 0.05) -> None:
    """Ждёт указанного времени по Москве, подстраиваясь на `tune` секунд раньше."""
    h, m, s = (int(x) for x in target_time.split(":"))
    target = msk_now().replace(hour=h, minute=m, second=s, microsecond=0)
    if target <= msk_now():
        target += timedelta(days=1)
    while True:
        diff = (target - msk_now()).total_seconds()
        if diff <= 0:
            return
        await asyncio.sleep(max(diff - tune, 0.002))


class LenregError(Exception):
    pass


class LenregAPI:
    def __init__(self, session: ClientSession):
        self.session = session

    async def post(self, path: str, data: dict) -> dict:
        async with self.session.post(
            BASE + path, data=data, headers=HEADERS, timeout=10
        ) as resp:
            raw = await resp.text()
        try:
            return json.loads(raw.lstrip("\ufeff"))
        except Exception:
            raise LenregError(f"HTTP {resp.status}: не JSON ({raw[:120]!r})")

    @staticmethod
    def ok(payload: dict) -> bool:
        return bool(payload.get("success"))

    @staticmethod
    def err(payload: dict) -> str:
        e = payload.get("error") or {}
        return (e.get("ErrorDescription") or str(e) or "неизвестная ошибка").strip()

    async def clinic_list(self, district_id: int) -> dict:
        return await self.post(
            "/api/clinic_list/", {"district_form-district_id": str(district_id)}
        )

    async def check_clinic(self, clinic_id: int) -> dict:
        return await self.post(
            "/api/check_clinic/", {"clinic_form-clinic_id": str(clinic_id)}
        )

    async def check_patient(
        self, clinic_id, last_name, first_name, middle_name, birthday_iso
    ) -> dict:
        """birthday_iso: 2015-01-01T00:00:00.000Z (обязательно с Z!)."""
        return await self.post(
            "/api/check_patient/",
            {
                "patient_form-clinic_id": str(clinic_id),
                "patient_form-last_name": last_name,
                "patient_form-first_name": first_name,
                "patient_form-middle_name": middle_name,
                "patient_form-birthday": birthday_iso,
            },
        )

    async def speciality_list(self, clinic_id, patient_id, history_id) -> dict:
        return await self.post(
            "/api/speciality_list/",
            {
                "clinic_form-clinic_id": str(clinic_id),
                "clinic_form-patient_id": str(patient_id),
                "clinic_form-history_id": str(history_id),
            },
        )

    async def doctor_list(self, speciality_id, clinic_id, patient_id, history_id) -> dict:
        return await self.post(
            "/api/doctor_list/",
            {
                "speciality_form-speciality_id": str(speciality_id),
                "speciality_form-clinic_id": str(clinic_id),
                "speciality_form-patient_id": str(patient_id),
                "speciality_form-history_id": str(history_id),
            },
        )

    async def appointment_list(
        self, doctor_id, clinic_id, patient_id, history_id, appointment_type=""
    ) -> dict:
        return await self.post(
            "/api/appointment_list/",
            {
                "doctor_form-doctor_id": str(doctor_id),
                "doctor_form-clinic_id": str(clinic_id),
                "doctor_form-patient_id": str(patient_id),
                "doctor_form-history_id": str(history_id),
                "doctor_form-appointment_type": appointment_type,
            },
        )

    async def signup(
        self, appointment_id, patient_id, clinic_id, history_id, referral_id="",
        csrfmiddlewaretoken=None,
    ) -> dict:
        data = {
            "appointment_form-appointment_id": str(appointment_id),
            "appointment_form-patient_id": str(patient_id),
            "appointment_form-clinic_id": str(clinic_id),
            "appointment_form-referral_id": referral_id,
            "appointment_form-history_id": str(history_id),
        }
        if csrfmiddlewaretoken:
            data["csrfmiddlewaretoken"] = csrfmiddlewaretoken
        return await self.post("/api/signup/", data)
