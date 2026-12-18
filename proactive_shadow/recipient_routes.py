"""Resolve only owner-selected, open Carrot Quest conversations for the pilot."""

from dataclasses import dataclass

from carrotquest_mcp.reply_gateway import ReplyError, ReplyGateway, ReplyTarget


@dataclass(frozen=True)
class RouteSpec:
    name: str
    channel_name: str
    channel_type: str
    user_id: str | None = None
    conversation_id: str | None = None


SUPPORT = "TAW - отдел сопровождения"
TELEGRAM = "telegram"
MAX = "max"


# Legal entities and their selected contact cards. The owner explicitly
# identified the non-obvious names and MAX choices on 2026-11-13.
ROUTES = {
    # Legal entities map to the owner-selected Carrot profile and channel.
    "nedovarkov": RouteSpec('Недоварков Алексей Владимирович', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "olkhovskaya": RouteSpec('Ольховская Евгения Александровна', 'MAX', "max", user_id=None, conversation_id=None),
    "shchelkova": RouteSpec('Щелкова Юлия Николаевна', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "kirsanova": RouteSpec('Кирсанова Анна Александрович', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "romanenko": RouteSpec('Романенко Сергей Владимирович', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "tsarkova": RouteSpec('Царькова Диана Владимировна', 'MAX', "max", user_id=None, conversation_id=None),
    "tsvirinko": RouteSpec('Цвиринько Александр Александрович (Цвиринько Агата Марековна)', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "vorobyev": RouteSpec('Воробьев Александр Юрьевич', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "dmitriev": RouteSpec('Дмитриев Алексей Евгеньевич', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "pryamoy_reys": RouteSpec('Царькова Елена Александровна ( ООО Прямой рейс )', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "chapanin": RouteSpec('Чапанин Антон Александрович', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "novoselova": RouteSpec('Новоселова Наталия Геннадьевна', 'MAX', "max", user_id="2197154370343142692", conversation_id="2198484920366532258"),
    "naumenko": RouteSpec('Науменко Дмитрий', 'MAX', "max", user_id=None, conversation_id=None),
    "tyulmenkov": RouteSpec('Тюльменков Антон Михайлович', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "gorodkov": RouteSpec('Городков Дмитрий Сергеевич', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "lyapenko": RouteSpec('Ляпенко Анна Александровна ( Неронова Елена Анатольевна)', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "trushkova": RouteSpec('Трушкова Людмила Владимировна', 'MAX', "max", user_id="2286764686865073928", conversation_id="2292763924438714183"),
    "timofeeva": RouteSpec('Тимофеева Ольга Сергеевна', 'MAX', "max", user_id="2196803257186125511", conversation_id="2196811437555320318"),
    "ermolin": RouteSpec('Ермолин Александр Олегович', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "makshanova": RouteSpec('Макшанова Татьяна Сергеевна', 'TAW - отдел сопровождения', "telegram", user_id="1707775840063850066", conversation_id="1707776566349530834"),
    "abubekerov": RouteSpec('Абубекеров Марат Керимович', 'TAW - отдел сопровождения', "telegram", user_id="1446089847876879477", conversation_id="1446089982178493516"),
    "serdyukov": RouteSpec('Сердюков Сергей Владимирович', 'TAW - отдел сопровождения', "telegram", user_id="1430784116109870964", conversation_id="1430784216555062842"),
    "luksha": RouteSpec('Лукша Надежда Эдуардовна', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "gnedoy": RouteSpec('Гнедой Валерий Сергеевич', 'TAW - отдел сопровождения', "telegram", user_id=None, conversation_id=None),
    "neuchev": RouteSpec('Хромова Надежда Станиславовна (Александр)', 'MAX', "max", user_id="2244799521382991047", conversation_id="2244799896219550959"),
}


def resolve_partner(gateway: ReplyGateway, partner_key: str) -> ReplyTarget:
    """Fail closed unless exactly one selected profile has one open route."""
    spec = ROUTES[partner_key]
    candidates = []
    for user in gateway.find_user_exact_name(spec.name):
        if spec.user_id is not None and str(user["id"]) != spec.user_id:
            continue
        for conversation in gateway.list_user_conversations(user["id"]):
            if (conversation["channel_name"] == spec.channel_name
                    and conversation["channel_type"] == spec.channel_type
                    and conversation["closed"] is False
                    and (spec.conversation_id is None
                         or str(conversation["id"]) == spec.conversation_id)):
                candidates.append((user["id"], conversation["id"]))
    if len(candidates) != 1:
        raise ReplyError(f"Expected one open selected conversation for {partner_key}; found {len(candidates)}")
    user_id, conversation_id = candidates[0]
    return gateway.verify_target(user_id, conversation_id, spec.name, spec.channel_name,
                                 expected_channel_type=spec.channel_type)


def resolve_naumenko_max(gateway: ReplyGateway) -> ReplyTarget:
    """Compatibility helper for the already verified MAX route."""
    return resolve_partner(gateway, "naumenko")
