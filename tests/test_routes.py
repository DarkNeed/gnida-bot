import json
import asyncio
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from pathlib import Path

from aiogram.types import Chat, ChatMemberOwner, Message, MessageEntity, PhotoSize, User
from aiogram.exceptions import TelegramRetryAfter
from aiogram.methods import SendMessage
from checkers import initial_board
from custom_commands import CUSTOM_COMMAND_OWNER_ID
from database import Database
from parsing import command_payload

from handlers.routes import (
    BASEMENT_RE,
    BASEMENT_LIST_RE,
    BASEMENT_DEMOTE_RE,
    BASEMENT_PROMOTE_RE,
    BASEMENT_RELEASE_RE,
    BUSINESS_ASSIGN_RE,
    ENTERPRISE_STATS_RE,
    CHAT_RE,
    CHALLENGE_RE,
    DUCK_RE,
    DUCK_SLAPS_RE,
    DEATH_NOTE_ERASE_RE,
    DEATH_NOTE_RE,
    FEMBOY_RE,
    BUSINESS_SUMMARY_RE,
    FRANCS_RE,
    FRANC_TRANSFER_RE,
    GAME_RE,
    GNIDA_RE,
    GNIDA_DIRECT_INSULT_RE,
    GNIDA_DIRECT_MEOW_RE,
    GNIDA_REPLY_INSULT_RE,
    GNIDA_REPLY_MEOW_RE,
    HUILO_RE,
    HEAVENLY_PUNISHMENT_RE,
    HEAVENLY_PUNISHMENT_HOURS,
    IMMUNITY_TEXT,
    KARGASTAN_RE,
    LEGS_RE,
    LIES_RE,
    JOKE_COOLDOWN_SECONDS,
    MAKE_SLAVE_RE,
    MAKE_SLAVE_REPLY_RE,
    MEOW_AUDIO_PATH,
    METAL_RASCALS_RE,
    MOSCOW_TZ,
    PIROJOK_BASEMENT_ESCAPE_RE,
    PIROJOK_ESCAPE_RE,
    PIROJOK_HIDE_RE,
    PISKA_MUTE_RE,
    PISKA_MUTE_SECONDS,
    PISYA_RE,
    POPA_RE,
    RANDOM_CHAT_PHRASES,
    RANDOM_PHRASE_COOLDOWN_SECONDS,
    RANDOM_PHRASE_RE,
    MODERATION_RE,
    CLEAR_RE,
    RESTORE_RE,
    SAFEBOORU_TAGS,
    SLEEPY_PROTECTION_TEXT,
    SILENCE_RE,
    SLAP_RE,
    SLAVE_MENU_RE,
    SLEEP_RE,
    SELL_RE,
    SLAVE_PRIORITY_RE,
    STATS_RE,
    TRANSFER_RE,
    TRAIN_RE,
    WHIP_RE,
    TrackingMiddleware,
    ART_THEFT_RE,
    art_theft_count,
    challenge_offer_keyboard,
    checkers_keyboard,
    chat_relay_payload,
    create_router,
    death_note_countdown_text,
    inline_game_types,
    media_accepts_caption,
    message_content,
    message_has_image,
    message_has_relayable_media,
    next_daily_group_message,
    random_message_schedule_times,
    random_message_service_day,
    random_message_window,
    silence_duration_seconds,
    resolve_target,
    parse_safebooru_count,
    select_safebooru_post,
    slave_tag,
    sleepy_attack_is_blocked,
    text_or_caption_regexp,
    is_chat_participant,
    user_is_immune,
)


