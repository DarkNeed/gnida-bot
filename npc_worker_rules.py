"""Adult fictional workers; no Telegram identity or arena progression is created."""
import random
from copy import deepcopy

HOUR=3600
DAY=86400
PROFESSIONS={
 'accountant':dict(name='Гоблин-счетовод',work='custom',icon='📒',price=1500,upkeep=12,trait='audit',
    text='Конец света не освобождает от декларации. На своём предприятии эффективнее; помогает вести любое хозяйство.'),
 'skeleton':dict(name='Скелет трудового резерва',work='field',icon='💀',price=1300,upkeep=10,trait='undead',
    text='Работа до гроба оказалась только испытательным сроком. Вместо еды требуется обслуживание магической связи.'),
 'paladin':dict(name='Бывший паладин',work='mine',icon='🛡️',price=1600,upkeep=18,trait='guard',
    text='Охраняет коллег и хорошо ходит в экспедиции. Латы заложил, чувство долга почему-то не приняли.'),
 'diplomat':dict(name='Бархатный дипломат',work='tavern',icon='🌹',price=900,upkeep=14,trait='diplomat',
    text='Только взрослый NPC. На переговорах исчезают границы приличия, а не сотрудники предприятия.'),
 'miner':dict(name='Шахтёр-долгожитель',work='mine',icon='⛏️',price=1500,upkeep=16,trait='veteran',
    text='Знает, какой свет в конце тоннеля точно не стоит проверять. Особенно полезен в шахте.'),
 'mechanic':dict(name='Механик последней смены',work='workshop',icon='🔧',price=2100,upkeep=18,trait='artisan',
    text='Вскрытие показало: механизм умер от переработки. К счастью, инструменты были ещё тёплыми.'),
 'glassblower':dict(name='Кобольд-стеклодув',work='workshop',icon='⚗️',price=1750,upkeep=16,trait='glasscraft',
    text='По звуку отличает треснувшую колбу от чужой карьеры. Лучше всего работает в мастерской.'),
 'herbalist':dict(name='Болотный травник',work='field',icon='🌿',price=1450,upkeep=13,trait='herbal_care',
    text='Различает две сотни болотных трав. Пить отвар советует только тем, кому верит. То есть себе.'),
 'porter':dict(name='Каменный носильщик',work='custom',icon='🪨',price=1800,upkeep=17,trait='haul',
    text='Таскает груз, пока остальные спорят, кому его нести. На обратном пути прихватывает телегу.'),
 'brothelkeeper':dict(name='Сутенёр',work='brothel',icon='🗝️',price=1650,upkeep=17,trait='house_manager',
    text='Ключи от всех комнат. От сейфа — два комплекта, о втором знает только бухгалтер.'),
 'courtesan':dict(name='Работница борделя',work='brothel',icon='🪭',price=1200,upkeep=14,trait='cabaret',female_only=True,
    text='Взрослая артистка заведения. Знает, у кого из гостей денег больше, чем здравого смысла.'),
 'foreman':dict(name='Прораб',work='workshop',icon='📐',price=1750,upkeep=17,trait='site_foreman',
    text='Принимает работу по чертежу, сделанному на обороте жалобы на предыдущий чертёж.'),
 'cook':dict(name='Трактирный повар',work='tavern',icon='🍲',price=1200,upkeep=14,trait='kitchen',
    text='Фирменный суп держится на честном слове. Фирменные постоянники — на расписке.'),
}
RARITIES={'common':dict(name='Обычный',bonus=0,color='#a5b3c6'),
 'uncommon':dict(name='Необычный',bonus=10,color='#8ac9ad'),'rare':dict(name='Редкий',bonus=25,color='#8ab9eb'),
 'epic':dict(name='Эпический',bonus=45,color='#bc9de2'),'legendary':dict(name='Легендарный',bonus=70,color='#edc879')}
NAMES=('Борис','Гримм','Феликс','Вальтер','Лазарь','Мартин','Роберт','Северин','Гектор','Фома','Виктор','Альберт')
FEMALE_NAMES=('Агата','Фрида','Эльза','Марта','Грета','Ада','Лидия','Вера','Рада','Инга','Тесса','Мария')
FEMALE_PROFESSIONS={'accountant':'Гоблинка-счетовод','skeleton':'Скелет работницы',
 'paladin':'Бывшая паладинша','diplomat':'Бархатная дипломатка',
 'miner':'Шахтёрка-ветеран','mechanic':'Мастерица последней смены',
 'glassblower':'Кобольдка-стеклодувка','herbalist':'Болотная травница','porter':'Каменная носильщица',
 'brothelkeeper':'Сутенёрша','courtesan':'Работница борделя','foreman':'Прорабка','cook':'Трактирная повариха'}
