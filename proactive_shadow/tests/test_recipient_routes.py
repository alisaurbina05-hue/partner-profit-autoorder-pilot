from __future__ import annotations

import unittest

from carrotquest_mcp.reply_gateway import ReplyError, ReplyTarget
from proactive_shadow.partners import PARTNERS
from proactive_shadow.recipient_routes import ROUTES, resolve_naumenko_max, resolve_partner


class FakeGateway:
    def __init__(self, users, conversations):
        self.users = users
        self.conversations = conversations
        self.verified = []

    def find_user_exact_name(self, name):
        return self.users

    def list_user_conversations(self, user_id):
        if isinstance(self.conversations, dict):
            return self.conversations.get(user_id, [])
        return self.conversations

    def verify_target(self, user_id, conversation_id, name, channel, *, expected_channel_type):
        self.verified.append((user_id, conversation_id, name, channel, expected_channel_type))
        return ReplyTarget(user_id, conversation_id, name, channel, expected_channel_type)


class RecipientRouteTests(unittest.TestCase):
    def test_every_pilot_partner_has_selected_channel(self):
        self.assertEqual({partner.slug for partner in PARTNERS}, set(ROUTES))
        for partner in PARTNERS:
            expected = "max" if partner.channel == "Carrot Quest / МАХ" else "telegram"
            self.assertEqual(ROUTES[partner.slug].channel_type, expected)

    def test_owner_selected_profile_and_channel_are_required(self):
        max_route = FakeGateway([{"id": "456"}], [
            {"id": "123", "channel_name": "MAX", "channel_type": "max", "closed": False},
            {"id": "124", "channel_name": "TAW - отдел сопровождения",
             "channel_type": "telegram", "closed": False},
        ])
        target = resolve_partner(max_route, "olkhovskaya")
        self.assertEqual(target.channel_type, "max")
        self.assertEqual(max_route.verified[0][2], "Ольховская Евгения Александровна")
        self.assertEqual(max_route.verified[0][1], "123")

        telegram_route = FakeGateway([{"id": "456"}], [
            {"id": "123", "channel_name": "MAX", "channel_type": "max", "closed": True},
            {"id": "124", "channel_name": "TAW - отдел сопровождения",
             "channel_type": "telegram", "closed": False},
        ])
        self.assertEqual(resolve_partner(telegram_route, "pryamoy_reys").conversation_id, "124")

    def test_resolves_only_verified_max_profile(self):
        gateway = FakeGateway([{"id": "456"}], [
            {"id": "111", "channel_name": "Support", "channel_type": "telegram", "closed": False},
            {"id": "123", "channel_name": "MAX", "channel_type": "max", "closed": False},
        ])
        target = resolve_naumenko_max(gateway)
        self.assertEqual(target.conversation_id, "123")
        self.assertEqual(target.channel_type, "max")
        self.assertEqual(gateway.verified, [("456", "123", "Науменко Дмитрий", "MAX", "max")])

    def test_rejects_missing_or_ambiguous_max_conversations(self):
        for conversations in ([],
                              [{"id": "123", "channel_name": "MAX", "channel_type": "max", "closed": True}],
                              [{"id": str(i), "channel_name": "MAX", "channel_type": "max", "closed": False}
                               for i in (123, 124)]):
            gateway = FakeGateway([{"id": "456"}], conversations)
            with self.assertRaises(ReplyError):
                resolve_naumenko_max(gateway)
            self.assertEqual(gateway.verified, [])

    def test_novoselova_does_not_fall_back_to_open_telegram_dialog(self):
        selected = ROUTES["novoselova"]
        self.assertEqual(selected.user_id, "2197154370343142692")
        self.assertEqual(selected.conversation_id, "2198484920366532258")
        gateway = FakeGateway(
            [{"id": "1329359815733937940"}, {"id": selected.user_id}],
            {
                "1329359815733937940": [
                    {"id": "1329360356606215993", "channel_name": "TAW - отдел сопровождения",
                     "channel_type": "telegram", "closed": False},
                ],
                selected.user_id: [
                    {"id": selected.conversation_id, "channel_name": "MAX", "channel_type": "max", "closed": True},
                ],
            },
        )
        with self.assertRaises(ReplyError):
            resolve_partner(gateway, "novoselova")
        self.assertEqual(gateway.verified, [])

        gateway.conversations[selected.user_id][0]["closed"] = False
        target = resolve_partner(gateway, "novoselova")
        self.assertEqual((target.user_id, target.conversation_id),
                         (selected.user_id, selected.conversation_id))

    def test_rejects_ambiguous_profiles(self):
        gateway = FakeGateway([{"id": "456"}, {"id": "789"}], [])
        with self.assertRaises(ReplyError):
            resolve_naumenko_max(gateway)
        self.assertEqual(gateway.verified, [])

    def test_trushkova_uses_only_first_selected_max_dialog(self):
        selected = ROUTES["trushkova"]
        self.assertEqual(selected.user_id, "2286764686865073928")
        self.assertEqual(selected.conversation_id, "2292763924438714183")
        gateway = FakeGateway(
            [{"id": selected.user_id}, {"id": "1742802910334420635"}],
            {
                selected.user_id: [
                    {"id": selected.conversation_id, "channel_name": "MAX", "channel_type": "max", "closed": False},
                    {"id": "999", "channel_name": "MAX", "channel_type": "max", "closed": False},
                ],
                "1742802910334420635": [
                    {"id": "888", "channel_name": "MAX", "channel_type": "max", "closed": False},
                ],
            },
        )
        target = resolve_partner(gateway, "trushkova")
        self.assertEqual((target.user_id, target.conversation_id),
                         (selected.user_id, selected.conversation_id))

        gateway.conversations[selected.user_id][0]["closed"] = True
        with self.assertRaises(ReplyError):
            resolve_partner(gateway, "trushkova")


if __name__ == "__main__":
    unittest.main()