class RoutePatternTests(unittest.TestCase):
    def test_slave_tag_links_to_telegram_id_even_when_username_is_stale(self):
        first = slave_tag(
            {"user_id": 101, "username": "Lord_of_LSD", "display_name": "Старый"}
        )
        second = slave_tag(
            {
                "user_id": 202,
                "username": "Lord_of_LSD",
                "display_name": "Текущий",
                "transfer_priority": 1,
            }
        )

        self.assertIn('href="tg://user?id=101"', first)
        self.assertIn('href="tg://user?id=202"', second)
        self.assertIn("<code>101</code>", first)
        self.assertIn("⭐", second)

    def test_inline_game_search_and_handlers(self):
        self.assertEqual(inline_game_types("шашки"), ["checkers"])
        self.assertEqual(inline_game_types("блэкджек"), ["blackjack"])
        self.assertEqual(inline_game_types("пере"), ["shootout"])
        self.assertEqual(
            inline_game_types("play"),
            ["random", "rps", "blackjack", "checkers", "shootout"],
        )
        router = create_router(SimpleNamespace(), kargassia_chat_id=-1001)
        inline_handlers = {
            handler.callback.__name__ for handler in router.inline_query.handlers
        }
        callback_handlers = {
            handler.callback.__name__ for handler in router.callback_query.handlers
        }
        self.assertIn("inline_challenge_query", inline_handlers)
        self.assertIn("accept_inline_challenge", callback_handlers)

    def test_pisya_joke_command(self):
        self.assertTrue(PISYA_RE.match("пися"))
        self.assertTrue(PISYA_RE.match("ПИСЯ!!!"))
        self.assertFalse(PISYA_RE.match("пися где-то в тексте"))

    def test_sleepy_chat_command_accepts_text_on_next_line(self):
        command = "/чат@GnidaBot\nДай пять"
        self.assertTrue(CHAT_RE.match(command))
        self.assertEqual(command_payload(command), "Дай пять")

    def test_chat_relay_shifts_formatting_using_utf16_offsets(self):
        payload, entities = chat_relay_payload(
            "/чат 👋 Жирно",
            [MessageEntity(type="bold", offset=8, length=5)],
        )
        self.assertEqual(payload, "👋 Жирно")
        self.assertEqual((entities[0].offset, entities[0].length), (3, 5))

    def test_chat_relay_clips_entities_covering_the_command(self):
        payload, entities = chat_relay_payload(
            "/чат Привет",
            [MessageEntity(type="bold", offset=0, length=11)],
        )
        self.assertEqual(payload, "Привет")
        self.assertEqual((entities[0].offset, entities[0].length), (0, 6))

    def test_slave_menu_accepts_russian_and_latin_commands(self):
        self.assertTrue(SLAVE_MENU_RE.match("/меню"))
        self.assertTrue(SLAVE_MENU_RE.match("/menu@GnidaBot"))
        self.assertFalse(SLAVE_MENU_RE.match("/men"))

    def test_sleepy_is_protected_from_cheto_and_kit_attacks(self):
        sleepy = "MisterSleeppy"
        cheto = User(id=1, is_bot=False, first_name="Cheto", username="cheto_neveru")
        kit = User(id=2, is_bot=False, first_name="Kit", username="Kit_kitovich23")
        stranger = User(id=3, is_bot=False, first_name="Other", username="someone")

        self.assertTrue(sleepy_attack_is_blocked(cheto, sleepy))
        self.assertTrue(sleepy_attack_is_blocked(kit, sleepy))
        self.assertFalse(sleepy_attack_is_blocked(stranger, sleepy))
        self.assertEqual(SLEEPY_PROTECTION_TEXT, "Не трожь отца!")

    def test_heavenly_punishment_lasts_one_hundred_hours(self):
        self.assertEqual(HEAVENLY_PUNISHMENT_HOURS, 100)

    def test_challenge_can_select_existing_games(self):
        self.assertIsNone(CHALLENGE_RE.match("Вызов").group(1))
        self.assertEqual(CHALLENGE_RE.match("Вызов кнб").group(1).casefold(), "кнб")
        self.assertIn(
            CHALLENGE_RE.match("Вызов блекджек!").group(1).casefold(),
            {"блекджек", "блэкджек"},
        )
        self.assertTrue(CHALLENGE_RE.match("Вызов блэкджек"))
        self.assertEqual(
            CHALLENGE_RE.match("Вызов шашки").group(1).casefold(), "шашки"
        )

    def test_friendly_game_can_select_existing_games(self):
        self.assertEqual(GAME_RE.match("Игра кнб").group(1).casefold(), "кнб")
        self.assertTrue(GAME_RE.match("ИГРА блэкджек!!!"))
        self.assertTrue(GAME_RE.match("игра шашки"))
        self.assertEqual(GAME_RE.match("Игра рандом").group(1).casefold(), "рандом")
        self.assertFalse(GAME_RE.match("Игра"))
        self.assertFalse(GAME_RE.match("Вызов кнб"))

    def test_checkers_keyboard_has_board_and_controls(self):
        challenge = {"challenger_id": 10, "opponent_id": 20}
        game = {
            "board": json.dumps(initial_board()),
            "turn_user_id": 20,
            "selected_square": None,
            "chain_square": None,
        }
        keyboard = checkers_keyboard(7, challenge, game)
        self.assertEqual(len(keyboard.inline_keyboard), 9)
        self.assertTrue(all(len(row) == 8 for row in keyboard.inline_keyboard[:8]))
        self.assertEqual(keyboard.inline_keyboard[0][0].callback_data, "ck:7:noop")
        self.assertEqual(keyboard.inline_keyboard[0][1].callback_data, "ck:7:1")

    def test_challenge_offer_has_accept_and_decline_buttons(self):
        keyboard = challenge_offer_keyboard(7, "bj")
        self.assertEqual(
            [button.callback_data for button in keyboard.inline_keyboard[0]],
            ["bj:7:accept", "bj:7:refuse"],
        )
        self.assertEqual(keyboard.inline_keyboard[1][0].callback_data, "bj:7:cancel")

    def test_leg_request_accepts_any_image_message(self):
        empty = {
            "photo": None,
            "document": None,
            "sticker": None,
            "animation": None,
        }
        self.assertTrue(
            message_has_image(SimpleNamespace(**(empty | {"photo": [object()]})))
        )
        self.assertTrue(
            message_has_image(
                SimpleNamespace(
                    **(
                        empty
                        | {
                            "document": SimpleNamespace(mime_type="image/png"),
                        }
                    )
                )
            )
        )
        self.assertTrue(
            message_has_image(SimpleNamespace(**(empty | {"sticker": object()})))
        )
        self.assertTrue(
            message_has_image(SimpleNamespace(**(empty | {"animation": object()})))
        )
        self.assertFalse(
            message_has_image(
                SimpleNamespace(
                    **(
                        empty
                        | {
                            "document": SimpleNamespace(mime_type="video/mp4"),
                        }
                    )
                )
            )
        )

    def test_chat_relay_recognizes_media_and_caption_support(self):
        photo = SimpleNamespace(photo=[object()])
        sticker = SimpleNamespace(sticker=object())
        empty = SimpleNamespace()
        self.assertTrue(message_has_relayable_media(photo))
        self.assertTrue(media_accepts_caption(photo))
        self.assertTrue(message_has_relayable_media(sticker))
        self.assertFalse(media_accepts_caption(sticker))
        self.assertFalse(message_has_relayable_media(empty))

    def test_message_content_uses_text_or_media_caption(self):
        self.assertEqual(
            message_content(SimpleNamespace(text="обычное сообщение", caption=None)),
            "обычное сообщение",
        )
        self.assertEqual(
            message_content(SimpleNamespace(text=None, caption="подпись к видео")),
            "подпись к видео",
        )

    def test_command_filter_matches_text_and_media_caption(self):
        command_filter = text_or_caption_regexp(MODERATION_RE)
        self.assertTrue(
            command_filter.resolve(
                SimpleNamespace(text="!мут @user 1 минута", caption=None)
            )
        )
        self.assertTrue(
            command_filter.resolve(
                SimpleNamespace(text=None, caption="!мут @user 1 минута")
            )
        )
        self.assertFalse(
            command_filter.resolve(SimpleNamespace(text=None, caption="просто видео"))
        )

    def test_joke_cooldown_is_two_minutes(self):
        self.assertEqual(JOKE_COOLDOWN_SECONDS, 120)

    def test_daily_group_messages_follow_moscow_time(self):
        morning_time, morning_text = next_daily_group_message(
            datetime(2026, 8, 26, 9, 30, tzinfo=MOSCOW_TZ)
        )
        self.assertEqual((morning_time.hour, morning_time.minute), (10, 0))
        self.assertEqual(morning_text, "Утречка гниды")

        night_time, night_text = next_daily_group_message(
            datetime(2026, 8, 26, 10, 1, tzinfo=MOSCOW_TZ)
        )
        self.assertEqual((night_time.hour, night_time.minute), (0, 0))
        self.assertEqual(night_time.day, 27)
        self.assertEqual(night_text, "Спокойной ночи гниды")
        self.assertEqual(night_time.utcoffset(), timedelta(hours=3))

    def test_random_phrase_commands_and_schedule_stay_in_moscow_window(self):
        for text in (
            "Гнида скажи чё-то",
            "Гнида-бот скажи что-то",
            "Бот скажи чтото",
            "Бот расскажи что-нибудь!!!",
        ):
            self.assertTrue(RANDOM_PHRASE_RE.match(text))
        self.assertFalse(RANDOM_PHRASE_RE.match("скажи что-то"))
        self.assertGreaterEqual(len(RANDOM_CHAT_PHRASES), 30)
        self.assertEqual(RANDOM_PHRASE_COOLDOWN_SECONDS, 300)

        service_day = random_message_service_day(
            datetime(2026, 9, 17, 1, 30, tzinfo=MOSCOW_TZ)
        )
        self.assertEqual(service_day, "2026-09-16")
        start, end = random_message_window(service_day)
        scheduled = random_message_schedule_times(service_day, count=3)
        self.assertEqual(len(scheduled), len(set(scheduled)))
        self.assertTrue(all(start.timestamp() <= value < end.timestamp() for value in scheduled))

    def test_moderation_accepts_bang_prefix(self):
        self.assertTrue(MODERATION_RE.match("!мут @user 1 минута причина"))
        self.assertTrue(MODERATION_RE.match("!бан @user причина"))
        self.assertTrue(MODERATION_RE.match("!пред @user причина"))

    def test_death_note_commands_and_countdown_text(self):
        self.assertTrue(DEATH_NOTE_RE.match("Записать в тетрадь @user"))
        self.assertTrue(DEATH_NOTE_ERASE_RE.match("-стереть имя @user"))
        self.assertTrue(DEATH_NOTE_ERASE_RE.match("стереть имя @user"))
        self.assertFalse(DEATH_NOTE_ERASE_RE.match("отменить имя @user"))
        self.assertIn("🕒 Осталось 30 секунд", death_note_countdown_text("Тест", 30))

    def test_piska_mute_command_is_case_insensitive_and_allows_exclamations(self):
        self.assertTrue(PISKA_MUTE_RE.match("!Писька в рот"))
        self.assertTrue(PISKA_MUTE_RE.match("!пИсьКа В РоТ!!!!!"))
        self.assertTrue(PISKA_MUTE_RE.match("!!! ПИСЬКА В РОТ!!!"))
        self.assertFalse(PISKA_MUTE_RE.match("Писька в рот"))
        self.assertFalse(PISKA_MUTE_RE.match("!Писька в рот кому-нибудь"))

    def test_lies_command_accepts_name_variants_without_comma(self):
        for text in (
            "Гнида, Пиздит?",
            "Гнида-бот, Пиздит?",
            "Бот, Пиздит?",
            "Гнида, он пиздит?",
            "гнида он ПИЗДИТ",
        ):
            self.assertTrue(LIES_RE.match(text))
        self.assertFalse(LIES_RE.match("Гнида, он врёт?"))
        self.assertEqual(PISKA_MUTE_SECONDS, 24 * 60 * 60)

    def test_stats_accepts_both_names_and_prefixes(self):
        self.assertTrue(STATS_RE.match("!стата @user"))
        self.assertTrue(STATS_RE.match("/стат @user"))

    def test_restore_and_reputation_commands(self):
        self.assertTrue(RESTORE_RE.match("/разбан @user"))
        self.assertTrue(RESTORE_RE.match("!размут @user"))
        self.assertTrue(CLEAR_RE.match("/снять преды @user"))
        self.assertTrue(CLEAR_RE.match("/снять обвинения @user"))
        self.assertTrue(CLEAR_RE.match("/очистить репутацию @user"))

    def test_new_joke_phrases_are_case_insensitive(self):
        self.assertTrue(HUILO_RE.match("ХУЙЛО"))
        self.assertTrue(FEMBOY_RE.match("Дима фембой"))
        self.assertTrue(BASEMENT_RE.match("Забрать в Подвалград"))
        self.assertTrue(BASEMENT_RE.match("В подвалград"))

    def test_gnida_media_triggers_require_a_reply_or_direct_address(self):
        self.assertTrue(GNIDA_REPLY_INSULT_RE.match("ты гнида"))
        self.assertTrue(GNIDA_REPLY_INSULT_RE.match("Гнида боту — ты гнида"))
        self.assertTrue(GNIDA_DIRECT_INSULT_RE.match("Гнида бот гнида"))
        self.assertTrue(GNIDA_REPLY_MEOW_RE.match("мяукни"))
        self.assertTrue(GNIDA_DIRECT_MEOW_RE.match("Гнида мяукни"))
        self.assertTrue(GNIDA_DIRECT_MEOW_RE.match("Гнида бот мяукай"))
        self.assertFalse(GNIDA_DIRECT_MEOW_RE.match("мяукни"))

    def test_meow_voice_asset_is_telegram_compatible_opus(self):
        self.assertIn(b"OpusHead", MEOW_AUDIO_PATH.read_bytes()[:128])

    def test_joke_keywords_work_inside_messages(self):
        self.assertTrue(GNIDA_RE.search("Интересно, кто гнида сегодня?"))
        self.assertTrue(HUILO_RE.search("А он точно хуйло какое-то"))
        self.assertTrue(FEMBOY_RE.search("Все знают, что Дима фембой сегодня"))
        self.assertTrue(DUCK_RE.search("Говорят, Утин член огромный"))

    def test_basement_management_phrases(self):
        self.assertTrue(BASEMENT_LIST_RE.match("/подвалград"))
        self.assertTrue(BASEMENT_RELEASE_RE.match("/отпустить из подвалграда @user"))
        self.assertTrue(BASEMENT_RELEASE_RE.match("Отпустить из Подвалграда"))
        self.assertTrue(SLAP_RE.match("Леща @user"))
        self.assertTrue(BASEMENT_PROMOTE_RE.match("Повысить @user"))
        self.assertTrue(BASEMENT_DEMOTE_RE.match("Понизить @user"))
        self.assertTrue(TRAIN_RE.match("В паровозик"))
        self.assertTrue(TRAIN_RE.match("в ПОРОВОЗИК!!!"))
        self.assertTrue(POPA_RE.match("ПОПА"))

    def test_business_and_franc_patterns(self):
        self.assertTrue(FRANCS_RE.match("/франки"))
        self.assertTrue(FRANC_TRANSFER_RE.match("!перевести @user 20"))
        self.assertTrue(BUSINESS_SUMMARY_RE.match("Бордель"))
        self.assertTrue(BUSINESS_SUMMARY_RE.match("/хлопковое поле"))
        self.assertTrue(BUSINESS_ASSIGN_RE.match("В бордель @user"))
        self.assertTrue(BUSINESS_ASSIGN_RE.match("в хлопковое поле"))
        self.assertTrue(ENTERPRISE_STATS_RE.match("Стата предприятий"))
        self.assertTrue(SELL_RE.match("Продать!"))
        self.assertTrue(WHIP_RE.match("Удар кнутом"))
        self.assertTrue(WHIP_RE.match("кнут!!!"))

    def test_personal_trigger_phrases(self):
        self.assertTrue(ART_THEFT_RE.search("Я спизжу этот арт"))
        self.assertTrue(ART_THEFT_RE.search("Уже спиздил"))
        self.assertEqual(art_theft_count("Спизжу, спиздил и снова спизжу"), 3)
        self.assertTrue(HEAVENLY_PUNISHMENT_RE.match("Это кара небесная, сосунок!"))
        self.assertTrue(DUCK_SLAPS_RE.match("Давать леща 10 лет"))
        self.assertTrue(SLEEP_RE.match("Усыпить"))

    def test_dimon_silence_requires_caps_and_allows_stretched_phrase(self):
        self.assertTrue(SILENCE_RE.search("МОЛЧАТЬ"))
        self.assertTrue(SILENCE_RE.search("МОЛЧАТЬ!!!!!!"))
        self.assertTrue(SILENCE_RE.search("ну всё, МОЛЧААААААААТЬ!!!!"))
        self.assertTrue(SILENCE_RE.search("МОЛЧАААААААААТЬ ТВАРЬ!!!!"))
        self.assertTrue(SILENCE_RE.search("ЗАТКНИСЬ"))
        self.assertTrue(SILENCE_RE.search("да всё, ЗАТКНИИИИИИСЬ!!!!!!"))
        self.assertTrue(SILENCE_RE.search("ЗАААТТККНИИИССЬЬЬ!!!!"))
        self.assertFalse(SILENCE_RE.search("Молчать"))
        self.assertFalse(SILENCE_RE.search("молчааааать тварь"))
        self.assertFalse(SILENCE_RE.search("Заткнись"))
        self.assertFalse(SILENCE_RE.search("заткниииись"))

    def test_each_silence_word_adds_three_minutes(self):
        self.assertEqual(silence_duration_seconds("МОЛЧАТЬ"), 180)
        self.assertEqual(silence_duration_seconds("МОЛЧААААТЬ!!!!!!"), 180)
        self.assertEqual(silence_duration_seconds("МОЛЧАТЬ ЗАТКНИСЬ"), 360)
        self.assertEqual(
            silence_duration_seconds("ЗАТКНИИИИСЬ, МОЛЧАТЬ! ЗАТКНИСЬ!"),
            540,
        )
        self.assertEqual(silence_duration_seconds("молчать Заткнись"), 0)

    def test_special_command_phrases(self):
        command = (
            "Пусть звенят позолоченные кранчики самоваров 8 народов. "
            "Божественный ебатель самоваров @Kit_kitovich23.\n"
            "Выеби эту ньюху за Каргастан"
        )
        self.assertTrue(KARGASTAN_RE.match(command))
        self.assertTrue(LEGS_RE.match("Скинь ножки"))

    def test_slave_management_commands(self):
        self.assertTrue(TRANSFER_RE.match("/передать @slave @owner"))
        self.assertTrue(SLAVE_PRIORITY_RE.match("/приоритет @slave"))
        self.assertTrue(SLAVE_PRIORITY_RE.match("!снять приоритет @slave"))
        self.assertTrue(MAKE_SLAVE_RE.match("/сделать @user1 рабом @user2"))
        self.assertTrue(MAKE_SLAVE_REPLY_RE.match("/сделать рабом @owner"))

    def test_metal_rascals_command(self):
        self.assertTrue(METAL_RASCALS_RE.match("Металлические поганцы"))
        self.assertEqual(SAFEBOORU_TAGS, "murder_drones rating:safe")

    def test_pirojok_personal_commands(self):
        self.assertTrue(PIROJOK_ESCAPE_RE.match("Съебаться"))
        self.assertTrue(PIROJOK_HIDE_RE.match("Спрятаться!"))
        self.assertTrue(
            PIROJOK_BASEMENT_ESCAPE_RE.match("Съебаться с Подвалграда")
        )

    def test_safebooru_count_comes_from_real_result_set(self):
        self.assertEqual(parse_safebooru_count('<posts count="317" offset="0"/>'), 317)
        with self.assertRaises(ValueError):
            parse_safebooru_count('<posts count="0" offset="0"/>')
        with self.assertRaises(ValueError):
            parse_safebooru_count("not xml")

    def test_safebooru_selector_keeps_only_safe_static_art(self):
        post = select_safebooru_post(
            {
                "post": [
                    {"id": 1, "rating": "e", "file_url": "https://x/unsafe.jpg"},
                    {"id": 2, "rating": "s", "file_url": "https://x/video.webm"},
                    {"id": 3, "rating": "safe", "sample_url": "//x/art.jpg"},
                ]
            }
        )
        self.assertEqual(post["id"], 3)
        self.assertEqual(post["selected_url"], "https://x/art.jpg")

    def test_kit_is_immune_case_insensitively(self):
        user = User(id=77, is_bot=False, first_name="Kit", username="KIT_Kitovich23")
        self.assertTrue(user_is_immune(user))
        self.assertIn("@Kit_kitovich23", IMMUNITY_TEXT)


class TargetResolutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_pirojok_escape_does_not_remove_ownership(self):
        database=SimpleNamespace(get_owner=AsyncMock(return_value={'owner_id':11}),release_slave=AsyncMock())
        router=create_router(database,kargassia_chat_id=None)
        handler=next(h.callback for h in router.message.handlers if h.callback.__name__=='pirojok_escape')
        message=SimpleNamespace(chat=Chat(id=-1001,type='supergroup'),
            from_user=User(id=20,is_bot=False,first_name='Пирожок',username='pirojoksostajem'),answer=AsyncMock())
        await handler(message)
        message.answer.assert_awaited_once_with('Самостоятельный побег из рабства отключён.')
        database.get_owner.assert_awaited_once_with(-1001,20)
        database.release_slave.assert_not_called()

    async def test_owner_can_self_ban_without_telegram_admin_role(self):
        database = SimpleNamespace(record_action=AsyncMock())
        router = create_router(database, kargassia_chat_id=None)
        handler = next(h.callback for h in router.message.handlers if h.callback.__name__ == "moderation")
        bot = SimpleNamespace(get_chat_member=AsyncMock(return_value=None), ban_chat_member=AsyncMock())
        message = SimpleNamespace(
            chat=Chat(id=-1001, type="supergroup"), text="!бан себя тест",
            from_user=User(id=CUSTOM_COMMAND_OWNER_ID, is_bot=False, first_name="Владелец"),
            reply_to_message=None, caption=None, answer=AsyncMock(), sender_chat=None,
        )
        await handler(message, bot)
        bot.get_chat_member.assert_not_awaited()
        bot.ban_chat_member.assert_awaited_once_with(-1001, CUSTOM_COMMAND_OWNER_ID)
        database.record_action.assert_awaited_once_with(
            -1001, CUSTOM_COMMAND_OWNER_ID, "ban", "тест", CUSTOM_COMMAND_OWNER_ID
        )
        bot.ban_chat_member.reset_mock()
        message.from_user = User(id=20, is_bot=False, first_name="Участник")
        await handler(message, bot)
        bot.get_chat_member.assert_awaited_once_with(-1001, 20)
        bot.ban_chat_member.assert_not_awaited()

    async def test_delete_checks_requester_and_exact_bot_reply(self):
        router = create_router(SimpleNamespace(), kargassia_chat_id=None)
        handler = next(h.callback for h in router.message.handlers if h.callback.__name__ == "delete_bot_reply")
        actor = User(id=CUSTOM_COMMAND_OWNER_ID, is_bot=False, first_name="Владелец")
        member = User(id=20, is_bot=False, first_name="Участник")
        bot = SimpleNamespace(id=44, get_chat_member=AsyncMock(return_value=None), delete_message=AsyncMock())
        chat = Chat(id=-1001, type="supergroup")
        reply = SimpleNamespace(chat=chat, message_id=42, sender_chat=None, from_user=User(id=44, is_bot=True, first_name="Бот"))
        message = SimpleNamespace(chat=chat, from_user=actor, sender_chat=None, reply_to_message=reply, answer=AsyncMock())
        await handler(message, bot)
        bot.delete_message.assert_awaited_once_with(chat.id, 42)
        bot.get_chat_member.assert_not_awaited()
        bot.delete_message.reset_mock()
        message.from_user = member
        await handler(message, bot)
        bot.delete_message.assert_not_awaited()
        bot.get_chat_member.return_value = ChatMemberOwner(status="creator", user=member, is_anonymous=False)
        await handler(message, bot)
        bot.delete_message.assert_awaited_once_with(chat.id, 42)
        bot.delete_message.reset_mock()
        reply.from_user = User(id=45, is_bot=True, first_name="Другой бот")
        await handler(message, bot)
        bot.delete_message.assert_not_awaited()

    async def test_friendly_rps_does_not_transfer_losers_slave(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "friendly.sqlite3")
            await database.connect()
            await database.upsert_chat(1, "Тестовый чат")
            challenger = User(
                id=10, is_bot=False, first_name="Победитель", username="winner"
            )
            opponent = User(
                id=20, is_bot=False, first_name="Проигравший", username="loser"
            )
            await database.upsert_user(1, 10, challenger.username, challenger.full_name)
            await database.upsert_user(1, 20, opponent.username, opponent.full_name)
            await database.upsert_user(1, 30, "slave", "Раб")
            await database.force_enslave(1, 30, 20)
            challenge_id = await database.create_challenge(
                1, 10, 20, game_type="rps", friendly=True
            )
            await database.set_challenge_message(challenge_id, 100)
            router = create_router(database, kargassia_chat_id=None)
            handler = next(
                item.callback
                for item in router.callback_query.handlers
                if item.callback.__name__ == "rps_callback"
            )
            bot = SimpleNamespace(edit_message_text=AsyncMock())
            winner_click = SimpleNamespace(
                data=f"rps:{challenge_id}:rock",
                from_user=challenger,
                answer=AsyncMock(),
            )
            loser_click = SimpleNamespace(
                data=f"rps:{challenge_id}:scissors",
                from_user=opponent,
                answer=AsyncMock(),
            )

            try:
                await handler(winner_click, bot)
                await handler(loser_click, bot)

                owner = await database.get_owner(1, 30)
                self.assertEqual(owner["owner_id"], 20)
                final_text = bot.edit_message_text.await_args.args[0]
                self.assertIn("Дружеская игра — рабство не изменилось", final_text)
            finally:
                await database.close()

    async def test_mute_command_accepts_week_without_number(self):
        row = {"user_id": 20, "display_name": "Участник", "username": "member"}
        database = SimpleNamespace(
            upsert_user=AsyncMock(), get_user=AsyncMock(return_value=row),
            resolve_user=AsyncMock(return_value=row), record_action=AsyncMock(),
        )
        router = create_router(database, kargassia_chat_id=None)
        handler = next(
            item.callback for item in router.message.handlers
            if item.callback.__name__ == "moderation"
        )
        admin = User(id=10, is_bot=False, first_name="Админ", username="admin")
        target = User(id=20, is_bot=False, first_name="Участник", username="member")
        bot = SimpleNamespace(
            get_chat_member=AsyncMock(return_value=ChatMemberOwner(
                status="creator", user=admin, is_anonymous=False,
            )),
            restrict_chat_member=AsyncMock(),
        )
        for command, reply, reason in (
            ("!мут неделя", SimpleNamespace(from_user=target, sender_chat=None), "не указана"),
            ("!мут @member неделя флуд", None, "флуд"),
        ):
            with self.subTest(command=command):
                bot.restrict_chat_member.reset_mock()
                database.record_action.reset_mock()
                message = SimpleNamespace(
                    text=command, caption=None, chat=SimpleNamespace(id=-1001, type="supergroup"),
                    from_user=admin, reply_to_message=reply, answer=AsyncMock(),
                )
                before = datetime.now(timezone.utc)
                await handler(message, bot)
                after = datetime.now(timezone.utc)

                bot.restrict_chat_member.assert_awaited_once()
                args, kwargs = bot.restrict_chat_member.await_args
                self.assertEqual(args, (-1001, 20))
                self.assertGreaterEqual(kwargs["until_date"], before + timedelta(weeks=1))
                self.assertLessEqual(kwargs["until_date"], after + timedelta(weeks=1))
                database.record_action.assert_awaited_once_with(
                    -1001, 20, "mute", reason, 10, duration_seconds=604800,
                    active_until=int(kwargs["until_date"].timestamp()),
                )
                self.assertIn("мут на 1 нед.", message.answer.await_args.args[0])

    async def test_piska_command_mutes_replied_user_for_one_day(self):
        database = SimpleNamespace(
            upsert_user=AsyncMock(),
            record_action=AsyncMock(),
        )
        router = create_router(database, kargassia_chat_id=None)
        handler = next(
            item.callback
            for item in router.message.handlers
            if item.callback.__name__ == "piska_mute"
        )
        admin = User(id=10, is_bot=False, first_name="Админ", username="admin")
        target = User(id=20, is_bot=False, first_name="Участник", username="member")
        bot = SimpleNamespace(
            get_chat_member=AsyncMock(
                return_value=ChatMemberOwner(
                    status="creator",
                    user=admin,
                    is_anonymous=False,
                )
            ),
            restrict_chat_member=AsyncMock(),
        )
        message = SimpleNamespace(
            text="!ПиСьКа в РоТ!!!",
            caption=None,
            chat=SimpleNamespace(id=-1001, type="supergroup"),
            from_user=admin,
            reply_to_message=SimpleNamespace(from_user=target, sender_chat=None),
            answer=AsyncMock(),
        )

        before = datetime.now(timezone.utc).timestamp()
        await handler(message, bot)
        after = datetime.now(timezone.utc).timestamp()

        bot.restrict_chat_member.assert_awaited_once()
        mute_until = bot.restrict_chat_member.await_args.kwargs["until_date"].timestamp()
        self.assertGreaterEqual(mute_until, before + PISKA_MUTE_SECONDS)
        self.assertLessEqual(mute_until, after + PISKA_MUTE_SECONDS)
        database.record_action.assert_awaited_once()
        self.assertEqual(database.record_action.await_args.args[2], "mute")
        self.assertEqual(
            database.record_action.await_args.kwargs["duration_seconds"],
            PISKA_MUTE_SECONDS,
        )
        self.assertIn("понадобятся сутки 🤭", message.answer.await_args.args[0])

    async def test_inline_offer_can_be_accepted_into_persistent_rps_game(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "inline.sqlite3")
            await database.connect()
            router = create_router(database, kargassia_chat_id=-1001)
            handler = next(
                item.callback
                for item in router.callback_query.handlers
                if item.callback.__name__ == "accept_inline_challenge"
            )
            challenger = User(
                id=10, is_bot=False, first_name="Первый", username="first"
            )
            opponent = User(
                id=20, is_bot=False, first_name="Второй", username="second"
            )
            from handlers.routes import PRIVATE_GAMES_SCOPE
            await database.upsert_user(PRIVATE_GAMES_SCOPE,10,'first','Первый',touch=False)

            async def chat_member(_chat_id, user_id):
                user = challenger if user_id == challenger.id else opponent
                return SimpleNamespace(status="member", user=user)

            bot = SimpleNamespace(
                get_chat_member=AsyncMock(side_effect=chat_member),
                edit_message_text=AsyncMock(),
            )
            callback = SimpleNamespace(
                data="ia:10:rps",
                inline_message_id="inline-message-1",
                from_user=opponent,
                answer=AsyncMock(),
            )
            tasks_before = set(asyncio.all_tasks())

            try:
                await handler(callback, bot)
                challenge = database.connection.execute(
                    "SELECT * FROM challenges WHERE status='active'"
                ).fetchone()
                self.assertIsNotNone(challenge)
                self.assertEqual(challenge["challenger_id"], 10)
                self.assertEqual(challenge["opponent_id"], 20)
                self.assertEqual(challenge["inline_message_id"], "inline-message-1")
                self.assertEqual(challenge["chat_id"], PRIVATE_GAMES_SCOPE)
                self.assertTrue(challenge["friendly"])
                bot.get_chat_member.assert_not_awaited()
                self.assertEqual(
                    bot.edit_message_text.await_args.kwargs["inline_message_id"],
                    "inline-message-1",
                )
                callback.answer.assert_awaited_with("Вызов принят")
            finally:
                spawned = [
                    task
                    for task in asyncio.all_tasks()
                    if task not in tasks_before and task is not asyncio.current_task()
                ]
                for task in spawned:
                    task.cancel()
                await asyncio.gather(*spawned, return_exceptions=True)
                await database.close()

    async def test_inline_query_builds_five_personal_game_cards(self):
        router = create_router(SimpleNamespace(upsert_user=AsyncMock()), kargassia_chat_id=None)
        handler = next(
            item.callback
            for item in router.inline_query.handlers
            if item.callback.__name__ == "inline_challenge_query"
        )
        query = SimpleNamespace(
            query="play",
            from_user=User(
                id=10,
                is_bot=False,
                first_name="Игрок",
                username="player",
            ),
            answer=AsyncMock(),
        )

        await handler(query, SimpleNamespace(token="test-token"))

        results = query.answer.await_args.args[0]
        self.assertEqual(len(results), 5)
        self.assertEqual(
            results[-2].reply_markup.inline_keyboard[0][0].callback_data,
            "ia:10:checkers",
        )
        self.assertEqual(results[-1].title, "Перестрелка")
        self.assertRegex(results[-1].reply_markup.inline_keyboard[0][0].callback_data, r"^dshot-invite:10:accept:[0-9a-f]{20}$")
        self.assertEqual(query.answer.await_args.kwargs["cache_time"], 0)
        self.assertTrue(query.answer.await_args.kwargs["is_personal"])

    async def test_tracking_middleware_silently_tracks_dermodemoon_photo(self):
        database = SimpleNamespace(
            upsert_chat=AsyncMock(),
            upsert_user=AsyncMock(),
            complete_leg_requests=AsyncMock(return_value=1),
        )
        handler = AsyncMock(return_value="handled")
        photo = Message(
            message_id=1,
            date=datetime.now(timezone.utc),
            chat=Chat(id=-1001, type="supergroup", title="Тест"),
            from_user=User(
                id=42,
                is_bot=False,
                first_name="Участник",
                username="DerModemoon",
            ),
            photo=[
                PhotoSize(
                    file_id="photo-id",
                    file_unique_id="unique-photo-id",
                    width=100,
                    height=100,
                )
            ],
        )

        result = await TrackingMiddleware(database)(handler, photo, {})

        self.assertEqual(result, "handled")
        database.complete_leg_requests.assert_awaited_once_with(-1001, 42)

    async def test_own_bot_can_be_selected_when_explicitly_allowed(self):
        replied_bot = User(id=777, is_bot=True, first_name="Гнида-бот")
        message = SimpleNamespace(
            chat=SimpleNamespace(id=-1001),
            reply_to_message=SimpleNamespace(from_user=replied_bot, sender_chat=None),
            answer=AsyncMock(),
        )
        database = SimpleNamespace(upsert_user=AsyncMock(), resolve_user=AsyncMock())

        target = await resolve_target(
            message, database, "", allowed_bot_id=replied_bot.id
        )

        self.assertEqual(target, (777, "Гнида-бот", ""))
        database.upsert_user.assert_awaited_once()

    async def test_users_who_left_are_not_chat_participants(self):
        bot = SimpleNamespace(
            get_chat_member=AsyncMock(return_value=SimpleNamespace(status="left"))
        )
        self.assertFalse(await is_chat_participant(bot, -1001, 42))

    async def test_restricted_non_member_is_not_chat_participant(self):
        bot = SimpleNamespace(
            get_chat_member=AsyncMock(
                return_value=SimpleNamespace(status="restricted", is_member=False)
            )
        )
        self.assertFalse(await is_chat_participant(bot, -1001, 42))

    async def test_spaced_reply_duration_is_not_treated_as_user_id(self):
        replied_user = User(id=42, is_bot=False, first_name="Сон")
        message = SimpleNamespace(
            chat=SimpleNamespace(id=-1001),
            reply_to_message=SimpleNamespace(from_user=replied_user, sender_chat=None),
            answer=AsyncMock(),
        )
        database = SimpleNamespace(upsert_user=AsyncMock(), resolve_user=AsyncMock())

        target = await resolve_target(message, database, "1 минута")

        self.assertEqual(target, (42, "Сон", "1 минута"))
        database.resolve_user.assert_not_awaited()

    async def test_username_can_override_reply_target(self):
        replied_user = User(id=42, is_bot=False, first_name="Сон")
        row = {"user_id": 99, "display_name": "Другой"}
        message = SimpleNamespace(
            chat=SimpleNamespace(id=-1001),
            reply_to_message=SimpleNamespace(from_user=replied_user, sender_chat=None),
            answer=AsyncMock(),
        )
        database = SimpleNamespace(upsert_user=AsyncMock(), resolve_user=AsyncMock(return_value=row))

        target = await resolve_target(message, database, "@other причина")

        self.assertEqual(target, (99, "Другой", "причина"))


class ChatRelayTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.database = SimpleNamespace(
            relay_chat_ids=AsyncMock(return_value=[-1002, -1001, -1003, 10]),
            selected_menu_chat=AsyncMock(return_value=-1002),
            list_menu_chats=AsyncMock(return_value=[
                {"chat_id": -1001, "title": "Каргассия"},
                {"chat_id": -1002, "title": "Выбранная группа"},
            ]),
        )
        router = create_router(self.database, kargassia_chat_id=-1001)
        self.handler = next(
            item.callback for item in router.message.handlers
            if item.callback.__name__ == "sleepy_chat"
        )
        self.announcement=next(item.callback for item in router.message.handlers if item.callback.__name__=='sleepy_announcement')
        self.user = User(
            id=CUSTOM_COMMAND_OWNER_ID, is_bot=False, first_name="Владелец", username="new_account"
        )
        self.bot = SimpleNamespace(
            copy_message=AsyncMock(), send_message=AsyncMock(),
            get_chat_member=AsyncMock(return_value=SimpleNamespace(status="member")),
        )

    def message(self, *, text=None, caption=None, entities=None,
                caption_entities=None, photo=None, reply_to_message=None):
        return SimpleNamespace(
            text=text, caption=caption, entities=entities,
            caption_entities=caption_entities, photo=photo,
            reply_to_message=reply_to_message,
            chat=SimpleNamespace(id=self.user.id, type="private"), message_id=123,
            from_user=self.user, answer=AsyncMock(),
        )

    async def test_text_relay_preserves_formatted_entities(self):
        message = self.message(
            text="/чат 👋 Жирно",
            entities=[MessageEntity(type="bold", offset=8, length=5)],
        )
        await self.handler(message, self.bot)
        kwargs = self.bot.send_message.await_args.kwargs
        self.assertEqual(self.bot.send_message.await_args.args, (-1002, "👋 Жирно"))
        self.assertEqual((kwargs["entities"][0].offset, kwargs["entities"][0].length), (3, 5))
        self.bot.get_chat_member.assert_awaited_once_with(-1002, self.user.id)
        self.assertEqual(message.answer.await_args.args[0], "Отправлено в «Выбранная группа».")

    async def test_media_with_only_command_does_not_show_it_as_caption(self):
        message = self.message(
            caption="/чат", photo=[object()],
            caption_entities=[MessageEntity(type="bot_command", offset=0, length=4)],
        )
        await self.handler(message, self.bot)
        kwargs = self.bot.copy_message.await_args.kwargs
        self.assertEqual(kwargs["chat_id"], -1002)
        self.assertEqual(kwargs["caption"], "\u200b")
        self.assertEqual(kwargs["caption_entities"], [])
        self.bot.send_message.assert_not_awaited()

    async def test_media_caption_relay_preserves_formatting(self):
        message = self.message(
            caption="/чат Привет", photo=[object()],
            caption_entities=[MessageEntity(type="bold", offset=5, length=6)],
        )
        await self.handler(message, self.bot)
        kwargs = self.bot.copy_message.await_args.kwargs
        self.assertEqual(kwargs["caption"], "Привет")
        self.assertEqual((kwargs["caption_entities"][0].offset,
                          kwargs["caption_entities"][0].length), (0, 6))

    async def test_relay_does_not_fall_back_to_kargassia_without_a_valid_selection(self):
        for selected, status in ((None, "member"), (-1003, "member"), (-1002, "left")):
            with self.subTest(selected=selected, status=status):
                self.database.selected_menu_chat.return_value = selected
                self.bot.get_chat_member.return_value = SimpleNamespace(status=status)
                message = self.message(text="/чат Привет")
                await self.handler(message, self.bot)
                self.assertIn("Выбрать чат", message.answer.await_args.args[0])
        self.bot.send_message.assert_not_awaited()
        self.bot.copy_message.assert_not_awaited()

    async def test_relay_reads_the_current_selection_on_every_send(self):
        await self.handler(self.message(text="/чат Первое"), self.bot)
        self.database.selected_menu_chat.return_value = -1001
        await self.handler(self.message(text="/чат Второе"), self.bot)
        self.assertEqual([call.args for call in self.bot.send_message.await_args_list],
                         [(-1002, "Первое"), (-1001, "Второе")])

    async def test_reply_to_media_uses_formatted_command_as_new_caption(self):
        source = self.message(caption="Старая подпись", photo=[object()])
        source.message_id = 456
        message = self.message(
            text="/чат Новая подпись",
            entities=[MessageEntity(type="bold", offset=5, length=13)],
            reply_to_message=source,
        )
        await self.handler(message, self.bot)
        kwargs = self.bot.copy_message.await_args.kwargs
        self.assertEqual(kwargs["message_id"], 456)
        self.assertEqual(kwargs["caption"], "Новая подпись")
        self.assertEqual((kwargs["caption_entities"][0].offset,
                          kwargs["caption_entities"][0].length), (0, 13))

    async def test_announcement_preserves_media_and_only_targets_reachable_chats(self):
        self.bot.id=9000
        self.bot.get_chat_member=AsyncMock(side_effect=lambda chat,user: SimpleNamespace(status='left' if chat==-1003 else 'member'))
        message=self.message(caption='/оповещение 👋 Новости',photo=[object()],
            caption_entities=[MessageEntity(type='bold',offset=15,length=7)])
        await self.announcement(message,self.bot)
        calls=[c.kwargs for c in self.bot.copy_message.await_args_list]
        self.assertEqual([c['chat_id'] for c in calls],[-1002,-1001])
        self.assertTrue(all(c['caption']=='👋 Новости' and c['caption_entities'][0].offset==3 for c in calls))
        self.bot.send_message.assert_not_awaited()
        self.assertIn('доставлено в 2 из 3',message.answer.await_args.args[0])

    async def test_announcement_does_not_resend_media_when_follow_up_text_is_throttled(self):
        self.database.relay_chat_ids.return_value=[-1001]
        self.bot.id=9000
        self.bot.get_chat_member=AsyncMock(return_value=SimpleNamespace(status='administrator'))
        sticker=self.message()
        sticker.sticker=object()
        message=self.message(text='/оповещение Новость',reply_to_message=sticker)
        self.bot.send_message.side_effect=[
            TelegramRetryAfter(SendMessage(chat_id=-1001,text='Новость'),'retry',retry_after=0),
            None,
        ]
        await self.announcement(message,self.bot)
        self.bot.copy_message.assert_awaited_once()
        self.assertEqual(self.bot.send_message.await_count,2)

    async def test_relay_does_not_authorize_the_old_username(self):
        message=self.message(text='/оповещение Новость')
        message.from_user=self.user.model_copy(update={'id': 42, 'username':'MisterSleeppy'})
        await self.announcement(message,self.bot)
        message.text = '/чат Новость'
        await self.handler(message,self.bot)
        self.database.relay_chat_ids.assert_not_awaited()
        self.bot.send_message.assert_not_awaited()


class RelayChatMembershipTests(unittest.IsolatedAsyncioTestCase):
    async def test_registry_merges_known_groups_and_live_channels(self):
        with tempfile.TemporaryDirectory() as directory:
            db=Database(Path(directory)/'relay.sqlite3')
            await db.connect()
            try:
                await db.upsert_chat(-1001,'Группа')
                await db.upsert_chat(-1002,'Старая группа')
                await db.record_relay_chat(-1002,False,2)
                await db.record_relay_chat(-1002,True,1)
                await db.record_relay_chat(-1003,True,3)
                await db.upsert_chat(10,'Личный чат')
                self.assertEqual(await db.relay_chat_ids(),[-1003,-1001])
            finally:
                await db.close()


if __name__ == "__main__":
    unittest.main()