SPRITE_ROOT='/static/assets/npc-workers-v1/'
ATLAS_ROOT='/static/assets/npc-workers-v2/'
ATLAS_PROFESSIONS=frozenset({'glassblower','herbalist','porter','brothelkeeper','courtesan','foreman','cook'})
DAILY_SPECIALISTS=('brothelkeeper','courtesan','foreman')
MANAGEMENT_SPECIALTIES={
 'brothelkeeper':frozenset({'brothel'}),
 'foreman':frozenset({'field','mine','workshop'}),
}
TRAITS={'audit':'Выработка везде +5%.','undead':'Не нуждается в пище; обслуживание всё равно оплачивается.',
 'guard':'Защищает от похищений, если здоров и не отсутствует. Побеги из-за плохих условий не предотвращает.',
 'diplomat':'Снижает риск происшествия на одну ступень; поисковая группа получает +10 п.п.',
 'veteran':'При подходящей работе медленнее устаёт.','artisan':'В мастерской дополнительно +10% выработки.',
 'glasscraft':'В мастерской дополнительно +8% выработки.',
 'herbal_care':'При оплаченном уходе восстанавливает 2 здоровья вместо 1 каждые 6 часов.',
 'haul':'Базовая сила в экспедиции +8 до поправки на здоровье.',
 'house_manager':'На должности управляющего борделем даёт +30% выручки вместо +20%.',
 'cabaret':'Дополнительно +15% личной выработки в борделе.',
 'site_foreman':'На должности управляющего полем, шахтой или мастерской даёт +30% выручки вместо +20%.',
 'kitchen':'Дополнительно +12% личной выработки в таверне.'}
TRAIT_DETAILS={
 'audit':('Бухгалтер конца света','Апокалипсис отменяется: акт о списании мира ещё не подписан.'),
 'undead':('Посмертная занятость','В трудовой книжке смерть записана как перевод в ночную смену.'),
 'guard':('Охранник последнего шанса','Кража персонала запрещена. За добровольный побег охрана ответственности не несёт.'),
 'diplomat':('Бархатные переговоры','После переговоров все одеты, но почему-то согласились на сверхурочные.'),
 'veteran':('Ветеран последней смены','Свет в конце тоннеля видел. Попросил выключить: мешает работать.'),
 'artisan':('Патологоанатом механизмов','Механизм умер от переработки. Мастер записал: естественный износ.'),
 'glasscraft':('Рука без дрожи','Колбы пережили даже инвентаризацию. Кладовщика ищут.'),
 'herbal_care':('Болотная аптечка','Раньше лечили грязью. Теперь грязь просеивают.'),
 'haul':('Ходячий обоз','Если тропа кончилась, он донесёт и тропу.'),
 'house_manager':('Красная бухгалтерия','В отчёте всё прилично. На то он и отчёт.'),
 'cabaret':('Аншлаг','Клиенты уже трезвые, а всё равно вернулись.'),
 'site_foreman':('Принято с замечаниями','Через час замечания уже держали несущую стену.'),
 'kitchen':('Суп дня','Никто так и не выяснил, какого именно дня.'),
}
WORKPLACES={'brothel':'Бордель','field':'Хлопковое поле','tavern':'Таверна',
 'mine':'Шахта','workshop':'Мастерская','custom':'Своё предприятие'}


def appearance(d):
    """Canonical asset IDs only; old workers keep the male appearance permanently."""
    profession=d['profession']
    if profession not in PROFESSIONS:raise ValueError('Неизвестная профессия NPC.')
    gender=d.get('gender','male')
    if PROFESSIONS[profession].get('female_only'):
        return 'female',profession+('-female-alt' if d.get('portrait_variant')=='alt' else '-female')
    if gender not in ('male','female'):gender='male'
    return gender,profession+'-'+gender


def create(profession,rng=None,*,gender=None):
    rng=rng or random.SystemRandom();definition=PROFESSIONS[profession]
    if gender is None:gender='female' if definition.get('female_only') else rng.choice(('male','female'))
    if gender not in ('male','female'):raise ValueError('Некорректный образ NPC.')
    if definition.get('female_only') and gender!='female':raise ValueError('Некорректный образ NPC.')
    rarity=rng.choices(list(RARITIES),weights=[50,28,15,6,1],k=1)[0]
    title=FEMALE_PROFESSIONS[profession] if gender=='female' else definition['name']
    worker=dict(name=rng.choice(FEMALE_NAMES if gender=='female' else NAMES)+' · '+title,
        gender=gender,appearance=profession+'-'+gender,profession=profession,rarity=rarity,
        trait=definition['trait'],age=rng.randint(25,68),level=3,experience=0,profession_level=1,
        health=100,fatigue=0,loyalty=75,unpaid=0,appraised=False,remainder=0,cost_remainder=0,
        training=None,ready_at=0,history=[])
    if definition.get('female_only'):
        worker['portrait_variant']=rng.choice(('default','alt'))
        worker['appearance']=appearance(worker)[1]
    return worker


