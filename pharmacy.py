"""Fictional chat pharmacy. Inventory, production and replies are scoped to a group."""

import json
from collections import Counter
from functools import lru_cache
from pathlib import Path
import random
import re
import secrets
import time

from pharmacy_lab import DIFFICULTY_FULL_COST, DIFFICULTY_START_COST, challenge_for, verdict
from pharmacy_amphetamine import SONGS
from pharmacy_stock import BREAK_EVEN, LEGACY_QUALITY, PharmacyStockMixin, batch_buyback

COMPONENTS = {
    'label': ('Пустой блистер', 30, 'Инструкция потеряна. Побочные эффекты на месте.', 'form', 'Приёмник щёлкает. Это тара.'),
    'paste': ('Серая паста', 90, '«Не для внутреннего применения». Написано внутри.', 'calm', 'Шум стихает, даже если раньше его не было.'),
    'powder': ('Чёрный осадок', 220, 'Единственное, что осталось после проверки.', 'void', 'На дне остаётся пятно, на котором не держится свет.'),
    'gum': ('Мёртвая жвачка', 450, 'Вкус держится дольше, чем гарантия на человека.', 'calm', 'Прилипает намертво, потом стыдливо отваливается.'),
    'syrup': ('Просроченный сироп', 800, 'Срок вышел. Сироп отказывается.', 'awake', 'В приёмнике начинается шумная перепалка.'),
    'wax': ('Больничный воск', 1500, 'Пахнет коридором, в котором тебе сказали подождать.', 'form', 'Меняет форму, а характер оставляет прежним.'),
    'tablet': ('Бракованная таблетка', 2800, 'Сработала на отделе контроля качества.', 'awake', 'Приёмник вздрагивает и требует делать перерыв.'),
    'noise': ('Шум в таблетках', 5000, 'Открывай тихо: он и так злой.', 'awake', 'Изнутри кто-то убавляет звук, но не получается.'),
    'fridge': ('Жидкость из холодильника', 9000, 'Кто-то подписал «моё». Мы не стали выяснять, кто.', 'void', 'Изнутри холодно. Снаружи — неловко.'),
    'ampoule': ('Последняя ампула', 15000, 'В отделении их было две. Первая объясняет, почему эта последняя.', 'void', 'Машинка ненадолго перестаёт дышать.'),
}
MATERIALS = {k: v[0] for k, v in COMPONENTS.items()}
PRICES = {k: v[1] for k, v in COMPONENTS.items()}
MATERIAL_QUALITY = dict(zip(MATERIALS, (58, 62, 66, 72, 78, 83, 89, 94, 99, 100), strict=True))
MACHINES = {
    'heat': dict(name='Варочная установка', price=2200, desc='Не выключается, если смотреть с осуждением.'),
    'press': dict(name='Пресс «Убедительная форма»', price=3800, desc='Сжимает вещество и занижает ожидания.'),
}
STOCK_LIMIT = 16
PRODUCTS = {
    'melatrakhin': dict(name='Мелатрахин', note='Для тех, кому стыдно спать трезвым свидетелем.'),
    'sovestin': dict(name='Совестин', note='От навязчивого желания написать бывшим. Заменяет его другими желаниями.'),
    'necroglycine': dict(name='Некроглицин', note='Для бесед с людьми, которые уже передумали отвечать.'),
    'depressants': dict(name='Депрессанты', note='От необоснованного оптимизма. Обоснованный тоже под угрозой.'),
    'zigacin': dict(name='Зигацин', note='Чем меньше знаешь, тем увереннее споришь.'),
    'mephedrone': dict(name='Мефедрон', note='Внутри шум. Иногда шум чего-то от тебя хочет.'),
    'heroin': dict(name='Героин', note='Режим «Не беспокоить», который включился сам.'),
    'cocaine': dict(name='Кокаин', note='Срочное решение всех проблем. Проблемы просят не включать их в рассылку.'),
    'amphetamine': dict(name='Амфетамин', note='Ритм держится до рассвета. Слова живут своей жизнью.'),
    'otpusk': dict(name='Отпускол', note='Отдохнуть можно. Вернуться — по согласованию.'),
    'delay': dict(name='Отсрочин', note='Не отменяет последствия. Переносит их на рабочее время.'),
}
QUALITY_ALIASES = {
    'clean': ('чистая', 'чистый', 'чистое'),
    'standard': ('обычная', 'обычный', 'обычное'),
    'rough': ('кривая', 'кривой', 'кривое'),
}
LAB_TTL = 120

