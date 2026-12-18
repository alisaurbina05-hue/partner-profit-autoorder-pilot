"""Approved pilot roster and intended future channels; no sending occurs here."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Partner:
    slug: str
    name: str
    company_ids: tuple[int, ...]
    channel: str


PARTNERS = (
    Partner("nedovarkov", "ИП Недоварков Алексей Владимирович", (387794,), "Telegram"),
    Partner("olkhovskaya", "ИП Ольховская Евгения Александровна", (388116,), "Carrot Quest / МАХ"),
    Partner("shchelkova", "ИП Щелкова Юлия Николаевна", (386927,), "Telegram"),
    Partner("kirsanova", "ИП Кирсанова Анна Алексеевна", (386498,), "Telegram"),
    Partner("romanenko", "ИП Романенко Сергей Владимирович", (387248,), "Telegram"),
    Partner("tsarkova", "ИП Царькова Диана Владимировна", (390782,), "Carrot Quest / МАХ"),
    Partner("tsvirinko", "ИП Цвиринько Александр Александрович", (395095,), "Telegram"),
    Partner("vorobyev", "ИП Воробьев Александр Юрьевич", (385016,), "Telegram"),
    Partner("dmitriev", "ИП Дмитриев Алексей Евгеньевич", (389579,), "Telegram"),
    Partner("pryamoy_reys", "ООО «Прямой Рейс»", (385423,), "Telegram"),
    Partner("chapanin", "ИП Чапанин Антон Александрович", (386284,), "Telegram"),
    Partner("novoselova", "ИП Новоселова Наталия Геннадьевна", (386558,), "Carrot Quest / МАХ"),
    Partner("naumenko", "ИП Науменко Дмитрий Олегович", (390546,), "Carrot Quest / МАХ"),
    Partner("tyulmenkov", "ИП Тюльменков Антон Михайлович", (390462, 397403), "Telegram"),
    Partner("gorodkov", "ИП Городков Дмитрий Сергеевич", (384393,), "Telegram"),
    Partner("lyapenko", "ИП Ляпенко Анна Александровна", (388511,), "Telegram"),
    Partner("trushkova", "ИП Трушкова Людмила Владимировна", (391685,), "Carrot Quest / МАХ"),

    Partner("timofeeva", 'ИП Тимофеева Ольга Сергеевна', (389419,), 'Carrot Quest / МАХ'),
    Partner("ermolin", 'ИП Ермолин Александр Олегович', (385251,), 'Telegram'),
    Partner("makshanova", 'ИП Макшанова Татьяна Сергеевна', (391125,), 'Telegram'),
    Partner("abubekerov", 'ИП Абубекеров Марат Керимович', (387614,), 'Telegram'),
    Partner("serdyukov", 'ИП Сердюков Сергей Владимирович', (387560,), 'Telegram'),
    Partner("luksha", 'ИП Лукша Сергей Григорьевич', (383873,), 'Telegram'),
    Partner("gnedoy", 'ИП Гнедой Валерий Сергеевич', (383872,), 'Telegram'),
    Partner("neuchev", 'ИП Неучев Александр Викторович', (398578,), 'Carrot Quest / МАХ'),
)

BY_COMPANY = {company_id: partner for partner in PARTNERS for company_id in partner.company_ids}
assert len(PARTNERS) == 25 and len(BY_COMPANY) == 26