def power(d):
    return round((20+d['level']*4+RARITIES[d['rarity']]['bonus']*.25+profession_power(d))*d['health']/100,1)


def profession_power(d):
    return {'paladin':10,'porter':8}.get(d['profession'],0)


def care_health_delta(d,fed):
    return -2 if not fed else 2 if d['trait']=='herbal_care' else 1


def management_bonus(d,kind):
    return 30 if kind in MANAGEMENT_SPECIALTIES.get(d['profession'],()) else 20


def efficiency(d,kind):
    bonus=RARITIES[d['rarity']]['bonus']+2*(d['profession_level']-1)
    if PROFESSIONS[d['profession']]['work']==kind:bonus+=30
    if d['trait']=='audit':bonus+=5
    if d['trait']=='artisan' and kind=='workshop':bonus+=10
    if d['trait']=='glasscraft' and kind=='workshop':bonus+=8
    if d['trait']=='cabaret' and kind=='brothel':bonus+=15
    if d['trait']=='kitchen' and kind=='tavern':bonus+=12
    return .75*(1+bonus/100)*(1 if d['fatigue']<70 else .7)*d['health']/100


def passport(d):
    """Read-only explanations use actual NPC formulas, not human worker bonuses.

    No derived efficiency or rarity contribution is exposed before appraisal.
    Older saved workers receive this presentation without a migration/reroll.
    """
    name,flavor=TRAIT_DETAILS[d['trait']]
    effect=TRAITS[d['trait']]
    if d['trait']=='veteran':effect='На подходящей работе: усталость +1 вместо +2 каждые 3 часа работы.'
    if d['trait']=='guard':effect='Предотвращает похищения при здоровье от 60 и усталости ниже 80, пока не пропал и не в экспедиции. Побеги из-за плохих условий не предотвращает.'
    if d['trait']=='diplomat':effect='При здоровье от 60 и усталости ниже 80 снижает риск происшествия на одну ступень, пока не отсутствует. Присутствующий дипломат даёт поисковой группе +10 п.п. к успеху.'
    preferred=PROFESSIONS[d['profession']]['work']
    known=bool(d['appraised'])
    return dict(trait_name=name,trait_flavor=flavor,trait_effect=effect,
        preferred_work=dict(id=preferred,name=WORKPLACES[preferred],bonus=30),
        profession_bonus=2*(d['profession_level']-1),profession_power_bonus=profession_power(d),base_efficiency=.75,
        rarity_bonus=dict(income=RARITIES[d['rarity']]['bonus'],power=RARITIES[d['rarity']]['bonus']*.25) if known else None,
        workplaces=[dict(id=kind,name=title,preferred=kind==preferred,
            multiplier=round(efficiency(d,kind),4) if known else None) for kind,title in WORKPLACES.items()])


def public(row):
    d=deepcopy(row['data']);definition=PROFESSIONS[d['profession']]
    gender,key=appearance(d)
    passport_data=passport(d)
    if d['profession'] in ATLAS_PROFESSIONS:
        atlas=ATLAS_ROOT+d['profession']
        right=(key.endswith('-alt') if definition.get('female_only') else gender=='female')
        d.update(sprite_atlas_url=atlas+'.webp',thumbnail_atlas_url=atlas+'-small.webp',
                 sprite_atlas_side='right' if right else 'left')
    else:
        d.update(sprite_url=SPRITE_ROOT+key+'.png',thumbnail_url=SPRITE_ROOT+key+'-small.png')
    d.update(gender=gender,appearance=key,
        id=row['id'],status=row['status'],site=row['site'],revision=row['revision'],
        profession_name=FEMALE_PROFESSIONS[d['profession']] if gender=='female' else definition['name'],
        icon=definition['icon'],description=definition['text'],trait_text=passport_data['trait_effect'],upkeep=definition['upkeep'],
        power=power(d),cost=row['price'],passport=passport_data)
    if d['appraised']:d['quality']=RARITIES[d['rarity']]
    else:
        d.pop('rarity');d['quality']=dict(name='Не оценён',color='#9baabd')
        d['power']=None
    for key in ('remainder','cost_remainder','unpaid'):d.pop(key,None)
    return d