# In each scene, the second string is a shot description, not an image attachment.
SCENES = {
    'melatrakhin': {
        'normal': (
            ('Ты наконец-то уснул с человеком, которому доверяешь. Утром выяснилось, что это манекен из секс-шопа. Из вас двоих только он не пожалел.', 'Манекен на краю кровати смотрит в окно. В пепельнице — твои планы на отношения.'),
            ('Ночной кошмар попросил перенести встречу на четверг: у него выгорание. Теперь у тебя будильник на два часа ночи и созвон с демоном из отдела кадров.', 'Одинокий ноутбук. На заставке видеозвонка — «Вы в комнате ожидания».'),
            ('Ты выключил телефон и впервые за год выспался. Утром оказалось, что это всё ещё тот же вечер. Понедельник просто отказался отпускать тебя без объяснительной.', 'Часы показывают 23:59. На кухонном календаре заклеены все вторники.'),
        ),
        'side': (
            ('Ты написал бывшим «я изменился». Манекен взял телефон и ответил за всех: «К сожалению, нет».', 'Синяя подсветка экрана. У манекена теперь очки и доступ к переписке.'),
            ('Вместо снов тебе показали рекламную паузу из собственной жизни. Судя по отзывам, даже на распродаже её никто не купил.', 'Телеэкран с крупным «−90%». Пульт лежит в закрытом гробу.'),
        ),
        'rare': (
            ('Во сне ты получил премию «За отсутствие тревоги». Медаль забрали, как только ты спросил, не перепутали ли они победителя.', 'Торжественный зал. Аплодирует только человек с твоей фотографией на бейдже.'),
            ('Ты проспал ровно восемь часов. Кто-то другой всё это время отвечал с твоего телефона. Теперь тебя повысили, простили и пригласили на чужой развод.', 'Утреннее окно. На тумбочке: ключ, приглашение в суд и «спасибо за вчера».'),
        ),
    },
    'sovestin': {
        'normal': (
            ('В три ночи совесть постучала в дверь. Ты не открыл. Она просунула под дверь распечатку твоих сообщений за 2018 год и ушла, насвистывая.', 'Тёмная прихожая. Из-под двери тянется длинная бумажная лента.'),
            ('Ты решил закрыть все гештальты. Один оказался ломбардом и вернул тебе заложенное достоинство. Без коробки и с трещиной.', 'Тусклая витрина. Между кольцом и дрелью стоит ценник «Почти не пользовались».'),
            ('Ты составил список людей, перед которыми надо извиниться. Бот предложил убрать повторы. Из списка остался ты и один табурет.', 'Кухонный стол. Табурет сидит напротив с выражением «не сейчас».'),
        ),
        'side': (
            ('Вместо совести пришёл её адвокат. Попросил больше не звонить, а все извинения направлять через канцелярию, в двух экземплярах.', 'Мокрый зонт у двери. На визитке: «Вина, стыд и партнёры».'),
            ('У тебя проснулась эмпатия к мебели. Диван попросил не рассказывать ему больше о личной жизни: он видел достаточно.', 'Диван отвёрнут к стене. На подлокотнике лежит записка «Это не из-за тебя. Хотя нет».'),
        ),
        'rare': (
            ('Совесть согласилась на очную ставку. Ты явился. Она дозвонилась твоему начальнику и взяла отгул по семейным обстоятельствам.', 'Пустой кабинет. На двух стульях таблички «Обвиняемый» и «Работает из дома».'),
            ('Ты искренне простил себя. Тишина продержалась пять секунд, пока из шкафа не спросили: «А согласие второй стороны у вас есть?»', 'Дверца шкафа приоткрыта. Изнутри торчит печать с надписью «Отказано».'),
        ),
    },
    'necroglycine': {
        'normal': (
            ('Ты позвонил в морг уточнить, свободен ли столик на двоих. «На одного уже занят. Второй пока спрашивает».', 'Тусклая стойка регистрации. На табличке «Живая очередь» слово «живая» зачёркнуто.'),
            ('На твоих похоронах наконец открыли микрофон. Первым выступил сосед: «Жаль, конечно. А перфоратор он так и не вернул».', 'Над портретом висит лента. Рядом курьер с чеком за аренду перфоратора.'),
            ('Ты предложил смерти сходить на свидание. Она отказала: «Мне нравится, когда люди сами приходят ко мне».', 'Тёмный бар. Два стакана, один из них зарезервирован на неопределённый срок.'),
        ),
        'side': (
            ('Записался на групповую терапию с призраками. Во время круга поддержки выяснилось, что ты один пришёл со своими проблемами, а остальные — за депозитом.', 'Пластиковые стулья. В центре одинокая кружка с надписью «Я пережил встречу».'),
            ('Морг прислал оценку обслуживания. Ты поставил три звезды: «Холодно, все молчат». В ответ поставили тебе две: «Слишком много движений».', 'Телефон на железном подносе. Система просит оценить опыт повторно.'),
        ),
        'rare': (
            ('Твоя посмертная речь случайно попала не на ту церемонию. Теперь в другом районе тебя помнят как отличного человека. Там, где тебя знали, пока воздерживаются.', 'Два одинаковых портрета в разных рамках. На одном поверх имени приклеен стикер «Сойдёт».'),
            ('Смерть прислала тебе договор. Мелким шрифтом: «К отпеванию допускается только подписка без рекламы». Ты согласился на пробный период и выжил.', 'Кабинка банка. На табло «Ваш номер ещё не подошёл» мерцает слово «ещё».'),
        ),
    },
    'otpusk': {
        'normal': (('Ты взял отпуск на свой счёт. Счёт посмотрел на тебя и ушёл в отпуск раньше.', 'Шезлонг у закрытого банкомата. В гнезде для карты песок.'),),
        'side': (('Начальник пожелал хорошего отдыха. По интонации стало ясно: это и есть выходное пособие.', 'Пустой бейдж и открытка «Отдыхай. Не возвращайся». '),),
        'rare': (('Ты сверил билеты. Обратный рейс существует, но в него пускают только людей, которые ничего не поняли на отдыхе.', 'Табло рейсов. В графе назначения — тот же самый офис.'),),
    },
    'delay': {
        'normal': (('У тебя кончилось время. Курьер попросил расписаться, что ты получил его в полном объёме.', 'Картонная коробка. На наклейке «Вскрыть вчера».'),),
        'side': (('Фраза «давай обсудим завтра» наконец сработала. Ни у кого в чате больше не наступает завтра.', 'Десять будильников с одной и той же датой. Самый новый уже в пыли.'),),
        'rare': (('Суд отложил конец света на понедельник. В понедельник он тоже оказался на удалёнке.', 'Календарь лежит вверх ногами. В кабинете горит лампа, людей нет.'),),
    },
}


