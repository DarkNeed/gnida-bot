# NPC-специалисты и музыкальный предмет: исходные запросы к генератору

Режим: встроенный imagegen, с прозрачным фоном. Ниже общие части запросов и отдельное описание каждого ассета. Портреты загружаются как WebP-атласы с двумя образами. У предмета в игре один спрайт, остальные варианты предназначены для сравнения.

## Портреты

Префикс: Use case: stylized-concept. Asset: two-portrait standalone medieval dark fantasy game sprite atlas.

- `webapp/assets/npc-workers-v2/brothelkeeper.webp`: A stern fully clothed adult male fantasy brothel manager in a faded burgundy velvet coat holding a ledger and ring of keys on the left; female adult equivalent on the right. Both businesslike, no sexuality or suggestive attire.
- `webapp/assets/npc-workers-v2/courtesan.webp`: Two distinct poised adult medieval cabaret hostesses aged around 35, both fully clothed non-sexual with distinct formal stage costumes, one dark rose and black in embroidered high-neck dress with a feather fan, the other dark emerald with a high-neck vintage gown holding a satin program, adult face and proportions.
- `webapp/assets/npc-workers-v2/foreman.webp`: Two middle-aged fantasy building forepeople, left a broad weathered man with a wood measuring rule, right pragmatic sturdy woman with chalk and rolled plans, canvas work coats with muted ochre accents.
- `webapp/assets/npc-workers-v2/cook.webp`: Two adult dark fantasy inn kitchen cooks, left man with very used ladle, right woman carrying a worn wooden bowl, both distinct personalities in patched ink brown kitchen aprons, restrained warm orange accents.

Суффикс: Wide 4:3 layout on true alpha background. Divide into equal left/right halves with a wide perfectly clear transparent central gutter and margins on all edges. Each individual torso portrait stays entirely in its half, top of head and props fully visible. Painterly coarse matte gouache, muted contrast, worn materials, readable silhouette, waist-up, no foreground objects, no scenery, frame, lettering, or shadows outside subjects.

## Игровой предмет

Префикс: Use case: stylized-concept. Asset: one inventory object sprite for a fictional musical amphetamine item in a dark surreal satirical RPG.

- `webapp/assets/pharmacy/products/amphetamine-v1.webp`: One tiny clear unbranded zip pouch visibly filled with a few chunky pastel cyan and dusty-mint chalky pressed tablets, ghosted musical-note imprint on two tablets.
- Розовый порошок: A partly open dark paper sachet with a shallow mound of pale pink chalky powder visible beside it, single fuchsia musical note printed on sachet.
- Светлые таблетки: A small scattered pile of thick matte ivory round pressed tablets on the inside of a crumpled silver foil wrapper, three raised music-note marks, very compact composition.
- Желтоватый порошок: A squat tiny otherwise clear folded packet with pale cream-yellow powder clearly visible through it and a minimalist scratched dark-violet music note on the corner.

Суффикс: Hand-painted tactile game icon with restrained deep shadows, high silhouette contrast, fills square frame with generous clean transparent margins. True transparent alpha background, no hands, no human figures, no use or preparation depicted, no written words or dosages.