def recipe_key(name):
    key = name.strip().casefold()
    return next((i for i, item in PRODUCTS.items() if key in (i, item['name'].casefold())), None)


def take_choice(name):
    name = name.strip()
    if re.fullmatch(r'#[1-9][0-9]{0,14}', name):
        return None, None, int(name[1:])
    parts = name.strip().rsplit(maxsplit=1)
    if len(parts) == 2:
        value = parts[-1].casefold()
        grade = next((LEGACY_QUALITY[key] for key, names in QUALITY_ALIASES.items() if value in (key, *names)), None)
        if re.fullmatch(r'(?:100|[0-9]{1,2})%', value):
            grade = int(value[:-1])
        if grade is not None:
            return recipe_key(parts[0]), grade, None
    return recipe_key(name), None, None


def product_for(machine, parts):
    families = [COMPONENTS[p][3] for p in parts if COMPONENTS[p][3] != 'form']
    if machine == 'heat' and families[:2] == ['awake', 'void']:
        return 'cocaine'
    if machine == 'press' and families[:2] == ['awake', 'calm']:
        return 'amphetamine'
    lead = families[0] if families else 'form'
    return {
        'heat': {'calm': 'melatrakhin', 'awake': 'mephedrone', 'void': 'necroglycine', 'form': 'melatrakhin'},
        'press': {'calm': 'depressants', 'awake': 'zigacin', 'void': 'heroin', 'form': 'depressants'},
    }[machine][lead]


@lru_cache(maxsize=1)
def _reviewed_scenes():
    return json.loads(Path(__file__).with_name('pharmacy_scenes.json').read_text(encoding='utf-8'))


def _scene(key, quality, previous):
    rng = random.SystemRandom()
    reviewed = SONGS if key == 'amphetamine' else _reviewed_scenes().get(key, ())
    base = SCENES.get(key, {})
    scenes = list(reviewed) + [(1 if kind == 'normal' else 3 if kind == 'side' else 5, kind, *entry)
                              for kind, rows in base.items() for entry in rows]
    roll = rng.randrange(100)
    desired = 'rare' if (base or key == 'amphetamine') and roll < 4 + quality // 30 else 'side' if roll < 44 - quality // 4 else 'normal'
    selected = [(i, row) for i, row in enumerate(scenes) if row[1] == desired and f'{key}:{i}' != previous]
    if not selected:
        selected = [(i, row) for i, row in enumerate(scenes) if f'{key}:{i}' != previous]
    target = 1 + 4 * quality / 100
    weights = [1 / (1 + (row[0] - target) ** 2) for _, row in selected]
    index, (_, kind, story, caption) = rng.choices(selected, weights=weights, k=1)[0]
    return f'{key}:{index}', kind, story, caption


class PharmacyMixin(PharmacyStockMixin):
    def _connect_pharmacy(self):
        self.connection.executescript('''
            CREATE TABLE IF NOT EXISTS pharmacy_players (
                chat INTEGER NOT NULL, actor INTEGER NOT NULL, materials TEXT NOT NULL, doses TEXT NOT NULL,
                restock_at INTEGER NOT NULL, last_use REAL NOT NULL DEFAULT 0,
                last_message INTEGER NOT NULL DEFAULT 0, last_scene TEXT NOT NULL DEFAULT '', PRIMARY KEY(chat,actor));
            CREATE TABLE IF NOT EXISTS pharmacy_batches (
                chat INTEGER NOT NULL, actor INTEGER NOT NULL, ident TEXT NOT NULL, recipe TEXT NOT NULL,
                challenge TEXT NOT NULL, started REAL NOT NULL, result TEXT, PRIMARY KEY(chat,actor));
            CREATE TABLE IF NOT EXISTS pharmacy_chat_limits (chat INTEGER PRIMARY KEY, last_use REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS pharmacy_purchases (
                chat INTEGER NOT NULL, actor INTEGER NOT NULL, nonce TEXT NOT NULL, item TEXT NOT NULL,
                quantity INTEGER NOT NULL, cost INTEGER NOT NULL, bought INTEGER NOT NULL, PRIMARY KEY(chat,actor,nonce));
            CREATE TABLE IF NOT EXISTS pharmacy_machines (
                chat INTEGER NOT NULL, actor INTEGER NOT NULL, machine TEXT NOT NULL, PRIMARY KEY(chat,actor,machine));
            CREATE TABLE IF NOT EXISTS pharmacy_discoveries (
                chat INTEGER NOT NULL, actor INTEGER NOT NULL, machine TEXT NOT NULL, parts TEXT NOT NULL,
                product TEXT NOT NULL, quality TEXT NOT NULL, found REAL NOT NULL, PRIMARY KEY(chat,actor,machine,parts));
        ''')
        self._connect_pharmacy_stock()

    def _pharmacy_boost_locked(self, actor, now=None):
        boost = super()._pharmacy_boost_locked(actor, now)
        return dict(boost, name=PRODUCTS[boost['product']]['name']) if boost else None

    def _pharmacy_player_locked(self, chat, actor):
        self.connection.execute('INSERT OR IGNORE INTO pharmacy_players(chat,actor,materials,doses,restock_at) VALUES(?,?,?,?,0)',
                                (chat, actor, json.dumps(dict.fromkeys(MATERIALS, 0)), '{}'))
        return self.connection.execute('SELECT * FROM pharmacy_players WHERE chat=? AND actor=?', (chat, actor)).fetchone()

    def _pharmacy_batch_locked(self, chat, actor):
        return self.connection.execute('SELECT * FROM pharmacy_batches WHERE chat=? AND actor=?', (chat, actor)).fetchone()

    @staticmethod
    def _pharmacy_active(row, now):
        if row and row['result'] is None and now < row['started'] + LAB_TTL:
            stage = json.loads(row['challenge'])
            if stage.get('v') == 2:
                return stage
        return None

    def _pharmacy_owns(self, chat, actor, machine):
        return self.connection.execute('SELECT 1 FROM pharmacy_machines WHERE chat=? AND actor=? AND machine=?',
                                       (chat, actor, machine)).fetchone() is not None

    def _pharmacy_view_locked(self, chat, actor, now, result=None):
        player = self._pharmacy_player_locked(chat, actor)
        self._pharmacy_migrate_locked(player)
        row = self._pharmacy_batch_locked(chat, actor)
        challenge = self._pharmacy_active(row, now)
        stage = dict(id=row['ident'], started=row['started'], **challenge) if challenge else None
        shop = {key: dict(name=item[0], price=item[1], desc=item[2], reaction=item[4], quality=MATERIAL_QUALITY[key]) for key, item in COMPONENTS.items()}
        machines = {key: dict(item, owned=self._pharmacy_owns(chat, actor, key)) for key, item in MACHINES.items()}
        discoveries = [dict(machine=x[0], parts=json.loads(x[1]), product=x[2], quality=LEGACY_QUALITY[x[3]] if x[3] in LEGACY_QUALITY else int(x[3])) for x in self.connection.execute(
            'SELECT machine,parts,product,quality FROM pharmacy_discoveries WHERE chat=? AND actor=? ORDER BY found DESC LIMIT 16', (chat, actor))]
        money = self.connection.execute('SELECT balance FROM franc_balances WHERE chat_id=? AND user_id=?', (chat, actor)).fetchone()
        return dict(components=shop, machines=machines, products=PRODUCTS, discoveries=discoveries,
                    stock_limit=STOCK_LIMIT, francs=money[0] if money else 0,
                    stock=dict(dict.fromkeys(MATERIALS, 0), **json.loads(player['materials'])),
                    lots=self._pharmacy_lots_locked(chat, actor, now), stage=stage,
                    workshop=dict(difficulty_start=DIFFICULTY_START_COST, difficulty_full=DIFFICULTY_FULL_COST,
                                  break_even=int(BREAK_EVEN*100)),
                    server_now=now, result=result)

    def _pharmacy_buy_locked(self, chat, actor, body, stock, now):
        item, quantity, nonce = body.get('item'), body.get('quantity'), body.get('nonce')
        if not isinstance(item, str) or item not in PRICES and item not in MACHINES or type(quantity) is not int or not 1 <= quantity <= STOCK_LIMIT:
            raise ValueError('Выбери компонент и число штук от 1 до 16.')
        equipment = item in MACHINES
        if not isinstance(nonce, str) or not re.fullmatch('[0-9a-f]{32}', nonce):
            raise ValueError('Обнови меню перед покупкой.')
        old = self.connection.execute('SELECT item,quantity,cost FROM pharmacy_purchases WHERE chat=? AND actor=? AND nonce=?',
                                      (chat, actor, nonce)).fetchone()
        if old:
            if (old['item'], old['quantity']) != (item, quantity):
                raise ValueError('Этот номер покупки уже использован.')
            return dict(bought=item, quantity=quantity, cost=old['cost'])
        if equipment and (quantity != 1 or self._pharmacy_owns(chat, actor, item)):
            raise ValueError('Машинку можно купить только один раз.')
        if not equipment and stock[item] + quantity > STOCK_LIMIT:
            raise ValueError(f'На складе можно держать до {STOCK_LIMIT} штук одного компонента.')
        cost = MACHINES[item]['price'] if equipment else PRICES[item] * quantity
        debit = self.connection.execute('UPDATE franc_balances SET balance=balance-? WHERE chat_id=? AND user_id=? AND balance>=?',
                                        (cost, chat, actor, cost))
        if not debit.rowcount:
            raise ValueError('Не хватает франков в кошельке этого чата.')
        if equipment:
            self.connection.execute('INSERT INTO pharmacy_machines VALUES(?,?,?)', (chat, actor, item))
        else:
            stock[item] += quantity
            self.connection.execute('UPDATE pharmacy_players SET materials=? WHERE chat=? AND actor=?', (json.dumps(stock), chat, actor))
        self.connection.execute('DELETE FROM pharmacy_purchases WHERE chat=? AND actor=? AND bought<?', (chat, actor, int(now) - 7 * 86400))
        self.connection.execute('INSERT INTO pharmacy_purchases VALUES(?,?,?,?,?,?,?)', (chat, actor, nonce, item, quantity, cost, int(now)))
        return dict(bought=item, quantity=quantity, cost=cost)

    async def pharmacy_view(self, chat, actor):
        async with self._lock:
            with self.connection:
                return self._pharmacy_view_locked(chat, actor, time.time())

    async def pharmacy_action(self, chat, actor, body):
        if not isinstance(body, dict) or not isinstance(op := body.get('op'), str):
            raise ValueError('Некорректное действие.')
        async with self._lock:
            with self.connection:
                now = time.time()
                player = self._pharmacy_player_locked(chat, actor)
                self._pharmacy_migrate_locked(player)
                row = self._pharmacy_batch_locked(chat, actor)
                stock = dict(dict.fromkeys(MATERIALS, 0), **json.loads(player['materials']))
                result = None
                active = self._pharmacy_active(row, now)
                if op == 'buy':
                    result = self._pharmacy_buy_locked(chat, actor, body, stock, now)
                elif op == 'sell':
                    result = self._pharmacy_sell_npc_locked(chat, actor, body, now)
                elif op == 'start':
                    machine, parts = body.get('machine'), body.get('parts')
                    if not isinstance(machine, str) or machine not in MACHINES or not self._pharmacy_owns(chat, actor, machine):
                        raise ValueError('Сначала купи эту машинку в магазине.')
                    if not isinstance(parts, list) or not 2 <= len(parts) <= 3 or any(not isinstance(p, str) or p not in MATERIALS for p in parts):
                        raise ValueError('Загрузи 2–3 компонента в приёмник.')
                    recipe = product_for(machine, parts)
                    repeat_product = body.get('repeat_product')
                    if repeat_product is not None:
                        known = self.connection.execute(
                            'SELECT product FROM pharmacy_discoveries WHERE chat=? AND actor=? AND machine=? AND parts=?',
                            (chat, actor, machine, json.dumps(parts, separators=(',', ':'))),
                        ).fetchone()
                        if not isinstance(repeat_product, str) or not known or known['product'] != repeat_product or repeat_product not in PRODUCTS:
                            raise ValueError('Запись в журнале изменилась. Открой журнал заново.')
                        recipe = repeat_product
                    if active:
                        if ((active['mode'], active['parts']) != (machine, parts)
                                or repeat_product is not None and row['recipe'] != recipe):
                            raise ValueError('Сначала заверши или брось текущую партию.')
                    else:
                        needed = Counter(parts)
                        if any(stock[part] < count for part, count in needed.items()):
                            raise ValueError('Не хватает сырья. Проверь запасы.')
                        for part, count in needed.items():
                            stock[part] -= count
                        raw_cost = sum(PRICES[p] for p in parts)
                        challenge = dict(challenge_for(machine, parts, material_cost=raw_cost), parts=parts)
                        self.connection.execute('UPDATE pharmacy_players SET materials=? WHERE chat=? AND actor=?', (json.dumps(stock), chat, actor))
                        self.connection.execute('''INSERT INTO pharmacy_batches VALUES(?,?,?,?,?,?,NULL) ON CONFLICT(chat,actor)
                            DO UPDATE SET ident=excluded.ident,recipe=excluded.recipe,challenge=excluded.challenge,started=excluded.started,result=NULL''',
                            (chat, actor, secrets.token_hex(10), recipe, json.dumps(challenge), now))
                elif op in ('finish', 'cancel'):
                    ident = body.get('id')
                    if not isinstance(ident, str) or not re.fullmatch('[0-9a-f]{20}', ident) or not row or row['ident'] != ident:
                        raise ValueError('Эта партия уже сменилась. Обнови страницу.')
                    if row['result'] is not None:
                        result = json.loads(row['result'])
                        if result.get('quality') in LEGACY_QUALITY:
                            result['quality'] = LEGACY_QUALITY[result['quality']]
                    elif not active:
                        raise ValueError('Партия остыла. Начни новую.')
                    elif op == 'cancel':
                        result = dict(cancelled=True)
                    else:
                        product = row['recipe']
                        precision = verdict(active, body.get('proof'), int((now - row['started']) * 1000), precision=True)
                        parts = active['parts']
                        ceiling = sum(MATERIAL_QUALITY[part] for part in parts) / len(parts)
                        quality = int(ceiling * precision + 1e-9)
                        count = 1 + int(precision >= .5) + int(precision >= .85)
                        raw_cost = active['material_cost'] if 'material_cost' in active else sum(PRICES[p] for p in parts)
                        buyback = batch_buyback(raw_cost, precision)
                        self._pharmacy_add_batch_locked(chat, actor, product, quality, count, raw_cost, buyback)
                        sequence = json.dumps(active['parts'], separators=(',', ':'))
                        self.connection.execute('''INSERT INTO pharmacy_discoveries VALUES(?,?,?,?,?,?,?) ON CONFLICT(chat,actor,machine,parts)
                            DO UPDATE SET product=excluded.product,quality=excluded.quality,found=excluded.found''',
                            (chat, actor, active['mode'], sequence, product, quality, now))
                        self.connection.execute('''DELETE FROM pharmacy_discoveries WHERE chat=? AND actor=? AND rowid NOT IN
                            (SELECT rowid FROM pharmacy_discoveries WHERE chat=? AND actor=? ORDER BY found DESC LIMIT 24)''', (chat, actor, chat, actor))
                        result = dict(product=product, machine=active['mode'], parts=parts, quality=quality, count=count,
                                      material_cost=raw_cost, buyback=buyback, precision=round(precision*100, 2))
                    self.connection.execute('UPDATE pharmacy_batches SET result=? WHERE chat=? AND actor=?', (json.dumps(result), chat, actor))
                else:
                    raise ValueError('Неизвестное действие.')
                return self._pharmacy_view_locked(chat, actor, now, result)

    async def pharmacy_take(self, chat, actor, name, *, message_id=None):
        async with self._lock:
            with self.connection:
                now = time.time()
                player = self._pharmacy_player_locked(chat, actor)
                group = self.connection.execute('SELECT last_use FROM pharmacy_chat_limits WHERE chat=?', (chat,)).fetchone()
                if (now < player['last_use'] + 18 or group and now < group[0] + 3 or
                    message_id is not None and message_id <= player['last_message']):
                    return None  # Quiet cooldown; don't spam the group about spam.
                self.connection.execute('UPDATE pharmacy_players SET last_use=?,last_message=MAX(last_message,?) WHERE chat=? AND actor=?',
                                        (now, message_id or 0, chat, actor))
                self.connection.execute('INSERT INTO pharmacy_chat_limits VALUES(?,?) ON CONFLICT(chat) DO UPDATE SET last_use=excluded.last_use', (chat, now))
                key, selected, ident = take_choice(name)
                if not key and ident is None:
                    return dict(error='Напиши /принять и название препарата из запасов. Пример: /принять Мелатрахин.')
                self._pharmacy_migrate_locked(player)
                lot = next((r for r in self._pharmacy_lots_locked(chat, actor, now) if r['available'] > 0 and
                            (r['id'] == ident if ident is not None else r['product'] == key and (selected is None or r['quality'] == selected))), None)
                if lot is None:
                    if selected is not None or ident is not None:
                        return dict(error='Нет свободной дозы из этой партии. Проверь запасы в /аптека.')
                    return dict(error=f'«{PRODUCTS[key]["name"]}» закончился или зарезервирован для продажи. Проверь /аптека.')
                key, quality = lot['product'], lot['quality']
                tag, kind, story, caption = _scene(key, quality, player['last_scene'])
                self._pharmacy_remove_locked(lot['id'])
                self._pharmacy_buff_locked(actor, key, quality, now)
                self.connection.execute('UPDATE pharmacy_players SET last_scene=? WHERE chat=? AND actor=?', (tag, chat, actor))
                return dict(product=key,name=PRODUCTS[key]['name'], quality=quality, story=story, caption=caption, kind=kind)
